"""Period summaries and the weekly-review note."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta

from .habits import completion_rate
from .models import Note, Task
from .storage import Storage


@dataclass
class Summary:
    start: date
    end: date
    completed: list[Task] = field(default_factory=list)
    focus_min: int = 0
    notes: list[Note] = field(default_factory=list)
    habit_rates: dict[str, float] = field(default_factory=dict)
    focus_by_project: dict[str, int] = field(default_factory=dict)
    completed_by_project: dict[str, int] = field(default_factory=dict)

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def build_summary(db: Storage, start: date, end: date) -> Summary:
    s = Summary(start=start, end=end)
    s.completed = db.completed_between(start, end)
    s.notes = db.notes_updated_between(start, end)
    s.focus_by_project = db.focus_by_project(start, end)
    s.focus_min = sum(s.focus_by_project.values())
    s.completed_by_project = db.completed_by_project(start, end)
    for h in db.list_habits():
        s.habit_rates[h["name"]] = completion_rate(db.habit_days(h["id"]), end, s.days)
    return s


def review_title(start: date) -> str:
    iso = start.isocalendar()
    return f"Weekly review {iso.year}-W{iso.week:02d}"


def _hm(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def review_markdown(s: Summary) -> str:
    lines = [f"# {review_title(s.start)}", "", "#review", "",
             f"{s.start.strftime('%b %d')} to {s.end.strftime('%b %d, %Y')}", "", "## Numbers", "",
             f"- Tasks completed: **{len(s.completed)}**",
             f"- Focus time: **{_hm(s.focus_min)}**",
             f"- Notes touched: **{len(s.notes)}**", ""]
    if s.habit_rates:
        lines += ["## Habits", ""]
        lines += [f"- {name}: {round(rate * 100)}%" for name, rate in sorted(s.habit_rates.items())]
        lines.append("")
    if s.completed:
        lines += ["## Done", ""]
        lines += [f"- {t.title}" + (f" ({t.project})" if t.project else "") for t in s.completed[:40]]
        lines.append("")
    if s.focus_by_project:
        lines += ["## Where the focus went", ""]
        for proj, mins in sorted(s.focus_by_project.items(), key=lambda kv: -kv[1]):
            lines.append(f"- {proj}: {_hm(mins)}")
        lines.append("")
    if s.notes:
        lines += ["## Notes I worked on", ""]
        lines += [f"- [[{n.title}]]" for n in s.notes[:25] if not n.title.startswith("Weekly review")]
        lines.append("")
    lines += ["## Reflection", "", "- What went well:", "- What got in the way:", "- One change for next week:", "",
              "## Next week", "", "- [ ] ", ""]
    return "\n".join(lines)


def last_full_week(today: date, monday_first: bool = True) -> tuple[date, date]:
    """Start and end of the most recent complete week."""
    offset = today.weekday() if monday_first else (today.weekday() + 1) % 7
    this_start = today - timedelta(days=offset)
    return this_start - timedelta(days=7), this_start - timedelta(days=1)
