"""Task cards and the drag-and-drop list shared by the board and the planner."""
from __future__ import annotations

from datetime import date

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from ..core.models import Task
from ..core.parsing import format_due, format_estimate
from . import theme

ID_ROLE = Qt.ItemDataRole.UserRole
TITLE_ROLE = Qt.ItemDataRole.UserRole + 1
META_ROLE = Qt.ItemDataRole.UserRole + 2
PRIO_ROLE = Qt.ItemDataRole.UserRole + 3
FLAG_ROLE = Qt.ItemDataRole.UserRole + 4  # "overdue" | "done" | ""

PRIORITY_COLORS = {3: theme.DANGER, 2: theme.ACCENT, 1: theme.TEXT_TERTIARY}


def task_meta(task: Task, today: date, *, show_due: bool = True) -> str:
    parts: list[str] = []
    if task.project:
        parts.append(task.project)
    if show_due and task.due:
        parts.append(format_due(task.due, today))
    if task.estimate_min:
        parts.append(format_estimate(task.estimate_min))
    if task.recurrence:
        parts.append(task.recurrence)
    if task.tags:
        parts.append(" ".join(f"#{t}" for t in task.tags[:3]))
    return "  \u00b7  ".join(parts)


class TaskCardDelegate(QStyledItemDelegate):
    def __init__(self, parent=None, *, two_line: bool = False):
        super().__init__(parent)
        self.two_line = two_line  # narrow columns: let the title wrap onto a second line

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        hint = index.data(Qt.ItemDataRole.SizeHintRole)
        if isinstance(hint, QSize) and hint.width() > 0:
            return hint  # fixed-width cards (wrapping strip)
        return QSize(0, 76 if self.two_line else 54)

    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(option.rect).adjusted(1, 1, -1, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hot = selected or bool(option.state & QStyle.StateFlag.State_MouseOver)
        painter.setPen(QPen(QColor(theme.ACCENT if selected else theme.BORDER), 1))
        painter.setBrush(QColor(theme.BG_HOVER if hot else theme.BG_ELEVATED))
        painter.drawRoundedRect(r, theme.RADIUS_SMALL, theme.RADIUS_SMALL)

        prio = int(index.data(PRIO_ROLE) or 0)
        flag = index.data(FLAG_ROLE) or ""
        if prio in PRIORITY_COLORS:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(PRIORITY_COLORS[prio]))
            painter.drawRoundedRect(QRectF(r.left() + 1, r.top() + 9, 3, r.height() - 18), 1.5, 1.5)

        x, w = r.left() + 14, r.width() - 24
        font = QFont(option.font)
        font.setPixelSize(13)
        font.setStrikeOut(flag == "done")
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_TERTIARY if flag == "done" else theme.TEXT_PRIMARY))
        raw_title = index.data(TITLE_ROLE) or ""
        meta_top = 27.0
        if self.two_line:
            painter.setClipRect(QRectF(x, r.top() + 6, w, 36))
            painter.drawText(QRectF(x, r.top() + 7, w, 34),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap), raw_title)
            painter.setClipping(False)
            meta_top = 48.0
        else:
            title = QFontMetrics(font).elidedText(raw_title, Qt.TextElideMode.ElideRight, int(w))
            painter.drawText(QRectF(x, r.top() + 7, w, 18), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), title)

        meta_font = QFont(option.font)
        meta_font.setPixelSize(11)
        painter.setFont(meta_font)
        painter.setPen(QColor(theme.DANGER if flag == "overdue" else theme.TEXT_SECONDARY))
        meta = QFontMetrics(meta_font).elidedText(index.data(META_ROLE) or "", Qt.TextElideMode.ElideRight, int(w))
        painter.drawText(QRectF(x, r.top() + meta_top, w, 16), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), meta)
        painter.restore()


class TaskDropList(QListWidget):
    """A list of task cards. Dropping cards from any TaskDropList emits dropped(ids, target).

    The list never moves items itself: the owner updates the database and reloads,
    so the view can never disagree with storage.
    """

    dropped = pyqtSignal(list, object)

    def __init__(self, target, parent=None, *, show_due: bool = True, two_line: bool = False,
                 item_width: int = 0):
        super().__init__(parent)
        self.target = target
        self._show_due = show_due
        self._item_width = item_width
        self.setItemDelegate(TaskCardDelegate(self, two_line=two_line))
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFrameShape(QListWidget.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setSpacing(2)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

    def set_tasks(self, tasks: list[Task], today: date) -> None:
        self.clear()
        for t in tasks:
            item = QListWidgetItem()
            item.setData(ID_ROLE, t.id)
            item.setData(TITLE_ROLE, t.title)
            item.setToolTip(t.title)
            if self._item_width:
                item.setSizeHint(QSize(self._item_width, 54))
            item.setData(META_ROLE, task_meta(t, today, show_due=self._show_due))
            item.setData(PRIO_ROLE, t.priority)
            item.setData(FLAG_ROLE, "done" if t.done else ("overdue" if t.is_overdue(today) else ""))
            self.addItem(item)

    def current_task_id(self) -> int | None:
        item = self.currentItem()
        return int(item.data(ID_ROLE)) if item else None

    # --- drag and drop -------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if isinstance(event.source(), TaskDropList):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if isinstance(event.source(), TaskDropList):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802
        src = event.source()
        if not isinstance(src, TaskDropList):
            event.ignore()
            return
        ids = [int(it.data(ID_ROLE)) for it in src.selectedItems()]
        event.setDropAction(Qt.DropAction.IgnoreAction)  # source keeps its items; owner reloads
        event.accept()
        if ids:
            self.dropped.emit(ids, self.target)
