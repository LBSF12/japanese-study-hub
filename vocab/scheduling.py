"""Simple spaced-repetition scheduler (a reduced SM-2 variant).

Each word has an ease factor (default 2.5, minimum 1.3), an interval in days,
a repetition count and a lapse count. Ratings:

* Again: forgotten. Repetitions reset, interval 0, ease -0.20, lapse +1,
  due again in 10 minutes. The word enters the mistake notebook.
* Hard:  ease -0.15. First success: 1 day; otherwise interval x 1.2 (at least +1 day).
* Good:  first success 1 day, second 3 days, then interval x ease (at least +1 day).
* Easy:  ease +0.15. First success 4 days, otherwise interval x ease x 1.3 (at least +1 day).

Intervals are capped at 365 days. See docs/decisions.md.
"""

from dataclasses import dataclass
from datetime import timedelta

RATINGS = ("again", "hard", "good", "easy")
MIN_EASE = 1.3
MAX_INTERVAL_DAYS = 365
RELEARN_DELAY = timedelta(minutes=10)


@dataclass
class Outcome:
    ease: float
    interval_days: int
    repetitions: int
    lapses: int
    due_delta: timedelta


def compute(ease: float, interval_days: int, repetitions: int, lapses: int, rating: str) -> Outcome:
    if rating not in RATINGS:
        raise ValueError(f"Unknown rating: {rating!r}")

    if rating == "again":
        return Outcome(max(MIN_EASE, ease - 0.20), 0, 0, lapses + 1, RELEARN_DELAY)

    if rating == "hard":
        ease = max(MIN_EASE, ease - 0.15)
        interval = 1 if repetitions == 0 else max(interval_days + 1, round(interval_days * 1.2))
    elif rating == "good":
        if repetitions == 0:
            interval = 1
        elif repetitions == 1:
            interval = max(3, interval_days + 1)
        else:
            interval = max(interval_days + 1, round(interval_days * ease))
    else:  # easy
        ease = ease + 0.15
        interval = 4 if repetitions == 0 else max(interval_days + 1, round(interval_days * ease * 1.3))

    interval = min(interval, MAX_INTERVAL_DAYS)
    return Outcome(round(ease, 2), interval, repetitions + 1, lapses, timedelta(days=interval))


def apply_rating(state, rating: str, now):
    """Update a ReviewState instance in place (not saved). Returns the Outcome."""
    outcome = compute(state.ease, state.interval_days, state.repetitions, state.lapses, rating)
    state.ease = outcome.ease
    state.interval_days = outcome.interval_days
    state.repetitions = outcome.repetitions
    state.lapses = outcome.lapses
    state.due_at = now + outcome.due_delta
    state.last_reviewed_at = now
    state.last_rating = rating
    if rating == "again":
        state.last_lapse_at = now
    return outcome


def describe_delta(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes}m"
    days = delta.days
    if days < 30:
        return f"{days}d"
    if days < 365:
        return f"{round(days / 30, 1):g}mo"
    return f"{round(days / 365, 1):g}y"


def preview(state) -> dict:
    """Next-interval labels for each rating button, e.g. {'good': '3d'}."""
    if state is None:
        ease, interval, reps, lapses = 2.5, 0, 0, 0
    else:
        ease, interval, reps, lapses = state.ease, state.interval_days, state.repetitions, state.lapses
    return {r: describe_delta(compute(ease, interval, reps, lapses, r).due_delta) for r in RATINGS}
