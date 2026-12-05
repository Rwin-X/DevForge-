import re
from pathlib import Path

from comfar_lite.core.calc import SCHEDULES, compute
from comfar_lite.core.i18n import LANGS, TEXT, fmt_num, fmt_pct, parse_number, parse_numbers, tr
from comfar_lite.core.report import build_report_html
from comfar_lite.core.sample import sample_project


def test_every_key_has_both_languages():
    for key, (en, fa) in TEXT.items():
        assert en.strip() and fa.strip(), key


def test_schedule_rows_and_variables_are_translated():
    from comfar_lite.core.model import BEHAVIORS, CAPEX_CATS, COST_CATS
    for c in CAPEX_CATS:
        assert f"ci.{c}" in TEXT
    for c in COST_CATS:
        assert f"cc.{c}" in TEXT
    for b in BEHAVIORS:
        assert f"bh.{b}" in TEXT
    for rows in SCHEDULES.values():
        for k in rows:
            assert f"r.{k}" in TEXT, k
    for name in SCHEDULES:
        assert f"sch.{name}" in TEXT
    from comfar_lite.core.sensitivity import VARIABLES
    for v in VARIABLES:
        assert f"v.{v}" in TEXT


def test_all_keys_used_in_ui_exist():
    pattern = re.compile(r"""\b(?:tr|T|_t)\(\s*["']([a-z_]+\.[a-z_]+|na)["']""")
    missing = []
    for path in Path("comfar_lite/ui").glob("*.py"):
        for key in pattern.findall(path.read_text(encoding="utf-8")):
            if key not in TEXT:
                missing.append((path.name, key))
    assert not missing


def test_number_formatting_and_parsing():
    assert fmt_num(1234567.4, "en") == "1,234,567"
    assert fmt_num(1234.5, "fa", 1) == "۱٬۲۳۴٫۵"
    assert fmt_pct(0.1234, "fa") == "۱۲٫۳٪"
    assert fmt_num(None, "fa") == tr("na", "fa")
    assert parse_number("۱٬۲۳۴٫۵") == 1234.5
    assert parse_number("1,234.5") == 1234.5
    assert parse_number("") == 0.0
    assert parse_numbers("۵۰، ۵۰") == [50.0, 50.0]


def test_report_is_bilingual():
    p = sample_project()
    html = build_report_html(p, compute(p))
    assert tr("rep.title", "en") in html and tr("rep.title", "fa") in html
    assert 'dir="rtl"' in html and "۱۲٫۰٪" in html
    assert tr("st.fixed_investment", "fa") in html and tr("st.cost_price", "en") in html
