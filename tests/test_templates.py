# ---
# title: refactoring-domain-test-templates
# description: 보편 정형·차분 시작 템플릿 8종(tla+cfg · quint · alloy · lean4 · z3 · oracle · invariants) 배치 및 실제 바이너리 스모크 검증 테스트
# authors: [coralstay, ai-antigravity]
# license: AGPL-3.0-only
# status: draft
# created_date: '2026-12-20'
# updated_date: '2026-12-20'
# ---
# [왜] init --with all이 배포하는 시작 템플릿 자체가 문법·종료성·단언·패키지 의존 오류를 품지 않도록 실제 정형 검증기와 차분 어댑터로 지속 검증한다.
# [동작] init_repository 복수 파일 복사(spec.tla+spec.cfg·spec.qnt 등)를 확인하고, 호스트 실행 가능한 바이너리(python3·z3·quint·lean·alloy·tlc)로 각 템플릿의 종료 코드 0과 예상 출력 표식을 검증한다.
# [확인] python3 -B -m unittest tests/test_templates.py -v 및 /usr/bin/python3 -B -m unittest tests/test_templates.py -v 통과로 검증한다.
# [한계] 호스트에 미설치되었거나 샌드박스 제약으로 Java/Lean 런타임 접근이 차단된 바이너리는 조건부 skip으로 분리해 최소 실행 환경 회귀를 방지한다.

"""Scaffolding and live smoke tests for bundled formal and differential starter templates."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from refactoring_domain.ledger import ledger_dir_for
from refactoring_domain.scaffolder import init_repository, templates_root

_EXTRA_BIN_DIRS = (
    "/opt/homebrew/bin",
    str(Path.home() / ".local" / "bin"),
    str(Path.home() / ".elan" / "bin"),
)


def _find_host_binary(name: str) -> str | None:
    search_path = os.pathsep.join([*_EXTRA_BIN_DIRS, os.environ.get("PATH", "")])
    return shutil.which(name, path=search_path)


def _probe_runnable(cmd: list[str]) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=15,
            shell=False,
            check=False,
        )
    except OSError as exc:
        return False, f"os_error: {exc}"
    combined = f"{proc.stdout}\n{proc.stderr}"
    if (
        proc.returncode in {126, 127}
        or "Operation not permitted" in combined
        or "could not create home directory" in combined
    ):
        return False, "runtime blocked in sandbox"
    if "Unable to locate a Java Runtime" in combined:
        return False, "Java runtime unavailable in current environment"
    return True, ""


class TemplateScaffoldingAndSmokeTests(unittest.TestCase):
    def test_init_all_deploys_all_templates_including_tla_cfg_and_quint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = ledger_dir_for(root)
            verdict, summary, _ = init_repository(root, ldir, with_templates=["all"])
            self.assertEqual(verdict, "PASS")
            self.assertEqual(summary["files_written"], 11)
            expected_specs = (
                "specs/spec.tla",
                "specs/spec.cfg",
                "specs/spec.qnt",
                "specs/model.als",
                "specs/Oracle.lean",
                "specs/equiv_z3.py",
                "specs/diff_adapter.py",
            )
            for rel in expected_specs:
                self.assertTrue((ldir / rel).is_file(), f"missing deployed template: {rel}")

    def test_init_tla_deploys_both_spec_and_cfg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ldir = ledger_dir_for(root)
            verdict, summary, _ = init_repository(root, ldir, with_templates=["tla"])
            self.assertEqual(verdict, "PASS")
            self.assertEqual(summary["files_written"], 6)
            self.assertTrue((ldir / "specs" / "spec.tla").is_file())
            self.assertTrue((ldir / "specs" / "spec.cfg").is_file())

    def test_diff_adapter_template_executes_jsonl_protocol(self) -> None:
        adapter = templates_root() / "diff_adapter.py"
        payload = json.dumps({"seed": 1, "step": 0, "input": {"x": 10, "delta": -3}}) + "\n"
        proc = subprocess.run(
            [sys.executable, str(adapter)],
            input=payload,
            capture_output=True,
            text=True,
            timeout=10,
            shell=False,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        response = json.loads(proc.stdout.strip())
        self.assertEqual(response, {"ok": True, "output": {"result": 7}})

    def test_equiv_z3_template_proves_unsat_equivalence(self) -> None:
        has_z3_bin = _find_host_binary("z3") is not None
        try:
            import z3 as _z3  # noqa: F401

            has_z3_pkg = True
        except ImportError:
            has_z3_pkg = False
        if not has_z3_bin and not has_z3_pkg:
            self.skipTest("neither z3-solver package nor z3 binary available")

        env = dict(os.environ)
        env["PATH"] = os.pathsep.join([*_EXTRA_BIN_DIRS, env.get("PATH", "")])
        proc = subprocess.run(
            [sys.executable, str(templates_root() / "equiv_z3.py")],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
            shell=False,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("EQUIVALENT (UNSAT)", proc.stdout)

    def test_quint_template_typechecks_and_runs_offline(self) -> None:
        quint_bin = _find_host_binary("quint")
        if not quint_bin:
            self.skipTest("quint binary not installed")
        runnable, reason = _probe_runnable([quint_bin, "--version"])
        if not runnable:
            self.skipTest(reason)

        spec = str(templates_root() / "spec.qnt")
        typecheck = subprocess.run(
            [quint_bin, "typecheck", spec],
            capture_output=True,
            text=True,
            timeout=20,
            shell=False,
            check=False,
        )
        self.assertEqual(typecheck.returncode, 0, typecheck.stderr + typecheck.stdout)

        sim = subprocess.run(
            [
                quint_bin,
                "run",
                "--backend=typescript",
                "--main=DomainStateMachine",
                "--invariant=inv",
                "--max-steps=5",
                "--max-samples=100",
                spec,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
            check=False,
        )
        self.assertEqual(sim.returncode, 0, sim.stderr + sim.stdout)
        self.assertIn("No violation found", sim.stdout)

    def test_lean4_template_compiles_and_runs_oracle_loop(self) -> None:
        lean_bin = _find_host_binary("lean")
        if not lean_bin:
            self.skipTest("lean binary not installed")
        runnable, reason = _probe_runnable([lean_bin, "--version"])
        if not runnable:
            self.skipTest(reason)

        oracle_path = str(templates_root() / "Oracle.lean")
        check_proc = subprocess.run(
            [lean_bin, oracle_path],
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
            check=False,
        )
        self.assertEqual(check_proc.returncode, 0, check_proc.stderr + check_proc.stdout)

        run_proc = subprocess.run(
            [lean_bin, "--run", oracle_path],
            input='{"seed":1,"step":0,"input":{"x":1}}\n',
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
            check=False,
        )
        self.assertEqual(run_proc.returncode, 0, run_proc.stderr + run_proc.stdout)
        parsed = json.loads(run_proc.stdout.strip())
        self.assertEqual(parsed, {"ok": True, "output": {"oracle": "lean4-skeleton"}})

    def test_alloy_template_proves_unsat_assertion(self) -> None:
        alloy_bin = _find_host_binary("alloy")
        if not alloy_bin:
            self.skipTest("alloy binary not installed")
        runnable, reason = _probe_runnable([alloy_bin, "version"])
        if not runnable:
            self.skipTest(reason)

        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [alloy_bin, "exec", "-o", tmp, str(templates_root() / "model.als")],
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("UNSAT", proc.stdout + proc.stderr)

    def test_tla_template_passes_tlc_model_checking(self) -> None:
        tlc_bin = _find_host_binary("tlc")
        if not tlc_bin:
            self.skipTest("tlc binary not installed")
        runnable, reason = _probe_runnable([tlc_bin, "-h"])
        if not runnable:
            self.skipTest(reason)

        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [
                    tlc_bin,
                    "-deadlock",
                    "-metadir",
                    tmp,
                    "-config",
                    str(templates_root() / "spec.cfg"),
                    str(templates_root() / "spec.tla"),
                ],
                capture_output=True,
                text=True,
                timeout=30,
                shell=False,
                check=False,
            )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        self.assertIn("No error has been found", proc.stdout)


if __name__ == "__main__":
    unittest.main()
