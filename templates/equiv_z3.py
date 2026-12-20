#!/usr/bin/env python3
"""Universal Z3 equivalence checker skeleton: proves old_rule(x) == new_rule(x) via UNSAT."""

from __future__ import annotations

import sys

try:
    from z3 import If, Int, Solver, sat, unsat
except ImportError:
    sys.stderr.write("[FAIL] z3-solver 패키지가 설치되어 있지 않습니다.\n")
    raise SystemExit(1) from None


def old_rule(x, delta):
    """Legacy branching domain rule encoded as a Z3 expression."""
    total = x + delta
    return If(total < 0, 0, total)


def new_rule(x, delta):
    """Refactored domain rule encoded as a Z3 expression."""
    return If(x < -delta, 0, x + delta)


def main() -> int:
    x = Int("x")
    delta = Int("delta")
    solver = Solver()
    solver.add(old_rule(x, delta) != new_rule(x, delta))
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


if __name__ == "__main__":
    raise SystemExit(main())
