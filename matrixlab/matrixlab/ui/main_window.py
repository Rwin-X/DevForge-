"""Main window: operation categories, editable matrices A and B, live results."""
from __future__ import annotations

import json
from functools import partial

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
                             QWidget)

from ..core.linalg import LinAlgError
from ..core.operations import CATEGORIES, REGISTRY, Operation, operations_in
from .discard import discard
from .frameless import FramelessWindow
from .matrix_editor import MatrixEditor
from .result_panel import ResultPanel
from .settings import Settings
from .stepper import Stepper
from .widgets import SidebarNav, Toast, Toggle
from .workers import run_task

CATEGORY_ICONS = {"Arithmetic": "plus", "Properties": "info", "Systems": "menu",
                  "Decompositions": "file", "Spectral": "refresh"}
DEFAULT_A = [["2", "1", "1"], ["4", "3", "3"], ["8", "7", "9"]]
DEFAULT_B = [["1", "0", "2"], ["0", "1", "3"], ["1", "1", "1"]]


class _Failure:
    """Expected, user-facing failure (for example a singular matrix); not logged as a crash."""

    def __init__(self, message: str):
        self.message = message


def _run_operation(op: Operation, a, b, param: str, ctx):
    try:
        return op.run(a, b, param)
    except LinAlgError as exc:
        return _Failure(str(exc))


class MainWindow(FramelessWindow):
    def __init__(self, settings: Settings | None = None):
        super().__init__("Matrix Lab")
        self._settings = settings if settings is not None else Settings("matrixlab")
        self._category = CATEGORIES[0]
        self._op: Operation = operations_in(self._category)[0]
        self._last_op_by_category: dict[str, str] = {}
        self._params: dict[str, str] = {k: o.param_default for k, o in REGISTRY.items() if o.param}
        self._job = None
        self._running = 0

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._compute_live)

        self._build_ui()
        self._load_state()
        self._select_category(self._category, compute=False)
        self._schedule()
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.compute)
        self.resize(1180, 740)
        self.setMinimumSize(980, 620)

    # ------------------------------------------------------------ layout

    def _build_ui(self) -> None:
        root = QHBoxLayout()
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._nav = SidebarNav(width=190)
        for cat in CATEGORIES:
            self._nav.add_item(cat, CATEGORY_ICONS[cat], cat)
        self._nav.changed.connect(self._on_category)
        divider = QFrame()
        divider.setObjectName("divider")
        divider.setFixedWidth(1)
        root.addWidget(self._nav)
        root.addWidget(divider)

        main = QVBoxLayout()
        main.setContentsMargins(20, 12, 20, 20)
        main.setSpacing(14)

        bar = QHBoxLayout()
        bar.setSpacing(0)
        self._chips = QHBoxLayout()
        self._chips.setSpacing(2)
        self._chip_group = QButtonGroup(self)
        self._chip_group.setExclusive(True)
        self._chip_group.buttonClicked.connect(self._on_chip)
        bar.addLayout(self._chips)
        bar.addStretch(1)
        self._param_label = QLabel("")
        self._param_label.setObjectName("secondary")
        self._param_edit = QLineEdit()
        self._param_edit.setFixedWidth(72)
        self._param_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._param_edit.textChanged.connect(self._on_param_changed)
        self._param_edit.returnPressed.connect(self.compute)
        self._compute = QPushButton("Compute")
        self._compute.setObjectName("primary")
        self._compute.setCursor(Qt.CursorShape.PointingHandCursor)
        self._compute.clicked.connect(self.compute)
        bar.addWidget(self._param_label)
        bar.addSpacing(8)
        bar.addWidget(self._param_edit)
        bar.addSpacing(14)
        bar.addWidget(self._compute)
        main.addLayout(bar)

        content = QHBoxLayout()
        content.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        self.editor_a = MatrixEditor("A")
        self.editor_b = MatrixEditor("B")
        for ed in (self.editor_a, self.editor_b):
            ed.changed.connect(self._schedule)
            ed.submitted.connect(self.compute)
            left.addWidget(ed)
        left.addStretch(1)
        left_host = QWidget()
        left_host.setFixedWidth(420)
        left_host.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)

        right = QVBoxLayout()
        right.setSpacing(10)
        self.result = ResultPanel()
        self.result.use_as_a.connect(self._use_as_a)
        right.addWidget(self.result, 1)

        options = QHBoxLayout()
        options.setSpacing(8)
        self._decimal = Toggle(False)
        self._decimal.toggled.connect(self._on_display_changed)
        dec_label = QLabel("Decimal output")
        dec_label.setObjectName("secondary")
        self._digits = Stepper(6, 1, 12)
        self._digits.setToolTip("Significant digits")
        self._digits.valueChanged.connect(self._on_display_changed)
        retain = self._digits.sizePolicy()
        retain.setRetainSizeWhenHidden(True)
        self._digits.setSizePolicy(retain)
        self._digits.setVisible(False)
        options.addStretch(1)
        options.addWidget(dec_label)
        options.addWidget(self._decimal)
        options.addWidget(self._digits)
        right.addLayout(options)

        content.addWidget(left_host)
        content.addLayout(right, 1)
        main.addLayout(content, 1)
        root.addLayout(main, 1)
        self.body_layout.addLayout(root)

    # ------------------------------------------------------------ categories and operations

    def _on_category(self, key: str) -> None:
        self._select_category(key, compute=True)

    def _select_category(self, category: str, compute: bool) -> None:
        self._category = category
        self._nav.set_current(category, emit=False)
        while self._chips.count():
            item = self._chips.takeAt(0)
            if item.widget() is not None:
                self._chip_group.removeButton(item.widget())
                discard(item.widget())
        ops = operations_in(category)
        wanted = self._last_op_by_category.get(category, ops[0].key)
        for op in ops:
            chip = QPushButton(op.title)
            chip.setObjectName("chip")
            chip.setCheckable(True)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.setProperty("op", op.key)
            self._chip_group.addButton(chip)
            self._chips.addWidget(chip)
            if op.key == wanted:
                chip.setChecked(True)
        self._set_op(REGISTRY[wanted])
        if compute:
            self.compute()

    def _on_chip(self, button) -> None:
        self._set_op(REGISTRY[button.property("op")])
        self.compute()

    def _set_op(self, op: Operation) -> None:
        self._op = op
        self._last_op_by_category[op.category] = op.key
        self.editor_b.set_active(op.needs_b)
        has_param = bool(op.param)
        self._param_label.setVisible(has_param)
        self._param_edit.setVisible(has_param)
        if has_param:
            self._param_label.setText(op.param)
            self._param_edit.blockSignals(True)
            self._param_edit.setText(self._params.get(op.key, op.param_default))
            self._param_edit.blockSignals(False)
        self.result.set_header(op.title, op.signature)

    def _on_param_changed(self, text: str) -> None:
        self._params[self._op.key] = text
        self._schedule()

    # ------------------------------------------------------------ computing

    def _schedule(self) -> None:
        self._timer.start()

    def _compute_live(self) -> None:
        self._start(explicit=False)

    def compute(self) -> None:
        self._timer.stop()
        self._start(explicit=True)

    def _start(self, explicit: bool) -> None:
        op = self._op
        try:
            a = self.editor_a.matrix()
            b = self.editor_b.matrix() if op.needs_b else None
        except LinAlgError as exc:
            if explicit:
                self.result.show_error(str(exc))
            return
        if self._job is not None:
            self._job.cancel()
        self._running += 1
        self.result.set_busy(True)
        self._job = run_task(partial(_run_operation, op, a, b, self._param_edit.text() if op.param else ""),
                             on_result=self._on_result, on_error=self._on_error, on_done=self._on_done,
                             owner=self)

    def _on_result(self, blocks) -> None:
        if isinstance(blocks, _Failure):
            self.result.show_error(blocks.message)
            return
        self.result.set_header(self._op.title, self._op.signature)
        self.result.show_blocks(blocks, self._decimal.isChecked(), self._digits.value())

    def _on_error(self, message: str) -> None:
        self.result.show_error(message.split(": ", 1)[-1])

    def _on_done(self) -> None:
        self._running = max(0, self._running - 1)
        if self._running == 0:
            self.result.set_busy(False)

    def is_idle(self) -> bool:
        return self._running == 0 and not self._timer.isActive()

    # ------------------------------------------------------------ display options and chaining

    def _on_display_changed(self, *_args) -> None:
        self._digits.setVisible(self._decimal.isChecked())
        self.result.rerender(self._decimal.isChecked(), self._digits.value())

    def _use_as_a(self, rows: list) -> None:
        self.editor_a.set_rows(rows)
        Toast.show_message(self, "Result copied into A")

    # ------------------------------------------------------------ persistence

    def _load_state(self) -> None:
        s = self._settings
        self.restore_geometry_safe()
        for editor, key, default in ((self.editor_a, "matrix_a", DEFAULT_A), (self.editor_b, "matrix_b", DEFAULT_B)):
            rows = default
            try:
                saved = json.loads(s.get(key, "", str))
                if (isinstance(saved, list) and saved and all(isinstance(r, list) and len(r) == len(saved[0])
                                                              for r in saved)
                        and len(saved) <= 8 and len(saved[0]) <= 8):
                    rows = [[str(x) for x in r] for r in saved]
            except (ValueError, TypeError):
                pass
            editor.set_rows(rows, notify=False)
        cat = s.get("category", CATEGORIES[0], str)
        if cat in CATEGORIES:
            self._category = cat
        for category in CATEGORIES:
            key = s.get(f"op_{category}", "", str)
            if key in REGISTRY and REGISTRY[key].category == category:
                self._last_op_by_category[category] = key
        self._decimal.setChecked(s.get("decimal", False, bool))
        self._digits.setValue(s.get("digits", 6, int))
        self._digits.setVisible(self._decimal.isChecked())

    def restore_geometry_safe(self) -> None:
        self._settings.restore_geometry(self)

    def closeEvent(self, event) -> None:  # noqa: N802
        s = self._settings
        s.save_geometry(self)
        s.set("matrix_a", json.dumps(self.editor_a.text_rows()))
        s.set("matrix_b", json.dumps(self.editor_b.text_rows()))
        s.set("category", self._category)
        for category, key in self._last_op_by_category.items():
            s.set(f"op_{category}", key)
        s.set("decimal", self._decimal.isChecked())
        s.set("digits", self._digits.value())
        super().closeEvent(event)
