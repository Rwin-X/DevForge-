"""Main window: Play and Editor modes around one board."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import editing, layouts
from ..core.game import Game
from ..core.generator import VARIANT_TITLES
from ..core.jobs import analyze_job, generate_job
from ..core.model import Model
from ..core.puzzle import Puzzle
from ..core.samples import sample_game
from . import theme
from .board import BoardWidget
from .dialogs import confirm, prompt
from .forms import DigitPad, SetupForm
from .frameless import FramelessWindow
from .settings import Settings
from .widgets import Card, ProgressLine, SidebarNav, StatTile, Toast, Toggle
from .workers import run_process

log = logging.getLogger(__name__)

FILE_FILTER = "Sudoku Forge puzzle (*.sudoku.json);;JSON (*.json)"


def _caption(text: str, name: str = "secondary") -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setWordWrap(True)
    return label


def _card(title: str) -> Card:
    card = Card()
    card.body.addWidget(_caption(title, "heading"))
    return card


def _fmt_time(seconds: int) -> str:
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


class MainWindow(FramelessWindow):
    def __init__(self, data_dir: Path | None = None, settings: Settings | None = None):
        super().__init__("Sudoku Forge")
        self.settings = settings or Settings("SudokuForge")
        self.data_dir = Path(data_dir) if data_dir else None
        self.mode = "play"
        self.game: Game = sample_game()
        self.rating: dict | None = None
        self.elapsed = 0
        self.solved = False
        self._token = 0  # invalidates results of superseded background jobs
        self._hint: dict | None = None
        # editor state
        self.edit_puzzle: Puzzle | None = None
        self.edit_model: Model | None = None
        self.edit_dirty = False
        self.edit_solution: list[int] | None = None
        self.edit_report: dict | None = None
        self.edit_show_solution = False

        self.board = BoardWidget()
        self._build_ui()
        self._connect()
        self._restore_settings()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)
        if not self._load_autosave():
            self.load_game(self.game, rating={"label": "Easy", "clues": len(self.game.puzzle.givens), "level": 0, "unique": True})

    # ----- construction ---------------------------------------------------------

    def _build_ui(self) -> None:
        shell = QHBoxLayout()
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        self.nav = SidebarNav(width=150)
        self.nav.add_item("play", "play", "Play")
        self.nav.add_item("edit", "edit", "Editor")
        divider = QWidget()
        divider.setFixedWidth(1)
        divider.setStyleSheet(f"background-color: {theme.BORDER};")

        center = QVBoxLayout()
        center.setContentsMargins(18, 14, 14, 14)
        center.setSpacing(8)
        head = QHBoxLayout()
        self.title_label = QLabel("")
        self.title_label.setObjectName("heading")
        self.info_label = QLabel("")
        self.info_label.setObjectName("secondary")
        head.addWidget(self.title_label)
        head.addStretch(1)
        head.addWidget(self.info_label)
        center.addLayout(head)
        center.addWidget(self.board, 1)
        self.status_label = _caption("")
        self.status_label.setMinimumHeight(40)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        center.addWidget(self.status_label)

        self.panels = QStackedWidget()
        self.panels.addWidget(self._scroll(self._build_play_panel()))
        self.panels.addWidget(self._scroll(self._build_edit_panel()))
        self.panels.setFixedWidth(330)

        shell.addWidget(self.nav)
        shell.addWidget(divider)
        shell.addLayout(center, 1)
        shell.addWidget(self.panels)
        host = QWidget()
        host.setLayout(shell)
        self.set_content(host)
        self.resize(1240, 800)

    @staticmethod
    def _scroll(widget: QWidget) -> QScrollArea:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(widget)
        return area

    def _build_play_panel(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(6, 14, 14, 14)
        col.setSpacing(12)

        game = _card("Game")
        tiles = QHBoxLayout()
        self.time_tile = StatTile("Time", "00:00")
        self.level_tile = StatTile("Level", "-")
        tiles.addWidget(self.time_tile)
        tiles.addWidget(self.level_tile)
        game.body.addLayout(tiles)
        pencil_row = QHBoxLayout()
        pencil_row.addWidget(QLabel("Pencil notes"))
        pencil_row.addStretch(1)
        self.pencil_toggle = Toggle(False)
        pencil_row.addWidget(self.pencil_toggle)
        game.body.addLayout(pencil_row)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.play_buttons: dict[str, QPushButton] = {}
        names = [
            ("undo", "Undo"), ("redo", "Redo"), ("erase", "Erase"),
            ("hint", "Hint"), ("check", "Check"), ("fill_notes", "Fill notes"),
            ("clear_notes", "Clear notes"), ("restart", "Restart"), ("reveal", "Reveal"),
        ]
        for i, (key, text) in enumerate(names):
            button = QPushButton(text)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setStyleSheet("padding: 7px 6px;")
            self.play_buttons[key] = button
            grid.addWidget(button, i // 3, i % 3)
        game.body.addLayout(grid)
        col.addWidget(game)

        digits = _card("Digits")
        self.play_pad = DigitPad()
        digits.body.addWidget(self.play_pad)
        col.addWidget(digits)

        files = _card("File")
        row = QHBoxLayout()
        self.play_open = QPushButton("Open")
        self.play_save = QPushButton("Save")
        row.addWidget(self.play_open)
        row.addWidget(self.play_save)
        files.body.addLayout(row)
        col.addWidget(files)
        gen = _card("New puzzle")
        self.play_form = SetupForm(with_generation=True)
        gen.body.addWidget(self.play_form)
        self.generate_button = QPushButton("Generate")
        self.generate_button.setObjectName("primary")
        gen.body.addWidget(self.generate_button)
        self.busy_bar = ProgressLine()
        self.busy_bar.setVisible(False)
        gen.body.addWidget(self.busy_bar)
        col.addWidget(gen)

        col.addStretch(1)
        return page

    def _build_edit_panel(self) -> QWidget:
        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(6, 14, 14, 14)
        col.setSpacing(12)

        grid_card = _card("Blank grid")
        self.edit_form = SetupForm(with_generation=False)
        grid_card.body.addWidget(self.edit_form)
        row = QHBoxLayout()
        self.create_button = QPushButton("Create grid")
        self.regions_button = QPushButton("Set regions")
        self.regions_button.setToolTip("Define jigsaw regions from text: one character per cell, equal characters share a region.")
        row.addWidget(self.create_button)
        row.addWidget(self.regions_button)
        grid_card.body.addLayout(row)
        col.addWidget(grid_card)

        clue_card = _card("Clues")
        clue_card.body.addWidget(_caption("Select cells by clicking or dragging. The order of selection matters for lines and arrows."))
        self.clue_box = QComboBox()
        for key, (title, _minimum) in editing.CLUE_KINDS.items():
            self.clue_box.addItem(title, key)
        clue_card.body.addWidget(self.clue_box)
        sum_row = QHBoxLayout()
        self.sum_label = QLabel("Cage sum")
        self.sum_label.setObjectName("secondary")
        self.sum_spin = QSpinBox()
        self.sum_spin.setRange(1, 999)
        self.sum_spin.setValue(10)
        self.sum_spin.setMinimumWidth(96)
        sum_row.addWidget(self.sum_label)
        sum_row.addStretch(1)
        sum_row.addWidget(self.sum_spin)
        clue_card.body.addLayout(sum_row)
        buttons = QHBoxLayout()
        self.add_clue_button = QPushButton("Add to selection")
        self.remove_clue_button = QPushButton("Remove clues")
        buttons.addWidget(self.add_clue_button)
        buttons.addWidget(self.remove_clue_button)
        clue_card.body.addLayout(buttons)
        col.addWidget(clue_card)

        given_card = _card("Givens")
        given_card.body.addWidget(_caption("Type a digit or use the pad. Backspace clears a cell."))
        self.edit_pad = DigitPad()
        given_card.body.addWidget(self.edit_pad)
        text_row = QHBoxLayout()
        self.import_button = QPushButton("Import text")
        self.export_button = QPushButton("Copy text")
        text_row.addWidget(self.import_button)
        text_row.addWidget(self.export_button)
        given_card.body.addLayout(text_row)
        clear_row = QHBoxLayout()
        self.clear_givens_button = QPushButton("Clear givens")
        self.clear_clues_button = QPushButton("Clear clues")
        clear_row.addWidget(self.clear_givens_button)
        clear_row.addWidget(self.clear_clues_button)
        given_card.body.addLayout(clear_row)
        col.addWidget(given_card)

        solve_card = _card("Solve")
        self.solve_button = QPushButton("Solve")
        self.solve_button.setObjectName("primary")
        solve_card.body.addWidget(self.solve_button)
        self.solve_bar = ProgressLine()
        self.solve_bar.setVisible(False)
        solve_card.body.addWidget(self.solve_bar)
        self.solve_result = _caption("Check that the puzzle has exactly one solution.")
        solve_card.body.addWidget(self.solve_result)
        row2 = QHBoxLayout()
        self.show_solution_button = QPushButton("Show solution")
        self.play_this_button = QPushButton("Play this")
        row2.addWidget(self.show_solution_button)
        row2.addWidget(self.play_this_button)
        solve_card.body.addLayout(row2)
        col.addWidget(solve_card)

        files = _card("File")
        row3 = QHBoxLayout()
        self.edit_open = QPushButton("Open")
        self.edit_save = QPushButton("Save")
        row3.addWidget(self.edit_open)
        row3.addWidget(self.edit_save)
        files.body.addLayout(row3)
        col.addWidget(files)
        col.addStretch(1)
        return page

    def _connect(self) -> None:
        self.nav.changed.connect(self._nav_changed)
        b = self.board
        b.digitEntered.connect(self.on_digit)
        b.eraseRequested.connect(self.on_erase)
        b.pencilToggled.connect(lambda: self.pencil_toggle.setChecked(not self.pencil_toggle.isChecked()))
        b.undoRequested.connect(self.undo)
        b.redoRequested.connect(self.redo)
        b.selectionChanged.connect(self._selection_changed)
        self.play_pad.digit.connect(self.on_digit)
        self.edit_pad.digit.connect(self.on_digit)
        self.generate_button.clicked.connect(self.generate)
        pb = self.play_buttons
        pb["undo"].clicked.connect(self.undo)
        pb["redo"].clicked.connect(self.redo)
        pb["erase"].clicked.connect(self.on_erase)
        pb["hint"].clicked.connect(self.hint)
        pb["check"].clicked.connect(self.check)
        pb["fill_notes"].clicked.connect(self.fill_notes)
        pb["clear_notes"].clicked.connect(self.clear_notes)
        pb["restart"].clicked.connect(self.restart)
        pb["reveal"].clicked.connect(self.reveal)
        self.play_open.clicked.connect(self.open_file)
        self.play_save.clicked.connect(self.save_file)
        self.edit_open.clicked.connect(self.open_file)
        self.edit_save.clicked.connect(self.save_file)
        self.create_button.clicked.connect(self.create_blank)
        self.regions_button.clicked.connect(self.set_regions)
        self.clue_box.currentIndexChanged.connect(self._clue_kind_changed)
        self.add_clue_button.clicked.connect(self.add_clue)
        self.remove_clue_button.clicked.connect(self.remove_clues)
        self.import_button.clicked.connect(self.import_text)
        self.export_button.clicked.connect(self.export_text)
        self.clear_givens_button.clicked.connect(self.clear_givens)
        self.clear_clues_button.clicked.connect(self.clear_clues)
        self.solve_button.clicked.connect(self.solve_editor)
        self.show_solution_button.clicked.connect(self.toggle_solution)
        self.play_this_button.clicked.connect(lambda: self.nav.set_current("play"))
        self._clue_kind_changed()

    # ----- settings and autosave ------------------------------------------------

    def _restore_settings(self) -> None:
        s = self.settings
        rules = [r for r in str(s.get("setup/rules", "", str)).split(",") if r]
        self.play_form.set_values(
            str(s.get("setup/kind", "standard", str)),
            int(s.get("setup/size", 9, int)),
            str(s.get("setup/variant", "classic", str)),
            str(s.get("setup/difficulty", "medium", str)),
            rules,
        )
        s.restore_geometry(self)

    def _save_settings(self) -> None:
        f, s = self.play_form, self.settings
        s.set("setup/kind", f.kind())
        s.set("setup/size", f.size())
        s.set("setup/variant", f.variant())
        s.set("setup/difficulty", f.difficulty())
        s.set("setup/rules", ",".join(f.rules()))
        s.save_geometry(self)

    def _autosave_path(self) -> Path | None:
        return self.data_dir / "autosave.json" if self.data_dir else None

    def _autosave(self) -> None:
        path = self._autosave_path()
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = self.game.to_dict()
            data["elapsed"] = self.elapsed
            data["rating"] = self.rating
            path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            log.exception("autosave failed")

    def _load_autosave(self) -> bool:
        path = self._autosave_path()
        if path is None or not path.exists():
            return False
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            game = Game.from_dict(data)
            self.load_game(game, rating=data.get("rating"), elapsed=int(data.get("elapsed", 0)))
            return True
        except (OSError, ValueError, KeyError, TypeError):
            log.exception("could not restore the previous game")
            return False

    def closeEvent(self, event) -> None:
        self._save_settings()
        self._autosave()
        super().closeEvent(event)

    # ----- loading and refreshing -----------------------------------------------

    def load_game(self, game: Game, rating: dict | None = None, elapsed: int = 0) -> None:
        self.game = game
        self.rating = rating
        self.elapsed = elapsed
        self.solved = False
        self._hint = None
        self.board.clear_marks()
        self.board.selection = []
        self.play_pad.set_size(game.model.n)
        self.edit_pad.set_size(game.model.n)
        self.status_label.setText("")
        self.refresh()
        if game.solution is None:
            self._ensure_solution()

    def refresh(self) -> None:
        if self.mode == "play":
            g = self.game
            self.board.conflicts = g.conflicts()
            self.board.set_content(g.puzzle, g.model.peer_sets, g.values(), set(g.puzzle.givens), g.notes)
            self.play_pad.set_counts(g.digit_counts(), self._per_digit(g.puzzle))
            title = g.puzzle.title or "Puzzle"
            clues = len(g.puzzle.givens)
            self.title_label.setText(title)
            self.info_label.setText(f"{clues} givens")
            label = self.rating["label"] if self.rating else "-"
            self.level_tile.set_value(label)
            self.time_tile.set_value(_fmt_time(self.elapsed))
            self.play_buttons["undo"].setEnabled(g.can_undo())
            self.play_buttons["redo"].setEnabled(g.can_redo())
        elif self.edit_puzzle is not None:
            p = self.edit_puzzle
            values = [p.givens.get(c, 0) for c in range(p.cell_count)]
            overlay = self.edit_solution if self.edit_show_solution else None
            self.board.conflicts = set()
            self.board.set_content(p, self.edit_model.peer_sets, values, set(p.givens), None, overlay)
            self.title_label.setText("Editor")
            self.info_label.setText(f"{len(p.givens)} givens")
            self.edit_pad.set_counts(None, 0)

    @staticmethod
    def _per_digit(p: Puzzle) -> int:
        """How often each digit appears in a full grid (no limit is applied to samurai grids)."""
        return 10**6 if p.kind == "samurai" else p.size

    def _selection_changed(self) -> None:
        self.board.update()

    # ----- timer ----------------------------------------------------------------

    def _tick(self) -> None:
        if self.mode != "play" or self.solved or not self.isActiveWindow():
            return
        self.elapsed += 1
        self.time_tile.set_value(_fmt_time(self.elapsed))

    def _after_move(self) -> None:
        self._hint = None
        self.board.hint_cells = set()
        self.board.hint_target = None
        self.board.wrong = set()
        self.refresh()
        if not self.solved and self.game.is_complete():
            self.solved = True
            self.status_label.setText(f"Solved in {_fmt_time(self.elapsed)}.")
            Toast.show_message(self, f"Solved in {_fmt_time(self.elapsed)}")
        self._autosave()

    # ----- play actions ---------------------------------------------------------

    def _selected(self) -> list[int]:
        return list(self.board.selection)

    def on_digit(self, digit: int) -> None:
        cells = self._selected()
        if not cells:
            Toast.show_message(self, "Select a cell first")
            return
        if self.mode == "edit":
            for c in cells:
                err = editing.set_given(self.edit_puzzle, c, digit)
                if err:
                    Toast.show_message(self, err, kind="error")
                    break
            self._edit_changed()
            return
        g = self.game
        if self.pencil_toggle.isChecked():
            changed = False
            for c in cells:
                changed |= g.toggle_note(c, digit)
        else:
            editable = [c for c in cells if not g.is_given(c)]
            if editable and all(g.entries[c] == digit for c in editable):
                changed = any([g.erase(c) for c in editable])
            else:
                changed = any([g.place(c, digit) for c in editable if g.entries[c] != digit])
        if changed:
            self._after_move()

    def on_erase(self) -> None:
        cells = self._selected()
        if not cells:
            return
        if self.mode == "edit":
            for c in cells:
                editing.set_given(self.edit_puzzle, c, 0)
            self._edit_changed()
            return
        if any([self.game.erase(c) for c in cells]):
            self._after_move()

    def undo(self) -> None:
        if self.mode == "play" and self.game.undo():
            self._after_move()

    def redo(self) -> None:
        if self.mode == "play" and self.game.redo():
            self._after_move()

    def fill_notes(self) -> None:
        if self.game.fill_notes():
            self._after_move()

    def clear_notes(self) -> None:
        if self.game.clear_all_notes():
            self._after_move()

    def restart(self) -> None:
        if confirm(self, "Restart puzzle", "Remove all your entries and notes?", ok="Restart", danger=True):
            self.game.restart()
            self.elapsed = 0
            self.solved = False
            self._after_move()

    def hint(self) -> None:
        if self.solved:
            return
        if self.game.conflicts():
            self.status_label.setText("Some digits break a rule (marked red). Fix them before asking for a hint.")
            self.refresh()
            return
        step = self.game.hint()
        if step is None:
            return
        if self._hint and step["cell"] == self._hint["cell"] and step["digit"] == self._hint["digit"] and step["cell"] is not None:
            if self.game.place(step["cell"], step["digit"]):
                self._after_move()
            return
        self._hint = step
        self.board.hint_cells = set(step["highlight"])
        self.board.hint_target = step["cell"]
        if step["cell"] is not None:
            self.board.selection = [step["cell"]]
        extra = " Press Hint again to place it." if step["cell"] is not None else ""
        self.status_label.setText(f"{step['title']}: {step['text']}{extra}")
        self.board.update()

    def check(self) -> None:
        g = self.game
        conflicts = g.conflicts()
        wrong = g.wrong_cells()
        self.board.wrong = wrong - conflicts
        self.refresh()
        if conflicts:
            Toast.show_message(self, f"{len(conflicts)} cells break a rule", kind="error")
        elif wrong:
            Toast.show_message(self, f"{len(wrong)} entries do not match the solution", kind="error")
        elif g.solution is None:
            Toast.show_message(self, "No rule is broken so far (the solution is still being computed)")
        else:
            Toast.show_message(self, "Everything entered so far is correct")

    def reveal(self) -> None:
        if self.game.solution is None:
            Toast.show_message(self, "The solution is not available yet", kind="error")
            return
        if confirm(self, "Reveal solution", "Fill in every cell with the solution?", ok="Reveal", danger=True):
            self.game.fill_solution()
            self.solved = True
            self._after_move()

    # ----- background jobs ------------------------------------------------------

    def _busy(self, on: bool) -> None:
        self.generate_button.setEnabled(not on)
        self.busy_bar.setVisible(on)
        self.busy_bar.set_indeterminate(on)

    def generate(self) -> None:
        spec = self.play_form.spec()
        if spec["kind"] == "samurai" or spec["size"] >= 12 or spec["difficulty"] in ("hard", "expert"):
            spec["time_limit"] = 60.0
        self._token += 1
        token = self._token
        self._busy(True)
        self.status_label.setText("Generating a puzzle. Large grids and hard levels can take a while.")
        self._save_settings()

        def done(result: dict) -> None:
            if token != self._token:
                return
            puzzle = Puzzle.from_dict(result["puzzle"])
            game = Game(puzzle, result["solution"])
            if self.mode != "play":
                self.nav.set_current("play")
            self.load_game(game, rating=result["rating"])
            note = ""
            if result.get("time_limited"):
                note = " The time limit cut the reduction short, so it has more givens than usual."
            rated = result["rating"]["label"]
            requested = result["requested"].capitalize()
            if rated != requested:
                note += f" Rated {rated}; {requested} was requested but not reached within the time limit."
            self.status_label.setText(f"New puzzle ready.{note}")
            self._autosave()

        def failed(message: str) -> None:
            if token == self._token:
                self.status_label.setText("")
                Toast.show_message(self, message.split(": ", 1)[-1], kind="error", ms=6000)

        run_process(generate_job, spec, on_result=done, on_error=failed, on_done=lambda: self._busy(False) if token == self._token else None, owner=self)

    def _ensure_solution(self) -> None:
        """Compute the solution in the background when only the clues are known."""
        puzzle = self.game.puzzle.copy()
        game = self.game
        data = puzzle.to_dict()

        def done(report: dict) -> None:
            if game is not self.game:
                return
            if report["state"] in ("unique", "multiple") and report["solution"]:
                game.solution = report["solution"]
                if report["rating"]:
                    self.rating = report["rating"]
                if report["state"] == "multiple":
                    self.status_label.setText("This puzzle has more than one solution. Check and Reveal follow one of them.")
                self.refresh()
            elif report["state"] == "none":
                self.status_label.setText("This puzzle has no solution.")

        run_process(analyze_job, data, 20.0, on_result=done, on_error=lambda _m: None, owner=self)

    # ----- editor ---------------------------------------------------------------

    def _nav_changed(self, key: str) -> None:
        if key == self.mode:
            return
        if key == "edit":
            self.mode = "edit"
            self.edit_puzzle = self.game.puzzle.copy()
            self.edit_model = Model(self.edit_puzzle)
            self.edit_dirty = False
            self.edit_solution = self.game.solution
            self.edit_report = None
            self.edit_show_solution = False
            self.edit_form.set_values(
                self.edit_puzzle.kind, self.edit_puzzle.size, "classic", "medium", list(self.edit_puzzle.rules)
            )
            self.panels.setCurrentIndex(1)
            self.edit_pad.set_size(self.edit_puzzle.size)
            self.board.clear_marks()
            self.status_label.setText("Editing. Changes are applied when you press Play this or switch back to Play.")
            self.solve_result.setText("Check that the puzzle has exactly one solution.")
            self.refresh()
        else:
            self.mode = "play"
            self.panels.setCurrentIndex(0)
            if self.edit_dirty and self.edit_puzzle is not None:
                puzzle = self.edit_puzzle.copy()
                puzzle.title = puzzle.title or "Custom puzzle"
                solution = self.edit_solution if self.edit_report and self.edit_report["state"] in ("unique", "multiple") else None
                self.load_game(Game(puzzle, solution), rating=self.edit_report["rating"] if self.edit_report else None)
                self.edit_dirty = False
            else:
                self.board.clear_marks()
                self.status_label.setText("")
                self.refresh()
        self.board.setFocus()

    def _edit_changed(self) -> None:
        self.edit_model = Model(self.edit_puzzle)
        self.edit_dirty = True
        self.edit_solution = None
        self.edit_report = None
        self.edit_show_solution = False
        self.solve_result.setText("The puzzle changed. Solve again to verify it.")
        self.refresh()

    def _clue_kind_changed(self) -> None:
        is_cage = self.clue_box.currentData() == "cage"
        self.sum_label.setVisible(is_cage)
        self.sum_spin.setVisible(is_cage)

    def create_blank(self) -> None:
        f = self.edit_form
        try:
            puzzle = layouts.make_layout(f.kind(), f.size())
        except ValueError as exc:
            Toast.show_message(self, str(exc), kind="error")
            return
        puzzle.rules = f.rules()
        puzzle.title = "Custom puzzle"
        self.edit_puzzle = puzzle
        self.edit_pad.set_size(puzzle.size)
        self.board.selection = []
        self._edit_changed()

    def set_regions(self) -> None:
        p = self.edit_puzzle
        if p is None or p.kind == "samurai":
            Toast.show_message(self, "Regions can be set on standard and jigsaw grids", kind="error")
            return
        text = prompt(self, "Jigsaw regions", f"{p.cell_count} characters, one per cell, row by row")
        if not text:
            return
        try:
            p.regions = layouts.regions_from_text(p.size, text)
            p.kind = "jigsaw"
            Model(p)  # validates region sizes
        except ValueError as exc:
            Toast.show_message(self, str(exc), kind="error", ms=5000)
            return
        self._edit_changed()

    def add_clue(self) -> None:
        cells = self._selected()
        kind = self.clue_box.currentData()
        total = self.sum_spin.value() if kind == "cage" else None
        err = editing.add_clue(self.edit_puzzle, kind, cells, total)
        if err:
            Toast.show_message(self, err, kind="error", ms=4000)
            return
        self.board.selection = []
        self._edit_changed()

    def remove_clues(self) -> None:
        removed = editing.remove_clues_at(self.edit_puzzle, self._selected())
        Toast.show_message(self, f"Removed {removed} clue(s)")
        if removed:
            self._edit_changed()

    def clear_givens(self) -> None:
        self.edit_puzzle.givens = {}
        self._edit_changed()

    def clear_clues(self) -> None:
        self.edit_puzzle.clear_clues()
        self._edit_changed()

    def import_text(self) -> None:
        p = self.edit_puzzle
        text = prompt(self, "Import givens", f"{len(p.active_cells())} characters, '.' or 0 for empty")
        if not text:
            return
        try:
            count = p.apply_givens_string(text)
        except ValueError as exc:
            Toast.show_message(self, str(exc), kind="error", ms=5000)
            return
        Toast.show_message(self, f"Imported {count} givens")
        self._edit_changed()

    def export_text(self) -> None:
        QApplication.clipboard().setText(self.edit_puzzle.givens_string())
        Toast.show_message(self, "Givens copied to the clipboard")

    def solve_editor(self) -> None:
        try:
            Model(self.edit_puzzle)
        except ValueError as exc:
            Toast.show_message(self, str(exc), kind="error")
            return
        self._token += 1
        token = self._token
        self.solve_button.setEnabled(False)
        self.solve_bar.setVisible(True)
        self.solve_bar.set_indeterminate(True)
        self.solve_result.setText("Solving...")

        def done(report: dict) -> None:
            if token != self._token or self.mode != "edit":
                return
            self.edit_report = report
            state = report["state"]
            self.edit_solution = report["solution"]
            if state == "unique":
                rating = report["rating"]
                label = rating["label"] if rating else "Unrated"
                self.solve_result.setText(f"Exactly one solution. Rating: {label}. Found in {report['elapsed']:.2f} s.")
            elif state == "multiple":
                self.solve_result.setText("More than one solution exists. One of them is shown; add givens to make it unique.")
            elif state == "none":
                self.solve_result.setText("No solution exists. A given or clue contradicts the rules.")
            else:
                self.solve_result.setText("Stopped after the time limit without a result.")
            self.edit_show_solution = state in ("unique", "multiple")
            self.show_solution_button.setText("Hide solution" if self.edit_show_solution else "Show solution")
            self.refresh()

        def finished() -> None:
            self.solve_button.setEnabled(True)
            self.solve_bar.setVisible(False)
            self.solve_bar.set_indeterminate(False)

        run_process(
            analyze_job, self.edit_puzzle.to_dict(), 30.0,
            on_result=done,
            on_error=lambda m: Toast.show_message(self, m.split(": ", 1)[-1], kind="error"),
            on_done=finished,
            owner=self,
        )

    def toggle_solution(self) -> None:
        if self.edit_solution is None:
            Toast.show_message(self, "Solve the puzzle first")
            return
        self.edit_show_solution = not self.edit_show_solution
        self.show_solution_button.setText("Hide solution" if self.edit_show_solution else "Show solution")
        self.refresh()

    # ----- files ----------------------------------------------------------------

    def _current_game_dict(self) -> dict:
        if self.mode == "edit" and self.edit_puzzle is not None:
            return Game(self.edit_puzzle.copy(), self.edit_solution).to_dict()
        data = self.game.to_dict()
        data["elapsed"] = self.elapsed
        data["rating"] = self.rating
        return data

    def save_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save puzzle", "puzzle.sudoku.json", FILE_FILTER)
        if not path:
            return
        try:
            Path(path).write_text(json.dumps(self._current_game_dict()), encoding="utf-8")
        except OSError as exc:
            Toast.show_message(self, f"Could not save: {exc}", kind="error")
            return
        Toast.show_message(self, "Saved")

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open puzzle", "", FILE_FILTER)
        if path:
            self.open_path(Path(path))

    def open_path(self, path: Path) -> bool:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            game = Game.from_dict(data if "puzzle" in data else {"puzzle": data})
            Model(game.puzzle)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            Toast.show_message(self, f"Could not open that file: {exc}", kind="error", ms=5000)
            return False
        if self.mode != "play":
            self.mode = "play"
            self.nav.set_current("play", emit=False)
            self.panels.setCurrentIndex(0)
        self.load_game(game, rating=data.get("rating"), elapsed=int(data.get("elapsed", 0)))
        return True


def build() -> MainWindow:
    """Factory used by the screenshot script (no autosave, default settings)."""
    return MainWindow(data_dir=None)
