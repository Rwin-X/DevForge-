import os
import socket
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from portwatch.ui.main_window import MainWindow  # noqa: E402
from portwatch.ui.style import build_stylesheet  # noqa: E402


def test_window_receives_snapshots():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    deadline = time.time() + 8
    while not win._conns and time.time() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert win._conns and win.table.rowCount() > 0
    win.search.setText(str(srv.getsockname()[1]))
    assert win.table.rowCount() >= 1
    win.close()
    srv.close()
