"""Data export. Never includes API keys, key references or credential-store contents."""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ..context import AppContext
from ..database.models import (
    Evaluation, EvaluationCriterion, Experiment, ExperimentRun, ModelConfiguration, Project, Prompt, PromptTag,
    PromptVersion, TestCase, TestDataset,
)
from ..errors import NotFoundError
from .dataset_io import _atomic_write, neutralize


def _iso(value: Any) -> Any:
    return value.isoformat(timespec="seconds") if isinstance(value, datetime) else value


def _run_dict(run: ExperimentRun, version_numbers: dict[int, int], evaluations: list[Evaluation]) -> dict[str, Any]:
    return {
        "id": run.id, "prompt_version": version_numbers.get(run.prompt_version_id), "model": run.model_label,
        "test_case_id": run.test_case_id, "repeat_index": run.repeat_index, "retry_of_id": run.retry_of_id,
        "input_variables": run.input_variables, "expected_output": run.expected_output,
        "rendered_prompt": run.rendered_prompt, "response": run.response_text, "params": run.params,
        "started_at": _iso(run.started_at), "latency_ms": run.latency_ms, "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens, "tokens_estimated": run.tokens_estimated, "estimated_cost_usd": run.cost_usd,
        "status": run.status, "error_type": run.error_type, "error_message": run.error_message,
        "evaluations": [{"method": e.method, "status": e.status, "overall_score_0_100": e.overall_score,
                         "ai_generated": e.is_ai_generated, "evaluator": e.evaluator_label, "criteria": e.details,
                         "limitations": e.limitations, "error": e.error_message} for e in evaluations],
    }


def _experiment_payload(ctx: AppContext, experiment_id: int) -> dict[str, Any]:
    with ctx.db.session_scope() as session:
        experiment = session.get(Experiment, experiment_id)
        if experiment is None:
            raise NotFoundError("Experiment not found.")
        runs = list(session.scalars(select(ExperimentRun).where(ExperimentRun.experiment_id == experiment_id).order_by(ExperimentRun.id)))
        versions = {v.id: v.version_number for v in session.scalars(select(PromptVersion).where(PromptVersion.prompt_id == experiment.prompt_id))}
        evals: dict[int, list[Evaluation]] = {}
        for ev in session.scalars(select(Evaluation).where(Evaluation.run_id.in_([r.id for r in runs]) if runs else False)):
            evals.setdefault(ev.run_id, []).append(ev)
        return {"experiment": {"id": experiment.id, "name": experiment.name, "status": experiment.status,
                               "created_at": _iso(experiment.created_at), "finished_at": _iso(experiment.finished_at),
                               "config": experiment.config, "is_demo": experiment.is_demo},
                "runs": [_run_dict(r, versions, evals.get(r.id, [])) for r in runs]}


def export_experiment_json(ctx: AppContext, experiment_id: int, path: Path) -> int:
    payload = _experiment_payload(ctx, experiment_id)
    _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2))
    return len(payload["runs"])


def export_experiment_csv(ctx: AppContext, experiment_id: int, path: Path) -> int:
    payload = _experiment_payload(ctx, experiment_id)
    columns = ["run_id", "prompt_version", "model", "test_case_id", "repeat", "status", "error_type", "error_message",
               "latency_ms", "input_tokens", "output_tokens", "tokens_estimated", "estimated_cost_usd", "temperature",
               "max_output_tokens", "input_variables", "expected_output", "response", "rule_score", "reference_score",
               "llm_judge_score_ai_generated"]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for run in payload["runs"]:
        scores = {e["method"]: e["overall_score_0_100"] for e in run["evaluations"]}
        values = [run["id"], run["prompt_version"], run["model"], run["test_case_id"], run["repeat_index"], run["status"],
                  run["error_type"], run["error_message"], run["latency_ms"], run["input_tokens"], run["output_tokens"],
                  run["tokens_estimated"], run["estimated_cost_usd"], run["params"].get("temperature"),
                  run["params"].get("max_output_tokens"), json.dumps(run["input_variables"], ensure_ascii=False),
                  run["expected_output"], run["response"], scores.get("rule"), scores.get("reference"), scores.get("llm_judge")]
        writer.writerow([neutralize(v) if isinstance(v, str) else ("" if v is None else v) for v in values])
    _atomic_write(path, buffer.getvalue())
    return len(payload["runs"])


def export_all_json(ctx: AppContext, path: Path) -> dict[str, int]:
    """Everything the user created, without credentials."""
    with ctx.db.session_scope() as session:
        projects = [{"id": p.id, "name": p.name, "description": p.description, "is_demo": p.is_demo} for p in session.scalars(select(Project))]
        tags: dict[int, list[str]] = {}
        for t in session.scalars(select(PromptTag)):
            tags.setdefault(t.prompt_id, []).append(t.name)
        versions: dict[int, list[dict]] = {}
        for v in session.scalars(select(PromptVersion).order_by(PromptVersion.prompt_id, PromptVersion.version_number)):
            versions.setdefault(v.prompt_id, []).append({"version": v.version_number, "sections": v.sections, "note": v.note,
                                                         "source": v.source, "created_at": _iso(v.created_at)})
        prompts = [{"id": p.id, "project_id": p.project_id, "title": p.title, "folder": p.folder, "description": p.description,
                    "tags": sorted(tags.get(p.id, [])), "versions": versions.get(p.id, [])} for p in session.scalars(select(Prompt))]
        cases: dict[int, list[dict]] = {}
        for c in session.scalars(select(TestCase).order_by(TestCase.dataset_id, TestCase.position)):
            cases.setdefault(c.dataset_id, []).append({"input_variables": c.input_variables, "expected_output": c.expected_output,
                                                       "category": c.category, "tags": c.tags, "metadata": c.metadata_json})
        datasets = [{"id": d.id, "name": d.name, "description": d.description, "cases": cases.get(d.id, [])} for d in session.scalars(select(TestDataset))]
        models = [{"id": m.id, "provider": m.provider, "model_identifier": m.model_identifier, "display_name": m.display_name,
                   "endpoint": m.endpoint, "temperature": m.temperature, "max_output_tokens": m.max_output_tokens,
                   "timeout_s": m.timeout_s, "enabled": m.enabled, "input_price_per_mtok": m.input_price_per_mtok,
                   "output_price_per_mtok": m.output_price_per_mtok} for m in session.scalars(select(ModelConfiguration))]
        criteria = [{"key": c.key, "name": c.name, "description": c.description, "weight": c.weight, "min": c.min_score,
                     "max": c.max_score, "method": c.method, "enabled": c.enabled} for c in session.scalars(select(EvaluationCriterion))]
        experiment_ids = list(session.scalars(select(Experiment.id).order_by(Experiment.id)))
    experiments = [_experiment_payload(ctx, eid) for eid in experiment_ids]
    payload = {"format": "promptlab-export", "version": 1, "exported_at": _iso(datetime.now()), "projects": projects,
               "prompts": prompts, "datasets": datasets, "models": models, "criteria": criteria, "experiments": experiments}
    _atomic_write(path, json.dumps(payload, ensure_ascii=False, indent=2))
    return {"projects": len(projects), "prompts": len(prompts), "datasets": len(datasets), "models": len(models),
            "experiments": len(experiments)}
