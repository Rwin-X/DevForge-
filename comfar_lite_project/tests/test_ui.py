import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from comfar_lite.core.i18n import fmt_num, tr
from comfar_lite.core.sample import sample_project
from comfar_lite.core.storage import load_project, save_project
from comfar_lite.ui.main_window import NAV, MainWindow
from comfar_lite.ui.settings import Settings


@pytest.fixture
def win(qtbot, tmp_path):
    w = MainWindow(settings=Settings("comfar_test", path=str(tmp_path / "s.ini")))
    qtbot.addWidget(w)
    yield w
    QApplication.setLayoutDirection(Qt.LayoutDirection.LeftToRight)


def test_initial_result_and_all_pages_exist(win):
    assert win.state.result is not None and win.state.result.metrics["npv"] > 0
    assert set(win.views) == {k for k, _ in NAV}
    assert win.views["results"].tiles[0].value.text() == fmt_num(win.state.result.metrics["npv"], "en")


def test_editing_a_domestic_price_changes_npv(win):
    base = win.state.result.metrics["npv"]
    win.views["products"].table.item(0, 3).setText("1300")
    win.state.recalc()
    assert win.state.project.products[0].price_dom == 1300.0
    assert win.state.result.metrics["npv"] > base


def test_percent_columns_roundtrip(win):
    t = win.views["products"].table
    assert t.item(0, 5).text() == "30"
    t.item(0, 5).setText("۵۰")
    assert win.state.project.products[0].export_share == 0.5


def test_persian_digits_are_parsed_in_tables(win):
    win.views["costs"].table.item(0, 2).setText("۶٬۰۰۰٬۰۰۰")
    assert win.state.project.costs[0].amount == 6_000_000.0


def test_category_choice_cells(win):
    inv = win.views["investment"]
    assert inv.table.item(0, 1).text() == tr("ci.land", "en")
    item = inv.table.item(3, 1)
    item.setData(Qt.ItemDataRole.UserRole, "civil")
    assert win.state.project.capex[3].category == "civil"
    win._toggle_lang()
    assert inv.table.item(0, 1).text() == tr("ci.land", "fa")
    assert inv.table.item(3, 1).text() == tr("ci.civil", "fa")
    assert win.state.project.capex[3].category == "civil"


def test_participation_fields_are_linked(win):
    v = win.views["project"]
    v.part_dom.setValue(40.0)
    assert v.part_for.value() == 60.0
    assert win.state.project.equity_domestic_pct == pytest.approx(0.4)
    v.part_for.setValue(10.0)
    assert win.state.project.equity_domestic_pct == pytest.approx(0.9)


def test_language_switch_rtl_and_back(win):
    win._toggle_lang()
    assert win.state.lang == "fa"
    assert QApplication.layoutDirection() == Qt.LayoutDirection.RightToLeft
    assert win.settings.get("lang", "en", str) == "fa"
    total = win.state.result.metrics["total_capital"]
    assert win.views["financing"].tiles[0][0].value.text() == fmt_num(total, "fa")
    win._toggle_lang()
    assert QApplication.layoutDirection() == Qt.LayoutDirection.LeftToRight
    assert win.views["financing"].tiles[0][0].value.text() == fmt_num(total, "en")


def test_changing_construction_resets_phasing(win):
    win.views["project"].constr.setValue(3)
    assert len(win.state.project.phasing) == 3
    assert abs(sum(win.state.project.phasing) - 100.0) < 1e-9
    assert "33.3333" in win.views["investment"].phasing.text()


def test_invalid_horizon_is_reported(win):
    errors = []
    win.state.error.connect(errors.append)
    win.views["project"].constr.setValue(30)
    win.views["project"].oper.setValue(40)
    win.state.recalc()
    assert win.state.result is None and errors[-1] == "err.horizon"
    assert win.views["results"].tiles[0].value.text() == "-"


def test_studies_view_renders_every_study(win):
    v = win.views["studies"]
    for i in range(v.combo.count()):
        v.combo.setCurrentIndex(i)
        assert v.table.rowCount() > 0 and v.table.columnCount() > 0
    v.combo.setCurrentIndex(v.combo.findData("cost_price"))
    assert v.table.columnCount() == 2 + len(win.state.project.products)
    win._toggle_lang()
    assert v.combo.currentText() == tr("st.cost_price", "fa")


def test_financing_inputs_drive_the_model(win):
    v = win.views["financing"]
    v.lt_pct.setValue(60.0)
    v.subsidy.setValue(10.0)
    p = win.state.project
    assert p.lt_loan_pct == pytest.approx(0.6) and p.subsidy_pct == pytest.approx(0.1)
    win.state.recalc()
    assert win.state.result is None or win.state.result.metrics["src_lt"] > 0


def test_save_open_roundtrip(win, tmp_path):
    path = tmp_path / "p.json"
    save_project(path, win.state.project)
    win.views["products"].table.item(0, 3).setText("1")
    win.state.replace_project(load_project(path))
    win._reload_views()
    assert win.state.project == sample_project()
    assert win.views["products"].table.item(0, 3).text() == "1200"


def test_open_example_replaces_project_and_updates_views(win):
    from comfar_lite.core.examples import list_examples
    name, path = list_examples()[3]
    assert win._load_file(path)
    assert win.state.project.name == name
    assert win.project_label.text() == name
    assert win.views["products"].table.item(0, 0).text() == "Electricity sold"
    assert win.state.result.metrics["npv"] > 0
    assert not win._load_file(path.parent / "missing.json")


def test_every_page_survives_error_state_empty_project_and_language_switch(win):
    from comfar_lite.core.model import CapexItem, CostItem, Product, Project
    win.state.replace_project(Project(products=[], capex=[], costs=[]))
    win._reload_views()
    for lang_toggle in range(2):
        for key in win.views:
            win._on_nav(key)
            win.views[key].retranslate()
        win._toggle_lang()
    win.views["project"].constr.setValue(30)
    win.views["project"].oper.setValue(40)
    win.state.recalc()
    assert win.state.result is None
    for key in win.views:
        win.views[key].retranslate()
        win.views[key].load()
    win.views["project"].oper.setValue(10)
    win.state.recalc()
    assert win.state.result is not None
    assert win.state.result.warnings == ["w.no_products"]
    win.state.replace_project(Project(products=[Product()], capex=[CapexItem()], costs=[CostItem()]))
    win._reload_views()
    assert win.state.result is not None
