"""Plain dataclasses shared by storage, planner and UI."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

STATUSES = ("todo", "doing", "done")
STATUS_LABELS = {"todo": "To do", "doing": "In progress", "done": "Done"}
PRIORITY_LABELS = {0: "None", 1: "Low", 2: "Medium", 3: "High"}
RECURRENCES = ("", "daily", "weekly", "monthly")
RECURRENCE_LABELS = {"": "Does not repeat", "daily": "Daily", "weekly": "Weekly", "monthly": "Monthly"}


@dataclass
class Task:
    id: int = 0
    title: str = ""
    notes: str = ""
    status: str = "todo"
    priority: int = 0
    project: str = ""
    tags: list[str] = field(default_factory=list)
    due: date | None = None
    estimate_min: int = 0
    recurrence: str = ""
    created_at: datetime | None = None
    completed_at: datetime | None = None
    note_id: int | None = None

    @property
    def done(self) -> bool:
        return self.status == "done"

    def is_overdue(self, today: date) -> bool:
        return self.due is not None and not self.done and self.due < today


@dataclass
class Note:
    id: int = 0
    title: str = ""
    body: str = ""
    tags: list[str] = field(default_factory=list)
    pinned: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


@dataclass
class SearchHit:
    kind: str  # "task" or "note"
    ref_id: int
    title: str
    snippet: str = ""
