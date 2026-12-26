import copy
import itertools
import math
import random

import pytest

from tests.support.engine import Refused

SHAPES = {
    "l": [(0, 0), (100, 0), (100, 20), (60, 20), (60, 80), (0, 80)],
    "t": [(0, 0), (30, 0), (30, 50), (60, 50), (60, 70), (-30, 70), (-30, 50), (0, 50)],
    "u": [(0, 0), (90, 0), (90, 60), (70, 60), (70, 20), (25, 20), (25, 60), (0, 60)],
    "stairs": [(0, 0), (90, 0), (90, 10), (60, 10), (60, 25), (30, 25), (30, 45), (0, 45)],
    "z": [(0, 0), (50, 0), (50, 30), (80, 30), (80, 60), (20, 60), (20, 25), (0, 25)],
}


def draw(doc, pts):
    doc.type("PARTSKETCH", "XY")
    doc.type("PLINE", *["%.15g,%.15g" % p for p in pts], "C")
    return doc.handles()[-1]


def points(doc, h):
    return [v["p"][:2] for v in next(e for e in doc.entities() if e["handle"] == h)["vertices"]]


def lengths(pts):
    return [math.dist(a, b) for a, b in zip(pts, pts[1:] + pts[:1])]


def ways(pts):
    return [(round((b[0] - a[0]) / math.dist(a, b), 5) + 0.0, round((b[1] - a[1]) / math.dist(a, b), 5) + 0.0) for a, b in zip(pts, pts[1:] + pts[:1])]


def spot(ent, part):
    if ent["kind"] == "lwpolyline":
        vs = ent["vertices"]
        if part == "center":
            return [sum(v["p"][i] for v in vs) / len(vs) for i in (0, 1)]
        k = int(part[1:])
        if part[0] == "c":
            (x, y), (x2, y2), b = vs[k]["p"][:2], vs[(k + 1) % len(vs)]["p"][:2], vs[k]["bulge"]
            f = (1 - b * b) / (4 * b)
            return [(x + x2) / 2 - (y2 - y) * f, (y + y2) / 2 + (x2 - x) * f]
        if part[0] == "v":
            return vs[k]["p"][:2]
        return [vs[k]["p"][:2], vs[(k + 1) % len(vs)]["p"][:2]]
    if ent["kind"] == "line":
        return [ent["start"][:2], ent["end"][:2]] if part == "whole" else ent[part][:2]
    return ent["center"][:2]


def drawn(ents, c):
    """The size read from the coordinates in the drawing, by hand and not by the solver; None for kinds not covered."""
    got = [spot(ents[h], p) for h, p in c["refs"]]
    if c["kind"] in ("radius", "diameter"):
        e = ents[c["refs"][0][0]]
        if e["kind"] == "lwpolyline":
            k = int(c["refs"][0][1][1:])
            chord, b = math.dist(*spot(e, "s%d" % k)), abs(e["vertices"][k]["bulge"])
            r = chord * (1 + b * b) / (4 * b)
        else:
            r = e["radius"]
        return r * (2 if c["kind"] == "diameter" else 1)
    if c["kind"] == "angle":
        return None
    if len(got) == 1:
        got = got[0]
    if any(isinstance(p[0], list) for p in got):
        line = next(p for p in got if isinstance(p[0], list))
        q = next(p for p in got if p is not line)
        q = q[0] if isinstance(q[0], list) else q
        (x, y), (x2, y2) = line
        return abs((x2 - x) * (q[1] - y) - (y2 - y) * (q[0] - x)) / math.dist(*line)
    d = [abs(got[1][k] - got[0][k]) for k in (0, 1)]
    return {"distance": math.hypot(*d), "hdistance": d[0], "vdistance": d[1]}[c["kind"]]


def honest(doc):
    """Every stored driving size is the size of the drawn shape."""
    ents = {e["handle"]: e for e in doc.entities()}
    listed = {r["constraint"]: r["value"] for r in doc.get("/parameters")["dimensional"]}
    for c in doc.get("/constraints")["constraints"]:
        if c["label"] and c["driving"]:
            got = drawn(ents, c)
            assert got is None or got == pytest.approx(c["value"], abs=1e-6), c
            assert listed[c["id"]] == pytest.approx(c["value"], abs=1e-9)


def by_dialog(command):
    def run(doc, h, k, value):
        a, b = points(doc, h)[k], (points(doc, h) * 2)[k + 1]
        doc.type(command)
        doc.pick(handle=h, point=[(a[i] + b[i]) / 2 for i in (0, 1)])
        if command == "SKETCHDIM":
            doc.enter()
        return doc.type(str(value))
    return run


def by_agent(doc, h, k, value):
    return doc.command("sketchdim", refs=[[h, "s%d" % k]], value=value)


def by_route(doc, h, k, value):
    return doc.post("/constraints", {"kind": "distance", "refs": [[h, "s%d" % k]], "value": value})


ROUTES = {"sketchdim": by_dialog("SKETCHDIM"), "linear": by_dialog("DCLINEAR"), "agent": by_agent, "route": by_route}


@pytest.mark.parametrize("route", list(ROUTES))
def test_the_reported_edge_of_100_becomes_50_and_the_next_size_moves_only_itself(doc, route):
    h = draw(doc, SHAPES["l"])
    was = ways(points(doc, h))
    ROUTES[route](doc, h, 0, 50)
    honest(doc)
    pts = points(doc, h)
    assert lengths(pts)[0] == pytest.approx(50, abs=1e-6) and ways(pts) == was and min(lengths(pts)) > 1
    ROUTES[route](doc, h, 4, 30)
    honest(doc)
    got = lengths(points(doc, h))
    assert got[0] == pytest.approx(50, abs=1e-6) and got[4] == pytest.approx(30, abs=1e-6) and got[2] == pytest.approx(20, abs=1e-6)


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("factor", [0.1, 0.45, 1.7])
def test_any_one_side_of_any_outline_takes_any_size_and_no_side_turns_over(doc, shape, factor):
    h = draw(doc, SHAPES[shape])
    was, sides = ways(points(doc, h)), lengths(points(doc, h))
    for k in range(len(sides)):
        by_agent(doc, h, k, round(sides[k] * factor, 3))
        honest(doc)
        pts = points(doc, h)
        assert lengths(pts)[k] == pytest.approx(round(sides[k] * factor, 3), abs=1e-6), k
        assert ways(pts) == was and min(lengths(pts)) > 1e-3
        doc.undo()
        assert lengths(points(doc, h)) == pytest.approx(sides)


@pytest.mark.parametrize("shape", list(SHAPES))
@pytest.mark.parametrize("back", [False, True])
def test_sides_sized_one_after_another_are_right_or_refused_and_never_only_written_down(doc, shape, back):
    h = draw(doc, SHAPES[shape])
    was, sides = ways(points(doc, h)), lengths(points(doc, h))
    order = range(len(sides))
    names, refused = {}, 0
    for k in reversed(order) if back else order:
        held = copy.deepcopy(points(doc, h))
        out = by_agent(doc, h, k, round(sides[k] * (0.4 if k % 3 == 0 else 1.3), 3))
        honest(doc)
        assert ways(points(doc, h)) == was
        if out["error"] or not out["result"].get("driving", True):
            refused += 1
            assert [c for p in points(doc, h) for c in p] == pytest.approx([c for p in held for c in p], abs=1e-9)
        else:
            names[k] = out["result"]["label"]
    assert len(names) >= len(sides) - 3
    for value, (k, name) in itertools.product((7, 200), names.items()):
        held = [c for p in points(doc, h) for c in p]
        try:
            doc.put("/parameters/%s" % name, {"expr": str(value)})
        except Refused:
            assert [c for p in points(doc, h) for c in p] == pytest.approx(held, abs=1e-9)
        else:
            assert lengths(points(doc, h))[k] == pytest.approx(value, abs=1e-6)
        honest(doc)
        assert ways(points(doc, h)) == was


def test_loose_lines_joined_at_their_ends_behave_like_the_outline(doc):
    pts = SHAPES["l"]
    doc.type("PARTSKETCH", "XY")
    doc.type("LINE", *["%g,%g" % p for p in pts], "C")
    hs = doc.handles()
    doc.command("sketchdim", refs=[[hs[0], "whole"]], value=50)
    honest(doc)
    size = lambda h: math.dist(*[next(e for e in doc.entities() if e["handle"] == h)[k][:2] for k in ("start", "end")])
    assert size(hs[0]) == pytest.approx(50, abs=1e-6) and min(size(h) for h in hs) > 1
    doc.command("sketchdim", refs=[[hs[4], "whole"]], value=35)
    honest(doc)
    assert [size(hs[k]) for k in (0, 2, 4)] == pytest.approx([50, 15, 35], abs=1e-6)


def test_slots_arcs_polygons_and_slanted_lines_hold_every_stored_size(doc):
    doc.type("PARTSKETCH", "XY")
    doc.type("SLOT", "0,0", "@50,0", "8")
    doc.type("POLYGON", "5", "0,100", "I", "20")
    doc.type("ARC", "100,0", "120,20", "140,0")
    doc.type("LINE", "200,0", "@30,40", "@25,-10", "")
    honest(doc)
    for r in doc.get("/parameters")["dimensional"]:
        for v in (r["value"] * 0.2, r["value"] * 4, r["value"]):
            try:
                doc.put("/parameters/%s" % r["name"], {"expr": "%.4f" % v})
            except Refused:
                pass
            honest(doc)
    arc = doc.entities("arc")[0]["handle"]
    doc.command("dcradius", refs=[[arc, "whole"]], value=33)
    honest(doc)
    assert doc.entities("arc")[0]["radius"] == pytest.approx(33)


def test_round_corners_and_one_parameter_for_two_sides_hold_too(doc):
    h = draw(doc, SHAPES["l"])
    doc.type("FILLET", "R", "4", "P")
    doc.pick(handle=h, point=[50, 0])
    pts = points(doc, h)
    right = next(k for k, (a, b) in enumerate(zip(pts, pts[1:])) if abs(a[0] - 100) < 1e-9 and abs(b[0] - 100) < 1e-9)
    left = next(k for k, (a, b) in enumerate(zip(pts, pts[1:] + pts[:1])) if abs(a[0]) < 1e-9 and abs(b[0]) < 1e-9)
    out = doc.command("sketchdim", refs=[[h, "s%d" % left], [h, "v%d" % right]], value=48)
    assert not out["error"]
    honest(doc)
    assert max(p[0] for p in points(doc, h)) - min(p[0] for p in points(doc, h)) == pytest.approx(48, abs=1e-6)
    doc.post("/parameters", {"name": "w", "expr": "48"})
    doc.put("/parameters/%s" % out["result"]["label"], {"expr": "w"})
    for v in (30, 90, 25, 100):
        try:
            doc.put("/parameters/w", {"expr": str(v)})
        except Refused:
            pass
        honest(doc)


def test_a_refused_size_leaves_neither_a_number_nor_a_formula_behind(doc):
    h = draw(doc, SHAPES["l"])
    for k in (0, 2):
        by_agent(doc, h, k, [100, 0, 40][k])
    name = doc.get("/parameters")["dimensional"][0]["name"]
    held = points(doc, h)
    out = doc.command("parameters", action="set", name=name, expr="30")
    assert "turn over" in out["error"] or "Refused" in out["error"]
    row = doc.get("/parameters")["dimensional"][0]
    assert (row["expr"], row["value"]) == ("100", 100) and points(doc, h) == held
    out = doc.command("parameters", action="set", name=name, expr="55")
    assert not out["error"]
    honest(doc)
    assert lengths(points(doc, h))[0] == pytest.approx(55) and lengths(points(doc, h))[4] == pytest.approx(15)


def walk(rng, steps):
    """A closed outline of level and upright sides whose directions are fixed; every choice of positive lengths that closes is a valid target."""
    ups = [rng.choice((-1, 1)) for _ in range(steps)]
    overs = [rng.choice((-1, 1)) for _ in range(steps)]
    ups[0], ups[1], overs[0], overs[1] = 1, -1, 1, -1

    def lens(signs):
        out = [rng.randint(5, 60) for _ in signs]
        total = sum(s * v for s, v in zip(signs, out))
        k = next(i for i, s in enumerate(signs) if s == (-1 if total > 0 else 1))
        out[k] += abs(total)
        return out

    def path():
        x = y = 0
        pts = [(0, 0)]
        for sx, lx, sy, ly in zip(overs, lens(overs), ups, lens(ups)):
            x += sx * lx
            pts.append((x, y))
            y += sy * ly
            pts.append((x, y))
        return pts[:-1]

    return path(), path()


@pytest.mark.parametrize("seed", range(12))
def test_sizes_taken_from_another_valid_outline_are_all_met_in_any_order(doc, seed):
    rng = random.Random(seed)
    have, want = walk(rng, rng.randint(2, 5))
    h = draw(doc, have)
    target, was = lengths(want), ways(points(doc, h))
    order = list(range(len(have)))
    rng.shuffle(order)
    done = {}
    for k in order:
        out = by_agent(doc, h, k, target[k])
        assert not out["error"], (k, out["error"])
        if out["result"].get("driving", True):
            done[k] = out["result"]["label"]
        honest(doc)
        assert ways(points(doc, h)) == was
    assert len(done) == len(have) - 2
    assert lengths(points(doc, h)) == pytest.approx(target, abs=1e-6)
