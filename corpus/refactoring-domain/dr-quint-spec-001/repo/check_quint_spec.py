"""Run Quint typecheck and offline TypeScript simulation on spec.qnt."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys


def main() -> int:
    search_path = f"/opt/homebrew/bin:{os.environ.get('PATH', '')}"
    quint_bin = shutil.which("quint", path=search_path)
    if not quint_bin:
        sys.stderr.write("quint binary not found\n")
        return 1
    typecheck = subprocess.run(
        [quint_bin, "typecheck", "spec.qnt"],
        capture_output=True,
        text=True,
        timeout=15,
        shell=False,
        check=False,
    )
    if typecheck.returncode != 0:
        sys.stderr.write(typecheck.stderr or typecheck.stdout)
        return 1
    sim = subprocess.run(
        [
            quint_bin,
            "run",
            "--backend=typescript",
            "--main=DomainStateMachine",
            "--invariant=inv",
            "--max-steps=5",
            "--max-samples=100",
            "spec.qnt",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        shell=False,
        check=False,
    )
    if sim.returncode != 0 or "No violation found" not in sim.stdout:
        sys.stderr.write(sim.stderr or sim.stdout)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
