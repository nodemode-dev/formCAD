import math

import numpy as np
import pytest
from scipy.optimize import nnls
from scipy.spatial import ConvexHull

from app.bim.bodies import Body, holds, nearest, nearest_many, overlap, triangles

BOX = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))
FAR = np.array([512_345_000.0, 5_731_234_000.0, 84_000.0])


def box(at, size, name="box", turn=None):
    v = np.array([[dx * size[0], dy * size[1], dz * size[2]] for dz in (0, 1) for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))], float)
    return Body(name, (v if turn is None else v @ turn.T) + at, BOX)


def pipe(a, b, r, n=48, name="pipe"):
    a, b = np.array(a, float), np.array(b, float)
    u = (b - a) / np.linalg.norm(b - a)
    x = np.cross(u, [0.0, 0.0, 1.0] if abs(u[2]) < 0.9 else [1.0, 0.0, 0.0])
    x /= np.linalg.norm(x)
    y = np.cross(u, x)
    ring = [r * (math.cos(k * math.tau / n) * x + math.sin(k * math.tau / n) * y) for k in range(n)]
    v = [a + p for p in ring] + [b + p for p in ring] + [a, b]
    t = []
    for k in range(n):
        m = (k + 1) % n
        t += [(k, m, n + m), (k, n + m, n + k), (2 * n, m, k), (2 * n + 1, n + k, n + m)]
    return Body(name, v, t)


def turned(rng):
    q, _ = np.linalg.qr(rng.normal(size=(3, 3)))
    return q * np.sign(np.linalg.det(q))


def rock(rng, at, size, n=14, name="rock"):
    p = rng.normal(size=(n, 3)) * size + at
    hull = ConvexHull(p)
    t = [s if np.dot(np.cross(p[s[1]] - p[s[0]], p[s[2]] - p[s[0]]), e[:3]) > 0 else s[::-1] for s, e in zip(hull.simplices, hull.equations)]
    return Body(name, p, t)


def by_least_squares(P, Q):
    """The distance of two triangles as a least squares problem with weights that are never negative: no edges, faces or cases."""
    size = max(np.ptp(np.vstack([P, Q]), axis=0).max(), 1.0)
    M = np.vstack([np.hstack([P.T, -Q.T]) / size, 1e4 * np.array([[1, 1, 1, 0, 0, 0], [0, 0, 0, 1, 1, 1]])])
    w = nnls(M, np.array([0, 0, 0, 1e4, 1e4]))[0]
    a, b = w[:3] / w[:3].sum(), w[3:] / w[3:].sum()
    return float(np.linalg.norm(a @ P - b @ Q))


def test_two_triangles_agree_with_a_calculation_that_knows_no_edges_or_faces():
    rng = np.random.default_rng(1)
    P, Q = rng.normal(size=(600, 3, 3)) * 1000.0, rng.normal(size=(600, 3, 3)) * 1000.0
    Q += rng.normal(size=(600, 1, 3)) * rng.choice([0.0, 800.0, 3000.0], size=(600, 1, 1))
    P[:100, :, 2] *= 1e-3
    Q[100:200] = P[100:200] + rng.normal(size=(100, 1, 3)) * 300.0
    d, a, b = triangles(P, Q)
    assert d == pytest.approx([by_least_squares(p, q) for p, q in zip(P, Q)], abs=0.02)
    assert np.linalg.norm(a - b, axis=1) == pytest.approx(d, abs=1e-6)
    assert 60 < (d == 0.0).sum() < 540


def test_random_bodies_agree_with_every_triangle_against_every_other():
    rng = np.random.default_rng(2)
    pairs = []
    for _ in range(40):
        way = rng.normal(size=3)
        pairs.append((rock(rng, np.zeros(3), rng.uniform(100, 900, 3)), rock(rng, way / np.linalg.norm(way) * rng.uniform(200, 4000), rng.uniform(100, 900, 3))))
    got = nearest_many(pairs, 1e9)
    for (a, b), (d, x, y) in zip(pairs, got):
        want = min(by_least_squares(p, q) for p in a.tri for q in b.tri if np.linalg.norm(p.mean(axis=0) - q.mean(axis=0)) < d + 4000.0)
        assert d == pytest.approx(want, abs=0.05)
        assert np.linalg.norm(x - y) == pytest.approx(d, abs=1e-6)
        assert nearest(a, b)[0] == pytest.approx(d, abs=1e-6)
    assert sum(d == 0.0 for d, _x, _y in got) > 3


@pytest.mark.parametrize("at", [np.zeros(3), FAR])
def test_beams_across_a_long_wall_have_the_gap_between_the_faces(at):
    wall = box(at, (10000, 200, 3000))
    for x, gap in ((1000, 0.0), (3000, 0.4), (5000, 30.0), (7000, 1000.0)):
        beam = box(at + (x, 200 + gap, 2000), (200, 2000, 300))
        d, a, b = nearest(wall, beam)
        assert d == pytest.approx(gap, abs=1e-5)
        assert a[1] - at[1] == pytest.approx(200.0, abs=1e-5) and b[1] - at[1] == pytest.approx(200.0 + gap, abs=1e-5)
        assert x - 1e-5 <= a[0] - at[0] <= x + 200 + 1e-5


def test_slabs_columns_corners_and_turned_boxes_have_exact_gaps():
    slab = box((0, 0, -200), (8000, 8000, 200))
    assert nearest(slab, box((4000, 4000, 0), (300, 300, 3000)))[0] == 0.0
    assert nearest(slab, box((4000, 4000, 12.5), (300, 300, 3000)))[0] == pytest.approx(12.5)
    assert nearest(slab, box((8030, 8040, 0), (300, 300, 3000)))[0] == pytest.approx(50.0)
    assert nearest(slab, box((8010, 8020, 20), (300, 300, 3000)))[0] == pytest.approx(30.0)
    c, s = math.cos(math.pi / 4), math.sin(math.pi / 4)
    turn = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
    assert nearest(box((0, 0, 0), (100, 100, 100)), box((300, 50 - 100 * s, 0), (100, 100, 100), turn=turn))[0] == pytest.approx(200 - 100 * c)


def test_crossing_and_parallel_pipes_have_the_distance_of_their_axes_less_the_radii():
    n = 96
    sag = 60 * (1 - math.cos(math.pi / n)) + 40 * (1 - math.cos(math.pi / n))
    low = pipe((0, 0, 0), (4000, 0, 0), 60, n)
    for over in (pipe((2000, -2000, 250), (2000, 2000, 250), 40, n), pipe((500, 0, 250), (3500, 0, 250), 40, n), pipe((1000, -900, 250), (3000, 900, 250), 40, n)):
        assert 150.0 - 1e-6 <= nearest(low, over)[0] <= 150.0 + sag + 1e-6
    assert nearest(low, pipe((4200, 0, 0), (6000, 0, 0), 60, n))[0] == pytest.approx(200.0)


def test_a_body_inside_another_is_found_though_no_surface_meets():
    tank, pump = box((0, 0, 0), (3000, 3000, 3000)), box((1400, 1400, 1400), (200, 300, 400))
    assert nearest(tank, pump)[0] == pytest.approx(1200.0)
    assert holds(tank, pump.loose) and not holds(pump, tank.loose)
    assert overlap(tank, pump, 2.0)[0] == pytest.approx(200.0)
    assert not holds(tank, box((3100, 0, 0), (100, 100, 100)).loose)
    lid = Body("open", tank.v, BOX[:-2])
    assert not lid.shut and not holds(lid, pump.loose)


@pytest.mark.parametrize("at", [np.zeros(3), FAR])
def test_overlap_is_the_smallest_width_of_the_shared_space(at):
    wall = box(at, (10000, 200, 3000))
    assert overlap(wall, box(at + (1000, -1000, 2000), (200, 2000, 300)), 2.0)[0] == pytest.approx(200.0, abs=1e-3)
    assert overlap(wall, box(at + (1000, 150, 2000), (200, 2000, 300)), 2.0)[0] == pytest.approx(50.0, abs=1e-3)
    assert overlap(wall, box(at, (10000, 200, 3000)), 2.0)[0] == pytest.approx(200.0, abs=1e-3)
    assert overlap(wall, box(at + (1000, 199, 2000), (200, 2000, 300)), 2.0) is None
    assert overlap(wall, box(at + (1000, 199, 2000), (200, 2000, 300)), 0.5)[0] == pytest.approx(1.0, abs=1e-3)
    assert overlap(wall, box(at + (1000, 200, 2000), (200, 2000, 300)), 0.0) is None
    deep, mid = overlap(wall, pipe(at + (4000, -500, 1500), at + (4000, 700, 1500), 55, 96), 2.0)
    assert deep == pytest.approx(110.0, abs=0.15)
    assert mid - at == pytest.approx([4000, 100, 1500], abs=0.1)


def test_bodies_that_do_not_close_still_clash_where_they_cross():
    wall = box((0, 0, 0), (10000, 200, 3000))
    tube = pipe((4000, -500, 1500), (4000, 700, 1500), 55, 24)
    skin = Body("skin", tube.v, tube.t[[i for i in range(len(tube.t)) if i % 4 < 2]])
    assert not skin.shut
    assert overlap(wall, skin, 2.0)[0] == pytest.approx(110.0, abs=1.5)
    sheet = Body("sheet", [[-500, 100, 1000], [2000, 100, 1000], [2000, 900, 1000], [-500, 900, 1000]], [[0, 1, 2], [0, 2, 3]])
    assert overlap(wall, sheet, 2.0)[0] >= 100.0
    assert overlap(box((0, 0, 1000), (10000, 200, 3000)), sheet, 2.0) is None


def test_large_bodies_are_searched_by_groups_with_the_same_result():
    a, b = pipe((0, 0, 0), (0, 0, 3000), 500, 1500), pipe((1730, 0, 200), (1730, 0, 2500), 700, 1500)
    assert nearest(a, b)[0] == pytest.approx(530.0, abs=0.01)
    assert nearest(a, b, 529.0) is None
    assert nearest_many([(a, b)], 600.0)[0][0] == pytest.approx(530.0, abs=0.01)
