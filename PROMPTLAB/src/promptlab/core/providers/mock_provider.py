"""Deterministic offline provider used by tests and demo mode. Makes no network calls.

Behaviour is driven by the model identifier so tests can exercise every failure path:
mock-fail-auth, mock-fail-rate, mock-fail-timeout, mock-fail-network, mock-fail-token,
mock-fail-server, mock-garbage (returns malformed JSON for judge and optimizer prompts) and
mock-slow (sleeps 0.25 s per request, for responsiveness and cancellation tests).
"""

from __future__ import annotations

import hashlib
import json
import time

from .base import (
    AuthenticationError, ConnectionStatus, GenerationRequest, GenerationResponse, NetworkError, ProviderAdapter,
    ProviderTimeout, RateLimitError, ServerError, TokenLimitError,
)

JUDGE_MARKER = "PROMPTLAB_JUDGE_TASK"
OPTIMIZER_MARKER = "PROMPTLAB_OPTIMIZER_TASK"
_WORDS = ("analysis", "result", "summary", "approach", "reason", "detail", "step", "context", "answer", "outcome",
          "factor", "signal", "pattern", "method", "output", "sample")


def _digest(*parts: str) -> int:
    return int(hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()[:12], 16)


def _estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) * 1.3))


class MockAdapter(ProviderAdapter):
    provider = "mock"
    requires_key = False
    default_endpoint = "mock://local"

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        ident = self.model_identifier
        failures = {
            "mock-fail-auth": AuthenticationError("Mock authentication failure."),
            "mock-fail-rate": RateLimitError("Mock rate limit.", retry_after=0.0),
            "mock-fail-timeout": ProviderTimeout("Mock timeout."),
            "mock-fail-network": NetworkError("Mock network failure."),
            "mock-fail-token": TokenLimitError("Mock token limit."),
            "mock-fail-server": ServerError("Mock server error.", status=503),
        }
        if ident in failures:
            raise failures[ident]
        if ident.startswith("mock-slow"):
            time.sleep(0.25)
        seed = _digest(ident, request.system, request.user, f"{request.temperature:.2f}")
        if JUDGE_MARKER in request.user:
            text = "this is not json" if ident == "mock-garbage" else self._judge_reply(request.user, seed)
        elif OPTIMIZER_MARKER in request.user:
            text = "{broken" if ident == "mock-garbage" else self._optimizer_reply()
        else:
            text = self._answer(request.user, seed)
        out_tokens = _estimate_tokens(text)
        truncated = out_tokens > request.max_output_tokens
        if truncated:
            text = " ".join(text.split()[: max(1, int(request.max_output_tokens / 1.3))])
            out_tokens = request.max_output_tokens
        return GenerationResponse(
            text=text,
            input_tokens=_estimate_tokens(request.system + " " + request.user),
            output_tokens=out_tokens,
            latency_ms=120.0 + (seed % 780),
            finish_reason="length" if truncated else "stop",
            truncated=truncated,
        )

    @staticmethod
    def _answer(user: str, seed: int) -> str:
        head = " ".join(user.split()[:14])
        rng = seed
        words = []
        for _ in range(18 + seed % 20):
            words.append(_WORDS[rng % len(_WORDS)])
            rng //= 3
            rng = rng or seed + 7
        return f"Mock answer regarding: {head}. " + " ".join(words) + "."

    @staticmethod
    def _judge_reply(user: str, seed: int) -> str:
        keys = []
        for line in user.splitlines():
            if line.startswith("- criterion:"):
                keys.append(line.split(":", 1)[1].strip().split(" ")[0])
        criteria = []
        for index, key in enumerate(keys or ["relevance"]):
            score = 5 + (seed >> (index * 3)) % 5
            criteria.append({"criterion": key, "score": float(score), "explanation": f"Mock assessment of {key}.",
                             "evidence": "Deterministic mock evidence."})
        overall = sum(c["score"] for c in criteria) / len(criteria)
        return json.dumps({"criteria": criteria, "overall_score": overall,
                           "limitations": "Mock judge; scores are deterministic placeholders."})

    @staticmethod
    def _optimizer_reply() -> str:
        return json.dumps({
            "summary": "Mock proposal: state the task and output format explicitly.",
            "changes": [{"section": "constraints", "rationale": "Explicit limits reduce ambiguity.",
                         "new_text": "Answer in at most three sentences. State assumptions explicitly."}],
        })

    def validate_connection(self) -> ConnectionStatus:
        return ConnectionStatus(True, "Mock provider (no network).")

    def get_model_metadata(self):
        return {"id": self.model_identifier, "note": "mock"}
