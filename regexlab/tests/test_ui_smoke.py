import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from regexlab.ui.main_window import MainWindow  # noqa: E402
from regexlab.ui.style import build_stylesheet  # noqa: E402


def _wait(app, cond, seconds=15):
    end = time.time() + seconds
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def test_live_matching_and_replace_preview():
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    win = MainWindow()
    win.show()
    win.text.setPlainText("bob@site amy@corp")
    win.pattern.setText(r"(?P<user>\w+)@(\w+)")
    win.replace_btn.setChecked(True)
    win.repl.setText(r"\2/\1")
    win._dispatch()
    _wait(app, lambda: win.tree.topLevelItemCount() == 2)
    assert win.tree.topLevelItemCount() == 2
    assert win.result_view.toPlainText() == "site/bob corp/amy"
    assert len(win.text.extraSelections()) == 2
    win.pattern.setText("(")
    win._dispatch()
    _wait(app, lambda: win.status.text().startswith("Error"))
    assert win.status.text().startswith("Error")
    win.close()
