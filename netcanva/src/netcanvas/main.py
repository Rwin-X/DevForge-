import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from .ui import theme, workers
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("NetCanvas")
    theme.apply_theme(app)
    workers.install(app)
    window = MainWindow()
    window.show()
    QTimer.singleShot(0, window.offer_recovery)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
