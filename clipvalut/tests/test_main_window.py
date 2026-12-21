from pathlib import Path

import pytest
from PyQt6.QtGui import QGuiApplication

from clipvault.ui.main_window import MainWindow
import clipvault.ui.main_window as main_window_module


@pytest.fixture(autouse=True)
def isolated_history(tmp_path, monkeypatch):
    """Redirect history storage AND QSettings to a temp dir so tests never
    touch the real ~/.clipvault or ~/.config/ClipVault.

    QSettings is a real on-disk (or registry) store, not an in-memory
    object recreated per MainWindow -- Settings("ClipVault") with no path
    always points at the same user-config file. Without this, a value one
    test's window writes in closeEvent (monitoring_paused, window
    geometry) persists on disk and is read back by the very next test's
    fresh MainWindow, silently changing its starting state. This is what
    caused test_poll_ignores_unchanged_clipboard and
    test_clipboard_change_adds_entry to fail only in certain random
    orders: an earlier test paused monitoring, its window's closeEvent
    wrote monitoring_paused=true to the shared settings file, and the
    next window loaded paused from a cold start with no test of its own
    ever calling _set_monitoring(False).
    """
    monkeypatch.setattr(main_window_module, "_DATA_DIR", tmp_path)
    monkeypatch.setattr(main_window_module, "_HISTORY_FILE", tmp_path / "history.json")
    monkeypatch.setattr(main_window_module, "_SETTINGS_PATH", tmp_path / "settings.ini")
    yield


@pytest.fixture(autouse=True)
def isolated_clipboard():
    """The system clipboard (QGuiApplication.clipboard()) is one process-wide
    singleton, not a per-test resource -- whatever a previous test last
    copied is still sitting there when the next test's MainWindow primes
    its "last seen" value at construction. Reset it before and after every
    test so clipboard-dependent tests give the same result regardless of
    what ran before them."""
    clipboard = QGuiApplication.clipboard()
    clipboard.setText("")
    yield
    clipboard.setText("")


_open_windows: list[MainWindow] = []


def make_window(qtbot) -> MainWindow:
    """Use instead of MainWindow() directly in this file. qtbot.addWidget()
    alone only schedules C++ deletion -- it never calls closeEvent, so a
    window's live QTimers (clipboard polling, autosave) keep firing into
    later tests' event-loop processing after the window and its child
    widgets are gone. That stale-timer-into-torn-down-widget-tree is what
    crashes the interpreter, not anything in a single test. Explicitly
    closing each window (which stops its timers) before the next test
    runs is the actual fix; qtbot.addWidget is kept only as a GC backstop."""
    win = MainWindow()
    qtbot.addWidget(win)
    _open_windows.append(win)
    return win


@pytest.fixture(autouse=True)
def close_windows_after_test():
    yield
    while _open_windows:
        win = _open_windows.pop()
        win.close()


def test_window_builds(qtbot):
    win = make_window(qtbot)
    assert win._history is not None
    assert len(win._history) == 0


def test_empty_state_shown_initially(qtbot):
    win = make_window(qtbot)
    win.show()
    assert win._empty_state.isVisible()
    assert not win._scroll.isVisible()


def test_clipboard_change_adds_entry(qtbot):
    win = make_window(qtbot)
    win.show()

    win._clipboard.setText("hello from clipboard")
    win._poll_clipboard()

    assert len(win._history) == 1
    assert win._history.all()[0].text == "hello from clipboard"
    assert win._scroll.isVisible()
    assert not win._empty_state.isVisible()


def test_poll_ignores_unchanged_clipboard(qtbot):
    win = make_window(qtbot)

    win._clipboard.setText("same text")
    win._poll_clipboard()
    win._poll_clipboard()
    win._poll_clipboard()

    assert len(win._history) == 1


def test_paused_monitoring_ignores_clipboard(qtbot):
    win = make_window(qtbot)

    win._set_monitoring(False)
    win._clipboard.setText("should not be captured")
    win._poll_clipboard()

    assert len(win._history) == 0


def test_resuming_monitoring_primes_last_seen(qtbot):
    win = make_window(qtbot)

    win._set_monitoring(False)
    win._clipboard.setText("text while paused")
    win._poll_clipboard()
    assert len(win._history) == 0

    win._set_monitoring(True)
    win._poll_clipboard()
    # Resuming should not retroactively capture what was copied while paused.
    assert len(win._history) == 0

    win._clipboard.setText("text after resume")
    win._poll_clipboard()
    assert len(win._history) == 1


def test_search_filters_rows(qtbot):
    win = make_window(qtbot)

    win._history.add("apple pie recipe")
    win._history.add("banana bread recipe")
    win._refresh_list()

    win._search.setText("apple")
    assert win._search_query == "apple"
    results = win._history.search(win._search_query)
    assert len(results) == 1


def test_row_copy_updates_clipboard(qtbot):
    win = make_window(qtbot)

    entry = win._history.add("copy me")
    win._refresh_list()

    win._on_row_copy(entry.id)
    assert win._clipboard.text() == "copy me"


def test_row_copy_does_not_recapture_as_new_entry(qtbot):
    win = make_window(qtbot)

    entry = win._history.add("copy me")
    win._refresh_list()
    win._on_row_copy(entry.id)

    # Polling right after a programmatic copy shouldn't create a duplicate.
    win._poll_clipboard()
    assert len(win._history) == 1


def test_row_pin_toggle(qtbot):
    win = make_window(qtbot)

    entry = win._history.add("pin me")
    win._on_row_pin_toggle(entry.id)
    assert win._history.find(entry.id).pinned is True


def test_row_delete(qtbot):
    win = make_window(qtbot)

    entry = win._history.add("delete me")
    win._on_row_delete(entry.id)
    assert len(win._history) == 0


def test_clear_unpinned_keeps_pinned(qtbot, monkeypatch):
    win = make_window(qtbot)

    a = win._history.add("keep")
    win._history.add("drop")
    win._history.toggle_pin(a.id)

    monkeypatch.setattr(main_window_module, "confirm", lambda *a, **k: True)
    win._on_clear_unpinned_clicked()

    assert len(win._history) == 1
    assert win._history.all()[0].text == "keep"


def test_clear_unpinned_cancelled_keeps_everything(qtbot, monkeypatch):
    win = make_window(qtbot)

    win._history.add("a")
    win._history.add("b")

    monkeypatch.setattr(main_window_module, "confirm", lambda *a, **k: False)
    win._on_clear_unpinned_clicked()

    assert len(win._history) == 2


def test_save_and_reload_history(qtbot, tmp_path, monkeypatch):
    history_file = tmp_path / "history.json"
    monkeypatch.setattr(main_window_module, "_HISTORY_FILE", history_file)

    win1 = make_window(qtbot)
    win1._history.add("persisted entry")
    win1._save_history()
    win1.close()  # closing early is fine; teardown closing it again is a no-op

    win2 = make_window(qtbot)
    assert len(win2._history) == 1
    assert win2._history.all()[0].text == "persisted entry"
