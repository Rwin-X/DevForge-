"""Google Gemini generateContent API."""

from __future__ import annotations

from typing import Any

from .base import ConnectionStatus, GenerationRequest, GenerationResponse, ProviderAdapter, ResponseFormatError
from .openai_provider import _int_or_none


class GeminiAdapter(ProviderAdapter):
    provider = "gemini"
    default_endpoint = "https://generativelanguage.googleapis.com/v1beta"

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self._require_key(), "Content-Type": "application/json"}

    @property
    def _model_path(self) -> str:
        name = self.model_identifier
        return name if name.startswith("models/") else f"models/{name}"

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": {"temperature": request.temperature, "maxOutputTokens": request.max_output_tokens},
        }
        if request.system.strip():
            payload["systemInstruction"] = {"parts": [{"text": request.system}]}
        response = self._send("POST", f"{self.endpoint}/{self._model_path}:generateContent", headers=self._headers(),
                              payload=payload, timeout=request.timeout_s)
        data = self._json(response)
        candidates = data.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            feedback = data.get("promptFeedback", {})
            reason = feedback.get("blockReason") if isinstance(feedback, dict) else None
            raise ResponseFormatError(f"No candidates returned (block reason: {reason or 'unknown'}).")
        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        usage = data.get("usageMetadata") if isinstance(data.get("usageMetadata"), dict) else {}
        finish = candidate.get("finishReason")
        return GenerationResponse(text=text, input_tokens=_int_or_none(usage.get("promptTokenCount")),
                                  output_tokens=_int_or_none(usage.get("candidatesTokenCount")),
                                  finish_reason=finish, truncated=finish == "MAX_TOKENS")

    def validate_connection(self) -> ConnectionStatus:
        response = self._send("GET", f"{self.endpoint}/models?pageSize=1", headers=self._headers(), timeout=15)
        self._json(response)
        return ConnectionStatus(True, "Connection verified.")

    def get_model_metadata(self) -> dict[str, Any]:
        response = self._send("GET", f"{self.endpoint}/{self._model_path}", headers=self._headers(), timeout=15)
        data = self._json(response)
        return {k: data[k] for k in ("displayName", "inputTokenLimit", "outputTokenLimit") if k in data}
