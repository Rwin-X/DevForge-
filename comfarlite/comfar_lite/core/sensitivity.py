"""Sensitivity and switching values. Plain-dict in/out so it can run in a worker process."""
from __future__ import annotations

from .calc import Scenario, compute
from .model import Project

VARIABLES = ["price", "volume", "var_cost", "fixed_cost", "capex"]
DELTAS = [-0.2, -0.1, 0.0, 0.1, 0.2]


def _npv(p: Project, var: str, delta: float) -> float:
    return compute(p, Scenario(**{var: 1.0 + delta})).metrics["npv"]


def _switching(p: Project, var: str):
    """Relative change of `var` at which NPV crosses zero, or None within -95%..+200%."""
    f0 = _npv(p, var, 0.0)
    roots = []
    for end in (-0.95, 2.0):
        fe = _npv(p, var, end)
        if f0 * fe >= 0.0:
            continue
        lo, hi = (end, 0.0) if end < 0 else (0.0, end)
        flo = _npv(p, var, lo)
        for _ in range(50):
            mid = (lo + hi) / 2.0
            fm = _npv(p, var, mid)
            if flo * fm <= 0.0:
                hi = mid
            else:
                lo, flo = mid, fm
        roots.append((lo + hi) / 2.0)
    return min(roots, key=abs) if roots else None


def run_sensitivity(project_dict: dict, deltas=DELTAS) -> dict:
    """Top-level function: picklable for run_process."""
    p = Project.from_dict(project_dict)
    base = compute(p).metrics
    out = {"deltas": list(deltas), "base": {"npv": base["npv"], "irr": base["irr"]}, "vars": {}}
    for var in VARIABLES:
        pts = []
        for d in deltas:
            m = compute(p, Scenario(**{var: 1.0 + d})).metrics
            pts.append([m["npv"], m["irr"]])
        out["vars"][var] = {"points": pts, "switching": _switching(p, var)}
    return out
