import csv
import math

from comfar_lite.core.calc import compute
from comfar_lite.core.i18n import TEXT, header_text, tr_label
from comfar_lite.core.sample import sample_project
from comfar_lite.core.studies import STUDIES, YEARLY, build_study
from comfar_lite.ui.views import write_csv


def _all():
    p = sample_project()
    r = compute(p)
    return p, r, {k: build_study(k, p, r) for k in STUDIES}


def test_all_studies_have_consistent_shape_and_translated_labels():
    p, r, tables = _all()
    assert set(tables) == set(STUDIES)
    for key, t in tables.items():
        for row in t.rows:
            assert len(row.values) == len(t.headers), key
            assert row.label in TEXT or row.label in {x.name for x in p.products}, row.label
        for h in t.headers:
            assert isinstance(h, int) or h in TEXT or h in {x.name for x in p.products}, h
        if t.note:
            assert t.note in TEXT
    for key in YEARLY:
        assert tables[key].headers[:len(r.years)] == r.years


def test_fixed_investment_totals():
    p, r, tables = _all()
    rows = {x.label: x.values for x in tables["fixed_investment"].rows}
    total = rows["r.fi_total"][2]
    assert math.isclose(total, r.metrics["fixed_invest_base"])
    cats = sum(v[2] for k, v in rows.items() if k.startswith("ci."))
    assert math.isclose(cats, total)
    assert math.isclose(rows["ci.contingency"][2], 0.05 * (total - rows["ci.contingency"][2]), rel_tol=1e-9)
    assert rows["r.fi_current"][2] == r.metrics["capex"]


def test_total_capital_sources_match_uses():
    _, r, tables = _all()
    rows = {x.label: x.values for x in tables["total_capital"].rows}
    assert math.isclose(rows["m.total_capital"][0], rows["src.total"][0])
    assert math.isclose(rows["m.total_capital"][0],
                        rows["r.fi_current"][0] + rows["r.lt_idc"][0] + rows["r.nwc_req"][0])


def test_cost_price_total_equals_cost_and_unit_costs():
    p, r, _ = _all()
    t = build_study("cost_price", p, r)
    last = t.rows[-1]
    s = r.stable_index
    assert math.isclose(last.values[0], r.rows["total_cost"][s], rel_tol=1e-9)
    units_a = r.rows["units:0"][s]
    assert math.isclose(last.values[2] * units_a + last.values[3] * r.rows["units:1"][s],
                        last.values[0], rel_tol=1e-9)
    # a different year can be chosen
    assert build_study("cost_price", p, r, 3).rows[-1].values[0] == r.rows["total_cost"][3]


def test_yearly_totals_columns():
    _, r, tables = _all()
    rows = {x.label: x.values for x in tables["production_cost"].rows}
    assert math.isclose(rows["r.total_cost"][-1], sum(r.rows["total_cost"]))
    wc = {x.label: x.values for x in tables["working_capital"].rows}
    assert wc["r.nwc"][-1] is None


def test_labels_and_csv(tmp_path):
    p, r, tables = _all()
    assert tr_label("Product A", "fa") == "Product A" and tr_label("cc.raw", "fa") == "مواد خام"
    assert header_text(2030, "fa") == "۲۰۳۰"
    path = tmp_path / "x.csv"
    write_csv(str(path), tables["revenue_cost"], "fa")
    rows = list(csv.reader(open(path, encoding="utf-8-sig")))
    assert rows[0][1] == "۲۰۲۷" and rows[1][0] == "فروش داخلی"
    assert len(rows) == len(tables["revenue_cost"].rows) + 1


def test_share_columns_are_percent_formatted():
    p, r, tables = _all()
    for key, col in (("fixed_investment", 3), ("total_capital", 1), ("cost_price", 1)):
        for row in tables[key].rows:
            if row.values[col] is not None:
                assert row.fmt_at(col) == "pct", (key, row.label)
