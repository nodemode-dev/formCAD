import copy
import math
import random

import pytest

from tests.support.engine import Refused

ANGLE = 1e-6


def start(doc, plane="XY"):
    doc.type("PARTSKETCH", plane)


def ent(doc, h):
    return next(e for e in doc.entities() if e["handle"] == h)


def corners(doc, h):
    return [v["p"][:2] for v in ent(doc, h)["vertices"]]


def drag(doc, h, grip, to):
    return doc.post("/grip", {"handle": h, "grip": grip, "to": list(to)})


def relations(doc):
    return doc.get("/constraints")["constraints"]


def kinds(doc):
    out = {}
    for c in relations(doc):
        out[c["kind"]] = out.get(c["kind"], 0) + 1
    return out


def size(doc, *refs, **more):
    return doc.post("/constraints", {"kind": more.pop("kind", "distance"), "refs": [list(r) for r in refs], **more})["label"]


def put(doc, label, value):
    return doc.put("/parameters/%s" % label, {"expr": str(value)})


def state(doc):
    return doc.get("/constraintstatus", sketch="Sketch1")


def area(pts):
    return sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(pts, pts[1:] + pts[:1])) / 2.0


def turns(pts):
    out = []
    n = len(pts)
    for i in range(n):
        u = [pts[i][k] - pts[i - 1][k] for k in (0, 1)]
        v = [pts[(i + 1) % n][k] - pts[i][k] for k in (0, 1)]
        out.append(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]))
    return out


def square(pts):
    return all(abs(abs(t) - math.pi / 2) <= ANGLE for t in turns(pts))


def level(pts):
    return all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) <= 1e-8 for a, b in zip(pts, pts[1:] + pts[:1]))


def segments(e):
    vs = e["vertices"]
    return [(vs[i]["p"][:2], vs[(i + 1) % len(vs)]["p"][:2], vs[i]["bulge"]) for i in range(len(vs))]


def round_side(a, b, bulge):
    chord = math.dist(a, b)
    r = chord * (1 + bulge * bulge) / (4 * abs(bulge))
    u = [(b[0] - a[0]) / chord, (b[1] - a[1]) / chord]
    off = r * (1 - bulge * bulge) / (1 + bulge * bulge) * (1 if bulge > 0 else -1)
    return [(a[0] + b[0]) / 2 - u[1] * off, (a[1] + b[1]) / 2 + u[0] * off], r


def smooth(e):
    segs = segments(e)
    for (a, b, k), (c, d, m) in zip(segs, segs[1:] + segs[:1]):
        if bool(k) == bool(m):
            continue
        line, arc = ((a, b), (c, d, m)) if m else ((c, d), (a, b, k))
        centre, r = round_side(*arc)
        u = [(line[1][i] - line[0][i]) / math.dist(*line) for i in (0, 1)]
        if abs(u[0] * (b[0] - centre[0]) + u[1] * (b[1] - centre[1])) > ANGLE * r:
            return False
    return True


def test_a_rectangle_drawn_in_a_sketch_stays_one_through_drags_and_new_sizes(doc):
    start(doc)
    doc.type("RECTANG", "10,20", "60,50")
    h = doc.handles()[0]
    assert kinds(doc) == {"horizontal": 2, "vertical": 2}
    rng = random.Random(4)
    for k in range(30):
        i = rng.randrange(4)
        to = [rng.uniform(-200, 200), rng.uniform(-200, 200)]
        drag(doc, h, "v%d" % i if k % 3 else "m%d" % i, to)
        pts = corners(doc, h)
        assert square(pts) and level(pts)
        if k % 3:
            assert math.dist(pts[i], to) <= 1e-7
    wide, high = size(doc, (h, "s0")), size(doc, (h, "s1"))
    for _ in range(12):
        w, t = rng.uniform(1, 400), rng.uniform(1, 400)
        put(doc, wide, w)
        put(doc, high, t)
        pts = corners(doc, h)
        assert square(pts) and abs(abs(area(pts)) - w * t) <= 1e-6 * w * t
    before = corners(doc, h)
    drag(doc, h, "v2", [500, 500])
    pts = corners(doc, h)
    assert square(pts) and math.dist(pts[2], [500, 500]) <= 1e-7
    assert abs(math.dist(pts[0], pts[1]) - math.dist(before[0], before[1])) <= 1e-8


def test_a_rectangle_of_four_lines_keeps_its_corners_joined_and_square(doc):
    start(doc)
    doc.type("LINE", "0,0", "40,0", "40,30", "0,30", "C")
    hs = doc.handles()
    assert kinds(doc) == {"horizontal": 2, "vertical": 2, "coincident": 4, "fix": 1}
    rng = random.Random(9)
    for _ in range(12):
        drag(doc, hs[1], "end", [rng.uniform(5, 300), rng.uniform(5, 300)])
        es = [ent(doc, h) for h in hs]
        pts = [e["start"][:2] for e in es]
        assert all(math.dist(e["end"][:2], q) <= 1e-8 for e, q in zip(es, pts[1:] + pts[:1]))
        assert square(pts) and math.dist(pts[0], [0, 0]) <= 1e-9
    size(doc, (hs[0], "whole"), value=100)
    size(doc, (hs[1], "whole"), value=25)
    assert state(doc)["status"] == "fully"
    pts = [ent(doc, h)["start"][:2] for h in hs]
    assert abs(area(pts) - 2500) <= 1e-7


def test_a_turned_rectangle_and_one_drawn_from_its_centre(doc):
    start(doc)
    doc.command("rectang", p1=[30, 5], p2=[60, 60], rotation=25)
    h = doc.handles()[-1]
    assert kinds(doc) == {"perpendicular": 3}
    rng = random.Random(2)
    for k in range(10):
        drag(doc, h, "v%d" % (k % 4), [rng.uniform(-90, 90), rng.uniform(-90, 90)])
        assert square(corners(doc, h))
    doc.type("ERASE", "all", "")
    assert relations(doc) == []
    doc.type("RECTANG", "CE", "0,0", "20,10")
    h = doc.handles()[-1]
    size(doc, (h, "s0"), value=70)
    size(doc, (h, "s1"), value=30)
    assert state(doc)["status"] == "fully"
    pts = corners(doc, h)
    assert square(pts) and max(abs(sum(p[k] for p in pts)) for k in (0, 1)) <= 1e-8
    assert abs(abs(area(pts)) - 2100) <= 1e-7


def test_a_polygon_stays_regular_and_a_slot_and_a_rounded_rectangle_stay_smooth(doc):
    start(doc)
    rng = random.Random(7)
    doc.type("POLYGON", "6", "100,100", "I", "20")
    h = doc.handles()[-1]
    assert kinds(doc)["regular"] == 1
    for k in range(3):
        drag(doc, h, "v%d" % (k % 6), [rng.uniform(20, 180), rng.uniform(20, 180)])
        pts = corners(doc, h)
        sides = [math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1])]
        assert max(sides) - min(sides) <= 1e-7 and all(abs(abs(t) - math.pi / 3) <= ANGLE for t in turns(pts))
    doc.type("ERASE", "all", "")
    doc.type("PLINE", "10,10", "60,10", "A", "60,30", "L", "10,30", "A", "CL")
    h = doc.handles()[-1]
    assert kinds(doc)["tangent"] == 4
    for k in range(10):
        drag(doc, h, "v%d" % (k % 4), [rng.uniform(0, 100), rng.uniform(0, 100)])
        e = ent(doc, h)
        assert smooth(e) and all(abs(abs(v["bulge"]) - (k_ % 2)) <= 1e-6 for k_, v in enumerate(e["vertices"]))
    doc.type("ERASE", "all", "")
    doc.command("rectang", p1=[10, 10], p2=[90, 60], fillet=6)
    h = doc.handles()[-1]
    wide = size(doc, (h, "s7"), (h, "v3"))
    r = size(doc, (h, "s0"), kind="radius")
    assert abs(doc.get("/constraints")["constraints"][-2]["value"] - 80) <= 1e-9
    for k in range(0, 8, 2):
        drag(doc, h, "v%d" % (k % 8), [rng.uniform(0, 120), rng.uniform(0, 120)])
        assert smooth(ent(doc, h))
    put(doc, r, 3)
    put(doc, wide, 200)
    e = ent(doc, h)
    assert smooth(e) and [round(round_side(*s)[1], 7) for s in segments(e) if s[2]] == [3.0] * 4
    xs = [v["p"][0] for v in e["vertices"]]
    assert abs(max(xs) - min(xs) - 200) <= 1e-7


@pytest.mark.parametrize("poly", [True, False])
@pytest.mark.parametrize("kind", ["fillet", "chamfer"])
def test_corners_of_a_sized_rectangle_can_be_rounded_and_cut_and_its_size_edited(doc, kind, poly):
    P = [(0, 0), (100, 0), (100, 60), (0, 60)]
    for count, picked in ((1, (2,)), (2, (0, 2)), (4, (0, 1, 2, 3))):
        start(doc)
        name = "Sketch%d" % len(doc.get("/sketches")["sketches"])
        space = "sketch:" + name
        doc.type(*(("RECTANG", "0,0", "100,60") if poly else ("LINE", "0,0", "100,0", "100,60", "0,60", "C")))
        hs = [e["handle"] for e in doc.entities() if e["owner"] == space]
        side = lambda i: (hs[0], "s%d" % i) if poly else (hs[i], "whole")
        w, t = size(doc, side(0)), size(doc, side(1))
        for c in picked:
            at = lambda q: [(P[c][k] * 3 + q[k]) / 4 for k in (0, 1)]
            what = {"radius": 5} if kind == "fillet" else {"d1": 4, "d2": 6}
            out = doc.command(kind, first={"handle": side(c - 1)[0], "point": at(P[c - 1])}, second={"handle": side(c)[0], "point": at(P[(c + 1) % 4])}, **what)
            assert not out["error"] and not any("Removed" in line or "new value" in line for line in out["output"])
        assert doc.get("/constraintstatus", sketch=name)["status"] == "fully"
        rows = {p["name"]: p["value"] for p in doc.get("/parameters")["parameters"]}
        assert (rows[w], rows[t]) == (100, 60)
        put(doc, w, 130)
        put(doc, t, 44)
        radii = [p["name"] for p in doc.get("/parameters")["parameters"] if p["sketch"] == name and p["type"] == "radius"]
        for r in radii:
            put(doc, r, 8)
        assert doc.get("/constraintstatus", sketch=name)["status"] == "fully"
        es = [e for e in doc.entities() if e["owner"] == space]
        if poly:
            e = es[0]
            segs = segments(e)
            assert len(segs) == 4 + count and smooth(e)
            got = area([s[0] for s in segs]) + sum(r * r * (math.pi / 4 - 0.5) for s in segs if s[2] for _c, r in [round_side(*s)])
        else:
            box = [e for e in es if e["kind"] == "line"][:4]
            xs = [x for e in box for x in (e["start"][0], e["end"][0])]
            ys = [y for e in box for y in (e["start"][1], e["end"][1])]
            assert abs(max(xs) - min(xs) - 130) <= 1e-7 and abs(max(ys) - min(ys) - 44) <= 1e-7
            for a in (e for e in es if e["kind"] == "arc"):
                assert abs(a["radius"] - 8) <= 1e-8 and abs((a["end_angle"] - a["start_angle"]) % math.tau - math.pi / 2) <= ANGLE
                ends = [[a["center"][i] + 8 * f(a[k]) for i, f in ((0, math.cos), (1, math.sin))] for k in ("start_angle", "end_angle")]
                assert all(min(math.dist(p, q[:2]) for e in box for q in (e["start"], e["end"])) <= 1e-7 for p in ends)
            got = None
        if got is not None:
            want = 130 * 44 - count * ((64 - 16 * math.pi) if kind == "fillet" else 12)
            assert abs(got - want) <= 1e-6 * want
        doc.type("PARTSKETCHDONE")


def test_a_fillet_that_cannot_keep_a_relation_says_which(doc):
    doc.command("constraintinfer", value=1)
    doc.type("POLYGON", "6", "100,100", "I", "20")
    h = doc.handles()[0]
    p = corners(doc, h)
    at = lambda q: [(p[1][k] * 3 + q[k]) / 4 for k in (0, 1)]
    out = doc.command("fillet", first={"handle": h, "point": at(p[0])}, second={"handle": h, "point": at(p[2])}, radius=3)
    assert any(line.startswith("Removed, because they no longer hold: regular #") for line in out["output"])


def test_a_size_that_would_turn_the_shape_over_is_refused_and_nothing_moves(doc):
    start(doc)
    doc.command("rectang", p1=[10, 10], p2=[90, 60], fillet=6)
    h = doc.handles()[-1]
    size(doc, (h, "s0"), kind="radius")
    wide = size(doc, (h, "s7"), (h, "v3"))
    before = ent(doc, h)["vertices"]
    with pytest.raises(Refused) as err:
        put(doc, wide, 9)
    assert "not changed" in err.value.body and "message" in err.value.body
    assert ent(doc, h)["vertices"] == before


def test_a_size_too_many_becomes_a_driven_one_that_follows(doc):
    start(doc)
    doc.type("RECTANG", "10,20", "60,50")
    h = doc.handles()[0]
    wide = size(doc, (h, "s0"))
    out = doc.command("sketchdim", refs=[[h, "s2"]])
    assert out["result"]["driving"] is False and wide in out["result"]["driven_because"][0] + "".join(out["result"]["driven_because"])
    assert any("driven dimension" in line for line in out["output"])
    put(doc, wide, 75)
    row = next(p for p in doc.get("/parameters")["parameters"] if p["name"] == out["result"]["label"])
    assert row["value"] == pytest.approx(75, abs=1e-8) and row["driving"] is False
    bad = doc.command("sketchdim", refs=[[h, "s2"]], value=20)
    assert bad["error"].startswith("Refused")


def test_one_dimension_tool_sizes_lines_circles_gaps_and_angles(doc):
    start(doc)
    doc.type("LINE", "10,10", "50,10", "")
    doc.type("LINE", "10,40", "50,40", "")
    doc.type("LINE", "10,60", "40,90", "")
    doc.type("CIRCLE", "100,20", "8")
    a, b, c, o = doc.handles()
    for refs, kind, value in (([[a, "whole"]], "distance", 40), ([[a, "whole"], [b, "whole"]], "distance", 30), ([[a, "whole"], [c, "whole"]], "angle", 45), ([[o, "whole"]], "diameter", 16), ([[o, "whole"], [a, "end"]], "distance", math.hypot(50, 10))):
        out = doc.command("sketchdim", refs=refs)
        assert not out["error"] and out["result"]["kind"] == kind and out["result"]["value"] == pytest.approx(value, abs=1e-5)
    doc.type("SKETCHDIM")
    doc.pick(handle=b, point=[30, 40])
    doc.enter()
    doc.type("65")
    e = ent(doc, b)
    assert math.dist(e["start"], e["end"]) == pytest.approx(65, abs=1e-8)


def test_a_drawing_outside_a_sketch_stays_plain_until_inference_is_turned_on(doc):
    doc.type("RECTANG", "10,20", "60,50")
    h = doc.handles()[0]
    drag(doc, h, "v2", [80, 70])
    assert relations(doc) == [] and corners(doc, h) == [[10, 20], [60, 20], [80, 70], [10, 50]]
    doc.command("constraintinfer", value=1)
    doc.type("RECTANG", "110,20", "160,50")
    h = doc.handles()[-1]
    drag(doc, h, "v2", [180, 70])
    assert square(corners(doc, h))
    assert "fix" not in kinds(doc)


def test_relations_can_be_turned_off_and_left_out_once(doc):
    start(doc)
    doc.command("sketchrelations", action="skip")
    doc.type("RECTANG", "10,20", "60,50")
    assert relations(doc) == []
    doc.type("RECTANG", "110,20", "160,50")
    assert len(relations(doc)) == 4
    doc.command("sketchrelations", action="off")
    doc.type("RECTANG", "210,20", "260,50")
    assert len(relations(doc)) == 4
    doc.command("sketchrelations", action="on")
    doc.type("RECTANG", "310,20", "360,50")
    assert len(relations(doc)) == 8


def test_drawn_joints_midpoints_and_tangents_are_kept(doc):
    start(doc)
    doc.type("LINE", "10,10", "50,10", "")
    doc.type("ARC.CONTINUE", "50,40")
    doc.type("LINE", "30,10", "30,-20", "")
    doc.type("CIRCLE", "30,-20", "5")
    line, arc, up, ring = doc.handles()
    got = {(c["kind"], tuple(sorted((r[0], r[1]) for r in c["refs"]))) for c in relations(doc)}
    assert ("tangent", ((line, "whole"), (arc, "whole"))) in got
    assert ("midpoint", ((line, "whole"), (up, "start"))) in got
    assert ("coincident", ((up, "end"), (ring, "center"))) in got
    drag(doc, line, "end", [80, 5])
    a, e, u, c = (ent(doc, h) for h in (line, arc, up, ring))
    s = [e["center"][0] + e["radius"] * math.cos(e["start_angle"]), e["center"][1] + e["radius"] * math.sin(e["start_angle"])]
    assert math.dist(s, a["end"][:2]) <= 1e-7 and abs(a["start"][1] - a["end"][1]) <= 1e-8
    assert abs(e["center"][0] - s[0]) <= 1e-6
    assert math.dist(u["start"][:2], [(a["start"][k] + a["end"][k]) / 2 for k in (0, 1)]) <= 1e-7
    assert math.dist(u["end"][:2], c["center"][:2]) <= 1e-7


def test_trimming_and_turning_a_sketch_leave_the_neighbours_in_place(doc):
    start(doc)
    doc.type("LINE", "10,10", "110,10", "110,60", "")
    doc.type("LINE", "80,-20", "80,30", "")
    a, b, c = doc.handles()
    length = size(doc, (a, "whole"))
    out = doc.command("trim", edges=[c], handle=a, pick=[100, 10])
    assert not out["error"], out["error"]
    assert ent(doc, a)["end"][:2] == pytest.approx([80, 10], abs=1e-9)
    assert ent(doc, b)["start"][:2] == pytest.approx([110, 10], abs=1e-9)
    assert next(p["value"] for p in doc.get("/parameters")["parameters"] if p["name"] == length) == pytest.approx(70)
    doc.type("ERASE", "all", "")
    doc.type("RECTANG", "10,20", "60,50")
    h = doc.handles()[-1]
    doc.type("ROTATE", "all", "", "10,20", "30")
    pts = corners(doc, h)
    assert pts[1] == pytest.approx([10 + 50 * math.cos(math.pi / 6), 45], abs=1e-9)
    drag(doc, h, "v2", [90, 90])
    assert square(corners(doc, h))


def test_undo_takes_back_the_object_with_its_relations(doc):
    start(doc)
    doc.type("RECTANG", "10,20", "60,50")
    doc.undo()
    assert doc.handles() == [] and relations(doc) == []


def test_a_slot_and_a_rectangle_by_three_points_can_be_drawn_and_sized(doc):
    start(doc)
    doc.type("SLOT", "10,10", "50,40", "6")
    h = doc.handles()[-1]
    assert smooth(ent(doc, h)) and kinds(doc) == {"tangent": 4, "equal": 1, "radius": 1}
    apart = size(doc, (h, "c1"), (h, "c3"))
    put(doc, "rad1", 5)
    put(doc, apart, 80)
    e = ent(doc, h)
    arcs = [round_side(*s) for s in segments(e) if s[2]]
    assert smooth(e) and math.dist(arcs[0][0], arcs[1][0]) == pytest.approx(80, abs=1e-8) and arcs[0][1] == pytest.approx(5, abs=1e-8)
    drag(doc, h, "v0", [-20, 30])
    e = ent(doc, h)
    assert smooth(e) and math.dist(*(round_side(*s)[0] for s in segments(e) if s[2])) == pytest.approx(80, abs=1e-7)
    doc.type("RECTANG.3P", "100,0", "130,40", "90,60")
    h = doc.handles()[-1]
    assert square(corners(doc, h)) and kinds(doc)["perpendicular"] == 3
    drag(doc, h, "v3", [60, 45])
    assert square(corners(doc, h))


def test_copies_offsets_and_patterns_in_a_sketch_hold_their_own_shape(doc):
    start(doc)
    doc.type("RECTANG", "10,20", "60,50")
    h = doc.handles()[0]
    doc.command("offset", distance=5, handle=h, side=[0, 0])
    doc.command("mirror", handles=[h], p1=[0, 0], p2=[0, 10])
    doc.command("copy", handles=[h], delta=[200, 0])
    made = [e for e in doc.entities("lwpolyline")]
    assert len(made) == 4, doc.last["error"]
    for e in made:
        before = {k["handle"]: corners(doc, k["handle"]) for k in made}
        c = corners(doc, e["handle"])
        drag(doc, e["handle"], "v2", [c[2][0] + 7, c[2][1] + 9])
        assert square(corners(doc, e["handle"])) and corners(doc, e["handle"])[2] == pytest.approx([c[2][0] + 7, c[2][1] + 9], abs=1e-7)
        assert all(corners(doc, k) == v for k, v in before.items() if k != e["handle"])


def test_the_shape_shown_while_dragging_is_the_one_the_drag_ends_with(doc):
    from app.doc.service import service
    from app.param import live

    start(doc)
    doc.type("RECTANG", "10,20", "60,50")
    doc.type("LINE", "60,50", "90,50", "")
    h, tail = doc.handles()
    d = service.get(doc.id).drawing
    moved = copy.deepcopy(d.get(h))
    moved.handle = 0
    moved.vertices[2]["p"] = [80.0, 75.0]
    seen = {e.handle: e for e in live.followed(d, {h: moved})}
    assert corners(doc, h)[2] == [60, 50]
    drag(doc, h, "v2", [80, 75])
    assert [v["p"][:2] for v in seen[h].vertices] == [pytest.approx(p, abs=1e-8) for p in corners(doc, h)]
    assert seen[tail].start[:2] == pytest.approx(ent(doc, tail)["start"][:2], abs=1e-8)
    glyphs = [g for rows in doc.get("/constraintbar")["glyphs"].values() for g in rows if g["k"] in ("horizontal", "vertical")]
    assert all(g["slot"] == 0 for g in glyphs)
