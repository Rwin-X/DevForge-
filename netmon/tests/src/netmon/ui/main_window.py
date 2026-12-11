from __future__ import annotations

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..core.monitor import fetch_connections, summarize
from .frameless import FramelessWindow
from .models import Column, build_table
from .settings import Settings
from .widgets import Card, SearchField, StatTile, Toast
from .workers import run_task

_COLUMNS = [
    Column("protocol", "Proto", width=60),
    Column("local", "Local address", width=200, mono=True),
    Column("remote", "Remote address", width=200, mono=True),
    Column("status", "Status", width=110),
    Column("pid_display", "PID", width=70, right=True, mono=True),
    Column("process_name", "Process", width=160),
]

_POLL_INTERVAL_MS = 1500


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__(title="Network Connections Monitor")
        self._settings = Settings("netmon")
        self._proto_filter = "ALL"
        self._refreshing = False

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        layout.addLayout(self._build_stat_row())
        layout.addLayout(self._build_toolbar())

        self._view, self._model, self._proxy = build_table(_COLUMNS, dynamic=True)
        layout.addWidget(self._view, stretch=1)

        self.set_content(root)
        self._settings.restore_geometry(self)

        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # -- layout builders ------------------------------------------------

    def _build_stat_row(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        self._tile_total = StatTile("Total", "0")
        self._tile_tcp = StatTile("TCP", "0")
        self._tile_udp = StatTile("UDP", "0")
        self._tile_listen = StatTile("Listening", "0")
        self._tile_established = StatTile("Established", "0")
        for tile in (
            self._tile_total,
            self._tile_tcp,
            self._tile_udp,
            self._tile_listen,
            self._tile_established,
        ):
            card = Card()
            card.body.addWidget(tile)
            row.addWidget(card, stretch=1)
        return row

    def _build_toolbar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)

        self._search = SearchField(placeholder="Filter by address, port, process, status...")
        self._search.textChanged.connect(self._on_search_changed)
        row.addWidget(self._search, stretch=1)

        group = QButtonGroup(self)
        group.setExclusive(True)
        for key, label in (("ALL", "All"), ("TCP", "TCP"), ("UDP", "UDP")):
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(key == "ALL")
            btn.clicked.connect(lambda _checked, k=key: self._on_proto_filter(k))
            group.addButton(btn)
            row.addWidget(btn)

        return row

    # -- behavior ---------------------------------------------------------

    def _on_search_changed(self, text: str) -> None:
        self._proxy.set_query(text)

    def _on_proto_filter(self, key: str) -> None:
        self._proto_filter = key
        self._apply_rows(self._last_rows)

    def _refresh(self) -> None:
        if self._refreshing:
            return  # a slow poll (permissions, heavy connection count) should not pile up
        self._refreshing = True

        def job(ctx):
            rows = fetch_connections()
            return rows, summarize(rows)

        run_task(job, on_result=self._on_refreshed, on_error=self._on_refresh_error, owner=self)

    def _on_refreshed(self, result) -> None:
        self._refreshing = False
        rows, summary = result
        self._last_rows = rows
        self._tile_total.set_value(str(summary.total))
        self._tile_tcp.set_value(str(summary.tcp))
        self._tile_udp.set_value(str(summary.udp))
        self._tile_listen.set_value(str(summary.listening))
        self._tile_established.set_value(str(summary.established))
        self._apply_rows(rows)

    def _on_refresh_error(self, message: str) -> None:
        self._refreshing = False
        Toast.show_message(self, f"Could not read connections: {message}", kind="error")

    def _apply_rows(self, rows) -> None:
        if self._proto_filter != "ALL":
            rows = [r for r in rows if r.protocol == self._proto_filter]
        self._model.set_rows(rows)

    _last_rows: list = []

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._timer.stop()
        self._settings.save_geometry(self)
        super().closeEvent(event)
