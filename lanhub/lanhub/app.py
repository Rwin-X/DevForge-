"""Entry point."""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from .ui import theme, workers
from .ui.main_window import MainWindow
from .ui.model import AppModel
from .ui.settings import Settings


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Hub")
    theme.apply_theme(app)
    workers.install(app)
    settings = Settings("lanhub")
    model = AppModel(settings)
    window = MainWindow(model, settings)
    if not settings.restore_geometry(window):
        window.resize(1020, 700)
    window.show()
    return app.exec()
