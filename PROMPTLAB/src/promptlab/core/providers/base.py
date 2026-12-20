"""Provider adapter interface, request and response types, and the error hierarchy."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from ..errors import PromptLabError
from ..redaction import redact


class ProviderError(PromptLabError):
    """Base provider failure. `kind` is a stable short name stored with failed runs."""

    kind = "provider_error"
    retryable = False

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(redact(message)[:500])
        self.status = status


class AuthenticationError(ProviderError):
    kind = "authentication"


class RateLimitError(ProviderError):
    kind = "rate_limit"
    retryable = True

    def __init__(self, message: str, *, retry_after: float | None = None, status: int | None = 429) -> None:
        super().__init__(message, status=status)
        self.retry_after = retry_after


class ProviderTimeout(ProviderError):
    kind = "timeout"
    retryable = True


class NetworkError(ProviderError):
    kind = "network"
    retryable = True


class TokenLimitError(ProviderError):
    kind = "token_limit"


class ServerError(ProviderError):
    kind = "server_error"
    retryable = True


class ResponseFormatError(ProviderError):
    kind = "bad_response"


@dataclass
class GenerationRequest:
    system: str
    user: str
    temperature: float
    max_output_tokens: int
    timeout_s: float


@dataclass
class GenerationResponse:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: float | None = None  # set only by providers that report it (the mock); runner measures otherwise
    finish_reason: str | None = None
    truncated: bool = False


@dataclass
class ConnectionStatus:
    ok: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)


_TOKEN_HINTS = ("context length", "context_length", "maximum context", "too many tokens", "prompt is too long",
                "token limit", "max_tokens", "input is too long", "exceeds the maximum")


class ProviderAdapter(ABC):
    """Consistent interface over every provider. Instances hold the key in memory only."""

    provider = ""
    default_endpoint: str | None = None
    requires_key = True

    def __init__(self, model_identifier: str, api_key: str | None = None, endpoint: str | None = None,
                 client: httpx.Client | None = None) -> None:
        self.model_identifier = model_identifier
        self._api_key = api_key
        self.endpoint = (endpoint or self.default_endpoint or "").rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(follow_redirects=False)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __repr__(self) -> str:  # never include the key
        return f"<{type(self).__name__} model={self.model_identifier!r} endpoint={self.endpoint!r}>"

    @abstractmethod
    def generate(self, request: GenerationRequest) -> GenerationResponse: ...

    @abstractmethod
    def validate_connection(self) -> ConnectionStatus: ...

    def get_model_metadata(self) -> dict[str, Any]:
        """Provider-reported metadata when supported. Returns {} when the provider offers none."""
        return {}

    # ---- shared HTTP plumbing ----

    def _require_key(self) -> str:
        if self.requires_key and not self._api_key:
            raise AuthenticationError("No API key is configured for this model.")
        return self._api_key or ""

    def _send(self, method: str, url: str, *, headers: dict[str, str] | None = None,
              payload: dict[str, Any] | None = None, timeout: float = 60.0) -> httpx.Response:
        host = urlparse(url).netloc or url
        try:
            response = self._client.request(method, url, headers=headers, json=payload, timeout=timeout)
        except httpx.TimeoutException:
            raise ProviderTimeout(f"Request to {host} timed out after {timeout:.0f} s.") from None
        except httpx.TransportError as exc:
            raise NetworkError(f"Network error contacting {host}: {type(exc).__name__}.") from None
        if response.status_code >= 400:
            raise self._error_from_response(response)
        return response

    @staticmethod
    def _json(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            raise ResponseFormatError("Provider returned a body that is not valid JSON.") from None
        if not isinstance(data, dict):
            raise ResponseFormatError("Provider returned an unexpected JSON structure.")
        return data

    @staticmethod
    def _error_message(response: httpx.Response) -> str:
        try:
            data = response.json()
        except (json.JSONDecodeError, ValueError):
            return response.text[:200] or f"HTTP {response.status_code}"
        if isinstance(data, dict):
            err = data.get("error", data)
            if isinstance(err, dict):
                return str(err.get("message") or err.get("detail") or err)[:300]
            return str(err)[:300]
        return f"HTTP {response.status_code}"

    def _error_from_response(self, response: httpx.Response) -> ProviderError:
        status = response.status_code
        message = self._error_message(response)
        lowered = message.lower()
        if status in (401, 403):
            return AuthenticationError(f"Authentication failed ({status}): {message}", status=status)
        if status == 429:
            retry_after = None
            header = response.headers.get("retry-after")
            if header:
                try:
                    retry_after = float(header)
                except ValueError:
                    retry_after = None
            return RateLimitError(f"Rate limit reached: {message}", retry_after=retry_after)
        if status == 413 or (status == 400 and any(hint in lowered for hint in _TOKEN_HINTS)):
            return TokenLimitError(f"Token limit exceeded: {message}", status=status)
        if status in (408, 504):
            return ProviderTimeout(f"Provider timed out ({status}): {message}", status=status)
        if status >= 500:
            return ServerError(f"Provider error ({status}): {message}", status=status)
        return ProviderError(f"Request rejected ({status}): {message}", status=status)
