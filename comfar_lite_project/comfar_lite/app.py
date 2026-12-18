"""Entry point."""
import sys

from PyQt6.QtWidgets import QApplication

from .ui import workers
from .ui.main_window import MainWindow
from .ui.theme import apply_theme


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("COMFAR Lite")
    apply_theme(app)
    workers.install(app)
    window = MainWindow()
    window.show()
    return app.exec()
