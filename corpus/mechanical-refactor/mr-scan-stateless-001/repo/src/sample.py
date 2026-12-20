"""Clean sample module for mechanical-refactor cross-tool corpus fixture."""


def normalize_amount(amount: int) -> int:
    if amount < 0:
        return 0
    return amount
