"""Discounted cash flow measures. Pure Python, no Qt.

Convention: flows[0] is the first project year and is not discounted;
flows[k] is discounted by (1 + rate) ** k.
"""
from __future__ import annotations

from typing import Optional, Sequence


def npv(rate: float, flows: Sequence[float]) -> float:
    return sum(cf / (1.0 + rate) ** k for k, cf in enumerate(flows))


def irr(flows: Sequence[float], tol: float = 1e-10) -> Optional[float]:
    """Internal rate of return by grid bracketing plus bisection. None if no root."""
    if not flows or not any(c < 0 for c in flows) or not any(c > 0 for c in flows):
        return None
    grid = [-0.9 + 0.05 * i for i in range(0, 220)]  # -90% .. +1000%
    prev_r, prev_v = grid[0], npv(grid[0], flows)
    for r in grid[1:]:
        v = npv(r, flows)
        if prev_v == 0.0:
            return prev_r
        if prev_v * v < 0.0:
            lo, hi, flo = prev_r, r, prev_v
            for _ in range(200):
                mid = (lo + hi) / 2.0
                fm = npv(mid, flows)
                if abs(fm) < tol or (hi - lo) < tol:
                    return mid
                if flo * fm < 0.0:
                    hi = mid
                else:
                    lo, flo = mid, fm
            return (lo + hi) / 2.0
        prev_r, prev_v = r, v
    return None


def mirr(flows: Sequence[float], finance_rate: float, reinvest_rate: float) -> Optional[float]:
    n = len(flows) - 1
    if n < 1:
        return None
    fv_pos = sum(c * (1.0 + reinvest_rate) ** (n - k) for k, c in enumerate(flows) if c > 0)
    pv_neg = sum(c / (1.0 + finance_rate) ** k for k, c in enumerate(flows) if c < 0)
    if fv_pos <= 0.0 or pv_neg >= 0.0:
        return None
    return (fv_pos / -pv_neg) ** (1.0 / n) - 1.0


def payback(flows: Sequence[float], rate: float = 0.0) -> Optional[float]:
    """Years until cumulative (optionally discounted) flow turns non-negative.

    Counted in whole and fractional years from the start of the first project year
    (so the construction period is included); linear interpolation inside the year
    in which the cumulative flow turns non-negative.
    Returns None if the investment is not recovered within the horizon.
    """
    cum = 0.0
    for i, cf in enumerate(flows):
        d = cf / (1.0 + rate) ** i
        prev = cum
        cum += d
        if prev < 0.0 <= cum and d > 0.0:
            return i + (-prev) / d
    return 0.0 if flows and all(c >= 0 for c in flows) else None
