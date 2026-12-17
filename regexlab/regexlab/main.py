"""Entry point: python -m regexlab"""
import multiprocessing
import sys

from PyQt6.QtWidgets import QApplication

from .ui.main_window import MainWindow
from .ui.style import build_stylesheet


def main() -> None:
    multiprocessing.freeze_support()  # needed for frozen (PyInstaller) builds
    app = QApplication(sys.argv)
    app.setStyleSheet(build_stylesheet())
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
