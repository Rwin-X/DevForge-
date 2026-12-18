import json
import math

import pytest

from comfar_lite.core.calc import compute
from comfar_lite.core.examples import list_examples
from comfar_lite.core.model import Project
from comfar_lite.core.storage import load_project
from comfar_lite.core.studies import STUDIES, build_study

EXAMPLES = list_examples()
VIABLE = {"01_dairy_plant", "02_ceramic_tiles_export", "03_greenhouse_export", "04_solar_pv_5mw", "06_hydraulic_jacks"}


def test_six_examples_are_bundled_with_bilingual_names():
    assert len(EXAMPLES) == 6
    for name, _ in EXAMPLES:
        assert " | " in name


@pytest.mark.parametrize("name,path", EXAMPLES, ids=[p.stem for _, p in EXAMPLES])
def test_example_is_valid_and_consistent(name, path):
    p = load_project(path)
    assert p.validate() == [] and p.products and p.capex and p.costs
    r = compute(p)
    assert not r.warnings and r.rows["lt_close"][-1] < 1e-6
    m = r.metrics
    assert math.isclose(m["src_subsidy"] + m["src_equity"] + m["src_lt"] + m["src_st"], m["total_capital"])
    assert (m["npv"] > 0) == (path.stem in VIABLE)
    for key in STUDIES:
        t = build_study(key, p, r)
        assert all(len(row.values) == len(t.headers) for row in t.rows)


def test_examples_cover_different_features():
    ps = {path.stem: load_project(path) for _, path in EXAMPLES}
    assert any(p.tax_holiday > 0 for p in ps.values())
    assert any(not p.fx_parity for p in ps.values())
    assert any(pr.export_share > 0 for p in ps.values() for pr in p.products)
    assert any(p.subsidy_pct > 0 for p in ps.values())
    assert max(p.operation_years for p in ps.values()) == 25


def test_old_format_is_rejected(tmp_path):
    f = tmp_path / "old.json"
    f.write_text(json.dumps({"format": 1, "project": Project().to_dict()}))
    with pytest.raises(ValueError):
        load_project(f)
