"""Shared application context: storage, settings and a small event bus."""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QObject, pyqtSignal

from ..core.storage import Storage
from .settings import Settings


class AppBus(QObject):
    tasks_changed = pyqtSignal()
    notes_changed = pyqtSignal()
    focus_logged = pyqtSignal()
    habits_changed = pyqtSignal()
    settings_changed = pyqtSignal()
    navigate = pyqtSignal(str)
    open_note = pyqtSignal(int)
    toast = pyqtSignal(str, str)  # text, kind


class Context:
    def __init__(self, storage: Storage, settings: Settings, today: date | None = None):
        self.storage = storage
        self.settings = settings
        self.bus = AppBus()
        self._today = today

    def today(self) -> date:
        return self._today or date.today()

    @property
    def capacity_min(self) -> int:
        return int(self.settings.get("planner/capacity_hours", 6, int)) * 60

    @property
    def monday_first(self) -> bool:
        return bool(self.settings.get("planner/monday_first", True, bool))

    def notify(self, text: str, kind: str = "info") -> None:
        self.bus.toast.emit(text, kind)
