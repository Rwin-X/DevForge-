"""Weekly planner: seven day columns plus a backlog. Drag cards to (re)schedule them."""
from __future__ import annotations

from datetime import date, timedelta

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListView, QPushButton, QVBoxLayout, QWidget

from ..core.parsing import format_estimate
from ..core.planner import DEFAULT_ESTIMATE_MIN, plan_day, week_days, week_start
from .context import Context
from .icons import IconButton
from .task_dialog import edit_task
from .task_widgets import TaskDropList
from .widgets import Card, ProgressLine


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


class DayColumn(Card):
    def __init__(self, target, parent=None):
        super().__init__(parent, padding=(8, 10, 8, 8), spacing=6)
        self.target = target
        self.head = QLabel("")
        self.head.setObjectName("columnTitle")
        self.load = QLabel("")
        self.load.setObjectName("tertiary")
        row = QHBoxLayout()
        row.addWidget(self.head)
        row.addStretch(1)
        row.addWidget(self.load)
        self.body.addLayout(row)
        self.bar = ProgressLine()
        self.body.addWidget(self.bar)
        self.list = TaskDropList(target, show_due=False, two_line=True)
        self.body.addWidget(self.list, 1)

    def set_heading(self, text: str, is_today: bool) -> None:
        self.head.setText(text)
        self.head.setObjectName("todayTitle" if is_today else "columnTitle")
        _repolish(self.head)


class PlannerView(QWidget):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._start = week_start(ctx.today(), ctx.monday_first)
        self._pending: tuple[list, object] | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(12)

        bar = QHBoxLayout()
        title = QLabel("Planner")
        title.setObjectName("heading")
        prev_btn = IconButton("chevron_left", size=30, tooltip="Previous week")
        next_btn = IconButton("chevron_right", size=30, tooltip="Next week")
        prev_btn.clicked.connect(self._prev)
        next_btn.clicked.connect(self._next)
        today_btn = QPushButton("This week")
        today_btn.clicked.connect(self._this_week)
        self.range_label = QLabel("")
        self.range_label.setObjectName("secondary")
        self.overdue_btn = QPushButton("Move overdue to today")
        self.overdue_btn.clicked.connect(self._move_overdue)
        auto_btn = QPushButton("Auto-plan today")
        auto_btn.setObjectName("primary")
        auto_btn.setToolTip("Schedule the best unscheduled tasks into today's capacity")
        auto_btn.clicked.connect(self._auto_plan)
        add_btn = QPushButton("New task")
        add_btn.clicked.connect(self._new_task)
        for w in (title, prev_btn, next_btn, today_btn, self.range_label):
            bar.addWidget(w)
        bar.addStretch(1)
        for w in (self.overdue_btn, add_btn, auto_btn):
            bar.addWidget(w)
        root.addLayout(bar)

        cols = QHBoxLayout()
        cols.setSpacing(8)
        self.days: list[DayColumn] = []
        for _ in range(7):
            col = DayColumn(None)
            col.list.dropped.connect(self._on_drop)
            col.list.itemDoubleClicked.connect(self._on_double_click)
            cols.addWidget(col, 1)
            self.days.append(col)
        root.addLayout(cols, 1)

        self.backlog_card = Card()
        self.backlog_head = QLabel("BACKLOG  (NO DATE)")
        self.backlog_head.setObjectName("columnTitle")
        self.backlog_card.body.addWidget(self.backlog_head)
        self.backlog = TaskDropList(None, show_due=False, item_width=240)
        self.backlog.setFlow(QListView.Flow.LeftToRight)
        self.backlog.setWrapping(True)
        self.backlog.setResizeMode(QListView.ResizeMode.Adjust)
        self.backlog.setMovement(QListView.Movement.Static)
        self.backlog.setGridSize(QSize(250, 60))
        self.backlog.setFixedHeight(128)
        self.backlog.dropped.connect(self._on_drop)
        self.backlog.itemDoubleClicked.connect(self._on_double_click)
        self.backlog_card.body.addWidget(self.backlog)
        root.addWidget(self.backlog_card)

        ctx.bus.tasks_changed.connect(self.refresh)
        ctx.bus.settings_changed.connect(self._on_settings)
        self.refresh()

    # --- navigation -----------------------------------------------------------
    def _prev(self) -> None:
        self._start -= timedelta(days=7)
        self.refresh()

    def _next(self) -> None:
        self._start += timedelta(days=7)
        self.refresh()

    def _this_week(self) -> None:
        self._start = week_start(self.ctx.today(), self.ctx.monday_first)
        self.refresh()

    def _on_settings(self) -> None:
        self._start = week_start(self._start, self.ctx.monday_first)
        self.refresh()

    # --- data ---------------------------------------------------------------------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        db, today = self.ctx.storage, self.ctx.today()
        days = week_days(self._start)
        self.range_label.setText(f"{days[0].strftime('%b %d')} \u2013 {days[-1].strftime('%b %d, %Y')}")
        cap = max(self.ctx.capacity_min, 1)
        week_tasks = db.list_tasks(include_done=False, due_between=(days[0], days[-1]))
        by_day: dict[date, list] = {d: [] for d in days}
        for t in week_tasks:
            by_day[t.due].append(t)
        for col, d in zip(self.days, days):
            tasks = sorted(by_day[d], key=lambda t: (-t.priority, t.id))
            col.target = d
            col.list.target = d
            col.list.set_tasks(tasks, today)
            used = sum(t.estimate_min or DEFAULT_ESTIMATE_MIN for t in tasks)
            col.set_heading(d.strftime("%a %d").upper(), d == today)
            col.load.setText(format_estimate(used) if used else "")
            col.bar.set_value(min(1.0, used / cap))
        backlog = db.list_tasks(include_done=False, no_due=True)
        self.backlog.set_tasks(backlog, today)
        self.backlog_head.setText(f"BACKLOG  (NO DATE)  {len(backlog)}")
        self.backlog_card.setVisible(True)
        overdue = db.stats(today)["overdue"]
        self.overdue_btn.setVisible(overdue > 0)
        self.overdue_btn.setText(f"Move {overdue} overdue to today")

    # --- actions ------------------------------------------------------------------
    def _new_task(self) -> None:
        edit_task(self.window(), self.ctx)

    def _on_double_click(self, item) -> None:
        t = self.ctx.storage.get_task(int(item.data(Qt.ItemDataRole.UserRole)))
        if t:
            edit_task(self.window(), self.ctx, t)

    def _on_drop(self, ids: list, target) -> None:
        self._pending = (ids, target)
        QTimer.singleShot(0, self._apply_drop)

    def _apply_drop(self) -> None:
        if not self._pending:
            return
        ids, target = self._pending
        self._pending = None
        changed = False
        for tid in ids:
            t = self.ctx.storage.get_task(tid)
            if t and t.due != target:
                t.due = target
                self.ctx.storage.update_task(t)
                changed = True
        if changed:
            self.ctx.bus.tasks_changed.emit()

    def _move_overdue(self) -> None:
        today = self.ctx.today()
        moved = 0
        for t in self.ctx.storage.list_tasks(include_done=False, due_on_or_before=today - timedelta(days=1)):
            t.due = today
            self.ctx.storage.update_task(t)
            moved += 1
        if moved:
            self.ctx.notify(f"Moved {moved} overdue task{'s' if moved != 1 else ''} to today")
            self.ctx.bus.tasks_changed.emit()

    def _auto_plan(self) -> None:
        today = self.ctx.today()
        open_tasks = self.ctx.storage.list_tasks(include_done=False)
        chosen, used = plan_day(open_tasks, today, self.ctx.capacity_min)
        scheduled = 0
        for t in chosen:
            if t.due is None:
                t.due = today
                self.ctx.storage.update_task(t)
                scheduled += 1
        if scheduled:
            self.ctx.notify(f"Scheduled {scheduled} task{'s' if scheduled != 1 else ''} for today ({format_estimate(used)} planned)")
            self.ctx.bus.tasks_changed.emit()
        else:
            self.ctx.notify("Nothing new to schedule: today's plan already fits")
