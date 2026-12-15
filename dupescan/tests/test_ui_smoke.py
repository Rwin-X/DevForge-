import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from dupescan.ui.main_window import MainWindow  # noqa: E402
from dupescan.ui.style import build_stylesheet  # noqa: E402


def test_scan_populates_tree(tmp_path):
    (tmp_path / "a").write_bytes(b"data" * 50)
    (tmp_path / "b").write_bytes(b"data" * 50)
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    win.path_edit.setText(str(tmp_path))
    win._toggle_scan()
    deadline = time.time() + 10
    while win._thread is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert win.tree.topLevelItemCount() == 1
    assert win.tree.topLevelItem(0).childCount() == 2
    assert "reclaimable" in win.status.text()
    win.close()
