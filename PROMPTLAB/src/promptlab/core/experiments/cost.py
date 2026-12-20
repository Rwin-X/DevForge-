"""Token and cost estimation. Never invents a number when inputs are missing."""

from __future__ import annotations


def estimate_tokens(text: str) -> int:
    """Rough character-based estimate (about 4 characters per token). Always flagged as estimated."""
    return max(1, round(len(text) / 4)) if text else 0


def estimate_cost(input_tokens: int | None, output_tokens: int | None, input_price_per_mtok: float | None,
                  output_price_per_mtok: float | None) -> float | None:
    """USD cost from configured per-million-token prices; None when prices or token counts are unavailable."""
    if input_tokens is None or output_tokens is None:
        return None
    if input_price_per_mtok is None or output_price_per_mtok is None:
        return None
    return round(input_tokens / 1_000_000 * input_price_per_mtok + output_tokens / 1_000_000 * output_price_per_mtok, 8)
