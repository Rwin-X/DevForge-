import os

import pytest

from matrixlab.core.operations import REGISTRY
from matrixlab.ui import theme
from matrixlab.ui.main_window import MainWindow
from matrixlab.ui.settings import Settings


@pytest.fixture
def window(qtbot, tmp_path):
    theme.apply_theme(qtbot._request.getfixturevalue("qapp"))
    w = MainWindow(Settings("matrixlab-test", path=os.path.join(tmp_path, "s.ini")))
    qtbot.addWidget(w)
    w.show()
    qtbot.waitUntil(w.is_idle, timeout=5000)
    return w


def test_default_state_shows_a_result(window):
    assert window.result._blocks


def test_every_operation_renders_without_error(window, qtbot):
    for key, op in REGISTRY.items():
        if key in ("chol", "definite"):
            window.editor_a.set_rows([["4", "1", "0"], ["1", "3", "0"], ["0", "0", "2"]], notify=False)
        else:
            window.editor_a.set_rows([["2", "1", "1"], ["4", "3", "3"], ["8", "7", "9"]], notify=False)
        if key == "solve":
            window.editor_b.set_rows([["1"], ["2"], ["3"]], notify=False)
        elif op.needs_b:
            window.editor_b.set_rows([["1", "0", "2"], ["0", "1", "3"], ["1", "1", "1"]], notify=False)
        window._last_op_by_category[op.category] = key
        window._select_category(op.category, compute=False)
        window.compute()
        qtbot.waitUntil(window.is_idle, timeout=5000)
        assert window.result._blocks, key


def test_invalid_cell_is_flagged_and_reported(window):
    cell = window.editor_a._cells[0][0]
    cell.setText("abc")
    assert cell.property("invalid") is True
    window.compute()
    assert window.result._blocks == []


def test_resize_keeps_existing_values(window):
    window.editor_a._rows.setValue(4)
    rows = window.editor_a.text_rows()
    assert len(rows) == 4 and rows[0] == ["2", "1", "1"] and rows[3] == ["0", "0", "0"]


def test_use_result_as_a(window, qtbot):
    window._last_op_by_category["Arithmetic"] = "transpose"
    window._select_category("Arithmetic", compute=False)
    window.compute()
    qtbot.waitUntil(window.is_idle, timeout=5000)
    window.result._use_a.click()
    assert window.editor_a.text_rows()[0] == ["2", "4", "8"]


def test_decimal_toggle_rerenders(window, qtbot):
    window._last_op_by_category["Systems"] = "inverse"
    window._select_category("Systems", compute=True)
    qtbot.waitUntil(window.is_idle, timeout=5000)
    window._decimal.setChecked(True)
    assert window.result._decimal is True
