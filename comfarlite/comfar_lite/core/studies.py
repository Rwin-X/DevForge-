"""The eight financial studies as plain tables (no Qt, no language).

Row labels and column headers are i18n keys, years (int) or literal text such as product names;
formatting and translation happen at the display layer (`render` helpers in ui/report).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .calc import Result
from .model import CAPEX_CATS, COST_CATS, Project

STUDIES = ["fixed_investment", "working_capital", "production_cost", "depreciation",
           "total_capital", "cost_price", "financing", "revenue_cost"]
YEARLY = {"working_capital", "production_cost", "depreciation", "financing", "revenue_cost"}


@dataclass
class TRow:
    label: str
    values: list                 # aligned with Table.headers; None = blank cell
    fmt: object = "num"          # num | num2 | pct | pct0, or a list with one format per column
    bold: bool = False

    def fmt_at(self, j: int) -> str:
        return self.fmt[j] if isinstance(self.fmt, list) else self.fmt


@dataclass
class Table:
    key: str
    headers: list                # i18n keys, literal text, or int years
    rows: list = field(default_factory=list)
    note: Optional[str] = None   # i18n key


def _sum(xs: list) -> float:
    return float(sum(xs))


def _yearly(r: Result, spec: list, total_col: bool = True) -> list:
    """spec items: (label, series_key, fmt, bold, summable)."""
    out = []
    for label, key, fmt, bold, summable in spec:
        series = list(r.rows[key])
        vals = series + ([_sum(series) if summable else None] if total_col else [])
        out.append(TRow(label, vals, fmt, bold))
    return out


def _headers(r: Result, total_col: bool = True) -> list:
    return list(r.years) + (["c.total"] if total_col else [])


FI_FMT = ["num", "num", "num", "pct"]


def fixed_investment(p: Project, r: Result) -> Table:
    t = Table("fixed_investment", ["c.domestic", "c.foreign", "c.total", "c.share"], note="st.note_prices")
    cats = [(f"ci.{c}", r.invest_est[c][0], r.invest_est[c][1]) for c in CAPEX_CATS]
    cats.append(("ci.contingency", r.contingency_est[0], r.contingency_est[1]))
    total = sum(d + f for _, d, f in cats)
    for label, d, f in cats:
        t.rows.append(TRow(label, [d, f, d + f, (d + f) / total if total else None], FI_FMT))
    t.rows.append(TRow("r.fi_total", [sum(d for _, d, _ in cats), sum(f for _, _, f in cats), total,
                                      1.0 if total else None], FI_FMT, bold=True))
    t.rows.append(TRow("r.fi_current", [None, None, r.metrics["capex"], None], FI_FMT))
    return t


def working_capital(p: Project, r: Result) -> Table:
    spec = [("r.wc_rm", "wc_rm", "num", False, False), ("r.wc_fg", "wc_fg", "num", False, False),
            ("r.wc_rec", "wc_rec", "num", False, False), ("r.wc_cash", "wc_cash", "num", False, False),
            ("r.wc_pay", "wc_pay", "num", False, False), ("r.nwc", "nwc", "num", True, False),
            ("r.d_nwc", "d_nwc", "num", False, True)]
    t = Table("working_capital", _headers(r), note="st.note_flows")
    t.rows = _yearly(r, spec)
    return t


def production_cost(p: Project, r: Result) -> Table:
    spec = [(f"cc.{c}", f"cost:{c}", "num", False, True) for c in COST_CATS]
    spec += [("r.prod_cost", "prod_cost", "num", True, True),
             ("r.depreciation", "depreciation", "num", False, True),
             ("r.fin_costs", "fin_costs", "num", False, True),
             ("r.total_cost", "total_cost", "num", True, True)]
    t = Table("production_cost", _headers(r), note="st.note_flows")
    t.rows = _yearly(r, spec)
    return t


def depreciation(p: Project, r: Result) -> Table:
    spec = [(f"ci.{c}", f"dep:{c}", "num", False, True) for c in CAPEX_CATS]
    spec.append(("r.dep_total", "depreciation", "num", True, True))
    t = Table("depreciation", _headers(r), note="st.note_flows")
    t.rows = _yearly(r, spec)
    return t


def total_capital(p: Project, r: Result) -> Table:
    m = r.metrics
    total = m["total_capital"]
    t = Table("total_capital", ["c.amount", "c.share"], note="st.note_flows")
    share = lambda v: v / total if total else None
    fmt = ["num", "pct"]
    t.rows.append(TRow("r.uses", [None, None], fmt, bold=True))
    for label, v in (("r.fi_current", m["capex"]), ("r.lt_idc", m["idc"]), ("r.nwc_req", m["nwc_req"])):
        t.rows.append(TRow(label, [v, share(v)], fmt))
    t.rows.append(TRow("m.total_capital", [total, 1.0 if total else None], fmt, bold=True))
    t.rows.append(TRow("r.sources", [None, None], fmt, bold=True))
    for label, key in (("src.subsidy", "src_subsidy"), ("src.eq_dom", "src_eq_dom"),
                       ("src.eq_for", "src_eq_for"), ("src.lt", "src_lt"), ("src.st", "src_st")):
        t.rows.append(TRow(label, [m[key], share(m[key])], fmt))
    src_total = sum(m[k] for k in ("src_subsidy", "src_equity", "src_lt", "src_st"))
    t.rows.append(TRow("src.total", [src_total, share(src_total)], fmt, bold=True))
    return t


def cost_price(p: Project, r: Result, year_index: Optional[int] = None) -> Table:
    t = year_index if year_index is not None else r.stable_index
    n = len(p.products)
    headers = ["c.amount", "c.share"] + [pr.name for pr in p.products]
    tab = Table("cost_price", headers, note="st.note_cost_price")
    items = [(f"cc.{c}", r.rows[f"cost:{c}"][t], [r.rows[f"pc:{i}:{c}"][t] for i in range(n)]) for c in COST_CATS]
    items.append(("r.depreciation", r.rows["depreciation"][t], [r.rows[f"pdep:{i}"][t] for i in range(n)]))
    items.append(("r.fin_costs", r.rows["fin_costs"][t], [r.rows[f"pfin:{i}"][t] for i in range(n)]))
    total = sum(a for _, a, _ in items)
    units = [r.rows[f"units:{i}"][t] for i in range(n)]

    def per_unit(vals: list) -> list:
        return [vals[i] / units[i] if units[i] > 0 else None for i in range(n)]

    fmt = ["num", "pct"] + ["num2"] * n
    for label, amount, by_product in items:
        tab.rows.append(TRow(label, [amount, amount / total if total else None] + per_unit(by_product), fmt))
    totals_by_product = [sum(it[2][i] for it in items) for i in range(n)]
    tab.rows.append(TRow("r.unit_cost", [total, 1.0 if total else None] + per_unit(totals_by_product),
                         fmt, True))
    return tab


def financing(p: Project, r: Result) -> Table:
    spec = [("r.sub", "sub", "num", False, True), ("r.eq_dom", "eq_dom", "num", False, True),
            ("r.eq_for", "eq_for", "num", False, True), ("r.lt_draw", "lt_draw", "num", False, True),
            ("r.lt_idc", "lt_idc", "num", False, True), ("r.st_draw", "st_draw", "num", False, True),
            ("r.int_lt", "int_lt", "num", False, True), ("r.int_st", "int_st", "num", False, True),
            ("r.fin_costs", "fin_costs", "num", True, True),
            ("r.lt_principal", "lt_principal", "num", False, True),
            ("r.st_repay", "st_repay", "num", False, True),
            ("r.lt_close", "lt_close", "num", False, False), ("r.st_bal", "st_bal", "num", False, False)]
    t = Table("financing", _headers(r), note="st.note_flows")
    t.rows = _yearly(r, spec)
    return t


def revenue_cost(p: Project, r: Result) -> Table:
    rows = r.rows
    spec = [("r.rev_dom", "rev_dom", "num", False, True), ("r.rev_exp", "rev_exp", "num", False, True),
            ("r.rev_total", "rev_total", "num", True, True), ("r.op_subsidy", "op_subsidy", "num", False, True),
            ("r.prod_cost", "prod_cost", "num", False, True), ("r.depreciation", "depreciation", "num", False, True),
            ("r.fin_costs", "fin_costs", "num", False, True), ("r.total_cost", "total_cost", "num", True, True),
            ("r.ebitda", "ebitda", "num", False, True), ("r.ebt", "ebt", "num", False, True),
            ("r.tax", "tax", "num", False, True), ("r.net_profit", "net_profit", "num", True, True)]
    t = Table("revenue_cost", _headers(r), note="st.note_flows")
    t.rows = _yearly(r, spec)
    H = len(r.years)
    margin = [rows["net_profit"][k] / rows["rev_total"][k] if rows["rev_total"][k] > 0 else None for k in range(H)]
    ratio = [rows["total_cost"][k] / rows["rev_total"][k] if rows["rev_total"][k] > 0 else None for k in range(H)]
    be = [rows["be_util"][k] if rows["be_util"][k] > 0 else None for k in range(H)]
    t.rows.append(TRow("r.margin_net", margin + [None], "pct"))
    t.rows.append(TRow("r.cost_ratio", ratio + [None], "pct"))
    t.rows.append(TRow("r.be_util", be + [None], "pct"))
    return t


BUILDERS = {"fixed_investment": fixed_investment, "working_capital": working_capital,
            "production_cost": production_cost, "depreciation": depreciation,
            "total_capital": total_capital, "financing": financing, "revenue_cost": revenue_cost}


def build_study(key: str, p: Project, r: Result, year_index: Optional[int] = None) -> Table:
    if key == "cost_price":
        return cost_price(p, r, year_index)
    return BUILDERS[key](p, r)
