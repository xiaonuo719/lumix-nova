"""Offline UI state model only. No camera, radio or file access."""

TRANSITIONS = {
    "IDLE": {"SELECT": "BROWSING"},
    "BROWSING": {"FOUND": "READY", "TIMEOUT": "TIMED_OUT", "CANCEL": "CANCELLED"},
    "READY": {"SEND": "WAITING", "CANCEL": "CANCELLED"},
    "WAITING": {
        "ACCEPT": "SENDING",
        "REJECT": "DECLINED",
        "CANCEL": "CANCELLED",
        "TIMEOUT": "TIMED_OUT",
    },
    "SENDING": {"DONE": "COMPLETE", "FAIL": "FAILED", "CANCEL": "CANCELLED"},
}


def step(state: str, event: str) -> str:
    try:
        return TRANSITIONS[state][event]
    except KeyError as err:
        raise ValueError(f"Invalid event {event} in {state}") from err


def replay(events):
    state = "IDLE"
    for event in events:
        state = step(state, event)
    return state
