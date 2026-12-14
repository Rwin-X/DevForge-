"""Dashboard: quick capture, today's plan, key numbers, activity and recent notes."""
from __future__ import annotations

import datetime

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core.models import Task
from ..core.parsing import format_estimate, parse_quick_capture
from ..core.planner import DEFAULT_ESTIMATE_MIN, plan_day, rank_tasks
from .context import Context
from .focus_card import FocusCard
from .habits_view import HabitsCard
from .icons import IconButton
from .task_dialog import edit_task
from .task_widgets import task_meta
from .widgets import Card, ElidedLabel, EmptyState, ProgressLine, SparkLine, StatTile

HISTORY_DAYS = 14


class NoteLink(QPushButton):
    opened = pyqtSignal(int)

    def __init__(self, note_id: int, title: str, parent=None):
        super().__init__(title, parent)
        self.note_id = note_id
        self.setObjectName("link")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(self._emit)

    def _emit(self) -> None:
        self.opened.emit(self.note_id)


class TaskRow(QWidget):
    """One compact row: completion toggle, title, meta. Double-click edits."""

    def __init__(self, ctx: Context, task: Task, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.task_id = task.id
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.check = IconButton("check", size=26, icon_size=14, tooltip="Complete", checkable=True)
        self.check.setChecked(task.done)
        self.check.clicked.connect(self._on_check)
        col = QVBoxLayout()
        col.setSpacing(0)
        self.title = ElidedLabel(task.title)
        self.meta = ElidedLabel(task_meta(task, ctx.today()))
        self.meta.setObjectName("tertiary" if not task.is_overdue(ctx.today()) else "secondary")
        col.addWidget(self.title)
        col.addWidget(self.meta)
        lay.addWidget(self.check)
        lay.addLayout(col, 1)

    def _on_check(self, checked: bool) -> None:
        self.ctx.storage.set_status(self.task_id, "done" if checked else "todo", self.ctx.today())
        self.ctx.bus.tasks_changed.emit()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        task = self.ctx.storage.get_task(self.task_id)
        if task:
            edit_task(self.window(), self.ctx, task)


def _clear_layout(layout: QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


class DashboardView(QScrollArea):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        root = QWidget()
        self.setWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 24, 28, 28)
        outer.setSpacing(16)

        self.greeting = QLabel("")
        self.greeting.setObjectName("heading")
        self.date_label = QLabel("")
        self.date_label.setObjectName("secondary")
        head = QVBoxLayout()
        head.setSpacing(2)
        head.addWidget(self.greeting)
        head.addWidget(self.date_label)
        outer.addLayout(head)

        cap_row = QHBoxLayout()
        self.capture = QLineEdit()
        self.capture.setObjectName("capture")
        self.capture.setPlaceholderText("Capture a task:  Write report !high #work @Atlas ^fri ~1h30m")
        self.capture.returnPressed.connect(self._on_capture)
        add = IconButton("plus", size=40, icon_size=18, tooltip="Add task")
        add.clicked.connect(self._on_capture)
        cap_row.addWidget(self.capture, 1)
        cap_row.addWidget(add)
        outer.addLayout(cap_row)
        hint = QLabel("!high  priority     #tag     @project     ^today  ^tomorrow  ^fri  ^+3d     ~30m  ~1h30m  estimate")
        hint.setObjectName("tertiary")
        outer.addWidget(hint)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tiles = {key: StatTile(caption) for key, caption in (
            ("open", "OPEN TASKS"), ("due_today", "DUE TODAY"), ("overdue", "OVERDUE"),
            ("done_today", "DONE TODAY"), ("focus_today", "FOCUS MIN TODAY"), ("streak", "DAY STREAK"))}
        for tile in self.tiles.values():
            tiles.addWidget(tile, 1)
        outer.addLayout(tiles)

        cols = QHBoxLayout()
        cols.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        right = QVBoxLayout()
        right.setSpacing(16)

        self.plan_card = Card()
        ph = QHBoxLayout()
        t = QLabel("Today's plan")
        t.setObjectName("heading")
        self.plan_summary = QLabel("")
        self.plan_summary.setObjectName("tertiary")
        ph.addWidget(t)
        ph.addStretch(1)
        ph.addWidget(self.plan_summary)
        self.plan_card.body.addLayout(ph)
        self.plan_load = ProgressLine()
        self.plan_card.body.addWidget(self.plan_load)
        self.plan_rows = QVBoxLayout()
        self.plan_rows.setSpacing(0)
        self.plan_card.body.addLayout(self.plan_rows)
        left.addWidget(self.plan_card)

        self.habits_card = HabitsCard(ctx)
        left.addWidget(self.habits_card)

        self.up_card = Card()
        uh = QLabel("Next on the list")
        uh.setObjectName("heading")
        self.up_card.body.addWidget(uh)
        self.up_rows = QVBoxLayout()
        self.up_rows.setSpacing(0)
        self.up_card.body.addLayout(self.up_rows)
        left.addWidget(self.up_card)
        left.addStretch(1)

        self.focus = FocusCard(ctx)
        right.addWidget(self.focus)

        act = Card()
        ah = QLabel("Last 14 days")
        ah.setObjectName("heading")
        act.body.addWidget(ah)
        for attr, caption in (("spark_done", "Tasks completed"), ("spark_focus", "Focus minutes")):
            lab = QLabel(caption)
            lab.setObjectName("tertiary")
            spark = SparkLine(capacity=HISTORY_DAYS)
            spark.setFixedHeight(44)
            setattr(self, attr, spark)
            act.body.addWidget(lab)
            act.body.addWidget(spark)
        right.addWidget(act)

        self.notes_card = Card()
        nh = QLabel("Recent notes")
        nh.setObjectName("heading")
        self.notes_card.body.addWidget(nh)
        self.notes_rows = QVBoxLayout()
        self.notes_rows.setSpacing(2)
        self.notes_card.body.addLayout(self.notes_rows)
        right.addWidget(self.notes_card)
        right.addStretch(1)

        cols.addLayout(left, 3)
        cols.addLayout(right, 2)
        outer.addLayout(cols)
        outer.addStretch(1)

        ctx.bus.tasks_changed.connect(self.refresh)
        ctx.bus.notes_changed.connect(self.refresh)
        ctx.bus.focus_logged.connect(self.refresh)
        ctx.bus.settings_changed.connect(self.refresh)
        self.refresh()

    # --- actions ------------------------------------------------------------
    def focus_capture(self) -> None:
        self.capture.setFocus()

    def _on_capture(self) -> None:
        text = self.capture.text().strip()
        if not text:
            return
        parsed = parse_quick_capture(text, self.ctx.today())
        if not parsed.title:
            self.ctx.notify("Add a title before the tags", "error")
            return
        self.ctx.storage.add_task(Task(title=parsed.title, priority=parsed.priority, due=parsed.due,
                                       tags=parsed.tags, project=parsed.project, estimate_min=parsed.estimate_min))
        self.capture.clear()
        self.ctx.notify("Task added")
        self.ctx.bus.tasks_changed.emit()

    def _open_note(self, note_id: int) -> None:
        self.ctx.bus.open_note.emit(note_id)

    # --- rendering ------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        ctx, db, today = self.ctx, self.ctx.storage, self.ctx.today()
        hour = datetime.datetime.now().hour
        part = "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"
        self.greeting.setText(f"Good {part}")
        self.date_label.setText(today.strftime("%A, %B %d, %Y"))

        stats = db.stats(today)
        for key, tile in self.tiles.items():
            tile.set_value(str(stats[key]))

        open_tasks = db.list_tasks(include_done=False)
        planned, used = plan_day(open_tasks, today, ctx.capacity_min)
        done_today = db.completed_on(today)
        _clear_layout(self.plan_rows)
        if planned or done_today:
            for t in planned[:8]:
                self.plan_rows.addWidget(TaskRow(ctx, t))
            if len(planned) > 8:
                more = QLabel(f"+{len(planned) - 8} more in the plan")
                more.setObjectName("tertiary")
                self.plan_rows.addWidget(more)
            for t in done_today[:3]:
                self.plan_rows.addWidget(TaskRow(ctx, t))
        else:
            self.plan_rows.addWidget(EmptyState("check", "Nothing planned", "Capture a task above or open the Planner."))
        cap = max(ctx.capacity_min, 1)
        self.plan_summary.setText(f"{format_estimate(used) or '0m'} of {format_estimate(ctx.capacity_min)}")
        self.plan_load.set_value(min(1.0, used / cap))

        _clear_layout(self.up_rows)
        planned_ids = {t.id for t in planned}
        upcoming = [t for t in rank_tasks(open_tasks, today) if t.id not in planned_ids and t.due]
        upcoming.sort(key=lambda t: t.due)
        for t in upcoming[:5]:
            self.up_rows.addWidget(TaskRow(ctx, t))
        self.up_card.setVisible(bool(upcoming))

        self.spark_done.clear()
        for v in db.completed_by_day(HISTORY_DAYS, today):
            self.spark_done.push(v)
        self.spark_focus.clear()
        for v in db.focus_minutes_by_day(HISTORY_DAYS, today):
            self.spark_focus.push(v)

        _clear_layout(self.notes_rows)
        notes = db.list_notes(limit=6)
        for n in notes:
            link = NoteLink(n.id, n.title)
            link.opened.connect(self._open_note)
            self.notes_rows.addWidget(link)
        if not notes:
            self.notes_rows.addWidget(EmptyState("file", "No notes yet", "Press Ctrl+Shift+N to write one."))
        self.focus.reload_tasks()
