"""Run Z3 binary on equiv.smt2 and assert UNSAT (100% rule equivalence)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys


def main() -> int:
    search_path = f"/opt/homebrew/bin:{os.environ.get('PATH', '')}"
    z3_bin = shutil.which("z3", path=search_path)
    if not z3_bin:
        sys.stderr.write("z3 binary not found\n")
        return 1
    proc = subprocess.run(
        [z3_bin, "-smt2", "equiv.smt2"],
        capture_output=True,
        text=True,
        timeout=15,
        shell=False,
        check=False,
    )
    if proc.returncode != 0 or proc.stdout.strip() != "unsat":
        sys.stderr.write(f"expected unsat, got exit={proc.returncode} out={proc.stdout!r}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
