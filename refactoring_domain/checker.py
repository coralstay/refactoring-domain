# ---
# title: refactoring-domain-checker
# description: 반례 주도 루프의 상태 기반 수렴 판정 게이트(CONV-01~CONV-06: open 0건 · 사람 승인 해시 · 고정 시드 통과 · Git 트리 신선도 · 비결정성 순수성 · spec_gap 추적성)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 직선 절차 순서 대신 대상 저장소의 실제 수렴 상태(미분류 반례 0건, 최신 트리 검증 일치, 사람 승인 해시 일치, 순수 도메인 경계 유지)를 결정론적으로 판정한다.
# [동작] .refactoring-domain/ 원장과 현재 저장소 트리 지문·오염 스캔 결과를 대조해 CONV-01~CONV-06 6개 불변식 판정 결과를 반환한다.
# [확인] tests/test_loop_e2e.py에서 open 반례 차단, 코드 수정 후 stale 차단, invariants.md 변조 시 승인 불일치 차단, 수렴 완료 시 통과(0)를 검증한다.
# [한계] 최근 run 시점의 외부 검증기 결과를 현재 작업 트리 지문과 대조해 신뢰하므로 외부 호스트 환경 변경 자체는 별도 run 재실행으로 확인한다.

"""State-based convergence gate (CONV-01..CONV-06) for refactoring-domain."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from refactoring_domain.ledger import (
    APPROVAL_FILE,
    LAST_RUN_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    compute_repo_fingerprint,
    file_sha256,
    load_config,
    read_json_file,
    read_jsonl_file,
    resolve_invariants_path,
)
from refactoring_domain.models import CheckItem
from refactoring_domain.probe import probe_repository


def _check_open_counterexamples(open_items: list[dict[str, Any]]) -> CheckItem:
    if not open_items:
        return CheckItem("CONV-01", "PASS", "미분류(open) 반례 0건.")
    preview_ids = ", ".join(str(item.get("id")) for item in open_items[:5])
    return CheckItem(
        "CONV-01",
        "FAIL",
        f"미분류(open) 반례가 {len(open_items)}건 남아 있습니다 ({preview_ids}).",
        "refactoring-domain triage resolve <repo> --id <ID> --as code_bug|spec_gap|tool_gap으로 모든 반례를 종결하십시오.",
    )


def _check_human_approval(
    invariants_path: Path,
    invariants_sha: str | None,
    approval: dict[str, Any] | None,
    *,
    required: bool,
) -> CheckItem:
    if invariants_sha is None:
        return CheckItem(
            "CONV-02",
            "FAIL" if required else "WARN",
            f"불변식 명세 파일이 없습니다: {invariants_path.name}",
            "refactoring-domain init <repo> 후 invariants.md를 작성하고 사람 승인을 기록하십시오.",
        )
    if approval is None:
        return CheckItem(
            "CONV-02",
            "FAIL" if required else "WARN",
            "invariants.md에 대한 사람 승인 기록(approval.json)이 없습니다.",
            "refactoring-domain triage approve-spec <repo> --approver <이름>으로 불변식 승인을 봉인하십시오.",
        )
    if approval.get("invariants_sha256") != invariants_sha:
        return CheckItem(
            "CONV-02",
            "FAIL",
            "invariants.md 내용이 마지막 사람 승인 시점 이후 변경되어 SHA-256이 불일치합니다.",
            "변경된 불변식을 사람이 검토한 뒤 refactoring-domain triage approve-spec <repo> --approver <이름>으로 재승인하십시오.",
        )
    return CheckItem(
        "CONV-02",
        "PASS",
        f"invariants.md 사람 승인 SHA-256 일치 (approver={approval.get('approver')}).",
    )


def _check_pinned_seeds(
    triage_records: list[dict[str, Any]],
    seeds: list[dict[str, Any]],
) -> CheckItem:
    seed_ids = {item.get("id") for item in seeds}
    unpinned = [
        str(record.get("id"))
        for record in triage_records
        if record.get("status") == "code_bug" and record.get("id") not in seed_ids
    ]
    if unpinned:
        return CheckItem(
            "CONV-03",
            "FAIL",
            f"code_bug로 분류되었으나 seeds.jsonl에 고정되지 않은 항목이 {len(unpinned)}건 있습니다.",
            "triage resolve --as code_bug로 시드를 seeds.jsonl에 영구 승격하십시오.",
        )
    return CheckItem(
        "CONV-03",
        "PASS",
        f"영구 회귀 시드 원장 무결성 일치 (고정 시드 {len(seeds)}건).",
    )


def _check_last_run(
    last_run: dict[str, Any] | None,
    current_fingerprint: str,
) -> CheckItem:
    if last_run is None:
        return CheckItem(
            "CONV-04",
            "FAIL",
            "최근 검증 실행 기록(last_run.json)이 없습니다.",
            "refactoring-domain run <repo>를 실행해 시드·오라클·검증기를 수행하십시오.",
        )
    run_verdict = last_run.get("verdict")
    run_summary = last_run.get("summary", {})
    last_run_fingerprint = (
        run_summary.get("repo_fingerprint") if isinstance(run_summary, dict) else None
    )
    if last_run_fingerprint != current_fingerprint:
        return CheckItem(
            "CONV-04",
            "FAIL",
            "최근 run 이후 저장소 파일이 변경되어 검증 결과가 만료(stale)되었습니다.",
            "현재 코드 상태에서 refactoring-domain run <repo>를 다시 실행하십시오.",
        )
    if run_verdict != "PASS":
        return CheckItem(
            "CONV-04",
            "FAIL",
            f"최근 run 판정이 통과가 아닙니다 (verdict={run_verdict}).",
            "실패 원인을 수정하고 refactoring-domain run <repo> 통과를 확보하십시오.",
        )
    return CheckItem(
        "CONV-04",
        "PASS",
        f"현재 작업 트리 지문({current_fingerprint[:12]})에 대한 최근 run 통과 일치.",
    )


def _check_purity(impurity_count: int, max_impurities: int) -> CheckItem:
    if impurity_count > max_impurities:
        return CheckItem(
            "CONV-05",
            "FAIL",
            f"도메인 코어 비결정성 오염이 상한({max_impurities})을 초과했습니다 (현재 {impurity_count}건).",
            "refactoring-domain probe <repo>에서 지적된 시각·난수·입출력·전역 의존을 명령형 셸로 분리하십시오.",
        )
    return CheckItem(
        "CONV-05",
        "PASS",
        f"도메인 코어 비결정성 오염 기준 충족 ({impurity_count}/{max_impurities}건).",
    )


def _check_spec_traceability(
    triage_records: list[dict[str, Any]],
    invariants_text: str,
) -> CheckItem:
    broken_specs = [
        f"{record.get('id')}:{record.get('req_id')}"
        for record in triage_records
        if record.get("status") == "spec_gap"
        and (not record.get("req_id") or str(record.get("req_id")) not in invariants_text)
    ]
    if broken_specs:
        return CheckItem(
            "CONV-06",
            "FAIL",
            f"invariants.md에서 찾을 수 없는 spec_gap 식별자가 있습니다: {', '.join(broken_specs)}",
            "누락된 요구사항·불변식 ID를 invariants.md에 복원하고 재승인하십시오.",
        )
    return CheckItem("CONV-06", "PASS", "spec_gap 요구사항·불변식 추적성 일치.")


def _summarize_checks(
    repo_root: Path,
    current_fingerprint: str,
    checks: list[CheckItem],
    *,
    open_count: int,
    seed_count: int,
    impurity_count: int,
    strict: bool,
) -> tuple[str, dict[str, Any]]:
    passed_count = len([item for item in checks if item.status == "PASS"])
    warn_count = len([item for item in checks if item.status == "WARN"])
    failed_count = len([item for item in checks if item.status == "FAIL"])
    if failed_count > 0 or (strict and warn_count > 0):
        verdict = "FAIL"
    elif warn_count > 0:
        verdict = "WARN"
    else:
        verdict = "PASS"
    summary = {
        "repo": str(repo_root),
        "repo_fingerprint": current_fingerprint,
        "checks_total": len(checks),
        "checks_passed": passed_count,
        "checks_warned": warn_count,
        "checks_failed": failed_count,
        "open_counterexamples": open_count,
        "pinned_seeds": seed_count,
        "impurity_count": impurity_count,
    }
    return verdict, summary


def check_convergence(
    repo_root: Path,
    ledger_dir: Path,
    *,
    strict: bool = False,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Evaluate all 6 state-based convergence invariants for a repository."""
    config = load_config(repo_root, ledger_dir, required=True)
    triage_records = read_jsonl_file(ledger_dir / TRIAGE_FILE)
    seeds = read_jsonl_file(ledger_dir / SEEDS_FILE)
    approval = read_json_file(ledger_dir / APPROVAL_FILE, required=False)
    last_run = read_json_file(ledger_dir / LAST_RUN_FILE, required=False)

    invariants_path = resolve_invariants_path(repo_root, ledger_dir, config)
    invariants_sha = file_sha256(invariants_path)
    invariants_text = invariants_path.read_text(encoding="utf-8") if invariants_sha else ""

    open_items = [item for item in triage_records if item.get("status") == "open"]
    current_fingerprint = compute_repo_fingerprint(repo_root)
    probe = probe_repository(repo_root, ledger_dir, skip_git=True)
    max_impurities = 0 if strict else int(config.get("max_impurities", 0))
    require_approval = bool(config.get("require_human_approval", True)) or strict

    checks = [
        _check_open_counterexamples(open_items),
        _check_human_approval(
            invariants_path, invariants_sha, approval, required=require_approval
        ),
        _check_pinned_seeds(triage_records, seeds),
        _check_last_run(last_run, current_fingerprint),
        _check_purity(len(probe.impurities), max_impurities),
        _check_spec_traceability(triage_records, invariants_text),
    ]
    verdict, summary = _summarize_checks(
        repo_root,
        current_fingerprint,
        checks,
        open_count=len(open_items),
        seed_count=len(seeds),
        impurity_count=len(probe.impurities),
        strict=strict,
    )
    return verdict, summary, [item.to_dict() for item in checks]
