import math

import numpy as np
import pytest

from app.cam import geom, recognize
from tests.manufacture.controls import Block, rapids_through_material, read

pytestmark = pytest.mark.kernel

SIZES = [0.05, 1.0, 10.0]


class Shapes:
    def __init__(self, kernel):
        self.call, self.made = kernel.call, []

    def keep(self, out):
        self.made.append(out["id"])
        return out["id"]

    def box(self, x, y, z, dx, dy, dz):
        return self.keep(self.call("primitive", {"kind": "box", "origin": [x, y, z], "dx": dx, "dy": dy, "dz": dz}))

    def cyl(self, x, y, z, r, h, axis=(0, 0, 1)):
        return self.keep(self.call("primitive", {"kind": "cylinder", "origin": [x, y, z], "axis": list(axis), "radius": r, "height": h}))

    def cone(self, x, y, z, r1, r2, h):
        return self.keep(self.call("primitive", {"kind": "cone", "origin": [x, y, z], "radius1": r1, "radius2": r2, "height": h}))

    def ball(self, x, y, z, r):
        return self.keep(self.call("primitive", {"kind": "sphere", "origin": [x, y, z], "radius": r}))

    def fuse(self, base, *tools):
        return self.keep(self.call("boolean", {"op": "fuse", "base": base, "tools": list(tools)}))

    def cut(self, base, *tools):
        return self.keep(self.call("boolean", {"op": "cut", "base": base, "tools": list(tools)}))


@pytest.fixture()
def shapes(kernel):
    made = Shapes(kernel)
    yield made
    kernel.call("shape_free", {"ids": made.made})


def flipped():
    return np.diag([1.0, -1.0, -1.0, 1.0])


def tilted():
    a, c = math.radians(33.0), math.radians(71.0)
    x = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    m = np.eye(4)
    m[:3, :3] = z @ x
    m[:3, 3] = [13.0, -7.0, 4.0]
    return m


def look(shape, m=None, s=None):
    if s is not None and m is not None:
        shape = s.keep(s.call("transform", {"id": shape, "matrix": [float(v) for v in np.linalg.inv(m)[:3].ravel()]}))
    b = recognize.Body(shape, np.eye(4) if m is None else m)
    holes = recognize.holes_in(b)
    return holes, recognize.pockets_in(b, {f for h in holes for f in h["faces"]})


def brief(h):
    return {
        "at": (h["x"], h["y"]), "d": h["diameter"], "z": (h["top"], h["wall_top"], h["bottom"]), "through": h["through"], "tip": h["tip_angle"],
        "steps": [(s["diameter"], s["top"], s["bottom"]) for s in h["steps"]],
        "sinks": [(s["diameter"], s["top"], s["bottom"], s["angle"]) for s in h["sinks"]],
    }


def same(got, k=1.0, *, d, top, bottom, wall_top=None, through=True, tip=0.0, steps=(), sinks=(), at=(0.0, 0.0)):
    got = brief(got)
    near = lambda v: pytest.approx(v * k, abs=1e-6 * max(k, 1.0))
    assert got["at"] == (near(at[0]), near(at[1]))
    assert got["d"] == near(d)
    assert got["z"] == (near(top), near(top if wall_top is None else wall_top), near(bottom))
    assert got["through"] is through
    assert got["tip"] == pytest.approx(tip, abs=1e-3)
    assert got["steps"] == [tuple(near(v) for v in s) for s in steps]
    assert got["sinks"] == [(near(a), near(b), near(c), pytest.approx(w, abs=1e-6)) for a, b, c, w in sinks]


def plate(s, k, *more):
    """A plate from z 0 to 10 with bosses added."""
    base = s.box(-40 * k, -40 * k, 0, 80 * k, 80 * k, 10 * k)
    return s.fuse(base, *more) if more else base


@pytest.mark.parametrize("k", SIZES)
def test_a_boss_with_a_through_hole_is_one_plain_hole(shapes, k):
    s = shapes
    part = s.cut(plate(s, k, s.cyl(0, 0, 10 * k, 10 * k, 15 * k)), s.cyl(0, 0, -k, 4 * k, 40 * k))
    holes, pockets = look(part)
    assert len(holes) == 1 and pockets == []
    same(holes[0], k, d=8, top=25, bottom=0)


@pytest.mark.parametrize("k", SIZES)
def test_a_boss_with_a_blind_hole_is_one_blind_hole(shapes, k):
    s = shapes
    part = s.cut(plate(s, k, s.cyl(0, 0, 10 * k, 10 * k, 15 * k)), s.cyl(0, 0, 5 * k, 4 * k, 40 * k))
    holes, pockets = look(part)
    assert len(holes) == 1 and pockets == []
    same(holes[0], k, d=8, top=25, bottom=5, through=False)


@pytest.mark.parametrize("r, wall", [(4.0, 0.2), (0.25, 0.2), (250.0, 0.2), (4.0, 0.01)])
def test_a_thin_walled_boss_is_not_cut(shapes, r, wall):
    s = shapes
    plate_ = s.box(-3 * r, -3 * r, 0, 6 * r, 6 * r, 5)
    part = s.cut(s.fuse(plate_, s.cyl(0, 0, 5, r + wall, 5)), s.cyl(0, 0, -1, r, 20))
    holes, _ = look(part)
    assert len(holes) == 1
    same(holes[0], d=2 * r, top=10, bottom=0)


@pytest.mark.parametrize("k", SIZES)
def test_a_counterbore_and_a_countersink_inside_a_boss_are_still_found(shapes, k):
    s = shapes
    boss = plate(s, k, s.cyl(0, 0, 10 * k, 12 * k, 15 * k))
    bored = s.cut(boss, s.cyl(0, 0, -k, 3 * k, 40 * k), s.cyl(0, 0, 19 * k, 7 * k, 20 * k))
    holes, _ = look(bored)
    assert len(holes) == 1
    same(holes[0], k, d=6, top=25, wall_top=19, bottom=0, steps=[(14, 25, 19)])
    sunk = s.cut(boss, s.cyl(0, 0, -k, 3 * k, 40 * k), s.cone(0, 0, 21 * k, 3 * k, 7 * k, 4 * k))
    holes, _ = look(sunk)
    assert len(holes) == 1
    same(holes[0], k, d=6, top=25, wall_top=21, bottom=0, sinks=[(14, 25, 21, 90.0)])


def test_a_stepped_boss_with_a_hole_has_no_steps(shapes):
    s = shapes
    part = plate(s, 1, s.cyl(0, 0, 10, 15, 5), s.cyl(0, 0, 10, 10, 12), s.cyl(0, 0, 10, 6, 20))
    holes, _ = look(s.cut(part, s.cyl(0, 0, -1, 2.5, 40)))
    assert len(holes) == 1
    same(holes[0], d=5, top=30, bottom=0)


@pytest.mark.parametrize("m", [None, flipped(), tilted()], ids=["upright", "flipped", "tilted"])
@pytest.mark.parametrize("outer, inner, h", [(10, 6, 30), (0.5, 0.25, 2), (250, 249.8, 500)])
def test_a_tube_standing_alone_is_one_through_hole(shapes, outer, inner, h, m):
    s = shapes
    holes, pockets = look(s.cut(s.cyl(0, 0, 0, outer, h), s.cyl(0, 0, -1, inner, h + 2)), m, s)
    assert len(holes) == 1 and pockets == []
    assert (holes[0]["diameter"], holes[0]["top"] - holes[0]["bottom"]) == (pytest.approx(2 * inner), pytest.approx(h))
    assert holes[0]["through"] and holes[0]["steps"] == [] and holes[0]["sinks"] == []


@pytest.mark.parametrize("k", SIZES)
@pytest.mark.parametrize("r1, r2", [(12, 7), (7, 12)])
def test_a_tapered_boss_with_a_hole_has_no_countersink(shapes, k, r1, r2):
    s = shapes
    part = s.cut(plate(s, k, s.cone(0, 0, 10 * k, r1 * k, r2 * k, 15 * k)), s.cyl(0, 0, -k, 4 * k, 40 * k))
    holes, _ = look(part)
    assert len(holes) == 1
    same(holes[0], k, d=8, top=25, bottom=0)


@pytest.mark.parametrize("m", [None, tilted()], ids=["upright", "tilted"])
@pytest.mark.parametrize("round_", [True, False], ids=["round pocket", "square pocket"])
@pytest.mark.parametrize("hole", [None, 5, -1], ids=["solid boss", "blind hole", "through hole"])
def test_a_boss_in_a_pocket_is_an_island(shapes, m, round_, hole):
    s = shapes
    space = s.cyl(0, 0, 10, 20, 40) if round_ else s.box(-20, -20, 10, 40, 40, 40)
    part = s.fuse(s.cut(s.box(-40, -40, 0, 80, 80, 30), space), s.cyl(0, 0, 10, 8, 12))
    if hole is not None:
        part = s.cut(part, s.cyl(0, 0, hole, 3, 50))
    holes, pockets = look(part, m, s)
    assert [(h["diameter"], h["top"] - h["bottom"], h["through"], h["steps"]) for h in holes] == ([] if hole is None else [(pytest.approx(6), pytest.approx(22 - max(hole, 0)), hole < 0, [])])
    assert [p["kind"] for p in pockets] == ["pocket"]
    p = pockets[0]
    assert p["top"] - p["bottom"] == pytest.approx(20)
    assert [abs(geom.area(r)) for r in p["islands"]] == [pytest.approx(math.pi * 64, rel=0.01)]
    assert p["area"] == pytest.approx((math.pi * 400 if round_ else 1600) - math.pi * 64, rel=0.01)


@pytest.mark.parametrize("pin", ["low", "square", "beside", "dome", "in a groove"])
def test_anything_standing_on_the_floor_of_a_round_pocket_is_an_island(shapes, pin):
    s = shapes
    part = s.cut(s.box(-40, -40, 0, 80, 80, 30), s.cyl(0, 0, 10, 20, 40))
    if pin == "in a groove":
        part = s.cut(part, s.cut(s.cyl(0, 0, 8, 10, 2), s.cyl(0, 0, 8, 6, 2)))
    add = {"low": lambda: s.cyl(0, 0, 10, 6, 1), "square": lambda: s.box(-6, -6, 10, 12, 12, 9), "beside": lambda: s.cyl(9, 3, 10, 5, 30), "dome": lambda: s.ball(0, 0, 10, 6), "in a groove": lambda: s.cyl(0, 0, 8, 6, 10)}[pin]()
    holes, pockets = look(s.fuse(part, add))
    assert holes == []
    floor = [p for p in pockets if p["bottom"] == pytest.approx(10)]
    assert len(floor) == 1
    x, y = (9, 3) if pin == "beside" else (0, 0)
    assert len(floor[0]["islands"]) == 1 and geom.inside((x, y), floor[0]["islands"])


def test_a_boss_with_an_elliptic_foot_lies_wholly_inside_its_island(shapes):
    s = shapes
    lean = math.radians(20.0)
    axis = np.array([math.sin(lean), 0.0, -math.cos(lean)])
    side = np.array([math.cos(lean), 0.0, math.sin(lean)])
    apex = np.array([0.0, 0.0, 110.0])
    foot = apex + 300.0 * axis
    cone = s.keep(s.call("primitive", {"kind": "cone", "origin": foot.tolist(), "axis": (-axis).tolist(), "radius1": 300.0, "radius2": 0.0, "height": 300.0}))
    part = s.cut(s.box(-400, -400, 0, 800, 800, 60), s.cut(s.box(-370, -370, 10, 740, 740, 60), cone))
    holes, pockets = look(part)
    assert holes == [] and len(pockets) == 1 and len(pockets[0]["islands"]) == 1
    for i in range(720):
        t = math.radians(i / 2.0)
        d = axis + math.cos(t) * side + math.sin(t) * np.array([0.0, 1.0, 0.0])
        p = apex - 100.0 / d[2] * d
        assert geom.inside((p[0], p[1]), pockets[0]["islands"])


def test_a_boss_on_the_open_side_of_a_step_is_a_wall(shapes):
    s = shapes
    part = s.cut(s.box(0, 0, 0, 60, 40, 30), s.box(20, -1, 10, 41, 42, 30))
    part = s.fuse(part, s.box(40, 0, 10, 10, 10, 3))
    _, pockets = look(part)
    assert [p["kind"] for p in pockets] == ["open_pocket"]
    p = pockets[0]
    assert not geom.inside((45, 5), recognize.opened(p, 0.01))
    assert not geom.inside((45, 5), recognize.opened(p, 12.0))


def test_a_boss_alone_on_an_open_face_is_never_part_of_a_pocket(shapes):
    s = shapes
    holes, pockets = look(plate(s, 1, s.cyl(0, 0, 10, 10, 15), s.box(20, 20, 10, 5, 5, 5)))
    assert holes == [] and pockets == []


def test_a_step_with_a_boss_and_a_hole_in_it_keeps_the_boss(shapes):
    s = shapes
    part = s.fuse(s.cut(s.box(0, 0, 0, 80, 40, 30), s.box(20, -1, 10, 61, 42, 30)), s.cyl(50, 20, 10, 8, 10))
    holes, pockets = look(s.cut(part, s.cyl(50, 20, -1, 3, 40)))
    assert len(holes) == 1
    same(holes[0], d=6, top=20, bottom=0, at=(50, 20))
    assert [p["kind"] for p in pockets] == ["open_pocket"]
    assert len(pockets[0]["islands"]) == 1 and geom.inside((57, 20), pockets[0]["islands"])


def test_a_floor_under_a_roof_or_a_mushroom_head_is_no_pocket(shapes):
    s = shapes
    window = s.cut(s.box(0, 0, 0, 60, 40, 30), s.box(20, -1, 10, 20, 42, 10))
    assert look(window) == ([], [])
    cup = s.cut(s.box(-40, -40, 0, 80, 80, 30), s.box(-20, -20, 10, 40, 40, 40))
    mushroom = s.fuse(cup, s.cyl(0, 0, 10, 4, 10), s.cyl(0, 0, 18, 9, 4))
    assert look(mushroom) == ([], [])


def test_a_slot_open_at_both_ends_is_an_open_pocket(shapes):
    s = shapes
    _, pockets = look(s.cut(s.box(0, 0, 0, 60, 40, 30), s.box(28, -1, 25, 4, 42, 10)))
    assert [(p["kind"], len(p["open"])) for p in pockets] == [("open_pocket", 2)]
    _, pockets = look(s.cut(s.box(0, 0, 0, 60, 40, 30), s.box(5, -1, 5, 50, 42, 30)))
    assert [(p["kind"], len(p["open"])) for p in pockets] == [("open_pocket", 2)]


def genuine(s, k, kind):
    block = s.box(-40 * k, -40 * k, 0, 80 * k, 80 * k, 30 * k)
    through = s.cyl(0, 0, -k, 3 * k, 40 * k)
    if kind == "through":
        return s.cut(block, through), dict(d=6, top=30, bottom=0)
    if kind == "blind":
        return s.cut(block, s.cyl(0, 0, 12 * k, 3 * k, 40 * k)), dict(d=6, top=30, bottom=12, through=False)
    if kind == "drilled":
        h = 3 / math.tan(math.radians(59))
        return s.cut(block, s.fuse(s.cyl(0, 0, 12 * k, 3 * k, 40 * k), s.cone(0, 0, (12 - h) * k, 0, 3 * k, h * k))), dict(d=6, top=30, bottom=12, through=False, tip=118.0)
    if kind == "round bottom":
        return s.cut(block, s.fuse(s.cyl(0, 0, 12 * k, 3 * k, 40 * k), s.ball(0, 0, 12 * k, 3 * k))), dict(d=6, top=30, bottom=12, through=False)
    if kind == "counterbore":
        return s.cut(block, through, s.cyl(0, 0, 20 * k, 6 * k, 20 * k)), dict(d=6, top=30, wall_top=20, bottom=0, steps=[(12, 30, 20)])
    if kind == "two steps":
        return s.cut(block, through, s.cyl(0, 0, 12 * k, 6 * k, 30 * k), s.cyl(0, 0, 25 * k, 9 * k, 20 * k)), dict(d=6, top=30, wall_top=12, bottom=0, steps=[(18, 30, 25), (12, 25, 12)])
    return s.cut(block, through, s.cone(0, 0, 26 * k, 3 * k, 7 * k, 4 * k)), dict(d=6, top=30, wall_top=26, bottom=0, sinks=[(14, 30, 26, 90.0)])


@pytest.mark.parametrize("k", [0.0834, 1.0, 16.0])
@pytest.mark.parametrize("kind", ["through", "blind", "drilled", "round bottom", "counterbore", "two steps", "countersink"])
@pytest.mark.parametrize("m", [None, tilted()], ids=["upright", "tilted"])
def test_a_genuine_hole_keeps_its_values(shapes, kind, k, m):
    part, want = genuine(shapes, k, kind)
    holes, pockets = look(part, m, shapes)
    assert len(holes) == 1 and pockets == []
    same(holes[0], k, **want)


@pytest.mark.parametrize("kind", ["blind", "drilled"])
def test_a_blind_hole_from_the_other_side_is_only_found_from_there(shapes, kind):
    part, want = genuine(shapes, 1, kind)
    assert look(part, flipped()) == ([], [])


@pytest.mark.parametrize("kind", ["counterbore", "countersink", "two steps"])
def test_the_wide_end_on_the_far_side_is_not_cut_through_the_narrow_hole(shapes, kind):
    part, want = genuine(shapes, 1, kind)
    holes, pockets = look(part, flipped())
    assert len(holes) == 1 and pockets == []
    same(holes[0], d=6, top=0, bottom=-want["wall_top"])


def test_two_blind_holes_on_one_axis_stay_apart(shapes):
    s = shapes
    part = s.cut(s.box(-40, -40, 0, 80, 80, 30), s.cyl(0, 0, 20, 3, 20), s.cyl(0, 0, -1, 3, 11))
    for m, bottom, top in ((None, 20, 30), (flipped(), -10, 0)):
        holes, _ = look(part, m)
        assert len(holes) == 1
        same(holes[0], d=6, top=top, bottom=bottom, through=False)


def test_a_hole_through_both_arms_of_a_fork_is_one_hole(shapes):
    s = shapes
    fork = s.cut(s.box(-20, -20, 0, 40, 40, 30), s.box(-10, -21, 10, 31, 42, 10))
    holes, _ = look(s.cut(fork, s.cyl(5, 0, -1, 3, 40)))
    assert len(holes) == 1
    same(holes[0], d=6, top=30, bottom=0, at=(5, 0))


def test_a_groove_inside_a_hole_is_no_counterbore(shapes):
    s = shapes
    holes, pockets = look(s.cut(s.box(-20, -20, 0, 40, 40, 30), s.cyl(0, 0, -1, 3, 40), s.cyl(0, 0, 12, 6, 4)))
    assert len(holes) == 1 and pockets == []
    same(holes[0], d=6, top=30, bottom=0)


def rounded(s, part, z, r):
    edges = [e for e, q in recognize.Body(part, np.eye(4)).edges.items() if abs(q["c"][2] - z) < 1e-6]
    return s.keep(s.call("feature_fillet", {"id": part, "edges": edges, "radius": r}))


@pytest.mark.parametrize("round_", [True, False], ids=["round pocket", "square pocket"])
def test_a_boss_with_a_rounded_foot_is_an_island_and_the_pocket_starts_at_its_rim(shapes, round_):
    s = shapes
    space = s.cyl(0, 0, 10, 20, 40) if round_ else s.box(-20, -20, 10, 40, 40, 40)
    part = s.fuse(s.cut(s.box(-40, -40, 0, 80, 80, 30), space), s.cyl(0, 0, 10, 8, 12))
    holes, pockets = look(s.cut(rounded(s, part, 10, 2), s.cyl(0, 0, -1, 3, 50)))
    assert len(holes) == 1 and len(pockets) == 1
    same(holes[0], d=6, top=22, bottom=0)
    assert (pockets[0]["top"], pockets[0]["bottom"]) == (pytest.approx(30), pytest.approx(10))
    assert [abs(geom.area(r)) for r in pockets[0]["islands"]] == [pytest.approx(math.pi * 100, rel=0.01)]


@pytest.mark.parametrize("unit, k", [(4, 1.0), (1, 25.4)], ids=["millimetres", "inches"])
def test_the_planned_operations_leave_the_boss_standing(docs, kernel, unit, k):
    doc = docs()
    doc.set_var("INSUNITS", unit)
    f = 1.0 if unit == 4 else 0.05
    doc.command("box", corner=[0, 0, 0], size=[80 * f, 80 * f, 10 * f])
    doc.command("cylinder", center=[40 * f, 40 * f, 5 * f], radius=10 * f, height=20 * f)
    doc.command("cylinder", center=[40 * f, 40 * f, -f], radius=3 * f, height=40 * f)
    block, boss, pin = [e["handle"] for e in doc.entities("solidbody")]
    doc.command("union", handles=[block, boss])
    doc.command("subtract", **{"from": [block], "subtract": [pin]})
    setup = doc.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    found = doc.get("/cam/features", setup=setup)["features"]
    assert [r["kind"] for r in found if r["kind"] != "hole"] == ["around"]
    found = [r for r in found if r["kind"] == "hole"]
    assert [(r["kind"], r["steps"], r["through"]) for r in found] == [("hole", [], True)]
    mm = f * k
    assert (found[0]["diameter"], found[0]["top"], found[0]["bottom"]) == (pytest.approx(6 * mm), pytest.approx(25 * mm), pytest.approx(0, abs=1e-6))
    assert found[0]["points"] == [[pytest.approx(40 * mm), pytest.approx(40 * mm)]]
    plan = doc.post("/cam/features", {"setup": setup})
    ops = (plan.get("result") or plan)["ops"]
    assert [o["type"] for o in ops if o["label"].startswith("H")] == ["drill"]
    for op in ops:
        doc.put("/cam/ops/%s" % op["id"], {"feeds": {"rpm": 3000, "vf_cut": 300, "vf_plunge": 100, "vf_ramp": 200}})
    radii = {t["number"]: t["diameter"] / 2.0 for t in doc.get("/cam")["tools"]}
    walk = read(doc.post("/cam/preview", {"post": "fanuc", "setup": setup})["text"], "fanuc")
    top = 25 * mm
    assert walk.faults == [] and rapids_through_material(walk.steps, (0, 0, 0), (80 * mm, 80 * mm, top), radii) == []
    stock = Block((0, 0, 0), (80 * mm, 80 * mm, top), 0.5)
    for s in walk.steps:
        if s.kind in (1, 2, 3):
            stock.pass_over(s.points(0.05), radii[s.tool] - 0.01, True)
    far = np.hypot(*(np.meshgrid(stock.x - 40 * mm, stock.y - 40 * mm, indexing="ij")))
    boss_left = stock.z[(far > 3 * mm + 0.8) & (far < 10 * mm - 0.8)]
    assert boss_left.min() == pytest.approx(top, abs=0.001)
    assert stock.z[far < 3 * mm - 0.8].max() <= 0.001
    plate_left = stock.z[far > 10 * mm + 0.8]
    assert plate_left.min() >= 10 * mm - 0.001 and plate_left.max() <= 10 * mm + 0.001
