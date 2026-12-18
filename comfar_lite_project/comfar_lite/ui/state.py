"""Shared application state: project, last result, language. Qt adapter only."""
from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..core.calc import Result, compute
from ..core.model import Project


class AppState(QObject):
    result_ready = pyqtSignal(object)     # Result, or None when the project is invalid
    error = pyqtSignal(str)               # i18n key of the validation error
    lang_changed = pyqtSignal(str)
    project_replaced = pyqtSignal()       # whole project swapped (new/open)
    phasing_reset = pyqtSignal()          # construction period changed, phasing reset

    def __init__(self, project: Project, lang: str = "en") -> None:
        super().__init__()
        self.project = project
        self.lang = lang
        self.result: Result | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.recalc)

    def touch(self) -> None:
        """Inputs changed: recalculate after a short debounce."""
        self._timer.start()

    def recalc(self) -> None:
        try:
            self.result = compute(self.project)
        except ValueError as exc:
            self.result = None
            self.error.emit(str(exc))
        self.result_ready.emit(self.result)

    def set_lang(self, lang: str) -> None:
        if lang != self.lang:
            self.lang = lang
            self.lang_changed.emit(lang)

    def replace_project(self, project: Project) -> None:
        self.project = project
        self.project_replaced.emit()
        self.recalc()
