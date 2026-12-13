import math

from cortex.core.graph_layout import layout


def _dist(p, a, b):
    return math.hypot(p[a][0] - p[b][0], p[a][1] - p[b][1])


def test_empty_and_single():
    assert layout([], []) == {}
    assert list(layout([1], [])) == [1]


def test_returns_every_node_and_is_deterministic():
    nodes = list(range(30))
    edges = [(i, (i * 7 + 3) % 30) for i in range(30)]
    a = layout(nodes, edges)
    assert set(a) == set(nodes)
    assert a == layout(nodes, edges)
    assert all(math.isfinite(x) and math.isfinite(y) for x, y in a.values())


def test_clusters_separate():
    c1, c2 = [0, 1, 2, 3, 4], [5, 6, 7, 8, 9]
    edges = [(a, b) for g in (c1, c2) for a in g for b in g if a < b] + [(4, 5)]
    p = layout(c1 + c2, edges)
    intra = [_dist(p, a, b) for g in (c1, c2) for a in g for b in g if a < b]
    inter = [_dist(p, a, b) for a in c1 for b in c2]
    assert sum(intra) / len(intra) < sum(inter) / len(inter)


def test_incremental_layout_keeps_existing_positions_close():
    nodes = list(range(12))
    edges = [(i, i + 1) for i in range(11)]
    base = layout(nodes, edges)
    grown = layout(nodes + [12], edges + [(11, 12)], initial=base)
    moved = max(_dist({**base, 99: (0, 0)}, n, 99) * 0 + math.hypot(base[n][0] - grown[n][0], base[n][1] - grown[n][1])
                for n in nodes)
    assert moved < 6.0


def test_handles_overlapping_start_and_big_graph_quickly():
    p = layout([1, 2, 3], [(1, 2)], initial={1: (0, 0), 2: (0, 0), 3: (0, 0)})
    assert len({v for v in p.values()}) == 3
    import time
    t0 = time.perf_counter()
    layout(list(range(500)), [(i, (i * 13 + 5) % 500) for i in range(500)], iterations=120)
    assert time.perf_counter() - t0 < 20
