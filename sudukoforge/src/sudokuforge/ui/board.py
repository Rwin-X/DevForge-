"""Board widget: paints any layout (standard, jigsaw, samurai) and every clue type."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QKeyEvent, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from ..core import layouts
from ..core.puzzle import Puzzle, digit_of, symbol
from . import theme


def _color(hex_value: str, alpha: int = 255) -> QColor:
    c = QColor(hex_value)
    c.setAlpha(alpha)
    return c


class BoardWidget(QWidget):
    selectionChanged = pyqtSignal()
    digitEntered = pyqtSignal(int)
    eraseRequested = pyqtSignal()
    pencilToggled = pyqtSignal()
    undoRequested = pyqtSignal()
    redoRequested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(380, 380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.puzzle: Puzzle | None = None
        self.peers: list[frozenset[int]] = []
        self.values: list[int] = []
        self.givens: set[int] = set()
        self.notes: list[int] = []
        self.overlay: list[int] | None = None  # solver output drawn in muted colour
        self.conflicts: set[int] = set()
        self.wrong: set[int] = set()
        self.hint_cells: set[int] = set()
        self.hint_target: int | None = None
        self.selection: list[int] = []
        self._tint: set[int] = set()
        self._dragging = False

    # ----- content ----------------------------------------------------------

    def set_content(
        self,
        puzzle: Puzzle,
        peers: list[frozenset[int]],
        values: list[int],
        givens: set[int],
        notes: list[int] | None = None,
        overlay: list[int] | None = None,
    ) -> None:
        layout_changed = self.puzzle is None or (
            self.puzzle.width != puzzle.width or self.puzzle.height != puzzle.height or self.puzzle.kind != puzzle.kind
        )
        self.puzzle = puzzle
        self.peers = peers
        self.values = values
        self.givens = givens
        self.notes = notes if notes is not None else [0] * puzzle.cell_count
        self.overlay = overlay
        if layout_changed:
            self.selection = []
        self.selection = [c for c in self.selection if puzzle.active[c]]
        self._tint = self._rule_tint(puzzle)
        self.update()

    def clear_marks(self) -> None:
        self.conflicts = set()
        self.wrong = set()
        self.hint_cells = set()
        self.hint_target = None

    @staticmethod
    def _rule_tint(p: Puzzle) -> set[int]:
        cells: set[int] = set()
        n = p.size
        rules = set(p.rules)
        if "diagonal" in rules:
            for r0, c0 in p.subgrids:
                for i in range(n):
                    cells.add(p.index(r0 + i, c0 + i))
                    cells.add(p.index(r0 + i, c0 + n - 1 - i))
        if "windoku" in rules and p.kind == "standard" and n == 9:
            for r0, c0 in layouts.WINDOKU_ORIGINS:
                for i in range(3):
                    for j in range(3):
                        cells.add(p.index(r0 + i, c0 + j))
        if "asterisk" in rules and p.kind == "standard" and n == 9:
            for r, c in layouts.ASTERISK_CELLS:
                cells.add(p.index(r, c))
        return cells

    @property
    def cursor(self) -> int | None:
        return self.selection[-1] if self.selection else None

    def set_selection(self, cells: list[int]) -> None:
        self.selection = list(cells)
        self.selectionChanged.emit()
        self.update()

    # ----- geometry -----------------------------------------------------------

    def _frame(self) -> tuple[float, float, float]:
        p = self.puzzle
        margin = 8.0
        cs = min((self.width() - 2 * margin) / p.width, (self.height() - 2 * margin) / p.height)
        x0 = (self.width() - cs * p.width) / 2
        y0 = (self.height() - cs * p.height) / 2
        return x0, y0, cs

    def cell_at(self, pos: QPointF) -> int | None:
        if self.puzzle is None:
            return None
        x0, y0, cs = self._frame()
        col = math.floor((pos.x() - x0) / cs)
        row = math.floor((pos.y() - y0) / cs)
        if self.puzzle.is_active(row, col):
            return self.puzzle.index(row, col)
        return None

    # ----- painting -----------------------------------------------------------

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), _color(theme.BG_BASE))
        if self.puzzle is None:
            return
        p = self.puzzle
        x0, y0, cs = self._frame()

        def rect_of(cell: int) -> QRectF:
            r, c = p.rc(cell)
            return QRectF(x0 + c * cs, y0 + r * cs, cs, cs)

        def center_of(cell: int) -> QPointF:
            return rect_of(cell).center()

        cursor = self.cursor
        cursor_value = self.values[cursor] if cursor is not None else 0
        peer_set = self.peers[cursor] if cursor is not None and self.peers else frozenset()
        selected = set(self.selection)

        # 1. cell backgrounds
        for cell in p.active_cells():
            rect = rect_of(cell)
            painter.fillRect(rect, _color(theme.BG_ELEVATED))
            if cell in self._tint:
                painter.fillRect(rect, _color(theme.TEXT_SECONDARY, 26))
            if cell in peer_set:
                painter.fillRect(rect, _color(theme.BG_HOVER))
            if cursor_value and self.values[cell] == cursor_value:
                painter.fillRect(rect, _color(theme.ACCENT, 38))
            if cell in self.hint_cells:
                painter.fillRect(rect, _color(theme.ACCENT, 30))
            if cell == self.hint_target:
                painter.fillRect(rect, _color(theme.ACCENT, 100))
            if cell in selected:
                painter.fillRect(rect, _color(theme.ACCENT, 64))
            if cell in self.wrong:
                painter.fillRect(rect, _color(theme.DANGER, 80))
            if cell in self.conflicts:
                painter.fillRect(rect, _color(theme.DANGER, 100))

        # 2. even / odd marks
        for cell, kind in p.parity.items():
            rect = rect_of(cell).adjusted(cs * 0.14, cs * 0.14, -cs * 0.14, -cs * 0.14)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_color(theme.TEXT_TERTIARY, 70))
            if kind == "even":
                painter.drawRoundedRect(rect, cs * 0.08, cs * 0.08)
            else:
                painter.drawEllipse(rect)

        # 3. clue lines drawn under the digits
        self._draw_lines(painter, p, cs, center_of)

        # 4. grid lines
        thin = QPen(_color(theme.BORDER), 1.0)
        thick = QPen(_color(theme.TEXT_SECONDARY), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap)
        for cell in p.active_cells():
            r, c = p.rc(cell)
            rect = rect_of(cell)
            sides = (
                ((r, c + 1), rect.topRight(), rect.bottomRight()),
                ((r + 1, c), rect.bottomLeft(), rect.bottomRight()),
                ((r, c - 1), rect.topLeft(), rect.bottomLeft()),
                ((r - 1, c), rect.topLeft(), rect.topRight()),
            )
            for index, ((nr, nc), a, b) in enumerate(sides):
                if p.is_active(nr, nc):
                    if p.regions[p.index(nr, nc)] == p.regions[cell]:
                        if index < 2:  # draw each shared thin edge once
                            painter.setPen(thin)
                            painter.drawLine(a, b)
                        continue
                painter.setPen(thick)
                painter.drawLine(a, b)

        # 5. cages (dashed, inset) with their sums, then dots and chevrons above the grid
        self._draw_cages(painter, p, cs, rect_of)
        self._draw_marks(painter, p, cs, center_of)

        # 6. digits and notes
        self._draw_digits(painter, p, cs, rect_of)

        # 7. selection outline
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(theme.ACCENT), 2.0))
        for cell in self.selection:
            painter.drawRect(rect_of(cell).adjusted(1, 1, -1, -1))

    def _draw_lines(self, painter: QPainter, p: Puzzle, cs: float, center_of) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # thermometers
        for line in p.thermos:
            pts = [center_of(c) for c in line]
            pen = QPen(_color(theme.TEXT_TERTIARY, 150), cs * 0.16, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            for a, b in zip(pts, pts[1:]):
                painter.drawLine(a, b)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_color(theme.TEXT_TERTIARY, 150))
            painter.drawEllipse(pts[0], cs * 0.33, cs * 0.33)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        # renban lines
        for line in p.renbans:
            painter.setPen(QPen(_color(theme.ACCENT, 90), cs * 0.14, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            pts = [center_of(c) for c in line]
            for a, b in zip(pts, pts[1:]):
                painter.drawLine(a, b)
        # whisper lines
        for line in p.whispers:
            pen = QPen(_color(theme.TEXT_SECONDARY, 190), cs * 0.09, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            pts = [center_of(c) for c in line]
            for a, b in zip(pts, pts[1:]):
                painter.drawLine(a, b)
        # arrows
        for arrow in p.arrows:
            pts = [center_of(c) for c in arrow]
            pen = QPen(_color(theme.TEXT_SECONDARY, 210), max(1.4, cs * 0.05), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            radius = cs * 0.38
            first = pts[1]
            dx, dy = first.x() - pts[0].x(), first.y() - pts[0].y()
            length = math.hypot(dx, dy) or 1.0
            start = QPointF(pts[0].x() + dx / length * radius, pts[0].y() + dy / length * radius)
            path = [start] + pts[1:]
            for a, b in zip(path, path[1:]):
                painter.drawLine(a, b)
            end, prev = path[-1], path[-2]
            angle = math.atan2(end.y() - prev.y(), end.x() - prev.x())
            for spread in (math.radians(150), math.radians(-150)):
                painter.drawLine(
                    end,
                    QPointF(end.x() + math.cos(angle + spread) * cs * 0.22, end.y() + math.sin(angle + spread) * cs * 0.22),
                )
            painter.drawEllipse(pts[0], radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_marks(self, painter: QPainter, p: Puzzle, cs: float, center_of) -> None:
        # dots between cells
        for a, b, kind in p.dots:
            ca, cb = center_of(a), center_of(b)
            mid = QPointF((ca.x() + cb.x()) / 2, (ca.y() + cb.y()) / 2)
            painter.setPen(QPen(_color(theme.TEXT_PRIMARY), 1.6))
            painter.setBrush(_color(theme.TEXT_PRIMARY) if kind == "white" else _color(theme.BG_SUNKEN))
            painter.drawEllipse(mid, cs * 0.11, cs * 0.11)
        # inequality chevrons: the tip points at the smaller cell
        for a, b in p.inequalities:
            ca, cb = center_of(a), center_of(b)
            mid = QPointF((ca.x() + cb.x()) / 2, (ca.y() + cb.y()) / 2)
            angle = math.atan2(ca.y() - cb.y(), ca.x() - cb.x())
            size = cs * 0.13
            tip = QPointF(mid.x() + math.cos(angle) * size * 0.6, mid.y() + math.sin(angle) * size * 0.6)
            painter.setPen(QPen(_color(theme.TEXT_PRIMARY), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for spread in (math.radians(35), math.radians(-35)):
                painter.drawLine(
                    tip,
                    QPointF(tip.x() - math.cos(angle + spread) * size * 1.3, tip.y() - math.sin(angle + spread) * size * 1.3),
                )
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _draw_cages(self, painter: QPainter, p: Puzzle, cs: float, rect_of) -> None:
        if not p.cages:
            return
        inset = cs * 0.09
        pen = QPen(_color(theme.TEXT_SECONDARY, 200), 1.2, Qt.PenStyle.DashLine)
        font = QFont(self.font())
        font.setPixelSize(max(8, int(cs * 0.24)))
        font.setFamily(theme.FONT_MONO.split(",")[0].strip().strip('"'))
        for cells, total in p.cages:
            members = set(cells)
            painter.setPen(pen)
            def outside(rr: int, cc: int) -> bool:
                return not p.in_bounds(rr, cc) or p.index(rr, cc) not in members

            for cell in cells:
                r, c = p.rc(cell)
                rect = rect_of(cell).adjusted(inset, inset, -inset, -inset)
                if outside(r - 1, c):
                    painter.drawLine(rect.topLeft(), rect.topRight())
                if outside(r + 1, c):
                    painter.drawLine(rect.bottomLeft(), rect.bottomRight())
                if outside(r, c - 1):
                    painter.drawLine(rect.topLeft(), rect.bottomLeft())
                if outside(r, c + 1):
                    painter.drawLine(rect.topRight(), rect.bottomRight())
            anchor = min(cells, key=lambda c: (p.rc(c)[0], p.rc(c)[1]))
            rect = rect_of(anchor)
            painter.setFont(font)
            label = str(total)
            metrics = painter.fontMetrics()
            width = metrics.horizontalAdvance(label) + 4
            box = QRectF(rect.left() + inset, rect.top() + inset * 0.4, width, metrics.height())
            painter.fillRect(box, _color(theme.BG_ELEVATED))
            painter.setPen(_color(theme.TEXT_SECONDARY))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)

    def _draw_digits(self, painter: QPainter, p: Puzzle, cs: float, rect_of) -> None:
        big = QFont(self.font())
        big.setPixelSize(max(10, int(cs * 0.56)))
        given_font = QFont(big)
        given_font.setWeight(QFont.Weight.DemiBold)
        k = math.ceil(math.sqrt(p.size))
        small = QFont(self.font())
        small.setPixelSize(max(6, int(cs / (k + 0.9) * 0.78)))
        for cell in p.active_cells():
            rect = rect_of(cell)
            value = self.values[cell] if cell < len(self.values) else 0
            if value:
                if cell in self.givens:
                    painter.setFont(given_font)
                    painter.setPen(_color(theme.TEXT_PRIMARY))
                else:
                    painter.setFont(big)
                    painter.setPen(_color(theme.ACCENT))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, symbol(value))
                continue
            if self.overlay and self.overlay[cell]:
                painter.setFont(big)
                painter.setPen(_color(theme.TEXT_SECONDARY))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, symbol(self.overlay[cell]))
                continue
            mask = self.notes[cell] if cell < len(self.notes) else 0
            if mask:
                painter.setFont(small)
                painter.setPen(_color(theme.TEXT_SECONDARY))
                sub = cs / k
                inner = rect.adjusted(cs * 0.04, cs * 0.04, -cs * 0.04, -cs * 0.04)
                sub = inner.width() / k
                for d in range(1, p.size + 1):
                    if mask & (1 << (d - 1)):
                        row, col = divmod(d - 1, k)
                        cell_rect = QRectF(inner.left() + col * sub, inner.top() + row * sub, sub, sub)
                        painter.drawText(cell_rect, Qt.AlignmentFlag.AlignCenter, symbol(d))

    # ----- input --------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.setFocus()
        if event.button() != Qt.MouseButton.LeftButton or self.puzzle is None:
            return
        cell = self.cell_at(event.position())
        mods = event.modifiers()
        if cell is None:
            if not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)):
                self.set_selection([])
            return
        additive = bool(mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier))
        if additive:
            if cell in self.selection:
                self.selection.remove(cell)
            else:
                self.selection.append(cell)
            self.selectionChanged.emit()
            self.update()
        else:
            self.set_selection([cell])
        self._dragging = True

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._dragging or self.puzzle is None:
            return
        cell = self.cell_at(event.position())
        if cell is not None and cell not in self.selection:
            self.selection.append(cell)
            self.selectionChanged.emit()
            self.update()

    def mouseReleaseEvent(self, _event: QMouseEvent) -> None:
        self._dragging = False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.puzzle is None:
            return
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        if ctrl and key == Qt.Key.Key_Z:
            (self.redoRequested if mods & Qt.KeyboardModifier.ShiftModifier else self.undoRequested).emit()
            return
        if ctrl and key == Qt.Key.Key_Y:
            self.redoRequested.emit()
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete):
            self.eraseRequested.emit()
            return
        if key == Qt.Key.Key_Space:
            self.pencilToggled.emit()
            return
        if key == Qt.Key.Key_Escape:
            self.set_selection([])
            return
        moves = {
            Qt.Key.Key_Left: (0, -1),
            Qt.Key.Key_Right: (0, 1),
            Qt.Key.Key_Up: (-1, 0),
            Qt.Key.Key_Down: (1, 0),
        }
        if key in moves:
            self._move_cursor(*moves[key], extend=bool(mods & Qt.KeyboardModifier.ShiftModifier))
            return
        text = event.text()
        if text and not ctrl:
            if text == "0":
                self.eraseRequested.emit()
                return
            d = digit_of(text)
            if 1 <= d <= self.puzzle.size:
                self.digitEntered.emit(d)
                return
        super().keyPressEvent(event)

    def _move_cursor(self, dr: int, dc: int, extend: bool) -> None:
        p = self.puzzle
        if self.cursor is None:
            first = p.active_cells()[0]
            self.set_selection([first])
            return
        r, c = p.rc(self.cursor)
        for _ in range(max(p.width, p.height)):
            r, c = r + dr, c + dc
            if not p.in_bounds(r, c):
                return
            if p.active[p.index(r, c)]:
                cell = p.index(r, c)
                if extend:
                    if cell in self.selection:
                        self.selection.remove(cell)
                    self.selection.append(cell)
                    self.selectionChanged.emit()
                    self.update()
                else:
                    self.set_selection([cell])
                return
