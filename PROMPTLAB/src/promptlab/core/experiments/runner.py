"""Experiment planning and execution. Pure Python: Qt-free, cancel-aware, persists partial results."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ..database.models import Experiment, ExperimentRun, ModelConfiguration, PromptVersion, TestCase, utcnow
from ..database.session import Database
from ..domain.schemas import GenerationParams
from ..domain.template import render, sections_from_dict, validate_variables
from ..errors import NotFoundError, ValidationFailure
from ..providers.base import GenerationRequest, ProviderAdapter, ProviderError, RateLimitError
from ..redaction import redact
from ..services.evaluation_service import EvaluationConfig, EvaluationService
from ..services.models import ModelService
from .cost import estimate_cost, estimate_tokens

log = logging.getLogger("promptlab.experiments")

MAX_REPEATS = 10
MAX_RUNS = 2000


class ManualCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variables: dict[str, str] = Field(default_factory=dict)
    expected_output: str | None = None


class ExperimentSpec(BaseModel):
    """Everything needed to define an experiment. Stored as the experiment's config."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    prompt_id: int
    version_ids: list[int] = Field(min_length=1)
    model_ids: list[int] = Field(min_length=1)
    dataset_id: int | None = None
    manual_cases: list[ManualCase] = Field(default_factory=list)
    repeats: int = Field(default=1, ge=1, le=MAX_REPEATS)
    params_override: GenerationParams | None = None  # None = each model's own defaults
    max_retries: int = Field(default=0, ge=0, le=3)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    project_id: int | None = None
    is_demo: bool = False


@dataclass
class PlannedRun:
    version_id: int
    model_id: int
    test_case_id: int | None
    variables: dict[str, str]
    expected_output: str | None
    repeat_index: int
    retry_of_id: int | None = None


@dataclass
class ExecutionSummary:
    experiment_id: int
    total: int
    completed: int
    succeeded: int
    failed: int
    cancelled: bool
    run_ids: list[int]
    evaluation_judge_failures: int = 0

    @property
    def status(self) -> str:
        return "cancelled" if self.cancelled else "completed"


def input_signature(version_id: int, variables: dict[str, str]) -> str:
    payload = json.dumps([version_id, variables], sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


ProgressFn = Callable[[int, int, str], None]


class ExperimentRunner:
    def __init__(self, db: Database, models: ModelService, evaluation: EvaluationService, *,
                 clock: Callable[[], datetime] = utcnow, sleep: Callable[[float], None] = time.sleep) -> None:
        self._db = db
        self._models = models
        self._evaluation = evaluation
        self._clock = clock
        self._sleep = sleep

    # ---- creation and planning ----

    def create(self, spec: ExperimentSpec) -> int:
        with self._db.session_scope() as session:
            versions = list(session.scalars(select(PromptVersion).where(PromptVersion.id.in_(spec.version_ids))))
            if len(versions) != len(set(spec.version_ids)):
                raise NotFoundError("One or more prompt versions no longer exist.")
            if any(v.prompt_id != spec.prompt_id for v in versions):
                raise ValidationFailure("All selected versions must belong to the selected prompt.")
            count = session.scalars(select(ModelConfiguration.id).where(ModelConfiguration.id.in_(spec.model_ids))).all()
            if len(count) != len(set(spec.model_ids)):
                raise NotFoundError("One or more models no longer exist.")
            if spec.dataset_id is None and not spec.manual_cases:
                raise ValidationFailure("Provide a dataset or at least one manual test input.")
            experiment = Experiment(name=spec.name.strip(), prompt_id=spec.prompt_id, project_id=spec.project_id,
                                    dataset_id=spec.dataset_id, status="pending", is_demo=spec.is_demo,
                                    config=spec.model_dump(mode="json"), created_at=self._clock())
            session.add(experiment)
            session.flush()
            return experiment.id

    def load_spec(self, experiment_id: int) -> ExperimentSpec:
        with self._db.session_scope() as session:
            experiment = session.get(Experiment, experiment_id)
            if experiment is None:
                raise NotFoundError("Experiment not found.")
            return ExperimentSpec.model_validate(experiment.config)

    def build_plan(self, spec: ExperimentSpec) -> list[PlannedRun]:
        cases: list[tuple[int | None, dict[str, str], str | None]] = []
        if spec.dataset_id is not None:
            with self._db.session_scope() as session:
                rows = session.scalars(select(TestCase).where(TestCase.dataset_id == spec.dataset_id)
                                       .order_by(TestCase.position, TestCase.id)).all()
                cases += [(r.id, {k: str(v) for k, v in (r.input_variables or {}).items()}, r.expected_output) for r in rows]
        cases += [(None, dict(m.variables), m.expected_output) for m in spec.manual_cases]
        plan = [PlannedRun(v, m, cid, variables, expected, rep)
                for cid, variables, expected in cases
                for v in spec.version_ids for m in spec.model_ids for rep in range(spec.repeats)]
        if len(plan) > MAX_RUNS:
            raise ValidationFailure(f"This experiment would make {len(plan)} requests; the limit is {MAX_RUNS}.")
        return plan

    def failed_runs_plan(self, experiment_id: int) -> list[PlannedRun]:
        """Plan that re-executes every failed or cancelled run once more."""
        with self._db.session_scope() as session:
            rows = session.scalars(select(ExperimentRun).where(ExperimentRun.experiment_id == experiment_id,
                                                               ExperimentRun.status.in_(("error", "cancelled")))).all()
            done = {r.retry_of_id for r in session.scalars(select(ExperimentRun).where(
                ExperimentRun.experiment_id == experiment_id, ExperimentRun.retry_of_id.is_not(None),
                ExperimentRun.status == "success"))}
            return [PlannedRun(r.prompt_version_id, r.model_id, r.test_case_id, dict(r.input_variables or {}),
                               r.expected_output, r.repeat_index, retry_of_id=r.id)
                    for r in rows if r.id not in done and r.model_id is not None]

    # ---- execution ----

    def execute(self, experiment_id: int, plan: list[PlannedRun] | None = None, *,
                should_stop: Callable[[], bool] = lambda: False, on_progress: ProgressFn | None = None,
                on_run: Callable[[int], None] | None = None) -> ExecutionSummary:
        spec = self.load_spec(experiment_id)
        plan = plan if plan is not None else self.build_plan(spec)
        evaluate = spec.evaluation.enabled
        total_steps = len(plan) + (len(plan) if evaluate else 0)
        self._set_status(experiment_id, "running")
        adapters: dict[int, tuple[ProviderAdapter, Any]] = {}
        run_ids: list[int] = []
        succeeded = failed = 0
        cancelled = False

        def report(done: int, message: str) -> None:
            if on_progress:
                on_progress(done, max(total_steps, 1), message)

        try:
            for index, planned in enumerate(plan):
                if should_stop():
                    cancelled = True
                    break
                report(index, f"Run {index + 1} of {len(plan)}")
                run_id = self._execute_one(experiment_id, spec, planned, adapters, should_stop)
                run_ids.append(run_id)
                with self._db.session_scope() as session:
                    ok = session.get(ExperimentRun, run_id).status == "success"
                succeeded += ok
                failed += not ok
                if on_run:
                    on_run(run_id)
            judge_failures = 0
            if evaluate and run_ids and not cancelled:
                base = len(plan)

                def eval_progress(done: int, total: int) -> None:
                    report(base + done, f"Evaluating {done} of {total}")

                summary = self._evaluation.evaluate_runs(run_ids, spec.evaluation, should_stop=should_stop,
                                                         on_progress=eval_progress)
                cancelled = cancelled or summary.cancelled
                judge_failures = summary.judge_failures
        finally:
            for adapter, _ in adapters.values():
                adapter.close()
        status = "cancelled" if cancelled else "completed"
        with self._db.session_scope() as session:
            experiment = session.get(Experiment, experiment_id)
            experiment.status, experiment.finished_at = status, self._clock()
        report(total_steps, "Done")
        return ExecutionSummary(experiment_id, len(plan), len(run_ids), succeeded, failed, cancelled, run_ids, judge_failures)

    def _set_status(self, experiment_id: int, status: str) -> None:
        with self._db.session_scope() as session:
            experiment = session.get(Experiment, experiment_id)
            if experiment is None:
                raise NotFoundError("Experiment not found.")
            experiment.status = status

    def _execute_one(self, experiment_id: int, spec: ExperimentSpec, planned: PlannedRun,
                     adapters: dict[int, tuple[ProviderAdapter, Any]], should_stop: Callable[[], bool]) -> int:
        with self._db.session_scope() as session:
            version = session.get(PromptVersion, planned.version_id)
            model = session.get(ModelConfiguration, planned.model_id)
            if version is None or model is None:
                raise NotFoundError("Prompt version or model no longer exists.")
            sections = sections_from_dict(version.sections)
            label = f"{model.display_name} ({model.provider}/{model.model_identifier})"
            params = spec.params_override or GenerationParams(
                temperature=model.temperature, max_output_tokens=model.max_output_tokens, timeout_s=model.timeout_s)
            prices = (model.input_price_per_mtok, model.output_price_per_mtok)

        base = dict(experiment_id=experiment_id, prompt_version_id=planned.version_id, model_id=planned.model_id,
                    model_label=label, test_case_id=planned.test_case_id, repeat_index=planned.repeat_index,
                    retry_of_id=planned.retry_of_id, input_variables=planned.variables,
                    input_signature=input_signature(planned.version_id, planned.variables),
                    expected_output=planned.expected_output, params=params.model_dump(), started_at=self._clock())

        report = validate_variables(sections, planned.variables)
        if report.reserved or report.malformed or report.missing:
            msg = "; ".join(report.messages())
            return self._store(base, status="error", error_type="invalid_template", error_message=msg)
        rendered = render(sections, planned.variables, strict=True)
        base["rendered_prompt"] = rendered.as_text()

        try:
            if planned.model_id not in adapters:
                adapters[planned.model_id] = (self._models.build_adapter(planned.model_id)[0], None)
            adapter = adapters[planned.model_id][0]
        except ProviderError as exc:
            return self._store(base, status="error", error_type=exc.kind, error_message=str(exc))
        except NotFoundError as exc:
            return self._store(base, status="error", error_type="not_found", error_message=str(exc))

        request = GenerationRequest(rendered.system, rendered.user, params.temperature, params.max_output_tokens, params.timeout_s)
        attempt = 0
        while True:
            started = time.perf_counter()
            try:
                response = adapter.generate(request)
                break
            except ProviderError as exc:
                if exc.retryable and attempt < spec.max_retries and not should_stop():
                    attempt += 1
                    delay = min(exc.retry_after or 2.0 * attempt, 10.0) if isinstance(exc, RateLimitError) else 2.0 * attempt
                    self._sleep(delay)
                    continue
                return self._store(base, status="error", error_type=exc.kind, error_message=str(exc),
                                   latency_ms=(time.perf_counter() - started) * 1000)
            except Exception as exc:  # isolate unexpected failures from the batch
                log.exception("Unexpected error during generation")
                return self._store(base, status="error", error_type="unexpected",
                                   error_message=f"Unexpected error: {type(exc).__name__}")
        latency = response.latency_ms if response.latency_ms is not None else (time.perf_counter() - started) * 1000
        in_tokens, out_tokens, estimated = response.input_tokens, response.output_tokens, False
        if in_tokens is None or out_tokens is None:
            in_tokens = in_tokens if in_tokens is not None else estimate_tokens(rendered.system + rendered.user)
            out_tokens = out_tokens if out_tokens is not None else estimate_tokens(response.text)
            estimated = True
        cost = estimate_cost(in_tokens, out_tokens, *prices)
        return self._store(base, status="success", response_text=response.text, latency_ms=round(latency, 2),
                           input_tokens=in_tokens, output_tokens=out_tokens, tokens_estimated=estimated, cost_usd=cost,
                           error_type="truncated" if response.truncated else None,
                           error_message="Output was cut off at the maximum output tokens." if response.truncated else None)

    def _store(self, base: dict[str, Any], **fields: Any) -> int:
        if "error_message" in fields and fields["error_message"]:
            fields["error_message"] = redact(fields["error_message"])[:1000]
        with self._db.session_scope() as session:
            run = ExperimentRun(**base, **fields)
            session.add(run)
            session.flush()
            return run.id

    # ---- queries ----

    def list_runs(self, experiment_id: int) -> list[ExperimentRun]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(ExperimentRun).where(ExperimentRun.experiment_id == experiment_id)
                                        .order_by(ExperimentRun.id)))

    def list_experiments(self, limit: int = 200) -> list[Experiment]:
        with self._db.session_scope() as session:
            return list(session.scalars(select(Experiment).order_by(Experiment.created_at.desc(), Experiment.id.desc()).limit(limit)))

    def get_experiment(self, experiment_id: int) -> Experiment:
        with self._db.session_scope() as session:
            row = session.get(Experiment, experiment_id)
            if row is None:
                raise NotFoundError("Experiment not found.")
            return row

    def delete_experiment(self, experiment_id: int) -> None:
        with self._db.session_scope() as session:
            row = session.get(Experiment, experiment_id)
            if row is None:
                raise NotFoundError("Experiment not found.")
            session.delete(row)
