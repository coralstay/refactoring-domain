# ---
# title: refactoring-domain-ledger
# description: 대상 저장소 .refactoring-domain/ 영구 원장(config.json · invariants.md 해시 · seeds.jsonl · triage.jsonl · approval.json · last_run.json) 및 Git 작업 트리 지문 관리
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 반례 주도 수렴 루프의 모든 상태(고정 시드, 반례 분류, 사람 불변식 승인 해시, 최근 검증 실행 지문)를 원자적이고 결정론적인 JSON/JSONL 파일로 읽고 써야 재현성과 무결성이 보장된다.
# [동작] 대상 저장소 경로와 레저 디렉터리를 받아 설정·시드·트리아지·승인·최근 실행 기록의 읽기/원자적 쓰기 및 현재 저장소 트리 지문(SHA-256) 계산을 수행한다.
# [확인] tests/test_loop_e2e.py에서 시드 중복 방지, 승인 해시 불일치 탐지, 코드 변경 후 트리 지문 변화 탐지를 검증한다.
# [한계] 동시 다중 프로세스 쓰기 잠금은 제공하지 않으므로 동일 저장소에서 run/triage를 병렬 실행하지 않아야 한다.

"""Persistent .refactoring-domain ledger storage and repository tree fingerprinting."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path
from typing import Any

from refactoring_domain.runtime import EXIT_FAIL, EXIT_USAGE, CliRuntimeError, sha256_bytes

LEDGER_DIR_NAME = ".refactoring-domain"
CONFIG_FILE = "config.json"
INVARIANTS_FILE = "invariants.md"
SEEDS_FILE = "seeds.jsonl"
TRIAGE_FILE = "triage.jsonl"
APPROVAL_FILE = "approval.json"
LAST_RUN_FILE = "last_run.json"

EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".refactoring-domain",
        ".refactoring-mechanical",
        ".hypothesis",
        ".pytest_cache",
        ".ruff_cache",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "target",
        "build",
        "dist",
        "references",
        "oss-src",
        "ref",
        "official-docs",
        "contents",
        "content_data",
    }
)


def is_quarantined_path(path: Path) -> bool:
    """Return True if any path segment is a *.bak quarantine entry or excluded directory."""
    for part in path.parts:
        if part.endswith(".bak") or part in EXCLUDED_DIRS:
            return True
    return False


def resolve_repo_root(repo_arg: str) -> Path:
    """Validate and resolve a target repository path."""
    path = Path(repo_arg).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise CliRuntimeError(
            "REPO_NOT_FOUND",
            f"대상 저장소 디렉터리를 찾을 수 없습니다: {repo_arg}",
            "존재하는 디렉터리 경로를 전달하십시오.",
            target=repo_arg,
            exit_code=EXIT_USAGE,
        )
    if path.name.endswith(".bak"):
        raise CliRuntimeError(
            "QUARANTINED_TARGET",
            "격리 백업(*.bak) 경로는 대상으로 지정할 수 없습니다.",
            "정상 저장소 경로를 지정하십시오.",
            target=str(path),
            exit_code=EXIT_USAGE,
        )
    return path


def ledger_dir_for(repo_root: Path, custom_dir: str | None = None) -> Path:
    """Return the .refactoring-domain directory path for a target repository."""
    if custom_dir:
        return Path(custom_dir).expanduser().resolve()
    return repo_root / LEDGER_DIR_NAME


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text to disk via temp file replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    temp_path.write_text(content, encoding="utf-8")
    os.replace(temp_path, path)


def read_json_file(path: Path, *, required: bool = False) -> dict[str, Any] | None:
    """Read a JSON object file safely."""
    if not path.exists():
        if required:
            raise CliRuntimeError(
                "LEDGER_FILE_MISSING",
                f"필수 원장 파일이 없습니다: {path.name}",
                "먼저 'refactoring-domain init <repo>'를 실행해 초기 원장을 생성하십시오.",
                target=str(path),
                exit_code=EXIT_FAIL,
            )
        return None
    try:
        parsed = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CliRuntimeError(
            "LEDGER_JSON_INVALID",
            f"원장 JSON 파일 파싱에 실패했습니다: {path.name} ({exc})",
            "손상된 JSON 구문을 수정하거나 백업에서 복구하십시오.",
            target=str(path),
            exit_code=EXIT_FAIL,
        ) from exc
    if not isinstance(parsed, dict):
        raise CliRuntimeError(
            "LEDGER_JSON_TYPE_ERROR",
            f"원장 JSON 최상위는 객체여야 합니다: {path.name}",
            "JSON 객체 형식으로 교정하십시오.",
            target=str(path),
            exit_code=EXIT_FAIL,
        )
    return parsed


def write_json_file(path: Path, data: dict[str, Any]) -> None:
    """Write a formatted UTF-8 JSON object file atomically."""
    atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read_jsonl_file(path: Path) -> list[dict[str, Any]]:
    """Read newline-delimited JSON objects, ignoring blank lines."""
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for lineno, raw_line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CliRuntimeError(
                "LEDGER_JSONL_INVALID",
                f"{path.name}:{lineno} 줄의 JSONL 파싱에 실패했습니다 ({exc}).",
                "해당 줄의 JSON 구문을 교정하십시오.",
                target=f"{path}:{lineno}",
                exit_code=EXIT_FAIL,
            ) from exc
        if not isinstance(parsed, dict):
            raise CliRuntimeError(
                "LEDGER_JSONL_TYPE_ERROR",
                f"{path.name}:{lineno} 줄은 JSON 객체여야 합니다.",
                "JSON 객체 형식으로 교정하십시오.",
                target=f"{path}:{lineno}",
                exit_code=EXIT_FAIL,
            )
        records.append(parsed)
    return records


def write_jsonl_file(path: Path, records: list[dict[str, Any]]) -> None:
    """Write newline-delimited JSON objects atomically."""
    lines = [json.dumps(item, ensure_ascii=False, sort_keys=True) for item in records]
    content = ("\n".join(lines) + "\n") if lines else ""
    atomic_write_text(path, content)


def load_config(repo_root: Path, ledger_dir: Path, *, required: bool = False) -> dict[str, Any]:
    """Load config.json or return sensible defaults when optional."""
    config_path = ledger_dir / CONFIG_FILE
    data = read_json_file(config_path, required=required)
    if data is None:
        return {
            "schema_version": 1,
            "domain_paths": [],
            "req_file": None,
            "invariants_file": f"{LEDGER_DIR_NAME}/{INVARIANTS_FILE}",
            "require_human_approval": True,
            "max_impurities": 0,
            "differential_oracle": None,
            "verifiers": [],
        }
    return data


def resolve_invariants_path(repo_root: Path, ledger_dir: Path, config: dict[str, Any]) -> Path:
    """Resolve the configured invariants markdown file within the repository."""
    resolved_repo = repo_root.resolve()
    relative_setting = config.get("invariants_file")
    if isinstance(relative_setting, str) and relative_setting.strip():
        candidate = (resolved_repo / relative_setting).resolve()
        try:
            candidate.relative_to(resolved_repo)
            return candidate
        except ValueError as exc:
            raise CliRuntimeError(
                "INVARIANTS_OUTSIDE_REPO",
                "invariants_file 경로가 대상 저장소 바깥을 가리킵니다.",
                "저장소 내부 상대 경로로 invariants_file을 지정하십시오.",
                target=relative_setting,
                exit_code=EXIT_FAIL,
            ) from exc
    return (ledger_dir / INVARIANTS_FILE).resolve()


def file_sha256(path: Path) -> str | None:
    """Return SHA-256 hex digest of a file, or None if missing."""
    if not path.exists() or not path.is_file() or path.is_symlink():
        return None
    return sha256_bytes(path.read_bytes())


def _collect_repo_files(repo_root: Path) -> list[Path]:
    """Collect non-quarantined, non-symlink relative paths under repo_root."""
    relative_files: list[Path] = []
    for root, dirs, files in os.walk(repo_root, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in EXCLUDED_DIRS
            and not name.endswith(".bak")
            and not (root_path / name).is_symlink()
        )
        for filename in sorted(files):
            if filename.endswith(".bak"):
                continue
            file_path = root_path / filename
            if file_path.is_symlink() or not file_path.is_file():
                continue
            relative = file_path.relative_to(repo_root)
            if not is_quarantined_path(relative):
                relative_files.append(relative)
    return sorted(relative_files)


def compute_repo_fingerprint(repo_root: Path) -> str:
    """Compute a deterministic SHA-256 fingerprint of non-excluded repository files + Git HEAD."""
    resolved_repo = repo_root.resolve()
    hasher = hashlib.sha256()
    git_head = _read_git_head(resolved_repo)
    hasher.update(f"HEAD:{git_head}\n".encode())

    for relative in _collect_repo_files(resolved_repo):
        file_path = resolved_repo / relative
        hasher.update(f"F:{relative.as_posix()}\n".encode())
        try:
            hasher.update(sha256_bytes(file_path.read_bytes()).encode("ascii"))
        except OSError:
            hasher.update(b"UNREADABLE")
        hasher.update(b"\n")
    return hasher.hexdigest()


def _read_git_head(repo_root: Path) -> str:
    """Read current Git HEAD commit hash if inside a Git repository."""
    if not (repo_root / ".git").exists():
        return "NO_GIT"
    try:
        process = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "GIT_ERROR"
    return process.stdout.strip() if process.returncode == 0 else "UNBORN"
