"""Main window: open a text file, search it, sort the matches."""

from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ..core.loader import LoadError, load_text_file
from ..core.search import InvalidPattern, SearchOptions, SortKey, search_lines, split_lines
from . import theme
from .frameless import FramelessWindow
from .icons import IconButton
from .models import Column, build_table
from .widgets import Card, EmptyState, SearchField, StatTile, Toast, Toggle
from .workers import run_task

SORT_LABELS: dict[SortKey, str] = {
    SortKey.LINE_NUMBER: "Line number",
    SortKey.LINE_LENGTH: "Line length",
    SortKey.MATCH_COUNT: "Matches per line",
    SortKey.ALPHABETICAL: "Alphabetical",
}

COLUMNS = [
    Column("line_number", "Line", width=70, right=True, mono=True),
    Column("match_count", "Matches", width=70, right=True),
    Column("line_text", "Text", mono=True),
]


def _row_from_result(result) -> dict:
    return {
        "line_number": result.line_number,
        "match_count": result.match_count,
        "line_text": result.line_text,
    }


class MainWindow(FramelessWindow):
    def __init__(self) -> None:
        super().__init__("Text Search")
        self.setMinimumSize(760, 480)

        self._loaded_path: Path | None = None
        self._loaded_lines: list[str] = []
        self._job = None

        root = QWidget()
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        row.addWidget(self._build_sidebar())
        row.addWidget(self._build_results_area(), 1)

        self.set_content(root)
        self._update_empty_state()

    # -- sidebar --------------------------------------------------------

    def _build_sidebar(self) -> QWidget:
        panel = QWidget()
        panel.setFixedWidth(280)
        col = QVBoxLayout(panel)
        col.setContentsMargins(14, 14, 14, 14)
        col.setSpacing(12)

        col.addWidget(self._build_file_card())
        col.addWidget(self._build_search_card())
        col.addWidget(self._build_sort_card())
        col.addStretch(1)
        return panel

    def _build_file_card(self) -> Card:
        card = Card()
        heading = QLabel("File")
        heading.setObjectName("heading")
        card.body.addWidget(heading)

        self._file_label = QLabel("No file open")
        self._file_label.setObjectName("tertiary")
        self._file_label.setWordWrap(True)
        card.body.addWidget(self._file_label)

        open_btn = IconButton("folder", size=32, icon_size=16, tooltip="Open text file")
        open_btn.clicked.connect(self._on_open_file)
        row = QHBoxLayout()
        row.addWidget(open_btn)
        row.addStretch(1)
        card.body.addLayout(row)
        return card

    def _build_search_card(self) -> Card:
        card = Card()
        heading = QLabel("Search")
        heading.setObjectName("heading")
        card.body.addWidget(heading)

        self._query_field = SearchField("Type to search\u2026")
        self._query_field.textChanged.connect(self._on_query_changed)
        card.body.addWidget(self._query_field)

        self._case_toggle = self._add_toggle_row(card, "Case sensitive")
        self._word_toggle = self._add_toggle_row(card, "Whole word")
        self._regex_toggle = self._add_toggle_row(card, "Regex")

        self._case_toggle.toggled.connect(self._on_options_changed)
        self._word_toggle.toggled.connect(self._on_options_changed)
        self._regex_toggle.toggled.connect(self._on_options_changed)
        return card

    def _add_toggle_row(self, card: Card, label: str) -> Toggle:
        row = QHBoxLayout()
        text = QLabel(label)
        text.setObjectName("secondary")
        toggle = Toggle()
        row.addWidget(text)
        row.addStretch(1)
        row.addWidget(toggle)
        card.body.addLayout(row)
        return toggle

    def _build_sort_card(self) -> Card:
        card = Card()
        heading = QLabel("Sort results")
        heading.setObjectName("heading")
        card.body.addWidget(heading)

        self._sort_combo = QComboBox()
        for key in SortKey:
            self._sort_combo.addItem(SORT_LABELS[key], key)
        self._sort_combo.currentIndexChanged.connect(self._on_options_changed)
        card.body.addWidget(self._sort_combo)

        direction_row = QHBoxLayout()
        self._asc_radio = QRadioButton("Ascending")
        self._desc_radio = QRadioButton("Descending")
        self._asc_radio.setChecked(True)
        group = QButtonGroup(card)
        group.addButton(self._asc_radio)
        group.addButton(self._desc_radio)
        self._direction_group = group
        direction_row.addWidget(self._asc_radio)
        direction_row.addWidget(self._desc_radio)
        card.body.addLayout(direction_row)

        self._asc_radio.toggled.connect(self._on_options_changed)
        return card

    # -- results area -----------------------------------------------------

    def _build_results_area(self) -> QWidget:
        panel = QWidget()
        col = QVBoxLayout(panel)
        col.setContentsMargins(14, 14, 14, 14)
        col.setSpacing(12)

        stats_row = QHBoxLayout()
        self._matches_tile = StatTile("Matching lines", "-")
        self._time_tile = StatTile("Search time", "-")
        stats_row.addWidget(self._matches_tile)
        stats_row.addWidget(self._time_tile)
        stats_row.addStretch(1)
        col.addLayout(stats_row)

        self._view, self._model, self._proxy = build_table(COLUMNS, row_height=28)
        col.addWidget(self._view, 1)

        self._empty_state = EmptyState(
            "search",
            "No results yet",
            "Open a text file and type a query to search it.",
        )
        col.addWidget(self._empty_state, 1)

        self._stack_target = panel
        return panel

    def _update_empty_state(self) -> None:
        has_rows = self._model.rowCount() > 0
        self._view.setVisible(has_rows)
        self._empty_state.setVisible(not has_rows)

    # -- actions ----------------------------------------------------------

    def _on_open_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self, "Open text file", "", "Text files (*.txt *.log *.md *.csv);;All files (*)"
        )
        if not path_str:
            return

        path = Path(path_str)
        try:
            text = load_text_file(path)
        except LoadError as exc:
            Toast.show_message(self, str(exc), kind="error")
            return

        self._loaded_path = path
        self._loaded_lines = split_lines(text)
        self._file_label.setText(f"{path.name} ({len(self._loaded_lines)} lines)")
        self._run_search()

    def _on_query_changed(self, _text: str) -> None:
        self._run_search()

    def _on_options_changed(self, *_args) -> None:
        self._run_search()

    def _current_options(self) -> SearchOptions:
        sort_key = self._sort_combo.currentData()
        return SearchOptions(
            case_sensitive=self._case_toggle.isChecked(),
            whole_word=self._word_toggle.isChecked(),
            use_regex=self._regex_toggle.isChecked(),
            sort_key=sort_key if sort_key is not None else SortKey.LINE_NUMBER,
            sort_descending=self._desc_radio.isChecked(),
        )

    def _run_search(self) -> None:
        query = self._query_field.text()

        if not self._loaded_lines or not query:
            self._model.clear()
            self._matches_tile.set_value("-")
            self._time_tile.set_value("-")
            self._update_empty_state()
            return

        options = self._current_options()
        lines = self._loaded_lines
        started = time.perf_counter()

        def job(ctx):
            ctx.check()
            return search_lines(lines, query, options), time.perf_counter() - started

        self._job = run_task(job, on_result=self._on_search_result, on_error=self._on_search_error, owner=self)

    def _on_search_result(self, payload) -> None:
        results, elapsed = payload
        rows = [_row_from_result(r) for r in results]
        self._model.set_rows(rows)
        self._matches_tile.set_value(str(len(rows)))
        self._time_tile.set_value(f"{elapsed * 1000:.0f} ms")
        self._update_empty_state()

    def _on_search_error(self, message: str) -> None:
        if "InvalidPattern" in message:
            Toast.show_message(self, "Invalid regex pattern", kind="error")
        else:
            Toast.show_message(self, message, kind="error")
        self._model.clear()
        self._update_empty_state()
