"""Adapter factory."""

from __future__ import annotations

import httpx

from .anthropic_provider import AnthropicAdapter
from .base import ProviderAdapter, ProviderError
from .gemini_provider import GeminiAdapter
from .mock_provider import MockAdapter
from .ollama_provider import OllamaAdapter
from .openai_provider import OpenAIAdapter, OpenAICompatibleAdapter

_ADAPTERS: dict[str, type[ProviderAdapter]] = {
    "openai": OpenAIAdapter,
    "anthropic": AnthropicAdapter,
    "gemini": GeminiAdapter,
    "openai_compatible": OpenAICompatibleAdapter,
    "ollama": OllamaAdapter,
    "mock": MockAdapter,
}


def default_endpoint(provider: str) -> str | None:
    cls = _ADAPTERS.get(provider)
    return cls.default_endpoint if cls else None


def provider_needs_key(provider: str) -> bool:
    cls = _ADAPTERS.get(provider)
    return bool(cls and cls.requires_key)


def create_adapter(provider: str, model_identifier: str, *, api_key: str | None = None, endpoint: str | None = None,
                   client: httpx.Client | None = None) -> ProviderAdapter:
    cls = _ADAPTERS.get(provider)
    if cls is None:
        raise ProviderError(f"Unknown provider: {provider}")
    return cls(model_identifier, api_key=api_key, endpoint=endpoint, client=client)
