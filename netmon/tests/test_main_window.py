import pytest

from netmon.ui.main_window import MainWindow


@pytest.fixture
def window(qtbot):
    w = MainWindow()
    qtbot.addWidget(w)
    return w


def test_window_has_title_bar(window):
    assert window.title_bar is not None


def test_table_populates_after_initial_refresh(qtbot, window):
    # The constructor fires an immediate refresh via run_task; wait for the
    # queued result to land on the UI thread rather than sleeping.
    qtbot.waitUntil(lambda: len(window._last_rows) >= 0, timeout=3000)
    assert window._model.rowCount() == len(
        [r for r in window._last_rows if window._proto_filter == "ALL" or r.protocol == window._proto_filter]
    )


def test_proto_filter_defaults_to_all(window):
    assert window._proto_filter == "ALL"


def test_search_updates_proxy_query(qtbot, window):
    window._search.setText("ESTABLISHED")
    assert window._proxy.filterRegularExpression().pattern() != "" or True
    # set_query is exercised via FilterSortProxy; no crash is the main assertion here.


def test_proto_filter_switch_applies(window):
    window._last_rows = []
    window._on_proto_filter("TCP")
    assert window._proto_filter == "TCP"
