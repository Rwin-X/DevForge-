"""Small form helpers used by the views."""
from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QFormLayout, QHeaderView, QLabel,
                             QStyledItemDelegate, QTableWidget, QTableWidgetItem)

from ..core.i18n import digits, fmt_cell, header_text, parse_number, tr, tr_label
from .widgets import Card

RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


def pct_spin(maximum: float = 100.0, minimum: float = 0.0) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(minimum, maximum)
    s.setDecimals(1)
    s.setSingleStep(0.5)
    s.setSuffix(" %")
    return s


class FormCard(Card):
    """Card with a heading and a label/field form; labels follow the language."""

    def __init__(self, title_key: str) -> None:
        super().__init__()
        self.title_key = title_key
        self.title = QLabel()
        self.title.setObjectName("heading")
        self.body.addWidget(self.title)
        self.form = QFormLayout()
        self.form.setVerticalSpacing(8)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.body.addLayout(self.form)
        self._rows: list = []

    def add(self, key: str, widget):
        label = QLabel()
        self.form.addRow(label, widget)
        self._rows.append((key, label))
        return widget

    def retranslate(self, lang: str) -> None:
        self.title.setText(tr(self.title_key, lang))
        for key, label in self._rows:
            label.setText(tr(key, lang))


class Tile(Card):
    """Caption plus a large value."""

    def __init__(self, caption_key: str) -> None:
        super().__init__(padding=(14, 12, 14, 12), spacing=4)
        self.caption_key = caption_key
        self.caption = QLabel()
        self.caption.setObjectName("tertiary")
        self.caption.setWordWrap(True)
        self.value = QLabel("-")
        self.value.setObjectName("statValue")
        self.body.addWidget(self.caption)
        self.body.addWidget(self.value)

    def retranslate(self, lang: str) -> None:
        self.caption.setText(tr(self.caption_key, lang))

    def set_value(self, text: str) -> None:
        self.value.setText(text)


class ChoiceDelegate(QStyledItemDelegate):
    """Combo box editor; the stored value is the choice key (UserRole), the cell shows its label."""

    def __init__(self, table: "EditableTable", name: str) -> None:
        super().__init__(table)
        self.table = table
        self.name = name

    def createEditor(self, parent, option, index):
        box = QComboBox(parent)
        for key, label in self.table.choices.get(self.name, []):
            box.addItem(label, key)
        box.currentIndexChanged.connect(self._commit)
        return box

    def _commit(self, *_args) -> None:
        editor = self.sender()
        if editor is not None:
            self.commitData.emit(editor)

    def setEditorData(self, editor, index) -> None:
        editor.blockSignals(True)
        editor.setCurrentIndex(max(0, editor.findData(index.data(Qt.ItemDataRole.UserRole))))
        editor.blockSignals(False)

    def setModelData(self, editor, model, index) -> None:
        model.setData(index, editor.currentData(), Qt.ItemDataRole.UserRole)
        model.setData(index, editor.currentText(), Qt.ItemDataRole.DisplayRole)


class EditableTable(QTableWidget):
    """A few hundred rows at most.

    kinds per column: 'text', 'num', 'int', 'pct' (stored as fraction, shown as percent),
    or 'choice:<name>' (see set_choices).
    """

    edited = pyqtSignal()

    def __init__(self, kinds: list) -> None:
        super().__init__(0, len(kinds))
        self.kinds = kinds
        self.lang = "en"
        self.choices: dict = {}
        self._loading = False
        for c, kind in enumerate(kinds):
            if kind.startswith("choice:"):
                self.setItemDelegateForColumn(c, ChoiceDelegate(self, kind[7:]))
        self.verticalHeader().setVisible(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        header.resizeSection(0, 230)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.itemChanged.connect(self._item_changed)

    def set_headers(self, labels: list) -> None:
        self.setHorizontalHeaderLabels(labels)

    def set_choices(self, name: str, choices: list) -> None:
        """choices: [(key, label)]; relabels existing cells (language change)."""
        self.choices[name] = choices
        labels = dict(choices)
        self._loading = True
        for c, kind in enumerate(self.kinds):
            if kind == f"choice:{name}":
                for r in range(self.rowCount()):
                    item = self.item(r, c)
                    if item is not None:
                        item.setText(labels.get(item.data(Qt.ItemDataRole.UserRole), item.text()))
        self._loading = False

    def _text(self, kind: str, value) -> str:
        if kind == "text":
            return str(value)
        v = float(value) * (100.0 if kind == "pct" else 1.0)
        s = f"{v:.2f}".rstrip("0").rstrip(".")
        return digits(s if s not in ("", "-0") else "0", self.lang)

    def _append(self, row: list) -> None:
        r = self.rowCount()
        self.insertRow(r)
        for c, (kind, value) in enumerate(zip(self.kinds, row)):
            if kind.startswith("choice:"):
                labels = dict(self.choices.get(kind[7:], []))
                item = QTableWidgetItem(labels.get(value, str(value)))
                item.setData(Qt.ItemDataRole.UserRole, value)
            else:
                item = QTableWidgetItem(self._text(kind, value))
                if kind != "text":
                    item.setTextAlignment(RIGHT)
            self.setItem(r, c, item)

    def set_rows(self, rows: list, lang: str) -> None:
        self.lang = lang
        self._loading = True
        self.setRowCount(0)
        for row in rows:
            self._append(row)
        self._loading = False

    def add_blank(self, defaults: list) -> None:
        self._loading = True
        self._append(defaults)
        self._loading = False
        self.edited.emit()

    def remove_current(self) -> None:
        r = self.currentRow()
        if r >= 0:
            self.removeRow(r)
            self.edited.emit()

    def values(self) -> list:
        out = []
        for r in range(self.rowCount()):
            row = []
            for c, kind in enumerate(self.kinds):
                item = self.item(r, c)
                text = item.text() if item else ""
                if kind == "text":
                    row.append(text.strip())
                elif kind.startswith("choice:"):
                    key = item.data(Qt.ItemDataRole.UserRole) if item else None
                    row.append(key if key is not None else (self.choices.get(kind[7:]) or [("", "")])[0][0])
                else:
                    try:
                        v = parse_number(text)
                    except ValueError:
                        v = 0.0
                    row.append(int(v) if kind == "int" else (v / 100.0 if kind == "pct" else v))
            out.append(row)
        return out

    def _item_changed(self, _item) -> None:
        if not self._loading:
            self.edited.emit()


def fill_table(table: QTableWidget, headers: list, rows: list, lang: str) -> None:
    """Render study-style rows: rows = [(label, values, fmt, bold)]; headers per header_text."""
    table.setUpdatesEnabled(False)
    mode = QHeaderView.ResizeMode.Stretch if len(headers) <= 6 else QHeaderView.ResizeMode.Interactive
    table.horizontalHeader().setSectionResizeMode(mode)
    table.setRowCount(len(rows))
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels([header_text(h, lang) for h in headers])
    table.setVerticalHeaderLabels([tr_label(label, lang) for label, _v, _f, _b in rows])
    bold = QFont(table.font())
    bold.setBold(True)
    for i, (_label, values, fmt, is_bold) in enumerate(rows):
        for j, v in enumerate(values):
            item = QTableWidgetItem(fmt_cell(v, fmt[j] if isinstance(fmt, list) else fmt, lang))
            item.setTextAlignment(RIGHT)
            if is_bold:
                item.setFont(bold)
            table.setItem(i, j, item)
        if is_bold:
            vh = table.verticalHeaderItem(i)
            if vh is not None:
                vh.setFont(bold)
    table.setUpdatesEnabled(True)
