from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from clipvault.core.history import ClipEntry, ClipHistory, MAX_UNPINNED_DEFAULT
from clipvault.ui.dialogs import confirm, prompt
from clipvault.ui.entry_row import EntryRow
from clipvault.ui.frameless import FramelessWindow
from clipvault.ui.icons import IconButton
from clipvault.ui.settings import Settings
from clipvault.ui.widgets import Card, EmptyState, SearchField, Toast

def _retire_widget(widget: QWidget) -> None:
    """Safely tear down a widget (and every descendant) that's being
    replaced during a list rebuild.

    deleteLater() only *schedules* C++ destruction for the next event-loop
    pass -- it does not stop Qt from dispatching paint/resize events to
    the widget in the meantime. A grandchild deep in the hierarchy (e.g.
    an IconButton nested inside this row's layout) can still have a paint
    event queued against it; when that event fires after the row's own
    hide()/setParent(None) but before the deferred delete actually runs,
    PyQt6 raises "wrapped C/C++ object has been deleted" from inside Qt's
    own event dispatch, which corrupts the stack badly enough to
    segfault the interpreter rather than just failing the operation.

    setUpdatesEnabled(False) on every widget in the subtree blocks further
    paint events at the Qt level (not just Python-side), so nothing can
    reach a widget after this point regardless of what's still queued.
    Combined with hide() + setParent(None) to detach it from the visible
    tree immediately, this makes the whole subtree inert before
    deleteLater() ever gets a chance to run.
    """
    for child in widget.findChildren(QWidget):
        child.setUpdatesEnabled(False)
    widget.setUpdatesEnabled(False)
    widget.hide()
    widget.setParent(None)
    widget.deleteLater()


_DATA_DIR = Path.home() / ".clipvault"
_HISTORY_FILE = _DATA_DIR / "history.json"
_SETTINGS_PATH = None  # None -> Settings' normal per-OS user-config location;
                       # tests monkeypatch this to a tmp_path INI file so a
                       # paused/geometry value saved by one test's window
                       # can never leak into another test's fresh window.
_POLL_INTERVAL_MS = 500
_AUTOSAVE_INTERVAL_MS = 10_000


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__(title="ClipVault")
        self._settings = Settings("ClipVault", path=_SETTINGS_PATH)
        max_unpinned = self._settings.get("max_unpinned", MAX_UNPINNED_DEFAULT, int)
        self._history = ClipHistory.load(_HISTORY_FILE, max_unpinned=max_unpinned)
        self._clipboard = QGuiApplication.clipboard()
        self._last_seen_text = ""
        self._monitoring = True
        self._search_query = ""
        self._dirty = False

        self._build_ui()
        self._restore_state()
        self._refresh_list()
        self._prime_last_seen()

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll_clipboard)
        self._poll_timer.start(_POLL_INTERVAL_MS)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._autosave)
        self._autosave_timer.start(_AUTOSAVE_INTERVAL_MS)

    # -- UI construction ---------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout()
        root.setSpacing(12)

        root.addWidget(self._build_toolbar())
        root.addWidget(self._build_list_card(), stretch=1)

        container = QWidget()
        container.setLayout(root)
        self.set_content(container)
        self.resize(560, 680)

    def _build_toolbar(self) -> QWidget:
        card = Card(padding=(14, 12, 14, 12), spacing=8)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self._search = SearchField("Search clipboard history\u2026")
        self._search.textChanged.connect(self._on_search_changed)
        top_row.addWidget(self._search, stretch=1)

        self._monitor_btn = IconButton(
            "pause", size=32, icon_size=16, tooltip="Pause monitoring", checkable=True,
        )
        self._monitor_btn.clicked.connect(self._on_monitor_toggled)
        top_row.addWidget(self._monitor_btn)

        card.body.addLayout(top_row)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(8)

        self._status_label = QLabel("")
        self._status_label.setObjectName("tertiary")
        bottom_row.addWidget(self._status_label, stretch=1)

        clear_btn = QPushButton("Clear unpinned")
        clear_btn.clicked.connect(self._on_clear_unpinned_clicked)
        bottom_row.addWidget(clear_btn)

        card.body.addLayout(bottom_row)
        return card

    def _build_list_card(self) -> QWidget:
        card = Card(padding=(14, 12, 14, 12), spacing=6)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        self._list_container = QWidget()
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(2)
        self._list_layout.addStretch(1)

        self._scroll.setWidget(self._list_container)
        card.body.addWidget(self._scroll, stretch=1)

        self._empty_state = EmptyState(
            "copy",
            "No clipboard history yet",
            "Copy some text anywhere and it will show up here.",
        )
        card.body.addWidget(self._empty_state)
        self._scroll.hide()

        return card

    # -- state persistence ---------------------------------------------------

    def _restore_state(self) -> None:
        self._settings.restore_geometry(self)
        paused = self._settings.get("monitoring_paused", False, bool)
        if paused:
            self._monitor_btn.setChecked(True)
            self._set_monitoring(False)

    def closeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        # Stop timers before anything else. Once this window starts
        # closing, a late timeout firing into _poll_clipboard or
        # _autosave would rebuild rows or touch settings on a widget
        # tree that's being torn down -- which is exactly how a stray
        # QTimer outlives its window and crashes later test/event-loop
        # activity elsewhere in the process.
        self._poll_timer.stop()
        self._autosave_timer.stop()
        self._settings.save_geometry(self)
        self._settings.set("monitoring_paused", not self._monitoring)
        self._settings.set("max_unpinned", self._history.max_unpinned)
        self._save_history()
        super().closeEvent(event)

    def _save_history(self) -> None:
        try:
            self._history.save(_HISTORY_FILE)
            self._dirty = False
        except OSError:
            pass  # best-effort; history still lives in memory this session

    def _autosave(self) -> None:
        if self._dirty:
            self._save_history()

    # -- clipboard monitoring ---------------------------------------------------

    def _prime_last_seen(self) -> None:
        # Don't treat whatever is already on the clipboard at launch as a
        # "new" copy event; only react to changes from here on.
        self._last_seen_text = self._clipboard.text()

    def _poll_clipboard(self) -> None:
        if not self._monitoring:
            return
        current = self._clipboard.text()
        if current == self._last_seen_text:
            return
        self._last_seen_text = current
        entry = self._history.add(current)
        if entry is not None:
            self._dirty = True
            self._refresh_list()

    def _on_monitor_toggled(self, checked: bool) -> None:
        self._set_monitoring(not checked)

    def _set_monitoring(self, on: bool) -> None:
        self._monitoring = on
        self._monitor_btn.set_icon_name("play" if not on else "pause")
        self._monitor_btn.setToolTip("Resume monitoring" if not on else "Pause monitoring")
        if on:
            self._prime_last_seen()

    # -- list rendering ---------------------------------------------------

    def _on_search_changed(self, text: str) -> None:
        self._search_query = text
        self._refresh_list()

    def _refresh_list(self) -> None:
        self._clear_rows()

        results = self._history.search(self._search_query)
        pinned = [e for e in results if e.pinned]
        unpinned = [e for e in results if not e.pinned]

        has_any = bool(pinned or unpinned)
        self._scroll.setVisible(has_any)
        self._empty_state.setVisible(not has_any)
        if not has_any:
            self._status_label.setText("")
            return

        insert_at = 0
        if pinned:
            insert_at = self._add_section_label("Pinned", insert_at)
            for entry in pinned:
                insert_at = self._add_row(entry, insert_at)
        if unpinned:
            insert_at = self._add_section_label("Recent", insert_at)
            for entry in unpinned:
                insert_at = self._add_row(entry, insert_at)

        total = len(self._history)
        shown = len(results)
        if self._search_query:
            self._status_label.setText(f"{shown} of {total} entries match")
        else:
            self._status_label.setText(f"{total} entries  \u00b7  {len(pinned)} pinned")

    def _add_section_label(self, text: str, index: int) -> int:
        label = QLabel(text.upper())
        label.setObjectName("tertiary")
        label.setContentsMargins(6, 8, 6, 2)
        self._list_layout.insertWidget(index, label)
        return index + 1

    def _add_row(self, entry: ClipEntry, index: int) -> int:
        row = EntryRow(entry)
        row.copy_clicked.connect(self._on_row_copy)
        row.pin_toggled.connect(self._on_row_pin_toggle)
        row.delete_clicked.connect(self._on_row_delete)
        row.label_clicked.connect(self._on_row_label)
        self._list_layout.insertWidget(index, row)
        return index + 1

    def _clear_rows(self) -> None:
        while self._list_layout.count() > 1:  # keep the trailing stretch
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                _retire_widget(widget)

    # -- row actions ---------------------------------------------------

    def _on_row_copy(self, entry_id: str) -> None:
        entry = self._history.find(entry_id)
        if entry is None:
            return
        self._last_seen_text = entry.text
        self._clipboard.setText(entry.text)
        Toast.show_message(self, "Copied to clipboard.", kind="info")

    def _on_row_pin_toggle(self, entry_id: str) -> None:
        result = self._history.toggle_pin(entry_id)
        if result is None:
            return
        self._dirty = True
        self._refresh_list()

    def _on_row_delete(self, entry_id: str) -> None:
        if self._history.remove(entry_id):
            self._dirty = True
            self._refresh_list()

    def _on_row_label(self, entry_id: str) -> None:
        entry = self._history.find(entry_id)
        if entry is None:
            return
        new_label = prompt(
            self, "Rename pinned entry", "Label", text=entry.label,
        )
        if new_label is None:
            return
        self._history.set_label(entry_id, new_label)
        self._dirty = True
        self._refresh_list()

    def _on_clear_unpinned_clicked(self) -> None:
        if len(self._history.unpinned()) == 0:
            return
        if not confirm(
            self,
            "Clear unpinned history",
            "This removes every unpinned clipboard entry. Pinned entries are kept. "
            "This can't be undone.",
            ok="Clear",
            danger=True,
        ):
            return
        removed = self._history.clear_unpinned()
        if removed:
            self._dirty = True
            self._save_history()
            self._refresh_list()
            Toast.show_message(self, f"Cleared {removed} entries.", kind="info")
