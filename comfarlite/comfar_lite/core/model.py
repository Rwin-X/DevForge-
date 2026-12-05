"""Project input data. Pure Python, no Qt.

Money convention: amounts are entered in domestic currency at base-year prices.
The foreign share of an item (0..1) is the part denominated in foreign currency;
it escalates with foreign inflation and is converted at the projected exchange rate.
Export prices are entered directly in foreign currency.
"""
from __future__ import annotations

from dataclasses import dataclass, field, fields
from typing import Any

MAX_HORIZON = 60
MAX_PRODUCTS = 20

CAPEX_CATS = ["land", "site", "civil", "machinery", "auxiliary", "environment",
              "overheads", "preproduction"]
COST_CATS = ["raw", "supplies", "utilities", "energy", "spares", "maintenance", "royalties",
             "labor", "taxes", "overhead", "admin", "rent", "marketing"]
BEHAVIORS = ["var", "fix"]


@dataclass
class Product:
    name: str = "Product"
    unit: str = "unit"
    capacity: float = 0.0       # units per year at 100% utilization
    price_dom: float = 0.0      # domestic price per unit, domestic currency, base-year prices
    price_exp: float = 0.0      # export price per unit, foreign currency, base-year prices
    export_share: float = 0.0   # fraction of sales volume exported


@dataclass
class CapexItem:
    name: str = "Item"
    category: str = "machinery"
    amount: float = 0.0
    foreign_pct: float = 0.0
    life: int = 0               # straight-line years; 0 = not depreciated (e.g. land)


@dataclass
class CostItem:
    name: str = "Item"
    category: str = "raw"
    amount: float = 0.0         # per year; variable items: at 100% capacity utilization
    foreign_pct: float = 0.0
    behavior: str = "var"       # "var" scales with output, "fix" does not
    product: int = 0            # 0 = shared (allocated by sales value), n = product number n


def _pick(cls: type, d: dict) -> dict:
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in d.items() if k in names}


def _clip01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


@dataclass
class Project:
    # definition
    name: str = "New project"
    description: str = ""
    # time schedule
    base_year: int = 2027
    construction_years: int = 2
    operation_years: int = 10
    phasing: list = field(default_factory=lambda: [50.0, 50.0])  # percent per construction year
    # currencies and inflation
    domestic_currency: str = "LCU"
    foreign_currency: str = "USD"
    exchange_rate: float = 10.0          # domestic units per 1 foreign unit, base year
    fx_parity: bool = True               # rate follows the inflation differential
    fx_growth: float = 0.0               # annual change when fx_parity is off
    current_prices: bool = True          # False = constant prices, no escalation
    inflation_domestic: float = 0.05
    inflation_foreign: float = 0.02
    # participation and discounting
    equity_domestic_pct: float = 0.7     # foreign share = 1 - this
    discount_rate: float = 0.12          # total investment
    equity_discount_rate: float = 0.15   # shareholders
    # fixed investment and capacity
    contingency: float = 0.05
    util_first: float = 0.6
    ramp_years: int = 3
    util_max: float = 0.9
    # working capital (days)
    rm_days: float = 45.0
    fg_days: float = 30.0
    rec_days: float = 60.0
    cash_days: float = 15.0
    pay_days: float = 30.0
    recover_nwc: bool = True
    # financing
    subsidy_pct: float = 0.05            # of fixed investment
    lt_loan_pct: float = 0.5             # of fixed investment
    lt_rate: float = 0.08
    lt_grace: int = 2
    lt_repay: int = 7
    st_loan_pct: float = 0.5             # of working capital
    st_rate: float = 0.10
    # tax, subsidy, terminal value
    tax_rate: float = 0.20
    tax_holiday: int = 0
    op_subsidy: float = 0.0              # per operation year, domestic currency, base prices
    salvage_pct: float = 0.0
    # lists
    products: list = field(default_factory=list)
    capex: list = field(default_factory=list)
    costs: list = field(default_factory=list)

    @property
    def horizon(self) -> int:
        return self.construction_years + self.operation_years

    def normalized_phasing(self) -> list:
        c = max(1, self.construction_years)
        vals = [max(0.0, float(v)) for v in list(self.phasing)[:c]]
        vals += [0.0] * (c - len(vals))
        total = sum(vals)
        if total <= 0.0:
            return [1.0 / c] * c
        return [v / total for v in vals]

    def validate(self) -> list:
        """Error codes (keys in i18n); empty list when the project can be computed."""
        errs = []
        if self.construction_years < 1 or self.operation_years < 1:
            errs.append("err.period")
        elif self.horizon > MAX_HORIZON:
            errs.append("err.horizon")
        if self.exchange_rate <= 0:
            errs.append("err.fx")
        if not (0.0 <= self.equity_domestic_pct <= 1.0 and 0.0 <= self.st_loan_pct <= 1.0
                and self.subsidy_pct >= 0.0 and self.lt_loan_pct >= 0.0):
            errs.append("err.equity")
        elif self.subsidy_pct + self.lt_loan_pct > 1.0 + 1e-9:
            errs.append("err.funding")
        return errs

    def to_dict(self) -> dict[str, Any]:
        from dataclasses import asdict
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        lists = ("products", "capex", "costs")
        p = cls(**{k: v for k, v in _pick(cls, d).items() if k not in lists})
        for name in ("base_year", "construction_years", "operation_years", "ramp_years",
                     "lt_grace", "lt_repay", "tax_holiday"):
            setattr(p, name, int(getattr(p, name)))
        for name in ("fx_parity", "current_prices", "recover_nwc"):
            setattr(p, name, bool(getattr(p, name)))
        p.products = [Product(**_pick(Product, x)) for x in d.get("products", [])][:MAX_PRODUCTS]
        for x in p.products:
            x.export_share = _clip01(x.export_share)
        p.capex = [CapexItem(**_pick(CapexItem, x)) for x in d.get("capex", [])]
        for c in p.capex:
            c.life = int(c.life)
            c.foreign_pct = _clip01(c.foreign_pct)
            if c.category not in CAPEX_CATS:
                c.category = "machinery"
        p.costs = [CostItem(**_pick(CostItem, x)) for x in d.get("costs", [])]
        for c in p.costs:
            c.product = int(c.product)
            c.foreign_pct = _clip01(c.foreign_pct)
            if c.category not in COST_CATS:
                c.category = "overhead"
            if c.behavior not in BEHAVIORS:
                c.behavior = "var"
        return p
