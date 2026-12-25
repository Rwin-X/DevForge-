from PyQt6.QtCore import Qt

from calc.ui.main_window import MainWindow


def make(qtbot):
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def test_typing_and_enter(qtbot):
    window = make(qtbot)
    qtbot.keyClicks(window.display, "2+3*4")
    assert window.preview_label.text() == "14"
    qtbot.keyClick(window.display, Qt.Key.Key_Return)
    assert window.display.text() == "14"
    qtbot.keyClicks(window.display, "+1")
    assert window.display.text() == "14+1"
    qtbot.keyClick(window.display, Qt.Key.Key_Return)
    qtbot.keyClicks(window.display, "7")
    assert window.display.text() == "7"


def test_error_and_smart_paren(qtbot):
    window = make(qtbot)
    qtbot.keyClicks(window.display, "1/0=")
    assert window.preview_label.text() == "Cannot divide by zero"
    window.display.clear()
    window.insert_paren()
    window.insert("2")
    window.insert_paren()
    assert window.display.text() == "(2)"


def test_history_and_science_panel(qtbot):
    window = make(qtbot)
    qtbot.keyClicks(window.display, "6*7=")
    window.display.clear()
    qtbot.keyClick(window.display, Qt.Key.Key_Up)
    assert window.display.text() == "6*7"
    window.toggle_science()
    assert not window.science_panel.isHidden()


def test_panel_height_and_editing_result(qtbot):
    window = make(qtbot)
    window.show()
    start = window.height()
    window.toggle_science()
    assert window.height() == start + 132
    window.toggle_science()
    assert window.height() == start
    qtbot.keyClicks(window.display, "12+3=")
    qtbot.keyClick(window.display, Qt.Key.Key_Left)
    qtbot.keyClicks(window.display, "0")
    assert window.display.text() == "105"
