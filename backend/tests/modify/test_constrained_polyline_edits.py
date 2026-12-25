import math

import pytest

from tests.solids.test_sketch_keeps_shape import area, corners, ent, put, relations, round_side, segments, size, smooth

ROUND = 100 - 25 * math.pi


def plate(doc, sketch=False):
    """A 120 x 80 rectangle at 50,40 held level by relations given by hand, or drawn in a sketch."""
    if sketch:
        doc.type("PARTSKETCH", "XY")
    doc.type("RECTANG", "50,40", "170,120")
    h = doc.handles()[-1]
    if not sketch:
        for k in range(4):
            doc.post("/constraints", {"kind": "vertical" if k % 2 else "horizontal", "refs": [[h, "s%d" % k]]})
    return h


def true_area(e):
    segs = segments(e)
    got = area([s[0] for s in segs])
    for a, b, k in segs:
        if k:
            r = round_side(a, b, k)[1]
            sweep = 4 * math.atan(k)
            got += r * r * (sweep - math.sin(sweep)) / 2
    return abs(got)


def held(doc):
    """Every level, upright and joining relation is met by the drawing as it is, and none has lost its object."""
    by = {e["handle"]: e for e in doc.entities()}
    for c in relations(doc):
        assert not c.get("dangling")
        if c["kind"] in ("horizontal", "vertical"):
            k = 1 if c["kind"] == "horizontal" else 0
            pts = []
            for h, part in c["refs"]:
                e = by[h]
                if part[0] == "s" and part[1:].isdigit():
                    vs = e["vertices"]
                    assert vs[int(part[1:])]["bulge"] == 0
                    pts += [vs[int(part[1:])]["p"], vs[(int(part[1:]) + 1) % len(vs)]["p"]]
                elif part[0] == "v":
                    pts.append(e["vertices"][int(part[1:])]["p"])
                else:
                    pts += [e["start"], e["end"]]
            assert abs(pts[0][k] - pts[-1][k]) <= 1e-7
    assert doc.get("/constraintstatus")["status"] != "over"


def near(c, to):
    return [(c[k] * 3 + to[k]) / 4 for k in (0, 1)]


def corner(doc, kind, h, at, a, b, **what):
    out = doc.command(kind, first={"handle": h, "point": near(at, a)}, second={"handle": h, "point": near(at, b)}, **what)
    assert not out["error"], out["error"]
    return out


def grip(doc, h, name, to, option):
    return doc.post("/grip", {"handle": h, "grip": name, "to": to, "option": option})


@pytest.mark.parametrize("sketch", [False, True])
def test_rounding_and_cutting_corners_changes_only_the_corners(doc, sketch):
    h = plate(doc, sketch)
    corner(doc, "fillet", h, [170, 120], [170, 40], [50, 120], radius=10)
    assert true_area(ent(doc, h)) == pytest.approx(9600 - ROUND, abs=1e-6)
    held(doc)
    wide = size(doc, (h, "s0"))
    for w in (140, 100, 120):
        put(doc, wide, w)
        e = ent(doc, h)
        assert smooth(e) and true_area(e) == pytest.approx(w * 80 - ROUND, abs=1e-2 if not sketch else 1e-6)
        assert [round_side(*s)[1] for s in segments(e) if s[2]] == [pytest.approx(10, abs=1e-4)]
        held(doc)
    left = min(p[0] for p in corners(doc, h))
    corner(doc, "chamfer", h, [left, 40], [left, 120], [170, 40], d1=6, d2=8)
    assert true_area(ent(doc, h)) == pytest.approx(9600 - ROUND - 24, abs=1e-2)
    held(doc)
    before = ent(doc, h)["vertices"], relations(doc)
    doc.undo()
    held(doc)
    doc.redo()
    assert (ent(doc, h)["vertices"], relations(doc)) == before


@pytest.mark.parametrize("sketch", [False, True])
def test_rounding_the_whole_polyline_keeps_all_four_sides(doc, sketch):
    h = plate(doc, sketch)
    out = doc.command("fillet", polyline=True, handle=h, radius=10)
    assert not out["error"]
    e = ent(doc, h)
    assert len(e["vertices"]) == 8 and smooth(e) and true_area(e) == pytest.approx(9600 - 4 * ROUND, abs=1e-6)
    held(doc)
    assert sum(c["kind"] in ("horizontal", "vertical") for c in relations(doc)) == 4
    flat = next("s%d" % i for i, s in enumerate(segments(e)) if not s[2] and abs(s[0][1] - s[1][1]) < 1e-9)
    put(doc, size(doc, (h, flat)), 120)
    e = ent(doc, h)
    assert smooth(e) and true_area(e) == pytest.approx(140 * 80 - 4 * ROUND, abs=1e-2)
    held(doc)


@pytest.mark.parametrize("sketch", [False, True])
def test_a_corner_put_in_or_taken_out_moves_nothing_else(doc, sketch):
    h = plate(doc, sketch)
    grip(doc, h, "m1", [170, 90], "add_vertex")
    assert corners(doc, h) == [[50, 40], [170, 40], [170, 90], [170, 120], [50, 120]]
    held(doc)
    assert sum(c["kind"] == "vertical" for c in relations(doc)) == 3
    grip(doc, h, "m0", [100, 20], "add_vertex")
    assert true_area(ent(doc, h)) == pytest.approx(9600 + 120 * 20 / 2, abs=1e-6)
    held(doc)
    grip(doc, h, "v1", [100, 20], "remove_vertex")
    assert true_area(ent(doc, h)) == pytest.approx(9600, abs=1e-6)
    held(doc)
    doc.undo()
    assert len(corners(doc, h)) == 6
    held(doc)


@pytest.mark.parametrize("sketch", [False, True])
def test_turned_round_exploded_and_joined_again_the_plate_keeps_its_sides(doc, sketch):
    h = plate(doc, sketch)
    wide = size(doc, (h, "s0"))
    out = doc.command("reverse", handles=[h])
    assert not out["error"]
    assert true_area(ent(doc, h)) == pytest.approx(9600, abs=1e-9)
    held(doc)
    assert sum(c["kind"] in ("horizontal", "vertical") for c in relations(doc)) == 4
    put(doc, wide, 130)
    assert true_area(ent(doc, h)) == pytest.approx(130 * 80, abs=1e-6)
    doc.command("explode", handles=[h])
    lines = [e for e in doc.entities("line")]
    assert len(lines) == 4
    held(doc)
    assert sum(c["kind"] in ("horizontal", "vertical") for c in relations(doc)) == 4
    out = doc.command("join", handles=[e["handle"] for e in lines])
    assert not out["error"], out["error"]
    [e] = doc.entities("lwpolyline")
    assert true_area(e) == pytest.approx(130 * 80, abs=1e-6)
    held(doc)
    put(doc, wide, 110)
    assert true_area(doc.entities("lwpolyline")[0]) == pytest.approx(110 * 80, abs=1e-6)


@pytest.mark.parametrize("sketch", [False, True])
def test_trimmed_broken_and_offset_plates_stay_where_they_are(doc, sketch):
    h = plate(doc, sketch)
    doc.type("LINE", "100,0", "100,60", "")
    doc.type("LINE", "140,0", "140,60", "")
    a, b = doc.handles()[-2:]
    out = doc.command("trim", edges=[a, b], handle=h, pick=[120, 40])
    assert not out["error"], out["error"]
    got = [e for e in doc.entities("lwpolyline")]
    pts = sorted([round(c, 6) for c in v["p"]] for e in got for v in e["vertices"])
    assert pts == [[50, 40], [50, 120], [100, 40], [140, 40], [170, 40], [170, 120]]
    held(doc)
    assert sum(c["kind"] == "horizontal" for c in relations(doc)) == 3
    doc.undo()
    out = doc.command("offset", distance=5, handle=h, side=[0, 0])
    made = [e for e in doc.entities("lwpolyline") if e["handle"] != h]
    assert true_area(made[0]) == pytest.approx(130 * 90, abs=1e-6)
    assert true_area(ent(doc, h)) == pytest.approx(9600, abs=1e-6)
    out = doc.command("break", handle=h, p1=[100, 120], p2=[80, 120])
    assert not out["error"], out["error"]
    pts = [v["p"] for e in doc.entities("lwpolyline") if e["handle"] != made[0]["handle"] for v in e["vertices"]]
    assert {(round(x, 6), round(y, 6)) for x, y in pts} == {(50, 40), (50, 120), (80, 120), (100, 120), (170, 120), (170, 40)}
    held(doc)


def test_an_open_chain_can_be_extended_and_keeps_its_sides(doc):
    doc.type("PLINE", "50,40", "150,40", "150,100", "")
    h = doc.handles()[-1]
    doc.post("/constraints", {"kind": "horizontal", "refs": [[h, "s0"]]})
    doc.post("/constraints", {"kind": "vertical", "refs": [[h, "s1"]]})
    doc.type("LINE", "100,140", "200,140", "")
    out = doc.command("extend", edges=[doc.handles()[-1]], handle=h, pick=[150, 95])
    assert not out["error"], out["error"]
    assert corners(doc, h) == [[50, 40], [150, 40], [150, 140]]
    held(doc)


def test_lines_rounded_outside_a_sketch_stay_joined_and_tangent(doc):
    doc.type("LINE", "50,40", "150,40", "150,100", "")
    a, b = doc.handles()
    for kind, refs in (("horizontal", [[a, "whole"]]), ("vertical", [[b, "whole"]]), ("coincident", [[a, "end"], [b, "start"]])):
        doc.post("/constraints", {"kind": kind, "refs": refs})
    out = doc.command("fillet", first={"handle": a, "point": [130, 40]}, second={"handle": b, "point": [150, 60]}, radius=10)
    arc = out["result"]["created"][0]
    wide = size(doc, (a, "start"), (b, "end"), kind="hdistance")
    for w in (140, 90):
        put(doc, wide, w)
        la, lb, r = ent(doc, a), ent(doc, b), ent(doc, arc)
        assert r["radius"] == pytest.approx(10, abs=1e-4)
        assert r["center"][:2] == pytest.approx([la["end"][0], la["end"][1] + r["radius"]], abs=1e-6)
        assert lb["start"][:2] == pytest.approx([r["center"][0] + r["radius"], r["center"][1]], abs=1e-6)
