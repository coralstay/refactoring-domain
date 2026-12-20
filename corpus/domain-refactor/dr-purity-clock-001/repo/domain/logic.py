"""Sample impure domain module calling wall clock directly."""

from datetime import datetime


def is_expired(deadline: datetime) -> bool:
    return datetime.now() > deadline
