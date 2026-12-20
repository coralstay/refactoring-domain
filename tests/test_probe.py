# ---
# title: refactoring-domain-test-probe
# description: 도메인 코어 비결정성 5요소 정적 스캔(Python AST · 다언어), Git 시간적 결합도, *.bak 및 심볼릭 링크 격리 검증 테스트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 100% 시드 재현 가능 경계 판정의 핵심인 비결정성 5요소 탐지 정확도, 오탐 방지, Git 공변경 계산, 격리 파일 배제를 자동 검증한다.
# [동작] 임시 디렉터리와 임시 Git 저장소를 생성해 probe_repository, scan_python_impurities, scan_multilang_impurities 결과를 단언한다.
# [확인] python3 -B -m unittest tests/test_probe.py -v 및 /usr/bin/python3 -B -m unittest tests/test_probe.py -v 통과로 검증한다.
# [한계] 호스트별 외부 정형 검증기 설치 여부는 환경에 따라 달라지므로 호스트 도구 목록 구조 존재 여부만 확인한다.

"""Unit tests for refactoring-domain probe (non-determinism, temporal coupling, quarantine)."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.ledger import ledger_dir_for
from refactoring_domain.probe import (
    analyze_temporal_coupling,
    probe_repository,
    scan_multilang_impurities,
    scan_python_impurities,
)


class ProbeTests(unittest.TestCase):
    def test_python_detects_all_five_nondeterminism_factors(self) -> None:
        source = (
            "import os\n"
            "import random\n"
            "import sqlite3\n"
            "import uuid\n"
            "from datetime import datetime\n"
            "STATE = 0\n"
            "def f():\n"
            "    global STATE\n"
            "    STATE += 1\n"
            "    _ = datetime.now()\n"
            "    _ = random.randint(1, 10)\n"
            "    _ = uuid.uuid4()\n"
            "    _ = os.environ.get('MODE')\n"
            "    _ = open('data.txt')\n"
            "    for x in {1, 2, 3}:\n"
            "        _ = id(x)\n"
        )
        findings = scan_python_impurities("domain/core.py", source)
        rule_ids = {f.rule_id for f in findings}
        self.assertEqual(
            rule_ids,
            {"NONDET-01", "NONDET-02", "NONDET-03", "NONDET-04", "NONDET-05"},
        )

    def test_pure_python_domain_core_reports_zero_impurities(self) -> None:
        source = (
            "from __future__ import annotations\n"
            "import random\n"
            "from dataclasses import dataclass\n"
            "from datetime import datetime\n\n"
            "@dataclass(frozen=True)\n"
            "class Context:\n"
            "    now: datetime\n"
            "    rng: random.Random\n\n"
            "def evaluate(ctx: Context, amount: int) -> int:\n"
            "    seed_rng = random.Random(42)\n"
            "    return max(0, amount + seed_rng.randint(0, 1))\n"
        )
        findings = scan_python_impurities("domain/pure.py", source)
        self.assertEqual(findings, [])

    def test_multilang_impurities_detected_and_comments_ignored(self) -> None:
        ts_src = (
            "// Date.now() in comment must be ignored\n"
            "export function check() {\n"
            "  const t = Date.now();\n"
            "  const r = Math.random();\n"
            "  const env = process.env.STAGE;\n"
            "  return fetch('https://example.invalid');\n"
            "}\n"
        )
        findings = scan_multilang_impurities("domain/check.ts", ts_src)
        self.assertEqual(
            {f.rule_id for f in findings},
            {"NONDET-01", "NONDET-02", "NONDET-03", "NONDET-04"},
        )

    def test_quarantined_bak_and_symlinks_are_excluded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dom = root / "domain"
            dom.mkdir()
            (dom / "clean.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            (dom / "legacy.py.bak").write_text("import time\ntime.time()\n", encoding="utf-8")
            bak_dir = dom / "old.bak"
            bak_dir.mkdir()
            (bak_dir / "bad.py").write_text("import random\nrandom.random()\n", encoding="utf-8")

            outside = root / "outside.py"
            outside.write_text("import time\ntime.time()\n", encoding="utf-8")
            os.symlink(outside, dom / "linked.py")

            report = probe_repository(
                root,
                ledger_dir_for(root),
                cli_domain_paths=["domain"],
                skip_git=True,
            )
            self.assertEqual(report.files_scanned, 1)
            self.assertEqual(len(report.impurities), 0)

    def test_corpus_directory_is_excluded_when_scanning_repo_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "pure.py").write_text("def ok(x: int) -> int:\n    return x\n", encoding="utf-8")
            (root / "corpus").mkdir()
            (root / "corpus" / "impure.py").write_text("import time\ntime.time()\n", encoding="utf-8")

            report = probe_repository(root, ledger_dir_for(root), skip_git=True)
            self.assertEqual(report.files_scanned, 1)
            self.assertEqual(len(report.impurities), 0)

    def test_git_temporal_coupling_detects_cross_dir_cochanges(self) -> None:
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
            (root / "infra").mkdir()
            for idx in range(3):
                (root / "domain" / "rule.py").write_text(f"VAL = {idx}\n", encoding="utf-8")
                (root / "infra" / "repo.py").write_text(f"REPO = {idx}\n", encoding="utf-8")
                subprocess.run(["git", "add", "."], cwd=root, env=env, check=True)
                subprocess.run(
                    ["git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", f"c{idx}"],
                    cwd=root,
                    env=env,
                    check=True,
                )

            pairs = analyze_temporal_coupling(root, min_cochanges=2, min_ratio=0.5)
            self.assertEqual(len(pairs), 1)
            self.assertEqual(pairs[0].file_a, "domain/rule.py")
            self.assertEqual(pairs[0].file_b, "infra/repo.py")
            self.assertEqual(pairs[0].cochanges, 3)
            self.assertTrue(pairs[0].cross_directory)


if __name__ == "__main__":
    unittest.main()
