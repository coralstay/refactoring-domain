#!/usr/bin/env python3
"""Universal JSON Lines stdin/stdout differential oracle adapter skeleton (Python 3.9+ stdlib)."""

from __future__ import annotations

import json
import sys
from typing import Any


def evaluate_domain(payload: Any, *, seed: int, step: int) -> dict[str, Any]:
    """Replace this pure function with a call into your repository's pure domain core."""
    _ = (seed, step)
    if isinstance(payload, dict) and "x" in payload and "delta" in payload:
        total = int(payload["x"]) + int(payload["delta"])
        return {"ok": True, "output": {"result": max(0, total)}}
    return {"ok": True, "output": payload}


def main() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req = json.loads(line)
        resp = evaluate_domain(
            req.get("input"),
            seed=int(req.get("seed", 0)),
            step=int(req.get("step", 0)),
        )
        sys.stdout.write(json.dumps(resp, ensure_ascii=False, sort_keys=True) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
