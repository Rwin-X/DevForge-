"""Application entry point."""
from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from .ui import theme, workers
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("matrixlab")
    theme.apply_theme(app)
    workers.install(app)
    window = MainWindow()
    window.show()
    return app.exec()
