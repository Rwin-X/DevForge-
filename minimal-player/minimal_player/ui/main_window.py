"""The one and only window."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSize, Qt, QUrl
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.library import AUDIO_EXTENSIONS, scan
from ..core.queue import PlayQueue
from ..core.timefmt import format_ms
from . import theme
from .frameless import FramelessWindow
from .icons import IconButton
from .line_slider import LineSlider
from .settings import Settings
from .widgets import ElidedLabel, EmptyState, Toast
from .workers import run_task

SEEK_STEP_MS = 5000
VOLUME_STEP = 0.05
RESTART_THRESHOLD_MS = 3000
ROW_HEIGHT = 32


class MainWindow(FramelessWindow):
    def __init__(self, settings: Settings | None = None) -> None:
        super().__init__("Player")
        self._settings = settings or Settings("minimal_player")
        self._queue = PlayQueue()
        self._duration = 0
        self._scan_job = None

        self._audio = QAudioOutput(self)
        self._player = QMediaPlayer(self)
        self._player.setAudioOutput(self._audio)
        self._audio.setVolume(self._settings.get("volume", 0.7, float))

        stored = self._settings.get("theme", theme.current_theme(), str)
        if stored in theme.THEMES:
            self._apply_palette(stored)

        self._build_ui()
        self._wire()
        self.setAcceptDrops(True)
        self.resize(400, 620)
        self.setMinimumSize(340, 480)
        self._sync_controls()
        self._update_theme_tooltip()

    # ---- construction ----------------------------------------------------

    def _build_ui(self) -> None:
        self._stack = QStackedWidget()
        self.body_layout.addWidget(self._stack)

        self._empty = self._make_empty()
        self._stack.addWidget(self._empty)

        page = QWidget()
        col = QVBoxLayout(page)
        col.setContentsMargins(24, 24, 24, 20)
        col.setSpacing(0)

        self._title = ElidedLabel("")
        self._title.setObjectName("heading")
        self._artist = ElidedLabel("")
        self._artist.setObjectName("secondary")
        col.addWidget(self._title)
        col.addSpacing(4)
        col.addWidget(self._artist)
        col.addSpacing(24)

        self._seek = LineSlider()
        col.addWidget(self._seek)
        times = QHBoxLayout()
        times.setContentsMargins(0, 4, 0, 0)
        self._elapsed = QLabel("0:00")
        self._elapsed.setObjectName("tertiary")
        self._total = QLabel("0:00")
        self._total.setObjectName("tertiary")
        times.addWidget(self._elapsed)
        times.addStretch(1)
        times.addWidget(self._total)
        col.addLayout(times)
        col.addSpacing(12)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self._btn_folder = IconButton("folder", tooltip="Open folder")
        self._btn_file = IconButton("file", tooltip="Open files")
        self._btn_theme = IconButton("dot", tooltip="")
        self._btn_prev = IconButton("chevron_left", size=40, icon_size=20, tooltip="Previous")
        self._btn_play = IconButton("play", size=48, icon_size=24, tooltip="Play / pause (Space)")
        self._btn_next = IconButton("chevron_right", size=40, icon_size=20, tooltip="Next")
        for button in (self._btn_folder, self._btn_file, self._btn_theme, self._btn_prev, self._btn_play, self._btn_next):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._volume = LineSlider()
        self._volume.setFixedWidth(72)
        self._volume.set_value(self._audio.volume())
        self._volume.setToolTip("Volume (Up / Down)")

        controls.addWidget(self._btn_folder)
        controls.addWidget(self._btn_file)
        controls.addWidget(self._btn_theme)
        controls.addStretch(1)
        controls.addWidget(self._btn_prev)
        controls.addWidget(self._btn_play)
        controls.addWidget(self._btn_next)
        controls.addStretch(1)
        controls.addWidget(self._volume)
        col.addLayout(controls)
        col.addSpacing(16)

        self._list = QListWidget()
        self._list.setObjectName("trackList")
        self._list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        col.addWidget(self._list, 1)

        self._stack.addWidget(page)
        self._player_page = page

    def _make_empty(self) -> EmptyState:
        empty = EmptyState("folder", "No music loaded", "Drop files here or open a folder")
        empty.set_action("Open folder", self.open_folder)
        return empty

    def _wire(self) -> None:
        self._btn_folder.clicked.connect(self.open_folder)
        self._btn_file.clicked.connect(self.open_files)
        self._btn_theme.clicked.connect(self.next_theme)
        self._btn_prev.clicked.connect(self.previous_track)
        self._btn_next.clicked.connect(self.next_track)
        self._btn_play.clicked.connect(self.toggle_play)
        self._seek.moved.connect(self._on_seek_moved)
        self._volume.moved.connect(self._on_volume_moved)
        self._list.itemDoubleClicked.connect(self._on_item_activated)

        self._player.positionChanged.connect(self._on_position)
        self._player.durationChanged.connect(self._on_duration)
        self._player.playbackStateChanged.connect(self._on_state)
        self._player.mediaStatusChanged.connect(self._on_status)
        self._player.metaDataChanged.connect(self._on_metadata)
        self._player.errorOccurred.connect(self._on_error)

        QShortcut(QKeySequence("Space"), self, activated=self.toggle_play)
        QShortcut(QKeySequence("Right"), self, activated=self._seek_forward)
        QShortcut(QKeySequence("Left"), self, activated=self._seek_back)
        QShortcut(QKeySequence("Up"), self, activated=self._volume_up)
        QShortcut(QKeySequence("Down"), self, activated=self._volume_down)
        QShortcut(QKeySequence("N"), self, activated=self.next_track)
        QShortcut(QKeySequence("P"), self, activated=self.previous_track)
        QShortcut(QKeySequence("T"), self, activated=self.next_theme)
        QShortcut(QKeySequence("Shift+T"), self, activated=self.previous_theme)

    # ---- themes ----------------------------------------------------------

    def _apply_palette(self, name: str) -> None:
        theme.set_theme(name)
        app = QApplication.instance()
        if app is not None:
            theme.apply_theme(app)

    def set_theme(self, name: str, announce: bool = True) -> None:
        if name not in theme.THEMES:
            return
        self._apply_palette(name)
        self._settings.set("theme", name)
        # EmptyState bakes its icon color at construction, so rebuild it.
        index = self._stack.indexOf(self._empty)
        showing = self._stack.currentWidget() is self._empty
        self._stack.removeWidget(self._empty)
        self._empty.deleteLater()
        self._empty = self._make_empty()
        self._stack.insertWidget(index, self._empty)
        if showing:
            self._stack.setCurrentWidget(self._empty)
        for widget in self.findChildren(QWidget):
            widget.update()
        self._update_theme_tooltip()
        if announce:
            Toast.show_message(self, f"Theme: {name}")

    def _step_theme(self, step: int) -> None:
        names = theme.theme_names()
        current = names.index(theme.current_theme())
        self.set_theme(names[(current + step) % len(names)])

    def next_theme(self) -> None:
        self._step_theme(1)

    def previous_theme(self) -> None:
        self._step_theme(-1)

    def _update_theme_tooltip(self) -> None:
        self._btn_theme.setToolTip(f"Theme: {theme.current_theme()} (T / Shift+T)")

    # ---- loading ---------------------------------------------------------

    def open_folder(self) -> None:
        start = self._settings.get("last_dir", str(Path.home()), str)
        chosen = QFileDialog.getExistingDirectory(self, "Open folder", start)
        if chosen:
            self._settings.set("last_dir", chosen)
            self.load_paths([chosen])

    def open_files(self) -> None:
        start = self._settings.get("last_dir", str(Path.home()), str)
        patterns = " ".join(f"*{ext}" for ext in sorted(AUDIO_EXTENSIONS))
        chosen, _ = QFileDialog.getOpenFileNames(self, "Open files", start, f"Audio ({patterns})")
        if chosen:
            self._settings.set("last_dir", str(Path(chosen[0]).parent))
            self.load_paths(chosen)

    def load_paths(self, paths: list[str]) -> None:
        """Scan files/folders off the UI thread, then replace the queue."""
        if self._scan_job is not None:
            self._scan_job.cancel()
        wanted = list(paths)

        def job(ctx):
            return scan(wanted, ctx.check)

        self._scan_job = run_task(
            job, on_result=self._on_scanned, on_error=self._on_scan_error, owner=self
        )

    def _on_scanned(self, tracks: list[Path]) -> None:
        self._scan_job = None
        if not tracks:
            Toast.show_message(self, "No audio files found", kind="error")
            return
        self.set_queue(tracks)

    def _on_scan_error(self, message: str) -> None:
        self._scan_job = None
        Toast.show_message(self, message, kind="error")

    def set_queue(self, tracks: list[Path], autoplay: bool = True) -> None:
        self._queue.set_tracks(tracks)
        self._list.clear()
        for track in tracks:
            item = QListWidgetItem(track.stem)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self._list.addItem(item)
        self._stack.setCurrentWidget(self._player_page)
        self._play_current(autoplay)

    def _play_current(self, autoplay: bool = True) -> None:
        track = self._queue.current
        if track is None:
            self._player.stop()
            return
        self._list.setCurrentRow(self._queue.index)
        self._title.setText(track.stem)
        self._artist.setText(track.parent.name)
        self._player.setSource(QUrl.fromLocalFile(str(track)))
        if autoplay:
            self._player.play()

    # ---- transport -------------------------------------------------------

    def toggle_play(self) -> None:
        if self._queue.current is None:
            return
        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def next_track(self) -> None:
        if self._queue.next() is not None:
            self._play_current()

    def previous_track(self) -> None:
        if self._queue.current is None:
            return
        if self._player.position() > RESTART_THRESHOLD_MS:
            self._player.setPosition(0)
        elif self._queue.previous() is not None:
            self._play_current()
        else:
            self._player.setPosition(0)

    def _seek_forward(self) -> None:
        self._player.setPosition(min(self._duration, self._player.position() + SEEK_STEP_MS))

    def _seek_back(self) -> None:
        self._player.setPosition(max(0, self._player.position() - SEEK_STEP_MS))

    def _volume_up(self) -> None:
        self._set_volume(self._audio.volume() + VOLUME_STEP)

    def _volume_down(self) -> None:
        self._set_volume(self._audio.volume() - VOLUME_STEP)

    def _set_volume(self, value: float) -> None:
        value = min(1.0, max(0.0, value))
        self._audio.setVolume(value)
        self._volume.set_value(value)

    # ---- user input on widgets ------------------------------------------

    def _on_seek_moved(self, fraction: float) -> None:
        if self._duration > 0:
            target = int(fraction * self._duration)
            self._player.setPosition(target)
            self._elapsed.setText(format_ms(target))

    def _on_volume_moved(self, value: float) -> None:
        self._audio.setVolume(value)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        if self._queue.select(self._list.row(item)) is not None:
            self._play_current()

    # ---- player events ---------------------------------------------------

    def _on_position(self, position: int) -> None:
        if self._seek.is_dragging():
            return
        self._elapsed.setText(format_ms(position))
        if self._duration > 0:
            self._seek.set_value(position / self._duration)

    def _on_duration(self, duration: int) -> None:
        self._duration = max(0, duration)
        self._total.setText(format_ms(self._duration))
        self._sync_controls()

    def _on_state(self, _state) -> None:
        self._sync_controls()

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self._queue.next() is not None:
                self._play_current()
            else:
                self._player.stop()
                self._seek.set_value(0.0)

    def _on_metadata(self) -> None:
        meta = self._player.metaData()
        title = self._text_of(meta.value(QMediaMetaData.Key.Title))
        artist = self._text_of(meta.value(QMediaMetaData.Key.ContributingArtist))
        if title:
            self._title.setText(title)
        if artist:
            self._artist.setText(artist)

    def _on_error(self, _error, message: str) -> None:
        Toast.show_message(self, message or "Cannot play this file", kind="error")
        self.next_track()

    @staticmethod
    def _text_of(value) -> str:
        if isinstance(value, (list, tuple)):
            return ", ".join(str(v) for v in value if v)
        return str(value).strip() if value else ""

    def _sync_controls(self) -> None:
        has_track = self._queue.current is not None
        playing = self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self._btn_play.set_icon_name("pause" if playing else "play")
        for widget in (self._btn_play, self._btn_prev, self._btn_next):
            widget.setEnabled(has_track)
        self._seek.setEnabled(has_track and self._duration > 0)

    # ---- drag and drop ---------------------------------------------------

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.load_paths(paths)
            event.acceptProposedAction()

    # ---- lifecycle -------------------------------------------------------

    def closeEvent(self, event) -> None:  # noqa: N802
        self._settings.set("volume", self._audio.volume())
        self._player.stop()
        super().closeEvent(event)
