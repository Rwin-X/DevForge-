"""Reusable form widgets: puzzle setup form and digit pad."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..core import layouts
from ..core.generator import DIFFICULTIES, VARIANT_TITLES, VARIANTS
from ..core.puzzle import GLOBAL_RULES, RULE_HELP, RULE_TITLES, symbol
from .widgets import Toggle


class SetupForm(QWidget):
    """Layout, size, rules and (optionally) variant and difficulty."""

    changed = pyqtSignal()

    def __init__(self, with_generation: bool, parent: QWidget | None = None):
        super().__init__(parent)
        self._with_generation = with_generation
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.kind_box = QComboBox()
        for kind in layouts.KINDS:
            self.kind_box.addItem(layouts.KIND_TITLES[kind], kind)
        self.size_box = QComboBox()
        rows = [("Layout", self.kind_box), ("Size", self.size_box)]
        self.variant_box = QComboBox()
        self.difficulty_box = QComboBox()
        if with_generation:
            for key in VARIANTS:
                self.variant_box.addItem(VARIANT_TITLES[key], key)
            for key in DIFFICULTIES:
                self.difficulty_box.addItem(key.capitalize(), key)
            self.difficulty_box.setCurrentIndex(1)
            rows += [("Variant", self.variant_box), ("Difficulty", self.difficulty_box)]
        for i, (caption, widget) in enumerate(rows):
            label = QLabel(caption)
            label.setObjectName("secondary")
            grid.addWidget(label, i, 0)
            grid.addWidget(widget, i, 1)
        col.addLayout(grid)

        caption = QLabel("Extra rules")
        caption.setObjectName("tertiary")
        col.addWidget(caption)
        self._rule_rows: dict[str, tuple[QWidget, Toggle]] = {}
        for name in GLOBAL_RULES:
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 0, 0, 0)
            label = QLabel(RULE_TITLES[name])
            label.setToolTip(RULE_HELP[name])
            toggle = Toggle(False)
            toggle.setToolTip(RULE_HELP[name])
            toggle.toggled.connect(self.changed)
            line.addWidget(label)
            line.addStretch(1)
            line.addWidget(toggle)
            col.addWidget(row)
            self._rule_rows[name] = (row, toggle)

        self.kind_box.currentIndexChanged.connect(self._kind_changed)
        self.size_box.currentIndexChanged.connect(self._size_changed)
        self.variant_box.currentIndexChanged.connect(self.changed)
        self.difficulty_box.currentIndexChanged.connect(self.changed)
        self._refresh_sizes(9)
        self._refresh_rules()

    # ----- state --------------------------------------------------------------

    def kind(self) -> str:
        return self.kind_box.currentData()

    def size(self) -> int:
        return int(self.size_box.currentData())

    def variant(self) -> str:
        return self.variant_box.currentData() or "classic"

    def difficulty(self) -> str:
        return self.difficulty_box.currentData() or "medium"

    def rules(self) -> list[str]:
        allowed = set(layouts.available_rules(self.kind(), self.size()))
        return [n for n in GLOBAL_RULES if n in allowed and self._rule_rows[n][1].isChecked()]

    def spec(self, time_limit: float = 40.0) -> dict:
        return {
            "kind": self.kind(),
            "size": self.size(),
            "variant": self.variant(),
            "difficulty": self.difficulty(),
            "rules": self.rules(),
            "time_limit": time_limit,
        }

    def set_values(self, kind: str, size: int, variant: str, difficulty: str, rules: list[str]) -> None:
        for box, value in ((self.kind_box, kind),):
            idx = box.findData(value)
            if idx >= 0:
                box.setCurrentIndex(idx)
        self._refresh_sizes(size)
        for box, value in ((self.variant_box, variant), (self.difficulty_box, difficulty)):
            idx = box.findData(value)
            if idx >= 0:
                box.setCurrentIndex(idx)
        for name, (_row, toggle) in self._rule_rows.items():
            toggle.setChecked(name in rules)
        self._refresh_rules()

    # ----- internals ----------------------------------------------------------

    def _refresh_sizes(self, prefer: int) -> None:
        sizes = layouts.sizes_for(self.kind())
        self.size_box.blockSignals(True)
        self.size_box.clear()
        for s in sizes:
            br, bc = layouts.BOX_SHAPES.get(s, (3, 3))
            text = f"{s} x {s}" if self.kind() == "samurai" else f"{s} x {s}  ({br}x{bc} boxes)"
            if self.kind() == "samurai":
                text = "21 x 21 (five 9 x 9 grids)"
            elif self.kind() == "jigsaw":
                text = f"{s} x {s}"
            self.size_box.addItem(text, s)
        idx = self.size_box.findData(prefer)
        self.size_box.setCurrentIndex(idx if idx >= 0 else max(0, self.size_box.findData(9)))
        self.size_box.blockSignals(False)

    def _refresh_rules(self) -> None:
        allowed = set(layouts.available_rules(self.kind(), self.size()))
        for name, (row, toggle) in self._rule_rows.items():
            row.setVisible(name in allowed)
            if name not in allowed and toggle.isChecked():
                toggle.blockSignals(True)
                toggle.setChecked(False)
                toggle.blockSignals(False)

    def _kind_changed(self) -> None:
        self._refresh_sizes(self.size() if self.size_box.count() else 9)
        self._refresh_rules()
        self.changed.emit()

    def _size_changed(self) -> None:
        self._refresh_rules()
        self.changed.emit()


class DigitPad(QWidget):
    digit = pyqtSignal(int)

    COLUMNS = {4: 4, 6: 3, 8: 4, 9: 3, 12: 4, 16: 4}

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(6)
        self._buttons: list[QPushButton] = []
        self.set_size(9)

    def set_size(self, n: int) -> None:
        if len(self._buttons) == n:
            return
        for button in self._buttons:
            self._grid.removeWidget(button)
            button.deleteLater()
        self._buttons = []
        cols = self.COLUMNS.get(n, 5)
        for d in range(1, n + 1):
            button = QPushButton(symbol(d))
            button.setFixedHeight(38)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda _checked=False, value=d: self.digit.emit(value))
            row, col = divmod(d - 1, cols)
            self._grid.addWidget(button, row, col)
            self._buttons.append(button)

    def set_counts(self, counts: list[int] | None, per_digit: int) -> None:
        """Disable a digit once it has been placed ``per_digit`` times."""
        for i, button in enumerate(self._buttons):
            done = counts is not None and i < len(counts) and counts[i] >= per_digit
            button.setEnabled(not done)
