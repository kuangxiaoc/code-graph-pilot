from worse.hub import hub
from worse.target import fix_me


def entry() -> str:
    fix_me()
    return hub()
