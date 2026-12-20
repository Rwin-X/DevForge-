"""Main window: sidebar navigation, global actions, page stack and status bar."""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from .. import __version__
from ..core.context import AppContext
from ..core.errors import PromptLabError
from . import workers
from .common import Page
from .dialogs import prompt
from .icons import IconButton
from .pages.analytics import AnalyticsPage
from .pages.dashboard import DashboardPage
from .pages.datasets import DatasetsPage
from .pages.evaluation import EvaluationPage
from .pages.experiments import ExperimentsPage
from .pages.model_registry import ModelRegistryPage
from .pages.optimizer import OptimizerPage
from .pages.prompt_workspace import PromptWorkspacePage
from .pages.settings_page import SettingsPage
from .settings import Settings
from .state import AppState
from .frameless import FramelessWindow
from .widgets import SearchField, SidebarNav, Toast

log = logging.getLogger("promptlab.ui")

NAV = [
    ("dashboard", "grid", "Dashboard", DashboardPage),
    ("prompts", "edit", "Prompt Workspace", PromptWorkspacePage),
    ("experiments", "flask", "Experiments", ExperimentsPage),
    ("models", "chip", "Model Registry", ModelRegistryPage),
    ("evaluation", "check", "Evaluation", EvaluationPage),
    ("optimizer", "sparkle", "Prompt Optimizer", OptimizerPage),
    ("datasets", "database", "Dataset Manager", DatasetsPage),
    ("analytics", "chart", "Analytics", AnalyticsPage),
    ("settings", "settings", "Settings", SettingsPage),
]


class StatusBar(QFrame):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("statusBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(26)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 12, 0)
        row.setSpacing(16)
        self.status = QLabel("Ready")
        self.model = QLabel("Model: none")
        self.api = QLabel("API: not tested")
        self.experiment = QLabel("Experiment: none")
        self.tasks = QLabel("Tasks: idle")
        row.addWidget(self.status)
        row.addStretch(1)
        for label in (self.model, self.api, self.experiment, self.tasks):
            label.setObjectName("tertiary")
            row.addWidget(label)


class MainWindow(FramelessWindow):
    def __init__(self, ctx: AppContext, ui_settings: Settings) -> None:
        super().__init__("PROMPTLAB")
        self.ctx = ctx
        self.ui_settings = ui_settings
        self.state = AppState()
        self.resize(1360, 840)
        self.setMinimumSize(1100, 680)

        self.nav = SidebarNav()
        self.stack = QStackedWidget()
        self.pages: dict[str, Page] = {}
        for key, icon, text, cls in NAV:
            self.nav.add_item(key, icon, text)
            page = cls(ctx, self.state)
            self.pages[key] = page
            self.stack.addWidget(page)
        self.nav.changed.connect(self.show_page)

        side = QFrame()
        side.setObjectName("sidebar")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        side_col = QVBoxLayout(side)
        side_col.setContentsMargins(0, 0, 0, 0)
        brand = QLabel("PROMPTLAB")
        brand.setObjectName("mono")
        brand.setContentsMargins(18, 14, 0, 0)
        side_col.addWidget(brand)
        side_col.addWidget(self.nav, 1)
        version = QLabel(f"v{__version__}")
        version.setObjectName("tertiary")
        version.setContentsMargins(18, 0, 0, 10)
        side_col.addWidget(version)

        right = QWidget()
        right_col = QVBoxLayout(right)
        right_col.setContentsMargins(0, 0, 0, 0)
        right_col.setSpacing(0)
        right_col.addWidget(self._build_toolbar())
        right_col.addWidget(self.stack, 1)

        main_row = QHBoxLayout()
        main_row.setSpacing(0)
        main_row.addWidget(side)
        main_row.addWidget(right, 1)
        wrapper = QWidget()
        wrapper.setLayout(main_row)
        self.body_layout.addWidget(wrapper, 1)
        self.status_bar = StatusBar()
        self.body_layout.addWidget(self.status_bar)

        self.state.status_message.connect(self.status_bar.status.setText)
        self.state.experiment_state.connect(self._on_experiment_state)
        self.state.tasks_changed.connect(self._on_tasks)
        self.state.connection_checked.connect(self._on_connection)
        self.state.navigate.connect(self._on_navigate)
        self.state.data_changed.connect(lambda topic: self._refresh_status_model() if topic in ("settings", "models", "all") else None)
        self._refresh_status_model()
        self.show_page("dashboard")

    # ---- construction ----

    def _build_toolbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("toolbar")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 8, 12, 8)
        row.setSpacing(8)
        self.page_title = QLabel("")
        self.page_title.setObjectName("heading")
        row.addWidget(self.page_title)
        row.addStretch(1)
        for text, handler in (("New Project", self.new_project), ("New Prompt", self.new_prompt),
                              ("Run Experiment", self.run_experiment)):
            btn = QPushButton(text)
            if text == "Run Experiment":
                btn.setObjectName("primary")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(handler)
            row.addWidget(btn)
        self.search = SearchField("Search prompts")
        self.search.setFixedWidth(210)
        self.search.returnPressed.connect(self.run_search)
        row.addWidget(self.search)
        settings_btn = IconButton("settings", size=30, icon_size=18, tooltip="Settings")
        settings_btn.clicked.connect(lambda: self.nav.set_current("settings"))
        row.addWidget(settings_btn)
        return bar

    # ---- navigation ----

    def show_page(self, key: str, payload: dict | None = None) -> None:
        current = self.stack.currentWidget()
        if isinstance(current, Page):
            current.deactivate()
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.page_title.setText(dict((k, t) for k, _i, t, _c in NAV)[key])
        if self.nav.current() != key:
            self.nav.set_current(key, emit=False)
        page.activate()
        if payload and hasattr(page, "handle_payload"):
            page.handle_payload(payload)

    def _on_navigate(self, key: str, payload) -> None:  # noqa: ANN001
        self.show_page(key, payload if isinstance(payload, dict) else None)

    # ---- global actions ----

    def new_project(self) -> None:
        name = prompt(self, "New project", "Project name:", ok="Create")
        if not name:
            return
        try:
            project = self.ctx.projects.create(name)
        except PromptLabError as exc:
            Toast.show_message(self, str(exc), kind="error", ms=4000)
            return
        self.state.current_project_id = project.id
        self.state.data_changed.emit("projects")
        Toast.show_message(self, f"Project '{project.name}' created", kind="success")

    def new_prompt(self) -> None:
        self.show_page("prompts", {"new": True})

    def run_experiment(self) -> None:
        self.show_page("experiments", {"run": True})

    def run_search(self) -> None:
        text = self.search.text().strip()
        self.show_page("prompts", {"query": text})

    # ---- status bar ----

    def _refresh_status_model(self) -> None:
        try:
            model_id = self.ctx.settings.get("default_model_id")
            label = self.ctx.models.get(model_id).display_name if model_id else None
        except PromptLabError:
            label = None
        self.status_bar.model.setText(f"Model: {label or 'none selected'}")
        if not label:
            self.status_bar.api.setText("API: no default model")

    def _on_experiment_state(self, text: str) -> None:
        self.status_bar.experiment.setText(f"Experiment: {text or 'none'}")

    def _on_tasks(self, count: int, label: str) -> None:
        self.status_bar.tasks.setText(f"Tasks: {count} running ({label})" if count else "Tasks: idle")

    def _on_connection(self, model_id: int, ok: bool, message: str) -> None:
        if model_id == self.ctx.settings.get("default_model_id"):
            self.status_bar.api.setText("API: connected" if ok else f"API: {message[:40]}")

    def closeEvent(self, event) -> None:  # noqa: ANN001, N802
        self.ui_settings.save_geometry(self)
        workers.cancel_all()
        workers.shutdown()
        super().closeEvent(event)
