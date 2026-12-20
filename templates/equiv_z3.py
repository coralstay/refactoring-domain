#!/usr/bin/env python3
"""Universal Z3 equivalence checker skeleton: proves old_rule(x) == new_rule(x) via UNSAT.

Uses Python `z3-solver` when available and automatically falls back to the host `z3` binary
via SMT-LIB 2 so the template runs across any Python 3.9+ interpreter.
"""

from __future__ import annotations

import shutil
import subprocess
import sys

_SMT2_EQUIV = """\
(declare-const x Int)
(declare-const delta Int)
(define-fun old_rule ((v Int) (d Int)) Int
  (ite (< (+ v d) 0) 0 (+ v d)))
(define-fun new_rule ((v Int) (d Int)) Int
  (ite (< v (- d)) 0 (+ v d)))
(assert (not (= (old_rule x delta) (new_rule x delta))))
(check-sat)
"""


def _check_with_python_binding() -> int | None:
    try:
        from z3 import If, Int, Solver, sat, unsat
    except ImportError:
        return None

    x = Int("x")
    delta = Int("delta")
    old_total = x + delta
    old_expr = If(old_total < 0, 0, old_total)
    new_expr = If(x < -delta, 0, x + delta)

    solver = Solver()
    solver.add(old_expr != new_expr)
    result = solver.check()
    if result == unsat:
        print("EQUIVALENT (UNSAT)")
        return 0
    if result == sat:
        model = solver.model()
        print(f"COUNTEREXAMPLE (SAT): x={model[x]}, delta={model[delta]}")
        return 1
    print(f"UNKNOWN: {result}")
    return 1


def _check_with_z3_binary() -> int:
    z3_bin = shutil.which("z3")
    if not z3_bin:
        sys.stderr.write(
            "[FAIL] z3-solver 패키지와 시스템 z3 바이너리를 모두 찾지 못했습니다.\n"
        )
        return 1
    proc = subprocess.run(
        [z3_bin, "-in"],
        input=_SMT2_EQUIV,
        capture_output=True,
        text=True,
        check=False,
    )
    first_line = next((line.strip() for line in proc.stdout.splitlines() if line.strip()), "")
    if proc.returncode == 0 and first_line == "unsat":
        print("EQUIVALENT (UNSAT)")
        return 0
    if first_line == "sat":
        print("COUNTEREXAMPLE (SAT)")
        return 1
    detail = proc.stderr.strip() or proc.stdout.strip() or f"exit={proc.returncode}"
    sys.stderr.write(f"[FAIL] z3 실행 오류: {detail}\n")
    return 1


def main() -> int:
    python_result = _check_with_python_binding()
    if python_result is not None:
        return python_result
    return _check_with_z3_binary()


if __name__ == "__main__":
    raise SystemExit(main())
