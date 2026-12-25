import math

import numpy as np
import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel

SIZE, CELL = (60.0, 50.0), 0.25
X, Y = np.meshgrid(np.arange(CELL / 2, SIZE[0], CELL), np.arange(CELL / 2, SIZE[1], CELL), indexing="ij")
CUTTING = {"steel": {"vc": 100, "fz": 0.05}}
WARNING = "cuts into the finished part"


def disc(x, y, d):
    return np.hypot(X - x, Y - y) <= d / 2.0


def block(at, x0, y0, x1, y1):
    return (X >= x0 - at) & (X <= x1 + at) & (Y >= y0 - at) & (Y <= y1 + at)


def drill_hole(doc, x, y, z, **params):
    kit.sketch(doc, "XY", ("POINT", "%g,%g" % (x, y)), offset=z)
    sketch = kit.tree(doc)["features"][-1]["id"]
    kit.add(doc, "hole", params, {"sketch": {"kind": "sketch", "id": sketch}})


def tool_library(engine, *rows):
    for tool in engine.get("/api/cam/tools")["tools"]:
        engine.delete("/api/cam/tools/%s" % tool["id"])
    engine.post("/api/cam/tools/file", {"text": "number;name;kind;diameter;flutes\n" + "".join("%d;T%d;%s;%g;2\n" % (n, n, kind, d) for n, kind, d in rows)})
    for tool in engine.get("/api/cam/tools")["tools"]:
        engine.put("/api/cam/tools/%s" % tool["id"], {"cutting": CUTTING})


def points_of(moves):
    """Every place the tool tip passes, close enough together for the grid."""
    pos, out = None, []
    for m in moves:
        if m[0] == "cycle":
            out.append((m[2], m[3], m[4]))
            pos = (m[2], m[3], m[5])
            continue
        if m[0] not in ("rapid", "feed", "arc"):
            continue
        end = tuple(m[2:5]) if m[0] == "arc" else tuple(m[1:4])
        if pos is None:
            pos = end
            continue
        if m[0] == "arc":
            cx, cy = m[5], m[6]
            r = math.hypot(pos[0] - cx, pos[1] - cy)
            a, b = math.atan2(pos[1] - cy, pos[0] - cx), math.atan2(end[1] - cy, end[0] - cx)
            turn = (b - a) % (2 * math.pi) if m[1] == "ccw" else -((a - b) % (2 * math.pi))
            turn = turn if abs(turn) > 1e-9 else (2 * math.pi if m[1] == "ccw" else -2 * math.pi)
            n = max(2, int(abs(turn) * r / 0.2) + 1)
            out += [(cx + r * math.cos(a + turn * k / n), cy + r * math.sin(a + turn * k / n), pos[2] + (end[2] - pos[2]) * k / n) for k in range(n + 1)]
        else:
            n = max(1, int(math.dist(pos[:2], end[:2]) / 0.2) + 1)
            out += [tuple(p + (q - p) * k / n for p, q in zip(pos, end)) for k in range(n + 1)]
        pos = end
    return out


def sweep(top, moves, tool):
    """The height left at each cell after the tool has gone along the moves."""
    top = top.copy()
    r = tool["diameter"] / 2.0
    slope = 1.0 / math.tan(math.radians(tool["tip_angle"] / 2.0)) if tool["tool_kind"] == "drill" else 0.0
    lowest = {}
    for x, y, z in points_of(moves):
        key = (round(x, 2), round(y, 2))
        lowest[key] = min(z, lowest.get(key, 1e9))
    for (x, y), z in lowest.items():
        i0, i1 = max(0, int((x - r) / CELL)), max(0, int((x + r) / CELL) + 1)
        j0, j1 = max(0, int((y - r) / CELL)), max(0, int((y + r) / CELL) + 1)
        d = np.hypot(X[i0:i1, j0:j1] - x, Y[i0:i1, j0:j1] - y)
        cut = np.where(d <= r, z + d * slope, 1e9)
        top[i0:i1, j0:j1] = np.minimum(top[i0:i1, j0:j1], cut)
    return top


def shrunk(finished):
    """The finished height with walls moved in by one cell, so that a wall is not judged by a cell it crosses."""
    p = np.pad(finished, 1, mode="edge")
    return np.min([p[1 + i : p.shape[0] - 1 + i, 1 + j : p.shape[1] - 1 + j] for i in (-1, 0, 1) for j in (-1, 0, 1)], axis=0)


def machined(part, stock_top):
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    made = part.post("/cam/features", {"setup": setup})
    for op in made["ops"]:
        part.put("/cam/ops/%s" % op["id"], {"feeds": {"rpm": 3000, "vf_cut": 300, "vf_plunge": 100, "vf_ramp": 200}})
    return run(part, setup, stock_top, made)


def run(part, setup, stock_top, made=None):
    results = part.post("/cam/generate", {"setup": setup, "wait": True})["results"]
    state = part.get("/cam")
    tools = {t["number"]: t for t in state["tools"]}
    left = np.full(X.shape, float(stock_top))
    each = {}
    for op in state["ops"]:
        assert results[op["id"]]["status"] == "ok", results[op["id"]]
        moves = part.get("/cam/ops/%s/toolpath" % op["id"])["moves"]
        each[op["id"]] = sweep(np.full(X.shape, float(stock_top)), moves, tools[op["tool"]])
        left = np.minimum(left, each[op["id"]])
    return {"left": left, "each": each, "ops": {o["id"]: o for o in state["ops"]}, "made": made}


def warned(op):
    return [w for w in op["state"]["warnings"] if WARNING in w]


def assert_told_apart(done, finished):
    """An operation has the warning if and only if its own sweep goes into the finished part."""
    for oid, height in done["each"].items():
        deepest = float((shrunk(finished) - height).max())
        assert bool(warned(done["ops"][oid])) == (deepest > 0.05), (done["ops"][oid]["label"], deepest, done["ops"][oid]["state"]["warnings"])


def assert_right(done, finished, corners=0.0):
    assert_told_apart(done, finished)
    assert float((shrunk(finished) - done["left"]).max()) <= 0.05
    p = np.pad(finished, 1, mode="edge")
    grown = np.max([p[1 + i : p.shape[0] - 1 + i, 1 + j : p.shape[1] - 1 + j] for i in (-1, 0, 1) for j in (-1, 0, 1)], axis=0)
    assert float((done["left"] - grown > 0.05).sum()) * CELL * CELL <= corners


@pytest.fixture()
def part(docs, engine, kernel):
    tool_library(engine, (1, "flat", 8), (2, "flat", 4), (3, "drill", 6), (4, "flat", 16))
    doc = kit.metric(docs())
    kit.box(doc, *SIZE, 20)
    return doc


@pytest.mark.parametrize("wide", [11.0, 20.0, 44.0])
def test_a_counterbored_through_hole_is_cut_in_full_and_no_wider(part, wide):
    drill_hole(part, 30, 25, 20, kind="counterbore", diameter=6, cbore_diameter=wide, cbore_depth=7, end="through")
    finished = np.where(disc(30, 25, 6), -99.0, np.where(disc(30, 25, wide), 13.0, 20.0))
    done = machined(part, 20)
    assert len(done["ops"]) == 2
    done["left"][disc(30, 25, 5.4) & (done["left"] <= 0)] = -99.0
    assert_right(done, finished)


def test_a_counterbore_wider_than_two_cutters_leaves_no_post_in_the_middle(part):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=40, depth=8, end="blind")
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    row = next(t for t in part.engine.get("/api/cam/tools")["tools"] if t["number"] == 1)
    part.post("/cam/tools", {"library_id": row["id"]})
    part.post("/cam/ops", {"type": "bore", "setup": setup, "tool": 1, "geometry": {"kind": "points", "points": [[30, 25]]}, "params": {"diameter": 40}, "feeds": {"material": "steel"}, "heights": {"top": 20, "bottom": 12}})
    assert_right(run(part, setup, 20), np.where(disc(30, 25, 40), 12.0, 20.0))


def test_a_countersunk_hole_is_drilled_without_touching_its_cone(part):
    drill_hole(part, 30, 25, 20, kind="countersink", diameter=6, csk_diameter=12, csk_angle=90, end="through")
    away = np.hypot(X - 30, Y - 25)
    finished = np.where(away <= 3, -99.0, np.where(away <= 6, 14.0 + away, 20.0))
    done = machined(part, 20)
    assert done["ops"] and any("countersink" in n for n in done["made"]["notes"])
    assert_told_apart(done, finished)
    assert not any(warned(op) for op in done["ops"].values())
    assert (done["left"][disc(30, 25, 5.4)] <= 0).all()


def test_a_drill_tip_carried_past_the_bottom_fills_a_blind_hole_with_a_pointed_end(part):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=6, depth=10, end="blind", tip_angle=118)
    done = machined(part, 20)
    (oid, op), = done["ops"].items()
    away = np.hypot(X - 30, Y - 25)
    finished = np.where(away <= 3, 10.0 - (3 - away) / math.tan(math.radians(59)), 20.0)
    assert_told_apart(done, finished)
    part.put("/cam/ops/%s" % oid, {"params": {"through": True}})
    assert_right(run(part, op["setup"], 20), finished)


def test_a_flat_blind_hole_is_milled_to_its_floor(part):
    drill_hole(part, 30, 25, 20, kind="simple", diameter=14, depth=9, end="blind")
    assert_right(machined(part, 20), np.where(disc(30, 25, 14), 11.0, 20.0))


def test_a_pocket_with_an_island_leaves_the_island_and_the_walls(part):
    kit.cut(part, kit.sketch(part, "XY", ("RECTANG", "5,5", "55,45"), ("CIRCLE", "30,25", "6"), offset=20), 8, flip=True)
    finished = np.where(block(0, 5, 5, 55, 45) & ~disc(30, 25, 12), 12.0, 20.0)
    done = machined(part, 20)
    assert [o["type"] for o in done["ops"].values()] == ["pocket"]
    assert_right(done, finished, corners=16.0)


def test_an_open_pocket_is_cleared_out_to_its_open_side(part):
    kit.cut(part, kit.rectangle(part, 20, 15, 80, 35, offset=20), 6, flip=True)
    done = machined(part, 20)
    assert [o["type"] for o in done["ops"].values()] == ["pocket"]
    assert_right(done, np.where(block(0, 20, 15, 80, 35), 14.0, 20.0), corners=8.0)


def test_a_warning_comes_exactly_with_the_toolpaths_that_cut_a_boss_with_a_hole(part):
    kit.extrude(part, kit.sketch(part, "XY", ("CIRCLE", "30,25", "8"), offset=20), 10)
    drill_hole(part, 30, 25, 30, kind="simple", diameter=6, end="through")
    finished = np.where(disc(30, 25, 6), -99.0, np.where(disc(30, 25, 16), 30.0, 20.0))
    done = machined(part, 30)
    assert_told_apart(done, finished)


@pytest.mark.parametrize("wall", [5.0, 1.0])
def test_an_operation_that_would_cut_a_boss_off_says_so_first_and_again_in_the_export(part, wall):
    across = 6 + 2 * wall
    kit.extrude(part, kit.sketch(part, "XY", ("CIRCLE", "30,25", "%g" % (across / 2)), offset=20), 10)
    drill_hole(part, 30, 25, 30, kind="simple", diameter=6, end="through")
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    for row in part.engine.get("/api/cam/tools")["tools"]:
        if row["number"] == 2:
            part.post("/cam/tools", {"library_id": row["id"]})
    body = {"type": "bore", "setup": setup, "tool": 2, "geometry": {"kind": "points", "frame": "wcs", "points": [[30, 25]]}, "params": {"diameter": across}, "feeds": {"material": "steel"}, "heights": {"top": 30, "bottom": 20}}
    found = part.post("/cam/ops", body)["id"]
    own = part.post("/cam/ops", dict(body, geometry={"kind": "points", "points": [[30, 25]]}))["id"]
    done = run(part, setup, 30)
    first = done["ops"][found]["state"]["warnings"][0]
    assert WARNING in first and "10 mm" in first
    assert done["ops"][own]["state"]["warnings"] == []
    notes = part.post("/cam/preview", {"post": "linuxcnc"})["warnings"]
    assert [n for n in notes if WARNING in n] == ["%s: %s" % (found, first)]


@pytest.mark.parametrize("off,cuts", [(0.0, False), (0.4, True)])
def test_a_pocket_moved_into_its_wall_is_told_from_one_in_place(part, off, cuts):
    kit.cut(part, kit.rectangle(part, 10, 10, 50, 40, offset=20), 8, flip=True)
    done = machined(part, 20)
    (oid, op), = done["ops"].items()
    paths = [[[x + off, y] for x, y in ring] for ring in op["geometry"]["paths"]]
    part.put("/cam/ops/%s" % oid, {"geometry": dict(op["geometry"], paths=paths)})
    again = run(part, op["setup"], 20)["ops"][oid]
    assert bool(warned(again)) == cuts


def test_a_wide_round_pocket_about_an_island_is_cut_with_arcs_that_stay_on_its_rings(docs, engine, kernel):
    tool_library(engine, (4, "flat", 16))
    part = kit.metric(docs())
    kit.box(part, 900, 600, 30)
    kit.cut(part, kit.sketch(part, "XY", ("CIRCLE", "650,300", "80"), ("CIRCLE", "650,300", "40"), offset=30), 10, flip=True)
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    part.post("/cam/features", {"setup": setup})
    part.post("/cam/generate", {"setup": setup, "wait": True})
    (op,) = part.get("/cam")["ops"]
    away = [math.hypot(x - 650, y - 300) for x, y, z in points_of(part.get("/cam/ops/%s/toolpath" % op["id"])["moves"])]
    assert min(away) >= 48 - 0.03 and max(away) <= 72 + 0.03
    assert min(away) <= 48.1 and max(away) >= 71.9
    assert not warned(op)


def test_a_short_first_piece_does_not_turn_a_run_of_points_into_the_long_way_round_an_arc():
    from app.cam.ops.common import arc_run

    points = [(0.0, 0.0), (0.001, 0.0004), (10.0, 0.0), (10.001, -0.0004)]
    for ring in (points, points[::-1]):
        got = arc_run(ring, 0, 0.01)
        assert got is None or got[1][2] > 100.0
