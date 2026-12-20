"""Key/value application settings stored in the database."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from ..database.models import ApplicationSettings
from ..database.session import Database

DEFAULTS: dict[str, Any] = {
    "default_model_id": None,
    "default_temperature": 0.7,
    "default_max_output_tokens": 1024,
    "default_timeout_s": 60,
    "log_level": "INFO",
    "accent": "#64f5b0",
    "evaluator_model_id": None,
}


class SettingsService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, key: str, default: Any = None) -> Any:
        with self._db.session_scope() as session:
            row = session.get(ApplicationSettings, key)
            if row is None:
                return DEFAULTS.get(key, default) if default is None else default
            return row.value

    def set(self, key: str, value: Any) -> None:
        with self._db.session_scope() as session:
            row = session.get(ApplicationSettings, key)
            if row is None:
                session.add(ApplicationSettings(key=key, value=value))
            else:
                row.value = value

    def all(self) -> dict[str, Any]:
        with self._db.session_scope() as session:
            stored = {r.key: r.value for r in session.scalars(select(ApplicationSettings))}
        return {**DEFAULTS, **stored}
