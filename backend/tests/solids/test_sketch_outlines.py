import math

import pytest

from tests.solids import kit
from tests.support.engine import Refused

STAIR = [(0, 0), (10, 0), (10, 10), (20, 10), (20, 20), (30, 20), (30, 30), (40, 30), (40, 60), (0, 60)]


def draw(doc, pts):
    doc.type("PARTSKETCH", "XY")
    doc.type("PLINE", *["%.15g,%.15g" % p for p in pts], "C")
    return doc.handles()[-1]


def turned(pts, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(5 + c * x - s * y, 7 + s * x + c * y) for x, y in pts]


def outline(doc, h):
    return [v["p"][:2] for v in next(e for e in doc.entities() if e["handle"] == h)["vertices"]]


def lengths(pts):
    return [math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def size(doc, h, k, value=None):
    return doc.post("/constraints", {"kind": "distance", "refs": [[h, "s%d" % k]], "value": value})["label"]


def put(doc, name, value):
    return doc.put("/parameters/%s" % name, {"expr": str(value)})


@pytest.mark.parametrize("deg", [0, 30, 180])
@pytest.mark.parametrize("side,value", [(0, 25), (1, 25), (2, 30), (3, 4), (4, 25), (6, 45)])
def test_one_size_in_a_stepped_outline_leaves_the_other_steps_alone(doc, deg, side, value):
    h = draw(doc, turned(STAIR, deg))
    before = lengths(outline(doc, h))
    size(doc, h, side, value)
    after = lengths(outline(doc, h))
    assert after[side] == pytest.approx(value, abs=1e-7)
    changed = [k for k, (a, b) in enumerate(zip(before, after)) if abs(a - b) > 1e-6]
    assert len(changed) == 2 and side in changed and min(after) > 3.9
    assert after[8 if side % 2 == 0 else 9] == pytest.approx((40 if side % 2 == 0 else 60) + value - 10, abs=1e-6)


@pytest.mark.parametrize("order", [range(7), range(6, -1, -1), (3, 0, 6, 1, 5, 2, 4)])
def test_every_step_can_be_sized_and_changed_again_in_any_order(doc, order):
    h = draw(doc, STAIR)
    names = {k: size(doc, h, k, 15) for k in order}
    pts = outline(doc, h)
    assert lengths(pts)[:7] == pytest.approx([15] * 7, abs=1e-7) and lengths(pts)[8] == pytest.approx(60, abs=1e-6)
    for k in order:
        put(doc, names[k], 5 + 2 * k)
    got = lengths(outline(doc, h))
    assert got[:7] == pytest.approx([5 + 2 * k for k in range(7)], abs=1e-7) and got[8] == pytest.approx(5 + 9 + 13 + 17, abs=1e-6)


def test_one_parameter_that_sets_all_steps_moves_them_together(doc):
    h = draw(doc, STAIR)
    doc.post("/parameters", {"name": "step", "expr": "10"})
    for k in range(6):
        put(doc, size(doc, h, k), "step")
    for v in (25, 3, 60, 10):
        put(doc, "step", v)
        got = lengths(outline(doc, h))
        assert got[:6] == pytest.approx([v] * 6, abs=1e-7) and got[6] == pytest.approx(10, abs=1e-6)


def test_an_l_with_round_corners_and_the_size_over_all(doc):
    h = draw(doc, [(0, 0), (60, 0), (60, 20), (20, 20), (20, 50), (0, 50)])
    doc.type("FILLET", "R", "3", "P")
    doc.pick(handle=h, point=[30, 0])
    pts = outline(doc, h)
    span = [max(p[k] for p in pts) - min(p[k] for p in pts) for k in (0, 1)]
    assert span == pytest.approx([60, 50])
    left = pts.index(min(pts, key=lambda p: (round(p[0], 6), p[1])))
    right = pts.index(max(pts, key=lambda p: (round(p[0], 6), -p[1])))
    sides = lengths(pts)
    n = len(pts)

    def upright(i):
        return i if abs(pts[i][0] - pts[(i + 1) % n][0]) < 1e-6 else i - 1

    refs = [[h, "s%d" % (upright(left) % n)], [h, "v%d" % right]]
    doc.post("/constraints", {"kind": "distance", "refs": refs, "value": 90})
    pts = outline(doc, h)
    assert max(p[0] for p in pts) - min(p[0] for p in pts) == pytest.approx(90, abs=1e-6)
    longer = [round(b - a, 5) for a, b in zip(sides, lengths(pts)) if abs(b - a) > 1e-5]
    assert longer == [30, 30]


@pytest.mark.parametrize("n", [3, 5, 6])
def test_a_polygon_with_round_corners_stays_regular_at_the_next_size(doc, n):
    doc.type("PARTSKETCH", "XY")
    doc.type("POLYGON", str(n), "0,0", "I", "20")
    h = doc.handles()[-1]
    side = 40 * math.sin(math.pi / n)
    name = next(iter(r["name"] for r in doc.get("/parameters")["dimensional"]))
    p, q, r = outline(doc, h)[:3]
    doc.type("FILLET", "R", "2")
    doc.pick(handle=h, point=[(p[k] + 2 * q[k]) / 3 for k in (0, 1)])
    doc.pick(handle=h, point=[(r[k] + 2 * q[k]) / 3 for k in (0, 1)])
    assert len(outline(doc, h)) == n + 1
    put(doc, name, 30)
    pts = outline(doc, h)
    grown = side * 1.5
    corner = 2 / math.tan(math.pi * (n - 2) / n / 2)
    got = sorted(lengths(pts))
    assert got[-(n - 2):] == pytest.approx([grown] * (n - 2), abs=1e-6)
    assert sum(1 for v in got if abs(v - (grown - corner)) < 1e-6) == 2
    assert not doc.get("/constraintstatus", sketch="Sketch1")["redundant"]


@pytest.mark.parametrize("r", [1.5, 4, 40])
def test_sketch_dimension_takes_small_circles_and_short_sides(doc, r):
    doc.type("PARTSKETCH", "XY")
    doc.type("CIRCLE")
    doc.point(0, 0)
    doc.point(r, 0)
    doc.type("PLINE", "100,0", "%g,0" % (100 + r), "%g,%g" % (100 + r, 2 * r), "100,%g" % (2 * r), "C")
    c, box = doc.handles()
    doc.type("ZOOM", "C", "50,0", "297")
    doc.type("SKETCHDIM")
    doc.pick(handle=c, point=[0, r])
    doc.enter()
    doc.type("5")
    assert doc.entities("circle")[0]["radius"] == pytest.approx(2.5)
    doc.type("SKETCHDIM")
    doc.pick(handle=box, point=[100 + r / 2, 0])
    doc.enter()
    doc.type("7")
    got = sorted(lengths(outline(doc, box)))
    assert sum(1 for v in got if abs(v - 7) < 1e-7) == 2 and sum(1 for v in got if abs(v - 2 * r) < 1e-6) == 2


def test_a_size_that_cannot_be_met_is_still_refused_and_nothing_moves(doc):
    h = draw(doc, STAIR)
    for k in (0, 2, 4, 6):
        size(doc, h, k)
    was = outline(doc, h)
    with pytest.raises(Refused):
        doc.post("/constraints", {"kind": "distance", "refs": [[h, "s8"]], "value": 55})
    assert outline(doc, h) == was


def round_off(doc, h, picked, r):
    pts = outline(doc, h)
    for k in picked:
        a, b, c = pts[k - 1], pts[k], pts[(k + 1) % len(pts)]
        doc.type("FILLET", "R", str(r))
        doc.pick(handle=h, point=[(a[i] + 3 * b[i]) / 4 for i in (0, 1)])
        doc.pick(handle=h, point=[(c[i] + 3 * b[i]) / 4 for i in (0, 1)])


@pytest.mark.kernel
def test_a_hexagon_rounded_at_three_corners_grows_evenly_and_extrudes_to_the_exact_volume(doc):
    kit.metric(doc)
    doc.type("PARTSKETCH", "XY")
    doc.type("POLYGON", "6", "0,0", "I", "20")
    h = doc.handles()[-1]
    round_off(doc, h, (0, 2, 3), 2)
    put(doc, doc.get("/parameters")["dimensional"][0]["name"], 30)
    lost = 3 * (4 / math.sqrt(3) - 4 * math.pi / 6)
    doc.type("PARTSKETCHDONE")
    fid = kit.extrude(doc, "Sketch1", 10)
    assert kit.status(doc, fid) == "ok" and kit.volume(doc) == pytest.approx(10 * (1.5 * math.sqrt(3) * 900 - lost), rel=1e-6)
