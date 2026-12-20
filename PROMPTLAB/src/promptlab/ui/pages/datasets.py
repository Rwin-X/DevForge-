"""Dataset Manager: reusable test datasets with import, export and validation."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QSignalBlocker, Qt
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
    QPushButton, QSplitter, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ...core.errors import PromptLabError
from ...core.services.dataset_io import CaseData
from ..common import Page, heading, hint, one_line, role_label
from ..dialogs import Dialog, confirm, prompt
from ..models import Column, build_table
from ..widgets import EmptyState, SearchField


class CaseDialog(Dialog):
    """Create or edit one test case."""

    def __init__(self, parent: QWidget, case: CaseData | None = None) -> None:
        super().__init__(parent, "Edit test case" if case else "Add test case", width=560)
        self.result_case: CaseData | None = None
        self.category = QLineEdit(case.category if case else "")
        self.category.setPlaceholderText("category (optional)")
        self.tags = QLineEdit(", ".join(case.tags) if case else "")
        self.tags.setPlaceholderText("tags, comma separated")
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Variable", "Value"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setMinimumHeight(150)
        for name, value in (case.input_variables.items() if case else [("", "")]):
            self._add_row(name, value)
        self.expected = QPlainTextEdit(case.expected_output or "" if case else "")
        self.expected.setPlaceholderText("Expected answer (optional; enables reference-based evaluation)")
        self.expected.setMaximumHeight(90)
        self.error = role_label("", "danger")
        self.error.hide()
        add = QPushButton("Add variable")
        add.clicked.connect(lambda: self._add_row("", ""))
        rem = QPushButton("Remove variable")
        rem.clicked.connect(self._remove_row)
        row = QHBoxLayout()
        row.addWidget(add)
        row.addWidget(rem)
        row.addStretch(1)
        holder = QWidget()
        col = QVBoxLayout(holder)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(8)
        for w in (self.category, self.tags, heading("Input variables", secondary=True), self.table):
            col.addWidget(w)
        col.addLayout(row)
        col.addWidget(heading("Expected output", secondary=True))
        col.addWidget(self.expected)
        col.addWidget(self.error)
        self.add_content(holder)
        self.add_button("Cancel", on_click=self.reject)
        self.add_button("Save", role="primary", on_click=self._submit, default=True)

    def _add_row(self, name: str, value: str) -> None:
        r = self.table.rowCount()
        self.table.insertRow(r)
        self.table.setItem(r, 0, QTableWidgetItem(name))
        self.table.setItem(r, 1, QTableWidgetItem(value))

    def _remove_row(self) -> None:
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def _submit(self) -> None:
        variables: dict[str, str] = {}
        for r in range(self.table.rowCount()):
            name = (self.table.item(r, 0).text() if self.table.item(r, 0) else "").strip()
            value = self.table.item(r, 1).text() if self.table.item(r, 1) else ""
            if not name and not value:
                continue
            if name in variables:
                self.error.setText(f"Variable '{name}' appears twice.")
                self.error.show()
                return
            variables[name] = value
        case = CaseData(variables, self.expected.toPlainText().strip() or None, self.category.text().strip(),
                        [t.strip() for t in self.tags.text().split(",") if t.strip()])
        from ...core.services.dataset_io import validate_case
        problems = validate_case(case)
        if problems:
            self.error.setText("; ".join(problems))
            self.error.show()
            return
        self.result_case = case
        self.accept()


class DatasetsPage(Page):
    KEY = "datasets"
    WATCH = ("datasets",)

    def __init__(self, ctx, state, parent=None) -> None:  # noqa: ANN001
        super().__init__(ctx, state, parent)
        self._dataset_id: int | None = None
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(split)

        left = QWidget()
        lcol = QVBoxLayout(left)
        lcol.setContentsMargins(16, 14, 8, 14)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_dataset_selected)
        btn_new = QPushButton("New dataset")
        btn_new.setObjectName("primary")
        btn_new.clicked.connect(self.new_dataset)
        self.btn_rename = QPushButton("Rename")
        self.btn_rename.clicked.connect(self.rename_dataset)
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.setObjectName("danger")
        self.btn_delete.clicked.connect(self.delete_dataset)
        self.btn_import = QPushButton("Import CSV / JSON")
        self.btn_import.clicked.connect(self.import_file)
        self.btn_export = QPushButton("Export")
        self.btn_export.clicked.connect(self.export_file)
        lcol.addWidget(btn_new)
        lcol.addWidget(self.list, 1)
        r1 = QHBoxLayout()
        r1.addWidget(self.btn_rename)
        r1.addWidget(self.btn_delete)
        lcol.addLayout(r1)
        lcol.addWidget(self.btn_import)
        lcol.addWidget(self.btn_export)
        lcol.addWidget(hint("CSV: input variables are columns; reserved columns are expected_output, category, tags and metadata. "
                            "JSON: a list of objects with input_variables, expected_output, category, tags, metadata."))
        split.addWidget(left)

        right = QWidget()
        rcol = QVBoxLayout(right)
        rcol.setContentsMargins(8, 14, 16, 14)
        top = QHBoxLayout()
        self.title = heading("No dataset selected")
        self.category_combo = QComboBox()
        self.category_combo.currentIndexChanged.connect(self._reload_cases)
        self.search = SearchField("Filter cases")
        top.addWidget(self.title, 1)
        top.addWidget(self.category_combo)
        top.addWidget(self.search)
        rcol.addLayout(top)
        self.view, self.model, self.proxy = build_table([
            Column("n", "#", 40, right=True), Column("category", "Category", 110), Column("inputs", "Input variables", 300),
            Column("expected", "Expected output", 240), Column("tags", "Tags", 110)])
        self.search.textChanged.connect(self.proxy.set_query)
        self.view.doubleClicked.connect(lambda _i: self.edit_case())
        self.empty = EmptyState("database", "No dataset selected", "Create a dataset or import a CSV or JSON file.")
        rcol.addWidget(self.view, 1)
        rcol.addWidget(self.empty, 1)
        buttons = QHBoxLayout()
        self.btn_add = QPushButton("Add case")
        self.btn_add.setObjectName("primary")
        self.btn_edit = QPushButton("Edit")
        self.btn_remove = QPushButton("Delete selected")
        self.btn_add.clicked.connect(self.add_case)
        self.btn_edit.clicked.connect(self.edit_case)
        self.btn_remove.clicked.connect(self.delete_cases)
        for b in (self.btn_add, self.btn_edit, self.btn_remove):
            buttons.addWidget(b)
        buttons.addStretch(1)
        rcol.addLayout(buttons)
        split.addWidget(right)
        split.setSizes([300, 900])
        self._set_enabled(False)

    # ---- state ----

    def _set_enabled(self, on: bool) -> None:
        for b in (self.btn_rename, self.btn_delete, self.btn_export, self.btn_add, self.btn_edit, self.btn_remove, self.category_combo, self.search):
            b.setEnabled(on)
        self.view.setVisible(on)
        self.empty.setVisible(not on)

    def refresh(self) -> None:
        keep = self._dataset_id
        with QSignalBlocker(self.list):
            self.list.clear()
            for d in self.ctx.datasets.list():
                item = QListWidgetItem(f"{d.name}{' [demo]' if d.is_demo else ''}   ({d.case_count})")
                item.setData(Qt.ItemDataRole.UserRole, d.id)
                self.list.addItem(item)
                if d.id == keep:
                    self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)  # emits currentItemChanged, which loads the dataset
        elif self.list.currentItem() is None:
            self._dataset_id = None
            self._set_enabled(False)
            self.title.setText("No dataset selected")
        else:
            self._load_dataset(self.list.currentItem().data(Qt.ItemDataRole.UserRole))

    def _on_dataset_selected(self, current: QListWidgetItem | None) -> None:
        if current is not None:
            self._load_dataset(current.data(Qt.ItemDataRole.UserRole))

    def _load_dataset(self, dataset_id: int) -> None:
        self._dataset_id = dataset_id
        info = self.ctx.datasets.get(dataset_id)
        self.title.setText(f"{info.name}   {info.case_count} cases")
        with QSignalBlocker(self.category_combo):
            keep = self.category_combo.currentData()
            self.category_combo.clear()
            self.category_combo.addItem("All categories", None)
            for c in self.ctx.datasets.categories(dataset_id):
                self.category_combo.addItem(c, c)
            self.category_combo.setCurrentIndex(max(self.category_combo.findData(keep), 0))
        self._set_enabled(True)
        self._reload_cases()

    def _reload_cases(self) -> None:
        if self._dataset_id is None:
            return
        cases = self.ctx.datasets.list_cases(self._dataset_id, category=self.category_combo.currentData())
        self.model.set_rows([{"id": c.id, "n": c.position, "category": c.category,
                              "inputs": one_line("; ".join(f"{k}={v}" for k, v in c.input_variables.items()), 120),
                              "expected": one_line(c.expected_output or "", 80), "tags": ", ".join(c.tags),
                              "_case": c} for c in cases])

    def _selected_cases(self):  # noqa: ANN202
        rows = {self.proxy.mapToSource(i).row() for i in self.view.selectionModel().selectedRows()}
        return [self.model.row_at(r)["_case"] for r in sorted(rows)]

    # ---- dataset actions ----

    def new_dataset(self) -> None:
        name = prompt(self, "New dataset", "Dataset name:", ok="Create")
        if not name:
            return
        try:
            info = self.ctx.datasets.create(name, project_id=self.state.current_project_id)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._dataset_id = info.id
        self.notify("datasets")

    def rename_dataset(self) -> None:
        if self._dataset_id is None:
            return
        info = self.ctx.datasets.get(self._dataset_id)
        name = prompt(self, "Rename dataset", "New name:", text=info.name, ok="Rename")
        if name:
            try:
                self.ctx.datasets.update(info.id, name, info.description)
            except PromptLabError as exc:
                self.fail(exc)
                return
            self.notify("datasets")

    def delete_dataset(self) -> None:
        if self._dataset_id is None:
            return
        info = self.ctx.datasets.get(self._dataset_id)
        if confirm(self, "Delete dataset", f"Delete '{info.name}' and its {info.case_count} test cases? Past experiment runs keep their recorded inputs.",
                   ok="Delete", danger=True):
            self.ctx.datasets.delete(info.id)
            self._dataset_id = None
            self.notify("datasets")

    # ---- case actions ----

    def add_case(self) -> None:
        if self._dataset_id is None:
            return
        dlg = CaseDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_case:
            try:
                self.ctx.datasets.add_case(self._dataset_id, dlg.result_case)
            except PromptLabError as exc:
                self.fail(exc)
                return
            self.notify("datasets")

    def edit_case(self) -> None:
        cases = self._selected_cases()
        if len(cases) != 1:
            self.toast("Select one case to edit", "info")
            return
        case = cases[0]
        dlg = CaseDialog(self, CaseData(case.input_variables, case.expected_output, case.category, case.tags, case.metadata))
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_case:
            dlg.result_case.metadata = case.metadata
            try:
                self.ctx.datasets.update_case(case.id, dlg.result_case)
            except PromptLabError as exc:
                self.fail(exc)
                return
            self.notify("datasets")

    def delete_cases(self) -> None:
        cases = self._selected_cases()
        if not cases:
            return
        if confirm(self, "Delete test cases", f"Delete {len(cases)} selected test case(s)?", ok="Delete", danger=True):
            self.ctx.datasets.delete_cases([c.id for c in cases])
            self.notify("datasets")

    # ---- import and export ----

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import dataset", "", "Datasets (*.csv *.json)")
        if not path:
            return
        self.run_bg(lambda _c: self.ctx.datasets.preview_import(Path(path)), on_result=lambda report: self._confirm_import(Path(path), report),
                    label="Reading file")

    def _confirm_import(self, path: Path, report) -> None:  # noqa: ANN001
        dlg = Dialog(self, "Import preview", width=560)
        target = self.ctx.datasets.get(self._dataset_id).name if self._dataset_id else f"a new dataset named '{path.stem}'"
        dlg.add_content(QLabel(f"{len(report.cases)} valid case(s) found; {len(report.issues)} problem(s). They will be added to {target}."))
        if report.issues:
            issues = QPlainTextEdit("\n".join(str(i) for i in report.issues[:200]))
            issues.setReadOnly(True)
            issues.setMinimumHeight(140)
            dlg.add_content(role_label("Rows with problems are skipped:", "warning"))
            dlg.add_content(issues)
        dlg.add_button("Cancel", on_click=dlg.reject)
        ok = dlg.add_button(f"Import {len(report.cases)} case(s)", role="primary", on_click=dlg.accept, default=True)
        ok.setEnabled(bool(report.cases))
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            dataset_id = self._dataset_id
            if dataset_id is None:
                dataset_id = self.ctx.datasets.create(path.stem[:120], f"Imported from {path.name}").id
            count = self.ctx.datasets.import_cases(dataset_id, report)
        except PromptLabError as exc:
            self.fail(exc)
            return
        self._dataset_id = dataset_id
        self.toast(f"Imported {count} case(s)", "success")
        self.notify("datasets")

    def export_file(self) -> None:
        if self._dataset_id is None:
            return
        info = self.ctx.datasets.get(self._dataset_id)
        default = str(self.ctx.paths.export_dir / f"{info.name}.json")
        path, _ = QFileDialog.getSaveFileName(self, "Export dataset", default, "JSON (*.json);;CSV (*.csv)")
        if not path:
            return
        if not path.lower().endswith((".json", ".csv")):
            path += ".json"
        try:
            count = self.ctx.datasets.export(info.id, Path(path))
        except (PromptLabError, OSError) as exc:
            self.fail(exc)
            return
        self.toast(f"Exported {count} case(s)", "success")
