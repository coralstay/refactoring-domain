# ---
# title: refactoring-domain-test-checker-hardening
# description: checker.py CONV-01~CONV-06 경계·경고·누락·오염 상한 변이 살해 강화 테스트 스위트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] checker.py의 기준선 변이 테스트(66.18%)에서 생존·미커버된 CONV-01~CONV-06 경계 분기를 결정론적 단위 테스트로 전수 봉쇄한다.
# [동작] 미분류 반례 6건 미리보기 상한, invariants.md 부재·비엄격 WARN 전환, 미고정 code_bug 차단, last_run 부재, 오염 상한(strict vs non-strict), 깨진 spec_gap 추적성을 단언한다.
# [확인] mut-audit.py refactoring_domain/checker.py --test-cmd "-m unittest tests/test_loop_e2e.py tests/test_checker_hardening.py" --min-score 90 통과로 확인한다.
# [한계] checker.py 상태 판정 경계에 집중하며 외부 오라클 실행 경로는 test_loop_e2e.py에서 검증한다.

"""Hardening unit tests targeting all CONV-01..CONV-06 boundary branches in checker.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from refactoring_domain.checker import check_convergence
from refactoring_domain.ledger import (
    CONFIG_FILE,
    INVARIANTS_FILE,
    LAST_RUN_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    compute_repo_fingerprint,
    ledger_dir_for,
    write_json_file,
    write_jsonl_file,
)
from refactoring_domain.scaffolder import init_repository
from refactoring_domain.triage import approve_invariants


class CheckerHardeningTests(unittest.TestCase):
    def _make_clean_repo(self, root: Path, *, max_impurities: int | None = 0, require_approval: bool = True) -> Path:
        (root / "domain").mkdir(parents=True, exist_ok=True)
        (root / "domain" / "core.py").write_text("def ok(x: int) -> int:\n    return x\n", encoding="utf-8")
        ledger_dir = ledger_dir_for(root)
        init_repository(root, ledger_dir, domain_paths=["domain"])
        config: dict[str, object] = {
            "schema_version": 1,
            "domain_paths": ["domain"],
            "req_file": None,
            "invariants_file": ".refactoring-domain/invariants.md",
            "require_human_approval": require_approval,
            "differential_oracle": None,
            "verifiers": [],
        }
        if max_impurities is not None:
            config["max_impurities"] = max_impurities
        write_json_file(ledger_dir / CONFIG_FILE, config)
        return ledger_dir

    def _stamp_passing_run(self, root: Path, ledger_dir: Path) -> str:
        fingerprint = compute_repo_fingerprint(root)
        write_json_file(
            ledger_dir / LAST_RUN_FILE,
            {
                "schema_version": 1,
                "verdict": "PASS",
                "summary": {"repo_fingerprint": fingerprint},
            },
        )
        return fingerprint

    def test_open_counterexample_preview_caps_at_five_and_last_run_missing_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root)
            approve_invariants(root, ledger_dir, approver="coralstay")
            open_rows = [
                {"schema_version": 1, "id": f"ce-00000000000{i}", "status": "open", "verifier": "v", "summary": "s"}
                for i in range(6)
            ]
            write_jsonl_file(ledger_dir / TRIAGE_FILE, open_rows)

            verdict, summary, items = check_convergence(root, ledger_dir, strict=False)
            self.assertEqual(verdict, "FAIL")
            self.assertEqual(summary["checks_passed"], 4)
            self.assertEqual(summary["checks_failed"], 2)
            by_id = {item["check_id"]: item for item in items}
            self.assertIn("ce-000000000004", by_id["CONV-01"]["message"])
            self.assertNotIn("ce-000000000005", by_id["CONV-01"]["message"])
            self.assertEqual(by_id["CONV-04"]["status"], "FAIL")

    def test_missing_invariants_and_optional_approval_warn_vs_strict_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root, require_approval=False)
            self._stamp_passing_run(root, ledger_dir)

            # Missing approval.json with require_human_approval=False -> WARN in non-strict, FAIL in strict
            verdict_warn, summary_warn, items_warn = check_convergence(root, ledger_dir, strict=False)
            self.assertEqual(verdict_warn, "WARN")
            self.assertEqual(summary_warn["checks_warned"], 1)
            self.assertEqual(summary_warn["checks_passed"], 5)
            by_id = {item["check_id"]: item for item in items_warn}
            self.assertEqual(by_id["CONV-02"]["status"], "WARN")

            verdict_strict, _, _ = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(verdict_strict, "FAIL")

            # Missing invariants.md itself -> WARN when require_human_approval=False, FAIL when True
            (ledger_dir / INVARIANTS_FILE).unlink()
            verdict_missing, _, items_missing = check_convergence(root, ledger_dir, strict=False)
            self.assertEqual(verdict_missing, "WARN")
            self.assertEqual({i["check_id"]: i["status"] for i in items_missing}["CONV-02"], "WARN")

            verdict_missing_strict, _, items_ms = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(verdict_missing_strict, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items_ms}["CONV-02"], "FAIL")

    def test_require_approval_true_fails_even_when_strict_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root, require_approval=True)
            self._stamp_passing_run(root, ledger_dir)

            verdict, _, items = check_convergence(root, ledger_dir, strict=False)
            self.assertEqual(verdict, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items}["CONV-02"], "FAIL")

    def test_unpinned_code_bug_fails_conv03_while_tool_gap_passes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root)
            approve_invariants(root, ledger_dir, approver="coralstay")
            fingerprint = self._stamp_passing_run(root, ledger_dir)

            # tool_gap does NOT require seeds.jsonl entry -> CONV-03 must PASS
            write_jsonl_file(
                ledger_dir / TRIAGE_FILE,
                [{"schema_version": 1, "id": "ce-tool001", "status": "tool_gap", "verifier": "probe", "summary": "s"}],
            )
            verdict_ok, summary_ok, items_ok = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(verdict_ok, "PASS")
            self.assertEqual(summary_ok["checks_passed"], 6)
            by_id_ok = {i["check_id"]: i for i in items_ok}
            self.assertEqual(by_id_ok["CONV-03"]["status"], "PASS")
            self.assertIn(f"({fingerprint[:12]})", by_id_ok["CONV-04"]["message"])

            # code_bug missing from seeds.jsonl -> CONV-03 must FAIL
            write_jsonl_file(
                ledger_dir / TRIAGE_FILE,
                [{"schema_version": 1, "id": "ce-code001", "status": "code_bug", "verifier": "v", "summary": "s"}],
            )
            write_jsonl_file(ledger_dir / SEEDS_FILE, [])
            verdict_fail, _, items_fail = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(verdict_fail, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items_fail}["CONV-03"], "FAIL")

    def test_purity_ceiling_strict_vs_non_strict_and_default_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root, max_impurities=1)
            (root / "domain" / "core.py").write_text(
                "import time\ndef now() -> float:\n    return time.time()\n",
                encoding="utf-8",
            )
            approve_invariants(root, ledger_dir, approver="coralstay")
            self._stamp_passing_run(root, ledger_dir)

            # 1 impurity with max_impurities=1 passes in non-strict, fails in strict (ceiling 0)
            v_nonstrict, _, items_ns = check_convergence(root, ledger_dir, strict=False)
            self.assertEqual(v_nonstrict, "PASS")
            self.assertEqual({i["check_id"]: i["status"] for i in items_ns}["CONV-05"], "PASS")

            v_strict, _, items_st = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(v_strict, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items_st}["CONV-05"], "FAIL")

            # Omitting max_impurities from config defaults to 0 (fails on 1 impurity, passes on 0)
            ledger_dir2 = self._make_clean_repo(root / "sub" if False else root, max_impurities=None)
            (root / "domain" / "core.py").write_text(
                "import time\ndef now() -> float:\n    return time.time()\n",
                encoding="utf-8",
            )
            approve_invariants(root, ledger_dir2, approver="coralstay")
            self._stamp_passing_run(root, ledger_dir2)
            v_def_fail, _, items_df = check_convergence(root, ledger_dir2, strict=False)
            self.assertEqual(v_def_fail, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items_df}["CONV-05"], "FAIL")

            (root / "domain" / "core.py").write_text("def pure(x: int) -> int:\n    return x\n", encoding="utf-8")
            self._stamp_passing_run(root, ledger_dir2)
            v_def_pass, _, items_dp = check_convergence(root, ledger_dir2, strict=False)
            self.assertEqual(v_def_pass, "PASS")
            self.assertEqual({i["check_id"]: i["status"] for i in items_dp}["CONV-05"], "PASS")

    def test_broken_spec_gap_traceability_fails_conv06(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger_dir = self._make_clean_repo(root)
            approve_invariants(root, ledger_dir, approver="coralstay")
            self._stamp_passing_run(root, ledger_dir)

            write_jsonl_file(
                ledger_dir / TRIAGE_FILE,
                [
                    {
                        "schema_version": 1,
                        "id": "ce-spec001",
                        "status": "spec_gap",
                        "verifier": "v",
                        "summary": "s",
                        "req_id": "REMOVED-INV-404",
                    }
                ],
            )
            verdict, _, items = check_convergence(root, ledger_dir, strict=True)
            self.assertEqual(verdict, "FAIL")
            self.assertEqual({i["check_id"]: i["status"] for i in items}["CONV-06"], "FAIL")


if __name__ == "__main__":
    unittest.main()
