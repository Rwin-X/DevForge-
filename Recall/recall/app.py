import sys
from pathlib import Path

from PyQt6.QtCore import QStandardPaths, Qt
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QPushButton, QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .charts import Forecast, Heatmap
from .core import Store
from .ui import theme
from .ui.dialogs import confirm, prompt
from .ui.frameless import FramelessWindow
from .ui.widgets import SearchField, SidebarNav, StatTile, Toast

PAGES = ["dashboard", "study", "cards"]


def button(text, slot, row, primary=False):
    widget = QPushButton(text)
    widget.clicked.connect(slot)
    if primary:
        widget.setObjectName("primary")
    row.addWidget(widget)
    return widget


class MainWindow(FramelessWindow):
    def __init__(self, store):
        super().__init__("Recall")
        self.resize(1000, 700)
        self.store, self.queue, self.editing = store, [], None
        page = QWidget()
        outer = QHBoxLayout(page)
        self.nav = SidebarNav()
        for key, icon in zip(PAGES, ("dot", "play", "file")):
            self.nav.add_item(key, icon, key.title())
        outer.addWidget(self.nav)
        main = QVBoxLayout()
        outer.addLayout(main, 1)
        top = QHBoxLayout()
        self.deck = QComboBox()
        top.addWidget(self.deck, 1)
        button("New deck", self.new_deck, top)
        button("Delete deck", self.drop_deck, top)
        button("Import CSV", self.import_csv, top)
        button("Export CSV", self.export_csv, top)
        main.addLayout(top)
        self.stack = QStackedWidget()
        main.addWidget(self.stack)
        for build in (self.build_dashboard, self.build_study, self.build_cards):
            view = QWidget()
            build(QVBoxLayout(view))
            self.stack.addWidget(view)
        self.set_content(page)
        self.deck.currentIndexChanged.connect(self.refresh)
        self.nav.changed.connect(self.switch)
        self.reload_decks()
        self.nav.set_current("dashboard")

    def build_dashboard(self, box):
        row = QHBoxLayout()
        self.tiles = {}
        for key, label in (("due", "Due today"), ("cards", "Total cards"), ("streak", "Day streak"),
                           ("recall", "Recall rate")):
            self.tiles[key] = StatTile(label, "-")
            row.addWidget(self.tiles[key])
        box.addLayout(row)
        self.forecast, self.heatmap = Forecast(), Heatmap()
        for title, chart in (("Next 7 days, all decks", self.forecast), ("Reviews, last 26 weeks", self.heatmap)):
            box.addWidget(QLabel(title))
            box.addWidget(chart, 1)

    def build_study(self, box):
        self.left = QLabel()
        self.left.setObjectName("secondary")
        self.face = QLabel()
        self.face.setTextFormat(Qt.TextFormat.PlainText)
        self.face.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.face.setWordWrap(True)
        self.face.setStyleSheet("font-size: 28px;")
        box.addWidget(self.left)
        box.addWidget(self.face, 1)
        row = QHBoxLayout()
        self.flip = button("Show answer (Space)", self.reveal, row, True)
        self.flip.setShortcut("Space")
        self.grades = []
        for i, name in enumerate(("Again", "Hard", "Good", "Easy")):
            grade = button(f"{name} ({i + 1})", self.grade, row)
            grade.setProperty("grade", i)
            grade.setShortcut(str(i + 1))
            self.grades.append(grade)
        box.addLayout(row)

    def build_cards(self, box):
        self.search = SearchField("Search cards")
        self.search.textChanged.connect(self.fill_cards)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Front", "Back", "Due", "Interval (days)"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.itemSelectionChanged.connect(self.select)
        self.front, self.back = QLineEdit(), QLineEdit()
        self.front.setPlaceholderText("Front")
        self.back.setPlaceholderText("Back")
        self.back.returnPressed.connect(self.save)
        row = QHBoxLayout()
        row.addWidget(self.front)
        row.addWidget(self.back)
        button("Save", self.save, row, True)
        button("New", self.blank, row)
        button("Delete", self.drop_card, row)
        box.addWidget(self.search)
        box.addWidget(self.table)
        box.addLayout(row)

    def toast(self, text, kind="info"):
        Toast.show_message(self, text, kind=kind)

    def switch(self, key):
        self.stack.setCurrentIndex(PAGES.index(key))
        self.refresh()

    def reload_decks(self, select=None):
        self.deck.blockSignals(True)
        self.deck.clear()
        for deck, name in self.store.decks():
            self.deck.addItem(name, deck)
        if select:
            self.deck.setCurrentIndex(self.deck.findData(select))
        self.deck.blockSignals(False)
        self.refresh()

    def refresh(self, *_):
        data = self.store.summary()
        for key, tile in self.tiles.items():
            value = data[key]
            if key == "recall":
                value = "-" if value is None else f"{value:.0%}"
            tile.set_value(str(value))
        self.forecast.data, self.heatmap.data = data["forecast"], self.store.history()
        self.forecast.update()
        self.heatmap.update()
        self.queue = self.store.due(self.deck.currentData())
        self.show_front()
        self.blank()
        self.fill_cards()

    def show_front(self):
        self.left.setText(f"{len(self.queue)} due in this deck")
        self.face.setText(self.queue[0][1] if self.queue else "Nothing due. Add cards or come back later.")
        self.flip.setVisible(bool(self.queue))
        for grade in self.grades:
            grade.hide()

    def reveal(self):
        self.face.setText(f"{self.queue[0][1]}\n\n{self.queue[0][2]}")
        self.flip.hide()
        for grade in self.grades:
            grade.show()

    def grade(self):
        value = self.sender().property("grade")
        card = self.queue.pop(0)
        self.store.review(card[0], value)
        if value == 0:
            self.queue.append(card)
        self.show_front()

    def fill_cards(self, *_):
        rows = self.store.cards(self.deck.currentData(), self.search.text())
        self.table.setRowCount(len(rows))
        for r, (card, *cells) in enumerate(rows):
            for c, value in enumerate(cells):
                item = QTableWidgetItem(str(value))
                item.setData(Qt.ItemDataRole.UserRole, card)
                self.table.setItem(r, c, item)

    def select(self):
        row = self.table.currentRow()
        if row >= 0 and self.table.selectedItems():
            self.editing = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
            self.front.setText(self.table.item(row, 0).text())
            self.back.setText(self.table.item(row, 1).text())

    def blank(self):
        self.editing = None
        self.table.clearSelection()
        self.front.clear()
        self.back.clear()

    def save(self):
        front, back = self.front.text().strip(), self.back.text().strip()
        if not (self.deck.currentData() and front and back):
            self.toast("A deck, front and back are required", "error")
            return
        self.store.save_card(self.deck.currentData(), front, back, self.editing)
        self.refresh()
        self.front.setFocus()

    def drop_card(self):
        if self.editing and confirm(self, "Delete card", self.front.text(), ok="Delete", danger=True):
            self.store.delete_card(self.editing)
            self.refresh()

    def new_deck(self):
        name = (prompt(self, "New deck", "Name") or "").strip()
        if name:
            self.reload_decks(self.store.add_deck(name))

    def drop_deck(self):
        if self.deck.currentData() and confirm(self, "Delete deck and all its cards", self.deck.currentText(),
                                               ok="Delete", danger=True):
            self.store.delete_deck(self.deck.currentData())
            self.reload_decks()

    def import_csv(self):
        if not self.deck.currentData():
            self.toast("Create a deck first", "error")
            return
        path, _ = QFileDialog.getOpenFileName(self, "Import CSV (front, back)", "", "CSV (*.csv)")
        if path:
            try:
                count = self.store.import_csv(self.deck.currentData(), path)
            except (OSError, ValueError) as error:
                self.toast(str(error), "error")
                return
            self.refresh()
            self.toast(f"Cards imported: {count}")

    def export_csv(self):
        if not self.deck.currentData():
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV", "deck.csv", "CSV (*.csv)")
        if path:
            try:
                self.store.export_csv(self.deck.currentData(), path)
                self.toast("Deck exported")
            except OSError as error:
                self.toast(str(error), "error")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Recall")
    theme.apply_theme(app)
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    window = MainWindow(Store(folder / "recall.db"))
    window.show()
    sys.exit(app.exec())
