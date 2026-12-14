"""Habits: daily check-ins, streaks and a 4-week heat strip you can click to fix past days."""
from __future__ import annotations

import math
from datetime import date, timedelta

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..core.habits import best_streak, completion_rate, current_streak
from . import theme
from .context import Context
from .dialogs import confirm
from .icons import IconButton
from .widgets import Card, ElidedLabel, EmptyState, ProgressLine

STRIP_DAYS = 28
CELL, GAP = 14, 4


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


class HeatStrip(QWidget):
    """Last N days as small squares. Clicking a square toggles that day."""

    day_toggled = pyqtSignal(object)

    def __init__(self, parent=None, days: int = STRIP_DAYS):
        super().__init__(parent)
        self.count = days
        self.today = date.today()
        self.done: set[date] = set()
        self.setMouseTracking(True)
        self.setFixedSize(days * (CELL + GAP) - GAP, CELL + 2)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_data(self, done: set[date], today: date) -> None:
        self.done, self.today = done, today
        self.update()

    def _day_at(self, x: float) -> date | None:
        idx = int(x // (CELL + GAP))
        if 0 <= idx < self.count and (x % (CELL + GAP)) <= CELL:
            return self.today - timedelta(days=self.count - 1 - idx)
        return None

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(self.count):
            day = self.today - timedelta(days=self.count - 1 - i)
            rect = QRectF(i * (CELL + GAP), 1, CELL, CELL)
            on = day in self.done
            p.setBrush(QColor(theme.ACCENT if on else theme.BG_HOVER))
            p.setPen(QPen(QColor(theme.TEXT_SECONDARY), 1) if day == self.today else Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, 3, 3)
        p.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            day = self._day_at(event.position().x())
            if day:
                self.day_toggled.emit(day)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        day = self._day_at(event.position().x())
        self.setToolTip(day.strftime("%A, %b %d") if day else "")


class HabitRow(QWidget):
    changed = pyqtSignal()

    def __init__(self, ctx: Context, habit: dict, compact: bool = False, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.habit_id = habit["id"]
        self.name = habit["name"]
        today = ctx.today()
        days = ctx.storage.habit_days(self.habit_id)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 3, 0, 3)
        lay.setSpacing(12)
        self.check = IconButton("check", size=28, icon_size=15, tooltip="Done today", checkable=True)
        self.check.setChecked(today in days)
        self.check.clicked.connect(self._on_today)
        lay.addWidget(self.check)
        name = ElidedLabel(self.name)
        name.setMinimumWidth(110 if compact else 170)
        lay.addWidget(name, 1)
        streak = current_streak(days, today)
        text = f"{streak} day streak" if streak else "no streak"
        if not compact:
            text += f"  \u00b7  best {best_streak(days)}  \u00b7  {round(completion_rate(days, today, 30) * 100)}% (30d)"
        info = QLabel(text)
        info.setObjectName("secondary" if streak else "tertiary")
        lay.addWidget(info)
        if compact:
            return
        self.strip = HeatStrip()
        self.strip.set_data(days, today)
        self.strip.day_toggled.connect(self._on_day)
        lay.addWidget(self.strip)
        delete = IconButton("trash", size=28, icon_size=14, tooltip="Delete habit")
        delete.clicked.connect(self._on_delete)
        lay.addWidget(delete)

    def _on_today(self) -> None:
        self.ctx.storage.toggle_habit(self.habit_id, self.ctx.today())
        self.ctx.bus.habits_changed.emit()

    def _on_day(self, day: date) -> None:
        self.ctx.storage.toggle_habit(self.habit_id, day)
        self.ctx.bus.habits_changed.emit()

    def _on_delete(self) -> None:
        if confirm(self.window(), "Delete habit", f"Delete \"{self.name}\" and its history?", ok="Delete", danger=True):
            self.ctx.storage.delete_habit(self.habit_id)
            self.ctx.bus.habits_changed.emit()


class HabitsCard(Card):
    """Compact today's-habits checklist for the dashboard."""

    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        head = QHBoxLayout()
        title = QLabel("Habits today")
        title.setObjectName("heading")
        self.summary = QLabel("")
        self.summary.setObjectName("tertiary")
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(self.summary)
        self.body.addLayout(head)
        self.rows = QVBoxLayout()
        self.rows.setSpacing(0)
        self.body.addLayout(self.rows)
        ctx.bus.habits_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        _clear(self.rows)
        habits = self.ctx.storage.list_habits()
        today = self.ctx.today()
        done = 0
        for h in habits:
            row = HabitRow(self.ctx, h, compact=True)
            done += int(row.check.isChecked())
            self.rows.addWidget(row)
        self.summary.setText(f"{done} of {len(habits)}")
        self.setVisible(bool(habits))


class HabitsView(QScrollArea):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        root = QWidget()
        self.setWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(14)
        head = QHBoxLayout()
        title = QLabel("Habits")
        title.setObjectName("heading")
        self.summary = QLabel("")
        self.summary.setObjectName("secondary")
        head.addWidget(title)
        head.addSpacing(10)
        head.addWidget(self.summary)
        head.addStretch(1)
        lay.addLayout(head)
        self.progress = ProgressLine()
        lay.addWidget(self.progress)
        self.add_field = QLineEdit()
        self.add_field.setObjectName("capture")
        self.add_field.setPlaceholderText("Add a habit, for example: Read 20 minutes   (Enter)")
        self.add_field.returnPressed.connect(self._on_add)
        lay.addWidget(self.add_field)
        card = Card()
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        card.body.addLayout(self.rows)
        lay.addWidget(card)
        hint = QLabel("Click any square in the strip to mark or unmark that day. The outlined square is today.")
        hint.setObjectName("tertiary")
        lay.addWidget(hint)
        lay.addStretch(1)
        ctx.bus.habits_changed.connect(self.refresh)
        self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def _on_add(self) -> None:
        name = self.add_field.text().strip()
        if not name:
            return
        if name.lower() in (h["name"].lower() for h in self.ctx.storage.list_habits()):
            self.ctx.notify("That habit already exists", "error")
            return
        self.ctx.storage.add_habit(name)
        self.add_field.clear()
        self.ctx.bus.habits_changed.emit()

    def refresh(self) -> None:
        _clear(self.rows)
        habits = self.ctx.storage.list_habits()
        today = self.ctx.today()
        done = 0
        for h in habits:
            row = HabitRow(self.ctx, h)
            done += int(row.check.isChecked())
            self.rows.addWidget(row)
        if not habits:
            self.rows.addWidget(EmptyState("refresh", "No habits yet", "Add one above, then check it off each day."))
        self.summary.setText(f"{done} of {len(habits)} done today" if habits else "")
        self.progress.set_value(done / len(habits) if habits else 0)
