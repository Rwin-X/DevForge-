"""Main window: sidebar, pages, drop-anywhere overlay."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QStackedWidget, QWidget

from . import dialogs, theme
from .frameless import FramelessWindow
from .icons import icon_pixmap, paint_icon
from .model import AppModel
from .settings import Settings
from .views.activity_view import ActivityView
from .views.files_view import FilesView
from .views.hub_view import HubView
from .views.settings_view import SettingsView
from .widgets import SidebarNav, Toast


class DropOverlay(QWidget):
    """Shown while files are dragged over the window."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        veil = QColor(theme.BG_BASE)
        veil.setAlpha(225)
        p.fillRect(self.rect(), veil)
        frame = QRectF(self.rect()).adjusted(18, 18, -18, -18)
        pen = QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(frame, theme.RADIUS, theme.RADIUS)
        paint_icon(p, "upload", QRectF(frame.center().x() - 16, frame.center().y() - 40, 32, 32), theme.ACCENT)
        p.setPen(QColor(theme.TEXT_PRIMARY))
        p.drawText(QRectF(frame.left(), frame.center().y(), frame.width(), 32),
                   Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, "Drop files to share them")


class MainWindow(FramelessWindow):
    def __init__(self, model: AppModel, settings: Settings):
        super().__init__("Hub")
        self.model = model
        self.settings = settings
        self.setMinimumSize(900, 620)
        self.resize(1020, 700)
        self.setAcceptDrops(True)

        mark = QLabel()
        mark.setPixmap(icon_pixmap("upload", theme.ACCENT, 16))
        self.title_bar.left.addWidget(mark)

        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.nav = SidebarNav()
        self.nav.add_item("hub", "upload", "Hub")
        self.nav.add_item("files", "folder", "Files")
        self.nav.add_item("activity", "refresh", "Activity")
        self.nav.add_item("settings", "settings", "Settings")
        row.addWidget(self.nav)

        self.stack = QStackedWidget()
        self.pages = {
            "hub": HubView(model),
            "files": FilesView(model),
            "activity": ActivityView(model),
            "settings": SettingsView(model),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        row.addWidget(self.stack, 1)
        self.set_content(content)

        self.overlay = DropOverlay(content)
        self._content = content
        self.nav.changed.connect(self._show_page)
        self.nav.set_current("hub")

        model.message.connect(self._show_message)
        if settings.get("autostart", False, bool):
            model.start()

    # ------------------------------------------------------------ navigation
    def _show_page(self, key: str) -> None:
        self.stack.setCurrentWidget(self.pages[key])

    def _show_message(self, text: str, kind: str) -> None:   # not `_toast`: Toast keeps its own state there
        Toast.show_message(self, text, kind=kind)

    # ------------------------------------------------------------ drag and drop
    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            self.overlay.setGeometry(self._content.rect())
            self.overlay.raise_()
            self.overlay.show()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self.overlay.hide()

    def dropEvent(self, event) -> None:
        self.overlay.hide()
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.nav.set_current("files")
            self.model.import_paths(paths)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.overlay.isVisible():
            self.overlay.setGeometry(self._content.rect())

    # ------------------------------------------------------------ lifecycle
    def closeEvent(self, event) -> None:
        if self.model.activity.stats().active > 0:
            if not dialogs.confirm(self, "Quit Hub", "Transfers are still running. Quit and cancel them?",
                                   ok="Quit", danger=True):
                event.ignore()
                return
        self.settings.save_geometry(self)
        self.model.shutdown()
        super().closeEvent(event)
