import math

from comfar_lite.core import finance as fin
from comfar_lite.core.calc import SCHEDULES, Scenario, compute
from comfar_lite.core.model import COST_CATS, Project
from comfar_lite.core.sample import sample_project
from comfar_lite.core.sensitivity import run_sensitivity


def test_irr_known_value():
    assert math.isclose(fin.irr([-100, 60, 60]), 0.130662, abs_tol=1e-5)
    assert fin.irr([100, 50]) is None


def test_npv_and_payback():
    assert math.isclose(fin.npv(0.1, [-100, 110]), 0.0, abs_tol=1e-9)
    assert math.isclose(fin.payback([-100, 60, 60]), 2 + 40 / 60)
    assert fin.payback([-100, 10, 10]) is None


def test_mirr_between_rates():
    m = fin.mirr([-100, 50, 50, 50], 0.1, 0.1)
    assert 0.0 < m < fin.irr([-100, 50, 50, 50])


def test_sample_runs_and_identities():
    p = sample_project()
    r = compute(p)
    H = p.horizon
    assert all(len(v) == H for v in r.rows.values())
    assert math.isclose(sum(r.rows["capex"]), r.metrics["capex"])
    assert r.rows["lt_close"][-1] < 1e-6 and not r.warnings
    assert r.metrics["npv"] > 0 and 0 < r.metrics["irr"] < 1
    for t in range(H):
        assert math.isclose(r.rows["net_profit"][t], r.rows["ebt"][t] - r.rows["tax"][t], abs_tol=1e-6)
        assert math.isclose(r.rows["prod_cost"][t], sum(r.rows[f"cost:{c}"][t] for c in COST_CATS), abs_tol=1e-6)
        assert math.isclose(r.rows["rev_total"][t], r.rows["rev_dom"][t] + r.rows["rev_exp"][t], abs_tol=1e-6)
        # allocation to products keeps totals
        alloc = sum(r.rows[f"pc:{i}:{c}"][t] for i in range(2) for c in COST_CATS)
        assert math.isclose(alloc, r.rows["prod_cost"][t], rel_tol=1e-9, abs_tol=1e-6)
    assert math.isclose(r.rows["pcf_cum"][-1], sum(r.rows["pcf"]))
    for keys in SCHEDULES.values():
        for k in keys:
            assert k in r.rows


def test_sources_equal_uses():
    m = compute(sample_project()).metrics
    sources = m["src_subsidy"] + m["src_equity"] + m["src_lt"] + m["src_st"]
    assert math.isclose(sources, m["total_capital"])
    assert math.isclose(m["src_eq_dom"] + m["src_eq_for"], m["src_equity"])
    assert math.isclose(m["src_eq_dom"] / m["src_equity"], 0.7)


def test_equity_cash_flow_construction_matches_equity_contribution():
    r = compute(sample_project())
    C = 2
    for t in range(C):
        assert math.isclose(-r.rows["ecf"][t], r.rows["eq"][t], rel_tol=1e-9)


def test_parity_makes_foreign_share_escalate_like_domestic():
    p = sample_project()
    for c in p.costs:
        c.foreign_pct = 1.0
    parity = compute(p).rows["prod_cost"]
    p2 = sample_project()
    for c in p2.costs:
        c.foreign_pct = 0.0
    assert all(math.isclose(a, b, rel_tol=1e-9) for a, b in zip(parity, compute(p2).rows["prod_cost"]))
    p.fx_parity = False
    p.fx_growth = 0.10
    assert compute(p).rows["prod_cost"][-1] > parity[-1]


def test_constant_prices_remove_escalation():
    p = sample_project()
    p.current_prices = False
    r = compute(p)
    ops = r.rows["rev_total"][5:]  # full-utilization years
    assert math.isclose(ops[0], ops[-1], rel_tol=1e-9)


def test_scenario_monotonic():
    p = sample_project()
    base = compute(p).metrics["npv"]
    assert compute(p, Scenario(price=1.1)).metrics["npv"] > base
    assert compute(p, Scenario(capex=1.1)).metrics["npv"] < base
    assert compute(p, Scenario(var_cost=1.1)).metrics["npv"] < base
    assert compute(p, Scenario(fixed_cost=1.1)).metrics["npv"] < base


def test_no_loan_means_no_dscr_from_lt():
    p = sample_project()
    p.lt_loan_pct = 0.0
    p.st_loan_pct = 0.0
    m = compute(p).metrics
    assert m["dscr_min"] is None and m["src_lt"] == 0.0


def test_tax_holiday_removes_tax_in_those_years():
    p = sample_project()
    p.tax_holiday = 3
    r = compute(p)
    assert all(r.rows["tax"][t] == 0.0 for t in range(2, 5))
    assert compute(sample_project()).metrics["npv_equity"] < r.metrics["npv_equity"]


def test_validation():
    assert Project(construction_years=30, operation_years=40).validate() == ["err.horizon"]
    assert "err.funding" in Project(subsidy_pct=0.5, lt_loan_pct=0.6).validate()
    assert Project(exchange_rate=0).validate() == ["err.fx"]


def test_roundtrip_dict():
    p = sample_project()
    assert Project.from_dict(p.to_dict()) == p


def test_sensitivity_switching_value_zeroes_npv():
    p = sample_project()
    out = run_sensitivity(p.to_dict())
    sw = out["vars"]["price"]["switching"]
    assert sw is not None and sw < 0
    assert abs(compute(p, Scenario(price=1 + sw)).metrics["npv"]) < 1.0
    assert math.isclose(out["vars"]["price"]["points"][2][0], out["base"]["npv"])
