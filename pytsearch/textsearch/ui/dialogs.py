"""Themed frameless dialogs. Use these instead of QMessageBox/QInputDialog, which QSS cannot fully style."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .frameless import TitleBar
from .widgets import orPasswordField


class Dialog(QDialog):
    """Modal frameless dialog. Add content with add_content(), buttons with add_button()."""

    def __init__(self, parent: QWidget | None, title: str, *, width: int = 420):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.setMinimumWidth(width)
        self._placed = False

        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        frame = QFrame()
        frame.setObjectName("windowFrame")
        shell.addWidget(frame)
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title_bar = TitleBar(self, title, controls=("close",))
        outer.addWidget(self.title_bar)

        content = QWidget()
        self._body = QVBoxLayout(content)
        self._body.setContentsMargins(20, 16, 20, 18)
        self._body.setSpacing(14)
        self._buttons = QHBoxLayout()
        self._buttons.setSpacing(8)
        self._buttons.addStretch(1)
        self._body.addLayout(self._buttons)
        outer.addWidget(content)

    def add_content(self, widget: QWidget) -> None:
        self._body.insertWidget(self._body.count() - 1, widget)

    def add_button(self, text: str, *, role: str = "", on_click=None, default: bool = False) -> QPushButton:
        """role: '' (neutral), 'primary' or 'danger'."""
        btn = QPushButton(text)
        if role:
            btn.setObjectName(role)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setDefault(default)
        btn.setAutoDefault(default)
        if on_click is not None:
            btn.clicked.connect(on_click)
        self._buttons.addWidget(btn)
        return btn

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._placed:
            self._placed = True
            parent = self.parentWidget()
            if parent is not None:
                geo = self.frameGeometry()
                geo.moveCenter(parent.window().frameGeometry().center())
                self.move(geo.topLeft())


def _message(text: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setMinimumWidth(360)
    return label


def confirm(parent: QWidget | None, title: str, text: str, *, ok: str = "Confirm",
            cancel: str = "Cancel", danger: bool = False) -> bool:
    dlg = Dialog(parent, title)
    dlg.add_content(_message(text))
    dlg.add_button(cancel, on_click=dlg.reject)
    dlg.add_button(ok, role="danger" if danger else "primary", on_click=dlg.accept, default=True)
    return dlg.exec() == QDialog.DialogCode.Accepted


def info(parent: QWidget | None, title: str, text: str, *, ok: str = "OK") -> None:
    dlg = Dialog(parent, title)
    dlg.add_content(_message(text))
    dlg.add_button(ok, role="primary", on_click=dlg.accept, default=True)
    dlg.exec()


def prompt(parent: QWidget | None, title: str, label: str, *, text: str = "",
           password: bool = False, ok: str = "OK") -> str | None:
    """Single-line input. Returns the text, or None when cancelled."""
    dlg = Dialog(parent, title)
    dlg.add_content(_message(label))
    field = PasswordField("") if password else QLineEdit()
    field.setText(text)
    dlg.add_content(field)
    dlg.add_button("Cancel", on_click=dlg.reject)
    dlg.add_button(ok, role="primary", on_click=dlg.accept, default=True)
    field.setFocus()
    return field.text() if dlg.exec() == QDialog.DialogCode.Accepted else None
