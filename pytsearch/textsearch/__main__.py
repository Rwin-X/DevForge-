from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from .ui import workers
from .ui.main_window import MainWindow
from .ui.theme import apply_theme


def main() -> None:
    app = QApplication(sys.argv)
    apply_theme(app)
    workers.install(app)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
