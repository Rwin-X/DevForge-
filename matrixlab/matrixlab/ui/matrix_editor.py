"""Editable matrix grid with size controls and quick fills."""
from __future__ import annotations

import random
from fractions import Fraction

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QWidget

from ..core.linalg import LinAlgError, Matrix, parse_matrix, parse_scalar
from .discard import discard
from .frameless import repolish
from .stepper import Stepper
from .widgets import Card, Toast

MAX_SIZE = 8
CELL_W, CELL_H = 56, 32
VISIBLE_ROWS = 4


class MatrixEditor(Card):
    changed = pyqtSignal()
    submitted = pyqtSignal()

    def __init__(self, name: str, rows: int = 3, cols: int = 3, parent=None):
        super().__init__(padding=(16, 14, 16, 14), spacing=10)
        self.name = name
        self._cells: list[list[QLineEdit]] = []
        self._building = False

        head = QHBoxLayout()
        head.setSpacing(6)
        self._title = QLabel(name)
        self._title.setObjectName("heading")
        self._rows = Stepper(rows, 1, MAX_SIZE)
        self._cols = Stepper(cols, 1, MAX_SIZE)
        self._rows.valueChanged.connect(self._on_size_changed)
        self._cols.valueChanged.connect(self._on_size_changed)
        times = QLabel("x")
        times.setObjectName("secondary")
        head.addWidget(self._title)
        head.addStretch(1)
        head.addWidget(self._rows)
        head.addWidget(times)
        head.addWidget(self._cols)
        self.body.addLayout(head)

        self._host = QWidget()
        self._grid = QGridLayout(self._host)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(6)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._scroll = QScrollArea()
        self._scroll.setObjectName("plain")
        self._scroll.setWidgetResizable(True)
        self._scroll.setWidget(self._host)
        self.body.addWidget(self._scroll)

        actions = QHBoxLayout()
        actions.setSpacing(2)
        for text, slot in (("Identity", self._fill_identity), ("Zero", self._fill_zero),
                           ("Random", self._fill_random), ("Paste", self._paste)):
            btn = QPushButton(text)
            btn.setObjectName("ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
        actions.addStretch(1)
        self.body.addLayout(actions)

        self._build(rows, cols, [])

    # ------------------------------------------------------------ grid

    def _build(self, r: int, c: int, values: list[list[str]]) -> None:
        self._building = True
        while self._grid.count():
            item = self._grid.takeAt(0)
            if item.widget() is not None:
                discard(item.widget())
        self._cells = []
        for i in range(r):
            row = []
            for j in range(c):
                text = values[i][j] if i < len(values) and j < len(values[i]) else "0"
                edit = QLineEdit(text)
                edit.setObjectName("cell")
                edit.setFixedSize(CELL_W, CELL_H)
                edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
                edit.textChanged.connect(self._on_cell_changed)
                edit.returnPressed.connect(self._on_return)
                edit.installEventFilter(self)
                self._grid.addWidget(edit, i, j)
                row.append(edit)
            self._cells.append(row)
        self._building = False
        self._scroll.setFixedHeight(min(r, VISIBLE_ROWS) * (CELL_H + 6) + (16 if c > 6 else 0))

    def _position(self, edit: QLineEdit) -> tuple[int, int] | None:
        for i, row in enumerate(self._cells):
            if edit in row:
                return i, row.index(edit)
        return None

    def _on_cell_changed(self, text: str) -> None:
        edit = self.sender()
        if isinstance(edit, QLineEdit):
            try:
                parse_scalar(text)
                bad = False
            except LinAlgError:
                bad = True
            if edit.property("invalid") != bad:
                edit.setProperty("invalid", bad)
                repolish(edit)
        if not self._building:
            self.changed.emit()

    def _on_return(self) -> None:
        pos = self._position(self.sender())
        if pos is None:
            return
        i, j = pos
        rows, cols = len(self._cells), len(self._cells[0])
        k = i * cols + j + 1
        if k < rows * cols:
            nxt = self._cells[k // cols][k % cols]
            nxt.setFocus()
            nxt.selectAll()
        else:
            self.submitted.emit()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            pos = self._position(obj)
            if pos is not None:
                i, j = pos
                i += 1 if event.key() == Qt.Key.Key_Down else -1
                if 0 <= i < len(self._cells):
                    self._cells[i][j].setFocus()
                    self._cells[i][j].selectAll()
                return True
        return super().eventFilter(obj, event)

    # ------------------------------------------------------------ data

    def text_rows(self) -> list[list[str]]:
        return [[e.text() for e in row] for row in self._cells]

    def matrix(self) -> Matrix:
        out: Matrix = []
        bad = False
        for row in self._cells:
            values = []
            for edit in row:
                try:
                    values.append(parse_scalar(edit.text()))
                except LinAlgError:
                    bad = True
                    values.append(Fraction(0))
            out.append(values)
        if bad:
            raise LinAlgError(f"Matrix {self.name} has an invalid entry")
        return out

    def set_rows(self, rows: list[list[str]], notify: bool = True) -> None:
        r, c = len(rows), len(rows[0])
        for spin, v in ((self._rows, r), (self._cols, c)):
            spin.blockSignals(True)
            spin.setValue(v)
            spin.blockSignals(False)
        self._build(r, c, rows)
        if notify:
            self.changed.emit()

    def set_active(self, active: bool) -> None:
        self.setEnabled(active)

    # ------------------------------------------------------------ actions

    def _on_size_changed(self, *_args) -> None:
        self._build(self._rows.value(), self._cols.value(), self.text_rows())
        self.changed.emit()

    def _fill(self, fn) -> None:
        rows = [[fn(i, j) for j in range(len(self._cells[0]))] for i in range(len(self._cells))]
        self.set_rows(rows)

    def _fill_identity(self) -> None:
        self._fill(lambda i, j: "1" if i == j else "0")

    def _fill_zero(self) -> None:
        self._fill(lambda i, j: "0")

    def _fill_random(self) -> None:
        rng = random.Random()
        self._fill(lambda i, j: str(rng.randint(-9, 9)))

    def _paste(self) -> None:
        text = QGuiApplication.clipboard().text()
        try:
            m = parse_matrix(text)
            if len(m) > MAX_SIZE or len(m[0]) > MAX_SIZE:
                raise LinAlgError(f"Maximum size is {MAX_SIZE}x{MAX_SIZE}")
        except LinAlgError as exc:
            Toast.show_message(self, f"Cannot paste: {exc}", kind="error")
            return
        self.set_rows([[str(x) for x in row] for row in m])
