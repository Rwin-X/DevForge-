import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from snipvault.core.store import Store  # noqa: E402
from snipvault.ui.main_window import MainWindow  # noqa: E402
from snipvault.ui.style import build_stylesheet  # noqa: E402


def test_create_search_and_autosave():
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    win = MainWindow(Store())
    win.show()
    win._new()
    win.title_edit.setText("Git stash")
    win.tags_edit.setText("git")
    win.body.setPlainText("git stash push -m wip")
    win._save()
    assert win.listw.count() == 1
    win._new()
    win.title_edit.setText("Second")
    win.body.setPlainText("autosaved when switching")
    win._new()  # dirty editor is written before clearing
    assert len(win.store.search()) == 2
    win.search.setText("stash")
    assert win.listw.count() == 1
    win.search.setText("zzzz")
    assert win.listw.count() == 0
    win.close()
