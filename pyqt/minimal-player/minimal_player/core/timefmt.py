"""Time formatting helpers."""
from __future__ import annotations


def format_ms(ms: int) -> str:
    """72_000 -> '1:12', 3_725_000 -> '1:02:05'. Negative values clamp to zero."""
    total = max(0, int(ms)) // 1000
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"
