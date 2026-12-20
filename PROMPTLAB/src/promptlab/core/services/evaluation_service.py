"""Criteria management and execution of evaluations against stored runs."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..database.models import Evaluation, EvaluationCriterion, ExperimentRun
from ..database.session import Database
from ..errors import NotFoundError, ValidationFailure
from ..evaluation.engine import evaluate_response
from ..evaluation.schemas import METHODS, CriterionSpec, EvalContext, EvaluationOutcome, RuleSet
from ..providers.base import GenerationRequest, ProviderError
from .models import ModelService

log = logging.getLogger("promptlab.evaluation")


class EvaluationConfig(BaseModel):
    """Which criteria to apply and how. Stored with the experiment."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    rules: RuleSet = Field(default_factory=RuleSet)
    criteria_keys: list[str] | None = None  # None = every enabled criterion
    judge_model_id: int | None = None


@dataclass
class EvaluateSummary:
    evaluated_runs: int = 0
    stored: int = 0
    judge_failures: int = 0
    cancelled: bool = False


def _spec(row: EvaluationCriterion) -> CriterionSpec:
    return CriterionSpec(row.key, row.name, row.description, row.weight, row.min_score, row.max_score, row.method)


class EvaluationService:
    def __init__(self, db: Database, models: ModelService) -> None:
        self._db = db
        self._models = models

    # ---- criteria ----

    def list_criteria(self) -> list[EvaluationCriterion]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(EvaluationCriterion).order_by(EvaluationCriterion.id)))

    def get_specs(self, keys: list[str] | None = None) -> list[CriterionSpec]:
        with self._db.session_scope() as session:
            stmt = select(EvaluationCriterion).where(EvaluationCriterion.enabled.is_(True)).order_by(EvaluationCriterion.id)
            rows = session.scalars(stmt).all()
        specs = [_spec(r) for r in rows]
        return [s for s in specs if keys is None or s.key in keys]

    @staticmethod
    def _check_criterion(weight: float, min_score: float, max_score: float, method: str) -> None:
        issues = []
        if weight < 0:
            issues.append("Weight must not be negative.")
        if max_score <= min_score:
            issues.append("Maximum score must be greater than minimum score.")
        if method not in METHODS:
            issues.append("Unknown evaluation method.")
        if issues:
            raise ValidationFailure("Invalid criterion.", issues)

    def update_criterion(self, criterion_id: int, *, description: str, weight: float, min_score: float,
                         max_score: float, method: str, enabled: bool) -> None:
        self._check_criterion(weight, min_score, max_score, method)
        with self._db.session_scope() as session:
            row = session.get(EvaluationCriterion, criterion_id)
            if row is None:
                raise NotFoundError("Criterion not found.")
            row.description, row.weight, row.min_score, row.max_score = description.strip(), weight, min_score, max_score
            row.method, row.enabled = method, enabled

    def create_criterion(self, name: str, description: str, weight: float = 1.0, min_score: float = 0.0,
                         max_score: float = 10.0) -> EvaluationCriterion:
        name = name.strip()
        if not name:
            raise ValidationFailure("Criterion name must not be empty.")
        self._check_criterion(weight, min_score, max_score, "llm_judge")
        key = "custom_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
        try:
            with self._db.session_scope() as session:
                row = EvaluationCriterion(key=key, name=name[:100], description=description.strip(), weight=weight,
                                          min_score=min_score, max_score=max_score, method="llm_judge", is_builtin=False)
                session.add(row)
                session.flush()
                return row
        except IntegrityError:
            raise ValidationFailure("A criterion with a similar name already exists.") from None

    def delete_criterion(self, criterion_id: int) -> None:
        with self._db.session_scope() as session:
            row = session.get(EvaluationCriterion, criterion_id)
            if row is None:
                raise NotFoundError("Criterion not found.")
            if row.is_builtin:
                raise ValidationFailure("Built-in criteria cannot be deleted; disable them instead.")
            session.delete(row)

    # ---- evaluation ----

    def list_evaluations(self, run_id: int) -> list[Evaluation]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(Evaluation).where(Evaluation.run_id == run_id).order_by(Evaluation.id)))

    def _judge_call(self, model_id: int) -> tuple[Callable[[str, str], str], str, Callable[[], None]]:
        adapter, info = self._models.build_adapter(model_id)

        def call(system: str, user: str) -> str:
            request = GenerationRequest(system=system, user=user, temperature=0.0,
                                        max_output_tokens=max(800, info.max_output_tokens), timeout_s=info.timeout_s)
            return adapter.generate(request).text

        return call, info.label, adapter.close

    def evaluate_runs(self, run_ids: list[int], config: EvaluationConfig, *,
                      should_stop: Callable[[], bool] = lambda: False,
                      on_progress: Callable[[int, int], None] | None = None) -> EvaluateSummary:
        summary = EvaluateSummary()
        specs = self.get_specs(config.criteria_keys)
        if not specs or not run_ids:
            return summary
        judge_call = None
        judge_label = None
        closer: Callable[[], None] = lambda: None
        needs_judge = any(s.method == "llm_judge" for s in specs)
        if needs_judge and config.judge_model_id is not None:
            try:
                judge_call, judge_label, closer = self._judge_call(config.judge_model_id)
            except (ProviderError, NotFoundError) as exc:
                log.warning("Judge model unavailable: %s", exc)
        try:
            for index, run_id in enumerate(run_ids, start=1):
                if should_stop():
                    summary.cancelled = True
                    break
                with self._db.session_scope() as session:
                    run = session.get(ExperimentRun, run_id)
                    if run is None or run.status != "success":
                        continue
                    peers = [r.response_text for r in session.scalars(
                        select(ExperimentRun).where(
                            ExperimentRun.experiment_id == run.experiment_id,
                            ExperimentRun.prompt_version_id == run.prompt_version_id,
                            ExperimentRun.model_id == run.model_id,
                            ExperimentRun.input_signature == run.input_signature,
                            ExperimentRun.status == "success", ExperimentRun.id != run.id))]
                    ctx = EvalContext(response_text=run.response_text, input_variables=dict(run.input_variables or {}),
                                      expected_output=run.expected_output, rules=config.rules, peer_responses=peers)
                outcomes = evaluate_response(specs, ctx, judge_call=judge_call, judge_label=judge_label,
                                             judge_model_id=config.judge_model_id)
                summary.judge_failures += sum(1 for o in outcomes if o.method == "llm_judge" and o.status in ("error", "invalid_output"))
                self._store(run_id, outcomes)
                summary.evaluated_runs += 1
                summary.stored += len(outcomes)
                if on_progress:
                    on_progress(index, len(run_ids))
        finally:
            closer()
        return summary

    def _store(self, run_id: int, outcomes: list[EvaluationOutcome]) -> None:
        with self._db.session_scope() as session:
            for outcome in outcomes:
                for old in session.scalars(select(Evaluation).where(Evaluation.run_id == run_id, Evaluation.method == outcome.method)):
                    session.delete(old)
                session.add(Evaluation(
                    run_id=run_id, method=outcome.method, evaluator_model_id=outcome.evaluator_model_id,
                    evaluator_label=outcome.evaluator_label, status=outcome.status, overall_score=outcome.overall_score,
                    reported_overall=outcome.reported_overall, details=outcome.details, limitations=outcome.limitations,
                    is_ai_generated=outcome.is_ai_generated, error_message=outcome.error_message))
