"""Preferences, data export and backup."""
from __future__ import annotations

from datetime import datetime

from PyQt6.QtWidgets import (QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSpinBox,
                             QVBoxLayout, QWidget)

from ..core.storage import backup_database, export_markdown
from .context import Context
from .widgets import Card, ProgressLine
from .workers import run_task

SHORTCUTS = [
    ("Ctrl+K", "Search notes and tasks, run commands"), ("Ctrl+N", "New task"), ("Ctrl+Shift+N", "New note"),
    ("Ctrl+D", "Open today's daily note"), ("Ctrl+L", "Insert a note link (in the editor)"),
    ("Ctrl+click", "Follow a [[link]] in the editor"), ("Ctrl+1 \u2026 6", "Switch between views"),
    ("Space", "Complete the selected task (Tasks list)"), ("Delete", "Delete the selected task (Tasks list)"),
]


class SettingsView(QScrollArea):
    def __init__(self, ctx: Context, data_path: str, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.data_path = data_path
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        root = QWidget()
        self.setWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(28, 24, 28, 28)
        lay.setSpacing(16)
        title = QLabel("Settings")
        title.setObjectName("heading")
        lay.addWidget(title)

        plan = Card()
        plan.body.addWidget(self._heading("Planning and focus"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(8)
        self.capacity = self._spin(1, 16, ctx.capacity_min // 60, " h")
        self.focus_min = self._spin(5, 120, int(ctx.settings.get("focus/minutes", 25, int)), " min")
        self.break_min = self._spin(1, 60, int(ctx.settings.get("focus/break_minutes", 5, int)), " min")
        self.week_btn = QPushButton("")
        self.week_btn.clicked.connect(self._toggle_week)
        self._render_week()
        rows = [("Daily capacity", self.capacity, "How much work fits into one day"),
                ("Focus block", self.focus_min, "Length of a focus session"),
                ("Break", self.break_min, "Length of a break"),
                ("Week starts on", self.week_btn, "Used by the Planner")]
        for i, (name, widget, hint) in enumerate(rows):
            lab = QLabel(name)
            h = QLabel(hint)
            h.setObjectName("tertiary")
            grid.addWidget(lab, i, 0)
            grid.addWidget(widget, i, 1)
            grid.addWidget(h, i, 2)
        grid.setColumnStretch(2, 1)
        plan.body.addLayout(grid)
        lay.addWidget(plan)
        self.capacity.valueChanged.connect(self._on_changed)
        self.focus_min.valueChanged.connect(self._on_changed)
        self.break_min.valueChanged.connect(self._on_changed)

        data = Card()
        data.body.addWidget(self._heading("Your data"))
        path = QLabel(f"Stored locally in {data_path}")
        path.setObjectName("secondary")
        path.setWordWrap(True)
        data.body.addWidget(path)
        buttons = QHBoxLayout()
        self.export_btn = QPushButton("Export notes as Markdown")
        self.export_btn.clicked.connect(self._export)
        self.backup_btn = QPushButton("Back up database")
        self.backup_btn.clicked.connect(self._backup)
        buttons.addWidget(self.export_btn)
        buttons.addWidget(self.backup_btn)
        buttons.addStretch(1)
        data.body.addLayout(buttons)
        self.progress = ProgressLine()
        self.progress.setVisible(False)
        data.body.addWidget(self.progress)
        lay.addWidget(data)

        keys = Card()
        keys.body.addWidget(self._heading("Keyboard shortcuts"))
        kg = QGridLayout()
        kg.setHorizontalSpacing(24)
        for i, (k, d) in enumerate(SHORTCUTS):
            kl = QLabel(k)
            dl = QLabel(d)
            dl.setObjectName("secondary")
            kg.addWidget(kl, i, 0)
            kg.addWidget(dl, i, 1)
        kg.setColumnStretch(1, 1)
        keys.body.addLayout(kg)
        lay.addWidget(keys)

        capture = Card()
        capture.body.addWidget(self._heading("Quick capture syntax"))
        syntax = QLabel("Write report !high #work @Atlas ^fri ~1h30m\n\n"
                        "!high / !med / !low or !1 to !3    priority\n"
                        "#tag    tags (as many as you like)\n"
                        "@project    project, use _ for spaces\n"
                        "^today  ^tomorrow  ^mon \u2026 ^sun  ^+3d  ^+2w  ^2026-12-25    due date\n"
                        "~30m  ~1h  ~1h30m    estimate")
        syntax.setObjectName("secondary")
        capture.body.addWidget(syntax)
        lay.addWidget(capture)
        lay.addStretch(1)

    def _heading(self, text: str) -> QLabel:
        lab = QLabel(text)
        lab.setObjectName("heading")
        return lab

    def _spin(self, lo: int, hi: int, value: int, suffix: str) -> QSpinBox:
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setValue(value)
        s.setSuffix(suffix)
        return s

    def _render_week(self) -> None:
        self.week_btn.setText("Monday" if self.ctx.monday_first else "Sunday")

    def _toggle_week(self) -> None:
        self.ctx.settings.set("planner/monday_first", not self.ctx.monday_first)
        self._render_week()
        self.ctx.bus.settings_changed.emit()

    def _on_changed(self) -> None:
        s = self.ctx.settings
        s.set("planner/capacity_hours", self.capacity.value())
        s.set("focus/minutes", self.focus_min.value())
        s.set("focus/break_minutes", self.break_min.value())
        self.ctx.bus.settings_changed.emit()

    # ---- long-running jobs run off the UI thread ---------------------------------------------
    def _busy(self, on: bool) -> None:
        self.progress.setVisible(on)
        self.progress.set_indeterminate(on)
        self.export_btn.setEnabled(not on)
        self.backup_btn.setEnabled(not on)

    def _export(self) -> None:
        folder = QFileDialog.getExistingDirectory(self.window(), "Export notes to folder")
        if not folder:
            return
        self._busy(True)
        db_path = self.data_path
        run_task(lambda _ctx: export_markdown(db_path, folder), on_result=self._export_done,
                 on_error=self._job_failed, on_done=self._job_finished, owner=self)

    def _export_done(self, count: int) -> None:
        self.ctx.notify(f"Exported {count} note{'s' if count != 1 else ''}", "success")

    def _backup(self) -> None:
        default = f"cortex-backup-{datetime.now():%Y%m%d-%H%M}.db"
        dest, _ = QFileDialog.getSaveFileName(self.window(), "Back up database", default, "SQLite database (*.db)")
        if not dest:
            return
        self._busy(True)
        db_path = self.data_path
        run_task(lambda _ctx: backup_database(db_path, dest), on_result=self._backup_done,
                 on_error=self._job_failed, on_done=self._job_finished, owner=self)

    def _backup_done(self, _result) -> None:
        self.ctx.notify("Backup saved", "success")

    def _job_failed(self, exc: BaseException) -> None:
        self.ctx.notify(f"Failed: {exc}", "error")

    def _job_finished(self, *_args) -> None:
        self._busy(False)
