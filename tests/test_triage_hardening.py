# ---
# title: refactoring-domain-test-triage-hardening
# description: triage.py 변이 테스트 강화 스위트(승인 검증 · 3갈래 분류 오류/드라이런/중복 방지 · 사고 편입 경계)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 반례 3갈래 분류(code_bug · spec_gap · tool_gap), 사람 승인 SHA-256 봉인, 운영 사고 편입의 모든 오류 코드·드라이런 무변경·중복 방지 경계를 고정한다.
# [동작] 임시 원장에 반례 레코드를 직접 배치하고 approve_invariants, resolve_counterexample, import_incident, list_triage_records의 정상·실패·dry_run 경로를 전수 단언한다.
# [확인] python3 -B -m unittest tests/test_triage_hardening.py -v 및 mut-audit.py refactoring_domain/triage.py 통과로 검증한다.
# [한계] 실제 외부 프로세스 실행과의 결합 검증은 tests/test_loop_e2e.py 및 tests/test_evolve.py가 담당한다.

"""Mutation-hardening unit tests for refactoring_domain.triage."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.ledger import (
    APPROVAL_FILE,
    INVARIANTS_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    ledger_dir_for,
    read_json_file,
    read_jsonl_file,
    write_jsonl_file,
)
from refactoring_domain.runtime import EXIT_FAIL, EXIT_USAGE, CliRuntimeError
from refactoring_domain.scaffolder import init_repository
from refactoring_domain.triage import (
    IncidentImportOptions,
    ResolveOptions,
    approve_invariants,
    import_incident,
    list_triage_records,
    resolve_counterexample,
)


class TriageHardeningTests(unittest.TestCase):
    def _init_repo_with_open_ce(self, root: Path, ce_id: str = "ce-aaaabbbbcccc") -> Path:
        ldir = ledger_dir_for(root)
        init_repository(root, ldir, domain_paths=["domain"])
        write_jsonl_file(
            ldir / TRIAGE_FILE,
            [
                {
                    "schema_version": 1,
                    "id": ce_id,
                    "status": "open",
                    "verifier": "differential_oracle",
                    "summary": "mismatch",
                    "seed": 42,
                    "input": {"x": -1},
                    "expected": {"total": 0},
                    "actual": {"total": -1},
                }
            ],
        )
        return ldir

    def test_approve_invariants_validation_dry_run_and_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._init_repo_with_open_ce(root)

            with self.assertRaises(CliRuntimeError) as ctx_empty:
                approve_invariants(root, ldir, approver="   ")
            self.assertEqual(ctx_empty.exception.code, "APPROVER_REQUIRED")
            self.assertEqual(ctx_empty.exception.exit_code, EXIT_USAGE)

            dry = approve_invariants(root, ldir, approver=" coralstay ", note="   ", dry_run=True)
            self.assertEqual(dry["schema_version"], 1)
            self.assertEqual(dry["approver"], "coralstay")
            self.assertIsNone(dry["note"])
            self.assertFalse((ldir / APPROVAL_FILE).exists())

            saved = approve_invariants(root, ldir, approver="coralstay", note=" reviewed ", dry_run=False)
            self.assertEqual(saved["note"], "reviewed")
            self.assertTrue(str(saved["approved_at"]).endswith("Z"))
            disk = read_json_file(ldir / APPROVAL_FILE)
            self.assertEqual(disk["invariants_sha256"], saved["invariants_sha256"])

            (ldir / INVARIANTS_FILE).unlink()
            with self.assertRaises(CliRuntimeError) as ctx_miss:
                approve_invariants(root, ldir, approver="coralstay")
            self.assertEqual(ctx_miss.exception.code, "INVARIANTS_MISSING")
            self.assertEqual(ctx_miss.exception.exit_code, EXIT_FAIL)

    def test_resolve_code_bug_idempotency_and_dry_run_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._init_repo_with_open_ce(root)

            with self.assertRaises(CliRuntimeError) as ctx_nf:
                resolve_counterexample(
                    root, ldir, ResolveOptions(counterexample_id="ce-missing", disposition="code_bug")
                )
            self.assertEqual(ctx_nf.exception.code, "COUNTEREXAMPLE_NOT_FOUND")

            with self.assertRaises(CliRuntimeError) as ctx_disp:
                resolve_counterexample(
                    root, ldir, ResolveOptions(counterexample_id="ce-aaaabbbbcccc", disposition="wontfix")
                )
            self.assertEqual(ctx_disp.exception.code, "INVALID_DISPOSITION")

            dry_out = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-aaaabbbbcccc",
                    disposition="code_bug",
                    note="   ",
                    dry_run=True,
                ),
            )
            self.assertTrue(dry_out["seed_pinned"])
            self.assertIsNone(dry_out["counterexample"]["note"])
            self.assertEqual(len(read_jsonl_file(ldir / SEEDS_FILE)), 0)
            self.assertEqual(len(list_triage_records(ldir, include_resolved=False)), 1)

            first = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(counterexample_id="ce-aaaabbbbcccc", disposition="code_bug", note=" fixed "),
            )
            self.assertTrue(first["seed_pinned"])
            self.assertEqual(first["counterexample"]["note"], "fixed")
            pinned_seeds = read_jsonl_file(ldir / SEEDS_FILE)
            self.assertEqual(len(pinned_seeds), 1)
            self.assertEqual(pinned_seeds[0]["schema_version"], 1)
            self.assertEqual(pinned_seeds[0]["note"], "fixed")
            self.assertEqual(len(list_triage_records(ldir, include_resolved=False)), 0)
            self.assertEqual(len(list_triage_records(ldir, include_resolved=True)), 1)

            second = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(counterexample_id="ce-aaaabbbbcccc", disposition="code_bug"),
            )
            self.assertFalse(second["seed_pinned"])
            self.assertEqual(len(read_jsonl_file(ldir / SEEDS_FILE)), 1)

    def test_resolve_spec_gap_all_guards_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._init_repo_with_open_ce(root)

            with self.assertRaises(CliRuntimeError) as ctx_req:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(counterexample_id="ce-aaaabbbbcccc", disposition="spec_gap", req_id=" "),
                )
            self.assertEqual(ctx_req.exception.code, "REQ_ID_REQUIRED")

            with self.assertRaises(CliRuntimeError) as ctx_app_none:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id="ce-aaaabbbbcccc",
                        disposition="spec_gap",
                        req_id="INV-001",
                        approver=None,
                    ),
                )
            self.assertEqual(ctx_app_none.exception.code, "APPROVER_REQUIRED")

            with self.assertRaises(CliRuntimeError) as ctx_app:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id="ce-aaaabbbbcccc",
                        disposition="spec_gap",
                        req_id="INV-001",
                        approver=" ",
                    ),
                )
            self.assertEqual(ctx_app.exception.code, "APPROVER_REQUIRED")

            dry = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-aaaabbbbcccc",
                    disposition="spec_gap",
                    req_id=" INV-001 ",
                    approver=" coralstay ",
                    dry_run=True,
                ),
            )
            self.assertEqual(dry["counterexample"]["req_id"], "INV-001")
            self.assertEqual(dry["counterexample"]["approver"], "coralstay")
            self.assertFalse((ldir / APPROVAL_FILE).exists())

            saved = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-aaaabbbbcccc",
                    disposition="spec_gap",
                    req_id="INV-001",
                    approver="coralstay",
                    note=" updated spec ",
                ),
            )
            self.assertEqual(saved["counterexample"]["status"], "spec_gap")
            self.assertEqual(saved["counterexample"]["note"], "updated spec")
            approval = read_json_file(ldir / APPROVAL_FILE)
            self.assertEqual(approval["note"], "spec_gap:ce-aaaabbbbcccc:INV-001")

            (ldir / INVARIANTS_FILE).unlink()
            with self.assertRaises(CliRuntimeError) as ctx_inv:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id="ce-aaaabbbbcccc",
                        disposition="spec_gap",
                        req_id="INV-001",
                        approver="coralstay",
                    ),
                )
            self.assertEqual(ctx_inv.exception.code, "INVARIANTS_MISSING")

    def test_resolve_tool_gap_all_targets_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._init_repo_with_open_ce(root)

            with self.assertRaises(CliRuntimeError) as ctx_tool:
                resolve_counterexample(
                    root,
                    ldir,
                    ResolveOptions(
                        counterexample_id="ce-aaaabbbbcccc",
                        disposition="tool_gap",
                        target_tool="unknown-tool",
                    ),
                )
            self.assertEqual(ctx_tool.exception.code, "INVALID_TARGET_TOOL")

            dry = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-aaaabbbbcccc",
                    disposition="tool_gap",
                    target_tool="req-lint",
                    dry_run=True,
                ),
            )
            self.assertEqual(dry["manifest"]["schema_version"], 1)
            self.assertEqual(dry["manifest"]["command"][0], "{req-lint}")
            self.assertEqual(dry["manifest"]["expect_exit"], 0)
            self.assertEqual(dry["manifest"]["timeout_sec"], 30)
            self.assertTrue(bool(dry["manifest"]["description"]))
            self.assertFalse(Path(dry["fixture_dir"]).exists())

            mech = resolve_counterexample(
                root,
                ldir,
                ResolveOptions(
                    counterexample_id="ce-aaaabbbbcccc",
                    disposition="tool_gap",
                    target_tool="refactoring-mechanical",
                    note=" custom tool gap ",
                    dry_run=False,
                ),
            )
            self.assertEqual(mech["manifest"]["command"][0], "{refactoring-mechanical}")
            self.assertEqual(mech["manifest"]["description"], "custom tool gap")
            self.assertEqual(mech["counterexample"]["note"], "custom tool gap")
            self.assertTrue((Path(mech["fixture_dir"]) / "fixture.json").is_file())
            ce_json_text = (Path(mech["fixture_dir"]) / "input" / "counterexample.json").read_text(
                encoding="utf-8"
            )
            self.assertIn('\n  "', ce_json_text)

    def test_import_incident_validation_pin_seed_and_deduplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = self._init_repo_with_open_ce(root)

            with self.assertRaises(CliRuntimeError) as ctx_missing:
                import_incident(
                    root,
                    ldir,
                    IncidentImportOptions(
                        incident_file=str(root / "missing.md"),
                        seed=1,
                        input_json='{"x": 1}',
                    ),
                )
            self.assertEqual(ctx_missing.exception.code, "INCIDENT_FILE_INVALID")

            bak_inc = root / "troubleshooting-1.md.bak"
            bak_inc.write_text("# quarantined", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_bak:
                import_incident(
                    root,
                    ldir,
                    IncidentImportOptions(incident_file=str(bak_inc), seed=1, input_json='{"x": 1}'),
                )
            self.assertEqual(ctx_bak.exception.code, "INCIDENT_FILE_INVALID")

            inc = root / "troubleshooting-2.md"
            inc.write_text("# Incident 2\n", encoding="utf-8")
            with self.assertRaises(CliRuntimeError) as ctx_bad_in:
                import_incident(
                    root,
                    ldir,
                    IncidentImportOptions(incident_file=str(inc), seed=1, input_json="{bad"),
                )
            self.assertEqual(ctx_bad_in.exception.code, "INVALID_INPUT_JSON")

            with self.assertRaises(CliRuntimeError) as ctx_bad_exp:
                import_incident(
                    root,
                    ldir,
                    IncidentImportOptions(
                        incident_file=str(inc),
                        seed=1,
                        input_json='{"x": 1}',
                        expected_json="{bad",
                    ),
                )
            self.assertEqual(ctx_bad_exp.exception.code, "INVALID_EXPECTED_JSON")

            dry_imp = import_incident(
                root,
                ldir,
                IncidentImportOptions(
                    incident_file=str(inc),
                    seed=9,
                    input_json=json.dumps({"x": 9}),
                    expected_json=json.dumps({"y": 9}),
                    pin_seed=True,
                    dry_run=True,
                ),
            )
            self.assertEqual(dry_imp["counterexample"]["status"], "code_bug")
            self.assertEqual(len(read_jsonl_file(ldir / SEEDS_FILE)), 0)

            pinned = import_incident(
                root,
                ldir,
                IncidentImportOptions(
                    incident_file=str(inc),
                    seed=9,
                    input_json=json.dumps({"x": 9}),
                    expected_json=json.dumps({"y": 9}),
                    pin_seed=True,
                    dry_run=False,
                ),
            )
            self.assertTrue(pinned["pinned_to_seeds"])
            self.assertEqual(pinned["counterexample"]["schema_version"], 1)
            inc_ref_parts = pinned["counterexample"]["incident_ref"].split("@")
            self.assertEqual(inc_ref_parts[0], "troubleshooting-2.md")
            self.assertEqual(len(inc_ref_parts[1]), 12)
            self.assertNotEqual(inc_ref_parts[1], "unknown")
            inc_seeds = read_jsonl_file(ldir / SEEDS_FILE)
            self.assertEqual(len(inc_seeds), 1)
            self.assertEqual(inc_seeds[0]["schema_version"], 1)
            triage_records_after = read_jsonl_file(ldir / TRIAGE_FILE)
            self.assertEqual(len(triage_records_after), 2)

            # Importing exact same incident twice must not duplicate triage or seed records
            import_incident(
                root,
                ldir,
                IncidentImportOptions(
                    incident_file=str(inc),
                    seed=9,
                    input_json=json.dumps({"x": 9}),
                    expected_json=json.dumps({"y": 9}),
                    pin_seed=True,
                    dry_run=False,
                ),
            )
            self.assertEqual(len(read_jsonl_file(ldir / SEEDS_FILE)), 1)
            self.assertEqual(len(read_jsonl_file(ldir / TRIAGE_FILE)), 2)


if __name__ == "__main__":
    unittest.main()
