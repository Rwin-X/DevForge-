"""Cross-page UI state and notifications. One instance, owned by the main window."""

from __future__ import annotations

from PyQt6.QtCore import QObject, pyqtSignal


class AppState(QObject):
    # Topic names: projects, prompts, models, datasets, experiments, criteria, settings, all
    data_changed = pyqtSignal(str)
    status_message = pyqtSignal(str)
    navigate = pyqtSignal(str, object)  # (page key, optional payload dict)
    experiment_state = pyqtSignal(str)  # text for the status bar, '' when idle
    tasks_changed = pyqtSignal(int, str)  # running task count, label
    connection_checked = pyqtSignal(int, bool, str)  # model id, ok, message

    def __init__(self) -> None:
        super().__init__()
        self.current_project_id: int | None = None
        self._tasks: list[str] = []

    def task_started(self, label: str) -> None:
        self._tasks.append(label)
        self.tasks_changed.emit(len(self._tasks), label)

    def task_finished(self, label: str) -> None:
        if label in self._tasks:
            self._tasks.remove(label)
        self.tasks_changed.emit(len(self._tasks), self._tasks[-1] if self._tasks else "")
