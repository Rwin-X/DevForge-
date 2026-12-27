"""Scene items, the drawing tools, rulers and the minimap."""
import math

from PyQt6.QtCore import QLineF, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPainterPathStroker, QPen, QPolygonF
from PyQt6.QtWidgets import QGraphicsItem, QGraphicsScene, QGraphicsView, QMenu, QWidget

from ..core import l2
from ..core.catalog import DEVICE_TYPES, LINK_TYPES
from ..core.models import Endpoint, Shape
from ..core.topology import DOWN, UP, WRONG_CABLE, TopologyError, new_id
from . import dialogs, theme
from .device_art import paint_device
from .document import Document

GRID = 24
RULER = 18
DRAW_TOOLS = ("pen", "line", "arrow", "rect", "ellipse", "text", "note", "zone")
STATUS_COLOR = {UP: theme.SUCCESS, DOWN: theme.DANGER, WRONG_CABLE: theme.WARNING, "blocked": theme.WARNING}


class _Item(QGraphicsItem):
    collection = ""

    def __init__(self):
        super().__init__()
        self.model = None

    def configure(self, layer, movable=True):
        self.setVisible(layer.visible)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not layer.locked)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable,
                     movable and not layer.locked and not self.model.locked)


class DeviceItem(_Item):
    collection = "devices"

    def __init__(self):
        super().__init__()
        self.links: set = set()
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)

    def apply(self, device, layer):
        self.model = device
        self.setPos(device.x, device.y)
        self.setZValue(2 + device.z * 1e-4)
        self.configure(layer)
        self.update()

    def boundingRect(self):
        return QRectF(-70, -32, 140, 78)

    def shape(self):
        path = QPainterPath()
        path.addRect(QRectF(-28, -28, 56, 56))
        return path

    def paint(self, p, option, widget=None):
        selected = self.isSelected()
        if selected:
            p.setPen(QPen(QColor(theme.ACCENT), 1))
            p.setBrush(QColor(theme.BG_HOVER))
            p.drawRoundedRect(QRectF(-28, -28, 56, 56), 8, 8)
        paint_device(p, self.model.kind, QRectF(-22, -22, 44, 44), theme.ACCENT if selected else theme.TEXT_PRIMARY)
        if p.worldTransform().m11() < 0.4:
            return
        name = self.model.name + (" (locked)" if self.model.locked else "")
        width = min(138, p.fontMetrics().horizontalAdvance(name) + 8)
        area = QRectF(-width / 2, 27, width, 16)
        p.fillRect(area, QColor(theme.BG_SUNKEN))
        p.setPen(QColor(theme.TEXT_SECONDARY))
        p.drawText(area, Qt.AlignmentFlag.AlignCenter, name)

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged:
            for link in self.links:
                link.refresh()
        return super().itemChange(change, value)


class LinkItem(_Item):
    collection = "links"

    def __init__(self, a: DeviceItem, b: DeviceItem):
        super().__init__()
        self.a, self.b = a, b
        self.status = (UP, UP)
        a.links.add(self)
        b.links.add(self)

    def apply(self, link, layer):
        self.model = link
        self.setVisible(layer.visible)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, not layer.locked)

    def line(self) -> QLineF:
        return QLineF(self.a.pos(), self.b.pos())

    def refresh(self):
        self.prepareGeometryChange()
        self.update()

    def boundingRect(self):
        line = self.line()
        return QRectF(line.p1(), line.p2()).normalized().adjusted(-60, -24, 60, 24)

    def shape(self):
        path = QPainterPath(self.line().p1())
        path.lineTo(self.line().p2())
        stroker = QPainterPathStroker()
        stroker.setWidth(12)
        return stroker.createStroke(path)

    def paint(self, p, option, widget=None):
        line, kind = self.line(), self.model.kind
        pen = QPen(QColor(theme.ACCENT if self.isSelected() else theme.TEXT_TERTIARY), 2)
        styles = {"wireless": Qt.PenStyle.DotLine, "crossover": Qt.PenStyle.DashLine,
                  "serial": Qt.PenStyle.DashDotLine}
        pen.setStyle(styles.get(kind, Qt.PenStyle.SolidLine))
        if kind == "fiber":
            pen.setWidthF(3.5)
        p.setPen(pen)
        p.drawLine(line)
        if line.length() < 90 or p.worldTransform().m11() < 0.6:
            return
        offset = min(62 / line.length(), 0.36)
        font = p.font()
        font.setPointSizeF(7.5)
        p.setFont(font)
        for t, port, status in ((offset, self.model.a.port, self.status[0]),
                                (1 - offset, self.model.b.port, self.status[1])):
            point = line.pointAt(t)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(STATUS_COLOR[status]))
            p.drawEllipse(point, 4, 4)
            p.setPen(QColor(theme.TEXT_SECONDARY))
            p.drawText(point + QPointF(6, -5), port)


class ShapeItem(_Item):
    collection = "shapes"

    def apply(self, shape, layer):
        self.prepareGeometryChange()
        self.model = shape
        self.setPos(0, 0)
        base = -10 if shape.kind == "zone" else 5
        self.setZValue(base + shape.z * 1e-4)
        self.configure(layer)
        self.update()

    def rect(self) -> QRectF:
        pts = self.model.points
        if self.model.kind in ("text", "note"):
            lines = self.model.text.split("\\n")
            width = max(120, 8 * max(map(len, lines)) + 20)
            return QRectF(pts[0][0], pts[0][1], min(width, 360), 20 * len(lines) + 16)
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))

    def path(self) -> QPainterPath:
        kind, pts = self.model.kind, [QPointF(*p) for p in self.model.points]
        path = QPainterPath()
        if kind == "ellipse":
            path.addEllipse(self.rect())
        elif kind in ("rect", "zone", "note", "text"):
            path.addRect(self.rect())
        else:
            path.moveTo(pts[0])
            for point in pts[1:]:
                path.lineTo(point)
        return path

    def boundingRect(self):
        return self.rect().adjusted(-24, -24, 24, 24)

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(self.model.width + 8)
        hit = stroker.createStroke(self.path())
        if self.model.kind in ("text", "note") or (self.model.fill and self.model.kind in ("rect", "ellipse")):
            hit.addPath(self.path())
        if self.model.kind == "zone":
            hit.addRect(QRectF(self.rect().topLeft(), self.rect().topLeft() + QPointF(120, 22)))
        hit.setFillRule(Qt.FillRule.WindingFill)
        return hit

    def paint(self, p, option, widget=None):
        m = self.model
        color = QColor(theme.ZONE_COLORS.get(m.zone, theme.TEXT_SECONDARY) if m.kind == "zone"
                       else theme.DRAW_COLORS.get(m.color, theme.TEXT_PRIMARY))
        pen = QPen(color, m.width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if m.fill in theme.DRAW_COLORS and m.kind in ("rect", "ellipse"):
            fill = QColor(theme.DRAW_COLORS[m.fill])
            fill.setAlpha(50)
            p.setBrush(fill)
        rect = self.rect()
        if m.kind == "zone":
            fill = QColor(color)
            fill.setAlpha(24)
            p.setBrush(fill)
            p.setPen(QPen(color, 1.5, Qt.PenStyle.DashLine))
            p.drawRoundedRect(rect, 10, 10)
            p.setPen(color)
            p.drawText(rect.adjusted(10, 4, 0, 0), Qt.AlignmentFlag.AlignLeft, f"{m.zone}  {m.text}".strip())
        elif m.kind in ("text", "note"):
            if m.kind == "note":
                p.fillRect(rect, QColor(theme.NOTE_BG))
            p.setPen(color)
            p.drawText(rect.adjusted(8, 6, -8, -6), Qt.TextFlag.TextWordWrap, m.text)
        elif m.kind == "pen" and len(m.points) == 1:
            p.drawPoint(QPointF(*m.points[0]))
        else:
            p.drawPath(self.path())
        if m.kind == "arrow":
            (x1, y1), (x2, y2) = m.points[0], m.points[-1]
            angle = math.atan2(y2 - y1, x2 - x1)
            size = 8 + m.width * 2
            p.setBrush(color)
            p.drawPolygon(QPolygonF([QPointF(x2, y2), *(QPointF(x2 - size * math.cos(angle + d),
                                                                y2 - size * math.sin(angle + d))
                                                         for d in (0.45, -0.45))]))
        if self.isSelected():
            p.setPen(QPen(QColor(theme.ACCENT), 0, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect.adjusted(-4, -4, 4, 4))


class CanvasScene(QGraphicsScene):
    def __init__(self, document: Document, parent=None):
        super().__init__(parent)
        self.document = document
        self.items_by_id: dict[str, _Item] = {}
        self._expanding = False
        self.setSceneRect(-6000, -4500, 12000, 9000)
        document.changed.connect(self.sync)
        self.selectionChanged.connect(self._expand_groups)

    def sync(self):
        t = self.document.topology
        for key, item in list(self.items_by_id.items()):
            if key not in getattr(t, item.collection):
                if isinstance(item, LinkItem):
                    item.a.links.discard(item)
                    item.b.links.discard(item)
                del self.items_by_id[key]
                self.removeItem(item)
        for collection, cls in (("devices", DeviceItem), ("shapes", ShapeItem)):
            for key, model in getattr(t, collection).items():
                item = self.items_by_id.get(key)
                if item is None:
                    item = self.items_by_id[key] = cls()
                    self.addItem(item)
                layer = t.layers["network" if collection == "devices" else model.layer]
                if item.model is not model or item.isVisible() != layer.visible or \
                        bool(item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable) == layer.locked:
                    item.apply(model, layer)
        blocked = l2.spanning_tree(t)[0]
        for key, link in t.links.items():
            item = self.items_by_id.get(key)
            if item is not None and (item.a is not self.items_by_id[link.a.device_id]
                                     or item.b is not self.items_by_id[link.b.device_id]):
                item.a.links.discard(item)  # same id, different devices (another project was loaded)
                item.b.links.discard(item)
                self.removeItem(item)
                item = None
            if item is None:
                item = self.items_by_id[key] = LinkItem(self.items_by_id[link.a.device_id],
                                                        self.items_by_id[link.b.device_id])
                item.model = link
                self.addItem(item)
            item.apply(link, t.layers["network"])
            state = t.link_status(key)
            item.status = tuple("blocked" if (e.device_id, e.port) in blocked else state for e in (link.a, link.b))
            item.setToolTip(f"{LINK_TYPES[link.kind].label}\\n{link.bandwidth_mbps:g} Mbps, {link.delay_ms:g} ms, "
                            f"{link.length_m:g} m\\nStatus: {state.replace('_', ' ')}"
                            + ("\\nSTP is blocking one end" if "blocked" in item.status else ""))
            item.refresh()

    def _expand_groups(self):
        if self._expanding:
            return
        groups = {i.model.group for i in self.selectedItems() if getattr(i.model, "group", "")}
        if not groups:
            return
        self._expanding = True
        for item in self.items_by_id.values():
            if getattr(item.model, "group", "") in groups:
                item.setSelected(True)
        self._expanding = False

    def selected(self, collection: str) -> list[str]:
        return [i.model.id for i in self.selectedItems() if i.collection == collection]

    def select(self, ids) -> None:
        self.clearSelection()
        for key in ids:
            if key in self.items_by_id:
                self.items_by_id[key].setSelected(True)


class Minimap(QWidget):
    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.setFixedSize(168, 112)
        self._area = QRectF()

    def _transform(self):
        scale = min(self.width() / self._area.width(), self.height() / self._area.height())
        dx = (self.width() - self._area.width() * scale) / 2 - self._area.left() * scale
        dy = (self.height() - self._area.height() * scale) / 2 - self._area.top() * scale
        return scale, dx, dy

    def paintEvent(self, event):
        t = self.view.document.topology
        visible = self.view.mapToScene(self.view.viewport().rect()).boundingRect()
        points = [QPointF(d.x, d.y) for d in t.devices.values()]
        points += [QPointF(*p) for s in t.shapes.values() for p in s.points]
        area = QRectF(visible)
        for point in points:
            area = area.united(QRectF(point.x() - 30, point.y() - 30, 60, 60))
        self._area = area
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.BG_ELEVATED))
        p.setPen(QColor(theme.BORDER))
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        scale, dx, dy = self._transform()
        to = lambda x, y: QPointF(x * scale + dx, y * scale + dy)
        p.setPen(QPen(QColor(theme.TEXT_TERTIARY), 1))
        for link in t.links.values():
            a, b = t.devices[link.a.device_id], t.devices[link.b.device_id]
            p.drawLine(to(a.x, a.y), to(b.x, b.y))
        p.setPen(QPen(QColor(theme.TEXT_PRIMARY), 3))
        for d in t.devices.values():
            p.drawPoint(to(d.x, d.y))
        p.setPen(QPen(QColor(theme.ACCENT), 1))
        p.drawRect(QRectF(to(visible.left(), visible.top()), to(visible.right(), visible.bottom())))

    def mousePressEvent(self, event):
        if not self._area.isEmpty():
            scale, dx, dy = self._transform()
            self.view.centerOn((event.position().x() - dx) / scale, (event.position().y() - dy) / scale)
            self.update()

    mouseMoveEvent = mousePressEvent


class CanvasView(QGraphicsView):
    message = pyqtSignal(str)
    tool_changed = pyqtSignal(str)

    def __init__(self, document: Document, parent=None):
        self.canvas = CanvasScene(document)
        super().__init__(self.canvas, parent)
        self.canvas.setParent(self)
        self.document = document
        self.tool, self.stamp_kind, self.cable_kind = "select", None, None
        self.style_color, self.style_fill, self.style_width, self.style_zone = "white", "", 2.0, "LAN"
        self.snap, self.show_grid, self.show_rulers = True, True, True
        self.pending: Endpoint | None = None
        self.packet: QPointF | None = None
        self._draft: ShapeItem | None = None
        self._erased: set | None = None
        self._pan_from = None
        self._cursor = QPointF()
        self.choose_port = self._port_menu  # replaceable in tests
        self.ask_text = lambda title: dialogs.prompt(self, title, "Text")
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setMouseTracking(True)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.centerOn(0, 0)
        self.minimap = Minimap(self)
        document.changed.connect(self._document_changed)
        for bar in (self.horizontalScrollBar(), self.verticalScrollBar()):
            bar.valueChanged.connect(lambda _: self.minimap.update())

    def set_tool(self, tool: str, kind: str | None = None):
        self._cancel_draft()
        self.tool = tool
        self.stamp_kind = kind if tool == "stamp" else None
        self.cable_kind = kind if tool == "cable" else None
        self.pending = None
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag if tool == "select"
                         else QGraphicsView.DragMode.NoDrag)
        cursor = {"pan": Qt.CursorShape.OpenHandCursor, "select": Qt.CursorShape.ArrowCursor}
        self.viewport().setCursor(cursor.get(tool, Qt.CursorShape.CrossCursor))
        self.tool_changed.emit(tool if kind is None else f"{tool}:{kind}")
        self.viewport().update()

    def snapped(self, point: QPointF) -> tuple[float, float]:
        if not self.snap:
            return point.x(), point.y()
        return round(point.x() / GRID) * GRID, round(point.y() / GRID) * GRID

    def device_at(self, pos) -> DeviceItem | None:
        return next((i for i in self.items(pos) if isinstance(i, DeviceItem) and i.isVisible()), None)

    def zoom(self, factor: float):
        current = self.transform().m11()
        factor = max(0.15, min(4.0, current * factor)) / current
        self.scale(factor, factor)
        self.minimap.update()

    def fit(self):
        """Show the whole drawing without zooming past 100 percent."""
        area = self.canvas.itemsBoundingRect()
        if not self.canvas.items_by_id:
            return
        area.adjust(-24, -24, 24, 24)
        size = self.viewport().size()
        scale = max(0.15, min(1.0, size.width() / area.width(), size.height() / area.height()))
        self.resetTransform()
        self.scale(scale, scale)
        self.centerOn(area.center())
        self.minimap.update()

    def highlight(self, ids):
        self.canvas.select(ids)
        chosen = self.canvas.selectedItems()
        if chosen:
            self.centerOn(chosen[0].sceneBoundingRect().center())

    # cabling
    def _port_menu(self, device_id: str, media: str | None) -> str | None:
        ports = self.document.topology.free_ports(device_id, media)
        if not ports:
            self.message.emit("No free port of the required type on this device.")
            return None
        menu = QMenu(self)
        for port in ports:
            menu.addAction(port)
        action = menu.exec(self.cursor().pos())
        return action.text() if action else None

    def connect_device(self, device_id: str):
        topology = self.document.topology
        media = LINK_TYPES[self.cable_kind].media if self.cable_kind else None
        first = self.pending
        if first and first.device_id != device_id:
            media = DEVICE_TYPES[topology.devices[first.device_id].kind].port(first.port).media
        elif first:
            self.message.emit("Pick a different device for the other end.")
            return
        port = self.choose_port(device_id, media)
        if port is None:
            return
        if first is None:
            self.pending = Endpoint(device_id, port)
            return
        try:
            self.document.add_link(first, Endpoint(device_id, port), self.cable_kind)
        except TopologyError as error:
            self.message.emit(str(error))
        self.pending = None
        self.viewport().update()

    def _document_changed(self):
        if self.pending and (self.pending.device_id not in self.document.topology.devices
                             or self.document.topology.link_at(self.pending.device_id, self.pending.port)):
            self.pending = None
        self.minimap.update()

    # drawing
    def _start_draft(self, point: QPointF):
        kind = self.tool
        layer = self.document.topology.layers["zones" if kind == "zone" else "annotations"]
        if layer.locked or not layer.visible:
            self.message.emit("That layer is hidden or locked.")
            return
        xy = list(self.snapped(point)) if kind != "pen" else [point.x(), point.y()]
        top = max((s.z for s in self.document.topology.shapes.values()), default=0) + 1
        shape = Shape(new_id(), kind, [xy] if kind in ("pen", "text", "note") else [xy, list(xy)],
                      self.style_color, self.style_fill, self.style_width, zone=self.style_zone, z=top)
        if kind in ("text", "note"):
            text = self.ask_text("Sticky note" if kind == "note" else "Text")
            if text and text.strip():
                shape.text = text.strip()[:500]
                self.document.add_shape(shape)
            return
        self._draft = ShapeItem()
        self._draft.apply(shape, layer)
        self.canvas.addItem(self._draft)

    def _update_draft(self, point: QPointF):
        shape = self._draft.model
        self._draft.prepareGeometryChange()
        if shape.kind == "pen":
            if QLineF(QPointF(*shape.points[-1]), point).length() >= 2 and len(shape.points) < 5000:
                shape.points.append([point.x(), point.y()])
        else:
            shape.points[1] = list(self.snapped(point))
        self._draft.update()

    def _finish_draft(self):
        shape = self._draft.model
        self._cancel_draft()
        if shape.kind == "pen" or shape.points[0] != shape.points[1]:
            self.document.add_shape(shape)

    def _cancel_draft(self):
        if self._draft is not None:
            self.canvas.removeItem(self._draft)
            self._draft = None

    def _erase(self, pos):
        for item in self.items(pos):
            if isinstance(item, ShapeItem) and item.isVisible() and not item.model.locked \
                    and item.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable:
                item.setVisible(False)
                self._erased.add(item.model.id)

    # events
    def mousePressEvent(self, event):
        button, pos = event.button(), event.position().toPoint()
        left = button == Qt.MouseButton.LeftButton
        if button == Qt.MouseButton.MiddleButton or (left and self.tool == "pan"):
            self._pan_from = event.position()
        elif left and self.tool == "stamp":
            if self.document.topology.layers["network"].locked:
                self.message.emit("The network layer is locked.")
            else:
                self.document.add_device(self.stamp_kind, *self.snapped(self.mapToScene(pos)))
        elif left and self.tool == "cable":
            item = self.device_at(pos)
            if item:
                self.connect_device(item.model.id)
        elif left and self.tool in DRAW_TOOLS:
            self._start_draft(self.mapToScene(pos))
        elif left and self.tool == "eraser":
            self._erased = set()
            self._erase(pos)
        elif self.tool == "select":
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        self._cursor = self.mapToScene(pos)
        if self._pan_from is not None:
            delta = event.position() - self._pan_from
            self._pan_from = event.position()
            for bar, d in ((self.horizontalScrollBar(), delta.x()), (self.verticalScrollBar(), delta.y())):
                bar.setValue(bar.value() - round(d))
            return
        if self._draft is not None:
            self._update_draft(self._cursor)
        elif self._erased is not None:
            self._erase(pos)
        else:
            if self.pending:
                self.viewport().update()
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._pan_from is not None:
            self._pan_from = None
            return
        if self._draft is not None:
            self._finish_draft()
        elif self._erased is not None:
            erased, self._erased = self._erased, None
            self.document.remove(shape_ids=erased)
        else:
            super().mouseReleaseEvent(event)
            if self.tool == "select" and event.button() == Qt.MouseButton.LeftButton:
                self.commit_moves()

    def commit_moves(self):
        moves, anchor = {}, None
        for key, item in self.canvas.items_by_id.items():
            if isinstance(item, DeviceItem):
                delta = item.pos() - QPointF(item.model.x, item.model.y)
                if not delta.isNull():
                    x, y = self.snapped(item.pos())
                    moves[("devices", key)] = (x - item.model.x, y - item.model.y)
                    item.setPos(item.model.x, item.model.y)
            elif isinstance(item, ShapeItem) and not item.pos().isNull():
                anchor = anchor or self.snapped(item.pos())
                moves[("shapes", key)] = anchor
                item.setPos(0, 0)
        self.document.move(moves)

    def mouseDoubleClickEvent(self, event):
        self.mousePressEvent(event)

    def wheelEvent(self, event):
        self.zoom(1.0015 ** event.angleDelta().y())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.minimap.move(self.width() - self.minimap.width() - 10, self.height() - self.minimap.height() - 10)

    def drawBackground(self, painter, rect):
        painter.fillRect(rect, QColor(theme.BG_SUNKEN))
        if not self.show_grid or self.transform().m11() < 0.5:
            return
        painter.setPen(QPen(QColor(theme.GRID), 0))
        x = int(rect.left() // GRID) * GRID
        while x <= rect.right():
            painter.drawLine(QLineF(x, rect.top(), x, rect.bottom()))
            x += GRID
        y = int(rect.top() // GRID) * GRID
        while y <= rect.bottom():
            painter.drawLine(QLineF(rect.left(), y, rect.right(), y))
            y += GRID

    def drawForeground(self, painter, rect):
        if self.pending:
            painter.setPen(QPen(QColor(theme.ACCENT), 1.5, Qt.PenStyle.DashLine))
            painter.drawLine(self.canvas.items_by_id[self.pending.device_id].pos(), self._cursor)
        if self.packet is not None:
            painter.setPen(QPen(QColor(theme.BG_SUNKEN), 2))
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawEllipse(self.packet, 8, 8)
        if self.show_rulers:
            self._draw_rulers(painter)

    def _draw_rulers(self, p):
        p.save()
        p.resetTransform()
        width, height = self.viewport().width(), self.viewport().height()
        p.fillRect(0, 0, width, RULER, QColor(theme.BG_ELEVATED))
        p.fillRect(0, 0, RULER, height, QColor(theme.BG_ELEVATED))
        font = p.font()
        font.setPointSizeF(6.5)
        p.setFont(font)
        p.setPen(QColor(theme.TEXT_TERTIARY))
        step = GRID * 4
        while step * self.transform().m11() < 48:
            step *= 2
        start = self.mapToScene(0, 0)
        value = int(start.x() // step) * step
        while (x := self.mapFromScene(QPointF(value, 0)).x()) <= width:
            if x > RULER:
                p.drawLine(x, RULER - 6, x, RULER)
                p.drawText(x + 3, RULER - 7, str(value))
            value += step
        value = int(start.y() // step) * step
        while (y := self.mapFromScene(QPointF(0, value)).y()) <= height:
            if y > RULER:
                p.drawLine(RULER - 6, y, RULER, y)
                p.save()
                p.translate(RULER - 8, y + 3)
                p.rotate(90)
                p.drawText(0, 0, str(value))
                p.restore()
            value += step
        p.restore()
