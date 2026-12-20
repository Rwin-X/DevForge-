"""Anthropic Messages API."""

from __future__ import annotations

from typing import Any

from .base import ConnectionStatus, GenerationRequest, GenerationResponse, ProviderAdapter, ResponseFormatError
from .openai_provider import _int_or_none

ANTHROPIC_VERSION = "2023-06-01"


class AnthropicAdapter(ProviderAdapter):
    provider = "anthropic"
    default_endpoint = "https://api.anthropic.com"

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self._require_key(), "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json"}

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        payload: dict[str, Any] = {
            "model": self.model_identifier,
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
            "messages": [{"role": "user", "content": request.user}],
        }
        if request.system.strip():
            payload["system"] = request.system
        response = self._send("POST", f"{self.endpoint}/v1/messages", headers=self._headers(), payload=payload,
                              timeout=request.timeout_s)
        data = self._json(response)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ResponseFormatError("Response is missing the content list.")
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        stop = data.get("stop_reason")
        return GenerationResponse(text=text, input_tokens=_int_or_none(usage.get("input_tokens")),
                                  output_tokens=_int_or_none(usage.get("output_tokens")),
                                  finish_reason=stop, truncated=stop == "max_tokens")

    def validate_connection(self) -> ConnectionStatus:
        response = self._send("GET", f"{self.endpoint}/v1/models?limit=1", headers=self._headers(), timeout=15)
        self._json(response)
        return ConnectionStatus(True, "Connection verified.")

    def get_model_metadata(self) -> dict[str, Any]:
        response = self._send("GET", f"{self.endpoint}/v1/models/{self.model_identifier}", headers=self._headers(), timeout=15)
        data = self._json(response)
        return {k: data[k] for k in ("id", "display_name", "created_at") if k in data}
