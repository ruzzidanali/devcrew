"""Tiny run-wide counters so any caller (eval runner, trace report) can measure cost of a stage."""
STATS = {"calls": 0, "tokens_in": 0, "tokens_out": 0, "retries": 0}


def reset():
    for k in STATS:
        STATS[k] = 0


def add(**kw):
    for k, v in kw.items():
        STATS[k] = STATS.get(k, 0) + v


def snapshot() -> dict:
    return dict(STATS)
