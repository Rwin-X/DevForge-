"""OpenAI and OpenAI-compatible chat completions."""

from __future__ import annotations

from typing import Any

from .base import (
    ConnectionStatus, GenerationRequest, GenerationResponse, ProviderAdapter, ProviderError, ResponseFormatError,
)


class OpenAICompatibleAdapter(ProviderAdapter):
    """Works with any server exposing /chat/completions and /models (LM Studio, vLLM, llama.cpp...)."""

    provider = "openai_compatible"
    default_endpoint = None
    requires_key = False
    token_param = "max_tokens"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        if not self.endpoint:
            raise ProviderError("An endpoint URL is required for this provider.")

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        key = self._api_key
        if key:
            headers["Authorization"] = f"Bearer {key}"
        return headers

    def _payload(self, request: GenerationRequest, include_temperature: bool = True) -> dict[str, Any]:
        messages = []
        if request.system.strip():
            messages.append({"role": "system", "content": request.system})
        messages.append({"role": "user", "content": request.user})
        payload: dict[str, Any] = {"model": self.model_identifier, "messages": messages,
                                   self.token_param: request.max_output_tokens}
        if include_temperature:
            payload["temperature"] = request.temperature
        return payload

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        self._require_key()
        url = f"{self.endpoint}/chat/completions"
        try:
            response = self._send("POST", url, headers=self._headers(), payload=self._payload(request),
                                  timeout=request.timeout_s)
        except ProviderError as exc:
            # Some models reject a temperature value; retry once without it.
            if exc.status == 400 and "temperature" in str(exc).lower():
                response = self._send("POST", url, headers=self._headers(),
                                      payload=self._payload(request, include_temperature=False),
                                      timeout=request.timeout_s)
            else:
                raise
        return self._parse(self._json(response))

    @staticmethod
    def _parse(data: dict[str, Any]) -> GenerationResponse:
        try:
            choice = data["choices"][0]
            content = choice["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ResponseFormatError("Response is missing choices[0].message.content.") from None
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        finish = choice.get("finish_reason")
        return GenerationResponse(
            text=str(content),
            input_tokens=_int_or_none(usage.get("prompt_tokens")),
            output_tokens=_int_or_none(usage.get("completion_tokens")),
            finish_reason=finish,
            truncated=finish == "length",
        )

    def validate_connection(self) -> ConnectionStatus:
        self._require_key()
        response = self._send("GET", f"{self.endpoint}/models", headers=self._headers(), timeout=15)
        data = self._json(response)
        models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict)]
        found = self.model_identifier in models if models else None
        if found is False:
            return ConnectionStatus(True, f"Connected, but model '{self.model_identifier}' was not listed.",
                                    {"model_count": len(models)})
        return ConnectionStatus(True, "Connection verified.", {"model_count": len(models)})

    def get_model_metadata(self) -> dict[str, Any]:
        response = self._send("GET", f"{self.endpoint}/models/{self.model_identifier}", headers=self._headers(), timeout=15)
        data = self._json(response)
        return {k: data[k] for k in ("id", "owned_by", "created") if k in data}


class OpenAIAdapter(OpenAICompatibleAdapter):
    provider = "openai"
    default_endpoint = "https://api.openai.com/v1"
    requires_key = True
    token_param = "max_completion_tokens"


def _int_or_none(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
