import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from sealcheck.core.engine import create_baseline, verify  # noqa: E402
from sealcheck.ui.main_window import MainWindow  # noqa: E402
from sealcheck.ui.style import build_stylesheet  # noqa: E402


def test_verify_populates_tree(tmp_path):
    root = tmp_path / "d"
    root.mkdir()
    (root / "a").write_text("1")
    m = str(tmp_path / "m.json")
    create_baseline(str(root), m)
    (root / "a").write_text("2")
    (root / "b").write_text("3")

    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    win._start(lambda prog, cancel: verify(str(root), m, "", prog, cancel), win._show_report)
    deadline = time.time() + 10
    while win._thread is not None and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()
    assert win.tree.topLevelItemCount() == 2  # Modified, Added
    assert "1 modified" in win.status.text()
    win.close()
