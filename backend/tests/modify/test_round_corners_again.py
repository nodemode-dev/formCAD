"""FILLET with Polyline gives corners that are round already the new radius."""
import math

import pytest



def area_of(e):
    v = e["vertices"]
    s = 0.0
    for i, a in enumerate(v):
        p, q, b = a["p"], v[(i + 1) % len(v)]["p"], a.get("bulge") or 0.0
        s += (p[0] * q[1] - q[0] * p[1]) / 2.0
        if b:
            c, t = math.dist(p[:2], q[:2]), 4 * math.atan(b)
            r = c / (2 * math.sin(abs(t) / 2))
            s += math.copysign(r * r / 2 * (abs(t) - math.sin(abs(t))), b)
    return abs(s)


def shape(doc, h):
    return next(e for e in doc.entities() if e["handle"] == h)


def pline(doc, pts, closed=True):
    return doc.command("pline", vertices=pts, closed=closed)["result"]["handle"]


def fillet(doc, h, r):
    out = doc.command("fillet", polyline=True, handle=h, radius=r)
    assert not out["error"], out
    return out["result"]["count"]


CUT = 4 - math.pi


@pytest.mark.parametrize("pts", [[[0, 0], [100, 0], [100, 60], [0, 60]], [[0, 60], [100, 60], [100, 0], [0, 0]]])
def test_round_corners_take_another_radius_and_none(doc, pts):
    h = pline(doc, pts)
    for r in (5, 10, 3, 28):
        assert fillet(doc, h, r) == 4
        e = shape(doc, h)
        assert area_of(e) == pytest.approx(6000 - CUT * r * r, abs=1e-6)
    assert fillet(doc, h, 0) == 4
    assert area_of(shape(doc, h)) == pytest.approx(6000) and len(shape(doc, h)["vertices"]) == 4


def test_a_corner_with_too_little_room_keeps_its_old_radius(doc):
    h = pline(doc, [[0, 0], [100, 0], [100, 60], [0, 60]])
    fillet(doc, h, 5)
    assert fillet(doc, h, 40) == 2
    assert area_of(shape(doc, h)) == pytest.approx(6000 - (CUT / 4) * (2 * 1600 + 2 * 25), abs=1e-6)


def test_an_open_polyline_and_a_bow_that_is_no_corner(doc):
    h = pline(doc, [[0, 0], [100, 0], [100, 60]], False)
    fillet(doc, h, 5)
    assert fillet(doc, h, 12) == 1 and len(shape(doc, h)["vertices"]) == 4
    bow = doc.command("pline", vertices=[{"point": [0, 0]}, {"point": [50, 0], "bulge": 1.0}, {"point": [50, 20]}, {"point": [0, 20]}], closed=False)["result"]["handle"]
    before = shape(doc, bow)["vertices"]
    assert fillet(doc, bow, 3) == 0 and shape(doc, bow)["vertices"] == before


def test_a_chamfer_leaves_round_corners_alone(doc):
    h = pline(doc, [[0, 0], [100, 0], [100, 60], [0, 60]])
    fillet(doc, h, 5)
    before = shape(doc, h)["vertices"]
    doc.command("chamfer", polyline=True, handle=h, d1=2, d2=2)
    assert shape(doc, h)["vertices"] == before
