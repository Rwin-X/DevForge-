"""Frameless window shell: custom title bar, system move/resize, resize grips.

Uses QWindow.startSystemMove/startSystemResize (native snapping, works on Wayland),
with a manual geometry fallback for platforms where the call returns False.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent,t Q QPoint, QRect, Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMainWindow, QVBoxLayout, QWidget

from . import theme
from .icons import IconButton


def repolish(widget: QWidget) -> None:
    """Re-evaluate stylesheet rules after changing a dynamic property."""
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class TitleBar(QWidget):
    """Slim title bar. `left` is an empty layout for an app icon or menu button."""

    def __init__(self, window: QWidget, title: str = "", controls=("minimize", "maximize", "close")):
        super().__init__()
        self._window = window
        self._drag_offset: QPoint | None = None
        self._max_btn: IconButton | None = None
        self.setObjectName("titleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)  # plain QWidget subclasses do not paint QSS otherwise
        self.setFixedHeight(theme.TITLE_BAR_HEIGHT)

        row = QHBoxLayout(self)
        row.setContentsMargins(12, 0, 6, 0)
        row.setSpacing(2)
        self.left = QHBoxLayout()
        self.left.setSpacing(8)
        row.addLayout(self.left)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("titleLabel")
        self.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        row.addWidget(self.title_label)
        row.addStretch(1)

        if "minimize" in controls:
            btn = IconButton("minimize", size=28, icon_size=16, tooltip="Minimize")
            btn.clicked.connect(window.showMinimized)
            row.addWidget(btn)
        if "maximize" in controls:
            self._max_btn = IconButton("maximize", size=28, icon_size=16, tooltip="Maximize")
            self._max_btn.clicked.connect(self.toggle_maximize)
            row.addWidget(self._max_btn)
        if "close" in controls:
            btn = IconButton("close", size=28, icon_size=16, tooltip="Close", danger=True)
            btn.clicked.connect(window.close)
            row.addWidget(btn)

    def toggle_maximize(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def sync_state(self, maximized: bool) -> None:
        if self._max_btn is not None:
            self._max_btn.set_icon_name("restore" if maximized else "maximize")
            self._max_btn.setToolTip("Restore" if maximized else "Maximize")

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._window.isMaximized():
            handle = self._window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_offset = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_offset)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._max_btn is not None:
            self.toggle_maximize()


_L, _R, _T, _B = Qt.Edge.LeftEdge, Qt.Edge.RightEdge, Qt.Edge.TopEdge, Qt.Edge.BottomEdge
_GRIPS = (
    (_L, Qt.CursorShape.SizeHorCursor), (_R, Qt.CursorShape.SizeHorCursor),
    (_T, Qt.CursorShape.SizeVerCursor), (_B, Qt.CursorShape.SizeVerCursor),
    (_T | _L, Qt.CursorShape.SizeFDiagCursor), (_B | _R, Qt.CursorShape.SizeFDiagCursor),
    (_T | _R, Qt.CursorShape.SizeBDiagCursor), (_B | _L, Qt.CursorShape.SizeBDiagCursor),
)


class _EdgeGrip(QWidget):
    """Invisible strip on a window edge or corner that starts a native (or manual) resize."""

    def __init__(self, edges, cursor, window: QWidget):
        super().__init__(window)
        self.edges = edges
        self._window = window
        self._origin: QPoint | None = None
        self._start: QRect | None = None
        self.setCursor(cursor)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        handle = self._window.windowHandle()
        if handle is not None and handle.startSystemResize(self.edges):
            return
        self._origin = event.globalPosition().toPoint()
        self._start = self._window.geometry()

    def mouseMoveEvent(self, event) -> None:
        if self._origin is None or self._start is None:
            return
        delta = event.globalPosition().toPoint() - self._origin
        geo = QRect(self._start)
        min_w, min_h = self._window.minimumWidth(), self._window.minimumHeight()
        if self.edges & _L:
            geo.setLeft(min(geo.left() + delta.x(), geo.right() - min_w + 1))
        if self.edges & _R:
            geo.setRight(max(geo.right() + delta.x(), geo.left() + min_w - 1))
        if self.edges & _T:
            geo.setTop(min(geo.top() + delta.y(), geo.bottom() - min_h + 1))
        if self.edges & _B:
            geo.setBottom(max(geo.bottom() + delta.y(), geo.top() + min_h - 1))
        self._window.setGeometry(geo)

    def mouseReleaseEvent(self, event) -> None:
        self._origin = None


class FramelessWindow(QMainWindow):
    """Frameless main window. Put content in `body_layout` (or call set_content)."""

    GRIP = 6  # edge thickness in px
    CORNER = 12  # corner square in px

    def __init__(self, title: str = "", *, resizable: bool = True, parent=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowTitle(title)

        self._frame = QFrame()
        self._frame.setObjectName("windowFrame")
        outer = QVBoxLayout(self._frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.title_bar = TitleBar(self, title)
        outer.addWidget(self.title_bar)
        self.body = QWidget()
        outer.addWidget(self.body, 1)
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(0)
        self.setCentralWidget(self._frame)

        self.windowTitleChanged.connect(self.title_bar.title_label.setText)
        self._grips = [_EdgeGrip(e, c, self) for e, c in _GRIPS] if resizable else []
        self.resize(960, 600)

    def set_content(self, widget: QWidget) -> None:
        self.body_layout.addWidget(widget)

    def toggle_maximize(self) -> None:
        self.title_bar.toggle_maximize()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_grips()

    def changeEvent(self, event) -> None:
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_state()
        super().changeEvent(event)

    def _sync_state(self) -> None:
        full = self.isMaximized() or self.isFullScreen()
        self.title_bar.sync_state(self.isMaximized())
        self._frame.setProperty("maximized", full)
        repolish(self._frame)
        for grip in self._grips:
            grip.setVisible(not full)

    def _place_grips(self) -> None:
        if not self._grips:
            return
        w, h, g, c = self.width(), self.height(), self.GRIP, self.CORNER
        rects = (
            QRect(0, c, g, h - 2 * c), QRect(w - g, c, g, h - 2 * c),
            QRect(c, 0, w - 2 * c, g), QRect(c, h - g, w - 2 * c, g),
            QRect(0, 0, c, c), QRect(w - c, h - c, c, c),
            QRect(w - c, 0, c, c), QRect(0, h - c, c, c),
        )
        for grip, rect in zip(self._grips, rects):
            grip.setGeometry(rect)
            grip.raise_()
