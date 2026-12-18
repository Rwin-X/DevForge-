"""Randomized invariants: any valid project must compute, and the accounting must balance."""
import math
import random

import pytest

from comfar_lite.core.calc import Scenario, compute
from comfar_lite.core.model import (CAPEX_CATS, COST_CATS, CapexItem, CostItem, Product, Project)


def random_project(rng: random.Random) -> Project:
    C, N = rng.randint(1, 4), rng.randint(1, 25)
    n = rng.randint(0, 3)
    sub = rng.uniform(0, 0.3)
    p = Project(
        construction_years=C, operation_years=N, phasing=[rng.uniform(0, 1) for _ in range(C)],
        exchange_rate=rng.uniform(0.5, 50), fx_parity=rng.random() < 0.5, fx_growth=rng.uniform(-0.1, 0.3),
        current_prices=rng.random() < 0.8, inflation_domestic=rng.uniform(-0.02, 0.4),
        inflation_foreign=rng.uniform(-0.02, 0.1), equity_domestic_pct=rng.random(),
        discount_rate=rng.uniform(0.02, 0.4), equity_discount_rate=rng.uniform(0.02, 0.5),
        contingency=rng.uniform(0, 0.2), util_first=rng.uniform(0, 1), ramp_years=rng.randint(0, 6),
        util_max=rng.uniform(0.3, 1.0), rm_days=rng.uniform(0, 120), fg_days=rng.uniform(0, 90),
        rec_days=rng.uniform(0, 120), cash_days=rng.uniform(0, 60), pay_days=rng.uniform(0, 90),
        recover_nwc=rng.random() < 0.5, subsidy_pct=sub, lt_loan_pct=rng.uniform(0, 1 - sub),
        lt_rate=rng.uniform(0, 0.3), lt_grace=rng.randint(0, 5), lt_repay=rng.randint(0, 12),
        st_loan_pct=rng.random(), st_rate=rng.uniform(0, 0.3), tax_rate=rng.uniform(0, 0.5),
        tax_holiday=rng.randint(0, 5), op_subsidy=rng.uniform(0, 100_000), salvage_pct=rng.uniform(0, 0.2),
        products=[Product(f"P{i}", "u", rng.uniform(0, 1e5), rng.uniform(0, 500), rng.uniform(0, 50),
                          rng.random()) for i in range(n)],
        capex=[CapexItem(f"k{i}", rng.choice(CAPEX_CATS), rng.uniform(0, 5e6), rng.random(),
                         rng.randint(0, 30)) for i in range(rng.randint(0, 8))],
        costs=[CostItem(f"c{i}", rng.choice(COST_CATS), rng.uniform(0, 3e6), rng.random(),
                        rng.choice(["var", "fix"]), rng.randint(0, n + 1)) for i in range(rng.randint(0, 10))])
    return p


@pytest.mark.parametrize("seed", range(150))
def test_random_projects_balance(seed):
    rng = random.Random(seed)
    p = random_project(rng)
    assert p.validate() == []
    sc = Scenario(*(rng.uniform(0.7, 1.3) for _ in range(5)))
    r = compute(p, sc)
    H, C = p.horizon, p.construction_years
    for key, series in r.rows.items():
        assert len(series) == H, key
        assert all(math.isfinite(x) for x in series), key
    for t in range(H):
        assert math.isclose(r.rows["net_profit"][t], r.rows["ebt"][t] - r.rows["tax"][t], abs_tol=1e-6, rel_tol=1e-9)
        assert r.rows["tax"][t] >= 0 and r.rows["util"][t] <= 1.0
    m = r.metrics
    scale = max(1.0, m["total_capital"])
    sources = m["src_subsidy"] + m["src_equity"] + m["src_lt"] + m["src_st"]
    assert math.isclose(sources, m["total_capital"], rel_tol=1e-9, abs_tol=1e-9 * scale)
    assert m["src_equity"] >= -1e-6 * scale
    for t in range(C):
        assert math.isclose(-r.rows["ecf"][t], r.rows["eq"][t], rel_tol=1e-9, abs_tol=1e-6)
    n = len(p.products)
    if n:
        alloc = sum(r.rows[f"pc:{i}:{c}"][t] for i in range(n) for c in COST_CATS for t in range(H))
        assert math.isclose(alloc, sum(r.rows["prod_cost"]), rel_tol=1e-9, abs_tol=1e-6 * scale)
    assert r.rows["lt_close"][-1] >= -1e-6 * scale
    assert r.rows["lt_close"][-1] < 1e-6 * scale or "w.loan_not_repaid" in r.warnings
