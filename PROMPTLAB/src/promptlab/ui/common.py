"""Formatting helpers and the Page base class."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..core.context import AppContext
from .state import AppState
from .widgets import Toast
from .workers import run_task


def fmt_ms(value: float | None) -> str:
    if value is None:
        return "-"
    return f"{value / 1000:.2f} s" if value >= 1000 else f"{value:.0f} ms"


def fmt_cost(value: float | None, *, estimated: bool = True) -> str:
    if value is None:
        return "unavailable"
    text = f"${value:.4f}" if value < 1 else f"${value:,.2f}"
    return ("~" + text) if estimated else text


def fmt_int(value: int | None) -> str:
    return "-" if value is None else f"{value:,}"


def fmt_tokens(inp: int | None, out: int | None, estimated: bool) -> str:
    if inp is None and out is None:
        return "unavailable"
    return f"{'~' if estimated else ''}{(inp or 0) + (out or 0):,}"


def fmt_score(value: float | None) -> str:
    return "-" if value is None else f"{value:.1f}"


def fmt_pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def fmt_dt(value: datetime | None) -> str:
    return "-" if value is None else value.strftime("%Y-%m-%d %H:%M")


def one_line(text: str, limit: int = 80) -> str:
    flat = " ".join(str(text).split())
    return flat if len(flat) <= limit else flat[: limit - 1] + "..."


def heading(text: str, *, secondary: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName("secondary" if secondary else "heading")
    return label


def hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("tertiary")
    label.setWordWrap(True)
    return label


def role_label(text: str, role: str) -> QLabel:
    """role: warning | danger | accent | info (colors come from the theme)."""
    label = QLabel(text)
    label.setObjectName(role)
    label.setWordWrap(True)
    return label


def hbox(*widgets: QWidget | None, spacing: int = 8, margins: int = 0) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.setContentsMargins(margins, margins, margins, margins)
    for w in widgets:
        if w is None:
            row.addStretch(1)
        else:
            row.addWidget(w)
    return row


class Page(QWidget):
    """Base class for navigable pages. Subclasses implement refresh() and may list the data
    topics that make them stale in WATCH. refresh() runs when the page is shown while stale."""

    KEY = ""
    TITLE = ""
    WATCH: tuple[str, ...] = ()

    def __init__(self, ctx: AppContext, state: AppState, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.state = state
        self._stale = True
        self._visible_page = False
        self.state.data_changed.connect(self._on_data_changed)

    def _on_data_changed(self, topic: str) -> None:
        if topic == "all" or topic in self.WATCH:
            self._stale = True
            if self._visible_page:
                self.activate()

    def activate(self) -> None:
        self._visible_page = True
        if self._stale:
            self._stale = False
            self.refresh()

    def deactivate(self) -> None:
        self._visible_page = False

    def refresh(self) -> None:  # pragma: no cover - overridden
        pass

    def run_bg(self, fn, *, on_result=None, on_error=None, on_progress=None, on_done=None, label: str = "Working"):  # noqa: ANN001
        """Run fn(ctx) on the worker pool; the status bar shows the task while it runs.
        on_done always fires last, including after cancellation (when on_result does not)."""
        self.state.task_started(label)

        def finished() -> None:
            self.state.task_finished(label)
            if on_done is not None:
                on_done()

        return run_task(fn, on_result=on_result, on_error=on_error or self.fail, on_progress=on_progress,
                        on_done=finished, owner=self)

    # ---- feedback ----

    def toast(self, text: str, kind: str = "info") -> None:
        Toast.show_message(self, text, kind=kind)

    def fail(self, error: BaseException | str) -> None:
        message = str(error) or type(error).__name__
        Toast.show_message(self, message[:140], kind="error", ms=5000)

    def notify(self, topic: str) -> None:
        self.state.data_changed.emit(topic)


def vbox(*widgets: Any, spacing: int = 10, margins: int = 0) -> QVBoxLayout:
    col = QVBoxLayout()
    col.setSpacing(spacing)
    col.setContentsMargins(margins, margins, margins, margins)
    for w in widgets:
        if w is None:
            col.addStretch(1)
        elif isinstance(w, QWidget):
            col.addWidget(w)
        else:
            col.addLayout(w)
    return col


def align_right(label: QLabel) -> QLabel:
    label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return label
