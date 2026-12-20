"""Read-only aggregation over persisted data. All figures come from stored rows."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select

from ..database.models import (
    Evaluation, Experiment, ExperimentRun, ModelConfiguration, Prompt, PromptVersion, utcnow,
)
from ..database.session import Database

MAX_ROWS = 50_000
NOT_REQUESTS = ("invalid_template", "not_found")  # runs that never reached a provider


@dataclass
class ModelRow:
    label: str
    runs: int
    successes: int
    errors: int
    avg_latency_ms: float | None
    input_tokens: int
    output_tokens: int
    tokens_estimated: bool
    cost_usd: float | None
    runs_without_cost: int
    avg_score: float | None
    configs: list[str] = field(default_factory=list)  # distinct "temperature / max tokens" actually used

    @property
    def success_rate(self) -> float | None:
        return self.successes / self.runs if self.runs else None


@dataclass
class VersionRow:
    prompt_title: str
    version_number: int
    runs: int
    successes: int
    avg_latency_ms: float | None
    tokens: int
    avg_score: float | None


@dataclass
class ExperimentRow:
    id: int
    name: str
    status: str
    created_at: datetime
    runs: int
    errors: int
    avg_score: float | None
    is_demo: bool


@dataclass
class Overview:
    prompts: int
    experiments: int
    models: int
    models_enabled: int
    requests: int
    successes: int
    errors: int
    avg_latency_ms: float | None
    total_cost_usd: float | None
    runs_without_cost: int
    total_tokens: int
    has_demo_data: bool

    @property
    def success_rate(self) -> float | None:
        return self.successes / self.requests if self.requests else None


@dataclass
class ComparisonReport:
    rows: list[ModelRow]
    shared_inputs: int  # distinct (version, inputs) combinations that every listed model ran
    comparable_only: bool
    config_differs: bool
    notes: list[str]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


class AnalyticsService:
    def __init__(self, db: Database) -> None:
        self._db = db

    # ---- helpers ----

    def _run_rows(self, session, since: datetime | None) -> list[Any]:  # noqa: ANN001
        stmt = select(ExperimentRun.id, ExperimentRun.experiment_id, ExperimentRun.prompt_version_id,
                      ExperimentRun.model_label, ExperimentRun.input_signature, ExperimentRun.status,
                      ExperimentRun.error_type, ExperimentRun.started_at, ExperimentRun.latency_ms,
                      ExperimentRun.input_tokens, ExperimentRun.output_tokens, ExperimentRun.tokens_estimated,
                      ExperimentRun.cost_usd, ExperimentRun.params).order_by(ExperimentRun.id.desc()).limit(MAX_ROWS)
        if since is not None:
            stmt = stmt.where(ExperimentRun.started_at >= since)
        return list(session.execute(stmt))

    @staticmethod
    def _scores_by_run(session, method: str | None) -> dict[int, float]:  # noqa: ANN001
        stmt = select(Evaluation.run_id, Evaluation.overall_score).where(Evaluation.status == "ok", Evaluation.overall_score.is_not(None))
        if method:
            stmt = stmt.where(Evaluation.method == method)
        grouped: dict[int, list[float]] = defaultdict(list)
        for run_id, score in session.execute(stmt):
            grouped[run_id].append(score)
        return {rid: sum(v) / len(v) for rid, v in grouped.items()}

    @staticmethod
    def _model_rows(rows: list[Any], scores: dict[int, float]) -> list[ModelRow]:
        groups: dict[str, list[Any]] = defaultdict(list)
        for row in rows:
            groups[row.model_label].append(row)
        result = []
        for label, items in groups.items():
            ok = [r for r in items if r.status == "success"]
            costs = [r.cost_usd for r in ok if r.cost_usd is not None]
            configs = sorted({f"temp {p.get('temperature')} / max {p.get('max_output_tokens')}" for p in (r.params for r in items) if p})
            result.append(ModelRow(
                label=label, runs=len(items), successes=len(ok), errors=len(items) - len(ok),
                avg_latency_ms=_mean([r.latency_ms for r in ok if r.latency_ms is not None]),
                input_tokens=sum(r.input_tokens or 0 for r in ok), output_tokens=sum(r.output_tokens or 0 for r in ok),
                tokens_estimated=any(r.tokens_estimated for r in ok), cost_usd=sum(costs) if costs else None,
                runs_without_cost=len(ok) - len(costs), avg_score=_mean([scores[r.id] for r in ok if r.id in scores]),
                configs=configs))
        return sorted(result, key=lambda m: (-(m.avg_score if m.avg_score is not None else -1), m.label))

    # ---- dashboard ----

    def overview(self, since: datetime | None = None) -> Overview:
        with self._db.session_scope() as session:
            rows = [r for r in self._run_rows(session, since) if r.error_type not in NOT_REQUESTS]
            ok = [r for r in rows if r.status == "success"]
            costs = [r.cost_usd for r in ok if r.cost_usd is not None]
            models_total = session.scalar(select(func.count()).select_from(ModelConfiguration)) or 0
            models_enabled = session.scalar(select(func.count()).select_from(ModelConfiguration).where(ModelConfiguration.enabled.is_(True))) or 0
            demo = bool(session.scalar(select(func.count()).select_from(Experiment).where(Experiment.is_demo.is_(True))) or
                        session.scalar(select(func.count()).select_from(ModelConfiguration).where(ModelConfiguration.is_demo.is_(True))))
            return Overview(
                prompts=session.scalar(select(func.count()).select_from(Prompt)) or 0,
                experiments=session.scalar(select(func.count()).select_from(Experiment)) or 0,
                models=models_total, models_enabled=models_enabled, requests=len(rows), successes=len(ok),
                errors=len(rows) - len(ok), avg_latency_ms=_mean([r.latency_ms for r in ok if r.latency_ms is not None]),
                total_cost_usd=sum(costs) if costs else None, runs_without_cost=len(ok) - len(costs),
                total_tokens=sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in ok), has_demo_data=demo)

    def daily_activity(self, days: int = 30) -> list[tuple[date, int, int]]:
        """(day, runs, experiments created) for the last `days` days, including empty days."""
        start = (utcnow() - timedelta(days=days - 1)).date()
        since = datetime.combine(start, datetime.min.time())
        with self._db.session_scope() as session:
            runs: dict[date, int] = defaultdict(int)
            for (started,) in session.execute(select(ExperimentRun.started_at).where(ExperimentRun.started_at >= since)):
                runs[started.date()] += 1
            exps: dict[date, int] = defaultdict(int)
            for (created,) in session.execute(select(Experiment.created_at).where(Experiment.created_at >= since)):
                exps[created.date()] += 1
        return [(start + timedelta(days=i), runs[start + timedelta(days=i)], exps[start + timedelta(days=i)]) for i in range(days)]

    def daily_cost(self, days: int = 30) -> list[tuple[date, float]]:
        start = (utcnow() - timedelta(days=days - 1)).date()
        since = datetime.combine(start, datetime.min.time())
        totals: dict[date, float] = defaultdict(float)
        with self._db.session_scope() as session:
            for started, cost in session.execute(select(ExperimentRun.started_at, ExperimentRun.cost_usd)
                                                 .where(ExperimentRun.started_at >= since, ExperimentRun.cost_usd.is_not(None))):
                totals[started.date()] += cost
        return [(start + timedelta(days=i), totals[start + timedelta(days=i)]) for i in range(days)]

    def model_usage(self) -> list[tuple[str, int]]:
        with self._db.session_scope() as session:
            stmt = select(ExperimentRun.model_label, func.count()).where(ExperimentRun.error_type.is_(None) | ExperimentRun.error_type.not_in(NOT_REQUESTS)) \
                .group_by(ExperimentRun.model_label).order_by(func.count().desc())
            return [(label, count) for label, count in session.execute(stmt)]

    def criterion_averages(self, method: str | None = None) -> list[tuple[str, float, int]]:
        """(criterion name, mean normalized score 0..100, sample size) across stored evaluations."""
        totals: dict[str, list[float]] = defaultdict(list)
        with self._db.session_scope() as session:
            stmt = select(Evaluation.details).where(Evaluation.status == "ok").order_by(Evaluation.id.desc()).limit(MAX_ROWS)
            if method:
                stmt = stmt.where(Evaluation.method == method)
            for (details,) in session.execute(stmt):
                for item in details or []:
                    if item.get("assessed") and item.get("score") is not None:
                        span = (item.get("max", 10) - item.get("min", 0)) or 1
                        totals[item["name"]].append(100.0 * (item["score"] - item.get("min", 0)) / span)
        return sorted(((name, sum(v) / len(v), len(v)) for name, v in totals.items()), key=lambda t: t[0])

    def best_prompts(self, limit: int = 5, method: str | None = None) -> list[tuple[str, float, int]]:
        """(prompt title, mean evaluation score, evaluated runs), highest first."""
        with self._db.session_scope() as session:
            scores = self._scores_by_run(session, method)
            if not scores:
                return []
            stmt = select(ExperimentRun.id, Prompt.title).join(PromptVersion, ExperimentRun.prompt_version_id == PromptVersion.id) \
                .join(Prompt, PromptVersion.prompt_id == Prompt.id).where(ExperimentRun.id.in_(list(scores)))
            grouped: dict[str, list[float]] = defaultdict(list)
            for run_id, title in session.execute(stmt):
                grouped[title].append(scores[run_id])
        ranked = sorted(((t, sum(v) / len(v), len(v)) for t, v in grouped.items()), key=lambda x: -x[1])
        return ranked[:limit]

    def recent_experiments(self, limit: int = 5) -> list[ExperimentRow]:
        return self.experiment_history(limit=limit)

    def recent_activity(self, limit: int = 8) -> list[tuple[datetime, str]]:
        events: list[tuple[datetime, str]] = []
        with self._db.session_scope() as session:
            for name, created in session.execute(select(Experiment.name, Experiment.created_at).order_by(Experiment.created_at.desc()).limit(limit)):
                events.append((created, f"Experiment created: {name}"))
            for title, number, created in session.execute(
                    select(Prompt.title, PromptVersion.version_number, PromptVersion.created_at)
                    .join(Prompt, Prompt.id == PromptVersion.prompt_id).order_by(PromptVersion.created_at.desc()).limit(limit)):
                events.append((created, f"Prompt saved: {title} v{number}"))
        return sorted(events, key=lambda e: e[0], reverse=True)[:limit]

    # ---- analytics page ----

    def experiment_history(self, limit: int = 200, method: str | None = None) -> list[ExperimentRow]:
        with self._db.session_scope() as session:
            scores = self._scores_by_run(session, method)
            experiments = session.scalars(select(Experiment).order_by(Experiment.created_at.desc(), Experiment.id.desc()).limit(limit)).all()
            ids = [e.id for e in experiments]
            per_exp: dict[int, list[Any]] = defaultdict(list)
            if ids:
                for row in session.execute(select(ExperimentRun.id, ExperimentRun.experiment_id, ExperimentRun.status)
                                           .where(ExperimentRun.experiment_id.in_(ids))):
                    per_exp[row.experiment_id].append(row)
            return [ExperimentRow(e.id, e.name, e.status, e.created_at, len(per_exp[e.id]),
                                  sum(1 for r in per_exp[e.id] if r.status != "success"),
                                  _mean([scores[r.id] for r in per_exp[e.id] if r.id in scores]), e.is_demo) for e in experiments]

    def model_comparison(self, *, comparable_only: bool, method: str | None = None, since: datetime | None = None) -> ComparisonReport:
        """Per-model metrics. With comparable_only, only runs whose (prompt version + inputs) were
        executed by at least two models are counted, so models are judged on the same test inputs."""
        with self._db.session_scope() as session:
            rows = [r for r in self._run_rows(session, since) if r.error_type not in NOT_REQUESTS]
            scores = self._scores_by_run(session, method)
        notes: list[str] = []
        shared = 0
        if comparable_only:
            models_by_sig: dict[str, set[str]] = defaultdict(set)
            for r in rows:
                models_by_sig[r.input_signature].add(r.model_label)
            keep = {sig for sig, models in models_by_sig.items() if len(models) >= 2}
            shared = len(keep)
            rows = [r for r in rows if r.input_signature in keep]
            if not keep:
                notes.append("No test input was executed by two or more models, so there is nothing comparable yet.")
        table = self._model_rows(rows, scores)
        distinct = {tuple(m.configs) for m in table}
        differs = len(distinct) > 1 or any(len(m.configs) > 1 for m in table)
        if differs:
            notes.append("Models were run with different generation settings (see the settings column); "
                         "differences in results may come from configuration, not only from the model.")
        if method is None and scores:
            notes.append("Average scores combine all evaluation methods; filter by one method for like-for-like scores.")
        return ComparisonReport(table, shared, comparable_only, differs, notes)

    def version_ranking(self, *, method: str | None = None) -> list[VersionRow]:
        with self._db.session_scope() as session:
            scores = self._scores_by_run(session, method)
            runs = self._run_rows(session, None)
            versions: dict[int, tuple[str, int]] = {}
            for vid, title, number in session.execute(select(PromptVersion.id, Prompt.title, PromptVersion.version_number)
                                                      .join(Prompt, Prompt.id == PromptVersion.prompt_id)):
                versions[vid] = (title, number)
        groups: dict[int, list[Any]] = defaultdict(list)
        for r in runs:
            if r.error_type not in NOT_REQUESTS:
                groups[r.prompt_version_id].append(r)
        result = []
        for vid, items in groups.items():
            ok = [r for r in items if r.status == "success"]
            title, number = versions.get(vid, ("(deleted)", 0))
            result.append(VersionRow(title, number, len(items), len(ok), _mean([r.latency_ms for r in ok if r.latency_ms is not None]),
                                     sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in ok),
                                     _mean([scores[r.id] for r in ok if r.id in scores])))
        return sorted(result, key=lambda v: (-(v.avg_score if v.avg_score is not None else -1), v.prompt_title, v.version_number))

    def experiment_version_summary(self, experiment_id: int) -> list[dict[str, Any]]:
        """Per prompt version inside one experiment: runs, success rate, latency, tokens, cost and
        mean evaluation score per method. Used for A/B comparison of an original and an optimized prompt."""
        with self._db.session_scope() as session:
            versions = {vid: n for vid, n in session.execute(select(PromptVersion.id, PromptVersion.version_number)
                                                               .join(Experiment, Experiment.prompt_id == PromptVersion.prompt_id)
                                                               .where(Experiment.id == experiment_id))}
            runs = list(session.execute(select(ExperimentRun.id, ExperimentRun.prompt_version_id, ExperimentRun.status,
                                               ExperimentRun.latency_ms, ExperimentRun.input_tokens, ExperimentRun.output_tokens,
                                               ExperimentRun.cost_usd).where(ExperimentRun.experiment_id == experiment_id)))
            by_run: dict[int, dict[str, float]] = defaultdict(dict)
            if runs:
                for run_id, method, score in session.execute(
                        select(Evaluation.run_id, Evaluation.method, Evaluation.overall_score)
                        .where(Evaluation.run_id.in_([r.id for r in runs]), Evaluation.status == "ok", Evaluation.overall_score.is_not(None))):
                    by_run[run_id][method] = score
        groups: dict[int, list[Any]] = defaultdict(list)
        for r in runs:
            groups[r.prompt_version_id].append(r)
        rows = []
        for vid, items in sorted(groups.items(), key=lambda kv: versions.get(kv[0], 0)):
            ok = [r for r in items if r.status == "success"]
            costs = [r.cost_usd for r in ok if r.cost_usd is not None]
            scores: dict[str, float | None] = {}
            for method in ("rule", "reference", "llm_judge"):
                scores[method] = _mean([by_run[r.id][method] for r in ok if method in by_run.get(r.id, {})])
            rows.append({"version": versions.get(vid, 0), "runs": len(items), "successes": len(ok),
                         "avg_latency_ms": _mean([r.latency_ms for r in ok if r.latency_ms is not None]),
                         "tokens": sum((r.input_tokens or 0) + (r.output_tokens or 0) for r in ok),
                         "cost_usd": sum(costs) if costs else None, "scores": scores})
        return rows

    def average_score(self, *, method: str | None = None, since: datetime | None = None) -> tuple[float | None, int]:
        """(mean per-run evaluation score 0..100, number of evaluated runs) over the period."""
        with self._db.session_scope() as session:
            scores = self._scores_by_run(session, method)
            if since is not None and scores:
                in_period = {rid for (rid,) in session.execute(select(ExperimentRun.id).where(
                    ExperimentRun.started_at >= since, ExperimentRun.id.in_(list(scores))))}
                scores = {rid: s for rid, s in scores.items() if rid in in_period}
        return _mean(list(scores.values())), len(scores)
