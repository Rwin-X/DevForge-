import json

import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest

from sudokuforge.core.samples import SAMPLE_SOLUTION
from sudokuforge.ui import theme, workers
from sudokuforge.ui.main_window import MainWindow
from sudokuforge.ui.settings import Settings

SOLUTION = [int(ch) for ch in SAMPLE_SOLUTION]


@pytest.fixture(scope="module", autouse=True)
def _theme(qapp):
    theme.apply_theme(qapp)
    yield
    workers.shutdown()


@pytest.fixture
def window(qtbot, tmp_path):
    win = MainWindow(data_dir=tmp_path, settings=Settings("SudokuForgeTest", path=str(tmp_path / "settings.ini")))
    qtbot.addWidget(win)
    win.show()
    return win


def first_empty(win):
    g = win.game
    return next(c for c in g.model.cells if not g.value(c))


def click_cell(win, cell, modifiers=Qt.KeyboardModifier.NoModifier):
    board = win.board
    x0, y0, cs = board._frame()
    r, c = board.puzzle.rc(cell)
    pos = QPointF(x0 + (c + 0.5) * cs, y0 + (r + 0.5) * cs).toPoint()
    QTest.mouseClick(board, Qt.MouseButton.LeftButton, modifiers, pos)


def test_starts_with_sample(window):
    assert window.game.puzzle.givens_string().replace(".", "0").startswith("53007")
    assert window.title_label.text() == "Starter puzzle"
    assert window.play_buttons["undo"].isEnabled() is False


def test_click_selects_and_keys_enter_digits(window, qtbot):
    cell = first_empty(window)
    click_cell(window, cell)
    assert window.board.selection == [cell]
    qtbot.keyClick(window.board, Qt.Key.Key_4)
    assert window.game.entries[cell] == 4
    qtbot.keyClick(window.board, Qt.Key.Key_Backspace)
    assert window.game.entries[cell] == 0


def test_givens_cannot_be_overwritten(window, qtbot):
    click_cell(window, 0)  # a given
    qtbot.keyClick(window.board, Qt.Key.Key_9)
    assert window.game.entries[0] == 0


def test_undo_redo_by_keyboard(window, qtbot):
    cell = first_empty(window)
    click_cell(window, cell)
    qtbot.keyClick(window.board, Qt.Key.Key_4)
    qtbot.keyClick(window.board, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.game.entries[cell] == 0
    qtbot.keyClick(window.board, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert window.game.entries[cell] == 4


def test_pencil_mode_adds_notes(window, qtbot):
    cell = first_empty(window)
    click_cell(window, cell)
    qtbot.keyClick(window.board, Qt.Key.Key_Space)
    assert window.pencil_toggle.isChecked()
    qtbot.keyClick(window.board, Qt.Key.Key_2)
    qtbot.keyClick(window.board, Qt.Key.Key_3)
    assert window.game.notes[cell] == (1 << 1) | (1 << 2)
    assert window.game.entries[cell] == 0


def test_drag_selects_several_cells(window):
    a, b = 2, 3
    click_cell(window, a)
    click_cell(window, b, Qt.KeyboardModifier.ControlModifier)
    assert window.board.selection == [a, b]


def test_conflict_is_marked(window, qtbot):
    cell = 2  # row 1 already holds a 5
    click_cell(window, cell)
    qtbot.keyClick(window.board, Qt.Key.Key_5)
    assert cell in window.board.conflicts and 0 in window.board.conflicts


def test_hint_then_apply(window, qtbot):
    window.hint()
    step = window._hint
    assert step and step["kind"] in ("naked", "hidden")
    assert "Press Hint again" in window.status_label.text()
    window.hint()
    assert window.game.entries[step["cell"]] == step["digit"] == SOLUTION[step["cell"]]


def test_check_marks_wrong_entry(window, qtbot):
    cell = first_empty(window)
    wrong = 1 if SOLUTION[cell] != 1 else 2
    # choose a digit that does not clash by rule so only the solution comparison flags it
    for d in range(1, 10):
        if d != SOLUTION[cell] and d not in {window.game.value(p) for p in window.game.model.peer_sets[cell]}:
            wrong = d
            break
    window.game.place(cell, wrong)
    window.check()
    assert cell in window.board.wrong


def test_solving_sets_flag_and_timer_stops(window):
    window.game.fill_solution()
    window._after_move()
    assert window.solved
    before = window.elapsed
    window._tick()
    assert window.elapsed == before


def test_digit_pad_disables_completed_digit(window):
    g = window.game
    for c in g.model.cells:
        if SOLUTION[c] == 1 and not g.is_given(c):
            g.place(c, 1)
    window._after_move()
    assert not window.play_pad._buttons[0].isEnabled()
    assert window.play_pad._buttons[1].isEnabled()


def test_restart_clears_entries(window, monkeypatch):
    monkeypatch.setattr("sudokuforge.ui.main_window.confirm", lambda *a, **k: True)
    cell = first_empty(window)
    window.game.place(cell, 4)
    window.restart()
    assert window.game.entries[cell] == 0 and window.elapsed == 0


def test_autosave_roundtrip(qtbot, tmp_path):
    settings = Settings("SudokuForgeTest", path=str(tmp_path / "s.ini"))
    one = MainWindow(data_dir=tmp_path, settings=settings)
    qtbot.addWidget(one)
    cell = first_empty(one)
    one.game.place(cell, 4)
    one.elapsed = 42
    one.close()
    two = MainWindow(data_dir=tmp_path, settings=settings)
    qtbot.addWidget(two)
    assert two.game.entries[cell] == 4 and two.elapsed == 42


def test_save_and_open_path(window, tmp_path):
    cell = first_empty(window)
    window.game.place(cell, 4)
    path = tmp_path / "saved.sudoku.json"
    path.write_text(json.dumps(window._current_game_dict()), encoding="utf-8")
    window.game.restart()
    assert window.open_path(path)
    assert window.game.entries[cell] == 4


def test_open_rejects_garbage(window, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert not window.open_path(bad)
    bad.write_text(json.dumps({"puzzle": {"kind": "standard"}}), encoding="utf-8")
    assert not window.open_path(bad)


# ----- editor ---------------------------------------------------------------------


def to_editor(win):
    win.nav.set_current("edit")
    assert win.mode == "edit"


def test_editor_sets_givens_and_clears(window, qtbot):
    to_editor(window)
    cell = first_empty_in_editor(window)
    click_cell(window, cell)
    qtbot.keyClick(window.board, Qt.Key.Key_7)
    assert window.edit_puzzle.givens[cell] == 7
    qtbot.keyClick(window.board, Qt.Key.Key_Backspace)
    assert cell not in window.edit_puzzle.givens


def first_empty_in_editor(win):
    p = win.edit_puzzle
    return next(c for c in p.active_cells() if c not in p.givens)


def test_editor_add_cage_and_remove(window):
    to_editor(window)
    window.create_blank()
    window.board.set_selection([0, 1])
    window.clue_box.setCurrentIndex(window.clue_box.findData("cage"))
    window.sum_spin.setValue(11)
    window.add_clue()
    assert window.edit_puzzle.cages == [[[0, 1], 11]]
    window.board.set_selection([0])
    window.remove_clues()
    assert window.edit_puzzle.cages == []


def test_editor_reports_errors_without_changing_puzzle(window):
    to_editor(window)
    window.create_blank()
    window.board.set_selection([0, 5])
    window.clue_box.setCurrentIndex(window.clue_box.findData("thermo"))
    window.add_clue()
    assert window.edit_puzzle.thermos == []


def test_editor_import_text(window, monkeypatch):
    to_editor(window)
    window.create_blank()
    text = "1" + "." * 80
    monkeypatch.setattr("sudokuforge.ui.main_window.prompt", lambda *a, **k: text)
    window.import_text()
    assert window.edit_puzzle.givens == {0: 1}


def test_editor_solve_unique_and_play(window, qtbot):
    to_editor(window)
    window.solve_editor()
    qtbot.waitUntil(lambda: window.edit_report is not None, timeout=60000)
    assert window.edit_report["state"] == "unique"
    assert window.edit_solution == SOLUTION
    assert "Exactly one solution" in window.solve_result.text()
    # editing a given invalidates the report; playing keeps the edit
    cell = first_empty_in_editor(window)
    window.board.set_selection([cell])
    window.on_digit(SOLUTION[cell])
    assert window.edit_report is None and window.edit_dirty
    window.nav.set_current("play")
    assert window.mode == "play"
    assert window.game.puzzle.givens[cell] == SOLUTION[cell]


def test_editor_detects_multiple_solutions(window, qtbot):
    to_editor(window)
    window.create_blank()
    window.solve_editor()
    qtbot.waitUntil(lambda: window.edit_report is not None, timeout=60000)
    assert window.edit_report["state"] == "multiple"
    assert "More than one solution" in window.solve_result.text()


def test_editor_create_other_layouts(window):
    to_editor(window)
    for kind, size in (("jigsaw", 6), ("samurai", 9), ("standard", 16), ("standard", 4)):
        window.edit_form.set_values(kind, size, "classic", "medium", [])
        window.create_blank()
        assert window.edit_puzzle.kind == kind and window.edit_puzzle.size == size
        assert window.board.puzzle is window.edit_puzzle


# ----- generation through the process pool -----------------------------------------


@pytest.mark.parametrize(
    "kind,size,variant",
    [("standard", 4, "classic"), ("standard", 9, "killer"), ("jigsaw", 6, "thermo"), ("standard", 6, "kropki")],
)
def test_generate_in_background(window, qtbot, kind, size, variant):
    window.play_form.set_values(kind, size, variant, "easy", [])
    old = window.game
    window.generate()
    assert not window.generate_button.isEnabled()
    qtbot.waitUntil(lambda: window.game is not old, timeout=90000)
    qtbot.waitUntil(lambda: window.generate_button.isEnabled(), timeout=10000)
    puzzle = window.game.puzzle
    assert puzzle.kind == kind and puzzle.size == size
    assert window.game.solution is not None
    assert window.rating["label"] in ("Easy", "Medium", "Hard", "Expert")


def test_generate_reports_impossible_rules(window, qtbot):
    window.play_form.set_values("standard", 4, "classic", "easy", ["anti_knight", "anti_king", "non_consecutive"])
    old = window.game
    window.generate()
    qtbot.waitUntil(lambda: window.generate_button.isEnabled(), timeout=60000)
    assert window.game is old  # nothing replaced


def test_setup_form_hides_unavailable_rules(window):
    form = window.play_form
    form.set_values("standard", 6, "classic", "easy", [])
    assert form._rule_rows["windoku"][0].isHidden()
    form.set_values("standard", 9, "classic", "easy", [])
    assert not form._rule_rows["windoku"][0].isHidden()
    form.set_values("samurai", 9, "classic", "easy", [])
    assert form.size() == 9 and form._rule_rows["disjoint"][0].isHidden()


def test_board_renders_every_clue_type(window):
    from sudokuforge.core import editing, layouts
    from sudokuforge.core.model import Model

    p = layouts.make_standard(9)
    p.rules = ["diagonal", "windoku"]
    editing.add_clue(p, "cage", [0, 1, 9], 12)
    editing.add_clue(p, "thermo", [20, 21, 22])
    editing.add_clue(p, "arrow", [30, 31, 32])
    editing.add_clue(p, "white_dot", [40, 41])
    editing.add_clue(p, "less", [50, 51])
    editing.add_clue(p, "renban", [60, 61, 62])
    editing.add_clue(p, "whisper", [70, 71, 72])
    editing.add_clue(p, "even", [5])
    editing.add_clue(p, "odd", [6])
    model = Model(p)
    window.board.set_content(p, model.peer_sets, [0] * 81, set(), [0] * 81)
    pixmap = window.board.grab()  # must not raise
    assert not pixmap.isNull()
