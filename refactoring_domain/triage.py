# ---
# title: refactoring-domain-triage
# description: 반례 3갈래 강제 분류(code_bug 시드 승격 · spec_gap 사람 승인 해시 · tool_gap 회귀 픽스처 추출), 사람 명세 승인 및 troubleshooting 사고 편입
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 검출된 반례가 일회성 로그로 사라지지 않고 반드시 코드 시드 원장(seeds.jsonl), 사람 승인 명세(invariants.md), 또는 도구 회귀 픽스처(tool-fixtures/)로 닫히도록 강제한다.
# [동작] open 반례 조회·분류(code_bug/spec_gap/tool_gap), invariants.md 사람 승인 SHA-256 봉인, troubleshooting 사고 기록의 반례·시드 편입을 수행한다.
# [확인] tests/test_loop_e2e.py 및 tests/test_evolve.py에서 시드 승격, 명세 식별자 부재 거부, 실행 가능한 tool_gap 픽스처 생성을 검증한다.
# [한계] tool_gap으로 추출된 픽스처의 실제 대상 도구 소스 수정은 자동 수행하지 않으며 evolve 게이트를 통해 회귀 검증만 연결한다.

"""Counterexample triage engine, human invariant sign-off, and incident/fixture bridging."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from refactoring_domain.ledger import (
    APPROVAL_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    atomic_write_text,
    file_sha256,
    load_config,
    read_jsonl_file,
    resolve_invariants_path,
    write_json_file,
    write_jsonl_file,
)
from refactoring_domain.oracle import make_counterexample_id
from refactoring_domain.runtime import EXIT_FAIL, EXIT_USAGE, CliRuntimeError

VALID_TARGET_TOOLS = frozenset({"req-lint", "refactoring-mechanical", "refactoring-domain"})
_SAFE_SLUG_RE = re.compile(r"[^a-zA-Z0-9._-]+")


@dataclass(frozen=True)
class ResolveOptions:
    """Typed parameter object for counterexample triage disposition."""

    counterexample_id: str
    disposition: str
    req_id: str | None = None
    approver: str | None = None
    target_tool: str | None = None
    fixture_category: str = "false_negative_guard"
    out_dir: str | None = None
    note: str | None = None
    dry_run: bool = False


@dataclass(frozen=True)
class IncidentImportOptions:
    """Typed parameter object for importing a troubleshooting incident."""

    incident_file: str
    seed: int | None
    input_json: str
    expected_json: str | None = None
    pin_seed: bool = False
    dry_run: bool = False


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_triage_records(
    ledger_dir: Path,
    *,
    include_resolved: bool = False,
) -> list[dict[str, Any]]:
    """Return open (or all) counterexample triage records."""
    records = read_jsonl_file(ledger_dir / TRIAGE_FILE)
    if include_resolved:
        return records
    return [item for item in records if item.get("status") == "open"]


def approve_invariants(
    repo_root: Path,
    ledger_dir: Path,
    *,
    approver: str,
    note: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Record a human approval SHA-256 digest for the current invariants.md file."""
    if not approver.strip():
        raise CliRuntimeError(
            "APPROVER_REQUIRED",
            "사람 승인자(--approver) 이름이 비어 있습니다.",
            "--approver <이름> 옵션을 지정하십시오.",
            exit_code=EXIT_USAGE,
        )
    resolved_repo = repo_root.resolve()
    config = load_config(resolved_repo, ledger_dir, required=True)
    invariants_path = resolve_invariants_path(resolved_repo, ledger_dir, config)
    digest = file_sha256(invariants_path)
    if digest is None:
        raise CliRuntimeError(
            "INVARIANTS_MISSING",
            f"불변식 명세 파일을 찾을 수 없습니다: {invariants_path}",
            "'refactoring-domain init <repo>'로 invariants.md를 생성한 뒤 작성하십시오.",
            target=str(invariants_path),
            exit_code=EXIT_FAIL,
        )
    approval = {
        "schema_version": 1,
        "invariants_file": invariants_path.relative_to(resolved_repo).as_posix(),
        "invariants_sha256": digest,
        "approver": approver.strip(),
        "approved_at": _utc_now_iso(),
        "note": (note or "").strip() or None,
    }
    if not dry_run:
        write_json_file(ledger_dir / APPROVAL_FILE, approval)
    return approval


def _find_record_by_id(
    records: list[dict[str, Any]],
    counterexample_id: str,
) -> dict[str, Any]:
    for record in records:
        if record.get("id") == counterexample_id:
            return record
    raise CliRuntimeError(
        "COUNTEREXAMPLE_NOT_FOUND",
        f"반례 ID를 찾을 수 없습니다: {counterexample_id}",
        "'refactoring-domain triage list <repo>'로 유효한 반례 ID를 확인하십시오.",
        target=counterexample_id,
        exit_code=EXIT_USAGE,
    )


def _resolve_as_code_bug(
    ledger_dir: Path,
    records: list[dict[str, Any]],
    target_record: dict[str, Any],
    options: ResolveOptions,
) -> dict[str, Any]:
    seeds_path = ledger_dir / SEEDS_FILE
    seeds = read_jsonl_file(seeds_path)
    seed_entry = {
        "schema_version": 1,
        "id": options.counterexample_id,
        "verifier": target_record.get("verifier"),
        "seed": target_record.get("seed"),
        "input": target_record.get("input"),
        "expected": target_record.get("expected"),
        "incident_ref": target_record.get("incident_ref"),
        "note": (options.note or "").strip() or None,
    }
    already_pinned = any(item.get("id") == options.counterexample_id for item in seeds)
    if not already_pinned:
        seeds.append(seed_entry)
    target_record["status"] = "code_bug"
    target_record["note"] = (options.note or "").strip() or None
    if not options.dry_run:
        write_jsonl_file(seeds_path, seeds)
        write_jsonl_file(ledger_dir / TRIAGE_FILE, records)
    return {
        "counterexample": target_record,
        "seed_pinned": not already_pinned,
        "seeds_file": str(seeds_path),
    }


def _resolve_as_spec_gap(
    repo_root: Path,
    ledger_dir: Path,
    records: list[dict[str, Any]],
    target_record: dict[str, Any],
    options: ResolveOptions,
) -> dict[str, Any]:
    if not options.req_id or not options.req_id.strip():
        raise CliRuntimeError(
            "REQ_ID_REQUIRED",
            "spec_gap 분류에는 갱신된 요구사항·불변식 식별자(--req-id)가 필수입니다.",
            "invariants.md에 요구사항/불변식 ID(예: INV-001, FR-004)를 추가한 뒤 --req-id로 지정하십시오.",
            target=options.counterexample_id,
            exit_code=EXIT_USAGE,
        )
    if not options.approver or not options.approver.strip():
        raise CliRuntimeError(
            "APPROVER_REQUIRED",
            "spec_gap 분류에는 사람 승인자(--approver)가 필수입니다.",
            "명세 변경을 검토한 사람 승인자 이름을 --approver로 지정하십시오.",
            target=options.counterexample_id,
            exit_code=EXIT_USAGE,
        )
    config = load_config(repo_root, ledger_dir, required=True)
    invariants_path = resolve_invariants_path(repo_root, ledger_dir, config)
    digest = file_sha256(invariants_path)
    if digest is None:
        raise CliRuntimeError(
            "INVARIANTS_MISSING",
            f"불변식 명세 파일이 없습니다: {invariants_path}",
            "먼저 invariants.md를 생성하고 --req-id 항목을 기록하십시오.",
            target=str(invariants_path),
            exit_code=EXIT_FAIL,
        )
    req_identifier = options.req_id.strip()
    if req_identifier not in invariants_path.read_text(encoding="utf-8"):
        raise CliRuntimeError(
            "REQ_ID_NOT_IN_INVARIANTS",
            f"지정한 식별자 '{req_identifier}'가 {invariants_path.name} 안에 존재하지 않습니다.",
            f"{invariants_path}에 '{req_identifier}' 항목을 먼저 반영한 뒤 spec_gap으로 분류하십시오.",
            target=str(invariants_path),
            exit_code=EXIT_FAIL,
        )
    target_record["status"] = "spec_gap"
    target_record["req_id"] = req_identifier
    target_record["approver"] = options.approver.strip()
    target_record["invariants_sha256"] = digest
    target_record["note"] = (options.note or "").strip() or None
    if not options.dry_run:
        write_jsonl_file(ledger_dir / TRIAGE_FILE, records)
        approve_invariants(
            repo_root,
            ledger_dir,
            approver=options.approver.strip(),
            note=f"spec_gap:{options.counterexample_id}:{req_identifier}",
            dry_run=False,
        )
    return {"counterexample": target_record, "invariants_sha256": digest}


def _resolve_as_tool_gap(
    repo_root: Path,
    ledger_dir: Path,
    records: list[dict[str, Any]],
    target_record: dict[str, Any],
    options: ResolveOptions,
) -> dict[str, Any]:
    if not options.target_tool or options.target_tool not in VALID_TARGET_TOOLS:
        raise CliRuntimeError(
            "INVALID_TARGET_TOOL",
            f"tool_gap 분류에는 유효한 대상 도구(--target-tool)가 필요합니다: {sorted(VALID_TARGET_TOOLS)}",
            "--target-tool req-lint|refactoring-mechanical|refactoring-domain 중 하나를 지정하십시오.",
            target=str(options.target_tool),
            exit_code=EXIT_USAGE,
        )
    fixture_id = _SAFE_SLUG_RE.sub(
        "-", f"{options.target_tool}-{options.counterexample_id}"
    ).strip("-")
    base_output = (
        Path(options.out_dir).expanduser().resolve()
        if options.out_dir
        else (ledger_dir / "tool-fixtures" / options.target_tool)
    )
    fixture_dir = base_output / fixture_id
    manifest = _build_tool_gap_fixture(
        fixture_id=fixture_id,
        target_tool=options.target_tool,
        category=options.fixture_category,
        source_repo=repo_root.name,
        counterexample=target_record,
        note=(options.note or "").strip() or "실전 실행 중 추출된 도구 개선 회귀 픽스처",
    )
    target_record["status"] = "tool_gap"
    target_record["target_tool"] = options.target_tool
    target_record["fixture_path"] = str(fixture_dir)
    target_record["note"] = (options.note or "").strip() or None
    if not options.dry_run:
        (fixture_dir / "input").mkdir(parents=True, exist_ok=True)
        write_json_file(fixture_dir / "fixture.json", manifest)
        atomic_write_text(
            fixture_dir / "input" / "counterexample.json",
            json.dumps(target_record, ensure_ascii=False, indent=2) + "\n",
        )
        write_jsonl_file(ledger_dir / TRIAGE_FILE, records)
    return {
        "counterexample": target_record,
        "fixture_dir": str(fixture_dir),
        "manifest": manifest,
    }


def resolve_counterexample(
    repo_root: Path,
    ledger_dir: Path,
    options: ResolveOptions,
) -> dict[str, Any]:
    """Close an open counterexample as code_bug, spec_gap, or tool_gap."""
    records = read_jsonl_file(ledger_dir / TRIAGE_FILE)
    target_record = _find_record_by_id(records, options.counterexample_id)
    if options.disposition == "code_bug":
        return _resolve_as_code_bug(ledger_dir, records, target_record, options)
    if options.disposition == "spec_gap":
        return _resolve_as_spec_gap(repo_root, ledger_dir, records, target_record, options)
    if options.disposition == "tool_gap":
        return _resolve_as_tool_gap(repo_root, ledger_dir, records, target_record, options)
    raise CliRuntimeError(
        "INVALID_DISPOSITION",
        f"지원하지 않는 반례 분류입니다: {options.disposition}",
        "--as code_bug|spec_gap|tool_gap 중 하나를 지정하십시오.",
        target=options.disposition,
        exit_code=EXIT_USAGE,
    )


def _build_tool_gap_fixture(
    *,
    fixture_id: str,
    target_tool: str,
    category: str,
    source_repo: str,
    counterexample: dict[str, Any],
    note: str,
) -> dict[str, Any]:
    """Generate a runnable regression fixture manifest for the target workspace tool."""
    if target_tool == "req-lint":
        command = ["{req-lint}", "check", "{fixture_dir}/input/sample.md", "--format", "json"]
    elif target_tool == "refactoring-mechanical":
        command = ["{refactoring-mechanical}", "scan", "{fixture_dir}/input", "--stateless", "--json"]
    else:
        command = ["{refactoring-domain}", "probe", "{fixture_dir}/input", "--skip-git", "--json"]
    return {
        "schema_version": 1,
        "id": fixture_id,
        "target_tool": target_tool,
        "category": category,
        "description": note,
        "source_repo": source_repo,
        "source_counterexample_id": counterexample.get("id"),
        "command": command,
        "expect_exit": 0,
        "expect_verdict": "PASS",
        "timeout_sec": 30,
    }


def _parse_json_option(raw_text: str, *, code: str, flag_name: str) -> Any:
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise CliRuntimeError(
            code,
            f"{flag_name} 파싱 실패: {exc}",
            "유효한 JSON 값을 전달하십시오.",
            exit_code=EXIT_USAGE,
        ) from exc


def _persist_incident_records(
    ledger_dir: Path,
    counterexample: dict[str, Any],
    incident_name: str,
    options: IncidentImportOptions,
) -> None:
    triage_path = ledger_dir / TRIAGE_FILE
    records = read_jsonl_file(triage_path)
    counterexample_id = counterexample["id"]
    if not any(item.get("id") == counterexample_id for item in records):
        records.append(counterexample)

    seeds_path = ledger_dir / SEEDS_FILE
    seeds = read_jsonl_file(seeds_path)
    if options.pin_seed and not any(item.get("id") == counterexample_id for item in seeds):
        seeds.append(
            {
                "schema_version": 1,
                "id": counterexample_id,
                "verifier": "troubleshooting_incident",
                "seed": options.seed,
                "input": counterexample["input"],
                "expected": counterexample["expected"],
                "incident_ref": counterexample["incident_ref"],
                "note": f"imported from {incident_name}",
            }
        )
    if not options.dry_run:
        write_jsonl_file(triage_path, records)
        if options.pin_seed:
            write_jsonl_file(seeds_path, seeds)


def import_incident(
    repo_root: Path,
    ledger_dir: Path,
    options: IncidentImportOptions,
) -> dict[str, Any]:
    """Import a troubleshooting incident record into triage.jsonl (and optionally seeds.jsonl)."""
    _ = repo_root
    incident_path = Path(options.incident_file).expanduser().resolve()
    if not incident_path.is_file() or incident_path.name.endswith(".bak"):
        raise CliRuntimeError(
            "INCIDENT_FILE_INVALID",
            f"유효한 troubleshooting 사고 문서를 찾을 수 없습니다: {options.incident_file}",
            "존재하는 troubleshooting-N.md 경로를 지정하십시오.",
            target=options.incident_file,
            exit_code=EXIT_USAGE,
        )
    parsed_input = _parse_json_option(
        options.input_json, code="INVALID_INPUT_JSON", flag_name="--input-json"
    )
    parsed_expected = (
        _parse_json_option(
            options.expected_json, code="INVALID_EXPECTED_JSON", flag_name="--expected-json"
        )
        if options.expected_json is not None
        else None
    )
    incident_sha = file_sha256(incident_path)
    counterexample_id = make_counterexample_id(
        "troubleshooting_incident", options.seed, parsed_input
    )
    counterexample = {
        "schema_version": 1,
        "id": counterexample_id,
        "status": "code_bug" if options.pin_seed else "open",
        "verifier": "troubleshooting_incident",
        "summary": f"운영 사고 편입({incident_path.name})",
        "seed": options.seed,
        "input": parsed_input,
        "expected": parsed_expected,
        "actual": None,
        "incident_ref": f"{incident_path.name}@{incident_sha[:12] if incident_sha else 'unknown'}",
    }
    _persist_incident_records(ledger_dir, counterexample, incident_path.name, options)
    return {"counterexample": counterexample, "pinned_to_seeds": options.pin_seed}
