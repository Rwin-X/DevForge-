"""Combines the three methods. Each criterion is scored by the method set on the criterion."""

from __future__ import annotations

from .judge import JudgeCall, evaluate_with_judge
from .reference import REFERENCE_LIMITATIONS, evaluate_reference
from .rules import RULE_LIMITATIONS, evaluate_rules
from .schemas import CriterionResult, CriterionSpec, EvalContext, EvaluationOutcome, weighted_overall


def evaluate_response(
    specs: list[CriterionSpec],
    ctx: EvalContext,
    *,
    judge_call: JudgeCall | None = None,
    judge_label: str | None = None,
    judge_model_id: int | None = None,
) -> list[EvaluationOutcome]:
    """Return one outcome per method that has at least one criterion assigned."""
    outcomes: list[EvaluationOutcome] = []
    rule_specs = [s for s in specs if s.method == "rule"]
    ref_specs = [s for s in specs if s.method == "reference"]
    judge_specs = [s for s in specs if s.method == "llm_judge"]

    if rule_specs:
        results = [evaluate_rules(s, ctx) for s in rule_specs]
        outcomes.append(_finish("rule", results, RULE_LIMITATIONS))
    if ref_specs:
        results = [evaluate_reference(s, ctx) for s in ref_specs]
        outcomes.append(_finish("reference", results, REFERENCE_LIMITATIONS))
    if judge_specs:
        if judge_call is None:
            results = [CriterionResult(key=s.key, name=s.name, weight=s.weight, min_score=s.min_score,
                                       max_score=s.max_score, assessed=False, reason="No evaluator model selected.")
                       for s in judge_specs]
            out = _finish("llm_judge", results, "")
            out.is_ai_generated = True
            outcomes.append(out)
        else:
            outcomes.append(evaluate_with_judge(judge_specs, ctx, judge_call, label=judge_label, model_id=judge_model_id))
    return outcomes


def _finish(method: str, results: list[CriterionResult], limitations: str) -> EvaluationOutcome:
    overall = weighted_overall(results)
    return EvaluationOutcome(method=method, status="ok" if overall is not None else "not_assessed",
                             criteria=results, overall_score=overall, limitations=limitations)
