# ---
# title: refactoring-domain-test-evolve
# description: 외부 루프 도구 진화 검증 테스트(기본 코퍼스 통과 · tool_gap 픽스처 추출 · 기준선 대비 improvement/regression 판정)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 실전 실행에서 추출된 tool_gap 회귀 픽스처가 evolve 코퍼스 게이트에서 실제로 실행되고 기준선 대비 회귀(regression)와 개선(improvement)을 정확히 판정하는지 검증한다.
# [동작] 저장소 기본 corpus/ 실행, triage resolve --as tool_gap의 픽스처 생성, 기준선 파일과 대조한 improvement 및 regression 시나리오를 단언한다.
# [확인] python3 -B -m unittest tests/test_evolve.py -v 및 /usr/bin/python3 -B -m unittest tests/test_evolve.py -v 통과로 검증한다.
# [한계] req-lint·refactoring-mechanical 픽스처의 실제 실행은 호스트 설치 여부에 따르며 본 테스트는 refactoring-domain 자체와 결정론적 python 픽스처로 검증한다.

"""Tests for the outer-loop cross-tool regression corpus runner (`evolve`)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.evolve import run_evolve_corpus
from refactoring_domain.ledger import TRIAGE_FILE, ledger_dir_for, write_json_file, write_jsonl_file
from refactoring_domain.scaffolder import init_repository
from refactoring_domain.triage import ResolveOptions, resolve_counterexample

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ENTRYPOINT = _REPO_ROOT / "refactoring-domain.py"


class EvolveOuterLoopTests(unittest.TestCase):
    def test_builtin_corpus_passes_strict(self) -> None:
        verdict, summary, items = run_evolve_corpus(
            str(_REPO_ROOT / "corpus"),
            _ENTRYPOINT,
            strict=True,
        )
        self.assertEqual(verdict, "PASS")
        self.assertEqual(summary["fixtures_total"], 7)
        self.assertEqual(summary["passed"], 7)
        self.assertEqual(summary["failed"], 0)
        ids = {i["fixture_id"] for i in items}
        self.assertEqual(
            ids,
            {
                "dr-purity-clock-001",
                "dr-clean-core-001",
                "dr-corpus-excluded-001",
                "dr-quint-spec-001",
                "dr-z3-equiv-001",
                "rl-srs-valid-001",
                "mr-scan-stateless-001",
            },
        )

    def test_tool_gap_extraction_and_baseline_transitions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            repo = tmp_path / "service-repo"
            repo.mkdir()
            ldir = ledger_dir_for(repo)
            init_repository(repo, ldir, domain_paths=["domain"])

            write_jsonl_file(
                ldir / TRIAGE_FILE,
                [
                    {
                        "schema_version": 1,
                        "id": "ce-deadbeef0001",
                        "status": "open",
                        "verifier": "probe",
                        "summary": "missed impurity rule",
                    }
                ],
            )
            corpus_out = tmp_path / "corpus"
            res = resolve_counterexample(
                repo,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-deadbeef0001",
                    disposition="tool_gap",
                    target_tool="refactoring-domain",
                    out_dir=str(corpus_out),
                    note="reproduce false negative",
                ),
            )
            fixture_dir = Path(res["fixture_dir"])
            self.assertTrue((fixture_dir / "fixture.json").is_file())
            self.assertTrue((fixture_dir / "input" / "counterexample.json").is_file())

            # Run extracted fixture cleanly via evolve
            v_ok, s_ok, items_ok = run_evolve_corpus(str(corpus_out), _ENTRYPOINT)
            self.assertEqual(v_ok, "PASS")
            self.assertEqual(s_ok["passed"], 1)

            # Save a baseline where that fixture had FAILED -> current PASS must report improvement
            baseline_fail = tmp_path / "baseline_fail.json"
            write_json_file(
                baseline_fail,
                {
                    "schema_version": 1,
                    "items": [{"fixture_id": items_ok[0]["fixture_id"], "status": "FAIL"}],
                },
            )
            v_imp, s_imp, items_imp = run_evolve_corpus(
                str(corpus_out),
                _ENTRYPOINT,
                baseline_path=str(baseline_fail),
            )
            self.assertEqual(v_imp, "PASS")
            self.assertEqual(s_imp["improvements"], 1)
            self.assertEqual(items_imp[0]["transition"], "improvement")

            # Now mutate fixture expectation so it fails against a PASS baseline -> must report regression
            baseline_pass = tmp_path / "baseline_pass.json"
            write_json_file(
                baseline_pass,
                {
                    "schema_version": 1,
                    "items": [{"fixture_id": items_ok[0]["fixture_id"], "status": "PASS"}],
                },
            )
            manifest = json.loads((fixture_dir / "fixture.json").read_text(encoding="utf-8"))
            manifest["expect_exit"] = 99
            write_json_file(fixture_dir / "fixture.json", manifest)

            v_reg, s_reg, items_reg = run_evolve_corpus(
                str(corpus_out),
                _ENTRYPOINT,
                baseline_path=str(baseline_pass),
            )
            self.assertEqual(v_reg, "FAIL")
            self.assertEqual(s_reg["regressions"], 1)
            self.assertEqual(items_reg[0]["transition"], "regression")


if __name__ == "__main__":
    unittest.main()
