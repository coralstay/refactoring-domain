# ---
# title: refactoring-domain-probe
# description: 도메인 코어 비결정성 5요소 정적 스캐너(Python AST · 다언어 패턴), Git 시간적 결합도 분석기, 호스트 보편 검증 도구 탐지기
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 100% 시드 재현 가능 경계를 깨뜨리는 비결정성 5요소(시각·난수/UUID·외부 입출력·전역 환경·비결정 순회)와 본질적 응집을 드러내는 Git 공변경 군집을 읽기 전용으로 계측한다.
# [동작] 대상 저장소의 도메인 경로를 스캔해 NONDET-01~05 오염 항목, Git 이력 시간적 결합도 쌍, 호스트 보편 도구(TLA+·Alloy·Lean 4·Z3·속성/변이/경계 도구) 가용성을 ProbeReport로 반환한다.
# [확인] tests/test_probe.py에서 Python AST·다언어 패턴 탐지, 임시 Git 저장소 공변경 계산, *.bak 및 심볼릭 링크 배제를 검증한다.
# [한계] Python 외 언어는 1차 정적 정규식 휴리스틱을 사용하므로 타입 기반 정밀 의존성 판정은 언어별 아키텍처 적합성 도구와 병행한다.

"""Repository probe: domain-core non-determinism scanner, Git temporal coupling, and host tools."""

from __future__ import annotations

import ast
import importlib.util
import os
import re
import shutil
import subprocess
from collections import Counter
from itertools import combinations
from pathlib import Path

from refactoring_domain.ledger import EXCLUDED_DIRS, is_quarantined_path, load_config
from refactoring_domain.models import CouplingPair, ImpurityFinding, ProbeReport, ToolAvailability

_TEST_DIR_NAMES = frozenset({"tests", "test", "__tests__", "spec", "specs", "fixtures", "corpus"})
_DOMAIN_HINT_NAMES = frozenset({"domain", "core", "model", "models", "policies", "rules"})
_TEXT_EXTS = frozenset(
    {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".kts", ".rs", ".go", ".cs", ".swift"}
)

_PY_CLOCK_ATTRS = frozenset(
    {
        ("datetime", "now"),
        ("datetime", "utcnow"),
        ("datetime", "today"),
        ("date", "today"),
        ("time", "time"),
        ("time", "time_ns"),
        ("time", "monotonic"),
        ("time", "monotonic_ns"),
        ("time", "perf_counter"),
        ("time", "sleep"),
    }
)
_PY_RANDOM_MODS = frozenset({"random", "secrets"})
_PY_RANDOM_ATTRS = frozenset({("os", "urandom"), ("uuid", "uuid1"), ("uuid", "uuid4")})
_PY_IO_IMPORTS = frozenset(
    {
        "socket",
        "http",
        "urllib",
        "requests",
        "httpx",
        "aiohttp",
        "psycopg",
        "psycopg2",
        "asyncpg",
        "sqlalchemy",
        "sqlite3",
        "pymysql",
        "pymongo",
        "redis",
        "subprocess",
    }
)
_PY_IO_PATH_METHODS = frozenset({"open", "read_text", "write_text", "read_bytes", "write_bytes"})
_PY_ENV_ATTRS = frozenset({("os", "environ"), ("os", "getenv"), ("os", "getcwd")})

_MULTILANG_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    (
        "NONDET-01",
        "wall_clock",
        re.compile(
            r"\b(?:Date\.now|new\s+Date\s*\(\s*\)|System\.currentTimeMillis|"
            r"Instant\.now|LocalDateTime\.now|LocalDate\.now|SystemTime::now|time\.Now)\b"
        ),
        "도메인 코어 내부 직접 시각 호출(가상 시계 주입 필요)",
    ),
    (
        "NONDET-02",
        "random_or_uuid",
        re.compile(
            r"\b(?:Math\.random|crypto\.randomUUID|UUID\.randomUUID|"
            r"rand::random|thread_rng|Guid\.NewGuid)\b"
        ),
        "도메인 코어 내부 비결정 난수·UUID 생성(시드 생성기 주입 필요)",
    ),
    (
        "NONDET-03",
        "external_io",
        re.compile(
            r"\b(?:fetch\s*\(|axios\.|HttpClient\b|JdbcTemplate\b|EntityManager\b|"
            r"DriverManager\b|fs\.readFile\b|fs\.writeFile\b|std::fs::)"
        ),
        "도메인 코어 내부 직접 네트워크·데이터베이스·파일 입출력 호출",
    ),
    (
        "NONDET-04",
        "env_or_global_state",
        re.compile(r"\b(?:process\.env|System\.getenv|std::env::var)\b"),
        "도메인 코어 내부 전역 환경변수 직접 참조",
    ),
)

_HOST_TOOLS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("req-lint", "workspace", ("req-lint",), ()),
    ("refactoring-mechanical", "workspace", ("refactoring-mechanical",), ()),
    ("troubleshooting", "workspace", ("troubleshooting",), ()),
    ("cli-audit", "workspace", ("cli-audit",), ()),
    ("docsync", "workspace", ("docsync",), ()),
    ("source-header", "workspace", ("source-header",), ()),
    ("tla-tlc", "formal", ("tlc", "tla2tools"), ()),
    ("quint", "formal", ("quint",), ()),
    ("alloy", "formal", ("alloy", "alloy-analyzer"), ()),
    ("lean4", "formal", ("lean", "lake", "elan"), ()),
    ("z3", "formal", ("z3",), ("z3",)),
    ("hypothesis", "property", (), ("hypothesis",)),
    ("crosshair", "symbolic", ("crosshair",), ("crosshair",)),
    ("mutmut", "mutation", ("mutmut",), ()),
    ("import-linter", "boundary", ("lint-imports",), ()),
    ("semgrep", "boundary", ("semgrep",), ()),
    ("pytest", "testing", ("pytest",), ()),
    ("cargo", "toolchain", ("cargo",), ()),
    ("npx", "toolchain", ("npx",), ()),
)


def _is_scannable_file(file_path: Path, repo_root: Path, *, include_tests: bool) -> bool:
    if file_path.name.endswith(".bak") or file_path.is_symlink() or not file_path.is_file():
        return False
    if file_path.suffix not in _TEXT_EXTS:
        return False
    if not include_tests and (
        file_path.name.startswith("test_") or file_path.name.endswith("_test.py")
    ):
        return False
    return not is_quarantined_path(file_path.relative_to(repo_root))


def _walk_directory_sources(
    base: Path,
    repo_root: Path,
    *,
    include_tests: bool,
) -> list[Path]:
    found: list[Path] = []
    for root, dirs, files in os.walk(base, followlinks=False):
        root_path = Path(root)
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in EXCLUDED_DIRS
            and not name.endswith(".bak")
            and not (root_path / name).is_symlink()
            and (include_tests or name not in _TEST_DIR_NAMES)
        )
        for filename in sorted(files):
            candidate = root_path / filename
            if _is_scannable_file(candidate, repo_root, include_tests=include_tests):
                found.append(candidate)
    return found


def _iter_source_files(
    repo_root: Path,
    roots: list[Path],
    *,
    include_tests: bool = False,
) -> list[Path]:
    """Deterministically collect non-quarantined source files under the given roots."""
    collected: list[Path] = []
    seen: set[Path] = set()
    for base in roots:
        if not base.exists() or base.is_symlink():
            continue
        candidates = (
            [base]
            if base.is_file() and _is_scannable_file(base, repo_root, include_tests=include_tests)
            else _walk_directory_sources(base, repo_root, include_tests=include_tests)
        )
        for candidate in candidates:
            if candidate not in seen:
                seen.add(candidate)
                collected.append(candidate)
    return sorted(collected)


def _auto_detect_domain_dirs(resolved_repo: Path) -> list[Path]:
    detected: list[Path] = []
    for root, dirs, _files in os.walk(resolved_repo, followlinks=False):
        root_path = Path(root)
        depth = len(root_path.relative_to(resolved_repo).parts)
        dirs[:] = sorted(
            name
            for name in dirs
            if name not in EXCLUDED_DIRS
            and name not in _TEST_DIR_NAMES
            and not name.endswith(".bak")
            and not (root_path / name).is_symlink()
        )
        if depth >= 3:
            dirs[:] = []
            continue
        for name in dirs:
            if name in _DOMAIN_HINT_NAMES:
                detected.append(root_path / name)
    return sorted(detected)


def resolve_domain_roots(
    repo_root: Path,
    configured_paths: list[str],
    cli_paths: list[str],
) -> tuple[str, list[Path], tuple[str, ...]]:
    """Determine which directories represent the domain core to scan."""
    resolved_repo = repo_root.resolve()
    explicit = cli_paths if cli_paths else configured_paths
    if explicit:
        roots: list[Path] = []
        relative_roots: list[str] = []
        for raw_path in explicit:
            raw_candidate = resolved_repo / raw_path
            if raw_candidate.is_symlink():
                continue
            candidate = raw_candidate.resolve()
            try:
                relative = candidate.relative_to(resolved_repo).as_posix()
            except ValueError:
                continue
            if candidate.exists():
                roots.append(candidate)
                relative_roots.append(relative)
        return "domain_core", roots, tuple(relative_roots)

    detected = _auto_detect_domain_dirs(resolved_repo)
    if detected:
        relative_roots = [item.relative_to(resolved_repo).as_posix() for item in detected]
        return "auto_detected_domain", detected, tuple(sorted(relative_roots))

    return "repo_fallback", [resolved_repo], (".",)


def _record_import_statement(
    node: ast.Import,
    relative_path: str,
    aliases: dict[str, str],
    findings: list[ImpurityFinding],
) -> None:
    for alias in node.names:
        root_module = alias.name.split(".")[0]
        aliases[alias.asname or root_module] = alias.name
        if root_module in _PY_IO_IMPORTS:
            findings.append(
                ImpurityFinding(
                    "NONDET-03",
                    "external_io",
                    relative_path,
                    node.lineno,
                    alias.name,
                    "도메인 코어 내부 네트워크·데이터베이스·프로세스 모듈 임포트",
                )
            )


def _record_import_from_statement(
    node: ast.ImportFrom,
    relative_path: str,
    aliases: dict[str, str],
    findings: list[ImpurityFinding],
) -> None:
    module_name = node.module or ""
    if module_name.split(".")[0] in _PY_IO_IMPORTS:
        findings.append(
            ImpurityFinding(
                "NONDET-03",
                "external_io",
                relative_path,
                node.lineno,
                module_name,
                "도메인 코어 내부 네트워크·데이터베이스·프로세스 모듈 임포트",
            )
        )
    for alias in node.names:
        local_name = alias.asname or alias.name
        aliases[local_name] = f"{module_name}.{alias.name}" if module_name else alias.name


def _collect_python_imports(
    tree: ast.AST,
    relative_path: str,
) -> tuple[dict[str, str], list[ImpurityFinding]]:
    aliases: dict[str, str] = {}
    findings: list[ImpurityFinding] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            _record_import_statement(node, relative_path, aliases, findings)
        elif isinstance(node, ast.ImportFrom):
            _record_import_from_statement(node, relative_path, aliases, findings)
    return aliases, findings


def _extract_attr_root(expr: ast.expr) -> str:
    if isinstance(expr, ast.Name):
        return expr.id
    if isinstance(expr, ast.Attribute):
        return expr.attr
    return ""


def _scan_python_name_call(
    node: ast.Call,
    func: ast.Name,
    relative_path: str,
    aliases: dict[str, str],
) -> ImpurityFinding | None:
    resolved = aliases.get(func.id, func.id)
    if func.id == "open":
        return ImpurityFinding(
            "NONDET-03",
            "external_io",
            relative_path,
            node.lineno,
            "open()",
            "도메인 코어 내부 직접 파일 입출력(open) 호출",
        )
    if func.id == "id":
        return ImpurityFinding(
            "NONDET-05",
            "nondeterministic_order",
            relative_path,
            node.lineno,
            "id()",
            "메모리 주소 기반 식별자(id) 의존으로 실행 간 비결정성 유발",
        )
    if resolved in {"uuid.uuid1", "uuid.uuid4"}:
        return ImpurityFinding(
            "NONDET-02",
            "random_or_uuid",
            relative_path,
            node.lineno,
            resolved,
            "도메인 코어 내부 비결정 UUID 생성(식별자 생성기 주입 필요)",
        )
    if resolved in {"time.time", "time.time_ns", "time.monotonic", "time.sleep"}:
        return ImpurityFinding(
            "NONDET-01",
            "wall_clock",
            relative_path,
            node.lineno,
            resolved,
            "도메인 코어 내부 직접 시스템 시각 호출(가상 시계 주입 필요)",
        )
    if resolved.startswith(("random.", "secrets.")):
        return ImpurityFinding(
            "NONDET-02",
            "random_or_uuid",
            relative_path,
            node.lineno,
            resolved,
            "도메인 코어 내부 전역 난수 호출(시드 기반 생성기 주입 필요)",
        )
    return None


def _scan_python_attr_call(
    node: ast.Call,
    func: ast.Attribute,
    relative_path: str,
    aliases: dict[str, str],
) -> ImpurityFinding | None:
    attribute = func.attr
    base_name = _extract_attr_root(func.value)
    resolved_base = aliases.get(base_name, base_name) if base_name else ""
    tail = resolved_base.split(".")[-1] if resolved_base else ""
    pair = (tail, attribute)
    if pair in _PY_CLOCK_ATTRS:
        return ImpurityFinding(
            "NONDET-01",
            "wall_clock",
            relative_path,
            node.lineno,
            f"{tail}.{attribute}()",
            "도메인 코어 내부 직접 시각 호출(가상 시계 주입 필요)",
        )
    if pair in _PY_RANDOM_ATTRS or (tail in _PY_RANDOM_MODS and attribute != "Random"):
        return ImpurityFinding(
            "NONDET-02",
            "random_or_uuid",
            relative_path,
            node.lineno,
            f"{tail}.{attribute}()",
            "도메인 코어 내부 비결정 난수·UUID 생성(시드 생성기 주입 필요)",
        )
    if pair in _PY_ENV_ATTRS:
        return ImpurityFinding(
            "NONDET-04",
            "env_or_global_state",
            relative_path,
            node.lineno,
            f"{tail}.{attribute}()",
            "도메인 코어 내부 전역 환경·작업 디렉터리 직접 조회",
        )
    if attribute in _PY_IO_PATH_METHODS and base_name not in {"re", "json"}:
        return ImpurityFinding(
            "NONDET-03",
            "external_io",
            relative_path,
            node.lineno,
            f".{attribute}()",
            "도메인 코어 내부 파일시스템 입출력 메서드 호출",
        )
    return None


def _scan_python_node(
    node: ast.AST,
    relative_path: str,
    aliases: dict[str, str],
) -> ImpurityFinding | None:
    if isinstance(node, ast.Global):
        return ImpurityFinding(
            "NONDET-04",
            "env_or_global_state",
            relative_path,
            node.lineno,
            ", ".join(node.names),
            "도메인 코어 내부 전역 가변 상태(global) 직접 변경",
        )
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        base = aliases.get(node.value.id, node.value.id).split(".")[-1]
        if (base, node.attr) in _PY_ENV_ATTRS and node.attr == "environ":
            return ImpurityFinding(
                "NONDET-04",
                "env_or_global_state",
                relative_path,
                node.lineno,
                f"{node.value.id}.{node.attr}",
                "도메인 코어 내부 전역 환경변수(os.environ) 직접 참조",
            )
    if isinstance(node, ast.For) and isinstance(node.iter, ast.Set):
        return ImpurityFinding(
            "NONDET-05",
            "nondeterministic_order",
            relative_path,
            node.lineno,
            "for ... in {...}",
            "집합 리터럴 직접 순회(정렬된 시퀀스 또는 튜플 사용 권장)",
        )
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name):
            return _scan_python_name_call(node, node.func, relative_path, aliases)
        if isinstance(node.func, ast.Attribute):
            return _scan_python_attr_call(node, node.func, relative_path, aliases)
    return None


def scan_python_impurities(relative_path: str, source: str) -> list[ImpurityFinding]:
    """Scan a Python module via AST for the 5 domain-core non-determinism factors."""
    try:
        tree = ast.parse(source, filename=relative_path)
    except SyntaxError:
        return []
    aliases, findings = _collect_python_imports(tree, relative_path)
    for node in ast.walk(tree):
        found = _scan_python_node(node, relative_path, aliases)
        if found is not None:
            findings.append(found)
    return _dedupe_findings(findings)


def scan_multilang_impurities(relative_path: str, source: str) -> list[ImpurityFinding]:
    """Scan non-Python source files with high-precision non-determinism regexes."""
    findings: list[ImpurityFinding] = []
    for lineno, line in enumerate(source.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(("//", "/*", "*", "#")):
            continue
        for rule_id, factor, pattern, detail in _MULTILANG_RULES:
            match = pattern.search(line)
            if match:
                findings.append(
                    ImpurityFinding(rule_id, factor, relative_path, lineno, match.group(0), detail)
                )
    return _dedupe_findings(findings)


def _dedupe_findings(findings: list[ImpurityFinding]) -> list[ImpurityFinding]:
    unique: dict[tuple[str, str, int, str], ImpurityFinding] = {}
    for item in findings:
        key = (item.rule_id, item.file, item.line, item.symbol)
        if key not in unique:
            unique[key] = item
    return sorted(unique.values(), key=lambda x: (x.file, x.line, x.rule_id, x.symbol))


def _parse_git_commit_files(stdout_text: str) -> list[list[str]]:
    commits: list[list[str]] = []
    current: list[str] = []
    for raw_line in stdout_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("COMMIT:"):
            if current:
                commits.append(current)
            current = []
            continue
        file_path = Path(line)
        if is_quarantined_path(file_path) or file_path.suffix not in _TEXT_EXTS:
            continue
        if line not in current:
            current.append(line)
    if current:
        commits.append(current)
    return commits


def _compute_coupling_pairs(
    commits: list[list[str]],
    *,
    max_files_per_commit: int,
    min_cochanges: int,
    min_ratio: float,
) -> list[CouplingPair]:
    file_counts: Counter[str] = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    for files in commits:
        if len(files) < 2 or len(files) > max_files_per_commit:
            continue
        sorted_files = sorted(files)
        for filename in sorted_files:
            file_counts[filename] += 1
        for left_file, right_file in combinations(sorted_files, 2):
            pair_counts[(left_file, right_file)] += 1

    results: list[CouplingPair] = []
    for (left_file, right_file), count in pair_counts.items():
        if count < min_cochanges:
            continue
        left_commits = file_counts[left_file]
        right_commits = file_counts[right_file]
        denominator = min(left_commits, right_commits)
        ratio = count / denominator if denominator > 0 else 0.0
        if ratio < min_ratio:
            continue
        results.append(
            CouplingPair(
                file_a=left_file,
                file_b=right_file,
                cochanges=count,
                commits_a=left_commits,
                commits_b=right_commits,
                coupling_ratio=ratio,
                cross_directory=Path(left_file).parent != Path(right_file).parent,
            )
        )
    return sorted(
        results,
        key=lambda x: (-int(x.cross_directory), -x.cochanges, -x.coupling_ratio, x.file_a, x.file_b),
    )


def analyze_temporal_coupling(
    repo_root: Path,
    *,
    max_commits: int = 200,
    max_files_per_commit: int = 20,
    min_cochanges: int = 2,
    min_ratio: float = 0.5,
) -> list[CouplingPair]:
    """Analyze Git commit history for temporal coupling (co-changing file clusters)."""
    if not (repo_root / ".git").exists():
        return []
    try:
        process = subprocess.run(
            [
                "git",
                "-C",
                str(repo_root),
                "log",
                f"-n{max_commits}",
                "--name-only",
                "--pretty=format:COMMIT:%H",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if process.returncode != 0:
        return []
    return _compute_coupling_pairs(
        _parse_git_commit_files(process.stdout),
        max_files_per_commit=max_files_per_commit,
        min_cochanges=min_cochanges,
        min_ratio=min_ratio,
    )


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _build_host_search_path() -> str:
    extra_dirs = (
        Path.home() / "githubs" / "bin",
        Path.home() / ".local" / "bin",
        Path.home() / ".elan" / "bin",
        Path.home() / ".asdf" / "shims",
        Path("/opt/homebrew/bin"),
    )
    parts = [item for item in os.environ.get("PATH", "").split(os.pathsep) if item]
    prefix = [
        str(directory)
        for directory in extra_dirs
        if _safe_is_dir(directory) and str(directory) not in parts
    ]
    return os.pathsep.join(prefix + parts)


def _locate_python_module(module_name: str) -> str | None:
    if importlib.util.find_spec(module_name) is not None:
        return f"python:{module_name}"
    asdf_pythons = Path.home() / ".asdf" / "installs" / "python"
    if not _safe_is_dir(asdf_pythons):
        return None
    try:
        candidates = sorted(asdf_pythons.glob(f"*/lib/python*/site-packages/{module_name}"))
    except OSError:
        return None
    for candidate in candidates:
        if candidate.exists():
            return f"asdf:{candidate}"
    return None


def _locate_host_tool(
    binaries: tuple[str, ...],
    py_modules: tuple[str, ...],
    search_path: str,
) -> str | None:
    for binary in binaries:
        resolved = shutil.which(binary, path=search_path)
        if resolved:
            return resolved
    for module_name in py_modules:
        found_module = _locate_python_module(module_name)
        if found_module is not None:
            return found_module
    return None


def detect_host_tools() -> list[ToolAvailability]:
    """Detect available workspace gates and universal formal/property verification tools."""
    search_path = _build_host_search_path()

    found = [
        ToolAvailability(
            name=name,
            category=category,
            available=(location := _locate_host_tool(binaries, py_modules, search_path)) is not None,
            location=location,
        )
        for name, category, binaries, py_modules in _HOST_TOOLS
    ]

    baselines_root = Path.home() / "githubs" / "dev-tools" / "engineering-baselines"
    for gate_name in ("arch-fitness.py", "mut-audit.py"):
        gate_path = baselines_root / gate_name
        found.append(
            ToolAvailability(
                name=gate_name.removesuffix(".py"),
                category="workspace",
                available=gate_path.is_file() and os.access(gate_path, os.X_OK),
                location=str(gate_path) if gate_path.is_file() else None,
            )
        )
    return found


def probe_repository(
    repo_root: Path,
    ledger_dir: Path,
    *,
    cli_domain_paths: list[str] | None = None,
    max_commits: int = 200,
    skip_git: bool = False,
) -> ProbeReport:
    """Run read-only domain purity, temporal coupling, and host tool probe."""
    resolved_repo = repo_root.resolve()
    config = load_config(resolved_repo, ledger_dir, required=False)
    configured = [str(item) for item in config.get("domain_paths", []) if isinstance(item, str)]
    scope, roots, relative_roots = resolve_domain_roots(
        resolved_repo, configured, cli_domain_paths or []
    )
    files = _iter_source_files(resolved_repo, roots, include_tests=False)

    impurities: list[ImpurityFinding] = []
    for file_path in files:
        relative = file_path.relative_to(resolved_repo).as_posix()
        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if file_path.suffix == ".py":
            impurities.extend(scan_python_impurities(relative, text))
        else:
            impurities.extend(scan_multilang_impurities(relative, text))

    couplings = (
        [] if skip_git else analyze_temporal_coupling(resolved_repo, max_commits=max_commits)
    )
    return ProbeReport(
        repo=str(resolved_repo),
        scope=scope,
        domain_paths=relative_roots,
        files_scanned=len(files),
        impurities=tuple(impurities),
        couplings=tuple(couplings),
        host_tools=tuple(detect_host_tools()),
    )
