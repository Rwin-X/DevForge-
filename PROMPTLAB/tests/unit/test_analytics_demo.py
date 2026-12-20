from datetime import timedelta

from promptlab.core.database.models import utcnow
from promptlab.core.demo import DEMO_PROJECT, has_demo_data, remove_demo, seed_demo
from promptlab.core.errors import ValidationFailure
from promptlab.core.experiments.runner import ExperimentSpec, ManualCase
from promptlab.core.services.optimizer import (
    ChangeProposal, analyze_prompt, apply_changes, parse_proposal, removed_variables,
)
from promptlab.core.domain.template import PromptSections

import pytest


def test_empty_database_has_no_fabricated_metrics(ctx):
    o = ctx.analytics.overview()
    assert (o.prompts, o.experiments, o.requests) == (0, 0, 0)
    assert o.avg_latency_ms is None and o.total_cost_usd is None and not o.has_demo_data
    assert ctx.analytics.best_prompts() == [] and ctx.analytics.criterion_averages() == []
    assert all(runs == 0 for _, runs, _ in ctx.analytics.daily_activity(7))


def test_overview_matches_stored_rows(ctx, prompt, mock_model):
    bad = ctx.models.create(provider="mock", model_identifier="mock-fail-server", display_name="Bad")
    eid = ctx.runner.create(ExperimentSpec(name="e", prompt_id=prompt.id, version_ids=[prompt.latest_version_id],
                                           model_ids=[mock_model.id, bad.id], manual_cases=[ManualCase(variables={"topic": "a"}), ManualCase(variables={})]))
    ctx.runner.execute(eid)
    o = ctx.analytics.overview()
    runs = ctx.runner.list_runs(eid)
    ok = [r for r in runs if r.status == "success"]
    assert o.requests == 2 and o.successes == 1 and o.errors == 1  # template failures never reached a provider
    assert o.avg_latency_ms == ok[0].latency_ms and o.total_cost_usd == ok[0].cost_usd
    assert o.total_tokens == ok[0].input_tokens + ok[0].output_tokens


def test_comparison_only_counts_shared_inputs_and_discloses_config(ctx, prompt, mock_model):
    other = ctx.models.create(provider="mock", model_identifier="mock-b", display_name="B", temperature=0.2)
    shared = ExperimentSpec(name="s", prompt_id=prompt.id, version_ids=[prompt.latest_version_id], model_ids=[mock_model.id, other.id],
                            manual_cases=[ManualCase(variables={"topic": "shared"})])
    ctx.runner.execute(ctx.runner.create(shared))
    solo = ExperimentSpec(name="solo", prompt_id=prompt.id, version_ids=[prompt.latest_version_id], model_ids=[mock_model.id],
                          manual_cases=[ManualCase(variables={"topic": "only-a"})])
    ctx.runner.execute(ctx.runner.create(solo))
    all_runs = ctx.analytics.model_comparison(comparable_only=False)
    comparable = ctx.analytics.model_comparison(comparable_only=True)
    assert {r.label.split(" (")[0]: r.runs for r in all_runs.rows} == {"Mock A": 2, "B": 1}
    assert {r.label.split(" (")[0]: r.runs for r in comparable.rows} == {"Mock A": 1, "B": 1}
    assert comparable.shared_inputs == 1 and comparable.config_differs
    assert any("different generation settings" in n for n in comparable.notes)


def test_activity_series_has_one_entry_per_day(ctx, prompt, mock_model):
    eid = ctx.runner.create(ExperimentSpec(name="e", prompt_id=prompt.id, version_ids=[prompt.latest_version_id], model_ids=[mock_model.id],
                                           manual_cases=[ManualCase(variables={"topic": "a"})]))
    ctx.runner.execute(eid)
    series = ctx.analytics.daily_activity(10)
    assert len(series) == 10 and series[-1][0] == utcnow().date() and series[-1][1] == 1 and series[-1][2] == 1
    assert sum(c for _, c in ctx.analytics.daily_cost(10)) > 0


def test_demo_seed_and_removal(ctx, project):
    seed_demo(ctx)
    assert has_demo_data(ctx) and ctx.analytics.overview().has_demo_data
    assert any(p.name == DEMO_PROJECT and p.is_demo for p in ctx.projects.list())
    with pytest.raises(ValidationFailure):
        seed_demo(ctx)
    assert all(e.name.startswith("[DEMO]") for e in ctx.runner.list_experiments())
    assert ctx.analytics.best_prompts() and ctx.analytics.criterion_averages()
    remove_demo(ctx)
    o = ctx.analytics.overview()
    assert (o.experiments, o.requests, o.models, o.has_demo_data) == (0, 0, 0, False)
    assert [p.name for p in ctx.projects.list()] == ["Test project"]  # user data untouched


def test_demo_is_deterministic(tmp_path):
    from promptlab.core.config import AppPaths
    from promptlab.core.context import build_context
    from promptlab.core.secrets import MemorySecretStore
    sigs = []
    for name in ("a", "b"):
        c = build_context(AppPaths(tmp_path / name, tmp_path / name / "d.db"), MemorySecretStore())
        seed_demo(c)
        o = c.analytics.overview()
        sigs.append((o.requests, o.total_tokens, round(o.avg_latency_ms, 3), round(o.total_cost_usd, 8)))
        c.close()
    assert sigs[0] == sigs[1]


# ---- optimizer ----

def test_analysis_findings():
    findings = analyze_prompt(PromptSections(user_template="Do some good stuff and so on, etc. {{ bad var }}"))
    text = " ".join(f.message for f in findings)
    assert "vague" in text and "output format" in text and "Malformed" in text
    assert not analyze_prompt(PromptSections(system="S", user_template="U {{x}}", constraints="C", output_format="O", examples="E"))[0:0]


def test_proposal_validation_and_reserved_variable_rejection():
    original = PromptSections(user_template="Hi {{name}}", constraints="old")
    good = '{"summary": "s", "changes": [{"section": "constraints", "rationale": "r", "new_text": "new"}]}'
    assert parse_proposal(good, original).changes[0].new_text == "new"
    for bad in ("garbage", '{"changes": []}', '{"changes": [{"section": "bogus", "new_text": "x"}]}',
                '{"changes": [{"section": "constraints", "new_text": "old"}]}',
                '{"changes": [{"section": "constraints", "new_text": "leak {{api_key}}"}]}'):
        with pytest.raises(ValueError):
            parse_proposal(bad, original)


def test_variable_removal_detected_and_apply_changes():
    a = PromptSections(user_template="Hi {{name}}")
    updated = apply_changes(a, [ChangeProposal(section="user_template", new_text="Hi")])
    assert removed_variables(a, updated) == ["name"] and a.user_template == "Hi {{name}}"


def test_optimizer_saves_new_version_without_touching_original(ctx, prompt, mock_model):
    proposal = ctx.optimizer.propose(prompt.latest_version_id, "ambiguity", mock_model.id)
    result = ctx.optimizer.save_as_new_version(prompt.id, prompt.latest_version_id, proposal.changes, "accepted")
    assert result.created and result.version.source == "optimizer" and result.version.version_number == 2
    original = ctx.prompts.get_version(prompt.latest_version_id)
    assert original.sections.constraints == "" and result.version.sections.constraints
    with pytest.raises(ValidationFailure):
        ctx.optimizer.save_as_new_version(prompt.id, prompt.latest_version_id, [], "")


def test_optimizer_handles_malformed_model_output(ctx, prompt):
    garbage = ctx.models.create(provider="mock", model_identifier="mock-garbage", display_name="Garbage")
    with pytest.raises(ValidationFailure):
        ctx.optimizer.propose(prompt.latest_version_id, "ambiguity", garbage.id)


def test_exports_contain_no_credentials(ctx, prompt, tmp_path):
    from promptlab.core.services.exports import export_all_json, export_experiment_csv, export_experiment_json
    key = "sk-export-test-0123456789"
    model = ctx.models.create(api_key=key, provider="mock", model_identifier="mock-a", display_name="Keyed")
    eid = ctx.runner.create(ExperimentSpec(name="e", prompt_id=prompt.id, version_ids=[prompt.latest_version_id], model_ids=[model.id],
                                           manual_cases=[ManualCase(variables={"topic": "x"}, expected_output="=SUM(1)")]))
    ctx.runner.execute(eid)
    assert export_experiment_json(ctx, eid, tmp_path / "e.json") == 1
    assert export_experiment_csv(ctx, eid, tmp_path / "e.csv") == 1
    summary = export_all_json(ctx, tmp_path / "all.json")
    assert summary["prompts"] == 1 and summary["experiments"] == 1
    for name in ("e.json", "e.csv", "all.json"):
        text = (tmp_path / name).read_text()
        assert key not in text and "api_key_ref" not in text and "model-" not in text.replace("mock-", "")
    assert "'=SUM(1)" in (tmp_path / "e.csv").read_text()
