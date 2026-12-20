"""Deliberately impure fixture under corpus/ that probe must ignore."""

from datetime import datetime


def impure_sample() -> datetime:
    return datetime.now()
