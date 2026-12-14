"""Insights: trends over time and a one-click weekly review note."""
from __future__ import annotations

from datetime import timedelta

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from ..core.insights import build_summary, last_full_week, review_markdown, review_title
from . import theme
from .context import Context
from .widgets import Card, EmptyState, ProgressLine, StatTile

RANGES = [("Last 7 days", 7), ("Last 30 days", 30), ("Last 90 days", 90)]


def _hm(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


class BarChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.values: list[float] = []
        self.labels: list[str] = []
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_data(self, values: list[float], labels: list[str]) -> None:
        self.values, self.labels = values, labels
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self.values)
        if not n:
            return
        font = QFont(self.font())
        font.setPixelSize(10)
        p.setFont(font)
        left, bottom, top = 30, 18, 8
        w, h = self.width() - left - 4, self.height() - bottom - top
        peak = max(max(self.values), 1)
        p.setPen(QColor(theme.TEXT_TERTIARY))
        p.drawText(QRectF(0, top - 5, left - 6, 12), int(Qt.AlignmentFlag.AlignRight), f"{peak:g}")
        p.drawText(QRectF(0, top + h - 8, left - 6, 12), int(Qt.AlignmentFlag.AlignRight), "0")
        line = QColor(theme.BORDER)
        p.setPen(line)
        p.drawLine(left, top + h, left + w, top + h)
        slot = w / n
        bar_w = max(2.0, min(slot * 0.68, 26.0))
        every = max(1, n // 8)
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self.values):
            bh = h * (v / peak)
            x = left + i * slot + (slot - bar_w) / 2
            p.setBrush(QColor(theme.ACCENT if v else theme.BG_HOVER))
            p.drawRoundedRect(QRectF(x, top + h - max(bh, 2), bar_w, max(bh, 2)), 2, 2)
        p.setPen(QColor(theme.TEXT_TERTIARY))
        for i in range(0, n, every):
            x = left + i * slot
            p.drawText(QRectF(x - 6, top + h + 3, slot + 12, 12), int(Qt.AlignmentFlag.AlignHCenter), self.labels[i])
        p.end()


def _clear(layout: QVBoxLayout) -> None:
    while layout.count():
        w = layout.takeAt(0).widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()


class InsightsView(QScrollArea):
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

        bar = QHBoxLayout()
        title = QLabel("Insights")
        title.setObjectName("heading")
        self.range = QComboBox()
        for label, days in RANGES:
            self.range.addItem(label, days)
        self.range.setCurrentIndex(1)
        self.review_btn = QPushButton("Create weekly review note")
        self.review_btn.setObjectName("primary")
        self.review_btn.setToolTip("Summarises last week and links the notes you worked on")
        self.review_btn.clicked.connect(self.create_review)
        bar.addWidget(title)
        bar.addSpacing(10)
        bar.addWidget(self.range)
        bar.addStretch(1)
        bar.addWidget(self.review_btn)
        lay.addLayout(bar)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tiles = {k: StatTile(c) for k, c in (("done", "TASKS COMPLETED"), ("focus", "FOCUS TIME"),
                                                  ("avg", "AVG PER DAY"), ("best", "BEST DAY"))}
        for t in self.tiles.values():
            tiles.addWidget(t, 1)
        lay.addLayout(tiles)

        self.done_chart = BarChart()
        self.focus_chart = BarChart()
        for heading, chart in (("Tasks completed per day", self.done_chart), ("Focus minutes per day", self.focus_chart)):
            card = Card()
            h = QLabel(heading)
            h.setObjectName("heading")
            card.body.addWidget(h)
            card.body.addWidget(chart)
            lay.addWidget(card)

        split = QHBoxLayout()
        split.setSpacing(14)
        split.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.proj_card, self.proj_rows = self._list_card("By project")
        self.habit_card, self.habit_rows = self._list_card("Habit consistency")
        split.addWidget(self.proj_card, 1)
        split.addWidget(self.habit_card, 1)
        lay.addLayout(split)
        lay.addStretch(1)

        self.range.currentIndexChanged.connect(self.refresh)
        for sig in (ctx.bus.tasks_changed, ctx.bus.focus_logged, ctx.bus.habits_changed):
            sig.connect(self._maybe_refresh)
        self.refresh()

    def _list_card(self, heading: str) -> tuple[Card, QVBoxLayout]:
        card = Card()
        h = QLabel(heading)
        h.setObjectName("heading")
        card.body.addWidget(h)
        rows = QVBoxLayout()
        rows.setSpacing(8)
        card.body.addLayout(rows)
        return card, rows

    def _maybe_refresh(self) -> None:
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        db, today = self.ctx.storage, self.ctx.today()
        days = int(self.range.currentData())
        start = today - timedelta(days=days - 1)
        done = db.completed_by_day(days, today)
        focus = db.focus_minutes_by_day(days, today)
        labels = [(start + timedelta(days=i)).strftime("%d") for i in range(days)]
        self.done_chart.set_data(done, labels)
        self.focus_chart.set_data(focus, labels)
        self.tiles["done"].set_value(str(sum(done)))
        self.tiles["focus"].set_value(_hm(sum(focus)))
        self.tiles["avg"].set_value(f"{sum(done) / days:.1f}")
        self.tiles["best"].set_value(str(max(done) if done else 0))

        s = build_summary(db, start, today)
        _clear(self.proj_rows)
        projects = sorted(set(s.completed_by_project) | set(s.focus_by_project),
                          key=lambda p: (-s.focus_by_project.get(p, 0), -s.completed_by_project.get(p, 0), p))
        top = max([s.focus_by_project.get(p, 0) for p in projects] + [1])
        for p in projects[:8]:
            self.proj_rows.addWidget(self._metric_row(
                p, f"{s.completed_by_project.get(p, 0)} done  \u00b7  {_hm(s.focus_by_project.get(p, 0))}",
                s.focus_by_project.get(p, 0) / top))
        if not projects:
            self.proj_rows.addWidget(EmptyState("check", "Nothing yet", "Complete tasks or log focus to see this."))

        _clear(self.habit_rows)
        for name, rate in sorted(s.habit_rates.items(), key=lambda kv: -kv[1])[:8]:
            self.habit_rows.addWidget(self._metric_row(name, f"{round(rate * 100)}%", rate))
        if not s.habit_rates:
            self.habit_rows.addWidget(EmptyState("refresh", "No habits yet", "Add some in the Habits view."))

    def _metric_row(self, name: str, value: str, fraction: float) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(3)
        top = QHBoxLayout()
        a = QLabel(name)
        b = QLabel(value)
        b.setObjectName("tertiary")
        top.addWidget(a)
        top.addStretch(1)
        top.addWidget(b)
        v.addLayout(top)
        bar = ProgressLine()
        bar.set_value(max(0.0, min(1.0, fraction)))
        v.addWidget(bar)
        return w

    def create_review(self) -> None:
        db, today = self.ctx.storage, self.ctx.today()
        start, end = last_full_week(today, self.ctx.monday_first)
        title = review_title(start)
        note = db.note_by_title(title)
        if note is None:
            note = db.add_note(title, review_markdown(build_summary(db, start, end)))
            self.ctx.bus.notes_changed.emit()
            self.ctx.notify("Weekly review created", "success")
        self.ctx.bus.open_note.emit(note.id)
