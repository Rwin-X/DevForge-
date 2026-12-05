"""Compact integer stepper: minus, value, plus."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .icons import IconButton


class Stepper(QWidget):
    valueChanged = pyqtSignal(int)

    def __init__(self, value: int = 1, minimum: int = 1, maximum: int = 8, parent=None):
        super().__init__(parent)
        self._min, self._max, self._value = minimum, maximum, value
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self._minus = IconButton("minus", size=26, icon_size=12, tooltip="Decrease")
        self._plus = IconButton("plus", size=26, icon_size=12, tooltip="Increase")
        self._label = QLabel(str(value))
        self._label.setObjectName("mono")
        self._label.setFixedWidth(24)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._minus.clicked.connect(self._decrease)
        self._plus.clicked.connect(self._increase)
        lay.addWidget(self._minus)
        lay.addWidget(self._label)
        lay.addWidget(self._plus)
        self._refresh()

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:  # noqa: N802
        value = max(self._min, min(self._max, int(value)))
        if value == self._value:
            return
        self._value = value
        self._refresh()
        self.valueChanged.emit(value)

    def _decrease(self) -> None:
        self.setValue(self._value - 1)

    def _increase(self) -> None:
        self.setValue(self._value + 1)

    def _refresh(self) -> None:
        self._label.setText(str(self._value))
        self._minus.setEnabled(self._value > self._min)
        self._plus.setEnabled(self._value < self._max)
