"""Pomodoro-style focus timer. Completed focus blocks are logged to storage."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel

from ..core.planner import rank_tasks
from .context import Context
from .icons import IconButton
from .widgets import Card, ProgressLine


class FocusCard(Card):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._mode = "focus"
        self._running = False
        self._total = self._minutes_for("focus") * 60
        self._remaining = float(self._total)
        self._deadline = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._tick)

        header = QHBoxLayout()
        title = QLabel("Focus")
        title.setObjectName("heading")
        self.mode_label = QLabel("Focus block")
        self.mode_label.setObjectName("tertiary")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.mode_label)
        self.body.addLayout(header)

        self.clock = QLabel("25:00")
        self.clock.setObjectName("clock")
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.addWidget(self.clock)

        self.progress = ProgressLine()
        self.body.addWidget(self.progress)

        self.task_combo = QComboBox()
        self.body.addWidget(self.task_combo)

        row = QHBoxLayout()
        row.addStretch(1)
        self.toggle_btn = IconButton("play", size=36, icon_size=18, tooltip="Start")
        self.toggle_btn.clicked.connect(self.toggle)
        self.reset_btn = IconButton("refresh", size=36, icon_size=16, tooltip="Reset")
        self.reset_btn.clicked.connect(self.reset)
        row.addWidget(self.toggle_btn)
        row.addWidget(self.reset_btn)
        row.addStretch(1)
        self.body.addLayout(row)
        self._render()
        self.reload_tasks()
        ctx.bus.settings_changed.connect(self._on_settings)

    # --- helpers --------------------------------------------------------
    def _minutes_for(self, mode: str) -> int:
        if mode == "focus":
            return int(self.ctx.settings.get("focus/minutes", 25, int))
        return int(self.ctx.settings.get("focus/break_minutes", 5, int))

    def reload_tasks(self) -> None:
        current = self.task_combo.currentData()
        self.task_combo.blockSignals(True)
        self.task_combo.clear()
        self.task_combo.addItem("No specific task", None)
        for t in rank_tasks(self.ctx.storage.list_tasks(include_done=False), self.ctx.today())[:25]:
            self.task_combo.addItem(t.title, t.id)
        idx = self.task_combo.findData(current)
        self.task_combo.setCurrentIndex(max(idx, 0))
        self.task_combo.blockSignals(False)

    def _render(self) -> None:
        secs = max(0, int(self._remaining + 0.999))
        self.clock.setText(f"{secs // 60:02d}:{secs % 60:02d}")
        self.progress.set_value(1 - self._remaining / self._total if self._total else 0)
        self.mode_label.setText("Focus block" if self._mode == "focus" else "Break")
        self.toggle_btn.set_icon_name("pause" if self._running else "play")
        self.toggle_btn.setToolTip("Pause" if self._running else "Start")

    # --- control ----------------------------------------------------------
    def toggle(self) -> None:
        if self._running:
            self._remaining = max(0.0, self._deadline - time.monotonic())
            self._running = False
            self._timer.stop()
        else:
            self._deadline = time.monotonic() + self._remaining
            self._running = True
            self._timer.start()
        self._render()

    def reset(self) -> None:
        self._running = False
        self._timer.stop()
        self._total = self._minutes_for(self._mode) * 60
        self._remaining = float(self._total)
        self._render()

    def _on_settings(self) -> None:
        if not self._running and self._remaining == self._total:
            self.reset()

    def _tick(self) -> None:
        self._remaining = max(0.0, self._deadline - time.monotonic())
        if self._remaining <= 0:
            self._finish()
        else:
            self._render()

    def _finish(self) -> None:
        self._timer.stop()
        self._running = False
        QApplication.beep()
        if self._mode == "focus":
            minutes = max(1, round(self._total / 60))
            self.ctx.storage.log_focus(minutes, self.task_combo.currentData())
            self.ctx.bus.focus_logged.emit()
            self.ctx.notify(f"Focus block complete: {minutes} min logged")
            self._mode = "break"
        else:
            self.ctx.notify("Break over")
            self._mode = "focus"
        self._total = self._minutes_for(self._mode) * 60
        self._remaining = float(self._total)
        self._render()
