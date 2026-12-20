"""Pure domain core paired with Z3 equivalence fixture."""


def clamp_sum(x: int, delta: int) -> int:
    return 0 if x < -delta else x + delta
