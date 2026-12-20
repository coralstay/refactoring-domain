"""Sample pure domain module injecting clock and seed explicitly."""

from __future__ import annotations

from datetime import datetime


def is_expired(now: datetime, deadline: datetime) -> bool:
    return now > deadline
