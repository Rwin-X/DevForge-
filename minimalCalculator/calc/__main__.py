"""Entry point: python -m calc"""

import sys

from PyQt6.QtWidgets import QApplication

from calc.ui.main_window import MainWindow
from calc.ui.theme import apply_theme


def main() -> int:
    app = QApplication(sys.argv)
    apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
