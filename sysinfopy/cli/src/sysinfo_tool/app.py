"""Application entry point."""

from __future__ import annotations

import sys


def main() -> int:
    from PyQt6.QtWidgets import QApplication

    from .ui import workers
    from .ui.main_window import TITLE, MainWindow
    from .ui.theme import apply_theme

    app = QApplication(sys.argv)
    app.setApplicationName(TITLE)
    apply_theme(app)
    workers.install(app)
    window = MainWindow()
    window.show()
    return app.exec()
