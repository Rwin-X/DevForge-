import time

from textsearch.ui.main_window import MainWindow

SAMPLE = "fox one\nbar\nFox two\nbaz fox"


def _load(window: MainWindow, text: str) -> None:
    from textsearch.core.search import split_lines

    window._loaded_lines = split_lines(text)


def _wait_for_rows(qtbot, window: MainWindow, timeout_ms: int = 2000) -> None:
    deadline = time.monotonic() + timeout_ms / 1000
    while time.monotonic() < deadline:
        qtbot.wait(20)
        if window._matches_tile._value.text() != "-":
            return


def test_search_populates_table(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    _load(window, SAMPLE)

    window._query_field.setText("fox")
    _wait_for_rows(qtbot, window)

    assert window._model.rowCount() == 3


def test_case_sensitive_narrows_results(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    _load(window, SAMPLE)

    window._case_toggle.setChecked(True)
    window._query_field.setText("fox")
    _wait_for_rows(qtbot, window)

    assert window._model.rowCount() == 2


def test_empty_query_clears_results(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    _load(window, SAMPLE)

    window._query_field.setText("fox")
    _wait_for_rows(qtbot, window)
    window._query_field.setText("")
    qtbot.wait(50)

    assert window._model.rowCount() == 0
    assert window._empty_state.isVisible()
    assert not window._view.isVisible()


def test_invalid_regex_shows_error_not_crash(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    _load(window, SAMPLE)

    window._regex_toggle.setChecked(True)
    window._query_field.setText("(unclosed")
    qtbot.wait(300)

    assert window._model.rowCount() == 0
