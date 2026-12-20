"""Model/View table for large or live data. Rows are mappings or objects; columns pick fields."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PyQt6.QtGui import QFontDatabase
from PyQt6.QtWidgets import QAbstractItemView, QHeaderView, QTableView

RAW_ROLE = Qt.ItemDataRole.UserRole


@dataclass(frozen=True)
class Column:
    key: str
    title: str
    width: int | None = None
    right: bool = False  # right-align (numbers)
    mono: bool = False  # monospace font (ids, hashes, addresses)
    fmt: Callable[[Any], str] | None = None


def _get(row: Any, key: str) -> Any:
    return row.get(key) if isinstance(row, Mapping) else getattr(row, key, None)


class RowTableModel(QAbstractTableModel):
    """List-backed model. append_rows() inserts in one batch; max_rows trims from the top."""

    def __init__(self, columns: list[Column], rows: Iterable[Any] = (), max_rows: int | None = None, parent=None):
        super().__init__(parent)
        self.columns = columns
        self._rows: list[Any] = list(rows)
        self._max = max_rows
        self._mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        col = self.columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            value = _get(self._rows[index.row()], col.key)
            if value is None:
                return ""
            return col.fmt(value) if col.fmt else str(value)
        if role == RAW_ROLE:
            return _get(self._rows[index.row()], col.key)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = Qt.AlignmentFlag.AlignRight if col.right else Qt.AlignmentFlag.AlignLeft
            return int(side | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.FontRole and col.mono:
            return self._mono
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self.columns[section].title
        if role == Qt.ItemDataRole.TextAlignmentRole:  # header aligns with its column
            side = Qt.AlignmentFlag.AlignRight if self.columns[section].right else Qt.AlignmentFlag.AlignLeft
            return int(side | Qt.AlignmentFlag.AlignVCenter)
        return None

    def row_at(self, row: int) -> Any:
        return self._rows[row]

    def set_rows(self, rows: Iterable[Any]) -> None:
        self.beginResetModel()
        self._rows = list(rows)
        self.endResetModel()

    def clear(self) -> None:
        self.set_rows(())

    def append_rows(self, rows: list[Any]) -> None:
        if not rows:
            return
        if self._max is not None and len(rows) > self._max:
            rows = rows[-self._max:]
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        self._rows.extend(rows)
        self.endInsertRows()
        if self._max is not None and len(self._rows) > self._max:
            excess = len(self._rows) - self._max
            self.beginRemoveRows(QModelIndex(), 0, excess - 1)
            del self._rows[:excess]
            self.endRemoveRows()


class FilterSortProxy(QSortFilterProxyModel):
    """Case-insensitive substring filter over all columns; sorts by raw values."""

    def __init__(self, source: RowTableModel, dynamic: bool = True, parent=None):
        super().__init__(parent)
        self.setSourceModel(source)
        self.setSortRole(RAW_ROLE)
        self.setFilterKeyColumn(-1)
        self.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        # For fast live streams pass dynamic=False and call invalidate() on a timer instead.
        self.setDynamicSortFilter(dynamic)

    def set_query(self, text: str) -> None:
        self.setFilterFixedString(text)


def build_table(columns: list[Column], *, max_rows: int | None = None, dynamic: bool = True,
                row_height: int = 30) -> tuple[QTableView, RowTableModel, FilterSortProxy]:
    """Return (view, model, proxy). Feed the model; point SearchField.textChanged at proxy.set_query."""
    model = RowTableModel(columns, max_rows=max_rows)
    proxy = FilterSortProxy(model, dynamic=dynamic)
    view = QTableView()
    view.setModel(proxy)
    view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.setShowGrid(False)
    view.setSortingEnabled(True)
    view.sortByColumn(-1, Qt.SortOrder.AscendingOrder)  # start unsorted; the user chooses
    view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    view.verticalHeader().setVisible(False)
    view.verticalHeader().setDefaultSectionSize(row_height)
    view.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    header = view.horizontalHeader()
    header.setStretchLastSection(True)
    header.setHighlightSections(False)
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    for i, col in enumerate(columns):
        if col.width:
            view.setColumnWidth(i, col.width)
    return view, model, proxy
