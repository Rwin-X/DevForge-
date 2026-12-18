"""Main window: sidebar, toolbar, stacked views, language switch."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QStackedWidget, QVBoxLayout, QWidget)

from ..core.examples import list_examples
from ..core.i18n import tr
from ..core.model import CapexItem, CostItem, Product, Project
from ..core.sample import sample_project
from ..core.storage import load_project, save_project
from .dialogs import confirm
from .frameless import FramelessWindow
from .icons import IconButton
from .settings import Settings
from .state import AppState
from .views import (CostsView, FinancingView, InvestmentView, ProductsView, ProjectView, ReportView,
                    ResultsView, SensitivityView, StudiesView, WorkCapView)
from .widgets import SidebarNav, Toast

NAV = [("project", "file"), ("products", "edit"), ("investment", "folder"), ("costs", "settings"),
       ("workcap", "refresh"), ("financing", "shield"), ("results", "check"), ("studies", "search"),
       ("sens", "info"), ("report", "download")]


class MainWindow(FramelessWindow):
    def __init__(self, settings: Settings | None = None, project: Project | None = None) -> None:
        super().__init__("COMFAR Lite")
        self.settings = settings or Settings("comfar_lite")
        lang = self.settings.get("lang", "en", str)
        self.state = AppState(project or sample_project(), "fa" if lang == "fa" else "en")
        self._current = "project"
        self._last_error = ""

        self.views = {
            "project": ProjectView(self.state), "products": ProductsView(self.state),
            "investment": InvestmentView(self.state), "costs": CostsView(self.state),
            "workcap": WorkCapView(self.state), "financing": FinancingView(self.state),
            "results": ResultsView(self.state), "studies": StudiesView(self.state),
            "sens": SensitivityView(self.state), "report": ReportView(self.state),
        }
        self.stack = QStackedWidget()
        for key, _icon in NAV:
            self.stack.addWidget(self.views[key])

        self.project_label = QLabel()
        self.project_label.setObjectName("heading")
        self.btn_new = IconButton("plus")
        self.btn_open = IconButton("folder")
        self.btn_save = IconButton("download")
        self.btn_examples = QPushButton()
        self.btn_lang = QPushButton()
        self.btn_examples.clicked.connect(self._show_examples)
        self.btn_new.clicked.connect(self._new)
        self.btn_open.clicked.connect(self._open)
        self.btn_save.clicked.connect(self._save)
        self.btn_lang.clicked.connect(self._toggle_lang)

        bar = QHBoxLayout()
        bar.addWidget(self.project_label, 1)
        for w in (self.btn_examples, self.btn_new, self.btn_open, self.btn_save, self.btn_lang):
            bar.addWidget(w)
        right = QVBoxLayout()
        right.setContentsMargins(0, 8, 12, 0)
        right.addLayout(bar)
        right.addWidget(self.stack, 1)

        self.content = QHBoxLayout()
        self.content.setContentsMargins(0, 0, 0, 0)
        self.content.setSpacing(0)
        self.nav = None
        self._build_nav()
        self.content.addLayout(right, 1)
        host = QWidget()
        host.setLayout(self.content)
        self.set_content(host)

        self.state.result_ready.connect(self._on_result)
        self.state.error.connect(self._on_error)
        self.state.lang_changed.connect(self._on_lang)
        self.resize(1200, 780)
        self.setMinimumSize(920, 620)
        self.settings.restore_geometry(self)
        self._apply_direction()
        self._retranslate()
        self.state.recalc()

    # navigation -------------------------------------------------------
    def _build_nav(self) -> None:
        nav = SidebarNav(width=210)
        for key, icon in NAV:
            nav.add_item(key, icon, tr(f"nav.{key}", self.state.lang))
        nav.set_current(self._current, emit=False)
        nav.changed.connect(self._on_nav)
        if self.nav is not None:
            self.content.removeWidget(self.nav)
            self.nav.deleteLater()
        self.nav = nav
        self.content.insertWidget(0, nav)

    def _on_nav(self, key: str) -> None:
        self._current = key
        self.stack.setCurrentWidget(self.views[key])

    # language ---------------------------------------------------------
    def _apply_direction(self) -> None:
        rtl = self.state.lang == "fa"
        QApplication.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        self.title_bar.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

    def _toggle_lang(self) -> None:
        self.state.set_lang("en" if self.state.lang == "fa" else "fa")

    def _on_lang(self, lang: str) -> None:
        self.settings.set("lang", lang)
        self._apply_direction()
        self._retranslate()

    def _retranslate(self) -> None:
        lang = self.state.lang
        self._build_nav()
        for view in self.views.values():
            view.load()
            view.retranslate()
        self.btn_new.setToolTip(tr("tb.new", lang))
        self.btn_open.setToolTip(tr("tb.open", lang))
        self.btn_save.setToolTip(tr("tb.save", lang))
        self.btn_examples.setText(tr("tb.examples", lang))
        # the button names the language it switches to
        self.btn_lang.setText("فارسی" if lang == "en" else "English")
        self._update_title()

    def _update_title(self) -> None:
        self.project_label.setText(self.state.project.name)

    def _on_result(self, _r) -> None:
        self._update_title()

    def _on_error(self, key: str) -> None:
        if key != self._last_error:
            self._last_error = key
            Toast.show_message(self, tr(key, self.state.lang), kind="error", ms=4000)

    # files ------------------------------------------------------------
    def _start_dir(self) -> str:
        return self.settings.get("last_dir", str(Path.home()), str)

    def _new(self) -> None:
        lang = self.state.lang
        if confirm(self, tr("msg.new_title", lang), tr("msg.new_text", lang),
                   ok=tr("msg.ok", lang), cancel=tr("msg.cancel", lang), danger=True):
            blank = Project(name=tr("msg.new_title", lang), products=[Product()],
                            capex=[CapexItem()], costs=[CostItem()])
            self.state.replace_project(blank)
            self._reload_views()

    def _open(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, tr("tb.open", self.state.lang), self._start_dir(),
                                              "COMFAR Lite (*.json)")
        if not path:
            return
        if self._load_file(path):
            self.settings.set("last_dir", str(Path(path).parent))

    def _load_file(self, path) -> bool:
        try:
            project = load_project(path)
        except (OSError, ValueError, KeyError, TypeError):
            Toast.show_message(self, tr("msg.load_failed", self.state.lang), kind="error")
            return False
        self.state.replace_project(project)
        self._reload_views()
        Toast.show_message(self, tr("msg.loaded", self.state.lang))
        return True

    def _show_examples(self) -> None:
        menu = QMenu(self)
        for name, path in list_examples():
            menu.addAction(name).setData(str(path))
        menu.triggered.connect(self._example_chosen)
        menu.popup(self.btn_examples.mapToGlobal(self.btn_examples.rect().bottomLeft()))

    def _example_chosen(self, action) -> None:
        lang = self.state.lang
        if confirm(self, tr("msg.example_title", lang), tr("msg.example_text", lang),
                   ok=tr("msg.ok", lang), cancel=tr("msg.cancel", lang), danger=True):
            self._load_file(action.data())

    def _save(self) -> None:
        default = str(Path(self._start_dir()) / "project.json")
        path, _ = QFileDialog.getSaveFileName(self, tr("tb.save", self.state.lang), default,
                                              "COMFAR Lite (*.json)")
        if path:
            save_project(path, self.state.project)
            self.settings.set("last_dir", str(Path(path).parent))
            Toast.show_message(self, tr("msg.saved", self.state.lang))

    def _reload_views(self) -> None:
        for view in self.views.values():
            view.load()
        self._update_title()

    def closeEvent(self, event) -> None:
        self.settings.save_geometry(self)
        super().closeEvent(event)
