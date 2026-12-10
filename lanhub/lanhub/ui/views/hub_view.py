"""Dashboard: server switch, share link, QR code, live stats."""
from __future__ import annotations

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ...core.storage import human_size
from .. import theme
from ..icons import IconButton, icon_pixmap
from ..model import AppModel
from ..qr import QrTile
from ..widgets import Card, ElidedLabel, SparkLine, StatTile, Toast, Toggle
from .common import page_layout, text


class HubView(QWidget):
    def __init__(self, model: AppModel):
        super().__init__()
        self.model = model
        self._last_total = 0
        root = page_layout(self)

        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(self._build_link_card(), 1)
        top.addWidget(self._build_qr_card())
        root.addLayout(top)

        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.t_files = StatTile("Files")
        self.t_stored = StatTile("Stored")
        self.t_up = StatTile("Received this session")
        self.t_down = StatTile("Sent this session")
        for tile in (self.t_files, self.t_stored, self.t_up, self.t_down):
            tiles.addWidget(tile, 1)
        root.addLayout(tiles)

        root.addWidget(self._build_throughput(), 1)

        model.running_changed.connect(self._sync)
        model.config_changed.connect(self._sync)
        model.files_loaded.connect(self._on_files)
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._sync()
        self._on_files(model.files)

    # ------------------------------------------------------------ build
    def _build_link_card(self) -> Card:
        card = Card(padding=(20, 18, 20, 18), spacing=14)

        head = QHBoxLayout()
        head.setSpacing(10)
        self.dot = QLabel()
        self.status = text("Offline", "heading")
        head.addWidget(self.dot)
        head.addWidget(self.status)
        head.addStretch(1)
        self.toggle = Toggle()
        self.toggle.setToolTip("Start or stop sharing")
        self.toggle.clicked.connect(self.model.toggle)
        head.addWidget(self.toggle)
        card.body.addLayout(head)

        self.sub = text("", "secondary")
        card.body.addWidget(self.sub)

        link = QFrame()
        link.setObjectName("sunken")
        row = QHBoxLayout(link)
        row.setContentsMargins(14, 6, 6, 6)
        row.setSpacing(2)
        self.link = ElidedLabel()
        self.link.setObjectName("mono")
        row.addWidget(self.link, 1)
        self.b_cycle = IconButton("refresh", tooltip="Use another network address")
        self.b_cycle.clicked.connect(self.model.next_address)
        self.b_open = IconButton("eye", tooltip="Open in browser")
        self.b_open.clicked.connect(self._open)
        self.b_copy = IconButton("copy", tooltip="Copy link")
        self.b_copy.clicked.connect(self._copy)
        for b in (self.b_cycle, self.b_open, self.b_copy):
            row.addWidget(b)
        card.body.addWidget(link)

        guard = QHBoxLayout()
        guard.setSpacing(8)
        self.guard_icon = QLabel()
        self.guard_text = text("", "tertiary")
        guard.addWidget(self.guard_icon)
        guard.addWidget(self.guard_text, 1)
        card.body.addLayout(guard)
        return card

    def _build_qr_card(self) -> Card:
        card = Card(padding=(16, 16, 16, 12), spacing=8)
        card.setFixedWidth(204)
        self.qr = QrTile(168)
        card.body.addWidget(self.qr, 0, Qt.AlignmentFlag.AlignHCenter)
        caption = text("Scan to open on a phone", "tertiary")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(caption)
        return card

    def _build_throughput(self) -> Card:
        card = Card(padding=(18, 14, 18, 14), spacing=8)
        head = QHBoxLayout()
        head.addWidget(text("Throughput", "tertiary"))
        head.addStretch(1)
        self.rate = text("0 B/s", "mono")
        head.addWidget(self.rate)
        card.body.addLayout(head)
        self.spark = SparkLine(60)
        self.spark.setMinimumHeight(96)
        card.body.addWidget(self.spark, 1)
        return card

    # ------------------------------------------------------------ actions
    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl(self.model.url))

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.model.url)
        Toast.show_message(self, "Link copied")

    # ------------------------------------------------------------ sync
    def _sync(self, *_args) -> None:
        m = self.model
        running = m.running
        self.toggle.blockSignals(True)
        self.toggle.setChecked(running)
        self.toggle.blockSignals(False)
        self.status.setText("Online" if running else "Offline")
        self.dot.setPixmap(icon_pixmap("dot", theme.ACCENT if running else theme.TEXT_TERTIARY, 16))
        self.link.setText(m.url)
        self.link.setEnabled(running)
        self.b_open.setEnabled(running)
        self.b_cycle.setVisible(m.address_count > 1)
        self.qr.set_text(m.url if running else "")
        self.qr.setEnabled(running)
        self._update_sub()
        locked = bool(m.config.pin_hash)
        self.guard_icon.setPixmap(icon_pixmap("lock" if locked else "alert", theme.TEXT_TERTIARY, 14))
        self.guard_text.setText(
            "Protected by a PIN. Visitors must enter it before they see any files." if locked else
            "No PIN set. Anyone on this network who has the link can use the hub.")

    def _update_sub(self) -> None:
        m = self.model
        if not m.running:
            self.sub.setText("Sharing is off. Switch it on to let devices on your network connect.")
            return
        clients = m.activity.stats().clients
        who = f"{clients} device{'s' if clients != 1 else ''} connected" if clients else "Waiting for devices"
        self.sub.setText(who)

    def _on_files(self, files) -> None:
        self.t_files.set_value(str(len(files)))
        self.t_stored.set_value(human_size(sum(f.size for f in files)))

    def _tick(self) -> None:
        stats = self.model.activity.stats()
        total = stats.bytes_up + stats.bytes_down
        rate = max(0, total - self._last_total)
        self._last_total = total
        self.spark.push(float(rate))
        self.rate.setText(f"{human_size(rate)}/s")
        self.t_up.set_value(human_size(stats.bytes_up))
        self.t_down.set_value(human_size(stats.bytes_down))
        self._update_sub()
