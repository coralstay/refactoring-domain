# ---
# title: refactoring-domain-test-evolve-hardening
# description: evolve.py 변이 테스트 강화 스위트(JSON 경로·범위 단언·명령 치환·전이 6종·미설치 strict/skip·타임아웃·도구 필터)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 외부 루프 코퍼스 검증기(evolve.py)의 JSON 범위 단언·명령 치환·미설치 도구 strict/skip 분기·회귀/개선 전이 판정 경계를 단위 수준에서 잠근다.
# [동작] 외부 대형 바이너리 대신 빠른 Python 표준 라이브러리 픽스처와 단위 호출로 evolve.py의 모든 내부 헬퍼와 오류 경계를 단언한다.
# [확인] python3 -B -m unittest tests/test_evolve_hardening.py -v 및 mut-audit.py refactoring_domain/evolve.py 통과로 검증한다.
# [한계] 실제 워크스페이스 통합 도구(req-lint·refactoring-mechanical) 호출은 tests/test_evolve.py의 기본 코퍼스 테스트가 담당한다.

"""Mutation-hardening unit tests for refactoring_domain.evolve."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from refactoring_domain.evolve import (
    _check_json_assertions,
    _check_json_expectation,
    _compute_transition,
    _discover_fixtures,
    _expand_command,
    _lookup_json_path,
    _resolve_tool_binary,
    run_evolve_corpus,
)
from refactoring_domain.ledger import write_json_file
from refactoring_domain.runtime import EXIT_USAGE, CliRuntimeError

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ENTRYPOINT = _REPO_ROOT / "refactoring-domain.py"


class EvolveHardeningTests(unittest.TestCase):
    def test_lookup_json_path_and_bounded_expectations(self) -> None:
        data = {"summary": {"count": 3, "flag": True, "label": "ok", "nested": {"x": 1}}}
        self.assertEqual(_lookup_json_path(data, "summary.count"), (True, 3))
        self.assertEqual(_lookup_json_path(data, "summary.nested.x"), (True, 1))
        self.assertEqual(_lookup_json_path(data, "summary.missing"), (False, None))
        self.assertEqual(_lookup_json_path(data, "summary.count.deep"), (False, None))

        self.assertTrue(_check_json_expectation(3, {"min": 3, "max": 3}))
        self.assertFalse(_check_json_expectation(2, {"min": 3, "max": 5}))
        self.assertFalse(_check_json_expectation(6, {"min": 3, "max": 5}))
        self.assertTrue(_check_json_expectation(4, {"min": 3}))
        self.assertTrue(_check_json_expectation(4, {"max": 5}))
        self.assertFalse(_check_json_expectation(True, {"min": 0, "max": 2}))
        self.assertFalse(_check_json_expectation("3", {"min": 0, "max": 5}))
        self.assertTrue(_check_json_expectation({"min": 1, "extra": 2}, {"min": 1, "extra": 2}))
        self.assertFalse(_check_json_expectation({"min": 1, "extra": 2}, {"min": 1, "extra": 3}))

    def test_compute_transition_all_six_cases(self) -> None:
        self.assertEqual(_compute_transition(None, "PASS"), "new_pass")
        self.assertEqual(_compute_transition(None, "FAIL"), "new_fail")
        self.assertEqual(_compute_transition("PASS", "FAIL"), "regression")
        self.assertEqual(_compute_transition("FAIL", "PASS"), "improvement")
        self.assertEqual(_compute_transition("PASS", "PASS"), "stable_pass")
        self.assertEqual(_compute_transition("FAIL", "FAIL"), "stable_fail")

    def test_json_assertions_stdout_stderr_and_error_cases(self) -> None:
        self.assertEqual(_check_json_assertions({}, "not json"), [])
        self.assertTrue(_check_json_assertions({"expect_verdict": "PASS"}, "{bad"))
        self.assertTrue(_check_json_assertions({"expect_verdict": "PASS"}, "[1, 2]"))
        self.assertEqual(
            _check_json_assertions(
                {"expect_verdict": "PASS", "expect_json_path": {"summary.ok": True}},
                '{"verdict": "PASS", "summary": {"ok": true}}',
            ),
            [],
        )
        verdict_err = _check_json_assertions({"expect_verdict": "PASS"}, '{"verdict": "FAIL"}')
        self.assertEqual(len(verdict_err), 1)
        self.assertIn("verdict", verdict_err[0])

        path_err = _check_json_assertions(
            {"expect_json_path": {"summary.count": {"min": 5}}},
            '{"summary": {"count": 2}}',
        )
        self.assertEqual(len(path_err), 1)
        self.assertIn("summary.count", path_err[0])

    def test_expand_command_and_resolve_tool_binary(self) -> None:
        self.assertEqual(_resolve_tool_binary("refactoring-domain", _ENTRYPOINT), str(_ENTRYPOINT))
        with tempfile.TemporaryDirectory() as tmp:
            fdir = Path(tmp)
            argv, err = _expand_command(
                ["{python}", "{fixture_dir}/run.py"], fdir, _ENTRYPOINT
            )
            self.assertIsNone(err)
            self.assertEqual(argv, [sys.executable, f"{fdir}/run.py"])

            argv_rd, err_rd = _expand_command(["{refactoring-domain}", "probe"], fdir, _ENTRYPOINT)
            self.assertIsNone(err_rd)
            self.assertEqual(argv_rd, [sys.executable, str(_ENTRYPOINT), "probe"])

            with mock.patch("refactoring_domain.evolve._resolve_tool_binary", return_value=None):
                missing_argv, missing_err = _expand_command(["{req-lint}", "check"], fdir, _ENTRYPOINT)
                self.assertIsNone(missing_argv)
                self.assertIn("req-lint", str(missing_err))

    def test_discover_fixtures_ignores_bak_git_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            valid = root / "case-a"
            valid.mkdir()
            write_json_file(valid / "fixture.json", {"id": "case-a"})

            bak_dir = root / "ignored.bak"
            bak_dir.mkdir()
            write_json_file(bak_dir / "fixture.json", {"id": "bak"})

            git_dir = root / ".git"
            git_dir.mkdir()
            write_json_file(git_dir / "fixture.json", {"id": "git"})

            link_dir = root / "linked"
            link_dir.symlink_to(valid)

            link_file_dir = root / "linked-file"
            link_file_dir.mkdir()
            (link_file_dir / "fixture.json").symlink_to(valid / "fixture.json")

            discovered = _discover_fixtures(root)
            self.assertEqual(discovered, [valid / "fixture.json"])

    def test_run_evolve_corpus_errors_filters_strict_skip_and_assertions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(CliRuntimeError) as ctx_missing:
                run_evolve_corpus(str(root / "no-such-corpus"), _ENTRYPOINT)
            self.assertEqual(ctx_missing.exception.code, "CORPUS_NOT_FOUND")
            self.assertEqual(ctx_missing.exception.exit_code, EXIT_USAGE)

            not_a_dir = root / "file.txt"
            not_a_dir.write_text("x", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_file:
                run_evolve_corpus(str(not_a_dir), _ENTRYPOINT)
            self.assertEqual(ctx_file.exception.code, "CORPUS_NOT_FOUND")

            # 1) Empty command fixture -> FAIL
            bad_cmd_dir = root / "f1-empty-cmd"
            bad_cmd_dir.mkdir()
            write_json_file(
                bad_cmd_dir / "fixture.json",
                {"id": "f1", "target_tool": "refactoring-domain", "command": []},
            )
            # 2) Passing stdout/stderr fixture
            ok_dir = root / "f2-ok"
            ok_dir.mkdir()
            write_json_file(
                ok_dir / "fixture.json",
                {
                    "id": "f2",
                    "target_tool": "refactoring-domain",
                    "command": [
                        "{python}",
                        "-c",
                        "import sys; print('HELLO'); sys.stderr.write('WARN_MSG')",
                    ],
                    "expect_exit": 0,
                    "expect_stdout_contains": "HELLO",
                    "expect_stderr_contains": "WARN_MSG",
                },
            )
            # 3) Missing stdout/stderr needle + exit mismatch -> FAIL
            needle_dir = root / "f3-needle"
            needle_dir.mkdir()
            write_json_file(
                needle_dir / "fixture.json",
                {
                    "id": "f3",
                    "target_tool": "refactoring-mechanical",
                    "command": ["{python}", "-c", "import sys; print('OTHER'); sys.exit(2)"],
                    "expect_exit": 0,
                    "expect_stdout_contains": "EXPECTED_OUT",
                    "expect_stderr_contains": "EXPECTED_ERR",
                },
            )
            # 4) Timeout fixture -> FAIL (simulated without wall-clock sleep)
            timeout_dir = root / "f4-timeout"
            timeout_dir.mkdir()
            write_json_file(
                timeout_dir / "fixture.json",
                {
                    "id": "f4",
                    "target_tool": "refactoring-domain",
                    "command": ["{python}", "-c", "pass"],
                    "timeout_sec": 1,
                },
            )

            real_run = subprocess.run

            def _run_with_timeout(argv, *args, **kwargs):
                if Path(str(kwargs.get("cwd", ""))).name == "f4-timeout":
                    raise subprocess.TimeoutExpired(argv, kwargs.get("timeout", 1))
                return real_run(argv, *args, **kwargs)

            with mock.patch("refactoring_domain.evolve.subprocess.run", side_effect=_run_with_timeout):
                verdict, summary, items = run_evolve_corpus(str(root), _ENTRYPOINT)
            self.assertEqual(verdict, "FAIL")
            self.assertEqual(summary["fixtures_total"], 4)
            self.assertEqual(summary["passed"], 1)
            self.assertEqual(summary["failed"], 3)
            self.assertEqual(summary["regressions"], 0)
            self.assertEqual(summary["improvements"], 0)
            by_id = {item["fixture_id"]: item for item in items}
            self.assertEqual(by_id["f2"]["status"], "PASS")
            self.assertEqual(by_id["f2"]["detail"], "통과")
            self.assertIn("exit 불일치", by_id["f3"]["detail"])
            self.assertIn("EXPECTED_OUT", by_id["f3"]["detail"])
            self.assertIn("EXPECTED_ERR", by_id["f3"]["detail"])
            self.assertEqual(by_id["f4"]["status"], "FAIL")
            self.assertIn("픽스처 실행 오류", by_id["f4"]["detail"])

            # Clean PASS-only corpus + baseline map transitions
            pass_root = root / "pass-corpus"
            pass_case = pass_root / "ok-case"
            pass_case.mkdir(parents=True)
            write_json_file(
                pass_case / "fixture.json",
                {"id": "ok-1", "target_tool": "refactoring-domain", "command": ["{python}", "-c", "pass"], "expect_exit": 0},
            )
            baseline_file = root / "baseline.json"
            write_json_file(baseline_file, {"items": [{"fixture_id": "ok-1", "status": "FAIL"}]})
            v_pass, s_pass, i_pass = run_evolve_corpus(str(pass_root), _ENTRYPOINT, baseline_path=str(baseline_file))
            self.assertEqual(v_pass, "PASS")
            self.assertEqual(s_pass["skipped"], 0)
            self.assertEqual(s_pass["regressions"], 0)
            self.assertEqual(s_pass["improvements"], 1)
            self.assertEqual(i_pass[0]["transition"], "improvement")

            # Tool filter isolates single tool
            v_filt, s_filt, i_filt = run_evolve_corpus(
                str(root), _ENTRYPOINT, tool_filter="refactoring-mechanical"
            )
            self.assertEqual(v_filt, "FAIL")
            self.assertEqual(s_filt["fixtures_total"], 1)
            self.assertEqual(s_filt["tool_filter"], "refactoring-mechanical")
            self.assertEqual(i_filt[0]["fixture_id"], "f3")

            # Missing target tool: non-strict -> SKIP + WARN, strict -> FAIL
            skip_root = root / "skip-corpus"
            skip_case = skip_root / "req-case"
            skip_case.mkdir(parents=True)
            write_json_file(
                skip_case / "fixture.json",
                {"id": "skip-1", "target_tool": "req-lint", "command": ["{req-lint}", "check"]},
            )
            with mock.patch("refactoring_domain.evolve._resolve_tool_binary", return_value=None):
                v_warn, s_warn, i_warn = run_evolve_corpus(str(skip_root), _ENTRYPOINT, strict=False)
                self.assertEqual(v_warn, "WARN")
                self.assertEqual(s_warn["skipped"], 1)
                self.assertEqual(i_warn[0]["status"], "SKIP")
                self.assertIn("req-lint", i_warn[0]["detail"])

                v_strict, s_strict, i_strict = run_evolve_corpus(
                    str(skip_root), _ENTRYPOINT, strict=True
                )
                self.assertEqual(v_strict, "FAIL")
                self.assertEqual(s_strict["failed"], 1)
                self.assertEqual(i_strict[0]["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
