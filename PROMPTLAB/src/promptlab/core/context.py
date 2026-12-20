"""Dependency container. One instance is built at startup and passed to the UI."""

from __future__ import annotations

from dataclasses import dataclass

from .config import AppPaths
from .database.session import Database
from .experiments.runner import ExperimentRunner
from .secrets import SecretStore, make_secret_store
from .services.analytics import AnalyticsService
from .services.datasets import DatasetService
from .services.evaluation_service import EvaluationService
from .services.models import ModelService
from .services.optimizer import OptimizerService
from .services.projects import ProjectService
from .services.prompts import PromptService
from .services.settings_service import SettingsService


@dataclass
class AppContext:
    paths: AppPaths
    db: Database
    secrets: SecretStore
    settings: SettingsService
    projects: ProjectService
    prompts: PromptService
    models: ModelService
    datasets: DatasetService
    evaluation: EvaluationService
    runner: ExperimentRunner
    optimizer: OptimizerService
    analytics: AnalyticsService

    def close(self) -> None:
        self.db.close()


def build_context(paths: AppPaths, secrets: SecretStore | None = None) -> AppContext:
    paths.ensure()
    db = Database(paths.db_path)
    db.initialize()
    store = secrets if secrets is not None else make_secret_store()
    models = ModelService(db, store)
    prompts = PromptService(db)
    evaluation = EvaluationService(db, models)
    return AppContext(
        paths=paths, db=db, secrets=store, settings=SettingsService(db), projects=ProjectService(db), prompts=prompts,
        models=models, datasets=DatasetService(db), evaluation=evaluation,
        runner=ExperimentRunner(db, models, evaluation), optimizer=OptimizerService(prompts, models),
        analytics=AnalyticsService(db),
    )
