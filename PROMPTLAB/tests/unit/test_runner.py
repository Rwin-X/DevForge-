import pytest

from promptlab.core.domain.template import PromptSections
from promptlab.core.evaluation.schemas import RuleSet
from promptlab.core.experiments.cost import estimate_cost, estimate_tokens
from promptlab.core.experiments.runner import ExperimentRunner, ExperimentSpec, ManualCase
from promptlab.core.errors import ValidationFailure
from promptlab.core.services.dataset_io import CaseData
from promptlab.core.services.evaluation_service import EvaluationConfig


def make_spec(prompt, models, cases=None, **kw):
    return ExperimentSpec(name="exp", prompt_id=prompt.id, version_ids=[prompt.latest_version_id],
                          model_ids=[m.id for m in models],
                          manual_cases=cases if cases is not None else [ManualCase(variables={"topic": "cats"})], **kw)


def test_cost_estimation_is_honest():
    assert estimate_cost(1_000_000, 500_000, 2.0, 4.0) == pytest.approx(4.0)
    assert estimate_cost(None, 5, 1.0, 1.0) is None
    assert estimate_cost(5, 5, None, 1.0) is None
    assert estimate_tokens("a" * 40) == 10 and estimate_tokens("") == 0


def test_successful_run_is_fully_recorded(ctx, prompt, mock_model):
    eid = ctx.runner.create(make_spec(prompt, [mock_model]))
    summary = ctx.runner.execute(eid)
    assert (summary.succeeded, summary.failed, summary.cancelled) == (1, 0, False)
    run = ctx.runner.list_runs(eid)[0]
    assert run.status == "success" and run.response_text and "[system]" in run.rendered_prompt
    assert run.input_variables == {"topic": "cats"} and run.params["temperature"] == 0.7
    assert run.latency_ms and run.input_tokens and run.output_tokens and run.cost_usd is not None
    assert run.tokens_estimated is False and run.model_label.startswith("Mock A")
    assert ctx.runner.get_experiment(eid).status == "completed"


def test_missing_variable_recorded_without_calling_provider(ctx, prompt, mock_model):
    eid = ctx.runner.create(make_spec(prompt, [mock_model], [ManualCase(variables={})]))
    ctx.runner.execute(eid)
    run = ctx.runner.list_runs(eid)[0]
    assert run.status == "error" and run.error_type == "invalid_template" and "topic" in run.error_message


@pytest.mark.parametrize("ident,kind", [("mock-fail-auth", "authentication"), ("mock-fail-rate", "rate_limit"),
                                         ("mock-fail-timeout", "timeout"), ("mock-fail-network", "network"),
                                         ("mock-fail-token", "token_limit"), ("mock-fail-server", "server_error")])
def test_provider_failures_are_isolated_and_classified(ctx, prompt, mock_model, ident, kind):
    bad = ctx.models.create(provider="mock", model_identifier=ident, display_name="Bad")
    eid = ctx.runner.create(make_spec(prompt, [bad, mock_model]))
    summary = ctx.runner.execute(eid)
    assert (summary.succeeded, summary.failed) == (1, 1)  # one model failing does not stop the other
    errors = [r for r in ctx.runner.list_runs(eid) if r.status == "error"]
    assert errors[0].error_type == kind


def test_automatic_retry_for_transient_errors(ctx, prompt):
    bad = ctx.models.create(provider="mock", model_identifier="mock-fail-rate", display_name="Rate")
    sleeps = []
    runner = ExperimentRunner(ctx.db, ctx.models, ctx.evaluation, sleep=sleeps.append)
    eid = runner.create(make_spec(prompt, [bad], max_retries=2))
    runner.execute(eid)
    assert len(sleeps) == 2 and len(runner.list_runs(eid)) == 1


def test_no_retry_for_authentication_errors(ctx, prompt):
    bad = ctx.models.create(provider="mock", model_identifier="mock-fail-auth", display_name="Auth")
    sleeps = []
    runner = ExperimentRunner(ctx.db, ctx.models, ctx.evaluation, sleep=sleeps.append)
    eid = runner.create(make_spec(prompt, [bad], max_retries=3))
    runner.execute(eid)
    assert sleeps == []


def test_cancellation_keeps_partial_results(ctx, prompt, mock_model):
    cases = [ManualCase(variables={"topic": f"t{i}"}) for i in range(6)]
    eid = ctx.runner.create(make_spec(prompt, [mock_model], cases))
    seen = []
    summary = ctx.runner.execute(eid, should_stop=lambda: len(seen) >= 2, on_run=seen.append)
    assert summary.cancelled and summary.completed == 2 and summary.total == 6
    assert len(ctx.runner.list_runs(eid)) == 2
    assert ctx.runner.get_experiment(eid).status == "cancelled"


def test_progress_reporting(ctx, prompt, mock_model):
    eid = ctx.runner.create(make_spec(prompt, [mock_model], [ManualCase(variables={"topic": "a"}), ManualCase(variables={"topic": "b"})]))
    events = []
    ctx.runner.execute(eid, on_progress=lambda d, t, m: events.append((d, t)))
    assert events[0][0] == 0 and events[-1] == (2, 2)


def test_retry_failed_runs_replans_only_failures(ctx, prompt, mock_model):
    flaky = ctx.models.create(provider="mock", model_identifier="mock-fail-server", display_name="Flaky")
    eid = ctx.runner.create(make_spec(prompt, [mock_model, flaky]))
    ctx.runner.execute(eid)
    plan = ctx.runner.failed_runs_plan(eid)
    assert len(plan) == 1 and plan[0].model_id == flaky.id and plan[0].retry_of_id
    ctx.models.update(flaky.id, provider="mock", model_identifier="mock-ok", display_name="Flaky")
    summary = ctx.runner.execute(eid, plan)
    assert summary.succeeded == 1
    assert ctx.runner.failed_runs_plan(eid) == []  # fixed failure is not retried again


def test_plan_matrix_and_limits(ctx, prompt, mock_model):
    other = ctx.models.create(provider="mock", model_identifier="mock-b", display_name="B")
    v2 = ctx.prompts.save_version(prompt.id, PromptSections(user_template="New {{topic}}")).version
    spec = ExperimentSpec(name="m", prompt_id=prompt.id, version_ids=[prompt.latest_version_id, v2.id],
                          model_ids=[mock_model.id, other.id], repeats=3,
                          manual_cases=[ManualCase(variables={"topic": "a"}), ManualCase(variables={"topic": "b"})])
    assert len(ctx.runner.build_plan(spec)) == 2 * 2 * 2 * 3
    with pytest.raises(ValidationFailure):
        ctx.runner.create(make_spec(prompt, [mock_model], cases=[]))


def test_dataset_cases_and_expected_output_snapshot(ctx, prompt, mock_model):
    ds = ctx.datasets.create("ds")
    ctx.datasets.add_case(ds.id, CaseData({"topic": "dogs"}, "expected text"))
    eid = ctx.runner.create(make_spec(prompt, [mock_model], cases=[], dataset_id=ds.id))
    ctx.runner.execute(eid)
    run = ctx.runner.list_runs(eid)[0]
    assert run.test_case_id and run.expected_output == "expected text"


def test_params_override_is_recorded(ctx, prompt, mock_model):
    from promptlab.core.domain.schemas import GenerationParams
    eid = ctx.runner.create(make_spec(prompt, [mock_model], params_override=GenerationParams(temperature=0.1, max_output_tokens=50, timeout_s=9)))
    ctx.runner.execute(eid)
    assert ctx.runner.list_runs(eid)[0].params == {"temperature": 0.1, "max_output_tokens": 50, "timeout_s": 9}


def test_truncation_and_token_estimation_flags(ctx, prompt):
    from promptlab.core.domain.schemas import GenerationParams
    m = ctx.models.create(provider="mock", model_identifier="mock-trunc", display_name="T")
    eid = ctx.runner.create(make_spec(prompt, [m], params_override=GenerationParams(max_output_tokens=3)))
    ctx.runner.execute(eid)
    run = ctx.runner.list_runs(eid)[0]
    assert run.error_type == "truncated" and run.status == "success"


def test_experiment_with_evaluation_persists_all_methods(ctx, prompt, mock_model):
    cfg = EvaluationConfig(enabled=True, rules=RuleSet(max_words=100, must_contain=["Mock"]), judge_model_id=mock_model.id)
    eid = ctx.runner.create(make_spec(prompt, [mock_model], [ManualCase(variables={"topic": "x"}, expected_output="mock answer")], evaluation=cfg))
    ctx.runner.execute(eid)
    run_id = ctx.runner.list_runs(eid)[0].id
    methods = {e.method: e for e in ctx.evaluation.list_evaluations(run_id)}
    assert set(methods) == {"rule", "reference", "llm_judge"}
    assert methods["llm_judge"].is_ai_generated and not methods["rule"].is_ai_generated


def test_deleting_a_model_keeps_run_history(ctx, prompt, mock_model):
    eid = ctx.runner.create(make_spec(prompt, [mock_model]))
    ctx.runner.execute(eid)
    ctx.models.delete(mock_model.id)
    run = ctx.runner.list_runs(eid)[0]
    assert run.model_id is None and run.model_label.startswith("Mock A")
