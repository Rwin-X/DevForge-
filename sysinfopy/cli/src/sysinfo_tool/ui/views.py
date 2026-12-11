"""Content views: generic section page, live overview, process and connection tables."""

from __future__ import annotations

from PyQt6.QtCore import QItemSelectionModel, Qt, pyqtSignal
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from ..core.formatting import NA, fmt_bytes, fmt_freq, fmt_percent, fmt_rate, fmt_temp
from ..core.live import Sample
from ..core.report import Section
from . import theme
from .icons import IconButton
from .models import RAW_ROLE, Column, build_table
from .widgets import Card, SearchField, SparkLine

LABEL_WIDTH = 240


def _bold(label: QLabel) -> QLabel:
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def _rows_grid(rows: list[tuple[str, str]]) -> QGridLayout:
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(16)
    grid.setVerticalSpacing(6)
    grid.setColumnMinimumWidth(0, LABEL_WIDTH)
    grid.setColumnStretch(1, 1)
    for index, (label, value) in enumerate(rows):
        name = QLabel(label)
        name.setObjectName("secondary")
        name.setWordWrap(True)
        name.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        text = QLabel(value)
        text.setObjectName("mono")
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        grid.addWidget(name, index, 0)
        grid.addWidget(text, index, 1)
    return grid


class PageHeader(QWidget):
    """Page title with optional trailing buttons."""

    def __init__(self, title: str):
        super().__init__()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(8)
        self.title = QLabel(title)
        self.title.setObjectName("heading")
        self.row.addWidget(self.title)
        self.row.addStretch(1)


class ScrollPage(QWidget):
    """A page whose body can be replaced while keeping the scroll position."""

    def __init__(self, title: str):
        super().__init__()
        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(24, 18, 24, 12)
        self._outer.setSpacing(12)
        self.header = PageHeader(title)
        self._outer.addWidget(self.header)
        self.top_holder = QWidget()
        self.top = QVBoxLayout(self.top_holder)
        self.top.setContentsMargins(0, 0, 0, 0)
        self.top.setSpacing(12)
        self._outer.addWidget(self.top_holder)
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._outer.addWidget(self._scroll, 1)
        self.set_body(self._placeholder("Collecting information"))

    @staticmethod
    def _placeholder(text: str) -> QWidget:
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 8, 0, 0)
        label = QLabel(text + "...")
        label.setObjectName("tertiary")
        col.addWidget(label)
        col.addStretch(1)
        return holder

    def set_body(self, widget: QWidget) -> None:
        bar = self._scroll.verticalScrollBar()
        position = bar.value()
        self._scroll.setWidget(widget)
        bar.setValue(position)

    def capture(self) -> QPixmap:
        """Render the whole page content, including the part scrolled out of view."""
        body = self._scroll.widget()
        parts = [self.header.grab()]
        if self.top.count():
            parts.append(self.top_holder.grab())
        parts.append(body.grab())
        margin, gap = 24, 12
        width = max(p.width() for p in parts) + 2 * margin
        height = sum(p.height() for p in parts) + gap * (len(parts) - 1) + 2 * margin
        ratio = parts[0].devicePixelRatio()
        canvas = QPixmap(round(width * ratio), round(height * ratio))
        canvas.setDevicePixelRatio(ratio)
        canvas.fill(QColor(theme.BG_BASE))
        painter = QPainter(canvas)
        y = margin
        for part in parts:
            painter.drawPixmap(margin, y, part)
            y += round(part.height() / ratio) + gap
        painter.end()
        return canvas


class SectionView(ScrollPage):
    """Renders a report Section as one card per group."""

    copy_requested = pyqtSignal(str)

    def __init__(self, key: str, title: str):
        super().__init__(title)
        self.key = key
        self._section: Section | None = None
        self._copy = IconButton("copy", tooltip="Copy this page as text")
        self._copy.clicked.connect(self._on_copy)
        self.header.row.addWidget(self._copy)

    def section(self) -> Section | None:
        return self._section

    def _on_copy(self) -> None:
        if self._section is not None:
            self.copy_requested.emit(self._section.to_text())

    def set_section(self, section: Section) -> None:
        self._section = section
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 8, 12)
        col.setSpacing(12)
        if section.error:
            err = QLabel(f"This section could not be collected: {section.error}")
            err.setWordWrap(True)
            err.setStyleSheet(f"color: {theme.DANGER};")
            col.addWidget(err)
        for group in section.groups:
            card = Card()
            card.body.addWidget(_bold(QLabel(group.title)))
            card.body.addLayout(_rows_grid([(r.label, r.value) for r in group.rows]))
            col.addWidget(card)
        if section.notes:
            notes = QLabel("\n".join(section.notes))
            notes.setObjectName("tertiary")
            notes.setWordWrap(True)
            col.addWidget(notes)
        col.addStretch(1)
        self.set_body(body)


class CoreGrid(QWidget):
    """Per-core utilisation as a row of slim vertical bars."""

    def __init__(self):
        super().__init__()
        self._values: list[float] = []
        self.setMinimumHeight(86)

    def set_values(self, values: list[float]) -> None:
        self._values = list(values)
        self.update()

    def paintEvent(self, _event) -> None:
        count = len(self._values)
        if not count:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        gap = 6
        bar = max(6.0, min(34.0, (width - gap * (count - 1)) / count))
        total = bar * count + gap * (count - 1)
        left = max(0.0, (width - total) / 2) if total < width else 0.0
        track_h = height - 22
        painter.setPen(Qt.PenStyle.NoPen)
        for i, value in enumerate(self._values):
            x = left + i * (bar + gap)
            painter.setBrush(QColor(theme.BG_SUNKEN))
            painter.drawRoundedRect(QRectF(x, 0, bar, track_h), 3, 3)
            fill = track_h * max(0.0, min(100.0, value)) / 100.0
            painter.setBrush(QColor(theme.ACCENT))
            painter.drawRoundedRect(QRectF(x, track_h - fill, bar, fill), 3, 3)
            painter.setPen(QColor(theme.TEXT_TERTIARY))
            painter.drawText(QRectF(x - gap / 2, track_h + 3, bar + gap, 16), Qt.AlignmentFlag.AlignCenter, str(i))
            painter.setPen(Qt.PenStyle.NoPen)


class CpuView(SectionView):
    """Section page with a live per-core panel on top."""

    def __init__(self):
        super().__init__("cpu", "CPU")
        card = Card()
        self.caption = QLabel("Per-core utilisation")
        self.caption.setObjectName("tertiary")
        self.grid = CoreGrid()
        card.body.addWidget(self.caption)
        card.body.addWidget(self.grid)
        self.top.addWidget(card)

    def update_sample(self, sample: Sample) -> None:
        self.grid.set_values(sample.cpu_per_core)
        freq = f", {fmt_freq(sample.cpu_freq_mhz)}" if sample.cpu_freq_mhz else ""
        self.caption.setText(f"Per-core utilisation (total {fmt_percent(sample.cpu_percent)}{freq})")


class MetricTile(Card):
    def __init__(self, caption: str):
        super().__init__(padding=(14, 12, 14, 12), spacing=4)
        self._value = QLabel("-")
        self._value.setObjectName("statValue")
        self._detail = QLabel(" ")
        self._detail.setObjectName("tertiary")
        cap = QLabel(caption)
        cap.setObjectName("tertiary")
        self.spark = SparkLine(60)
        self.body.addWidget(self._value)
        self.body.addWidget(cap)
        self.body.addWidget(self.spark)
        self.body.addWidget(self._detail)

    def show(self, value: str, detail: str = " ", history: float | None = None) -> None:
        self._value.setText(value)
        self._detail.setText(detail)
        if history is not None:
            self.spark.push(history)


class OverviewView(ScrollPage):
    def __init__(self):
        super().__init__("Overview")
        self.summary = Card()
        self.top.addWidget(self.summary)
        body = QWidget()
        grid = QGridLayout(body)
        grid.setContentsMargins(0, 0, 8, 12)
        grid.setSpacing(12)
        self.tiles: dict[str, MetricTile] = {}
        spec = [
            ("cpu", "Processor load"), ("mem", "Memory in use"), ("swap", "Swap / page file in use"),
            ("disk_r", "Disk read"), ("disk_w", "Disk write"), ("temp", "Hottest sensor"),
            ("net_d", "Network download"), ("net_u", "Network upload"), ("battery", "Battery charge"),
        ]
        for index, (key, caption) in enumerate(spec):
            tile = MetricTile(caption)
            self.tiles[key] = tile
            grid.addWidget(tile, index // 3, index % 3)
        for column in range(3):
            grid.setColumnStretch(column, 1)
        grid.setRowStretch(3, 1)
        self.set_body(body)
        self.set_summary([])

    def set_summary(self, lines: list[tuple[str, str]]) -> None:
        while self.summary.body.count():
            item = self.summary.body.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                _clear_layout(item.layout())
        self.summary.body.addWidget(_bold(QLabel("This computer")))
        if lines:
            self.summary.body.addLayout(_rows_grid(lines))
        else:
            wait = QLabel("Collecting information...")
            wait.setObjectName("tertiary")
            self.summary.body.addWidget(wait)

    def update_sample(self, s: Sample) -> None:
        t = self.tiles
        freq = fmt_freq(s.cpu_freq_mhz) if s.cpu_freq_mhz else " "
        t["cpu"].show(fmt_percent(s.cpu_percent), freq, s.cpu_percent)
        t["mem"].show(fmt_percent(s.mem_percent), f"{fmt_bytes(s.mem_used)} of {fmt_bytes(s.mem_total)}", s.mem_percent)
        t["swap"].show(fmt_percent(s.swap_percent), " ", s.swap_percent)
        t["disk_r"].show(fmt_rate(s.disk_read_bps), " ", s.disk_read_bps)
        t["disk_w"].show(fmt_rate(s.disk_write_bps), " ", s.disk_write_bps)
        t["net_d"].show(fmt_rate(s.net_down_bps), " ", s.net_down_bps)
        t["net_u"].show(fmt_rate(s.net_up_bps), " ", s.net_up_bps)
        if s.temperature_c is not None:
            t["temp"].show(fmt_temp(s.temperature_c), " ", s.temperature_c)
        else:
            t["temp"].show("No sensor", "Not exposed by this system")
        if s.battery_percent is not None:
            source = "On AC power" if s.battery_plugged else "On battery"
            t["battery"].show(fmt_percent(s.battery_percent), source, s.battery_percent)
        else:
            t["battery"].show("No battery", "Not detected")


def _clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().deleteLater()
        elif item.layout():
            _clear_layout(item.layout())


def _pid_key(rows_model, proxy, key_column: int) -> set:
    return {proxy.data(idx.siblingAtColumn(key_column), RAW_ROLE) for idx in rows_model.selectedRows()}


class TableView(QWidget):
    """Search field plus a Model/View table. Selection and scroll position survive refreshes."""

    def __init__(self, title: str, columns: list[Column], search_hint: str, key_column: int = 0):
        super().__init__()
        self._key_column = key_column
        col = QVBoxLayout(self)
        col.setContentsMargins(24, 18, 24, 12)
        col.setSpacing(12)
        self.header = PageHeader(title)
        self.count = QLabel("")
        self.count.setObjectName("tertiary")
        self.header.row.addWidget(self.count)
        col.addWidget(self.header)
        self.search = SearchField(search_hint)
        col.addWidget(self.search)
        self.note = QLabel("")
        self.note.setObjectName("tertiary")
        self.note.setWordWrap(True)
        self.note.hide()
        col.addWidget(self.note)
        self.view, self.model, self.proxy = build_table(columns, row_height=28)
        col.addWidget(self.view, 1)
        self.search.textChanged.connect(self.proxy.set_query)
        self.proxy.rowsInserted.connect(self._update_count)
        self.proxy.rowsRemoved.connect(self._update_count)
        self.proxy.modelReset.connect(self._update_count)

    def capture(self) -> QPixmap:
        return self.grab()

    def _update_count(self, *_args) -> None:
        shown, total = self.proxy.rowCount(), self.model.rowCount()
        self.count.setText(f"{shown} of {total}" if shown != total else f"{total} rows")

    def set_note(self, text: str | None) -> None:
        self.note.setText(text or "")
        self.note.setVisible(bool(text))

    def set_rows(self, rows: list[dict]) -> None:
        selection = self.view.selectionModel()
        keep = _pid_key(selection, self.proxy, self._key_column)
        bar = self.view.verticalScrollBar()
        position = bar.value()
        self.model.set_rows(rows)
        if keep:
            for r in range(self.proxy.rowCount()):
                index = self.proxy.index(r, self._key_column)
                if self.proxy.data(index, RAW_ROLE) in keep:
                    selection.select(index, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
        bar.setValue(position)


def process_view() -> TableView:
    columns = [
        Column("pid", "PID", 70, right=True, mono=True),
        Column("name", "Name", 190),
        Column("user", "User", 100),
        Column("cpu", "CPU", 70, right=True, fmt=lambda v: f"{v:.1f} %"),
        Column("rss", "Memory", 100, right=True, fmt=fmt_bytes),
        Column("mem_percent", "Mem %", 64, right=True, fmt=lambda v: f"{v:.1f}"),
        Column("threads", "Threads", 72, right=True),
        Column("status", "State", 90),
        Column("started", "Started", 175, mono=True),
        Column("exe", "Executable", None, mono=True),
    ]
    return TableView("Processes", columns, "Filter by name, user, PID or path")


def connection_view() -> TableView:
    columns = [
        Column("proto", "Proto", 60),
        Column("family", "IP", 60),
        Column("local", "Local address", 220, mono=True),
        Column("remote", "Remote address", 220, mono=True),
        Column("status", "State", 110),
        Column("pid", "PID", 70, right=True, mono=True),
        Column("process", "Process", None),
    ]
    return TableView("Connections", columns, "Filter by address, state or process", key_column=2)
