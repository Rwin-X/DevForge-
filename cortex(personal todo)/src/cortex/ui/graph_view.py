"""Knowledge graph: every note is a node, every [[link]] an edge."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from ..core.graph_layout import Positions, layout
from . import theme
from .context import Context
from .widgets import EmptyState, ProgressLine
from .workers import run_process, run_task

PROCESS_THRESHOLD = 300


class GraphCanvas(QWidget):
    node_clicked = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.titles: dict[int, str] = {}
        self.edges: list[tuple[int, int]] = []
        self.pos: Positions = {}
        self.neigh: dict[int, set[int]] = {}
        self.current: int | None = None
        self.hover: int | None = None
        self.scale = 40.0
        self.offset = QPointF(0, 0)
        self._auto_fit = True
        self._drag_node: int | None = None
        self._panning = False
        self._last = QPointF()
        self._press = QPointF()
        self._moved = False

    # --- data -----------------------------------------------------------------
    def set_graph(self, titles: dict[int, str], edges: list[tuple[int, int]], pos: Positions) -> None:
        self.titles, self.edges, self.pos = titles, edges, pos
        self.neigh = {n: set() for n in titles}
        for a, b in edges:
            if a in self.neigh and b in self.neigh:
                self.neigh[a].add(b)
                self.neigh[b].add(a)
        if self._auto_fit:
            self.fit()
        self.update()

    def fit(self) -> None:
        self._auto_fit = True
        if not self.pos or self.width() < 10:
            return
        xs = [p[0] for p in self.pos.values()]
        ys = [p[1] for p in self.pos.values()]
        w = max(max(xs) - min(xs), 1.0)
        h = max(max(ys) - min(ys), 1.0)
        margin = 70
        self.scale = max(8.0, min((self.width() - 2 * margin) / w, (self.height() - 2 * margin) / h, 120.0))
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        self.offset = QPointF(self.width() / 2 - cx * self.scale, self.height() / 2 - cy * self.scale)
        self.update()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._auto_fit:
            self.fit()

    # --- geometry ------------------------------------------------------------------
    def _to_screen(self, p: tuple[float, float]) -> QPointF:
        return QPointF(p[0] * self.scale + self.offset.x(), p[1] * self.scale + self.offset.y())

    def _radius(self, nid: int) -> float:
        return 4.5 + 1.8 * math.sqrt(len(self.neigh.get(nid, ())))

    def _node_at(self, pt: QPointF) -> int | None:
        best, best_d = None, 1e9
        for nid, p in self.pos.items():
            s = self._to_screen(p)
            d = math.hypot(s.x() - pt.x(), s.y() - pt.y())
            if d <= self._radius(nid) + 5 and d < best_d:
                best, best_d = nid, d
        return best

    # --- painting -----------------------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        focus = self.hover if self.hover is not None else self.current
        near = self.neigh.get(focus, set()) if focus is not None else set()
        dim = QColor(theme.TEXT_TERTIARY)
        dim.setAlpha(110)
        for a, b in self.edges:
            if a not in self.pos or b not in self.pos:
                continue
            lit = focus is not None and (a == focus or b == focus)
            p.setPen(QPen(QColor(theme.ACCENT) if lit else dim, 1.6 if lit else 1.0))
            p.drawLine(self._to_screen(self.pos[a]), self._to_screen(self.pos[b]))
        font = QFont(self.font())
        font.setPixelSize(11)
        p.setFont(font)
        show_all = len(self.pos) <= 60 or self.scale > 60
        for nid, pt in self.pos.items():
            s = self._to_screen(pt)
            r = self._radius(nid)
            lit = nid == focus or nid in near or nid == self.current
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT if lit else theme.TEXT_SECONDARY))
            p.drawEllipse(s, r, r)
            if lit or show_all:
                p.setPen(QColor(theme.TEXT_PRIMARY if lit else theme.TEXT_SECONDARY))
                p.drawText(QPointF(s.x() + r + 5, s.y() + 4), self.titles.get(nid, ""))
        p.end()

    # --- interaction ----------------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pt = event.position()
        self._press = self._last = pt
        self._moved = False
        self._drag_node = self._node_at(pt)
        self._panning = self._drag_node is None

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        pt = event.position()
        if event.buttons() & Qt.MouseButton.LeftButton:
            if math.hypot(pt.x() - self._press.x(), pt.y() - self._press.y()) > 4:
                self._moved = True
            if self._drag_node is not None and self._moved:
                self.pos[self._drag_node] = ((pt.x() - self.offset.x()) / self.scale,
                                             (pt.y() - self.offset.y()) / self.scale)
            elif self._panning:
                self.offset += pt - self._last
                self._auto_fit = False
            self._last = pt
            self.update()
            return
        hit = self._node_at(pt)
        if hit != self.hover:
            self.hover = hit
            self.setCursor(Qt.CursorShape.PointingHandCursor if hit is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_node is not None and not self._moved:
            self.node_clicked.emit(self._drag_node)
        self._drag_node = None
        self._panning = False

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.hover = None
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        factor = 1.15 ** (event.angleDelta().y() / 120)
        new_scale = max(8.0, min(300.0, self.scale * factor))
        pt = event.position()
        wx, wy = (pt.x() - self.offset.x()) / self.scale, (pt.y() - self.offset.y()) / self.scale
        self.scale = new_scale
        self.offset = QPointF(pt.x() - wx * new_scale, pt.y() - wy * new_scale)
        self._auto_fit = False
        self.update()


class GraphView(QWidget):
    def __init__(self, ctx: Context, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self._signature: tuple | None = None
        self._pos: Positions = {}
        self._seed = 7
        self._token = 0
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 16)
        root.setSpacing(10)
        bar = QHBoxLayout()
        title = QLabel("Graph")
        title.setObjectName("heading")
        self.info = QLabel("")
        self.info.setObjectName("tertiary")
        fit = QPushButton("Fit to view")
        fit.clicked.connect(self._fit)
        relayout = QPushButton("Re-layout")
        relayout.clicked.connect(self._relayout)
        bar.addWidget(title)
        bar.addSpacing(10)
        bar.addWidget(self.info)
        bar.addStretch(1)
        bar.addWidget(fit)
        bar.addWidget(relayout)
        root.addLayout(bar)
        self.progress = ProgressLine()
        self.progress.setVisible(False)
        root.addWidget(self.progress)
        self.stack = QStackedWidget()
        self.canvas = GraphCanvas()
        self.canvas.node_clicked.connect(self._on_node)
        self.empty = EmptyState("dot", "Your graph is empty", "Create notes and link them with [[double brackets]].")
        self.stack.addWidget(self.canvas)
        self.stack.addWidget(self.empty)
        root.addWidget(self.stack, 1)
        hint = QLabel("Drag nodes or the background, scroll to zoom, click a node to open the note")
        hint.setObjectName("tertiary")
        root.addWidget(hint)
        ctx.bus.notes_changed.connect(self._mark_dirty)
        self._dirty = True

    def set_current(self, note_id: int | None) -> None:
        self.canvas.current = note_id
        self.canvas.update()

    def _mark_dirty(self) -> None:
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._dirty:
            self.refresh()

    def _fit(self) -> None:
        self.canvas.fit()

    def _relayout(self) -> None:
        self._seed += 1
        self._pos = {}
        self._signature = None
        self.refresh(force=True)

    def _on_node(self, note_id: int) -> None:
        self.ctx.bus.open_note.emit(note_id)

    def refresh(self, force: bool = False) -> None:
        self._dirty = False
        nodes, edges = self.ctx.storage.graph()
        titles = {nid: t for nid, t in nodes}
        self.info.setText(f"{len(nodes)} notes  \u00b7  {len(edges)} links")
        if not nodes:
            self.stack.setCurrentWidget(self.empty)
            return
        self.stack.setCurrentWidget(self.canvas)
        signature = (tuple(sorted(titles)), tuple(sorted(edges)))
        if signature == self._signature and not force:
            self.canvas.titles = titles
            self.canvas.update()
            return
        self._signature = signature
        self._token += 1
        token = self._token
        ids = sorted(titles)
        initial = {k: v for k, v in self._pos.items() if k in titles}
        iterations = 120 if initial else 220
        self.progress.setVisible(True)
        self.progress.set_indeterminate(True)

        def done(result: Positions, titles=titles, edges=edges, token=token) -> None:
            if token != self._token:
                return
            self._pos = dict(result)
            self.progress.set_indeterminate(False)
            self.progress.setVisible(False)
            self.canvas.set_graph(titles, edges, self._pos)

        def failed(exc: BaseException) -> None:
            self.progress.set_indeterminate(False)
            self.progress.setVisible(False)
            self.ctx.notify("Could not compute the graph layout", "error")

        if len(ids) > PROCESS_THRESHOLD:
            run_process(layout, ids, edges, initial, iterations, self._seed, on_result=done, on_error=failed, owner=self)
        else:
            run_task(lambda _ctx: layout(ids, edges, initial, iterations, self._seed),
                     on_result=done, on_error=failed, owner=self)
