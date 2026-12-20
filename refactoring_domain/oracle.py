# ---
# title: refactoring-domain-oracle
# description: 100% 시드 재현 줄 단위 JSON 차분 오라클 러너, 고정 시드 선행 재실행, 보편 외부 검증기(TLA+·Alloy·Lean 4·Z3·속성/변이/경계) 실행기 및 반례 자동 기록
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 언어와 업종에 무관하게 기존 구현(또는 Lean 4 실행 오라클)과 리팩토링 구현의 차분을 100% 시드 재현으로 검출하고, 실패 반례를 누락 없이 triage.jsonl에 open 상태로 봉인한다.
# [동작] seeds.jsonl 영구 시드를 선행 재실행한 뒤, 시드 기반 결정론 입력 생성기와 줄 단위 JSON 표준 입출력 파이프로 기준·후보 구현을 대조하고, config.json의 외부 검증기를 shell=False로 실행한다.
# [확인] tests/test_loop_e2e.py에서 고의 결함 주입 시 반례 검출·자동 기록, 동일 시드 100% 재현, 미설치 필수 검증기 차단, shell=False 격리를 검증한다.
# [한계] 차분 오라클은 줄 단위 JSON 표준 입출력 프로토콜을 따르는 어댑터 명령이 필요하며, 외부 검증기 내부 실행 시간은 지정된 timeout_sec 상한으로 제한한다.

"""Seeded JSON Lines differential oracle runner and external universal verifier executor."""

from __future__ import annotations

import json
import random
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from refactoring_domain.ledger import (
    LAST_RUN_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    compute_repo_fingerprint,
    load_config,
    read_jsonl_file,
    write_json_file,
    write_jsonl_file,
)
from refactoring_domain.models import VerifierResult
from refactoring_domain.runtime import EXIT_FAIL, CliRuntimeError, canonical_json, sha256_text

DEFAULT_ORACLE_TIMEOUT = 30
DEFAULT_VERIFIER_TIMEOUT = 60


@dataclass
class _RunCounters:
    new_counterexamples: int = 0
    pinned_replayed: int = 0
    pinned_failures: int = 0
    oracle_cases_run: int = 0
    oracle_mismatches: int = 0
    verifiers_passed: int = 0
    verifiers_failed: int = 0


def _generate_primitive_value(kind: str, spec: dict[str, Any], rng: random.Random) -> Any:
    if kind == "int":
        return rng.randint(int(spec.get("min", -100)), int(spec.get("max", 100)))
    if kind == "bool":
        return bool(rng.choice([False, True]))
    if kind == "enum":
        values = spec.get("values", [])
        return rng.choice(values) if values else None
    alphabet = str(spec.get("alphabet", "abcdefghijklmnopqrstuvwxyz0123456789"))
    length = rng.randint(int(spec.get("min_len", 1)), int(spec.get("max_len", 8)))
    return "".join(rng.choice(alphabet) for _ in range(length))


def generate_seeded_value(spec: Any, rng: random.Random) -> Any:
    """Deterministically generate a JSON-compatible value from a declarative spec and RNG."""
    if not isinstance(spec, dict):
        return spec
    kind = spec.get("type")
    if kind in {"int", "bool", "enum", "string"}:
        return _generate_primitive_value(str(kind), spec, rng)
    if kind == "list":
        item_spec = spec.get("item", {"type": "int"})
        length = rng.randint(int(spec.get("min_len", 0)), int(spec.get("max_len", 5)))
        return [generate_seeded_value(item_spec, rng) for _ in range(length)]
    if kind == "object":
        fields = spec.get("fields", {})
        return {key: generate_seeded_value(item, rng) for key, item in sorted(fields.items())}
    return {key: generate_seeded_value(item, rng) for key, item in sorted(spec.items())}


def make_counterexample_id(verifier: str, seed: int | None, payload: Any) -> str:
    """Compute stable deterministic counterexample ID from verifier, seed, and input."""
    raw = canonical_json({"verifier": verifier, "seed": seed, "input": payload})
    return f"ce-{sha256_text(raw)[:12]}"


def _parse_jsonl_responses(
    stdout_text: str,
    expected_count: int,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    output_lines = [line for line in stdout_text.splitlines() if line.strip()]
    if len(output_lines) != expected_count:
        return (
            None,
            f"어댑터 응답 줄 수 불일치(요청 {expected_count}건, 응답 {len(output_lines)}건)",
        )
    parsed: list[dict[str, Any]] = []
    for index, line in enumerate(output_lines):
        try:
            decoded = json.loads(line)
        except json.JSONDecodeError as exc:
            return None, f"어댑터 {index + 1}번째 줄 JSON 파싱 실패: {exc}"
        if not isinstance(decoded, dict):
            return None, f"어댑터 {index + 1}번째 줄 응답은 JSON 객체여야 합니다."
        parsed.append(decoded)
    return parsed, None


def _invoke_jsonl_adapter(
    command_text: str,
    requests: list[dict[str, Any]],
    *,
    cwd: Path,
    timeout_sec: int,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Send JSON Lines requests to an adapter subprocess and parse JSON Lines responses."""
    try:
        argv = shlex.split(command_text)
    except ValueError as exc:
        return None, f"명령 구문 오류({command_text}): {exc}"
    if not argv:
        return None, "빈 어댑터 명령입니다."
    stdin_payload = "\n".join(json.dumps(req, ensure_ascii=False) for req in requests) + "\n"
    try:
        process = subprocess.run(
            argv,
            input=stdin_payload,
            capture_output=True,
            text=True,
            cwd=str(cwd),
            timeout=timeout_sec,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        return None, f"어댑터 실행 파일을 찾을 수 없습니다: {argv[0]}"
    except subprocess.TimeoutExpired:
        return None, f"어댑터 실행 시간 초과({timeout_sec}s): {command_text}"
    except OSError as exc:
        return None, f"어댑터 실행 실패({command_text}): {exc}"

    if process.returncode != 0:
        snippet = (process.stderr or process.stdout).strip()[:240]
        return None, f"어댑터 비정상 종료(exit {process.returncode}): {snippet}"
    return _parse_jsonl_responses(process.stdout, len(requests))


def _generate_inputs_via_command(
    command_text: str,
    *,
    seed: int,
    count: int,
    cwd: Path,
    timeout_sec: int,
) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Run an external seeded generator command returning JSON Lines inputs."""
    try:
        argv = shlex.split(command_text)
    except ValueError as exc:
        return None, f"생성기 명령 구문 오류: {exc}"
    argv.extend(["--seed", str(seed), "--count", str(count)])
    try:
        process = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            cwd=str(cwd),
            timeout=timeout_sec,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, f"시드 입력 생성기 실행 실패: {exc}"
    if process.returncode != 0:
        return None, f"시드 입력 생성기 종료 코드 {process.returncode}: {process.stderr.strip()[:200]}"
    items: list[dict[str, Any]] = []
    for step, raw_line in enumerate(process.stdout.splitlines()):
        line = raw_line.strip()
        if not line:
            continue
        try:
            decoded_value = json.loads(line)
        except json.JSONDecodeError as exc:
            return None, f"생성기 {step + 1}번째 줄 JSON 파싱 실패: {exc}"
        items.append({"seed": seed, "step": step, "input": decoded_value})
    return items, None


def _upsert_open_counterexample(
    triage_records: list[dict[str, Any]],
    record: dict[str, Any],
) -> bool:
    """Append a counterexample if no matching record exists, or reopen if a code_bug regressed."""
    counterexample_id = record["id"]
    for existing in triage_records:
        if existing.get("id") != counterexample_id:
            continue
        if existing.get("status") == "code_bug":
            existing["status"] = "open"
            existing["actual"] = record.get("actual")
            existing["summary"] = f"[재발] {record['summary']}"
            return True
        return False
    triage_records.append(record)
    return True


def _build_verifier_counterexample(
    verifier_id: str,
    summary: str,
    input_data: dict[str, Any],
    expected_exit: int,
    actual_data: dict[str, Any],
) -> dict[str, Any]:
    counterexample_id = make_counterexample_id(verifier_id, None, actual_data)
    return {
        "schema_version": 1,
        "id": counterexample_id,
        "status": "open",
        "verifier": verifier_id,
        "summary": summary,
        "seed": None,
        "input": input_data,
        "expected": {"exit_code": expected_exit},
        "actual": actual_data,
    }


@dataclass(frozen=True)
class _VerifierSpec:
    verifier_id: str
    verifier_kind: str
    command_text: str
    required: bool
    expect_exit: int
    timeout_sec: int


def _parse_verifier_spec(verifier: dict[str, Any]) -> _VerifierSpec:
    return _VerifierSpec(
        verifier_id=str(verifier.get("id", "verifier")),
        verifier_kind=str(verifier.get("kind", "custom")),
        command_text=str(verifier.get("cmd", "")),
        required=bool(verifier.get("required", True)),
        expect_exit=int(verifier.get("expect_exit", 0)),
        timeout_sec=int(verifier.get("timeout_sec", DEFAULT_VERIFIER_TIMEOUT)),
    )


def _handle_missing_verifier(
    spec: _VerifierSpec,
    binary: str,
    *,
    strict: bool,
    elapsed_ms: int,
) -> tuple[VerifierResult, dict[str, Any] | None]:
    if not (spec.required or strict):
        return (
            VerifierResult(
                spec.verifier_id, spec.verifier_kind, "SKIP", None, elapsed_ms, f"선택 검증기 미설치: {binary}"
            ),
            None,
        )
    counterexample = _build_verifier_counterexample(
        spec.verifier_id,
        f"필수 검증기 미설치({binary})",
        {"cmd": spec.command_text},
        spec.expect_exit,
        {"error": "FILE_NOT_FOUND", "binary": binary},
    )
    result = VerifierResult(
        spec.verifier_id,
        spec.verifier_kind,
        "FAIL",
        None,
        elapsed_ms,
        f"필수 검증기 미설치: {binary}",
        counterexample["id"],
    )
    return result, counterexample


def _format_verifier_failure(
    spec: _VerifierSpec,
    process: subprocess.CompletedProcess[str],
    elapsed_ms: int,
) -> tuple[VerifierResult, dict[str, Any]]:
    snippet = ((process.stderr or "") + "\n" + (process.stdout or "")).strip()[:400]
    counterexample = _build_verifier_counterexample(
        spec.verifier_id,
        f"검증기 실패({spec.verifier_id}, exit {process.returncode})",
        {"cmd": spec.command_text},
        spec.expect_exit,
        {"exit_code": process.returncode, "output": snippet},
    )
    result = VerifierResult(
        spec.verifier_id,
        spec.verifier_kind,
        "FAIL",
        process.returncode,
        elapsed_ms,
        f"종료 코드 불일치(기대 {spec.expect_exit}, 실제 {process.returncode}): {snippet[:160]}",
        counterexample["id"],
    )
    return result, counterexample


def _run_external_verifier(
    verifier: dict[str, Any],
    repo_root: Path,
    *,
    strict: bool,
) -> tuple[VerifierResult, dict[str, Any] | None]:
    """Execute one configured universal verifier command safely (shell=False)."""
    spec = _parse_verifier_spec(verifier)
    try:
        argv = shlex.split(spec.command_text)
    except ValueError as exc:
        return VerifierResult(spec.verifier_id, spec.verifier_kind, "FAIL", None, 0, f"명령 구문 오류: {exc}"), None
    if not argv:
        return VerifierResult(spec.verifier_id, spec.verifier_kind, "FAIL", None, 0, "검증 명령이 비어 있습니다."), None

    start_time = time.monotonic()
    try:
        process = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            cwd=str(repo_root),
            timeout=spec.timeout_sec,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        elapsed = int((time.monotonic() - start_time) * 1000)
        return _handle_missing_verifier(spec, argv[0], strict=strict, elapsed_ms=elapsed)
    except subprocess.TimeoutExpired:
        elapsed = int((time.monotonic() - start_time) * 1000)
        counterexample = _build_verifier_counterexample(
            spec.verifier_id,
            f"검증기 시간 초과({spec.verifier_id}, {spec.timeout_sec}s)",
            {"cmd": spec.command_text},
            spec.expect_exit,
            {"error": "TIMEOUT", "timeout_sec": spec.timeout_sec},
        )
        return (
            VerifierResult(
                spec.verifier_id,
                spec.verifier_kind,
                "FAIL",
                None,
                elapsed,
                f"실행 시간 초과({spec.timeout_sec}s)",
                counterexample["id"],
            ),
            counterexample,
        )
    except OSError as exc:
        elapsed = int((time.monotonic() - start_time) * 1000)
        return VerifierResult(spec.verifier_id, spec.verifier_kind, "FAIL", None, elapsed, f"실행 오류: {exc}"), None

    elapsed = int((time.monotonic() - start_time) * 1000)
    if process.returncode == spec.expect_exit:
        return VerifierResult(spec.verifier_id, spec.verifier_kind, "PASS", process.returncode, elapsed, "통과"), None
    return _format_verifier_failure(spec, process, elapsed)


def _compare_seed_output(
    entry: dict[str, Any],
    actual: dict[str, Any],
    expected: Any,
    triage_records: list[dict[str, Any]],
    counters: _RunCounters,
) -> dict[str, Any]:
    counters.pinned_replayed += 1
    if canonical_json(actual) == canonical_json(expected):
        return {
            "kind": "pinned_seed_replay",
            "seed_id": entry.get("id"),
            "seed": entry.get("seed"),
            "status": "PASS",
        }
    counters.pinned_failures += 1
    counterexample_id = str(
        entry.get("id") or make_counterexample_id("pinned_seed", entry.get("seed"), entry.get("input"))
    )
    counterexample = {
        "schema_version": 1,
        "id": counterexample_id,
        "status": "open",
        "verifier": "pinned_seed",
        "summary": f"고정 시드 회귀 실패(seed={entry.get('seed')})",
        "seed": entry.get("seed"),
        "input": entry.get("input"),
        "expected": expected,
        "actual": actual,
    }
    if _upsert_open_counterexample(triage_records, counterexample):
        counters.new_counterexamples += 1
    return {
        "kind": "pinned_seed_replay",
        "seed_id": counterexample_id,
        "seed": entry.get("seed"),
        "status": "FAIL",
        "expected": expected,
        "actual": actual,
    }


def _invoke_seed_adapters(
    repo_root: Path,
    ledger_dir: Path,
    oracle_config: dict[str, Any],
    requests: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]] | None]:
    candidate_command = str(oracle_config.get("candidate_cmd", ""))
    reference_command = str(oracle_config.get("reference_cmd", "")) or None
    timeout_sec = int(oracle_config.get("timeout_sec", DEFAULT_ORACLE_TIMEOUT))
    candidate_outputs, candidate_error = _invoke_jsonl_adapter(
        candidate_command, requests, cwd=repo_root, timeout_sec=timeout_sec
    )
    reference_outputs, reference_error = (
        _invoke_jsonl_adapter(reference_command, requests, cwd=repo_root, timeout_sec=timeout_sec)
        if reference_command
        else (None, None)
    )
    if candidate_error or reference_error or candidate_outputs is None:
        raise CliRuntimeError(
            "ORACLE_ADAPTER_ERROR",
            candidate_error or reference_error or "오라클 어댑터 실행 실패",
            "config.json의 differential_oracle 명령과 줄 단위 JSON 입출력을 확인하십시오.",
            target=str(ledger_dir / "config.json"),
            exit_code=EXIT_FAIL,
        )
    return candidate_outputs, reference_outputs


def _replay_pinned_seeds(
    repo_root: Path,
    ledger_dir: Path,
    oracle_config: dict[str, Any],
    seeds: list[dict[str, Any]],
    *,
    active_seed: int,
    triage_records: list[dict[str, Any]],
    counters: _RunCounters,
) -> list[dict[str, Any]]:
    if not seeds or not str(oracle_config.get("candidate_cmd", "")):
        return []
    requests = [
        {"seed": entry.get("seed", active_seed), "step": index, "input": entry.get("input"), "pinned_id": entry.get("id")}
        for index, entry in enumerate(seeds)
    ]
    candidate_outputs, reference_outputs = _invoke_seed_adapters(
        repo_root, ledger_dir, oracle_config, requests
    )
    items: list[dict[str, Any]] = []
    for index, entry in enumerate(seeds):
        expected = entry.get("expected")
        if expected is None and reference_outputs is not None:
            expected = reference_outputs[index]
        items.append(_compare_seed_output(entry, candidate_outputs[index], expected, triage_records, counters))
    return items


def _build_oracle_requests(
    repo_root: Path,
    oracle_config: dict[str, Any],
    *,
    active_seed: int,
    cases_count: int,
    timeout_sec: int,
) -> list[dict[str, Any]]:
    generator_command = oracle_config.get("generator_cmd")
    if isinstance(generator_command, str) and generator_command.strip():
        requests, error_message = _generate_inputs_via_command(
            generator_command,
            seed=active_seed,
            count=cases_count,
            cwd=repo_root,
            timeout_sec=timeout_sec,
        )
        if error_message or requests is None:
            raise CliRuntimeError(
                "GENERATOR_ERROR",
                error_message or "입력 생성기 실패",
                "generator_cmd의 --seed/--count 처리와 JSONL 출력을 확인하십시오.",
                target=generator_command,
                exit_code=EXIT_FAIL,
            )
        return requests
    rng = random.Random(active_seed)
    input_spec = oracle_config.get("input_spec", {"type": "int", "min": -50, "max": 50})
    return [
        {"seed": active_seed, "step": step, "input": generate_seeded_value(input_spec, rng)}
        for step in range(cases_count)
    ]


def _collect_differential_mismatches(
    requests: list[dict[str, Any]],
    reference_outputs: list[dict[str, Any]],
    candidate_outputs: list[dict[str, Any]],
    *,
    active_seed: int,
    triage_records: list[dict[str, Any]],
    counters: _RunCounters,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for index, request in enumerate(requests):
        counters.oracle_cases_run += 1
        if canonical_json(reference_outputs[index]) == canonical_json(candidate_outputs[index]):
            continue
        counters.oracle_mismatches += 1
        counterexample_id = make_counterexample_id("differential_oracle", active_seed, request["input"])
        counterexample = {
            "schema_version": 1,
            "id": counterexample_id,
            "status": "open",
            "verifier": "differential_oracle",
            "summary": f"차분 오라클 불일치(seed={active_seed}, step={request['step']})",
            "seed": active_seed,
            "input": request["input"],
            "expected": reference_outputs[index],
            "actual": candidate_outputs[index],
        }
        if _upsert_open_counterexample(triage_records, counterexample):
            counters.new_counterexamples += 1
        items.append(
            {
                "kind": "oracle_mismatch",
                "counterexample_id": counterexample_id,
                "seed": active_seed,
                "step": request["step"],
                "input": request["input"],
                "expected": reference_outputs[index],
                "actual": candidate_outputs[index],
            }
        )
    return items


def _run_differential_oracle(
    repo_root: Path,
    ledger_dir: Path,
    oracle_config: dict[str, Any],
    *,
    active_seed: int,
    cases_count: int,
    triage_records: list[dict[str, Any]],
    counters: _RunCounters,
) -> list[dict[str, Any]]:
    reference_command = str(oracle_config.get("reference_cmd", ""))
    candidate_command = str(oracle_config.get("candidate_cmd", ""))
    if not reference_command or not candidate_command or cases_count <= 0:
        return []
    timeout_sec = int(oracle_config.get("timeout_sec", DEFAULT_ORACLE_TIMEOUT))
    requests = _build_oracle_requests(
        repo_root, oracle_config, active_seed=active_seed, cases_count=cases_count, timeout_sec=timeout_sec
    )
    reference_outputs, reference_error = _invoke_jsonl_adapter(
        reference_command, requests, cwd=repo_root, timeout_sec=timeout_sec
    )
    candidate_outputs, candidate_error = _invoke_jsonl_adapter(
        candidate_command, requests, cwd=repo_root, timeout_sec=timeout_sec
    )
    if reference_error or candidate_error or reference_outputs is None or candidate_outputs is None:
        raise CliRuntimeError(
            "ORACLE_ADAPTER_ERROR",
            reference_error or candidate_error or "차분 오라클 실행 오류",
            "reference_cmd 및 candidate_cmd가 줄 단위 JSON을 반환하는지 확인하십시오.",
            target=str(ledger_dir / "config.json"),
            exit_code=EXIT_FAIL,
        )
    return _collect_differential_mismatches(
        requests, reference_outputs, candidate_outputs,
        active_seed=active_seed, triage_records=triage_records, counters=counters,
    )


def _run_configured_verifiers(
    repo_root: Path,
    verifiers: list[Any],
    *,
    strict: bool,
    triage_records: list[dict[str, Any]],
    counters: _RunCounters,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for verifier in verifiers:
        if not isinstance(verifier, dict):
            continue
        result, counterexample = _run_external_verifier(verifier, repo_root, strict=strict)
        items.append(result.to_dict())
        if result.status == "PASS":
            counters.verifiers_passed += 1
        elif result.status == "FAIL":
            counters.verifiers_failed += 1
            if counterexample is not None and _upsert_open_counterexample(triage_records, counterexample):
                counters.new_counterexamples += 1
    return items


def run_verification_loop(
    repo_root: Path,
    ledger_dir: Path,
    *,
    seed_override: int | None = None,
    cases_override: int | None = None,
    strict: bool = False,
    dry_run: bool = False,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Run pinned seed replay, seeded differential oracle, and configured universal verifiers."""
    config = load_config(repo_root, ledger_dir, required=True)
    seeds = read_jsonl_file(ledger_dir / SEEDS_FILE)
    triage_path = ledger_dir / TRIAGE_FILE
    triage_records = read_jsonl_file(triage_path)
    oracle_config = config.get("differential_oracle")
    active_seed = (
        seed_override
        if seed_override is not None
        else (int(oracle_config.get("seed", 42)) if isinstance(oracle_config, dict) else 42)
    )

    counters = _RunCounters()
    items: list[dict[str, Any]] = []
    if isinstance(oracle_config, dict):
        items.extend(
            _replay_pinned_seeds(
                repo_root, ledger_dir, oracle_config, seeds,
                active_seed=active_seed, triage_records=triage_records, counters=counters,
            )
        )
        cases_count = cases_override if cases_override is not None else int(oracle_config.get("cases", 25))
        items.extend(
            _run_differential_oracle(
                repo_root, ledger_dir, oracle_config,
                active_seed=active_seed, cases_count=cases_count, triage_records=triage_records, counters=counters,
            )
        )
    items.extend(
        _run_configured_verifiers(
            repo_root, config.get("verifiers", []), strict=strict, triage_records=triage_records, counters=counters
        )
    )

    failed = counters.pinned_failures > 0 or counters.oracle_mismatches > 0 or counters.verifiers_failed > 0
    verdict = "FAIL" if failed else "PASS"
    summary = {
        "repo": str(repo_root),
        "repo_fingerprint": compute_repo_fingerprint(repo_root),
        "seed": active_seed,
        "pinned_seeds_replayed": counters.pinned_replayed,
        "pinned_seed_failures": counters.pinned_failures,
        "oracle_cases_run": counters.oracle_cases_run,
        "oracle_mismatches": counters.oracle_mismatches,
        "verifiers_passed": counters.verifiers_passed,
        "verifiers_failed": counters.verifiers_failed,
        "new_counterexamples": counters.new_counterexamples,
    }
    if not dry_run:
        write_jsonl_file(triage_path, triage_records)
        write_json_file(ledger_dir / LAST_RUN_FILE, {"schema_version": 1, "verdict": verdict, "summary": summary})
    return verdict, summary, items
