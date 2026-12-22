"""Small, calm, reusable widgets. Painted where QSS cannot express the look. The only
animation is the indeterminate progress line, which runs only while visible.

Rule: never connect a signal to a lambda that captures `self` inside a widget. It creates a
reference cycle, so the cyclic GC may free the C++ widget at an arbitrary moment, even in the
middle of one of its own paintEvents (segfault). Use bound methods."""

from __future__ import annotations

from collections import deque

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFontMetrics, QGuiApplication, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QAbstractButton, QButtonGroup, QFrame, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from . import theme
from .icons import icon_pixmap, make_icon, paint_icon


class Card(QFrame):
    """Elevated panel. Add children to `body` (a QVBoxLayout)."""

    def __init__(self, parent=None, padding: tuple[int, int, int, int] = (16, 14, 16, 14), spacing: int = 10):
        super().__init__(parent)
        self.setObjectName("card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*padding)
        self.body.setSpacing(spacing)


class ElidedLabel(QLabel):
    """Single-line label that elides with an ellipsis instead of forcing the layout wider."""

    def minimumSizeHint(self) -> QSize:
        return QSize(0, super().minimumSizeHint().height())

    def setText(self, text: str) -> None:
        super().setText(text)
        self._sync_tip()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._sync_tip()

    def _elided(self) -> str:
        return QFontMetrics(self.font()).elidedText(self.text(), Qt.TextElideMode.ElideRight, self.width())

    def _sync_tip(self) -> None:
        self.setToolTip(self.text() if self._elided() != self.text() else "")

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self._elided())


class Toggle(QAbstractButton):
    """Switch. Checked = accent outline and knob; no filled accent block."""

    def __init__(self, checked: bool = False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(34, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._key_focus = False

    def focusInEvent(self, event) -> None:
        self._key_focus = event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:
        self._key_focus = False
        super().focusOutEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.45)
        on = self.isChecked()
        edge = theme.ACCENT if on or self._key_focus else theme.BORDER
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(theme.BG_SUNKEN))
        painter.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 10, 10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.ACCENT if on else theme.TEXT_TERTIARY))
        x = self.width() - 16 if on else 4
        painter.drawEllipse(QRectF(x, 4, 12, 12))


class ProgressLine(QWidget):
    """Thin progress line. set_value(0..1) for determinate, set_indeterminate() when unknown.
    Prefer indeterminate over a fabricated percentage."""

    def __init__(self, parent=None, height: int = 3):
        super().__init__(parent)
        self.setFixedHeight(height)
        self._value = 0.0
        self._indeterminate = False
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    def set_value(self, value: float) -> None:
        self._indeterminate = False
        self._timer.stop()
        self._value = max(0.0, min(1.0, float(value)))
        self.update()

    def set_indeterminate(self, on: bool = True) -> None:
        self._indeterminate = on
        if on and self.isVisible():
            self._timer.start()
        elif not on:
            self._timer.stop()
        self.update()

    def showEvent(self, event) -> None:
        if self._indeterminate:
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def _tick(self) -> None:
        self._phase = (self._phase + 0.02) % 1.0
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = float(self.width()), float(self.height())
        radius = h / 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.BORDER))
        painter.drawRoundedRect(QRectF(0, 0, w, h), radius, radius)
        painter.setBrush(QColor(theme.ACCENT))
        if self._indeterminate:
            seg = w * 0.3
            x = self._phase * (w + seg) - seg
            painter.setClipRect(QRectF(0, 0, w, h))
            painter.drawRoundedRect(QRectF(x, 0, seg, h), radius, radius)
        elif self._value > 0:
            painter.drawRoundedRect(QRectF(0, 0, w * self._value, h), radius, radius)


class _NavButton(QAbstractButton):
    def __init__(self, key: str, icon: str, text: str):
        super().__init__()
        self.key, self._icon, self._text = key, icon, text
        self.setCheckable(True)
        self.setFixedHeight(36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)

    def sizeHint(self) -> QSize:
        return QSize(160, 36)

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        on = self.isChecked()
        if self.underMouse() and not on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.BG_HOVER))
            painter.drawRoundedRect(QRectF(0, 0, w, h), 6, 6)
        color = QColor(theme.ACCENT if on else theme.TEXT_SECONDARY)
        if self.underMouse() and not on:
            color = QColor(theme.TEXT_PRIMARY)
        if on:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(QRectF(0, 9, 2, h - 18), 1, 1)
        paint_icon(painter, self._icon, QRectF(14, (h - 16) / 2, 16, 16), color)
        painter.setPen(color)
        painter.setFont(self.font())
        text = QFontMetrics(self.font()).elidedText(self._text, Qt.TextElideMode.ElideRight, w - 46)
        painter.drawText(QRectF(40, 0, w - 46, h), int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), text)


class SidebarNav(QWidget):
    """Vertical navigation. Selected item = accent icon/text plus a 2px indicator."""

    changed = pyqtSignal(str)

    def __init__(self, parent=None, width: int = 190):
        super().__init__(parent)
        self.setFixedWidth(width)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(8, 12, 8, 12)
        self._layout.setSpacing(2)
        self._layout.addStretch(1)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[str, _NavButton] = {}
        self._group.buttonClicked.connect(self._on_clicked)  # bound method: no self-capturing lambda (see note)

    def _on_clicked(self, button) -> None:
        self.changed.emit(button.key)

    def add_item(self, key: str, icon: str, text: str) -> None:
        btn = _NavButton(key, icon, text)
        self._buttons[key] = btn
        self._group.addButton(btn)
        self._layout.insertWidget(self._layout.count() - 1, btn)
        if len(self._buttons) == 1:
            btn.setChecked(True)

    def set_current(self, key: str, emit: bool = True) -> None:
        self._buttons[key].setChecked(True)
        if emit:
            self.changed.emit(key)

    def current(self) -> str | None:
        btn = self._group.checkedButton()
        return btn.key if btn is not None else None


class EmptyState(QWidget):
    """Centered icon, title, hint and an optional action button."""

    def __init__(self, icon: str, title: str, hint: str = "", parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.setSpacing(8)
        pic = QLabel()
        pic.setPixmap(icon_pixmap(icon, theme.TEXT_TERTIARY, 40))
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        head = QLabel(title)
        head.setObjectName("secondary")
        head.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(pic)
        col.addWidget(head)
        if hint:
            sub = QLabel(hint)
            sub.setObjectName("tertiary")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub.setWordWrap(True)
            col.addWidget(sub)
        self._col = col
        self._button: QPushButton | None = None

    def set_action(self, text: str, callback) -> None:
        if self._button is None:
            self._button = QPushButton()
            self._button.setObjectName("primary")
            self._col.addWidget(self._button, 0, Qt.AlignmentFlag.AlignCenter)
        self._button.setText(text)
        self._button.clicked.connect(callback)


class StatTile(QFrame):
    """Caption plus a large monospace value, for dashboards."""

    def __init__(self, caption: str, value: str = "-", parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(2)
        self._value = QLabel(value)
        self._value.setObjectName("statValue")
        cap = QLabel(caption)
        cap.setObjectName("tertiary")
        col.addWidget(self._value)
        col.addWidget(cap)

    def set_value(self, text: str) -> None:
        self._value.setText(text)


class SparkLine(QWidget):
    """Minimal trend line over the last `capacity` samples. No axes, no labels."""

    def __init__(self, capacity: int = 60, parent=None):
        super().__init__(parent)
        self._capacity = max(2, capacity)
        self._values: deque[float] = deque(maxlen=self._capacity)
        self.setMinimumHeight(32)

    def push(self, value: float) -> None:
        self._values.append(float(value))
        self.update()

    def clear(self) -> None:
        self._values.clear()
        self.update()

    def paintEvent(self, _event) -> None:
        if len(self._values) < 2:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        lo, hi = min(self._values), max(self._values)
        span = (hi - lo) or 1.0
        w, h = self.width() - 2, self.height() - 4
        offset = self._capacity - len(self._values)
        pts = QPolygonF([
            QPointF(1 + (offset + i) * w / (self._capacity - 1), 2 + h - (v - lo) / span * h)
            for i, v in enumerate(self._values)
        ])
        painter.setPen(QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawPolyline(pts)


class SearchField(QLineEdit):
    """Line edit with a leading search icon and a clear action shown only when there is text."""

    def __init__(self, placeholder: str = "Search", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        lead = QAction(make_icon("search", 16), "", self)
        self.addAction(lead, QLineEdit.ActionPosition.LeadingPosition)
        self._clear = QAction(make_icon("close", 14), "Clear", self)
        self._clear.setVisible(False)
        self._clear.triggered.connect(self.clear)
        self.addAction(self._clear, QLineEdit.ActionPosition.TrailingPosition)
        self.textChanged.connect(self._on_text)

    def _on_text(self, text: str) -> None:
        self._clear.setVisible(bool(text))


class PasswordField(QLineEdit):
    """Hidden-by-default secret input with a reveal toggle and input-method hints off."""

    def __init__(self, placeholder: str = "Password", parent=None):
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.setInputMethodHints(
            Qt.InputMethodHint.ImhHiddenText | Qt.InputMethodHint.ImhNoPredictiveText
            | Qt.InputMethodHint.ImhNoAutoUppercase | Qt.InputMethodHint.ImhSensitiveData
        )
        self._show = QAction(make_icon("eye", 16), "Show", self)
        self._show.setCheckable(True)
        self._show.toggled.connect(self._on_toggle)
        self.addAction(self._show, QLineEdit.ActionPosition.TrailingPosition)

    def _on_toggle(self, shown: bool) -> None:
        self.setEchoMode(QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password)
        self._show.setIcon(make_icon("eye_off" if shown else "eye", 16))


class Toast(QFrame):
    """Transient non-blocking message anchored to the bottom of a window. Use instead of
    a modal box for confirmations that need no decision."""

    def __init__(self, window: QWidget, text: str, kind: str):
        super().__init__(window)
        self.setObjectName("toast")
        self.setProperty("kind", kind)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 8, 14, 8)
        label = QLabel(text)
        label.setWordWrap(False)
        col.addWidget(label)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

    @staticmethod
    def show_message(widget: QWidget, text: str, *, kind: str = "info", ms: int = 2500) -> "Toast":
        window = widget.window()
        old = getattr(window, "_toast", None)
        if old is not None and not sip.isdeleted(old):
            old.dismiss()
        toast = Toast(window, text, kind)
        window._toast = toast
        toast.adjustSize()
        toast.move((window.width() - toast.width()) // 2, window.height() - toast.height() - 24)
        toast.show()
        toast.raise_()
        toast._timer.start(ms)
        return toast

    def dismiss(self) -> None:
        if not sip.isdeleted(self):
            self.hide()
            self.deleteLater()


def copy_secret(text: str, clear_after_ms: int = 15000) -> None:
    """Copy to clipboard and clear it later, only if the clipboard still holds this value."""
    board = QGuiApplication.clipboard()
    board.setText(text)

    def _clear() -> None:
        if board.text() == text:
            board.clear()

    QTimer.singleShot(clear_after_ms, _clear)
