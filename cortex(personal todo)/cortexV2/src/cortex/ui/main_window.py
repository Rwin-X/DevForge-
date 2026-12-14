"""Main window: sidebar navigation, stacked views, global shortcuts."""
from __future__ import annotations

import tempfile
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .. import APP_NAME
from ..core.seed import seed_demo
from ..core.storage import Storage
from .context import Context
from .dashboard_view import DashboardView
from .frameless import FramelessWindow
from .graph_view import GraphView
from .habits_view import HabitsView
from .insights_view import InsightsView
from .notes_view import NotesView
from .planner_view import PlannerView
from .quick_switcher import run_switcher
from .settings import Settings
from .settings_view import SettingsView
from .task_dialog import edit_task
from .tasks_view import TasksView
from .widgets import SidebarNav, Toast

VIEWS = [("dashboard", "maximize", "Dashboard"), ("tasks", "check", "Tasks"), ("planner", "menu", "Planner"),
         ("habits", "refresh", "Habits"), ("notes", "file", "Notes"), ("graph", "dot", "Graph"),
         ("insights", "eye", "Insights"), ("settings", "settings", "Settings")]


class MainWindow(FramelessWindow):
    def __init__(self, ctx: Context, data_path: str = ""):
        super().__init__(APP_NAME)
        self.ctx = ctx
        self.resize(1280, 800)
        self.setMinimumSize(980, 620)

        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        side = QWidget()
        side.setFixedWidth(200)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(10, 12, 10, 12)
        sl.setSpacing(10)
        self.search_btn = QPushButton("Search    Ctrl+K")
        self.search_btn.clicked.connect(self.open_switcher)
        self.nav = SidebarNav(width=180)
        for key, icon, text in VIEWS:
            self.nav.add_item(key, icon, text)
        sl.addWidget(self.search_btn)
        sl.addWidget(self.nav, 1)
        row.addWidget(side)

        self.stack = QStackedWidget()
        self.views: dict[str, QWidget] = {
            "dashboard": DashboardView(ctx), "tasks": TasksView(ctx), "planner": PlannerView(ctx),
            "habits": HabitsView(ctx), "notes": NotesView(ctx), "graph": GraphView(ctx),
            "insights": InsightsView(ctx), "settings": SettingsView(ctx, data_path),
        }
        for key, _, _ in VIEWS:
            self.stack.addWidget(self.views[key])
        row.addWidget(self.stack, 1)
        self.set_content(central)

        self.notes: NotesView = self.views["notes"]  # type: ignore[assignment]
        self.notes.note_changed.connect(self.views["graph"].set_current)  # type: ignore[attr-defined]
        self.nav.changed.connect(self.go)
        ctx.bus.navigate.connect(self.go)
        ctx.bus.open_note.connect(self._open_note)
        ctx.bus.toast.connect(self._show_toast)

        for i, (key, _, _) in enumerate(VIEWS, start=1):
            self._shortcut(f"Ctrl+{i}", lambda k=key: self.go(k))
        self._shortcut("Ctrl+K", self.open_switcher)
        self._shortcut("Ctrl+N", self.new_task)
        self._shortcut("Ctrl+Shift+N", self.new_note)
        self._shortcut("Ctrl+D", self.open_daily)
        self.nav.set_current("dashboard")

    def _shortcut(self, seq: str, slot) -> None:
        QShortcut(QKeySequence(seq), self, activated=slot, context=Qt.ShortcutContext.WindowShortcut)

    # ---- navigation -----------------------------------------------------------------------
    def go(self, key: str) -> None:
        if key not in self.views:
            return
        self.notes.flush()
        self.stack.setCurrentWidget(self.views[key])
        self.nav.set_current(key, emit=False)
        if key == "dashboard":
            self.views["dashboard"].refresh()  # type: ignore[attr-defined]

    def _open_note(self, note_id: int) -> None:
        self.go("notes")
        self.notes.open_note(note_id)

    def _show_toast(self, text: str, kind: str) -> None:
        Toast.show_message(self, text, kind=kind)

    # ---- global actions ----------------------------------------------------------------------
    def new_task(self) -> None:
        edit_task(self, self.ctx)

    def new_note(self) -> None:
        self.go("notes")
        self.notes.new_note()

    def open_daily(self) -> None:
        self.go("notes")
        self.notes.open_daily()

    def create_review(self) -> None:
        self.views["insights"].create_review()  # type: ignore[attr-defined]

    def open_switcher(self) -> None:
        choice = run_switcher(self, self.ctx)
        if not choice:
            return
        kind, payload = choice
        if kind == "note":
            self._open_note(int(payload))
        elif kind == "new":
            self.go("notes")
            self.notes.open_title(str(payload))
        elif kind == "task":
            task = self.ctx.storage.get_task(int(payload))
            if task:
                edit_task(self, self.ctx, task)
        elif kind == "cmd":
            cmd = str(payload)
            if cmd.startswith("nav:"):
                self.go(cmd[4:])
            else:
                {"new_task": self.new_task, "new_note": self.new_note, "daily": self.open_daily,
                 "review": self.create_review}[cmd]()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.notes.flush()
        self.ctx.settings.save_geometry(self)
        super().closeEvent(event)


def demo_window() -> MainWindow:
    """In-memory demo with rich sample data. Used by screenshots and tests."""
    tmp = Path(tempfile.mkdtemp(prefix="cortex-demo-"))
    ctx = Context(Storage(":memory:"), Settings("cortex-demo", path=tmp / "settings.ini"))
    seed_demo(ctx.storage, ctx.today())
    return MainWindow(ctx, str(tmp / "demo.db"))
