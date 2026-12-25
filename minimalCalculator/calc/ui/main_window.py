"""Calculator window."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                             QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from ..core.evaluator import CalcError
from ..core.session import Session
from .frameless import FramelessWindow, repolish

BASE_SIZE = (320, 480)
SCIENCE_HEIGHT = 132

# (label, inserted text, role)
KEYPAD = (
    (("C", "clear", "fn"), ("⌫", "back", "fn"), ("%", "%", "fn"), ("÷", "÷", "op")),
    (("7", "7", ""), ("8", "8", ""), ("9", "9", ""), ("×", "×", "op")),
    (("4", "4", ""), ("5", "5", ""), ("6", "6", ""), ("−", "−", "op")),
    (("1", "1", ""), ("2", "2", ""), ("3", "3", ""), ("+", "+", "op")),
    (("( )", "paren", "fn"), ("0", "0", ""), (".", ".", ""), ("=", "equals", "equals")),
)
SCIENCE = (
    (("sin", "sin("), ("cos", "cos("), ("tan", "tan("), ("ln", "ln("), ("log", "log(")),
    (("asin", "asin("), ("acos", "acos("), ("atan", "atan("), ("√", "√("), ("xʸ", "^")),
    (("π", "π"), ("e", "e"), ("n!", "!"), ("mod", "mod"), ("ans", "ans")),
)
LOCAL_DIGITS = dict(zip("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩٫", "01234567890123456789."))
OPERATORS = tuple("+-*/^!%×÷−")


class Display(QLineEdit):
    """Line edit that forwards calculator keys as signals."""

    submitted = pyqtSignal()
    recalled = pyqtSignal(int)
    typed = pyqtSignal(str)
    copy_requested = pyqtSignal()

    def keyPressEvent(self, event) -> None:
        key, text = event.key(), event.text()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) or text == "=":
            self.submitted.emit()
        elif key == Qt.Key.Key_Escape:
            self.clear()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.recalled.emit(-1 if key == Qt.Key.Key_Up else 1)
        elif event.matches(QKeySequence.StandardKey.Copy) and not self.hasSelectedText():
            self.copy_requested.emit()
        elif text and text.isprintable():
            self.typed.emit(LOCAL_DIGITS.get(text, text))
        else:
            super().keyPressEvent(event)


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__("Calculator")
        self.session = Session()
        self._fresh = False  # True right after "=", so a new number replaces the result
        self.setMinimumSize(300, 440)
        self.resize(*BASE_SIZE)

        self.angle_button = self._button("DEG", "angle", "mode")
        self.angle_button.setToolTip("Degrees / radians (Ctrl+D)")
        self.science_button = self._button("fx", "science", "mode")
        self.science_button.setToolTip("Scientific keys (Ctrl+F)")
        top = QHBoxLayout()
        top.addWidget(self.angle_button)
        top.addStretch(1)
        top.addWidget(self.science_button)

        self.history_label = self._label("tertiary")
        self.display = Display()
        self.display.setObjectName("display")
        self.display.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.display.setPlaceholderText("0")
        self.preview_label = self._label("preview")

        self.science_panel = self._grid(
            [[(label, token, "fn") for label, token in row] for row in SCIENCE])
        self.science_panel.setFixedHeight(SCIENCE_HEIGHT - 8)
        self.science_panel.hide()
        keypad = self._grid(KEYPAD)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(8)
        layout.addLayout(top)
        layout.addWidget(self.history_label)
        layout.addWidget(self.display)
        layout.addWidget(self.preview_label)
        layout.addWidget(self.science_panel)
        layout.addWidget(keypad, 1)
        self.set_content(content)

        self.display.textChanged.connect(self._update_preview)
        self.display.cursorPositionChanged.connect(self._leave_result)
        self.display.submitted.connect(self.submit)
        self.display.recalled.connect(self.recall)
        self.display.typed.connect(self.insert)
        self.display.copy_requested.connect(self.copy_result)
        QShortcut(QKeySequence("Ctrl+D"), self).activated.connect(self.toggle_angle)
        QShortcut(QKeySequence("Ctrl+F"), self).activated.connect(self.toggle_science)
        self.display.setFocus()

    # -- construction -----------------------------------------------------
    def _label(self, name: str) -> QLabel:
        label = QLabel()
        label.setObjectName(name)
        label.setAlignment(Qt.AlignmentFlag.AlignRight)
        label.setMinimumHeight(18)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        return label

    def _button(self, label: str, token: str, role: str) -> QPushButton:
        button = QPushButton(label)
        button.setProperty("token", token)
        button.setProperty("role", role or "digit")
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.clicked.connect(self._on_button)
        return button

    def _grid(self, rows) -> QWidget:
        panel = QWidget()
        grid = QGridLayout(panel)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)
        for r, row in enumerate(rows):
            for c, (label, token, role) in enumerate(row):
                button = self._button(label, token, role)
                button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
                button.setMinimumHeight(32)
                grid.addWidget(button, r, c)
        return panel

    # -- actions ----------------------------------------------------------
    def _on_button(self) -> None:
        token = self.sender().property("token")
        actions = {"clear": self.display.clear, "back": self.backspace,
                   "paren": self.insert_paren, "equals": self.submit,
                   "angle": self.toggle_angle, "science": self.toggle_science}
        if token in actions:
            actions[token]()
        else:
            self.insert(token)

    def insert(self, text: str) -> None:
        if self._fresh:
            self._fresh = False
            if text.startswith(OPERATORS) or text == "mod":
                self.display.deselect()
                self.display.end(False)
            else:
                self.session.carry = ""
                self.display.clear()
        self.display.insert(text)

    def insert_paren(self) -> None:
        before = "" if self._fresh else self.display.text()[:self.display.cursorPosition()]
        closing = (before.count("(") > before.count(")")
                   and before[-1:] not in ("", "(", "+", "−", "-", "×", "*", "÷", "/", "^"))
        self.insert(")" if closing else "(")

    def backspace(self) -> None:
        self._fresh = False
        self.display.backspace()

    def submit(self) -> None:
        text = self.display.text()
        if not text.strip():
            return
        try:
            result = self.session.submit(text)
        except CalcError as error:
            self._show_preview(str(error), "error")
            return
        self.history_label.setText(f"{self.session.history[-1]} =")
        self.display.setText(result)
        self._show_preview("", "")
        self._fresh = True

    def recall(self, step: int) -> None:
        entry = self.session.recall(step)
        if entry is not None:
            self._fresh = False
            self.session.carry = ""
            self.display.setText(entry)

    def copy_result(self) -> None:
        text = self.preview_label.property("result") or self.display.text()
        if text:
            QApplication.clipboard().setText(text)
            self._show_preview("Copied", "")

    def toggle_angle(self) -> None:
        self.session.degrees = not self.session.degrees
        self.angle_button.setText("DEG" if self.session.degrees else "RAD")
        if not self._fresh:
            self._update_preview(self.display.text())

    def toggle_science(self) -> None:
        show = self.science_panel.isHidden()
        height = self.height() + (SCIENCE_HEIGHT if show else -SCIENCE_HEIGHT)
        self.science_panel.setVisible(show)
        self.setMinimumHeight(440 + (SCIENCE_HEIGHT if show else 0))
        if not self.isMaximized():
            self.resize(self.width(), height)

    def _leave_result(self) -> None:
        self._fresh = False  # moving the cursor means the user is editing the result

    # -- preview ------------------------------------------------------------
    def _update_preview(self, text: str) -> None:
        if text != self.session.carry:
            self._fresh = False
        result = ""
        if text.strip() and not self._fresh:
            try:
                result = self.session.preview(text)
            except CalcError:
                pass  # half-typed input is normal; errors appear on "="
        self._show_preview(result if result != text else "", "", result)

    def _show_preview(self, text: str, kind: str, result: str = "") -> None:
        self.preview_label.setProperty("result", result)
        self.preview_label.setText(text)
        if self.preview_label.property("kind") != kind:
            self.preview_label.setProperty("kind", kind)
            repolish(self.preview_label)
