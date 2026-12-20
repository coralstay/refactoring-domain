"""Clean domain core placeholder for Quint corpus fixture."""


def next_state(state: str, action: str) -> str:
    if state == "INIT" and action == "activate":
        return "ACTIVE"
    if state == "ACTIVE" and action == "complete":
        return "DONE"
    if state == "ACTIVE" and action == "cancel":
        return "CANCELLED"
    return state
