"""The written program is walked over a block of stock: no rapid move may reach metal that still stands, whatever the part, the stock or the operation."""
import numpy as np
import pytest

from tests.manufacture.controls import Block, rapids_through_material, read
from tests.manufacture.helpers import Mill, box_triangles, open_mesh
from tests.manufacture.test_toolpath_bosses_and_open_sides import pocket
from tests.manufacture.test_toolpath_found_features import drill_hole, part  # noqa: F401
from tests.solids import kit

FEEDS = {"rpm": 3000, "vf_cut": 300, "vf_plunge": 100, "vf_ramp": 200}
SAYS = "in rapid into material that still stands"


def step_in_a_pocket(p):
    pocket(p, 8, ("RECTANG", "10,10", "50,40"))
    kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "20,16", "40,34"), offset=12), 7, flip=True)


def three_steps(p):
    pocket(p, 4, ("RECTANG", "15,-5", "65,55"))
    kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "30,-5", "65,55"), offset=16), 6, flip=True)
    kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "45,-5", "65,55"), offset=10), 6, flip=True)


def pocket_across_a_step(p):
    pocket(p, 6, ("RECTANG", "30,-5", "65,55"))
    kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "20,15", "45,35"), offset=20), 12, flip=True)


def boss_with_a_bore_in_a_pocket(p):
    pocket(p, 10, ("RECTANG", "5,5", "55,45"), ("CIRCLE", "30,25", "9"))
    drill_hole(p, 30, 25, 20, kind="simple", diameter=10, depth=15, end="blind")


def holes_in_a_deep_floor(p):
    pocket(p, 12, ("RECTANG", "8,8", "52,42"))
    drill_hole(p, 20, 25, 8, kind="counterbore", diameter=5, cbore_diameter=12, cbore_depth=3, end="through")
    drill_hole(p, 42, 25, 8, kind="simple", diameter=9, depth=5, end="blind")


def a_wide_and_a_small_pocket(p):
    pocket(p, 5, ("RECTANG", "4,4", "56,46"))
    kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "5,5", "15,15"), offset=15), 9, flip=True)


PARTS = (step_in_a_pocket, three_steps, pocket_across_a_step, boss_with_a_bore_in_a_pocket, holes_in_a_deep_floor, a_wide_and_a_small_pocket)


def planned(p, above=0.0, only=None):
    body = {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}, "stock": {"kind": "from_model", "offsets": {"zmax": above}}}
    setup = p.post("/cam/setups", body)["id"]
    found = p.get("/cam/features", setup=setup)["features"]
    chosen = None if only is None else [only(found)["id"]]
    made = p.post("/cam/features", {"setup": setup, "features": chosen})
    assert made["ops"]
    for op in made["ops"]:
        p.put("/cam/ops/%s" % op["id"], {"feeds": FEEDS})
    return setup, [o["id"] for o in made["ops"]]


def crashes(p, setup, top, post="fanuc", ops=None, size=(60, 50)):
    radii = {t["number"]: t["diameter"] / 2.0 for t in p.get("/cam")["tools"]}
    res = p.post("/cam/preview", {"post": post, "setup": setup, "ops": ops})
    c = read(res["text"], post)
    assert c.faults == []
    return rapids_through_material(c.steps, (0, 0, 0), (*size, top), radii), res["warnings"]


@pytest.mark.kernel
@pytest.mark.parametrize("above", [0.0, 6.0])
@pytest.mark.parametrize("shape", PARTS, ids=lambda f: f.__name__)
def test_operations_for_found_features_never_go_in_rapid_into_the_stock(part, shape, above):  # noqa: F811
    shape(part)
    setup, _ = planned(part, above)
    hits, warnings = crashes(part, setup, 20.0 + above)
    assert hits == []
    assert not any(SAYS in w for w in warnings)


@pytest.mark.kernel
@pytest.mark.parametrize("shape", PARTS, ids=lambda f: f.__name__)
def test_the_lowest_feature_alone_starts_at_the_top_of_what_stands_over_it(part, shape):  # noqa: F811
    shape(part)
    setup, _ = planned(part, 0.0, lambda fs: min(fs, key=lambda f: f["bottom"]))
    hits, warnings = crashes(part, setup, 20.0)
    assert hits == [] and not any(SAYS in w for w in warnings)


@pytest.mark.kernel
def test_a_pocket_below_another_does_not_cut_air_where_the_first_one_was(part):  # noqa: F811
    step_in_a_pocket(part)
    _, ops = planned(part)
    rows = {o["id"]: o for o in part.get("/cam")["ops"]}
    assert [rows[o]["heights"]["top"] for o in ops] == [20.0, 12.0]


@pytest.mark.kernel
def test_leaving_out_the_first_pocket_is_told_when_generating_and_when_writing_the_program(part, data_dir):  # noqa: F811
    step_in_a_pocket(part)
    setup, ops = planned(part)
    part.put("/cam/ops/%s" % ops[0], {"enabled": False})
    hits, warnings = crashes(part, setup, 20.0)
    assert hits and any(SAYS in w and ops[1] in w for w in warnings)
    assert any(SAYS in w for w in part.post("/cam/generate", {"setup": setup, "wait": True})["results"][ops[1]]["warnings"])
    written = part.post("/cam/export", {"out": str(data_dir / "told.nc"), "post": "fanuc", "setup": setup})
    assert any(SAYS in w for w in written["warnings"])
    sim = part.post("/cam/simulate", {"setup": setup, "wait": True, "cell": 0.5})
    rows = [c for c in sim["result"]["collisions"] if c["kind"] == "rapid_in_stock"]
    assert rows and rows[0]["op"] == ops[1]


STEPPED = {
    "terraces": ((150, 90, 50), [(30, -1, 151, 91, 38), (75, -1, 151, 91, 22), (115, -1, 151, 91, 9)]),
    "corner steps": ((100, 100, 36), [(35, 35, 101, 101, 24), (65, 65, 101, 101, 8)]),
    "pocket in a step": ((140, 80, 45), [(50, -1, 141, 81, 30), (80, 20, 120, 60, 12)]),
    "steps to both sides": ((130, 60, 40), [(-1, -1, 40, 61, 22), (90, -1, 131, 61, 14), (105, -1, 131, 61, 5)]),
    "slot in a step": ((120, 70, 40), [(45, -1, 121, 71, 26), (45, 25, 121, 45, 10)]),
}


@pytest.mark.kernel
@pytest.mark.parametrize("name", STEPPED)
def test_blocks_with_steps_are_cut_from_what_stands_and_come_out_right(docs, kernel, name):
    size, cuts = STEPPED[name]
    p = kit.metric(docs())
    kit.box(p, *size)
    for x0, y0, x1, y1, z in cuts:
        kit.cut(p, kit.sketch(p, "XY", ("RECTANG", "%g,%g" % (x0, y0), "%g,%g" % (x1, y1)), offset=size[2]), size[2] - z, flip=True)
    setup, _ = planned(p)
    hits, warnings = crashes(p, setup, float(size[2]), size=size[:2])
    assert hits == [] and warnings == []
    text = p.post("/cam/preview", {"post": "fanuc", "setup": setup})["text"]
    radii = {t["number"]: t["diameter"] / 2.0 for t in p.get("/cam")["tools"]}
    block = Block((0, 0, 0), size, 1.0)
    for s in read(text, "fanuc").steps:
        if s.kind in (1, 2, 3):
            block.pass_over(s.points(0.05), radii[s.tool] - 0.02, True)
    for x0, y0, x1, y1, z in cuts:
        i, j = (block.x > x0) & (block.x < x1), (block.y > y0) & (block.y < y1)
        assert block.z[np.ix_(i, j)].min() >= min(c[4] for c in cuts) - 0.01
    x0, y0, x1, y1, z = cuts[-1]
    floor = block.z[np.ix_((block.x > x0 + 5) & (block.x < x1 - 5), (block.y > y0 + 5) & (block.y < y1 - 5))]
    assert np.abs(floor - z).max() < 0.01


KINDS = {
    "face": (1, None, {"depth": 1.0, "stepdown": 0.5}, {}),
    "contour": (1, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"radial_passes": 3, "radial_step": 2.0, "stepdown": 3.0}, {"bottom": -9.0}),
    "contour inside": (1, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"side": "inside", "lead_in": "line", "stepdown": 3.0}, {"bottom": -9.0}),
    "pocket": (1, {"kind": "rect", "min": [10, 10], "max": [60, 60]}, {"stepdown": 3.0, "finish_walls": True, "entry": "ramp"}, {"bottom": -9.0}),
    "adaptive": (1, {"kind": "rect", "min": [10, 10], "max": [60, 60]}, {"stepdown": 5.0, "optimal_load": 3.0}, {"bottom": -10.0}),
    "rest": (1, {"kind": "rect", "min": [10, 10], "max": [40, 40]}, {"previous_diameter": 20.0, "stepdown": 3.0}, {"bottom": -9.0}),
    "bore": (1, {"kind": "points", "points": [[30, 30], [70, 70]]}, {"diameter": 16.0}, {"bottom": -9.0}),
    "thread_mill": (2, {"kind": "points", "points": [[30, 30]]}, {"diameter": 16.0, "pitch": 2.0}, {"bottom": -9.0}),
    "chamfer": (4, {"kind": "rect", "min": [10, 10], "max": [90, 90]}, {"width": 1.0}, {}),
    "engrave": (4, {"kind": "polygons", "paths": [[[10, 10], [50, 20], [30, 60]]]}, {"depth": 0.4, "stepdown": 0.2}, {}),
    "drill": (3, {"kind": "points", "points": [[30, 30], [70, 70]]}, {"cycle": "peck", "peck": 2.0}, {"bottom": -12.0}),
    "chip": (3, {"kind": "points", "points": [[30, 30], [70, 70]]}, {"cycle": "chip", "peck": 2.0}, {"bottom": -12.0}),
}


@pytest.mark.parametrize("name", sorted(KINDS))
def test_no_operation_on_a_fresh_block_goes_in_rapid_into_it_and_none_is_accused(docs, tmp_path, name):
    m = Mill(open_mesh(docs, tmp_path, box_triangles((0, 0, -20), (100, 100, 0)), "block"))
    for number, kind, d in ((1, "flat", 8.0), (2, "thread", 10.0), (3, "drill", 5.0), (4, "chamfer", 8.0)):
        m.tool(number, kind, d)
    tool, geometry, params, heights = KINDS[name]
    m.op({"contour inside": "contour", "chip": "drill"}.get(name, name), tool, geometry, params, heights=heights)
    for post in ("linuxcnc", "grbl"):
        res = m.doc.post("/cam/preview", {"post": post})
        assert not any(SAYS in w for w in res["warnings"]), res["warnings"]
        if post == "linuxcnc" or name != "thread_mill":
            assert rapids_through_material(read(res["text"], post).steps, (0, 0, -20), (100, 100, 0), {1: 4.0, 2: 5.0, 3: 2.5, 4: 0.2, None: 0.2 if tool == 4 else 2.5}) == []


@pytest.mark.parametrize("name", ["contour", "pocket", "adaptive", "bore", "face"])
def test_an_operation_told_to_start_below_standing_stock_is_named(docs, tmp_path, name):
    m = Mill(open_mesh(docs, tmp_path, box_triangles((0, 0, -20), (100, 100, 0)), "block"))
    m.tool(1, "flat", 8.0)
    _, geometry, params, heights = KINDS[name]
    oid = m.op(name, 1, geometry, dict(params, **({"stepdown": 0.5} if name == "face" else {})), heights=dict(heights, top=-6.0, bottom=-9.0))
    res = m.doc.post("/cam/preview", {"post": "linuxcnc"})
    walked = rapids_through_material(read(res["text"], "linuxcnc").steps, (0, 0, -20), (100, 100, 0), {1: 4.0})
    assert bool(walked) == any(SAYS in w and oid in w for w in res["warnings"]), (walked[:3], res["warnings"])


def test_the_simulation_looks_at_a_rapid_before_the_cut_that_follows_it():
    from app.cam3d.dexel import DexelStock
    from app.cam3d.cutters import Cutter

    s = DexelStock((0, 0, 0), (20, 20, 10), 0.5)
    cu = Cutter("flat", 6.0)
    down = np.array([[10.0, 10.0, z] for z in (12.0, 8.0, 4.0)])
    cut = np.array([[10.0, 10.0, z] for z in (4.0, 2.0)])
    assert s.rapids_into(down, np.arange(3), cut, np.arange(3, 5), cu).tolist() == pytest.approx([0.0, 2.0, 6.0])
    assert s.rapids_into(down, np.arange(2, 5), cut, np.arange(2), cu).tolist() == pytest.approx([0.0, 0.0, 0.0])


@pytest.mark.kernel
def test_roughing_and_finishing_in_three_dimensions_are_not_accused_and_finishing_alone_is(part):  # noqa: F811
    three_steps(part)
    setup = part.post("/cam/setups", {"label": "Top", "wcs": {"origin_on": "custom", "origin": [0, 0, 0]}})["id"]
    for number, kind, d in ((11, "flat", 8.0), (12, "ball", 6.0)):
        part.post("/cam/tools", {"tool": {"kind": kind, "diameter": d, "number": number}})

    def op(kind, tool, params):
        return part.post("/cam/ops", {"type": kind, "setup": setup, "tool": tool, "geometry": {}, "params": params, "feeds": FEEDS, "heights": {"bottom": 4.0}})["id"]

    ids = [op("adaptive3d", 11, {"stepdown": 8.0, "sampling": 1.0, "optimal_load": 3.0}), op("waterline", 12, {"stepdown": 4.0, "sampling": 0.8}), op("parallel", 12, {"stepover": 3.0}), op("scallop", 12, {"stepover": 3.0, "grid": 1.0})]
    hits, warnings = crashes(part, setup, 20.0)
    assert not any(SAYS in w for w in warnings), warnings
    assert [h for h in hits if h[1] > 0.4] == []
    for oid in ids[1:2]:
        for other in ids:
            part.put("/cam/ops/%s" % other, {"enabled": other == oid})
        hits, warnings = crashes(part, setup, 20.0)
        assert bool([h for h in hits if h[1] > 1.0]) <= any(SAYS in w and oid in w for w in warnings)


@pytest.mark.parametrize("top,told", [(10.0, False), (-3.0, True)])
def test_a_tilted_operation_that_the_simulation_saw_in_the_metal_is_named_when_the_program_is_written(docs, tmp_path, top, told):
    """From the side the stock begins at 10, so a pocket that starts at -3 has 13 mm standing over it."""
    m = Mill(open_mesh(docs, tmp_path, box_triangles((0, 0, -20), (30, 30, 0)), "block"), machine="mill5", stock={"kind": "from_model", "offsets": {"ymin": 10.0}})
    m.tool(1, "flat", 8.0, flute_length=30.0, stickout=60.0)
    oid = m.op("indexed", 1, {"kind": "stock"}, {"base": "pocket", "base_params": '{"stepdown": 4.0}', "a": -90.0, "c": 0.0}, heights={"top": top, "bottom": -5.0})
    m.doc.post("/cam/simulate", {"wait": True, "cell": 1.0})
    res = m.doc.post("/cam/preview", {"post": "fanuc_5axis"})
    assert any("in the last simulation" in w and oid in w for w in res["warnings"]) == told, res["warnings"]
