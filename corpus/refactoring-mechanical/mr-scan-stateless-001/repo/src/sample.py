"""Clean sample module for refactoring-mechanical cross-tool corpus fixture."""


def normalize_amount(amount: int) -> int:
    if amount < 0:
        return 0
    return amount
