"""Validated parameter objects shared by services, providers and the UI."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROVIDERS = ("openai", "anthropic", "gemini", "openai_compatible", "ollama", "mock")
PROVIDER_LABELS = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "gemini": "Google Gemini",
    "openai_compatible": "OpenAI-compatible endpoint",
    "ollama": "Ollama (local)",
    "mock": "Mock (offline, deterministic)",
}


class GenerationParams(BaseModel):
    """Per-request generation settings. Recorded with every run for disclosure."""

    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1024, ge=1, le=200_000)
    timeout_s: int = Field(default=60, ge=1, le=900)


class ModelSettings(BaseModel):
    """Validated input for creating or updating a model configuration."""

    model_config = ConfigDict(extra="forbid")

    provider: str
    model_identifier: str = Field(min_length=1, max_length=200)
    display_name: str = Field(min_length=1, max_length=120)
    endpoint: str | None = Field(default=None, max_length=500)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)
    max_output_tokens: int = Field(default=1024, ge=1, le=200_000)
    timeout_s: int = Field(default=60, ge=1, le=900)
    enabled: bool = True
    input_price_per_mtok: float | None = Field(default=None, ge=0.0)
    output_price_per_mtok: float | None = Field(default=None, ge=0.0)

    @field_validator("provider")
    @classmethod
    def _provider_known(cls, value: str) -> str:
        if value not in PROVIDERS:
            raise ValueError(f"Unknown provider: {value}")
        return value

    @field_validator("endpoint")
    @classmethod
    def _endpoint_ok(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip().rstrip("/")
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("Endpoint must start with http:// or https://")
        return value

    @field_validator("model_identifier", "display_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Must not be empty")
        return value
