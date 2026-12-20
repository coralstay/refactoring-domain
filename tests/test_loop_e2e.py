# ---
# title: refactoring-domain-test-loop-e2e
# description: 반례 주도 내부 루프 종단 검증(init · run 시드 차분 반례 검출 · 100% 시드 재현 · code_bug 래칫 · spec_gap 승인 해시 · 작업 트리 신선도 · 사고 편입)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 반례 검출 -> 분류/래칫 고정 -> 수정 -> 수렴 통과 -> 동일 결함 재주입 시 고정 시드 즉시 차단까지의 전체 내부 루프가 빈틈 없이 작동하는지 종단 증명한다.
# [동작] 임시 대상 저장소에 기준 구현과 고의 결함이 있는 후보 구현 어댑터를 배치해 init, run, triage, check 전 경로를 실행하고 종료 코드와 원장 상태를 단언한다.
# [확인] python3 -B -m unittest tests/test_loop_e2e.py -v 및 /usr/bin/python3 -B -m unittest tests/test_loop_e2e.py -v 통과로 검증한다.
# [한계] 호스트별 외부 정형 도구(TLA+·Lean 4·Z3) 미설치 환경에서도 재현 가능하도록 Python 표준 라이브러리 기반 외부 검증기와 차분 어댑터로 종단 검증한다.

"""End-to-end falsification tests for the counterexample-driven inner evolution loop."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.checker import check_convergence
from refactoring_domain.ledger import (
    CONFIG_FILE,
    INVARIANTS_FILE,
    SEEDS_FILE,
    ledger_dir_for,
    read_jsonl_file,
    write_json_file,
)
from refactoring_domain.oracle import run_verification_loop
from refactoring_domain.runtime import CliRuntimeError
from refactoring_domain.scaffolder import init_repository
from refactoring_domain.triage import (
    IncidentImportOptions,
    ResolveOptions,
    approve_invariants,
    import_incident,
    list_triage_records,
    resolve_counterexample,
)

_REF_ADAPTER = """import json, sys
for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    x = int(req["input"]["x"])
    d = int(req["input"]["delta"])
    out = {"ok": True, "output": {"total": max(0, x + d)}}
    sys.stdout.write(json.dumps(out, sort_keys=True) + "\\n")
"""

_BUGGY_CANDIDATE = """import json, sys
for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    x = int(req["input"]["x"])
    d = int(req["input"]["delta"])
    # Deliberate domain bug: fails to clamp negative totals to 0
    out = {"ok": True, "output": {"total": x + d}}
    sys.stdout.write(json.dumps(out, sort_keys=True) + "\\n")
"""


class InnerLoopEndToEndTests(unittest.TestCase):
    def _setup_repo(self, root: Path) -> Path:
        (root / "domain").mkdir()
        (root / "domain" / "core.py").write_text(
            "def clamp_sum(x: int, delta: int) -> int:\n    return max(0, x + delta)\n",
            encoding="utf-8",
        )
        (root / "ref_adapter.py").write_text(_REF_ADAPTER, encoding="utf-8")
        (root / "cand_adapter.py").write_text(_BUGGY_CANDIDATE, encoding="utf-8")

        ldir = ledger_dir_for(root)
        verdict, summary, _ = init_repository(
            root, ldir, domain_paths=["domain"], with_templates=["all"]
        )
        self.assertEqual(verdict, "PASS")
        self.assertGreaterEqual(summary["files_written"], 9)

        # Second init must preserve existing files without --force
        _, summary2, _ = init_repository(root, ldir, domain_paths=["domain"], with_templates=["tla"])
        self.assertEqual(summary2["files_written"], 0)
        self.assertGreater(summary2["files_kept"], 0)

        py = sys.executable
        cfg = {
            "schema_version": 1,
            "domain_paths": ["domain"],
            "req_file": None,
            "invariants_file": ".refactoring-domain/invariants.md",
            "require_human_approval": True,
            "max_impurities": 0,
            "differential_oracle": {
                "reference_cmd": f'"{py}" ref_adapter.py',
                "candidate_cmd": f'"{py}" cand_adapter.py',
                "seed": 1337,
                "cases": 30,
                "timeout_sec": 15,
                "input_spec": {
                    "type": "object",
                    "fields": {
                        "x": {"type": "int", "min": -10, "max": 10},
                        "delta": {"type": "int", "min": -10, "max": 10},
                    },
                },
            },
            "verifiers": [
                {
                    "id": "smoke-check",
                    "kind": "custom",
                    "cmd": f'"{py}" -c "assert 1 + 1 == 2"',
                    "required": True,
                    "expect_exit": 0,
                    "timeout_sec": 10,
                }
            ],
        }
        write_json_file(ldir / CONFIG_FILE, cfg)
        return ldir

    def test_full_falsification_ratchet_and_convergence_cycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._setup_repo(root)

            # 1) Buggy candidate must fail differential oracle and record open counterexamples
            v1, s1, items1 = run_verification_loop(root, ldir, seed_override=1337, cases_override=20)
            self.assertEqual(v1, "FAIL")
            self.assertGreater(s1["oracle_mismatches"], 0)
            self.assertGreater(s1["new_counterexamples"], 0)
            first_ids = [i["counterexample_id"] for i in items1 if i.get("kind") == "oracle_mismatch"]

            # 2) Same seed must reproduce exact same counterexample sequence (100% seed reproducibility)
            v2, _, items2 = run_verification_loop(root, ldir, seed_override=1337, cases_override=20)
            self.assertEqual(v2, "FAIL")
            second_ids = [i["counterexample_id"] for i in items2 if i.get("kind") == "oracle_mismatch"]
            self.assertEqual(first_ids, second_ids)

            # 3) check must FAIL while open counterexamples and missing approval remain
            cv_fail, _, checks_fail = check_convergence(root, ldir, strict=True)
            self.assertEqual(cv_fail, "FAIL")
            statuses = {c["check_id"]: c["status"] for c in checks_fail}
            self.assertEqual(statuses["CONV-01"], "FAIL")
            self.assertEqual(statuses["CONV-02"], "FAIL")
            self.assertEqual(statuses["CONV-04"], "FAIL")

            # 4) Resolve all open counterexamples as code_bug -> pins seeds permanently
            open_recs = list_triage_records(ldir, include_resolved=False)
            self.assertGreater(len(open_recs), 0)
            for rec in open_recs:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id=rec["id"],
                        disposition="code_bug",
                        note="clamping bug",
                    ),
                )
            self.assertEqual(len(list_triage_records(ldir, include_resolved=False)), 0)
            self.assertEqual(len(read_jsonl_file(ldir / SEEDS_FILE)), len(open_recs))

            # 5) Fix candidate implementation, approve invariants.md, re-run and converge!
            (root / "cand_adapter.py").write_text(_REF_ADAPTER, encoding="utf-8")
            approve_invariants(root, ldir, approver="coralstay", note="initial invariants reviewed")
            v3, s3, _ = run_verification_loop(root, ldir, seed_override=1337, cases_override=20)
            self.assertEqual(v3, "PASS")
            self.assertEqual(s3["pinned_seed_failures"], 0)
            self.assertEqual(s3["oracle_mismatches"], 0)
            self.assertEqual(s3["pinned_seeds_replayed"], len(open_recs))

            cv_ok, _, checks_ok = check_convergence(root, ldir, strict=True)
            self.assertEqual(cv_ok, "PASS")
            self.assertTrue(all(c["status"] == "PASS" for c in checks_ok))

            # 6) Stale tree check: touching source code without re-running invalidates CONV-04
            (root / "domain" / "core.py").write_text(
                "def clamp_sum(x: int, delta: int) -> int:\n    return 0 if x + delta < 0 else x + delta\n",
                encoding="utf-8",
            )
            cv_stale, _, checks_stale = check_convergence(root, ldir, strict=True)
            self.assertEqual(cv_stale, "FAIL")
            stale_map = {c["check_id"]: c["status"] for c in checks_stale}
            self.assertEqual(stale_map["CONV-04"], "FAIL")

            # 7) Tamper invariants.md without re-approval invalidates CONV-02
            inv_file = ldir / INVARIANTS_FILE
            inv_file.write_text(inv_file.read_text(encoding="utf-8") + "\n- INV-999: silent edit\n", encoding="utf-8")
            cv_tamper, _, checks_tamper = check_convergence(root, ldir, strict=True)
            self.assertEqual(cv_tamper, "FAIL")
            tamper_map = {c["check_id"]: c["status"] for c in checks_tamper}
            self.assertEqual(tamper_map["CONV-02"], "FAIL")

            # 8) Ratchet test: re-inject bug -> even with cases=0, pinned seed replay catches & reopens!
            (root / "cand_adapter.py").write_text(_BUGGY_CANDIDATE, encoding="utf-8")
            v4, s4, _ = run_verification_loop(root, ldir, seed_override=999, cases_override=0)
            self.assertEqual(v4, "FAIL")
            self.assertGreater(s4["pinned_seed_failures"], 0)
            self.assertGreater(len(list_triage_records(ldir, include_resolved=False)), 0)

    def test_spec_gap_requires_real_req_id_and_incident_import_pins_seed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._setup_repo(root)

            inc = root / "troubleshooting-1.md"
            inc.write_text("# Incident 1\nNegative boundary overflow.\n", encoding="utf-8")
            imported = import_incident(
                root,
                ldir,
                IncidentImportOptions(
                    incident_file=str(inc),
                    seed=77,
                    input_json=json.dumps({"x": -5, "delta": -1}),
                    expected_json=json.dumps({"ok": True, "output": {"total": 0}}),
                    pin_seed=False,
                ),
            )
            ce_id = imported["counterexample"]["id"]

            # Missing req_id inside invariants.md must be rejected
            with self.assertRaises(CliRuntimeError) as ctx:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id=ce_id,
                        disposition="spec_gap",
                        req_id="NONEXISTENT-999",
                        approver="coralstay",
                    ),
                )
            self.assertEqual(ctx.exception.code, "REQ_ID_NOT_IN_INVARIANTS")

            # Valid req_id inside invariants.md succeeds and refreshes approval
            resolved = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id=ce_id,
                    disposition="spec_gap",
                    req_id="INV-001",
                    approver="coralstay",
                    note="covered by INV-001",
                ),
            )
            self.assertEqual(resolved["counterexample"]["status"], "spec_gap")
            self.assertIsNotNone(resolved["invariants_sha256"])


if __name__ == "__main__":
    unittest.main()
