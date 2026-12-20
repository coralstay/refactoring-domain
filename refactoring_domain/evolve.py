# ---
# title: refactoring-domain-evolve
# description: 외부 루프 도구 진화 검증기(req-lint · refactoring-mechanical · refactoring-domain 회귀 코퍼스 실행 및 기준선 대비 회귀·개선 판정)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 실전 저장소에서 추출된 오탐·미탐·누락 규칙 픽스처(tool_gap)를 누적 실행해 도구 3종(req-lint·refactoring-mechanical·refactoring-domain) 자체가 회귀 없이 발전하는지 실측한다.
# [동작] 코퍼스 디렉터리 아래 fixture.json을 탐색해 안전한 플레이스홀더 치환과 shell=False 실행으로 종료 코드·JSON 경로·출력을 단언하고, 기준선 파일과 대조해 회귀/개선을 집계한다.
# [확인] tests/test_evolve.py에서 신규 픽스처 실패->수정 후 개선(improvement) 전환 및 기존 통과 픽스처 회귀(regression) 차단을 검증한다.
# [한계] 호스트에 설치되지 않은 대상 도구 픽스처는 미설치(SKIP) 처리하며, --strict 모드에서는 미설치 도구도 실패로 판정한다.

"""Outer-loop cross-tool regression corpus runner for req-lint, refactoring-mechanical, refactoring-domain."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from refactoring_domain.ledger import read_json_file
from refactoring_domain.models import FixtureOutcome
from refactoring_domain.runtime import EXIT_USAGE, CliRuntimeError

DEFAULT_FIXTURE_TIMEOUT = 30


def _resolve_tool_binary(tool_name: str, refactoring_domain_entry: Path) -> str | None:
    """Resolve a workspace tool executable safely without shell expansion."""
    if tool_name == "refactoring-domain":
        return str(refactoring_domain_entry)
    bin_dir = Path.home() / "githubs" / "bin"
    direct = bin_dir / tool_name
    if direct.exists() and os.access(direct, os.X_OK):
        return str(direct)
    return shutil.which(tool_name)


def _lookup_json_path(data: Any, dotted_path: str) -> tuple[bool, Any]:
    """Traverse a dotted key path inside a parsed JSON object."""
    current = data
    for key in dotted_path.split("."):
        if isinstance(current, dict) and key in current:
            current = current[key]
        else:
            return False, None
    return True, current


def _check_json_expectation(actual: Any, expected: Any) -> bool:
    """Check exact match or bounded numeric constraint ({min: N, max: M})."""
    if isinstance(expected, dict) and (set(expected.keys()) <= {"min", "max"}):
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return False
        if "min" in expected and actual < expected["min"]:
            return False
        if "max" in expected and actual > expected["max"]:
            return False
        return True
    return actual == expected


def _discover_fixtures(corpus_root: Path) -> list[Path]:
    """Deterministically find all non-quarantined fixture.json manifests under corpus_root."""
    found: list[Path] = []
    for root, dirs, files in os.walk(corpus_root, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(
            name
            for name in dirs
            if not name.endswith(".bak") and name != ".git" and not (root_path / name).is_symlink()
        )
        if "fixture.json" in files:
            fixture_path = root_path / "fixture.json"
            if not fixture_path.is_symlink():
                found.append(fixture_path)
    return sorted(found)


def _expand_command(
    raw_command: list[Any],
    fixture_dir: Path,
    refactoring_domain_entry: Path,
) -> tuple[list[str] | None, str | None]:
    """Substitute trusted placeholders in a fixture command list (no shell evaluation)."""
    expanded: list[str] = []
    for token in raw_command:
        token_text = str(token)
        if token_text == "{python}":
            expanded.append(sys.executable)
            continue
        if token_text == "{refactoring-domain}":
            expanded.append(sys.executable)
            expanded.append(str(refactoring_domain_entry))
            continue
        if token_text in {"{req-lint}", "{refactoring-mechanical}"}:
            tool_name = token_text.strip("{}")
            resolved = _resolve_tool_binary(tool_name, refactoring_domain_entry)
            if resolved is None:
                return None, f"대상 도구 미설치: {tool_name}"
            expanded.append(resolved)
            continue
        expanded.append(token_text.replace("{fixture_dir}", str(fixture_dir)))
    return expanded, None


def _compute_transition(baseline_status: str | None, current_status: str) -> str:
    if baseline_status is None:
        return "new_pass" if current_status == "PASS" else "new_fail"
    if baseline_status == "PASS" and current_status == "FAIL":
        return "regression"
    if baseline_status == "FAIL" and current_status == "PASS":
        return "improvement"
    return "stable_pass" if current_status == "PASS" else "stable_fail"


def _load_baseline_map(baseline_path: str | None) -> dict[str, str]:
    if not baseline_path:
        return {}
    path = Path(baseline_path).expanduser().resolve()
    data = read_json_file(path, required=True)
    assert data is not None
    mapping: dict[str, str] = {}
    for item in data.get("items", []):
        if isinstance(item, dict) and item.get("fixture_id") and item.get("status"):
            mapping[str(item["fixture_id"])] = str(item["status"])
    return mapping


def _check_json_assertions(manifest: dict[str, Any], stdout_text: str) -> list[str]:
    needs_json = "expect_verdict" in manifest or "expect_json_path" in manifest
    if not needs_json:
        return []
    try:
        parsed_json = json.loads(stdout_text)
    except json.JSONDecodeError as exc:
        return [f"표준 출력 JSON 파싱 실패({exc})"]
    if not isinstance(parsed_json, dict):
        return ["표준 출력 최상위가 JSON 객체가 아닙니다"]

    failures: list[str] = []
    if "expect_verdict" in manifest:
        actual_verdict = parsed_json.get("verdict")
        if actual_verdict != manifest["expect_verdict"]:
            failures.append(
                f"verdict 불일치(기대 {manifest['expect_verdict']}, 실제 {actual_verdict})"
            )
    path_checks = manifest.get("expect_json_path")
    if isinstance(path_checks, dict):
        for dotted, expected_value in sorted(path_checks.items()):
            found, actual_value = _lookup_json_path(parsed_json, dotted)
            if not found or not _check_json_expectation(actual_value, expected_value):
                failures.append(
                    f"json[{dotted}] 불일치(기대 {expected_value}, 실제 {actual_value})"
                )
    return failures


def _evaluate_fixture_process(
    manifest: dict[str, Any],
    process: subprocess.CompletedProcess[str],
) -> list[str]:
    failures: list[str] = []
    if "expect_exit" in manifest and process.returncode != int(manifest["expect_exit"]):
        failures.append(f"exit 불일치(기대 {manifest['expect_exit']}, 실제 {process.returncode})")
    failures.extend(_check_json_assertions(manifest, process.stdout))
    if "expect_stdout_contains" in manifest:
        needle = str(manifest["expect_stdout_contains"])
        if needle not in process.stdout:
            failures.append(f"stdout에 '{needle}' 누락")
    if "expect_stderr_contains" in manifest:
        needle = str(manifest["expect_stderr_contains"])
        if needle not in process.stderr:
            failures.append(f"stderr에 '{needle}' 누락")
    return failures


def _run_fixture_subprocess(
    argv: list[str],
    workdir: Path,
    timeout_sec: int,
) -> tuple[subprocess.CompletedProcess[str] | None, int, str | None]:
    start_time = time.monotonic()
    try:
        process = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            cwd=str(workdir),
            timeout=timeout_sec,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        elapsed = int((time.monotonic() - start_time) * 1000)
        return None, elapsed, f"픽스처 실행 오류: {exc}"
    return process, int((time.monotonic() - start_time) * 1000), None


def _execute_single_fixture(
    manifest_path: Path,
    manifest: dict[str, Any],
    refactoring_domain_entry: Path,
    *,
    baseline_status: str | None,
    strict: bool,
) -> FixtureOutcome:
    fixture_id = str(manifest.get("id", manifest_path.parent.name))
    target_tool = str(manifest.get("target_tool", "refactoring-domain"))
    category = str(manifest.get("category", "regression"))
    raw_command = manifest.get("command")
    if not isinstance(raw_command, list) or not raw_command:
        return FixtureOutcome(
            fixture_id, target_tool, category, "FAIL", None, baseline_status,
            _compute_transition(baseline_status, "FAIL"),
            "fixture.json의 command는 비어 있지 않은 문자열 목록이어야 합니다.",
        )

    argv, expand_error = _expand_command(raw_command, manifest_path.parent, refactoring_domain_entry)
    if expand_error or argv is None:
        status = "FAIL" if strict else "SKIP"
        return FixtureOutcome(
            fixture_id, target_tool, category, status, None, baseline_status,
            _compute_transition(baseline_status, status), expand_error or "명령 해석 실패",
        )

    timeout_sec = int(manifest.get("timeout_sec", DEFAULT_FIXTURE_TIMEOUT))
    process, elapsed, run_error = _run_fixture_subprocess(argv, manifest_path.parent, timeout_sec)
    if run_error or process is None:
        return FixtureOutcome(
            fixture_id, target_tool, category, "FAIL", None, baseline_status,
            _compute_transition(baseline_status, "FAIL"), run_error or "실행 실패", duration_ms=elapsed,
        )

    failures = _evaluate_fixture_process(manifest, process)
    status = "PASS" if not failures else "FAIL"
    return FixtureOutcome(
        fixture_id, target_tool, category, status, process.returncode, baseline_status,
        _compute_transition(baseline_status, status),
        "통과" if not failures else "; ".join(failures),
        duration_ms=elapsed,
    )


def _summarize_evolve_outcomes(
    corpus_root: Path,
    tool_filter: str | None,
    outcomes: list[FixtureOutcome],
) -> tuple[str, dict[str, Any]]:
    status_counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}
    transition_counts = {"regression": 0, "improvement": 0}
    for item in outcomes:
        if item.status in status_counts:
            status_counts[item.status] += 1
        if item.transition in transition_counts:
            transition_counts[item.transition] += 1
    failed = status_counts["FAIL"]
    skipped = status_counts["SKIP"]
    regressions = transition_counts["regression"]
    verdict = "FAIL" if (failed > 0 or regressions > 0) else ("WARN" if skipped > 0 else "PASS")
    summary = {
        "corpus_dir": str(corpus_root),
        "tool_filter": tool_filter,
        "fixtures_total": len(outcomes),
        "passed": status_counts["PASS"],
        "failed": failed,
        "skipped": skipped,
        "regressions": regressions,
        "improvements": transition_counts["improvement"],
    }
    return verdict, summary


def run_evolve_corpus(
    corpus_dir: str,
    refactoring_domain_entry: Path,
    *,
    tool_filter: str | None = None,
    baseline_path: str | None = None,
    strict: bool = False,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Run all outer-loop regression fixtures and report regressions and improvements."""
    corpus_root = Path(corpus_dir).expanduser().resolve()
    if not corpus_root.exists() or not corpus_root.is_dir():
        raise CliRuntimeError(
            "CORPUS_NOT_FOUND",
            f"코퍼스 디렉터리를 찾을 수 없습니다: {corpus_dir}",
            "fixture.json을 포함한 존재하는 코퍼스 경로를 전달하십시오.",
            target=corpus_dir,
            exit_code=EXIT_USAGE,
        )

    baseline_map = _load_baseline_map(baseline_path)
    outcomes: list[FixtureOutcome] = []
    for manifest_path in _discover_fixtures(corpus_root):
        manifest = read_json_file(manifest_path, required=True)
        assert manifest is not None
        target_tool = str(manifest.get("target_tool", "refactoring-domain"))
        if tool_filter and target_tool != tool_filter:
            continue
        fixture_id = str(manifest.get("id", manifest_path.parent.name))
        outcomes.append(
            _execute_single_fixture(
                manifest_path,
                manifest,
                refactoring_domain_entry,
                baseline_status=baseline_map.get(fixture_id),
                strict=strict,
            )
        )

    verdict, summary = _summarize_evolve_outcomes(corpus_root, tool_filter, outcomes)
    return verdict, summary, [item.to_dict() for item in outcomes]
