"""Result card: renders operation output blocks (matrices, key/value rows, text)."""
from __future__ import annotations

import math
from fractions import Fraction

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..core.format import fmt, fmt_matrix
from ..core.operations import Block, result_to_text
from .discard import discard
from .icons import IconButton
from .matrix_view import MatrixView
from .widgets import Card, EmptyState, ProgressLine, Toast

MAX_CHAIN = 8


class ResultPanel(Card):
    use_as_a = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(padding=(20, 16, 20, 16), spacing=12)
        self._blocks: list[Block] = []
        self._decimal = False
        self._digits = 6

        head = QHBoxLayout()
        head.setSpacing(6)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        self._title = QLabel("Result")
        self._title.setObjectName("heading")
        self._sig = QLabel("")
        self._sig.setObjectName("tertiary")
        titles.addWidget(self._title)
        titles.addWidget(self._sig)
        head.addLayout(titles, 1)
        self._use_a = QPushButton("Use as A")
        self._use_a.setObjectName("ghost")
        self._use_a.setCursor(Qt.CursorShape.PointingHandCursor)
        self._use_a.setToolTip("Copy the first result matrix into A")
        self._use_a.clicked.connect(self._emit_use_a)
        self._use_a.hide()
        self._copy = IconButton("copy", tooltip="Copy result as text")
        self._copy.clicked.connect(self._copy_text)
        self._copy.setEnabled(False)
        head.addWidget(self._use_a)
        head.addWidget(self._copy)
        self.body.addLayout(head)

        self._progress = ProgressLine()
        self.body.addWidget(self._progress)

        self._scroll = QScrollArea()
        self._scroll.setObjectName("plain")
        self._scroll.setWidgetResizable(True)
        self._content = QWidget()
        self._lay = QVBoxLayout(self._content)
        self._lay.setContentsMargins(0, 4, 0, 0)
        self._lay.setSpacing(22)
        self._scroll.setWidget(self._content)
        self.body.addWidget(self._scroll, 1)

        self._empty = EmptyState("search", "No result yet", "Choose an operation to see its result here.")
        self._lay.addWidget(self._empty)

    # ------------------------------------------------------------ public

    def set_header(self, title: str, signature: str) -> None:
        self._title.setText(title)
        self._sig.setText(signature)

    def set_busy(self, busy: bool) -> None:
        self._progress.set_indeterminate(busy)

    def show_blocks(self, blocks: list[Block], decimal: bool, digits: int) -> None:
        self._blocks, self._decimal, self._digits = blocks, decimal, digits
        self._render()

    def rerender(self, decimal: bool, digits: int) -> None:
        self._decimal, self._digits = decimal, digits
        if self._blocks:
            self._render()

    def show_error(self, message: str) -> None:
        self._blocks = []
        self._reset_content()
        label = QLabel(message)
        label.setObjectName("error")
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._lay.addWidget(label)
        self._lay.addStretch(1)
        self._copy.setEnabled(False)
        self._use_a.hide()

    # ------------------------------------------------------------ rendering

    def _reset_content(self) -> None:
        while self._lay.count():
            item = self._lay.takeAt(0)
            widget = item.widget()
            if widget is None:
                continue
            if widget is self._empty:
                widget.hide()
            else:
                discard(widget)

    def _render(self) -> None:
        self._reset_content()
        for blk in self._blocks:
            self._lay.addWidget(self._block_widget(blk))
        self._lay.addStretch(1)
        self._copy.setEnabled(True)
        self._use_a.setVisible(self._chain_rows() is not None)

    def _block_widget(self, blk: Block) -> QWidget:
        host = QWidget()
        lay = QVBoxLayout(host)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        if blk.title:
            title = QLabel(blk.title)
            title.setObjectName("secondary")
            lay.addWidget(title)
        if blk.matrix is not None:
            lay.addWidget(MatrixView(fmt_matrix(blk.matrix, self._decimal, self._digits)), 0,
                          Qt.AlignmentFlag.AlignLeft)
        if blk.pairs:
            grid_host = QWidget()
            grid = QGridLayout(grid_host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(28)
            grid.setVerticalSpacing(8)
            for row, (key, value) in enumerate(blk.pairs):
                k = QLabel(key)
                k.setObjectName("secondary")
                v = QLabel(fmt(value, self._decimal, self._digits))
                v.setObjectName("mono")
                v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                grid.addWidget(k, row, 0)
                grid.addWidget(v, row, 1)
            grid.setColumnStretch(2, 1)
            lay.addWidget(grid_host)
        if blk.text:
            label = QLabel(blk.text)
            label.setObjectName("mono")
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(label)
        return host

    # ------------------------------------------------------------ actions

    def _chain_rows(self) -> list[list[str]] | None:
        """First matrix block as parseable strings, or None when it cannot feed matrix A."""
        for blk in self._blocks:
            if blk.matrix is None:
                continue
            rows = blk.matrix
            if len(rows) > MAX_CHAIN or len(rows[0]) > MAX_CHAIN:
                return None
            out = []
            for row in rows:
                cells = []
                for x in row:
                    if isinstance(x, bool) or not isinstance(x, (Fraction, int, float)):
                        return None
                    if isinstance(x, float) and not math.isfinite(x):
                        return None
                    cells.append(fmt(x, False, 10))
                out.append(cells)
            return out
        return None

    def _emit_use_a(self) -> None:
        rows = self._chain_rows()
        if rows is not None:
            self.use_as_a.emit(rows)

    def _copy_text(self) -> None:
        QGuiApplication.clipboard().setText(result_to_text(self._blocks, self._decimal, self._digits))
        Toast.show_message(self, "Result copied")
