from __future__ import annotations

import sys

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from .ui import theme, workers
from .ui.icons import make_icon
from .ui.main_window import MainWindow
from .ui.monitor import Monitor


class Controller(QObject):
    """Owns the monitor, the tray icon and the window (rebuilt on theme change)."""

    def __init__(self):
        super().__init__()
        self.monitor = Monitor()
        self.window = None
        self.next_theme = self.monitor.theme
        self.tray = QSystemTrayIcon(self)
        self.monitor.alerts.connect(self.notify)
        self.rebuild()

    def request_theme(self, mode):
        self.next_theme = mode
        QTimer.singleShot(0, self.rebuild)

    def rebuild(self):
        self.monitor.theme = self.next_theme
        self.monitor.save_config()
        theme.set_mode(self.next_theme)
        theme.apply_theme(QApplication.instance())
        old, self.window = self.window, MainWindow(self.monitor)
        self.window.theme_requested.connect(self.request_theme)
        if old:
            self.window.setGeometry(old.geometry())
        self.window.show()
        if old:
            old.close()
            old.deleteLater()
        self.tray.setIcon(make_icon("shield"))
        self.tray.show()

    def notify(self, records):
        QApplication.beep()
        first = records[0]
        self.tray.showMessage("FileSentry alert", f"{first['kind']}: {first['path']} ({len(records)} event(s))",
                              QSystemTrayIcon.MessageIcon.Warning)


def main() -> int:
    app = QApplication(sys.argv)
    workers.install(app)
    controller = Controller()
    code = app.exec()
    controller.tray.hide()
    return code


if __name__ == "__main__":
    sys.exit(main())
