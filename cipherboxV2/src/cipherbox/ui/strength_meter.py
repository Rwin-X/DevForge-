"""Password strength indicator: a thin line plus one short sentence."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..core import strength
from .common import role
from .widgets import ProgressLine


class StrengthMeter(QWidget):
    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        self.line = ProgressLine(height=3)
        self.label = role(QLabel(""), "tertiary")
        self.label.setWordWrap(True)
        layout.addWidget(self.line)
        layout.addWidget(self.label)
        self._text = ""
        self._strength = strength.assess("")

    def set_password(self, text: str) -> None:
        self._text = text
        self._strength = strength.assess(text)
        if not text:
            self.line.set_value(0.0)
            self.label.setText("")
            return
        info = self._strength
        self.line.set_value((info.score + 1) / 5)
        detail = info.warning or info.suggestion
        self.label.setText(info.label + (f"  -  {detail}" if detail else ""))

    @property
    def strength(self) -> strength.Strength:
        return self._strength

    @property
    def acceptable(self) -> bool:
        return bool(self._text) and self._strength.acceptable
