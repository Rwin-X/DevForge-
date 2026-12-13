"""Force-directed layout (Fruchterman-Reingold with a spatial grid). Pure Python, picklable
entry point so it can run in a worker process."""
from __future__ import annotations

import math
import random

Positions = dict[int, tuple[float, float]]


def layout(nodes: list[int], edges: list[tuple[int, int]], initial: Positions | None = None,
           iterations: int = 220, seed: int = 7) -> Positions:
    n = len(nodes)
    if n == 0:
        return {}
    rnd = random.Random(seed)
    index = {nid: i for i, nid in enumerate(nodes)}
    initial = initial or {}
    spread = math.sqrt(n) * 1.8 + 1.5
    px = [0.0] * n
    py = [0.0] * n
    adjacency: list[list[int]] = [[] for _ in range(n)]
    pairs = [(index[a], index[b]) for a, b in edges if a in index and b in index and a != b]
    for a, b in pairs:
        adjacency[a].append(b)
        adjacency[b].append(a)
    for nid, i in index.items():
        if nid in initial:
            px[i], py[i] = initial[nid]
        else:
            px[i] = rnd.uniform(-spread, spread)
            py[i] = rnd.uniform(-spread, spread)
    # place brand-new nodes next to an already-positioned neighbour so they do not fly in from afar
    for nid, i in index.items():
        if nid not in initial:
            for j in adjacency[i]:
                if nodes[j] in initial:
                    px[i] = px[j] + rnd.uniform(-0.6, 0.6)
                    py[i] = py[j] + rnd.uniform(-0.6, 0.6)
                    break

    k = 1.5
    cutoff = 3.2 * k
    temp = 0.12 * spread if initial else 0.45 * spread
    cooling = temp / (iterations + 1)
    for _ in range(iterations):
        grid: dict[tuple[int, int], list[int]] = {}
        for i in range(n):
            grid.setdefault((int(px[i] // cutoff), int(py[i] // cutoff)), []).append(i)
        dx = [0.0] * n
        dy = [0.0] * n
        for i in range(n):
            cx, cy = int(px[i] // cutoff), int(py[i] // cutoff)
            for gx in (cx - 1, cx, cx + 1):
                for gy in (cy - 1, cy, cy + 1):
                    for j in grid.get((gx, gy), ()):
                        if j == i:
                            continue
                        ddx, ddy = px[i] - px[j], py[i] - py[j]
                        d2 = ddx * ddx + ddy * ddy
                        if d2 < 1e-9:
                            ddx, ddy, d2 = rnd.uniform(-0.01, 0.01), rnd.uniform(-0.01, 0.01), 1e-4
                        if d2 > cutoff * cutoff:
                            continue
                        f = k * k / d2  # repulsion magnitude / distance
                        dx[i] += ddx * f
                        dy[i] += ddy * f
        for a, b in pairs:
            ddx, ddy = px[a] - px[b], py[a] - py[b]
            d = math.hypot(ddx, ddy) or 1e-6
            f = d / k  # attraction magnitude / distance
            dx[a] -= ddx * f
            dy[a] -= ddy * f
            dx[b] += ddx * f
            dy[b] += ddy * f
        for i in range(n):
            dx[i] -= px[i] * 0.12  # gentle gravity keeps disconnected components together
            dy[i] -= py[i] * 0.12
            d = math.hypot(dx[i], dy[i])
            if d > 1e-9:
                step = min(d, temp)
                px[i] += dx[i] / d * step
                py[i] += dy[i] / d * step
        temp = max(temp - cooling, 0.005)
    return {nodes[i]: (px[i], py[i]) for i in range(n)}
