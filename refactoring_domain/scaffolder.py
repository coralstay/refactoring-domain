# ---
# title: refactoring-domain-scaffolder
# description: 대상 저장소에 .refactoring-domain/ 영구 원장(config.json·invariants.md·seeds.jsonl·triage.jsonl)과 보편 정형/차분 템플릿 배치(init)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 어느 저장소에서나 동일한 구조로 반례 주도 도메인 리팩토링 루프를 즉시 시작할 수 있도록 초기 원장과 업종 중립 템플릿을 비파괴적으로 배치한다.
# [동작] 기존 파일은 덮어쓰지 않고(--force 지정 시에만 덮어쓰기) .refactoring-domain/ 4종 파일과 선택된 보편 템플릿(tla·quint·alloy·lean4·z3·oracle)을 복사한다.
# [확인] tests/test_loop_e2e.py에서 init 실행 후 파일 생성, 중복 실행 시 기존 시드·승인 파일 보호, --dry-run 무변경 동작을 검증한다.
# [한계] 대상 저장소의 언어별 실제 어댑터 연결 명령(reference_cmd/candidate_cmd)은 저장소 구조에 맞게 사용자가 config.json에 지정한다.

"""Non-destructive initializer (`init`) deploying .refactoring-domain/ ledger and universal templates."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from refactoring_domain.ledger import (
    CONFIG_FILE,
    INVARIANTS_FILE,
    LEDGER_DIR_NAME,
    SEEDS_FILE,
    TRIAGE_FILE,
    atomic_write_text,
    write_json_file,
)

TEMPLATE_FILES: dict[str, tuple[tuple[str, str], ...]] = {
    "tla": (("spec.tla", "specs/spec.tla"), ("spec.cfg", "specs/spec.cfg")),
    "quint": (("spec.qnt", "specs/spec.qnt"),),
    "alloy": (("model.als", "specs/model.als"),),
    "lean4": (("Oracle.lean", "specs/Oracle.lean"),),
    "z3": (("equiv_z3.py", "specs/equiv_z3.py"),),
    "oracle": (("diff_adapter.py", "specs/diff_adapter.py"),),
}


def templates_root() -> Path:
    """Return the path to the bundled domain-agnostic templates directory."""
    return Path(__file__).resolve().parent.parent / "templates"


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _display_path(path: Path, repo_root: Path) -> str:
    if _is_inside(path, repo_root):
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    return str(path)


def _apply_planned_write(
    repo_root: Path,
    target_path: Path,
    *,
    content: str | None = None,
    json_data: dict[str, Any] | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    exists = target_path.exists()
    label = _display_path(target_path, repo_root)
    if exists and not force:
        return {"kind": "init_file", "path": label, "action": "kept_existing"}
    action = "overwritten" if exists else "created"
    if not dry_run:
        if json_data is not None:
            write_json_file(target_path, json_data)
        elif content is not None:
            atomic_write_text(target_path, content)
    return {
        "kind": "init_file",
        "path": label,
        "action": f"would_{action}" if dry_run else action,
    }


def _copy_template_group(
    repo_root: Path,
    ledger_dir: Path,
    template_dir: Path,
    file_pairs: tuple[tuple[str, str], ...],
    *,
    force: bool,
    dry_run: bool,
) -> list[dict[str, Any]]:
    group_actions: list[dict[str, Any]] = []
    for source_name, relative_dest in file_pairs:
        source_path = template_dir / source_name
        if not source_path.is_file():
            continue
        group_actions.append(
            _apply_planned_write(
                repo_root,
                ledger_dir / relative_dest,
                content=source_path.read_text(encoding="utf-8"),
                force=force,
                dry_run=dry_run,
            )
        )
    return group_actions


def _collect_template_writes(
    repo_root: Path,
    ledger_dir: Path,
    requested: list[str],
    *,
    force: bool,
    dry_run: bool,
) -> list[dict[str, Any]]:
    template_dir = templates_root()
    actions: list[dict[str, Any]] = []
    for key in requested:
        file_pairs = TEMPLATE_FILES.get(key)
        if not file_pairs:
            continue
        actions.extend(
            _copy_template_group(
                repo_root,
                ledger_dir,
                template_dir,
                file_pairs,
                force=force,
                dry_run=dry_run,
            )
        )
    return actions


def init_repository(
    repo_root: Path,
    ledger_dir: Path,
    *,
    domain_paths: list[str] | None = None,
    with_templates: list[str] | None = None,
    force: bool = False,
    dry_run: bool = False,
) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    """Initialize .refactoring-domain/ persistent ledger files and optional universal templates."""
    template_dir = templates_root()
    default_config: dict[str, Any] = {
        "schema_version": 1,
        "domain_paths": list(domain_paths or []),
        "req_file": None,
        "invariants_file": f"{LEDGER_DIR_NAME}/{INVARIANTS_FILE}",
        "require_human_approval": True,
        "max_impurities": 0,
        "differential_oracle": None,
        "verifiers": [],
    }
    invariants_template = template_dir / "invariants.md"
    invariants_content = (
        invariants_template.read_text(encoding="utf-8")
        if invariants_template.is_file()
        else "# Domain Invariants\n\n- INV-001: Define your core invariant.\n"
    )
    requested = list(with_templates or [])
    if "all" in requested:
        requested = list(TEMPLATE_FILES.keys())

    actions = [
        _apply_planned_write(
            repo_root, ledger_dir / CONFIG_FILE, json_data=default_config, force=force, dry_run=dry_run
        ),
        _apply_planned_write(
            repo_root, ledger_dir / INVARIANTS_FILE, content=invariants_content, force=force, dry_run=dry_run
        ),
        _apply_planned_write(
            repo_root, ledger_dir / SEEDS_FILE, content="", force=force, dry_run=dry_run
        ),
        _apply_planned_write(
            repo_root, ledger_dir / TRIAGE_FILE, content="", force=force, dry_run=dry_run
        ),
    ]
    actions.extend(
        _collect_template_writes(repo_root, ledger_dir, requested, force=force, dry_run=dry_run)
    )

    created = sum(1 for item in actions if item["action"] in {"created", "overwritten"})
    kept = sum(1 for item in actions if item["action"] == "kept_existing")
    summary = {
        "repo": str(repo_root),
        "ledger_dir": str(ledger_dir),
        "dry_run": dry_run,
        "files_written": created,
        "files_kept": kept,
        "templates_requested": requested,
    }
    return "PASS", summary, actions
