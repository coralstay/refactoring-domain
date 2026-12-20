# ---
# title: refactoring-domain-cli
# description: CLI-01~CLI-09 및 AE-01~AE-09 준수 반례 주도 이중 진화 루프 도메인 리팩토링 명령줄 인터페이스 라우터
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 사람·파이프·코딩 에이전트·지속적 통합 환경이 표준 6절 도움말, 6키 JSON 봉투, NDJSON 스트리밍으로 init·probe·run·triage·check·evolve 6개 루프 명령을 일관되게 실행할 수 있어야 한다.
# [동작] 명령줄 인자와 선택적 표준 입력(--from-stdin)을 파싱해 6개 서브커맨드로 라우팅하고, 평문 요약·RFC 8259 JSON 봉투·NDJSON 레코드와 결정론적 종료 코드를 반환한다.
# [확인] tests/test_cli_contract.py 및 cli-audit ./refactoring-domain.py --help-contract --broken-pipe --strict 통과로 검증한다.
# [한계] 대상 저장소 소스 코드를 직접 수정하지 않으며 .refactoring-domain/ 원장 갱신과 판정·픽스처 추출까지만 담당한다.

"""Command-line interface router for refactoring-domain compliant with CLI-01..CLI-09."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from refactoring_domain import TOOL_NAME, __version__
from refactoring_domain.checker import check_convergence
from refactoring_domain.evolve import run_evolve_corpus
from refactoring_domain.ledger import ledger_dir_for, resolve_repo_root
from refactoring_domain.oracle import run_verification_loop
from refactoring_domain.probe import probe_repository
from refactoring_domain.runtime import (
    EXIT_FAIL,
    EXIT_OK,
    EXIT_SIGINT,
    EXIT_SIGPIPE,
    EXIT_USAGE,
    BrokenPipeExit,
    CliRuntimeError,
    SanitizingArgumentParser,
    install_signal_guards,
    read_bounded_stdin,
    safe_write_line,
    stream_ndjson_records,
    write_error,
    write_json_envelope,
)
from refactoring_domain.scaffolder import TEMPLATE_FILES, init_repository
from refactoring_domain.triage import (
    VALID_TARGET_TOOLS,
    IncidentImportOptions,
    ResolveOptions,
    approve_invariants,
    import_incident,
    list_triage_records,
    resolve_counterexample,
)

ROOT_HELP_TEXT = f"""{TOOL_NAME} — 반례 주도 이중 진화 루프 도메인 리팩토링(Domain Refactoring) 검증기

Usage:
  {TOOL_NAME} <command> [options] [arguments...]

Examples:
  {TOOL_NAME} init /path/to/repo --domain-path src/domain --with all --json
  {TOOL_NAME} probe /path/to/repo --json
  {TOOL_NAME} run /path/to/repo --seed 42 --cases 50 --json
  {TOOL_NAME} triage resolve /path/to/repo --id ce-1234567890ab --as code_bug --json
  {TOOL_NAME} triage approve-spec /path/to/repo --approver coralstay --json
  {TOOL_NAME} check /path/to/repo --strict --json
  {TOOL_NAME} evolve /path/to/corpus --json

Commands:
  init      대상 저장소에 .refactoring-domain/ 영구 원장과 업종 중립 보편 템플릿 배치
  probe     Git 시간적 결합도, 도메인 코어 비결정성 5요소 오염, 호스트 보편 도구 가용성 진단
  run       고정 시드 선행 재실행, 줄 단위 JSON 차분 오라클 및 보편 검증기 실행·반례 기록
  triage    open 반례 3갈래 분류(code_bug·spec_gap·tool_gap), 사람 불변식 승인, 사고 편입
  check     상태 기반 수렴 판정 게이트(CONV-01~CONV-06: open 0건·승인 해시·트리 신선도·순수성)
  evolve    외부 루프 도구 진화 검증(누적 tool_gap 회귀 코퍼스 실행 및 기준선 대비 회귀·개선 판정)

Options:
  -h, --help                 이 도움말을 출력하고 종료
  -V, --version              도구 이름과 버전(SemVer)을 한 줄로 출력
  --format text|json|ndjson  출력 형식 지정 (기본값: text)
  --json                     RFC 8259 JSON 파이프 봉투 출력 (--format json 단축)
  --from-stdin               표준 입력(저장소 경로 1줄)에서 대상 경로 수신
  --ledger-dir DIR           .refactoring-domain 원장 디렉터리 직접 지정
  --dry-run                  파일시스템 기록 없이 미리보기 실행
  --strict                   경고·미설치 필수 검증기·비결정성 오염을 실패(종료 코드 1)로 승격

Exit Codes:
  0    정상 완료 또는 수렴·코퍼스 검증 통과
  1    반례 검출, 수렴 불변식 위반, 도구 회귀 또는 실행 오류
  2    알 수 없는 옵션 · 인자 형식 오류 · 잘못된 입력
  130  사용자 인터럽트(SIGINT)
  141  닫힌 파이프(SIGPIPE)
"""


def _add_common_flags(parser: SanitizingArgumentParser) -> None:
    parser.add_argument(
        "--format",
        choices=("text", "json", "ndjson"),
        default="text",
        help="출력 형식 지정",
    )
    parser.add_argument("--json", action="store_true", help="JSON 봉투 출력 단축 옵션")
    parser.add_argument("--ledger-dir", default=None, help=".refactoring-domain 원장 디렉터리 직접 지정")
    parser.add_argument("--dry-run", action="store_true", help="파일 기록 없이 미리보기 실행")
    parser.add_argument("--strict", action="store_true", help="엄격 판정 모드")


def _resolve_output_format(args: Any) -> str:
    if getattr(args, "json", False):
        return "json"
    return str(getattr(args, "format", "text"))


def _resolve_repo_from_args(args: Any) -> Path:
    repo_arg = getattr(args, "repo", None)
    if getattr(args, "from_stdin", False):
        raw = read_bounded_stdin().strip()
        first_line = next((line.strip() for line in raw.splitlines() if line.strip()), "")
        if not first_line:
            raise CliRuntimeError(
                "EMPTY_STDIN_REPO",
                "표준 입력에서 저장소 경로를 찾지 못했습니다.",
                "저장소 경로 한 줄을 표준 입력으로 전달하십시오.",
                target="stdin",
                exit_code=EXIT_USAGE,
            )
        repo_arg = first_line
    if not repo_arg:
        raise CliRuntimeError(
            "REPO_ARG_REQUIRED",
            "대상 저장소 경로가 필요합니다.",
            "저장소 경로 인자 또는 --from-stdin 옵션을 지정하십시오.",
            exit_code=EXIT_USAGE,
        )
    return resolve_repo_root(repo_arg)


def _format_item_line(item: dict[str, Any]) -> str | None:
    kind = item.get("kind", "item")
    formatters = {
        "impurity": lambda x: f"  - {x['rule_id']} {x['file']}:{x['line']} {x['symbol']} ({x['detail']})",
        "temporal_coupling": lambda x: (
            f"  - coupling {x['file_a']} <-> {x['file_b']} "
            f"(cochanges={x['cochanges']}, ratio={x['coupling_ratio']})"
        ),
        "convergence_check": lambda x: f"  - [{x['status']}] {x['check_id']}: {x['message']}",
        "verifier_result": lambda x: f"  - [{x['status']}] {x['verifier_id']} ({x['verifier_kind']}): {x['detail']}",
        "fixture_outcome": lambda x: (
            f"  - [{x['status']}] {x['fixture_id']} ({x['target_tool']}, "
            f"{x['transition']}): {x['detail']}"
        ),
        "oracle_mismatch": lambda x: (
            f"  - [FAIL] {x['counterexample_id']} seed={x['seed']} "
            f"step={x['step']} input={x['input']}"
        ),
        "init_file": lambda x: f"  - {x['action']}: {x['path']}",
        "triage_record": lambda x: (
            f"  - [{x.get('status')}] {x.get('id')} ({x.get('verifier')}): {x.get('summary')}"
        ),
    }
    formatter = formatters.get(str(kind))
    return formatter(item) if formatter else None


def _emit_result(
    command: str,
    verdict: str,
    summary: dict[str, Any],
    items: list[dict[str, Any]],
    output_format: str,
) -> None:
    if output_format == "json":
        write_json_envelope(command, verdict, summary, items)
        return
    if output_format == "ndjson":
        stream_ndjson_records(command, verdict, items)
        return
    safe_write_line(f"[{verdict}] {TOOL_NAME} {command}")
    for key, value in summary.items():
        safe_write_line(f"  {key}: {value}")
    for item in items[:30]:
        rendered = _format_item_line(item)
        if rendered is not None:
            safe_write_line(rendered)
    if len(items) > 30:
        safe_write_line(f"  ... ({len(items) - 30}건 생략, --json 또는 --format ndjson으로 전체 조회)")


def _register_triage_subparsers(subparsers: Any) -> None:
    triage_parser = subparsers.add_parser("triage", add_help=True)
    triage_sub = triage_parser.add_subparsers(dest="triage_action")

    list_parser = triage_sub.add_parser("list", add_help=True)
    list_parser.add_argument("repo", nargs="?")
    list_parser.add_argument("--from-stdin", action="store_true")
    list_parser.add_argument("--all", dest="include_all", action="store_true")
    _add_common_flags(list_parser)

    resolve_parser = triage_sub.add_parser("resolve", add_help=True)
    resolve_parser.add_argument("repo", nargs="?")
    resolve_parser.add_argument("--from-stdin", action="store_true")
    resolve_parser.add_argument("--id", dest="ce_id", required=True, help="반례 ID")
    resolve_parser.add_argument(
        "--as",
        dest="disposition",
        required=True,
        choices=("code_bug", "spec_gap", "tool_gap"),
        help="반례 분류(code_bug|spec_gap|tool_gap)",
    )
    resolve_parser.add_argument("--req-id", default=None, help="spec_gap 시 invariants.md 내 식별자")
    resolve_parser.add_argument("--approver", default=None, help="spec_gap 시 사람 승인자 이름")
    resolve_parser.add_argument(
        "--target-tool",
        choices=tuple(sorted(VALID_TARGET_TOOLS)),
        default=None,
        help="tool_gap 시 대상 도구",
    )
    resolve_parser.add_argument("--fixture-category", default="false_negative_guard")
    resolve_parser.add_argument("--out-dir", default=None, help="tool_gap 회귀 픽스처 출력 경로")
    resolve_parser.add_argument("--note", default=None, help="분류 사유 메모")
    _add_common_flags(resolve_parser)

    approve_parser = triage_sub.add_parser("approve-spec", add_help=True)
    approve_parser.add_argument("repo", nargs="?")
    approve_parser.add_argument("--from-stdin", action="store_true")
    approve_parser.add_argument("--approver", required=True, help="사람 승인자 이름")
    approve_parser.add_argument("--note", default=None, help="승인 사유")
    _add_common_flags(approve_parser)

    incident_parser = triage_sub.add_parser("import-incident", add_help=True)
    incident_parser.add_argument("repo", nargs="?")
    incident_parser.add_argument("--from-stdin", action="store_true")
    incident_parser.add_argument("--incident-file", required=True, help="troubleshooting-N.md 경로")
    incident_parser.add_argument("--seed", type=int, default=None, help="재현 시드")
    incident_parser.add_argument("--input-json", required=True, help="재현 입력 JSON")
    incident_parser.add_argument("--expected-json", default=None, help="기대 출력 JSON")
    incident_parser.add_argument("--pin-seed", action="store_true", help="seeds.jsonl에 즉시 고정")
    _add_common_flags(incident_parser)


def _build_parser() -> SanitizingArgumentParser:
    parser = SanitizingArgumentParser(prog=TOOL_NAME, add_help=False)
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("-V", "--version", action="store_true")
    sub = parser.add_subparsers(dest="command")

    init_parser = sub.add_parser("init", add_help=True)
    init_parser.add_argument("repo", nargs="?", help="대상 저장소 경로")
    init_parser.add_argument("--from-stdin", action="store_true")
    init_parser.add_argument("--domain-path", action="append", default=[], help="도메인 코어 경로")
    init_parser.add_argument(
        "--with",
        dest="with_templates",
        action="append",
        choices=("all",) + tuple(TEMPLATE_FILES.keys()),
        default=[],
        help="배치할 보편 템플릿(tla|quint|alloy|lean4|z3|oracle|all)",
    )
    init_parser.add_argument("--force", action="store_true", help="기존 파일 덮어쓰기 허용")
    _add_common_flags(init_parser)

    probe_parser = sub.add_parser("probe", add_help=True)
    probe_parser.add_argument("repo", nargs="?", help="대상 저장소 경로")
    probe_parser.add_argument("--from-stdin", action="store_true")
    probe_parser.add_argument("--domain-path", action="append", default=[], help="도메인 코어 경로")
    probe_parser.add_argument("--max-commits", type=int, default=200, help="Git 조회 커밋 수")
    probe_parser.add_argument("--skip-git", action="store_true", help="Git 이력 분석 생략")
    _add_common_flags(probe_parser)

    run_parser = sub.add_parser("run", add_help=True)
    run_parser.add_argument("repo", nargs="?", help="대상 저장소 경로")
    run_parser.add_argument("--from-stdin", action="store_true")
    run_parser.add_argument("--seed", type=int, default=None, help="100%% 시드 재현용 고정 시드")
    run_parser.add_argument("--cases", type=int, default=None, help="시드 차분 오라클 실행 건수")
    _add_common_flags(run_parser)

    _register_triage_subparsers(sub)

    check_parser = sub.add_parser("check", add_help=True)
    check_parser.add_argument("repo", nargs="?", help="대상 저장소 경로")
    check_parser.add_argument("--from-stdin", action="store_true")
    _add_common_flags(check_parser)

    evolve_parser = sub.add_parser("evolve", add_help=True)
    evolve_parser.add_argument("corpus", help="tool_gap 회귀 픽스처 코퍼스 디렉터리")
    evolve_parser.add_argument(
        "--tool",
        dest="tool_filter",
        choices=tuple(sorted(VALID_TARGET_TOOLS)),
        default=None,
        help="특정 대상 도구 픽스처만 실행",
    )
    evolve_parser.add_argument("--baseline", default=None, help="이전 evolve JSON 기준선 파일")
    _add_common_flags(evolve_parser)
    return parser


def _dispatch_triage_resolve(repo_root: Path, ledger_dir: Path, args: Any, output_format: str) -> int:
    outcome = resolve_counterexample(
        repo_root,
        ledger_dir,
        ResolveOptions(
            counterexample_id=args.ce_id,
            disposition=args.disposition,
            req_id=args.req_id,
            approver=args.approver,
            target_tool=args.target_tool,
            fixture_category=args.fixture_category,
            out_dir=args.out_dir,
            note=args.note,
            dry_run=args.dry_run,
        ),
    )
    counterexample = outcome["counterexample"]
    summary = {
        "repo": str(repo_root),
        "id": counterexample["id"],
        "disposition": counterexample["status"],
        "dry_run": bool(args.dry_run),
        "fixture_dir": outcome.get("fixture_dir"),
        "invariants_sha256": outcome.get("invariants_sha256"),
    }
    _emit_result("triage", "PASS", summary, [{"kind": "triage_record", **counterexample}], output_format)
    return EXIT_OK


def _dispatch_triage_incident(repo_root: Path, ledger_dir: Path, args: Any, output_format: str) -> int:
    imported = import_incident(
        repo_root,
        ledger_dir,
        IncidentImportOptions(
            incident_file=args.incident_file,
            seed=args.seed,
            input_json=args.input_json,
            expected_json=args.expected_json,
            pin_seed=args.pin_seed,
            dry_run=args.dry_run,
        ),
    )
    counterexample = imported["counterexample"]
    summary = {
        "repo": str(repo_root),
        "id": counterexample["id"],
        "incident_ref": counterexample["incident_ref"],
        "pinned_to_seeds": imported["pinned_to_seeds"],
    }
    _emit_result("triage", "PASS", summary, [{"kind": "triage_record", **counterexample}], output_format)
    return EXIT_OK


def _dispatch_triage(args: Any, output_format: str) -> int:
    action = getattr(args, "triage_action", None)
    if not action:
        raise CliRuntimeError(
            "TRIAGE_ACTION_REQUIRED",
            "triage 하위 명령이 필요합니다.",
            "list | resolve | approve-spec | import-incident 중 하나를 지정하십시오.",
            exit_code=EXIT_USAGE,
        )
    repo_root = _resolve_repo_from_args(args)
    ledger_dir = ledger_dir_for(repo_root, args.ledger_dir)
    if action == "list":
        records = list_triage_records(ledger_dir, include_resolved=args.include_all)
        items = [{"kind": "triage_record", **item} for item in records]
        summary = {"repo": str(repo_root), "records_shown": len(records), "include_all": bool(args.include_all)}
        _emit_result("triage", "PASS", summary, items, output_format)
        return EXIT_OK
    if action == "resolve":
        return _dispatch_triage_resolve(repo_root, ledger_dir, args, output_format)
    if action == "approve-spec":
        approval = approve_invariants(
            repo_root, ledger_dir, approver=args.approver, note=args.note, dry_run=args.dry_run
        )
        _emit_result("triage", "PASS", approval, [{"kind": "spec_approval", **approval}], output_format)
        return EXIT_OK
    return _dispatch_triage_incident(repo_root, ledger_dir, args, output_format)


def _dispatch_repo_command(args: Any, output_format: str) -> int:
    repo_root = _resolve_repo_from_args(args)
    ledger_dir = ledger_dir_for(repo_root, args.ledger_dir)
    if args.command == "init":
        verdict, summary, items = init_repository(
            repo_root,
            ledger_dir,
            domain_paths=args.domain_path,
            with_templates=args.with_templates,
            force=args.force,
            dry_run=args.dry_run,
        )
        _emit_result("init", verdict, summary, items, output_format)
        return EXIT_OK
    if args.command == "probe":
        report = probe_repository(
            repo_root,
            ledger_dir,
            cli_domain_paths=args.domain_path,
            max_commits=args.max_commits,
            skip_git=args.skip_git,
        )
        has_impurities = len(report.impurities) > 0
        verdict = "FAIL" if (has_impurities and args.strict) else ("WARN" if has_impurities else "PASS")
        _emit_result("probe", verdict, report.summary(), report.items(), output_format)
        return EXIT_FAIL if verdict == "FAIL" else EXIT_OK
    if args.command == "run":
        verdict, summary, items = run_verification_loop(
            repo_root,
            ledger_dir,
            seed_override=args.seed,
            cases_override=args.cases,
            strict=args.strict,
            dry_run=args.dry_run,
        )
        _emit_result("run", verdict, summary, items, output_format)
        return EXIT_FAIL if verdict == "FAIL" else EXIT_OK
    verdict, summary, items = check_convergence(repo_root, ledger_dir, strict=args.strict)
    _emit_result("check", verdict, summary, items, output_format)
    return EXIT_FAIL if verdict == "FAIL" else EXIT_OK


def _dispatch_command(args: Any, output_format: str) -> int:
    if args.command == "triage":
        return _dispatch_triage(args, output_format)
    if args.command == "evolve":
        entry = Path(__file__).resolve().parent.parent / "refactoring-domain.py"
        verdict, summary, items = run_evolve_corpus(
            args.corpus, entry, tool_filter=args.tool_filter, baseline_path=args.baseline, strict=args.strict
        )
        _emit_result("evolve", verdict, summary, items, output_format)
        return EXIT_FAIL if verdict == "FAIL" else EXIT_OK
    return _dispatch_repo_command(args, output_format)


def _handle_top_level_short_circuit(raw_argv: list[str]) -> int | None:
    if not raw_argv or raw_argv[0] in {"-h", "--help"}:
        safe_write_line(ROOT_HELP_TEXT.rstrip())
        return EXIT_OK
    if raw_argv[0] in {"-V", "--version"}:
        safe_write_line(f"{TOOL_NAME} {__version__}")
        return EXIT_OK
    return None


def _parse_and_run(raw_argv: list[str]) -> int:
    short_exit = _handle_top_level_short_circuit(raw_argv)
    if short_exit is not None:
        return short_exit
    args = _build_parser().parse_args(raw_argv)
    if args.help or not args.command:
        safe_write_line(ROOT_HELP_TEXT.rstrip())
        return EXIT_OK
    if args.version:
        safe_write_line(f"{TOOL_NAME} {__version__}")
        return EXIT_OK
    return _dispatch_command(args, _resolve_output_format(args))


def main(argv: Sequence[str] | None = None) -> int:
    """CLI main entry returning deterministic POSIX exit codes."""
    install_signal_guards()
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    try:
        return _parse_and_run(raw_argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else EXIT_USAGE
    except BrokenPipeExit:
        return EXIT_SIGPIPE
    except KeyboardInterrupt:
        return EXIT_SIGINT
    except CliRuntimeError as err:
        fallback_command = raw_argv[0] if raw_argv else TOOL_NAME
        output_mode = "json" if "--json" in raw_argv else "text"
        write_error(fallback_command, err, output_format=output_mode)
        return err.exit_code
