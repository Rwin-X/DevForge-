"""Content views. Each view reads and writes the shared AppState.project."""
from __future__ import annotations

import csv
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSpinBox,
                             QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget)

from ..core.calc import SCHEDULES
from ..core.i18n import digits, fmt_num, fmt_pct, header_text, parse_numbers, tr, tr_label
from ..core.model import (BEHAVIORS, CAPEX_CATS, COST_CATS, MAX_PRODUCTS, CapexItem, CostItem, Product)
from ..core.report import build_report_html
from ..core.sensitivity import VARIABLES, run_sensitivity
from ..core.studies import STUDIES, YEARLY, build_study
from . import theme
from .forms import RIGHT, EditableTable, FormCard, Tile, fill_table, pct_spin
from .state import AppState
from .widgets import Card, ProgressLine, Toast, Toggle
from .workers import run_process


class Hint(QLabel):
    """Small explanatory text that follows the language."""

    def __init__(self, key: str) -> None:
        super().__init__()
        self.key = key
        self.setObjectName("tertiary")
        self.setWordWrap(True)

    def retranslate(self, lang: str) -> None:
        self.setText(tr(self.key, lang))


class BaseView(QWidget):
    def __init__(self, state: AppState) -> None:
        super().__init__()
        self.state = state
        self._loading = False

    def T(self, key: str) -> str:
        return tr(key, self.state.lang)

    def load(self) -> None:
        """Project -> widgets."""

    def retranslate(self) -> None:
        """Texts for the current language."""


def _page_layout(view: QWidget) -> QVBoxLayout:
    lay = QVBoxLayout(view)
    lay.setContentsMargins(20, 16, 20, 16)
    lay.setSpacing(12)
    return lay


def _scrolling_layout(view: QWidget) -> QVBoxLayout:
    """Page layout inside a scroll area, for pages with many form cards."""
    outer = QVBoxLayout(view)
    outer.setContentsMargins(0, 0, 0, 0)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    inner = QWidget()
    area.setWidget(inner)
    outer.addWidget(area)
    return _page_layout(inner)


def _columns(*columns) -> QHBoxLayout:
    """Cards stacked top-aligned in side-by-side columns."""
    row = QHBoxLayout()
    row.setSpacing(12)
    for col in columns:
        box = QVBoxLayout()
        box.setSpacing(12)
        for w in col:
            box.addWidget(w)
        box.addStretch(1)
        row.addLayout(box, 1)
    return row


def _table_card(table: EditableTable, hint: Hint | None = None):
    card = Card()
    heading = QLabel()
    heading.setObjectName("heading")
    add, remove = QPushButton(), QPushButton()
    row = QHBoxLayout()
    row.addWidget(add)
    row.addWidget(remove)
    row.addStretch(1)
    card.body.addWidget(heading)
    if hint is not None:
        card.body.addWidget(hint)
    card.body.addWidget(table)
    card.body.addLayout(row)
    return card, heading, add, remove


def _amount_spin(maximum: float = 1e15) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(0.0, maximum)
    s.setDecimals(0)
    s.setSingleStep(1000.0)
    s.setGroupSeparatorShown(True)
    return s


class ProjectView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.definition = FormCard("s.definition")
        self.timing = FormCard("s.timing")
        self.currency = FormCard("s.currency")
        self.inflation = FormCard("s.inflation")
        self.participation = FormCard("s.participation")
        self.discount = FormCard("s.discount")
        self.name = self.definition.add("f.name", QLineEdit())
        self.description = self.definition.add("f.description", QLineEdit())
        self.base_year = self.timing.add("f.base_year", QSpinBox())
        self.base_year.setRange(1900, 2200)
        self.constr = self.timing.add("f.constr", QSpinBox())
        self.constr.setRange(1, 30)
        self.oper = self.timing.add("f.oper", QSpinBox())
        self.oper.setRange(1, 59)
        self.dom_cur = self.currency.add("f.dom_cur", QLineEdit())
        self.for_cur = self.currency.add("f.for_cur", QLineEdit())
        self.fx = self.currency.add("f.fx", QDoubleSpinBox())
        self.fx.setRange(0.0001, 1e12)
        self.fx.setDecimals(4)
        self.fx_parity = self.currency.add("f.fx_parity", Toggle())
        self.fx_growth = self.currency.add("f.fx_growth", pct_spin(100, -50))
        self.hint_fx = Hint("hint.fx")
        self.currency.body.addWidget(self.hint_fx)
        self.infl_dom = self.inflation.add("f.infl_dom", pct_spin(1000, -50))
        self.infl_for = self.inflation.add("f.infl_for", pct_spin(1000, -50))
        self.current = self.inflation.add("f.current", Toggle())
        self.part_dom = self.participation.add("f.part_dom", pct_spin())
        self.part_for = self.participation.add("f.part_for", pct_spin())
        self.disc = self.discount.add("f.disc", pct_spin(100, -50))
        self.disc_eq = self.discount.add("f.disc_eq", pct_spin(100, -50))
        self.cards = [self.definition, self.timing, self.currency, self.inflation,
                      self.participation, self.discount]
        for w in (self.name, self.description, self.dom_cur, self.for_cur):
            w.textChanged.connect(self._apply)
        for w in (self.base_year, self.constr, self.oper, self.fx, self.fx_growth, self.infl_dom,
                  self.infl_for, self.disc, self.disc_eq):
            w.valueChanged.connect(self._apply)
        for w in (self.fx_parity, self.current):
            w.toggled.connect(self._apply)
        self.part_dom.valueChanged.connect(self._dom_changed)
        self.part_for.valueChanged.connect(self._for_changed)
        lay = _scrolling_layout(self)
        lay.addLayout(_columns([self.definition, self.timing, self.participation],
                               [self.currency, self.inflation, self.discount]))
        lay.addStretch(1)
        self.load()
        self.retranslate()

    def load(self) -> None:
        p = self.state.project
        self._loading = True
        self.name.setText(p.name)
        self.description.setText(p.description)
        self.base_year.setValue(p.base_year)
        self.constr.setValue(p.construction_years)
        self.oper.setValue(p.operation_years)
        self.dom_cur.setText(p.domestic_currency)
        self.for_cur.setText(p.foreign_currency)
        self.fx.setValue(p.exchange_rate)
        self.fx_parity.setChecked(p.fx_parity)
        self.fx_growth.setValue(p.fx_growth * 100.0)
        self.fx_growth.setEnabled(not p.fx_parity)
        self.infl_dom.setValue(p.inflation_domestic * 100.0)
        self.infl_for.setValue(p.inflation_foreign * 100.0)
        self.current.setChecked(p.current_prices)
        self.part_dom.setValue(p.equity_domestic_pct * 100.0)
        self.part_for.setValue(100.0 - p.equity_domestic_pct * 100.0)
        self.disc.setValue(p.discount_rate * 100.0)
        self.disc_eq.setValue(p.equity_discount_rate * 100.0)
        self._loading = False

    def retranslate(self) -> None:
        for card in self.cards:
            card.retranslate(self.state.lang)
        self.hint_fx.retranslate(self.state.lang)

    def _dom_changed(self, value: float) -> None:
        if not self._loading:
            self._loading = True
            self.part_for.setValue(100.0 - value)
            self._loading = False
            self._apply()

    def _for_changed(self, value: float) -> None:
        if not self._loading:
            self._loading = True
            self.part_dom.setValue(100.0 - value)
            self._loading = False
            self._apply()

    def _apply(self, *_args) -> None:
        if self._loading:
            return
        p = self.state.project
        p.name = self.name.text()
        p.description = self.description.text()
        p.base_year = self.base_year.value()
        p.construction_years = self.constr.value()
        p.operation_years = self.oper.value()
        p.domestic_currency = self.dom_cur.text().strip() or "LCU"
        p.foreign_currency = self.for_cur.text().strip() or "USD"
        p.exchange_rate = self.fx.value()
        p.fx_parity = self.fx_parity.isChecked()
        self.fx_growth.setEnabled(not p.fx_parity)
        p.fx_growth = self.fx_growth.value() / 100.0
        p.inflation_domestic = self.infl_dom.value() / 100.0
        p.inflation_foreign = self.infl_for.value() / 100.0
        p.current_prices = self.current.isChecked()
        p.equity_domestic_pct = self.part_dom.value() / 100.0
        p.discount_rate = self.disc.value() / 100.0
        p.equity_discount_rate = self.disc_eq.value() / 100.0
        if len(p.phasing) != p.construction_years:
            p.phasing = [100.0 / p.construction_years] * p.construction_years
            self.state.phasing_reset.emit()
        self.state.touch()


class ProductsView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.util = FormCard("s.util")
        self.util_first = self.util.add("f.util_first", pct_spin())
        self.ramp = self.util.add("f.util_ramp", QSpinBox())
        self.ramp.setRange(0, 30)
        self.util_max = self.util.add("f.util_max", pct_spin())
        self.table = EditableTable(["text", "text", "num", "num", "num", "pct"])
        self.hint = Hint("hint.products")
        self.card, self.heading, self.add_btn, self.rem_btn = _table_card(self.table, self.hint)
        for w in (self.util_first, self.util_max):
            w.valueChanged.connect(self._apply)
        self.ramp.valueChanged.connect(self._apply)
        self.table.edited.connect(self._apply_table)
        self.add_btn.clicked.connect(self._add)
        self.rem_btn.clicked.connect(self.table.remove_current)
        lay = _page_layout(self)
        lay.addWidget(self.util)
        lay.addWidget(self.card, 1)
        self.load()
        self.retranslate()

    def load(self) -> None:
        p = self.state.project
        self._loading = True
        self.util_first.setValue(p.util_first * 100.0)
        self.ramp.setValue(p.ramp_years)
        self.util_max.setValue(p.util_max * 100.0)
        self.table.set_rows([[x.name, x.unit, x.capacity, x.price_dom, x.price_exp, x.export_share]
                             for x in p.products], self.state.lang)
        self._loading = False

    def retranslate(self) -> None:
        lang = self.state.lang
        self.util.retranslate(lang)
        self.hint.retranslate(lang)
        self.heading.setText(self.T("s.products"))
        self.add_btn.setText(self.T("b.add"))
        self.rem_btn.setText(self.T("b.remove"))
        self.table.set_headers([self.T(k) for k in ("c.name", "c.unit", "c.capacity", "c.price_dom",
                                                    "c.price_exp", "c.export_share")])

    def _apply(self, *_args) -> None:
        if self._loading:
            return
        p = self.state.project
        p.util_first = self.util_first.value() / 100.0
        p.ramp_years = self.ramp.value()
        p.util_max = self.util_max.value() / 100.0
        self.state.touch()

    def _apply_table(self) -> None:
        if self._loading:
            return
        products = []
        for name, unit, cap, pd, pe, share in self.table.values():
            products.append(Product(name, unit, cap, pd, pe, max(0.0, min(1.0, share))))
        self.state.project.products = products
        self.state.touch()

    def _add(self) -> None:
        if self.table.rowCount() < MAX_PRODUCTS:
            self.table.add_blank([f"Product {self.table.rowCount() + 1}", "unit", 0, 0, 0, 0])


class InvestmentView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.table = EditableTable(["text", "choice:capex", "num", "pct", "int"])
        self.hint = Hint("hint.items")
        self.card, self.heading, self.add_btn, self.rem_btn = _table_card(self.table, self.hint)
        self.phasing_card = FormCard("s.phasing")
        self.cont = self.phasing_card.add("f.cont", pct_spin())
        self.phasing = self.phasing_card.add("f.phasing", QLineEdit())
        self.table.edited.connect(self._apply_table)
        self.cont.valueChanged.connect(self._apply)
        self.phasing.textChanged.connect(self._apply)
        self.add_btn.clicked.connect(self._add)
        self.rem_btn.clicked.connect(self.table.remove_current)
        state.phasing_reset.connect(self._load_phasing)
        lay = _page_layout(self)
        lay.addWidget(self.card, 1)
        lay.addWidget(self.phasing_card)
        self.load()
        self.retranslate()

    def _load_phasing(self) -> None:
        self._loading = True
        text = ", ".join(f"{v:g}" for v in self.state.project.phasing)
        self.phasing.setText(digits(text, self.state.lang))
        self._loading = False

    def load(self) -> None:
        p = self.state.project
        self._loading = True
        self.table.set_rows([[c.name, c.category, c.amount, c.foreign_pct, c.life] for c in p.capex],
                            self.state.lang)
        self.cont.setValue(p.contingency * 100.0)
        self._loading = False
        self._load_phasing()

    def retranslate(self) -> None:
        lang = self.state.lang
        self.phasing_card.retranslate(lang)
        self.hint.retranslate(lang)
        self.heading.setText(self.T("s.capex"))
        self.add_btn.setText(self.T("b.add"))
        self.rem_btn.setText(self.T("b.remove"))
        self.table.set_choices("capex", [(c, tr(f"ci.{c}", lang)) for c in CAPEX_CATS])
        self.table.set_headers([self.T(k) for k in ("c.name", "c.category", "c.amount",
                                                    "c.foreign_pct", "c.life")])

    def _apply_table(self) -> None:
        if not self._loading:
            self.state.project.capex = [CapexItem(*row) for row in self.table.values()]
            self.state.touch()

    def _apply(self, *_args) -> None:
        if not self._loading:
            p = self.state.project
            p.contingency = self.cont.value() / 100.0
            p.phasing = parse_numbers(self.phasing.text())
            self.state.touch()

    def _add(self) -> None:
        self.table.add_blank([f"Item {self.table.rowCount() + 1}", "machinery", 0, 0, 10])


class CostsView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.table = EditableTable(["text", "choice:cost", "num", "pct", "choice:behavior", "int"])
        self.hint = Hint("hint.costs")
        self.hint2 = Hint("hint.items")
        self.card, self.heading, self.add_btn, self.rem_btn = _table_card(self.table, self.hint)
        self.card.body.insertWidget(2, self.hint2)
        self.table.edited.connect(self._apply_table)
        self.add_btn.clicked.connect(self._add)
        self.rem_btn.clicked.connect(self.table.remove_current)
        lay = _page_layout(self)
        lay.addWidget(self.card, 1)
        self.load()
        self.retranslate()

    def load(self) -> None:
        self._loading = True
        self.table.set_rows([[c.name, c.category, c.amount, c.foreign_pct, c.behavior, c.product]
                             for c in self.state.project.costs], self.state.lang)
        self._loading = False

    def retranslate(self) -> None:
        lang = self.state.lang
        for h in (self.hint, self.hint2):
            h.retranslate(lang)
        self.heading.setText(self.T("s.costs"))
        self.add_btn.setText(self.T("b.add"))
        self.rem_btn.setText(self.T("b.remove"))
        self.table.set_choices("cost", [(c, tr(f"cc.{c}", lang)) for c in COST_CATS])
        self.table.set_choices("behavior", [(b, tr(f"bh.{b}", lang)) for b in BEHAVIORS])
        self.table.set_headers([self.T(k) for k in ("c.name", "c.category", "c.amount", "c.foreign_pct",
                                                    "c.behavior", "c.product")])

    def _apply_table(self) -> None:
        if not self._loading:
            self.state.project.costs = [CostItem(*row) for row in self.table.values()]
            self.state.touch()

    def _add(self) -> None:
        self.table.add_blank([f"Item {self.table.rowCount() + 1}", "raw", 0, 0, "var", 0])


class WorkCapView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.card = FormCard("s.workcap")
        self.fields = {}
        for key, attr in (("f.rm_days", "rm_days"), ("f.fg_days", "fg_days"), ("f.rec_days", "rec_days"),
                          ("f.cash_days", "cash_days"), ("f.pay_days", "pay_days")):
            w = self.card.add(key, QDoubleSpinBox())
            w.setRange(0.0, 365.0)
            w.setDecimals(0)
            w.valueChanged.connect(self._apply)
            self.fields[attr] = w
        self.recover = self.card.add("f.recover", Toggle())
        self.recover.toggled.connect(self._apply)
        self.tile = Tile("r.nwc_req")
        lay = _page_layout(self)
        lay.addWidget(self.card)
        lay.addWidget(self.tile)
        lay.addStretch(1)
        state.result_ready.connect(self._on_result)
        self.load()
        self.retranslate()

    def load(self) -> None:
        p = self.state.project
        self._loading = True
        for attr, w in self.fields.items():
            w.setValue(getattr(p, attr))
        self.recover.setChecked(p.recover_nwc)
        self._loading = False

    def retranslate(self) -> None:
        self.card.retranslate(self.state.lang)
        self.tile.retranslate(self.state.lang)
        self._on_result(self.state.result)

    def _apply(self, *_args) -> None:
        if self._loading:
            return
        p = self.state.project
        for attr, w in self.fields.items():
            setattr(p, attr, w.value())
        p.recover_nwc = self.recover.isChecked()
        self.state.touch()

    def _on_result(self, r) -> None:
        self.tile.set_value("-" if r is None else fmt_num(r.metrics["nwc_req"], self.state.lang))


class FinancingView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.funding = FormCard("s.funding")
        self.ltloan = FormCard("s.ltloan")
        self.stloan = FormCard("s.stloan")
        self.taxsub = FormCard("s.taxsub")
        self.subsidy = self.funding.add("f.subsidy", pct_spin())
        self.lt_pct = self.funding.add("f.lt_pct", pct_spin())
        self.st_pct = self.funding.add("f.st_pct", pct_spin())
        self.hint = Hint("hint.equity")
        self.funding.body.addWidget(self.hint)
        self.lt_rate = self.ltloan.add("f.lt_rate", pct_spin(100, 0))
        self.lt_grace = self.ltloan.add("f.lt_grace", QSpinBox())
        self.lt_grace.setRange(0, 30)
        self.lt_repay = self.ltloan.add("f.lt_repay", QSpinBox())
        self.lt_repay.setRange(0, 50)
        self.st_rate = self.stloan.add("f.st_rate", pct_spin(100, 0))
        self.tax = self.taxsub.add("f.tax", pct_spin())
        self.holiday = self.taxsub.add("f.holiday", QSpinBox())
        self.holiday.setRange(0, 59)
        self.op_subsidy = self.taxsub.add("f.op_subsidy", _amount_spin())
        self.salv = self.taxsub.add("f.salv", pct_spin())
        self.tiles = [(Tile("m.total_capital"), "total_capital"), (Tile("src.subsidy"), "src_subsidy"),
                      (Tile("src.equity"), "src_equity"), (Tile("src.lt"), "src_lt"),
                      (Tile("src.st"), "src_st")]
        for w in (self.subsidy, self.lt_pct, self.st_pct, self.lt_rate, self.st_rate, self.tax,
                  self.op_subsidy, self.salv):
            w.valueChanged.connect(self._apply)
        for w in (self.lt_grace, self.lt_repay, self.holiday):
            w.valueChanged.connect(self._apply)
        state.result_ready.connect(self._on_result)
        lay = _scrolling_layout(self)
        lay.addLayout(_columns([self.funding, self.stloan], [self.ltloan, self.taxsub]))
        row = QHBoxLayout()
        row.setSpacing(12)
        for tile, _key in self.tiles:
            row.addWidget(tile)
        lay.addLayout(row)
        lay.addStretch(1)
        self.load()
        self.retranslate()

    def load(self) -> None:
        p = self.state.project
        self._loading = True
        for w, v in ((self.subsidy, p.subsidy_pct), (self.lt_pct, p.lt_loan_pct), (self.st_pct, p.st_loan_pct),
                     (self.lt_rate, p.lt_rate), (self.st_rate, p.st_rate), (self.tax, p.tax_rate),
                     (self.salv, p.salvage_pct)):
            w.setValue(v * 100.0)
        self.lt_grace.setValue(p.lt_grace)
        self.lt_repay.setValue(p.lt_repay)
        self.holiday.setValue(p.tax_holiday)
        self.op_subsidy.setValue(p.op_subsidy)
        self._loading = False

    def retranslate(self) -> None:
        lang = self.state.lang
        for card in (self.funding, self.ltloan, self.stloan, self.taxsub):
            card.retranslate(lang)
        self.hint.retranslate(lang)
        for tile, _key in self.tiles:
            tile.retranslate(lang)
        self._on_result(self.state.result)

    def _apply(self, *_args) -> None:
        if self._loading:
            return
        p = self.state.project
        p.subsidy_pct = self.subsidy.value() / 100.0
        p.lt_loan_pct = self.lt_pct.value() / 100.0
        p.st_loan_pct = self.st_pct.value() / 100.0
        p.lt_rate = self.lt_rate.value() / 100.0
        p.st_rate = self.st_rate.value() / 100.0
        p.lt_grace = self.lt_grace.value()
        p.lt_repay = self.lt_repay.value()
        p.tax_rate = self.tax.value() / 100.0
        p.tax_holiday = self.holiday.value()
        p.op_subsidy = self.op_subsidy.value()
        p.salvage_pct = self.salv.value() / 100.0
        self.state.touch()

    def _on_result(self, r) -> None:
        for tile, key in self.tiles:
            tile.set_value("-" if r is None else fmt_num(r.metrics[key], self.state.lang))


class ResultsView(BaseView):
    TILES = [("m.npv", "npv"), ("m.irr", "irr"), ("m.mirr", "mirr"), ("m.payback", "payback"),
             ("m.dscr_min", "dscr_min"), ("m.be", "break_even")]

    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.tiles = [Tile(key) for key, _ in self.TILES]
        self.note = QLabel()
        self.note.setObjectName("tertiary")
        self.note.setWordWrap(True)
        self.combo = QComboBox()
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.combo.currentIndexChanged.connect(self._render)
        state.result_ready.connect(self._on_result)
        state.error.connect(self._on_error)
        self._error = ""
        lay = _page_layout(self)
        row = QHBoxLayout()
        row.setSpacing(12)
        for t in self.tiles:
            row.addWidget(t)
        lay.addLayout(row)
        lay.addWidget(self.note)
        top = QHBoxLayout()
        top.addWidget(self.combo)
        top.addStretch(1)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        self.retranslate()

    def retranslate(self) -> None:
        for t in self.tiles:
            t.retranslate(self.state.lang)
        idx = max(0, self.combo.currentIndex())
        self.combo.blockSignals(True)
        self.combo.clear()
        for key in SCHEDULES:
            self.combo.addItem(self.T(f"sch.{key}"), key)
        self.combo.setCurrentIndex(idx)
        self.combo.blockSignals(False)
        self._on_result(self.state.result)

    def _on_error(self, key: str) -> None:
        self._error = key

    def _tile_text(self, metric: str, m: dict) -> str:
        lang = self.state.lang
        v = m[metric]
        if metric in ("irr", "mirr", "break_even"):
            return fmt_pct(v, lang)
        if metric == "payback":
            return fmt_num(v, lang, 1)
        if metric == "dscr_min":
            return fmt_num(v, lang, 2)
        return fmt_num(v, lang)

    def _on_result(self, r) -> None:
        if r is None:
            for t in self.tiles:
                t.set_value("-")
            self.note.setText(f"{self.T('msg.calc_error')}: {self.T(self._error)}" if self._error else "")
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            return
        self._error = ""
        for tile, (_, metric) in zip(self.tiles, self.TILES):
            tile.set_value(self._tile_text(metric, r.metrics))
        self.note.setText("  ".join(self.T(w) for w in r.warnings))
        self._render()

    def _render(self, *_args) -> None:
        r = self.state.result
        if r is None or self.combo.currentIndex() < 0:
            return
        key = self.combo.currentData()
        keys = list(SCHEDULES[key])
        if key == "sales":
            keys[1:1] = ([k for k in r.rows if k.startswith("units:")]
                         + [k for k in r.rows if k.startswith("rev:")])
        rows = []
        for k in keys:
            label = r.labels.get(k) or f"r.{k}"
            values = r.rows[k]
            if k == "util":
                rows.append((label, values, "pct0", False))
            elif k == "dscr":
                rows.append((label, [v if v else None for v in values], "num2", False))
            else:
                rows.append((label, values, "num", k in ("rev_total", "ebitda", "net_profit", "pcf", "ecf")))
        fill_table(self.table, list(r.years), rows, self.state.lang)


class StudiesView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.combo = QComboBox()
        self.year_label = QLabel()
        self.year = QComboBox()
        self.csv_btn = QPushButton()
        self.note = QLabel()
        self.note.setObjectName("tertiary")
        self.note.setWordWrap(True)
        self.table = QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.combo.currentIndexChanged.connect(self._render)
        self.year.currentIndexChanged.connect(self._render)
        self.csv_btn.clicked.connect(self._export_csv)
        state.result_ready.connect(self._on_result)
        lay = _page_layout(self)
        top = QHBoxLayout()
        top.addWidget(self.combo, 1)
        top.addWidget(self.year_label)
        top.addWidget(self.year)
        top.addWidget(self.csv_btn)
        lay.addLayout(top)
        lay.addWidget(self.note)
        lay.addWidget(self.table, 1)
        self.retranslate()

    def retranslate(self) -> None:
        idx = max(0, self.combo.currentIndex())
        self.combo.blockSignals(True)
        self.combo.clear()
        for key in STUDIES:
            self.combo.addItem(self.T(f"st.{key}"), key)
        self.combo.setCurrentIndex(idx)
        self.combo.blockSignals(False)
        self.year_label.setText(self.T("st.year"))
        self.csv_btn.setText(self.T("b.csv"))
        self._fill_years()
        self._render()

    def _fill_years(self) -> None:
        r = self.state.result
        keep = self.year.currentIndex()
        self.year.blockSignals(True)
        self.year.clear()
        if r is not None:
            for i, y in enumerate(r.years):
                if i >= r.first_operation_index:
                    self.year.addItem(digits(str(y), self.state.lang), i)
            target = keep if keep >= 0 else max(0, r.stable_index - r.first_operation_index)
            self.year.setCurrentIndex(min(target, self.year.count() - 1))
        self.year.blockSignals(False)

    def _on_result(self, _r) -> None:
        self._fill_years()
        self._render()

    def _current_table(self):
        r = self.state.result
        if r is None or self.combo.currentIndex() < 0:
            return None
        key = self.combo.currentData()
        idx = self.year.currentData() if key == "cost_price" else None
        return build_study(key, self.state.project, r, idx)

    def _render(self, *_args) -> None:
        tab = self._current_table()
        is_cost = self.combo.currentData() == "cost_price"
        self.year.setVisible(is_cost)
        self.year_label.setVisible(is_cost)
        if tab is None:
            self.table.setRowCount(0)
            self.table.setColumnCount(0)
            self.note.setText("")
            return
        self.note.setText(self.T(tab.note) if tab.note else "")
        fill_table(self.table, tab.headers, [(r.label, r.values, r.fmt, r.bold) for r in tab.rows],
                   self.state.lang)

    def _export_csv(self) -> None:
        tab = self._current_table()
        if tab is None:
            return
        name = f"{self.combo.currentData()}.csv"
        path, _ = QFileDialog.getSaveFileName(self, self.T("b.csv"), name, "CSV (*.csv)")
        if path:
            write_csv(path, tab, self.state.lang)
            Toast.show_message(self, self.T("msg.exported"))


def write_csv(path: str, tab, lang: str) -> None:
    """Raw numbers (not formatted) so the file opens cleanly in a spreadsheet."""
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow([""] + [header_text(h, lang) for h in tab.headers])
        for row in tab.rows:
            w.writerow([tr_label(row.label, lang)] + ["" if v is None else v for v in row.values])


class SensitivityView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.progress = ProgressLine()
        self.hint = QLabel()
        self.hint.setObjectName("tertiary")
        self.hint.setWordWrap(True)
        self.npv_table = self._make_table()
        self.irr_table = self._make_table()
        self.npv_card, self.npv_head = self._card(self.npv_table)
        self.irr_card, self.irr_head = self._card(self.irr_table)
        self._data = None
        self._dirty = True
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self._start)
        state.result_ready.connect(self._on_result)
        lay = _page_layout(self)
        lay.addWidget(self.progress)
        lay.addWidget(self.hint)
        lay.addWidget(self.npv_card, 1)
        lay.addWidget(self.irr_card, 1)
        self.retranslate()

    @staticmethod
    def _make_table() -> QTableWidget:
        t = QTableWidget()
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        return t

    @staticmethod
    def _card(table: QTableWidget):
        card = Card()
        head = QLabel()
        head.setObjectName("heading")
        card.body.addWidget(head)
        card.body.addWidget(table)
        return card, head

    def retranslate(self) -> None:
        self.hint.setText(f"{self.T('sens.hint')}  {self.T('sens.switch_hint')}")
        self.npv_head.setText(self.T("s.sens_npv"))
        self.irr_head.setText(self.T("s.sens_irr"))
        self._fill()

    def _on_result(self, _r) -> None:
        self._dirty = True
        if self.isVisible():
            self._timer.start()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._timer.start()

    def _start(self) -> None:
        if self.state.result is None:
            return
        self._dirty = False
        self.progress.set_indeterminate(True)
        run_process(run_sensitivity, self.state.project.to_dict(), on_result=self._got,
                    on_error=self._failed, on_done=self._finished, owner=self)

    def _got(self, data) -> None:
        self._data = data
        self._fill()

    def _failed(self, message: str) -> None:
        Toast.show_message(self, message, kind="error")

    def _finished(self) -> None:
        self.progress.set_indeterminate(False)

    def _fill(self) -> None:
        d = self._data
        if d is None:
            return
        lang = self.state.lang
        heads = [("+" if x > 0 else "") + fmt_pct(x, lang, 0) for x in d["deltas"]]
        names = [self.T(f"v.{v}") for v in VARIABLES]
        for table, extra in ((self.npv_table, True), (self.irr_table, False)):
            table.setRowCount(len(VARIABLES))
            table.setColumnCount(len(heads) + (1 if extra else 0))
            table.setHorizontalHeaderLabels(heads + ([self.T("c.switch")] if extra else []))
            table.setVerticalHeaderLabels(names)
        for i, var in enumerate(VARIABLES):
            entry = d["vars"][var]
            for j, (npv, irr) in enumerate(entry["points"]):
                self._set(self.npv_table, i, j, fmt_num(npv, lang))
                self._set(self.irr_table, i, j, fmt_pct(irr, lang))
            sw = entry["switching"]
            self._set(self.npv_table, i, len(heads), fmt_pct(sw, lang) if sw is not None else self.T("na"))

    @staticmethod
    def _set(table: QTableWidget, r: int, c: int, text: str) -> None:
        item = QTableWidgetItem(text)
        item.setTextAlignment(RIGHT)
        table.setItem(r, c, item)


class ReportView(BaseView):
    def __init__(self, state: AppState) -> None:
        super().__init__(state)
        self.browser = QTextBrowser()
        self.export_btn = QPushButton()
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self._export)
        self._dirty = True
        state.result_ready.connect(self._on_result)
        lay = _page_layout(self)
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.export_btn)
        lay.addLayout(top)
        lay.addWidget(self.browser, 1)
        self.retranslate()

    def retranslate(self) -> None:
        self.export_btn.setText(self.T("rep.export"))

    def _on_result(self, _r) -> None:
        self._dirty = True
        if self.isVisible():
            self._refresh()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._dirty:
            self._refresh()

    def _refresh(self) -> None:
        self._dirty = False
        r = self.state.result
        if r is None:
            self.browser.setHtml("")
            return
        colors = {"fg": theme.TEXT_PRIMARY, "muted": theme.TEXT_SECONDARY,
                  "line": theme.BORDER, "head": theme.BG_ELEVATED}
        self.browser.setHtml(build_report_html(self.state.project, r, colors))

    def _export(self) -> None:
        r = self.state.result
        if r is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, self.T("rep.export"), "report.html", "HTML (*.html)")
        if path:
            Path(path).write_text(build_report_html(self.state.project, r), encoding="utf-8")
            Toast.show_message(self, self.T("rep.exported"))
