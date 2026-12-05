"""Financial model: schedules and performance measures. Pure Python, no Qt.

Simplifications (stated so results can be judged):
- Cash flows are nominal. Domestic amounts escalate with domestic inflation, foreign
  amounts with foreign inflation and the projected exchange rate (parity or manual).
- Fixed investment is escalated during construction; contingency is a percentage of all items.
- Long-term loan draws and subsidy are percentages of each year's fixed investment; equity
  is the remainder. Interest during construction is capitalized into the loan and is not
  added to the depreciation base. Equal-principal repayment after the grace period.
- Short-term loan is a percentage of net working capital, drawn at the start of each year
  and repaid at the end of the horizon; interest is charged on the year's balance.
- Tax: loss carry-forward without expiry; no tax during the holiday years (profits in those
  years do not use losses). The project cash flow uses tax on EBIT, the equity cash flow
  uses actual tax. Subsidies are not taxed and do not reduce the depreciation base.
- Shared production costs are allocated to products by sales value.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import accumulate
from typing import Optional

from . import finance as fin
from .model import CAPEX_CATS, COST_CATS, Project


@dataclass(frozen=True)
class Scenario:
    """Multipliers applied on top of the project inputs (sensitivity analysis)."""
    price: float = 1.0
    volume: float = 1.0
    var_cost: float = 1.0
    fixed_cost: float = 1.0
    capex: float = 1.0


# Row keys per schedule. "sales" gets per-product "units:<i>" and "rev:<i>" rows after "util".
SCHEDULES: dict[str, list[str]] = {
    "sales": ["util", "rev_dom", "rev_exp", "rev_total"],
    "income": ["rev_total", "op_subsidy", "prod_cost", "ebitda", "depreciation", "ebit",
               "int_lt", "int_st", "ebt", "tax", "net_profit"],
    "debt": ["lt_open", "lt_draw", "lt_idc", "lt_principal", "lt_close", "int_lt",
             "st_bal", "int_st", "debt_service", "cfads", "dscr"],
    "cashflow": ["ebitda", "unlev_tax", "capex", "d_nwc", "nwc_recovery", "salvage",
                 "pcf", "pcf_cum", "pcf_disc", "ecf", "ecf_cum"],
}


@dataclass
class Result:
    years: list
    rows: dict
    labels: dict                 # dynamic row labels (product names)
    metrics: dict
    warnings: list
    first_operation_index: int
    invest_est: dict = field(default_factory=dict)   # category -> [domestic, foreign], base prices
    contingency_est: list = field(default_factory=lambda: [0.0, 0.0])
    stable_index: int = 0        # first year of full utilization


def _tax(base: list, rate: float, hol_start: int, hol_years: int) -> list:
    loss = 0.0
    out = []
    for t, b in enumerate(base):
        if b < 0.0:
            loss += -b
            out.append(0.0)
        elif hol_start <= t < hol_start + hol_years:
            out.append(0.0)
        else:
            use = min(loss, b)
            loss -= use
            out.append((b - use) * rate)
    return out


def _clip01(v: float) -> float:
    return max(0.0, min(1.0, v))


def compute(p: Project, sc: Scenario = Scenario()) -> Result:
    errs = p.validate()
    if errs:
        raise ValueError(errs[0])
    H, C, N = p.horizon, p.construction_years, p.operation_years
    rng = range(H)
    years = [p.base_year + k for k in rng]
    warnings: list = []
    if not p.products:
        warnings.append("w.no_products")

    # price indices
    esc = p.current_prices
    di = [(1.0 + p.inflation_domestic) ** k if esc else 1.0 for k in rng]
    fi = [(1.0 + p.inflation_foreign) ** k if esc else 1.0 for k in rng]
    if not esc:
        fxi = [1.0] * H
    elif p.fx_parity:
        fxi = [di[k] / fi[k] for k in rng]
    else:
        fxi = [(1.0 + p.fx_growth) ** k for k in rng]
    fx_exp = [p.exchange_rate * fi[t] * fxi[t] for t in rng]   # export price -> domestic currency

    def fac(f: float, t: int) -> float:
        """Escalation factor of an item with foreign share f."""
        return (1.0 - f) * di[t] + f * fi[t] * fxi[t]

    ph = p.normalized_phasing()

    # utilization
    util = [0.0] * H
    for j in range(N):
        if p.ramp_years > 0 and j < p.ramp_years:
            u = p.util_first + (p.util_max - p.util_first) * j / p.ramp_years
        else:
            u = p.util_max
        util[C + j] = _clip01(u)
    stable = C + min(max(p.ramp_years, 0), N - 1)

    # production and sales
    rows: dict = {}
    labels: dict = {}
    n = len(p.products)
    rev_dom, rev_exp = [0.0] * H, [0.0] * H
    for i, pr in enumerate(p.products):
        share = _clip01(pr.export_share)
        units = [pr.capacity * util[t] * sc.volume for t in rng]
        dom = [units[t] * (1.0 - share) * pr.price_dom * di[t] * sc.price for t in rng]
        exp = [units[t] * share * pr.price_exp * fx_exp[t] * sc.price for t in rng]
        rows[f"units:{i}"], rows[f"rev:{i}"] = units, [dom[t] + exp[t] for t in rng]
        labels[f"units:{i}"] = f"{pr.name} ({pr.unit})"
        labels[f"rev:{i}"] = pr.name
        for t in rng:
            rev_dom[t] += dom[t]
            rev_exp[t] += exp[t]
    rev_total = [rev_dom[t] + rev_exp[t] for t in rng]
    weights = []
    for i in range(n):
        weights.append([rows[f"rev:{i}"][t] / rev_total[t] if rev_total[t] > 0 else
                        (1.0 / n if util[t] > 0 else 0.0) for t in rng])

    # production costs by category, with allocation to products
    cost = {c: [0.0] * H for c in COST_CATS}
    pcost = {(i, c): [0.0] * H for i in range(n) for c in COST_CATS}
    var_total, fix_total = [0.0] * H, [0.0] * H
    for it in p.costs:
        f = _clip01(it.foreign_pct)
        if it.behavior == "var":
            ser = [it.amount * util[t] * sc.volume * fac(f, t) * sc.var_cost if t >= C else 0.0 for t in rng]
        else:
            ser = [it.amount * fac(f, t) * sc.fixed_cost if t >= C else 0.0 for t in rng]
        tgt = var_total if it.behavior == "var" else fix_total
        for t in rng:
            cost[it.category][t] += ser[t]
            tgt[t] += ser[t]
        if 1 <= it.product <= n:
            for t in rng:
                pcost[(it.product - 1, it.category)][t] += ser[t]
        else:
            for i in range(n):
                for t in rng:
                    pcost[(i, it.category)][t] += ser[t] * weights[i][t]
    prod_cost = [sum(cost[c][t] for c in COST_CATS) for t in rng]
    op_subsidy = [p.op_subsidy * di[t] if t >= C else 0.0 for t in rng]

    # fixed investment, escalation and depreciation
    invest_est = {c: [0.0, 0.0] for c in CAPEX_CATS}
    capex = [0.0] * H
    dep_cat = {c: [0.0] * H for c in CAPEX_CATS}
    for it in p.capex:
        f = _clip01(it.foreign_pct)
        invest_est[it.category][0] += it.amount * (1.0 - f)
        invest_est[it.category][1] += it.amount * f
        item_total = it.amount * (1.0 + p.contingency) * sc.capex
        for t in range(C):
            capex[t] += item_total * ph[t] * fac(f, t)
        if it.life > 0:
            base = item_total * sum(ph[t] * fac(f, t) for t in range(C))
            for j in range(min(it.life, N)):
                dep_cat[it.category][C + j] += base / it.life
    contingency_est = [p.contingency * sum(v[0] for v in invest_est.values()),
                       p.contingency * sum(v[1] for v in invest_est.values())]
    capex_total = sum(capex)
    dep = [sum(dep_cat[c][t] for c in CAPEX_CATS) for t in rng]

    # long-term loan, subsidy, equity during construction
    sub = [capex[t] * p.subsidy_pct for t in rng]
    lt_draw = [capex[t] * p.lt_loan_pct for t in rng]
    eq = [capex[t] - sub[t] - lt_draw[t] for t in rng]
    lt_open, lt_close = [0.0] * H, [0.0] * H
    lt_idc, int_lt, lt_prin = [0.0] * H, [0.0] * H, [0.0] * H
    bal = 0.0
    for t in range(C):
        lt_open[t] = bal
        lt_idc[t] = bal * p.lt_rate
        bal += lt_draw[t] + lt_idc[t]
        lt_close[t] = bal
    start_bal = bal
    for j in range(N):
        t = C + j
        lt_open[t] = bal
        int_lt[t] = bal * p.lt_rate
        pay = 0.0
        if p.lt_repay > 0 and p.lt_grace <= j < p.lt_grace + p.lt_repay:
            pay = min(bal, start_bal / p.lt_repay)
        lt_prin[t] = pay
        bal -= pay
        lt_close[t] = bal
    if bal > 1e-6 * max(1.0, capex_total):
        warnings.append("w.loan_not_repaid")

    # working capital
    def days(series: list, d: float) -> list:
        return [series[t] * d / 365.0 for t in rng]
    wc_rm = days([cost["raw"][t] + cost["supplies"][t] for t in rng], p.rm_days)
    wc_fg = days(prod_cost, p.fg_days)
    wc_rec = days(rev_total, p.rec_days)
    wc_cash = days(prod_cost, p.cash_days)
    wc_pay = days([cost["raw"][t] + cost["supplies"][t] + cost["utilities"][t] + cost["energy"][t]
                   for t in rng], p.pay_days)
    nwc = [wc_rm[t] + wc_fg[t] + wc_rec[t] + wc_cash[t] - wc_pay[t] for t in rng]
    d_nwc = [nwc[t] - (nwc[t - 1] if t else 0.0) for t in rng]
    nwc_rec = [0.0] * H
    if p.recover_nwc:
        nwc_rec[-1] = nwc[-1]
    nwc_req = nwc[stable]          # requirement in the first year of full utilization

    # short-term loan
    st_bal = [p.st_loan_pct * max(0.0, nwc[t]) for t in rng]
    int_st = [p.st_rate * st_bal[t] for t in rng]
    st_draw = [max(0.0, st_bal[t] - (st_bal[t - 1] if t else 0.0)) for t in rng]
    st_repay = [max(0.0, (st_bal[t - 1] if t else 0.0) - st_bal[t]) for t in rng]
    st_repay[-1] += st_bal[-1]

    # income statement
    ebitda = [rev_total[t] + op_subsidy[t] - prod_cost[t] for t in rng]
    ebit = [ebitda[t] - dep[t] for t in rng]
    interest = [int_lt[t] + int_st[t] for t in rng]
    ebt = [ebit[t] - interest[t] for t in rng]
    tax = _tax(ebt, p.tax_rate, C, p.tax_holiday)
    unlev_tax = _tax(ebit, p.tax_rate, C, p.tax_holiday)
    net = [ebt[t] - tax[t] for t in rng]
    salvage = [0.0] * H
    salvage[-1] = p.salvage_pct * capex_total

    # cash flows
    pcf = [ebitda[t] - unlev_tax[t] - capex[t] - d_nwc[t] + nwc_rec[t] + salvage[t] for t in rng]
    ecf = [ebitda[t] - interest[t] - tax[t] - capex[t] + sub[t] + lt_draw[t] - lt_prin[t]
           + st_draw[t] - st_repay[t] - d_nwc[t] + nwc_rec[t] + salvage[t] for t in rng]
    r = p.discount_rate
    debt_service = [lt_prin[t] + int_lt[t] + int_st[t] for t in rng]
    # cash available for debt service: working capital growth net of what the short-term loan funds
    cfads = [ebitda[t] - tax[t] - d_nwc[t] + st_bal[t] - (st_bal[t - 1] if t else 0.0) for t in rng]
    dscr = [cfads[t] / debt_service[t] if debt_service[t] > 1e-9 else 0.0 for t in rng]
    dscr_vals = [dscr[t] for t in rng if debt_service[t] > 1e-9]

    # break-even utilization per year
    be_util = [0.0] * H
    for t in range(C, H):
        vol = util[t] * sc.volume
        contribution = (rev_total[t] - var_total[t]) / vol if vol > 0 else 0.0
        if contribution > 0:
            be_util[t] = (fix_total[t] + dep[t] + interest[t] - op_subsidy[t]) / contribution

    fin_costs = list(interest)
    total_cost = [prod_cost[t] + dep[t] + fin_costs[t] for t in rng]
    rows.update({
        "util": util, "rev_dom": rev_dom, "rev_exp": rev_exp, "rev_total": rev_total,
        "var_cost": var_total, "fixed_cost": fix_total, "prod_cost": prod_cost,
        "op_subsidy": op_subsidy, "ebitda": ebitda, "depreciation": dep, "ebit": ebit,
        "int_lt": int_lt, "int_st": int_st, "fin_costs": fin_costs, "total_cost": total_cost,
        "ebt": ebt, "tax": tax, "net_profit": net, "be_util": be_util,
        "lt_open": lt_open, "lt_draw": lt_draw, "lt_idc": lt_idc, "lt_principal": lt_prin,
        "lt_close": lt_close, "st_bal": st_bal, "st_draw": st_draw, "st_repay": st_repay,
        "debt_service": debt_service, "cfads": cfads, "dscr": dscr,
        "sub": sub, "eq": eq, "eq_dom": [e * p.equity_domestic_pct for e in eq],
        "eq_for": [e * (1.0 - p.equity_domestic_pct) for e in eq],
        "wc_rm": wc_rm, "wc_fg": wc_fg, "wc_rec": wc_rec, "wc_cash": wc_cash, "wc_pay": wc_pay,
        "nwc": nwc, "d_nwc": d_nwc, "nwc_recovery": nwc_rec, "salvage": salvage,
        "unlev_tax": unlev_tax, "capex": capex, "pcf": pcf, "pcf_cum": list(accumulate(pcf)),
        "pcf_disc": [pcf[t] / (1.0 + r) ** t for t in rng], "ecf": ecf,
        "ecf_cum": list(accumulate(ecf)),
    })
    for c in COST_CATS:
        rows[f"cost:{c}"] = cost[c]
    for c in CAPEX_CATS:
        rows[f"dep:{c}"] = dep_cat[c]
    for (i, c), ser in pcost.items():
        rows[f"pc:{i}:{c}"] = ser
    for i in range(n):
        rows[f"pdep:{i}"] = [dep[t] * weights[i][t] for t in rng]
        rows[f"pfin:{i}"] = [fin_costs[t] * weights[i][t] for t in rng]

    idc = sum(lt_idc)
    total_capital = capex_total + idc + nwc_req
    src_sub = sum(sub)
    src_lt = sum(lt_draw) + idc
    src_st = p.st_loan_pct * nwc_req
    src_equity = total_capital - src_sub - src_lt - src_st
    pv_capex = sum(capex[t] / (1.0 + r) ** t for t in rng)
    npv_p = fin.npv(r, pcf)
    metrics = {
        "fixed_invest_base": sum(v[0] + v[1] for v in invest_est.values()) + sum(contingency_est),
        "capex": capex_total, "idc": idc, "nwc_req": nwc_req, "total_capital": total_capital,
        "src_subsidy": src_sub, "src_equity": src_equity,
        "src_eq_dom": src_equity * p.equity_domestic_pct,
        "src_eq_for": src_equity * (1.0 - p.equity_domestic_pct),
        "src_lt": src_lt, "src_st": src_st,
        "npv": npv_p, "irr": fin.irr(pcf), "mirr": fin.mirr(pcf, r, r),
        "payback": fin.payback(pcf), "payback_disc": fin.payback(pcf, r),
        "npv_equity": fin.npv(p.equity_discount_rate, ecf), "irr_equity": fin.irr(ecf),
        "dscr_min": min(dscr_vals) if dscr_vals else None,
        "dscr_avg": sum(dscr_vals) / len(dscr_vals) if dscr_vals else None,
        "break_even": be_util[stable] if be_util[stable] > 0 else None,
        "pi": 1.0 + npv_p / pv_capex if pv_capex > 0 else None,
    }
    return Result(years, rows, labels, metrics, warnings, C, invest_est, contingency_est, stable)
