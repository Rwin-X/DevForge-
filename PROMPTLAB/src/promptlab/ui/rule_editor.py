"""Compact editor for the deterministic rule set used by rule-based evaluation."""

from __future__ import annotations

from PyQt6.QtWidgets import QCheckBox, QFormLayout, QLineEdit, QSpinBox, QWidget

from ..core.evaluation.schemas import RuleSet


def _split(text: str) -> list[str]:
    return [p.strip() for p in text.split(",") if p.strip()]


class RuleEditor(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)
        self.max_words = QSpinBox()
        self.max_words.setRange(0, 100_000)
        self.max_words.setSpecialValueText("no limit")
        self.max_chars = QSpinBox()
        self.max_chars.setRange(0, 1_000_000)
        self.max_chars.setSpecialValueText("no limit")
        self.must_contain = QLineEdit()
        self.must_contain.setPlaceholderText("comma separated; case-insensitive")
        self.must_not = QLineEdit()
        self.must_not.setPlaceholderText("comma separated; case-insensitive")
        self.regex = QLineEdit()
        self.regex.setPlaceholderText("regular expressions, comma separated")
        self.valid_json = QCheckBox("Response must be valid JSON")
        self.json_keys = QLineEdit()
        self.json_keys.setPlaceholderText("required JSON keys, comma separated")
        form.addRow("Max words", self.max_words)
        form.addRow("Max characters", self.max_chars)
        form.addRow("Must contain", self.must_contain)
        form.addRow("Must not contain", self.must_not)
        form.addRow("Must match", self.regex)
        form.addRow("", self.valid_json)
        form.addRow("JSON keys", self.json_keys)

    def value(self) -> RuleSet:
        return RuleSet(max_words=self.max_words.value() or None, max_chars=self.max_chars.value() or None,
                       must_contain=_split(self.must_contain.text()), must_not_contain=_split(self.must_not.text()),
                       regex_must_match=_split(self.regex.text()), valid_json=self.valid_json.isChecked(),
                       required_json_keys=_split(self.json_keys.text()))

    def set_value(self, rules: RuleSet) -> None:
        self.max_words.setValue(rules.max_words or 0)
        self.max_chars.setValue(rules.max_chars or 0)
        self.must_contain.setText(", ".join(rules.must_contain))
        self.must_not.setText(", ".join(rules.must_not_contain))
        self.regex.setText(", ".join(rules.regex_must_match))
        self.valid_json.setChecked(rules.valid_json)
        self.json_keys.setText(", ".join(rules.required_json_keys))
