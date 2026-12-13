"""Scheduling logic: priority scoring, daily plan, recurrence, week helpers."""
from __future__ import annotations

import calendar
from datetime import date, timedelta

from .models import Task

DEFAULT_ESTIMATE_MIN = 30


def task_score(task: Task, today: date) -> float:
    """Higher means do it sooner. Combines priority, urgency and effort."""
    if task.done:
        return -1.0
    score = task.priority * 10.0
    if task.due is not None:
        days = (task.due - today).days
        if days < 0:
            score += 30 + min(-days, 10)
        elif days == 0:
            score += 25
        elif days <= 7:
            score += 20 - days * 2
        else:
            score += max(0.0, 6 - days / 7)
    if task.status == "doing":
        score += 6
    est = task.estimate_min or DEFAULT_ESTIMATE_MIN
    if est <= 15:
        score += 2  # quick wins get a small nudge
    elif est >= 240:
        score -= 2
    return score


def rank_tasks(tasks: list[Task], today: date) -> list[Task]:
    return sorted((t for t in tasks if not t.done), key=lambda t: (-task_score(t, today), t.id))


def plan_day(tasks: list[Task], today: date, capacity_min: int) -> tuple[list[Task], int]:
    """Greedy fill of the day by score until capacity is used.

    Future-dated work is skipped unless high priority. If the single most urgent
    task alone exceeds capacity it is still planned, so the day is never empty.
    """
    chosen: list[Task] = []
    used = 0
    for t in rank_tasks(tasks, today):
        if t.due is not None and t.due > today and t.priority < 3:
            continue  # future work does not belong in today's plan unless it is high priority
        est = t.estimate_min or DEFAULT_ESTIMATE_MIN
        must = t.due is not None and t.due <= today
        if used + est <= capacity_min or (must and not chosen):
            chosen.append(t)
            used += est
    return chosen, used


def add_months(d: date, months: int) -> date:
    idx = d.year * 12 + (d.month - 1) + months
    year, month = divmod(idx, 12)
    month += 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def next_occurrence(due: date | None, recurrence: str, today: date) -> date | None:
    """Next due date after completing a recurring task, never in the past."""
    if not recurrence:
        return None
    base = due or today
    step = {"daily": lambda d: d + timedelta(days=1),
            "weekly": lambda d: d + timedelta(days=7),
            "monthly": lambda d: add_months(d, 1)}.get(recurrence)
    if step is None:
        return None
    nxt = step(base)
    guard = 0
    while nxt <= today and guard < 1000:
        nxt = step(nxt)
        guard += 1
    return nxt


def week_start(d: date, monday_first: bool = True) -> date:
    offset = d.weekday() if monday_first else (d.weekday() + 1) % 7
    return d - timedelta(days=offset)


def week_days(start: date) -> list[date]:
    return [start + timedelta(days=i) for i in range(7)]
