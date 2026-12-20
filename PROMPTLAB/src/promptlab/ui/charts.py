"""Themed pyqtgraph charts. Colors come from theme.py only."""

from __future__ import annotations

from datetime import date

import pyqtgraph as pg
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel, QStackedLayout, QVBoxLayout, QWidget

from . import theme

pg.setConfigOptions(antialias=True, background=theme.BG_ELEVATED, foreground=theme.TEXT_SECONDARY)


def _style_axis(axis: pg.AxisItem) -> None:
    axis.setPen(pg.mkPen(theme.BORDER))
    axis.setTextPen(pg.mkPen(theme.TEXT_SECONDARY))
    font = QFont("Inter")
    font.setPixelSize(10)
    axis.setStyle(tickFont=font)


class ChartBase(QWidget):
    """Title, plot area and an empty-state message shown when there is no data."""

    def __init__(self, title: str, height: int = 190, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        self._title = QLabel(title)
        self._title.setObjectName("secondary")
        col.addWidget(self._title)
        host = QWidget()
        stack = QStackedLayout(host)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self.plot = pg.PlotWidget()
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(False, False)
        self.plot.hideButtons()
        self.plot.setBackground(theme.BG_ELEVATED)
        self.plot.getPlotItem().showGrid(x=False, y=True, alpha=0.15)
        for name in ("bottom", "left"):
            _style_axis(self.plot.getAxis(name))
        self._empty = QLabel("No data yet")
        self._empty.setObjectName("tertiary")
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        stack.addWidget(self.plot)
        stack.addWidget(self._empty)
        host.setMinimumHeight(height)
        col.addWidget(host, 1)

    def _set_empty(self, empty: bool, message: str = "No data yet") -> None:
        self._empty.setText(message)
        self._empty.setVisible(empty)
        self.plot.setVisible(not empty)

    def set_title(self, title: str) -> None:
        self._title.setText(title)


def _ticks(labels: list[str], max_labels: int = 8, clip: int | None = None) -> list[list[tuple[int, str]]]:
    clip = clip or (24 if len(labels) <= 4 else 16 if len(labels) <= 7 else 12)
    step = max(1, -(-len(labels) // max_labels))
    return [[(i, (lab if len(lab) <= clip else lab[: clip - 1] + ".")) for i, lab in enumerate(labels) if i % step == 0]]


class BarChart(ChartBase):
    """Vertical bars with text labels on the x axis. Values must be real data."""

    def set_data(self, labels: list[str], values: list[float], *, y_max: float | None = None, color: str | None = None,
                 empty_message: str = "No data yet") -> None:
        self.plot.clear()
        if not labels or not values:
            self._set_empty(True, empty_message)
            return
        self._set_empty(False)
        bars = pg.BarGraphItem(x=list(range(len(values))), height=values, width=0.62,
                               brush=pg.mkBrush(color or theme.ACCENT), pen=pg.mkPen(None))
        self.plot.addItem(bars)
        self.plot.getAxis("bottom").setTicks(_ticks(labels))
        top = y_max if y_max is not None else max(values) * 1.15 or 1.0
        self.plot.setYRange(0, top, padding=0)
        self.plot.setXRange(-0.7, max(len(values), 5) - 0.3, padding=0)  # keep bars slim when there are few


class LineChart(ChartBase):
    """One or more series over a shared list of x labels (for example dates)."""

    def set_series(self, labels: list[str], series: list[tuple[str, list[float], str]], *, y_max: float | None = None,
                   empty_message: str = "No data yet") -> None:
        self.plot.clear()
        if not labels or not series or all(not any(v for v in vals) for _, vals, _ in series):
            self._set_empty(True, empty_message)
            return
        self._set_empty(False)
        for _name, values, color in series:
            xs = list(range(len(values)))
            self.plot.plot(xs, values, pen=pg.mkPen(color, width=2), symbol="o", symbolSize=4,
                           symbolBrush=pg.mkBrush(color), symbolPen=pg.mkPen(None))
        self.plot.getAxis("bottom").setTicks(_ticks(labels))
        top = y_max if y_max is not None else max((max(v) if v else 0) for _, v, _ in series) * 1.15 or 1.0
        self.plot.setYRange(0, top, padding=0)
        self.plot.setXRange(0, max(len(labels) - 1, 1), padding=0.02)


def day_labels(days: list[date]) -> list[str]:
    return [d.strftime("%m-%d") for d in days]
