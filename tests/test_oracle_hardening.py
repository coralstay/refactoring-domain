# ---
# title: refactoring-domain-test-oracle-hardening
# description: oracle.py 변이 테스트 강화 스위트(결정론 입력 생성기 · JSONL 어댑터/생성기 오류 · 외부 검증기 분기 · 고정 시드 폴백 · 드라이런)
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] 차분 오라클 러너·고정 시드 선행 재실행·외부 검증기 실행기(oracle.py)의 입력 생성·오류 파싱·선택/필수 검증기·타임아웃·드라이런 경계를 단위 수준에서 잠근다.
# [동작] generate_seeded_value, _parse_jsonl_responses, _invoke_jsonl_adapter, _generate_inputs_via_command, _upsert_open_counterexample, _run_external_verifier, run_verification_loop의 정상·오류 경로를 단언한다.
# [확인] python3 -B -m unittest tests/test_oracle_hardening.py -v 및 mut-audit.py refactoring_domain/oracle.py 통과로 검증한다.
# [한계] 실제 외부 정형 검증기(TLA+·Alloy·Lean 4·Z3·Quint) 바이너리 실행은 tests/test_templates.py가 별도 검증한다.

"""Mutation-hardening unit tests for refactoring_domain.oracle."""

from __future__ import annotations

import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from refactoring_domain.ledger import (
    CONFIG_FILE,
    LAST_RUN_FILE,
    SEEDS_FILE,
    TRIAGE_FILE,
    ledger_dir_for,
    read_json_file,
    read_jsonl_file,
    write_json_file,
    write_jsonl_file,
)
from refactoring_domain.oracle import (
    _compare_seed_output,
    _generate_inputs_via_command,
    _invoke_jsonl_adapter,
    _parse_jsonl_responses,
    _replay_pinned_seeds,
    _run_differential_oracle,
    _run_external_verifier,
    _RunCounters,
    _upsert_open_counterexample,
    generate_seeded_value,
    make_counterexample_id,
    run_verification_loop,
)
from refactoring_domain.runtime import CliRuntimeError
from refactoring_domain.scaffolder import init_repository

_ECHO_ADAPTER = """import json, sys
for line in sys.stdin:
    if not line.strip():
        continue
    req = json.loads(line)
    sys.stdout.write(json.dumps({"ok": True, "val": req["input"]}) + "\\n")
"""

_GEN_SCRIPT = """import json, sys
seed = int(sys.argv[sys.argv.index("--seed") + 1])
count = int(sys.argv[sys.argv.index("--count") + 1])
for i in range(count):
    print(json.dumps({"s": seed, "i": i}))
    if i == 0:
        print("")
"""


class OracleHardeningTests(unittest.TestCase):
    def test_generate_seeded_value_all_types_and_determinism(self) -> None:
        spec = {
            "type": "object",
            "fields": {
                "num": {"type": "int", "min": 5, "max": 7},
                "flag": {"type": "bool"},
                "choice": {"type": "enum", "values": ["A", "B"]},
                "empty_enum": {"type": "enum", "values": []},
                "text": {"type": "string", "alphabet": "xy", "min_len": 2, "max_len": 3},
                "items": {"type": "list", "item": {"type": "int", "min": 1, "max": 2}, "min_len": 1, "max_len": 2},
                "literal": 99,
                "nested_map": {"k": {"type": "int", "min": 0, "max": 0}},
            },
        }
        v1 = generate_seeded_value(spec, random.Random(123))
        v2 = generate_seeded_value(spec, random.Random(123))
        self.assertEqual(v1, v2)
        self.assertIn(v1["num"], {5, 6, 7})
        self.assertIsInstance(v1["flag"], bool)
        self.assertIn(v1["choice"], {"A", "B"})
        self.assertIsNone(v1["empty_enum"])
        self.assertTrue(2 <= len(v1["text"]) <= 3)
        self.assertTrue(set(v1["text"]) <= {"x", "y"})
        self.assertTrue(1 <= len(v1["items"]) <= 2)
        self.assertEqual(v1["literal"], 99)
        self.assertEqual(v1["nested_map"], {"k": 0})

        # Verify default bounds for int/string/list with fixed seed and stable CE id length
        default_int = generate_seeded_value({"type": "int"}, random.Random(7))
        default_str = generate_seeded_value({"type": "string"}, random.Random(7))
        default_list = generate_seeded_value({"type": "list"}, random.Random(7))
        self.assertEqual(default_int, random.Random(7).randint(-100, 100))
        expected_str_len = random.Random(7).randint(1, 8)
        self.assertEqual(len(default_str), expected_str_len)
        expected_list_len = random.Random(7).randint(0, 5)
        self.assertEqual(len(default_list), expected_list_len)
        ce_id = make_counterexample_id("v", 1, {"a": 1})
        self.assertTrue(ce_id.startswith("ce-"))
        self.assertEqual(len(ce_id), 15)

    def test_parse_jsonl_responses_and_invoke_adapter_errors(self) -> None:
        parsed, err = _parse_jsonl_responses('{"a": 1}\n\n{"b": 2}\n', 2)
        self.assertIsNone(err)
        self.assertEqual(parsed, [{"a": 1}, {"b": 2}])

        _, err_cnt = _parse_jsonl_responses('{"a": 1}\n', 2)
        self.assertIn("불일치", str(err_cnt))

        _, err_json = _parse_jsonl_responses('{"a": 1}\n{bad\n', 2)
        self.assertIn("2번째", str(err_json))

        _, err_type = _parse_jsonl_responses("[1, 2]\n", 1)
        self.assertIn("1번째", str(err_type))

        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            reqs = [{"seed": 1, "step": 0, "input": 1}]
            self.assertIn("구문 오류", str(_invoke_jsonl_adapter('"unclosed', reqs, cwd=cwd, timeout_sec=5)[1]))
            self.assertIn("빈 어댑터", str(_invoke_jsonl_adapter("   ", reqs, cwd=cwd, timeout_sec=5)[1]))
            missing_bin = str(cwd / "definitely-missing-bin-xyz")
            missing_err = str(_invoke_jsonl_adapter(f"{missing_bin} --arg", reqs, cwd=cwd, timeout_sec=5)[1])
            self.assertIn("찾을 수 없습니다", missing_err)
            self.assertIn(missing_bin, missing_err)
            self.assertNotIn("--arg", missing_err)

            stdout_only_err = str(
                _invoke_jsonl_adapter(
                    f'"{sys.executable}" -c "import sys; print(\'E\' * 300); sys.exit(3)"',
                    reqs,
                    cwd=cwd,
                    timeout_sec=5,
                )[1]
            )
            self.assertIn("비정상 종료", stdout_only_err)
            self.assertEqual(stdout_only_err.count("E"), 240)
            with mock.patch(
                "refactoring_domain.oracle.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["adapter"], 1),
            ):
                self.assertIn(
                    "시간 초과",
                    str(_invoke_jsonl_adapter(f'"{sys.executable}" -c "pass"', reqs, cwd=cwd, timeout_sec=1)[1]),
                )

    def test_generate_inputs_via_command_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            gen = cwd / "gen.py"
            gen.write_text(_GEN_SCRIPT, encoding="utf-8")

            items, err = _generate_inputs_via_command(
                f'"{sys.executable}" "{gen}"', seed=7, count=2, cwd=cwd, timeout_sec=5
            )
            self.assertIsNone(err)
            self.assertEqual(
                items,
                [
                    {"seed": 7, "step": 0, "input": {"s": 7, "i": 0}},
                    {"seed": 7, "step": 2, "input": {"s": 7, "i": 1}},
                ],
            )
            self.assertIn("구문 오류", str(_generate_inputs_via_command('"bad', seed=1, count=1, cwd=cwd, timeout_sec=5)[1]))
            self.assertIn("실행 실패", str(_generate_inputs_via_command("missing-gen-xyz", seed=1, count=1, cwd=cwd, timeout_sec=5)[1]))
            self.assertIn(
                "종료 코드",
                str(_generate_inputs_via_command(f'"{sys.executable}" -c "import sys; sys.exit(2)"', seed=1, count=1, cwd=cwd, timeout_sec=5)[1]),
            )
            gen_parse_err = str(
                _generate_inputs_via_command(
                    f'"{sys.executable}" -c "print(1); print(chr(123))"',
                    seed=1,
                    count=2,
                    cwd=cwd,
                    timeout_sec=5,
                )[1]
            )
            self.assertIn("2번째 줄 JSON 파싱 실패", gen_parse_err)

    def test_upsert_open_counterexample_dedup_and_reopen(self) -> None:
        records: list[dict[str, object]] = []
        rec = {"id": "ce-1", "status": "open", "summary": "bug", "actual": {"a": 1}}
        self.assertTrue(_upsert_open_counterexample(records, dict(rec)))
        self.assertFalse(_upsert_open_counterexample(records, dict(rec)))
        self.assertEqual(len(records), 1)

        records[0]["status"] = "code_bug"
        reopened = _upsert_open_counterexample(
            records, {"id": "ce-1", "status": "open", "summary": "bug again", "actual": {"a": 2}}
        )
        self.assertTrue(reopened)
        self.assertEqual(records[0]["status"], "open")
        self.assertEqual(records[0]["actual"], {"a": 2})
        self.assertTrue(str(records[0]["summary"]).startswith("[재발] "))

    def test_run_external_verifier_all_outcomes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            r_syn, ce_syn = _run_external_verifier({"id": "v1", "cmd": '"bad'}, root, strict=False)
            self.assertEqual(r_syn.status, "FAIL")
            self.assertEqual(r_syn.duration_ms, 0)
            self.assertIsNone(ce_syn)

            r_emp, ce_emp = _run_external_verifier({"id": "v2", "cmd": "   "}, root, strict=False)
            self.assertEqual(r_emp.status, "FAIL")
            self.assertEqual(r_emp.duration_ms, 0)
            self.assertIsNone(ce_emp)

            missing_opt = str(root / "missing-opt-tool-xyz")
            missing_req = str(root / "missing-req-tool-xyz")
            r_skip, ce_skip = _run_external_verifier(
                {"id": "v3", "cmd": f"{missing_opt} --flag", "required": False}, root, strict=False
            )
            self.assertEqual(r_skip.status, "SKIP")
            self.assertIn(missing_opt, r_skip.detail)
            self.assertNotIn("--flag", r_skip.detail)
            self.assertIsNone(ce_skip)

            r_req, ce_req = _run_external_verifier(
                {"id": "v4", "cmd": missing_req, "required": True}, root, strict=False
            )
            self.assertEqual(r_req.status, "FAIL")
            self.assertIsNotNone(ce_req)
            self.assertEqual(ce_req["schema_version"], 1)

            r_strict, ce_strict = _run_external_verifier(
                {"id": "v5", "cmd": missing_opt, "required": False}, root, strict=True
            )
            self.assertEqual(r_strict.status, "FAIL")
            self.assertIsNotNone(ce_strict)

            with mock.patch(
                "refactoring_domain.oracle.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["verifier"], 1),
            ):
                r_to, ce_to = _run_external_verifier(
                    {"id": "v6", "cmd": f'"{sys.executable}" -c "pass"', "timeout_sec": 1},
                    root,
                    strict=False,
                )
            self.assertEqual(r_to.status, "FAIL")
            self.assertEqual(ce_to["actual"]["error"], "TIMEOUT")

            r_fail, ce_fail = _run_external_verifier(
                {
                    "id": "v7",
                    "cmd": f'"{sys.executable}" -c "import sys; sys.stderr.write(\'A\'*250); print(\'B\'*250); sys.exit(4)"',
                },
                root,
                strict=False,
            )
            self.assertEqual(r_fail.status, "FAIL")
            self.assertEqual(r_fail.exit_code, 4)
            self.assertEqual(ce_fail["schema_version"], 1)
            self.assertEqual(len(ce_fail["actual"]["output"]), 400)
            self.assertIn("A", ce_fail["actual"]["output"])
            self.assertIn("B", ce_fail["actual"]["output"])
            self.assertEqual(r_fail.detail.split(": ", 1)[1], ce_fail["actual"]["output"][:160])

            r_custom_ok, ce_ok = _run_external_verifier(
                {"id": "v8", "cmd": f'"{sys.executable}" -c "import sys; sys.exit(2)"', "expect_exit": 2},
                root,
                strict=False,
            )
            self.assertEqual(r_custom_ok.status, "PASS")
            self.assertEqual(r_custom_ok.exit_code, 2)
            self.assertIsNone(ce_ok)

    def test_run_verification_loop_generator_pinned_fallback_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = ledger_dir_for(root)
            init_repository(root, ldir, domain_paths=["domain"])
            (root / "adapter.py").write_text(_ECHO_ADAPTER, encoding="utf-8")
            (root / "gen.py").write_text(_GEN_SCRIPT, encoding="utf-8")

            # Seed with expected=None must fall back to reference_cmd output
            write_jsonl_file(
                ldir / SEEDS_FILE,
                [{"schema_version": 1, "seed": 5, "input": {"k": 1}, "expected": None}],
            )
            py = sys.executable
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": {
                        "reference_cmd": f'"{py}" adapter.py',
                        "candidate_cmd": f'"{py}" adapter.py',
                        "generator_cmd": f'"{py}" gen.py',
                        "seed": 11,
                        "cases": 3,
                    },
                    "verifiers": [
                        "non-dict-ignored",
                        {"id": "fail-v", "cmd": f'"{py}" -c "import sys; sys.exit(1)"', "required": True},
                    ],
                },
            )

            verdict_dry, summary_dry, _ = run_verification_loop(root, ldir, dry_run=True)
            self.assertEqual(verdict_dry, "FAIL")
            self.assertEqual(summary_dry["pinned_seeds_replayed"], 1)
            self.assertEqual(summary_dry["pinned_seed_failures"], 0)
            self.assertEqual(summary_dry["oracle_cases_run"], 3)
            self.assertEqual(summary_dry["verifiers_failed"], 1)
            self.assertEqual(summary_dry["new_counterexamples"], 1)
            self.assertFalse((ldir / LAST_RUN_FILE).exists())
            self.assertEqual(read_jsonl_file(ldir / TRIAGE_FILE), [])

            # Broken generator raises GENERATOR_ERROR
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": {
                        "reference_cmd": f'"{py}" adapter.py',
                        "candidate_cmd": f'"{py}" adapter.py',
                        "generator_cmd": "missing-generator-xyz",
                        "cases": 2,
                    },
                    "verifiers": [],
                },
            )
            with self.assertRaises(CliRuntimeError) as ctx_gen:
                run_verification_loop(root, ldir, dry_run=True)
            self.assertEqual(ctx_gen.exception.code, "GENERATOR_ERROR")

            # Broken adapter raises ORACLE_ADAPTER_ERROR (including reference_cmd OK + candidate fail)
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": {
                        "reference_cmd": f'"{py}" adapter.py',
                        "candidate_cmd": str(root / "missing-cand-xyz"),
                        "cases": 1,
                    },
                    "verifiers": [],
                },
            )
            with self.assertRaises(CliRuntimeError) as ctx_ad:
                run_verification_loop(root, ldir, dry_run=True)
            self.assertEqual(ctx_ad.exception.code, "ORACLE_ADAPTER_ERROR")
            self.assertIn("missing-cand-xyz", ctx_ad.exception.message)

    def test_seed_comparison_defaults_single_failure_and_persisted_last_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = ledger_dir_for(root)
            init_repository(root, ldir, domain_paths=["domain"])
            (root / "ref.py").write_text(_ECHO_ADAPTER, encoding="utf-8")
            (root / "diff_cand.py").write_text(
                'import json, sys\nfor l in sys.stdin:\n    if l.strip(): print(json.dumps({"ok": False}))\n',
                encoding="utf-8",
            )
            py = sys.executable

            # Direct _compare_seed_output pass & fail assertions
            triage_buf: list[dict[str, object]] = []
            counters = _RunCounters()
            pass_item = _compare_seed_output(
                {"id": "ce-keep", "seed": 3, "input": 1},
                {"ok": True},
                {"ok": True},
                triage_buf,
                counters,
            )
            self.assertEqual(pass_item["status"], "PASS")
            self.assertEqual(pass_item["seed_id"], "ce-keep")
            self.assertEqual(counters.pinned_failures, 0)

            fail_item = _compare_seed_output(
                {"id": "ce-fail1", "seed": 4, "input": 2},
                {"ok": False},
                {"ok": True},
                triage_buf,
                counters,
            )
            self.assertEqual(fail_item["status"], "FAIL")
            self.assertEqual(fail_item["seed_id"], "ce-fail1")
            self.assertEqual(counters.pinned_failures, 1)
            self.assertEqual(counters.new_counterexamples, 1)
            self.assertEqual(triage_buf[0]["schema_version"], 1)

            # Re-failing exact same open seed does not increment new_counterexamples
            _compare_seed_output(
                {"id": "ce-fail1", "seed": 4, "input": 2},
                {"ok": False},
                {"ok": True},
                triage_buf,
                counters,
            )
            self.assertEqual(counters.new_counterexamples, 1)

            # Pinned seed with explicit expected must NOT be overwritten by reference_cmd
            explicit_seeds = [{"id": "ce-exp", "seed": 1, "input": 9, "expected": {"ok": False}}]
            counters_exp = _RunCounters()
            replay_items = _replay_pinned_seeds(
                root,
                ldir,
                {"reference_cmd": f'"{py}" ref.py', "candidate_cmd": f'"{py}" diff_cand.py'},
                explicit_seeds,
                active_seed=1,
                triage_records=[],
                counters=counters_exp,
            )
            self.assertEqual(replay_items[0]["status"], "PASS")
            self.assertEqual(counters_exp.pinned_failures, 0)
            self.assertEqual(
                _replay_pinned_seeds(
                    root, ldir, {"candidate_cmd": ""}, explicit_seeds,
                    active_seed=1, triage_records=[], counters=_RunCounters(),
                ),
                [],
            )
            self.assertEqual(
                _run_differential_oracle(
                    root, ldir, {"reference_cmd": "", "candidate_cmd": f'"{py}" ref.py'},
                    active_seed=1, cases_count=2, triage_records=[], counters=_RunCounters(),
                ),
                [],
            )
            self.assertEqual(
                _run_differential_oracle(
                    root, ldir, {"reference_cmd": f'"{py}" ref.py', "candidate_cmd": f'"{py}" ref.py'},
                    active_seed=1, cases_count=0, triage_records=[], counters=_RunCounters(),
                ),
                [],
            )

            # Single oracle mismatch (cases=1) + passing verifier + persisted last_run schema_version==1
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": {
                        "reference_cmd": f'"{py}" ref.py',
                        "candidate_cmd": f'"{py}" diff_cand.py',
                        "cases": 1,
                    },
                    "verifiers": [
                        {"id": "ok-v", "cmd": f'"{py}" -c "pass"', "required": True},
                    ],
                },
            )
            v_one, s_one, _ = run_verification_loop(root, ldir, dry_run=False)
            self.assertEqual(v_one, "FAIL")
            self.assertEqual(s_one["seed"], 42)
            self.assertEqual(s_one["oracle_mismatches"], 1)
            self.assertEqual(s_one["new_counterexamples"], 1)
            self.assertEqual(s_one["verifiers_passed"], 1)
            self.assertEqual(s_one["verifiers_failed"], 0)
            last_run = read_json_file(ldir / LAST_RUN_FILE)
            self.assertEqual(last_run["schema_version"], 1)
            triage_disk = read_jsonl_file(ldir / TRIAGE_FILE)
            self.assertEqual(triage_disk[0]["schema_version"], 1)

            # Default cases=25 and default seed=42 when omitted
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": {
                        "reference_cmd": f'"{py}" ref.py',
                        "candidate_cmd": f'"{py}" ref.py',
                    },
                    "verifiers": [],
                },
            )
            v_def, s_def, _ = run_verification_loop(root, ldir, dry_run=True)
            self.assertEqual(v_def, "PASS")
            self.assertEqual(s_def["seed"], 42)
            self.assertEqual(s_def["oracle_cases_run"], 25)
            self.assertEqual(s_def["verifiers_passed"], 0)

            # Default seed=42 when differential_oracle is None + duplicate verifier failure
            write_json_file(
                ldir / CONFIG_FILE,
                {
                    "schema_version": 1,
                    "domain_paths": ["domain"],
                    "differential_oracle": None,
                    "verifiers": [
                        {"id": "dup-fail", "cmd": f'"{py}" -c "import sys; sys.exit(1)"', "required": True},
                        {"id": "dup-fail", "cmd": f'"{py}" -c "import sys; sys.exit(1)"', "required": True},
                    ],
                },
            )
            v_dup, s_dup, _ = run_verification_loop(root, ldir, dry_run=True)
            self.assertEqual(v_dup, "FAIL")
            self.assertEqual(s_dup["seed"], 42)
            self.assertEqual(s_dup["verifiers_failed"], 2)
            self.assertEqual(s_dup["new_counterexamples"], 1)


if __name__ == "__main__":
    unittest.main()
