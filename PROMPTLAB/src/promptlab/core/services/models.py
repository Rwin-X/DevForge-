"""Model registry. API keys go to the OS credential store; the database keeps only a reference."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..database.models import ModelConfiguration, utcnow
from ..database.session import Database
from ..domain.schemas import ModelSettings
from ..errors import NotFoundError, ValidationFailure
from ..providers.base import ConnectionStatus, ProviderAdapter, ProviderError
from ..providers.registry import create_adapter, provider_needs_key
from ..secrets import SecretStore, SecretStoreError

log = logging.getLogger("promptlab.models")


@dataclass
class ModelInfo:
    id: int
    provider: str
    model_identifier: str
    display_name: str
    endpoint: str | None
    temperature: float
    max_output_tokens: int
    timeout_s: int
    enabled: bool
    input_price_per_mtok: float | None
    output_price_per_mtok: float | None
    has_key: bool
    is_demo: bool

    @property
    def label(self) -> str:
        return f"{self.display_name} ({self.provider}/{self.model_identifier})"


def _validate(**data) -> ModelSettings:  # noqa: ANN003
    try:
        return ModelSettings(**data)
    except ValidationError as exc:
        issues = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        raise ValidationFailure("Invalid model settings.", issues) from None


class ModelService:
    def __init__(self, db: Database, secrets: SecretStore) -> None:
        self._db = db
        self._secrets = secrets

    @property
    def secrets_available(self) -> bool:
        return self._secrets.available

    def _info(self, row: ModelConfiguration) -> ModelInfo:
        has_key = bool(row.api_key_ref and self._safe_get(row.api_key_ref))
        return ModelInfo(row.id, row.provider, row.model_identifier, row.display_name, row.endpoint, row.temperature,
                         row.max_output_tokens, row.timeout_s, row.enabled, row.input_price_per_mtok,
                         row.output_price_per_mtok, has_key, row.is_demo)

    def _safe_get(self, ref: str) -> str | None:
        try:
            return self._secrets.get(ref)
        except SecretStoreError:
            return None

    def list_models(self, *, enabled_only: bool = False) -> list[ModelInfo]:
        with self._db.session_scope() as session:
            stmt = select(ModelConfiguration).order_by(ModelConfiguration.display_name)
            if enabled_only:
                stmt = stmt.where(ModelConfiguration.enabled.is_(True))
            return [self._info(r) for r in session.scalars(stmt)]

    def get(self, model_id: int) -> ModelInfo:
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            return self._info(row)

    def create(self, api_key: str | None = None, *, is_demo: bool = False, **data) -> ModelInfo:  # noqa: ANN003
        settings = _validate(**data)
        ref = None
        if api_key:
            ref = f"model-{uuid.uuid4().hex[:12]}"
            self._secrets.set(ref, api_key)  # raises SecretStoreError when no store exists
        try:
            with self._db.session_scope() as session:
                row = ModelConfiguration(api_key_ref=ref, is_demo=is_demo, **settings.model_dump())
                session.add(row)
                session.flush()
                return self._info(row)
        except IntegrityError:
            if ref:
                self._secrets.delete(ref)
            raise ValidationFailure(f"A model named '{settings.display_name}' already exists.") from None

    def update(self, model_id: int, **data) -> ModelInfo:  # noqa: ANN003
        settings = _validate(**data)
        try:
            with self._db.session_scope() as session:
                row = session.get(ModelConfiguration, model_id)
                if row is None:
                    raise NotFoundError("Model not found.")
                for key, value in settings.model_dump().items():
                    setattr(row, key, value)
                row.updated_at = utcnow()
                session.flush()
                return self._info(row)
        except IntegrityError:
            raise ValidationFailure(f"A model named '{settings.display_name}' already exists.") from None

    def set_enabled(self, model_id: int, enabled: bool) -> None:
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            row.enabled = enabled

    def set_api_key(self, model_id: int, api_key: str) -> None:
        api_key = api_key.strip()
        if not api_key:
            raise ValidationFailure("API key must not be empty.")
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            ref = row.api_key_ref or f"model-{uuid.uuid4().hex[:12]}"
            self._secrets.set(ref, api_key)
            row.api_key_ref = ref

    def clear_api_key(self, model_id: int) -> None:
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            if row.api_key_ref:
                self._secrets.delete(row.api_key_ref)
            row.api_key_ref = None

    def delete(self, model_id: int) -> None:
        """Removes the configuration and its stored key. Past runs keep their model label."""
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            if row.api_key_ref:
                try:
                    self._secrets.delete(row.api_key_ref)
                except SecretStoreError:
                    log.warning("Could not delete credential for model %s", model_id)
            session.delete(row)

    def build_adapter(self, model_id: int) -> tuple[ProviderAdapter, ModelInfo]:
        with self._db.session_scope() as session:
            row = session.get(ModelConfiguration, model_id)
            if row is None:
                raise NotFoundError("Model not found.")
            ref, info = row.api_key_ref, self._info(row)
        key = self._secrets.get(ref) if ref else None
        if provider_needs_key(info.provider) and not key:
            raise ProviderError("No API key is stored for this model.")
        return create_adapter(info.provider, info.model_identifier, api_key=key, endpoint=info.endpoint), info

    def test_connection(self, model_id: int) -> ConnectionStatus:
        try:
            adapter, _ = self.build_adapter(model_id)
        except ProviderError as exc:
            return ConnectionStatus(False, str(exc))
        try:
            return adapter.validate_connection()
        except ProviderError as exc:
            return ConnectionStatus(False, str(exc))
        finally:
            adapter.close()
