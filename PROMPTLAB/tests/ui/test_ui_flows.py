import threading
import time

import pytest
from PyQt6.QtCore import Qt, QTimer

from promptlab.core.demo import seed_demo
from promptlab.core.domain.template import PromptSections
from promptlab.ui.main_window import NAV
from promptlab.ui import workers


def wait_idle(qtbot, page, timeout=20000):
    qtbot.waitUntil(lambda: page._handle is None, timeout=timeout)


def test_navigation_shows_every_module(qtbot, window):
    for key, _icon, title, _cls in NAV:
        window.nav.set_current(key)
        qtbot.wait(30)
        assert window.stack.currentWidget() is window.pages[key]
        assert window.page_title.text() == title
    assert [k for k, *_ in NAV] == ["dashboard", "prompts", "experiments", "models", "evaluation", "optimizer", "datasets", "analytics", "settings"]


def test_global_actions_navigate(qtbot, window):
    window.run_experiment()
    assert window.stack.currentWidget() is window.pages["experiments"]
    window.search.setText("needle")
    window.run_search()
    assert window.stack.currentWidget() is window.pages["prompts"]
    assert window.pages["prompts"].search.text() == "needle"


def test_workers_run_off_the_main_thread(qtbot, window):
    page = window.pages["dashboard"]
    seen = {}
    page.run_bg(lambda _c: seen.setdefault("thread", threading.get_ident()), on_result=lambda _r: seen.setdefault("done", True))
    qtbot.waitUntil(lambda: "done" in seen, timeout=5000)
    assert seen["thread"] != threading.get_ident()


def test_dashboard_empty_then_demo_load_and_remove(qtbot, window, ctx, monkeypatch):
    page = window.pages["dashboard"]
    window.show_page("dashboard")
    qtbot.waitUntil(lambda: page.t_requests.isVisible() and page._mode == "empty", timeout=5000)
    page._banner_primary()  # load demo data
    qtbot.waitUntil(lambda: page._mode == "demo", timeout=20000)
    assert ctx.analytics.overview().requests > 0
    monkeypatch.setattr("promptlab.ui.pages.dashboard.confirm", lambda *a, **k: True)
    page._banner_primary()  # remove demo data
    qtbot.waitUntil(lambda: page._mode == "empty", timeout=20000)
    assert ctx.analytics.overview().requests == 0


def test_prompt_editing_draft_and_version(qtbot, window, ctx, seeded, monkeypatch):
    _project, prompt, _model = seeded
    page = window.pages["prompts"]
    window.show_page("prompts")
    page._reload_tree(prompt.id)
    page._load_prompt(prompt.id)
    page.editors["context"].setPlainText("Extra context with {{topic}}")
    assert "topic" in page._var_inputs and "text" in page._var_inputs
    page._autosave_draft()
    sections, source = ctx.prompts.get_editable_sections(prompt.id)
    assert source == "draft" and sections.context.startswith("Extra context")
    assert len(ctx.prompts.list_versions(prompt.id)) == 1  # a draft is not a version
    monkeypatch.setattr("promptlab.ui.pages.prompt_workspace.prompt", lambda *a, **k: "added context")
    page.save_version()
    assert [v.version_number for v in ctx.prompts.list_versions(prompt.id)] == [2, 1]
    assert ctx.prompts.get_version(prompt.latest_version_id).sections.context == ""  # v1 untouched


def test_preview_renders_variables_and_flags_missing(qtbot, window, ctx, seeded):
    _p, prompt, _m = seeded
    page = window.pages["prompts"]
    window.show_page("prompts")
    page._reload_tree(prompt.id)
    page._load_prompt(prompt.id)
    assert "{{text}}" in page.preview_user.toPlainText()
    assert not page.preview_missing.isHidden() and "text" in page.preview_missing.text()
    page._var_inputs["text"].setText("hello world")
    assert "hello world" in page.preview_user.toPlainText() and page.preview_missing.isHidden()


def test_model_registry_saves_key_to_secret_store_only(qtbot, window, ctx):
    page = window.pages["models"]
    window.show_page("models")
    page.new_model()
    page.display_name.setText("OpenAI test")
    page.identifier.setText("some-model")
    page.key_field.setText("sk-ui-test-0123456789")
    page.save()
    model = next(m for m in ctx.models.list_models() if m.display_name == "OpenAI test")
    assert model.has_key and page.key_field.text() == ""
    assert "sk-ui-test" not in page.result.text() and page.model.rowCount() == 1
    assert page.model._rows[0]["key"] == "stored"


def test_model_registry_reports_validation_errors(qtbot, window):
    page = window.pages["models"]
    window.show_page("models")
    page.new_model()
    page.save()  # empty name and identifier
    assert page.result.text() and page.result.objectName() == "danger"


def _prepare_experiment(page, window, seeded, ident="mock-a", cases=3, ctx=None):
    _p, prompt, model = seeded
    window.show_page("experiments")
    page.refresh()
    page.prompt_combo.setCurrentIndex(page.prompt_combo.findData(prompt.id))
    page._on_prompt_changed()
    for i in range(page.model_list.count()):
        page.model_list.item(i).setCheckState(Qt.CheckState.Checked)
    table = page.manual_table
    table.setRowCount(cases)
    for r in range(cases):
        from PyQt6.QtWidgets import QTableWidgetItem
        table.setItem(r, 0, QTableWidgetItem(f"text number {r}"))
        table.setItem(r, 1, QTableWidgetItem("expected" if r == 0 else ""))


def test_experiment_runs_persists_and_ui_stays_responsive(qtbot, window, ctx, seeded):
    ctx.models.create(provider="mock", model_identifier="mock-slow", display_name="Slow")
    page = window.pages["experiments"]
    _prepare_experiment(page, window, seeded, cases=4)
    ticks = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    timer.start(20)
    page.run()
    assert page._handle is not None and not page.run_btn.isEnabled() and page.cancel_btn.isEnabled()
    wait_idle(qtbot, page)
    timer.stop()
    # 4 cases x (fast + slow model): at least 1 s of blocking work, yet the GUI thread kept ticking
    assert len(ticks) >= 20, f"event loop stalled: only {len(ticks)} ticks"
    runs = ctx.runner.list_runs(page._experiment_id)
    assert len(runs) == 8 and all(r.status == "success" for r in runs)
    qtbot.waitUntil(lambda: page.runs_model.rowCount() == 8, timeout=5000)
    assert page.input_combo.count() == 4 and page.cards_row.count() >= 2


def test_experiment_cancel_keeps_partial_results(qtbot, window, ctx, seeded):
    ctx.models.update(seeded[2].id, provider="mock", model_identifier="mock-slow", display_name="Mock A")
    page = window.pages["experiments"]
    _prepare_experiment(page, window, seeded, cases=12)
    page.run()
    qtbot.waitUntil(lambda: len(ctx.runner.list_runs(page._running_id)) >= 2, timeout=10000)
    page.cancel()
    wait_idle(qtbot, page)
    eid = page._experiment_id
    done = len(ctx.runner.list_runs(eid))
    assert 2 <= done < 12
    assert ctx.runner.get_experiment(eid).status == "cancelled"
    assert page.run_btn.isEnabled() and not page.cancel_btn.isEnabled()
    assert "Cancelled" in page.run_status.text()


def test_experiment_validation_message_without_models(qtbot, window, ctx, seeded):
    page = window.pages["experiments"]
    _prepare_experiment(page, window, seeded)
    for i in range(page.model_list.count()):
        page.model_list.item(i).setCheckState(Qt.CheckState.Unchecked)
    page.run()
    assert page.config_error.isVisibleTo(page) and "model" in page.config_error.text().lower()
    assert page._handle is None and ctx.runner.list_experiments() == []


def test_retry_failed_runs_from_ui(qtbot, window, ctx, seeded):
    flaky = ctx.models.create(provider="mock", model_identifier="mock-fail-server", display_name="Flaky")
    page = window.pages["experiments"]
    _prepare_experiment(page, window, seeded, cases=2)
    for i in range(page.model_list.count()):
        item = page.model_list.item(i)
        item.setCheckState(Qt.CheckState.Checked if item.data(Qt.ItemDataRole.UserRole) in (flaky.id,) else Qt.CheckState.Unchecked)
    page.run()
    wait_idle(qtbot, page)
    eid = page._experiment_id
    assert all(r.status == "error" for r in ctx.runner.list_runs(eid))
    ctx.models.update(flaky.id, provider="mock", model_identifier="mock-fixed", display_name="Flaky")
    page.retry_failed()
    wait_idle(qtbot, page)
    assert sum(1 for r in ctx.runner.list_runs(eid) if r.status == "success") == 2


def test_evaluation_page_runs_and_labels_ai_scores(qtbot, window, ctx, seeded):
    page = window.pages["experiments"]
    _prepare_experiment(page, window, seeded, cases=2)
    page.run()
    wait_idle(qtbot, page)
    ev = window.pages["evaluation"]
    window.show_page("evaluation")
    ev.refresh()
    ev.judge_combo.setCurrentIndex(1)
    ev.rules.max_words.setValue(50)
    ev.run_evaluation()
    wait_idle(qtbot, ev)
    qtbot.waitUntil(lambda: ev.model.rowCount() >= 4, timeout=10000)
    sources = {r["source"] for r in ev.model._rows}
    assert sources == {"AI-generated", "deterministic"}
    stored = ctx.evaluation.list_evaluations(ctx.runner.list_runs(page._experiment_id)[0].id)
    assert {e.method for e in stored} == {"rule", "reference", "llm_judge"}
    assert next(e for e in stored if e.method == "llm_judge").is_ai_generated


def test_optimizer_flow_never_overwrites_original(qtbot, window, ctx, seeded):
    _p, prompt, model = seeded
    page = window.pages["optimizer"]
    window.show_page("optimizer")
    page.refresh()
    page.analyze()
    assert page.findings.count() > 0
    page.propose()
    qtbot.waitUntil(lambda: page._proposal is not None, timeout=10000)
    assert page.changes.count() == 1 and page.save_btn.isEnabled()
    import promptlab.ui.pages.optimizer as mod
    mod.prompt = lambda *a, **k: "accepted"
    page.save_version()
    versions = ctx.prompts.list_versions(prompt.id)
    assert [v.version_number for v in versions] == [2, 1] and versions[0].source == "optimizer"
    assert ctx.prompts.get_version(prompt.latest_version_id).sections.constraints == ""
    assert page.ab_btn.isEnabled()


def test_optimizer_ab_comparison_runs_both_versions(qtbot, window, ctx, seeded, monkeypatch):
    _p, prompt, model = seeded
    ds = ctx.datasets.create("ds")
    from promptlab.core.services.dataset_io import CaseData
    for i in range(2):
        ctx.datasets.add_case(ds.id, CaseData({"text": f"t{i}"}, "expected"))
    page = window.pages["optimizer"]
    window.show_page("optimizer")
    page.refresh()
    page.propose()
    qtbot.waitUntil(lambda: page._proposal is not None, timeout=10000)
    monkeypatch.setattr("promptlab.ui.pages.optimizer.prompt", lambda *a, **k: "n")
    page.save_version()
    page.model_list.item(0).setCheckState(Qt.CheckState.Checked)
    page.run_ab()
    wait_idle(qtbot, page)
    qtbot.waitUntil(lambda: page.ab_model.rowCount() == 2, timeout=10000)
    labels = [r["version"] for r in page.ab_model._rows]
    assert labels == ["v1 (original)", "v2 (optimized)"]  # base stays pinned after the refresh that follows saving
    assert page.open_btn.isEnabled()


def test_dataset_case_dialog_validates(qtbot, window):
    from promptlab.ui.pages.datasets import CaseDialog
    dlg = CaseDialog(window)
    qtbot.addWidget(dlg)
    dlg.table.item(0, 0).setText("api_key")
    dlg.table.item(0, 1).setText("x")
    dlg._submit()
    assert dlg.result_case is None and dlg.error.isVisibleTo(dlg)
    dlg.table.item(0, 0).setText("question")
    dlg.tags.setText("a, b")
    dlg._submit()
    assert dlg.result_case.input_variables == {"question": "x"} and dlg.result_case.tags == ["a", "b"]


def test_settings_defaults_roundtrip(qtbot, window, ctx, seeded):
    page = window.pages["settings"]
    window.show_page("settings")
    page.refresh()
    page.default_model.setCurrentIndex(page.default_model.findData(seeded[2].id))
    page.temperature.setValue(0.3)
    page._save_defaults()
    assert ctx.settings.get("default_model_id") == seeded[2].id and ctx.settings.get("default_temperature") == 0.3
    window.state.data_changed.emit("settings")
    assert "Mock A" in window.status_bar.model.text()


def test_analytics_page_shows_numbers_from_stored_runs(qtbot, window, ctx):
    seed_demo(ctx)
    page = window.pages["analytics"]
    window.show_page("analytics")
    qtbot.waitUntil(lambda: page.model_model.rowCount() == 2, timeout=10000)
    assert page.tile_runs.isVisible()
    assert page.version_model.rowCount() == 4 and page.history_model.rowCount() == 4


def test_dataset_page_selects_first_dataset_and_lists_cases(qtbot, window, ctx):
    from promptlab.core.services.dataset_io import CaseData
    ds = ctx.datasets.create("first")
    ctx.datasets.add_case(ds.id, CaseData({"q": "one"}, "1", "cat"))
    page = window.pages["datasets"]
    window.show_page("datasets")
    qtbot.waitUntil(lambda: page.model.rowCount() == 1, timeout=5000)
    assert page._dataset_id == ds.id and "first" in page.title.text()
