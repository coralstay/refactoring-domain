# ---
# title: refactoring-domain-test-probe-hardening
# description: probe.py 파일 필터링 · 도메인 경로 자동 탐색 · Python AST 개별 규칙 · Git 결합도 경계 · 호스트 도구 탐지 변이 살해 강화 테스트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] probe.py 기준선 변이 테스트(53.47%)에서 생존·미커버된 파일 필터링, 도메인 자동 감지, AST 개별 임포트/호출 분기, Git 공변경 경계값을 결정론적 테스트로 보강한다.
# [동작] 단일 파일 경로, test_/_test.py 제외, 자동 도메인 디렉터리 탐색, depth 상한, from-import/직접 호출/경로 메서드, 결합도 최소 비율·벌크 커밋 필터, skip_git=False 실행을 검증한다.
# [확인] mut-audit.py refactoring_domain/probe.py --test-cmd "-m unittest tests/test_probe.py tests/test_probe_hardening.py" 통과로 확인한다.
# [한계] 호스트 설치 경로 탐색은 현재 실행 환경의 실재 도구 구조에 대해 계약 형식을 검증한다.

"""Hardening unit tests targeting surviving mutants in probe.py."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.ledger import ledger_dir_for
from refactoring_domain.probe import (
    _compute_coupling_pairs,
    _iter_source_files,
    _locate_host_tool,
    _parse_git_commit_files,
    detect_host_tools,
    probe_repository,
    resolve_domain_roots,
    scan_python_impurities,
)


class ProbeHardeningTests(unittest.TestCase):
    def test_single_file_and_test_filename_filters_and_outside_path_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            dom = root / "domain"
            dom.mkdir()
            (dom / "ok.py").write_text("X = 1\n", encoding="utf-8")
            (dom / "test_ignore.py").write_text("import time\ntime.time()\n", encoding="utf-8")
            (dom / "ignore_test.py").write_text("import time\ntime.time()\n", encoding="utf-8")
            (dom / "notes.txt").write_text("import time\n", encoding="utf-8")
            (dom / "sub.ts").write_text("export const t = Date.now();\n", encoding="utf-8")

            # Explicit single file path + non-existent path + path outside repo + symlink base
            sym = root / "sym.py"
            os.symlink(dom / "ok.py", sym)
            scope, roots, rels = resolve_domain_roots(
                root, [], ["domain/ok.py", "missing_dir", "../outside", "sym.py"]
            )
            self.assertEqual(scope, "domain_core")
            self.assertEqual(rels, ("domain/ok.py",))
            files = _iter_source_files(root, [*roots, root / "missing_dir", sym], include_tests=False)
            self.assertEqual(len(files), 1)

            # CLI domain_path overrides config and selects domain/ directly
            rep_cli = probe_repository(root, ledger_dir_for(root), cli_domain_paths=["domain"], skip_git=True)
            self.assertEqual(rep_cli.scope, "domain_core")
            self.assertEqual(rep_cli.domain_paths, ("domain",))

            # Auto-detect domain dir and scan both Python and non-Python, skipping test_* and *_test.py
            report = probe_repository(root, ledger_dir_for(root), skip_git=True)
            self.assertEqual(report.scope, "auto_detected_domain")
            self.assertEqual(report.domain_paths, ("domain",))
            self.assertEqual(report.files_scanned, 2)
            self.assertEqual(len(report.impurities), 1)
            self.assertEqual(report.impurities[0].file, "domain/sub.ts")
            self.assertEqual(report.impurities[0].rule_id, "NONDET-01")

    def test_auto_detect_depth_limit_and_fallback_and_non_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            deep = root / "a" / "b" / "c" / "domain"
            deep.mkdir(parents=True)
            (deep / "deep.py").write_text("def x() -> int:\n    return 1\n", encoding="utf-8")

            scope, _roots, rels = resolve_domain_roots(root, [], [])
            self.assertEqual(scope, "repo_fallback")
            self.assertEqual(rels, (".",))

            # Depth 2 (a/b/domain) IS detected
            mid = root / "a" / "b" / "domain"
            mid.mkdir(parents=True)
            (mid / "mid.py").write_text("def m() -> int:\n    return 2\n", encoding="utf-8")
            scope_mid, _roots_mid, rels_mid = resolve_domain_roots(root, [], [])
            self.assertEqual(scope_mid, "auto_detected_domain")
            self.assertEqual(rels_mid, ("a/b/domain",))

            report = probe_repository(root, ledger_dir_for(root), skip_git=False)
            self.assertEqual(report.couplings, ())
            self.assertEqual(report.files_scanned, 1)

    def test_python_ast_from_imports_and_direct_calls_and_syntax_error(self) -> None:
        self.assertEqual(scan_python_impurities("bad.py", "def broken(:\n"), [])

        source = (
            "import datetime as dt\n"
            "import http.client as hc\n"
            "from http.client import HTTPConnection\n"
            "from subprocess import run\n"
            "from time import time as now_ts\n"
            "from uuid import uuid4 as new_id\n"
            "from random import randint\n"
            "from os import getenv\n"
            "from pathlib import Path\n"
            "import re\n"
            "def f(path: Path):\n"
            "    _ = dt.datetime.now()\n"
            "    _ = now_ts()\n"
            "    _ = new_id()\n"
            "    _ = randint(1, 2)\n"
            "    _ = open('x.txt')\n"
            "    _ = id(path)\n"
            "    _ = path.read_text()\n"
            "    _ = os.getenv('K')\n"
            "    _ = re.compile('a')\n"
        )
        findings = scan_python_impurities("domain/mixed.py", source)
        symbols = {item.symbol for item in findings}
        self.assertIn("http.client", symbols)
        self.assertIn("datetime.now()", symbols)
        self.assertIn("subprocess", symbols)
        self.assertIn("time.time", symbols)
        self.assertIn("uuid.uuid4", symbols)
        self.assertIn("random.randint", symbols)
        self.assertIn("open()", symbols)
        self.assertIn("id()", symbols)
        self.assertIn(".read_text()", symbols)
        self.assertIn("os.getenv()", symbols)

    def test_coupling_thresholds_and_bulk_commit_filtering_and_skip_git_false(self) -> None:
        raw_log = (
            "COMMIT:1\n"
            "a.py\n"
            "b.py\n"
            "a.py\n"
            "ignored.bak\n"
            "notes.md\n"
            "COMMIT:2\n"
            "a.py\n"
            "b.py\n"
            "COMMIT:3\n"
            "a.py\n"
            "c.py\n"
            "COMMIT:4\n"
            "solo.py\n"
        )
        parsed = _parse_git_commit_files(raw_log)
        self.assertEqual(len(parsed), 4)
        self.assertEqual(parsed[0], ["a.py", "b.py"])

        # Bulk commit limit excludes commits with > max_files_per_commit
        pairs_filtered = _compute_coupling_pairs(
            [["a.py", "b.py", "c.py"], ["a.py", "b.py", "c.py"]],
            max_files_per_commit=2,
            min_cochanges=2,
            min_ratio=0.5,
        )
        self.assertEqual(pairs_filtered, [])

        # min_ratio filters out weak couplings (1/2 = 0.5 vs threshold 0.6)
        pairs_ratio = _compute_coupling_pairs(
            [["a.py", "b.py"], ["a.py", "b.py"], ["a.py", "c.py"], ["a.py", "d.py"], ["b.py", "e.py"], ["b.py", "f.py"]],
            max_files_per_commit=20,
            min_cochanges=2,
            min_ratio=0.6,
        )
        self.assertEqual(pairs_ratio, [])

        # probe_repository with skip_git=False actually executes Git coupling
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "tester",
                "GIT_AUTHOR_EMAIL": "tester@example.invalid",
                "GIT_COMMITTER_NAME": "tester",
                "GIT_COMMITTER_EMAIL": "tester@example.invalid",
            }
            subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)
            (root / "domain").mkdir()
            for idx in range(2):
                (root / "domain" / "one.py").write_text(f"A = {idx}\n", encoding="utf-8")
                (root / "domain" / "two.py").write_text(f"B = {idx}\n", encoding="utf-8")
                subprocess.run(["git", "add", "."], cwd=root, env=env, check=True)
                subprocess.run(
                    ["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", f"c{idx}"],
                    cwd=root,
                    env=env,
                    check=True,
                )
            rep_git = probe_repository(root, ledger_dir_for(root), skip_git=False)
            self.assertEqual(len(rep_git.couplings), 1)
            rep_skip = probe_repository(root, ledger_dir_for(root), skip_git=True)
            self.assertEqual(len(rep_skip.couplings), 0)

    def test_detect_host_tools_returns_consistent_availability_records(self) -> None:
        tools = detect_host_tools()
        names = {item.name for item in tools}
        self.assertIn("req-lint", names)
        self.assertIn("arch-fitness", names)
        self.assertIn("mut-audit", names)
        for item in tools:
            self.assertEqual(item.available, item.location is not None)
        self.assertIsNotNone(_locate_host_tool(("sh",), (), "/bin:/usr/bin"))
        self.assertEqual(
            _locate_host_tool(("__no_such_bin_999__",), ("json",), ""),
            "python:json",
        )
        self.assertIsNone(_locate_host_tool(("__no_such_bin_999__",), ("__no_such_mod_999__",), ""))


if __name__ == "__main__":
    unittest.main()
