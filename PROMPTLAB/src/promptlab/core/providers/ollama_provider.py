"""Ollama local server."""

from __future__ import annotations

from typing import Any

from .base import ConnectionStatus, GenerationRequest, GenerationResponse, ProviderAdapter, ResponseFormatError
from .openai_provider import _int_or_none


class OllamaAdapter(ProviderAdapter):
    provider = "ollama"
    default_endpoint = "http://localhost:11434"
    requires_key = False

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        messages = []
        if request.system.strip():
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.user})
        payload: dict[str, Any] = {
            "model": self.model_identifier, "messages": messages, "stream": False,
            "options": {"temperature": request.temperature, "num_predict": request.max_output_tokens},
        }
        response = self._send("POST", f"{self.endpoint}/api/chat", payload=payload, timeout=request.timeout_s)
        data = self._json(response)
        message = data.get("message")
        if not isinstance(message, dict) or "content" not in message:
            raise ResponseFormatError("Response is missing message.content.")
        reason = data.get("done_reason")
        return GenerationResponse(text=str(message["content"]), input_tokens=_int_or_none(data.get("prompt_eval_count")),
                                  output_tokens=_int_or_none(data.get("eval_count")), finish_reason=reason,
                                  truncated=reason == "length")

    def validate_connection(self) -> ConnectionStatus:
        data = self._json(self._send("GET", f"{self.endpoint}/api/tags", timeout=10))
        names = [m.get("name") for m in data.get("models", []) if isinstance(m, dict)]
        if self.model_identifier not in names and f"{self.model_identifier}:latest" not in names:
            return ConnectionStatus(True, f"Server reachable, but model '{self.model_identifier}' is not installed.",
                                    {"installed": names})
        return ConnectionStatus(True, "Connection verified.", {"installed": names})

    def get_model_metadata(self) -> dict[str, Any]:
        data = self._json(self._send("POST", f"{self.endpoint}/api/show", payload={"model": self.model_identifier}, timeout=15))
        details = data.get("details") if isinstance(data.get("details"), dict) else {}
        return {k: details[k] for k in ("family", "parameter_size", "quantization_level") if k in details}
