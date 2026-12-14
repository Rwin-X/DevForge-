"""Habit statistics over sets of completed days. Pure functions."""
from __future__ import annotations

from datetime import date, timedelta


def current_streak(days: set[date], today: date) -> int:
    """Consecutive completed days ending today, or yesterday when today is still open."""
    cursor = today if today in days else today - timedelta(days=1)
    count = 0
    while cursor in days:
        count += 1
        cursor -= timedelta(days=1)
    return count


def best_streak(days: set[date]) -> int:
    best = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return best


def completion_rate(days: set[date], today: date, window: int) -> float:
    if window <= 0:
        return 0.0
    start = today - timedelta(days=window - 1)
    return sum(1 for d in days if start <= d <= today) / window
