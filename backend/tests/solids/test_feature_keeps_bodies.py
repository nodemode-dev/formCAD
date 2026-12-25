"""A feature added to a part leaves the material that was there: the first block, a loose lump of it, and a second body."""
import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
CLOSE = dict(rel=1e-6, abs=1e-3)
BLOCK, SECOND, LUMP = 8000.0, 1000.0, 10000.0
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}
TOP, RIGHT = "F2:cap:end", "F2:side:h256.s1"


def last(doc):
    return kit.tree(doc)["features"][-1]["id"]


def rect(doc, x0, y0, x1, y1, plane="XY", offset=None):
    kit.rectangle(doc, x0, y0, x1, y1, plane, offset)
    return last(doc)


def drawn(doc, plane, *lines, offset=None):
    kit.sketch(doc, plane, *lines, offset=offset)
    return last(doc)


def of(fid):
    return {"sketch": {"id": fid}}


def keys(*found):
    return [{"key": k} for k in found]


def edge(a, b):
    return "e(%s|%s)" % tuple(sorted((a, b)))


def faces_of(doc, fid):
    from app.doc.service import service
    from app.part import rebuild

    return rebuild.cache_of(service.docs[doc.id]).entries[fid].faces


def stored(doc):
    from app.doc.service import service

    return next(e.blob for e in service.docs[doc.id].drawing.ents.values() if e.kind == "solidbody")


def block(doc):
    kit.metric(doc)
    kit.box(doc, 20, 20, 20)


def second(doc):
    ring = [[-50, -50, 0], [-40, -50, 0], [-40, -40, 0], [-50, -40, 0]]
    out = doc.command("facedraw", plane=GROUND, shapes=[{"type": "poly", "points": ring}], pull=10)
    assert not out.get("error"), out["error"]


def lump(doc):
    fid = rect(doc, 200, 200, 210, 210)
    assert kit.add(doc, "extrude", {"depth1": 100, "end1": "mid"}, of(fid))["state"]["status"] != "error"


def volumes(doc):
    return sorted(doc.get("/solids/%d/massprops" % b["handle"])["volume"] for b in kit.bodies(doc) if b["summary"]["solids"])


def solids(doc):
    return sorted(b["summary"]["solids"] for b in kit.bodies(doc) if b["summary"]["solids"])


def built(out):
    assert out["state"]["status"] != "error", out["state"]["message"]
    return out


def swept(doc, x):
    a, b = rect(doc, x, 0, x + 5, 5), drawn(doc, "XZ", ("LINE", "%g,0" % x, "%g,15" % x, ""))
    return kit.add(doc, "sweep", {}, {"sketch": {"id": a}, "path": {"id": b}})


def lofted(doc, x, **params):
    a, b = rect(doc, x, 0, x + 5, 5), rect(doc, x, 1, x + 3, 4, offset=12)
    return kit.add(doc, "loft", params, {"sections": [{"id": a}, {"id": b}]})


def bounded(doc, x):
    sides = [rect(doc, x, 0, x + 5, 5), rect(doc, x, 0, x + 5, 5, offset=5), rect(doc, x, 0, x + 5, 5, "XZ", 0), rect(doc, x, 0, x + 5, 5, "XZ", -5), rect(doc, 0, 0, 5, 5, "YZ", x), rect(doc, 0, 0, 5, 5, "YZ", x + 5)]
    return kit.add(doc, "boundary_solid", {}, {"boundaries": [{"id": s} for s in sides]})


def guided(doc, x):
    a, b = rect(doc, x, 0, x + 5, 5), rect(doc, x, 0, x + 5, 5, offset=12)
    g = drawn(doc, "XZ", ("LINE", "%g,0" % x, "%g,12" % x, ""))
    return kit.add(doc, "loft", {}, {"sections": [{"id": a}, {"id": b}], "guides": [{"id": g}]})


def thickened(doc, x):
    lines = []
    for z in (0, 10):
        doc.type("LINE", "%g,0,%g" % (x, z), "%g,10,%g" % (x, z), "")
        lines.append(doc.entities("line")[-1]["handle"])
    sheet = doc.command("srfloft", handles=lines, ruled=True)["result"]["handle"]
    return kit.add(doc, "thicken", {"thickness": 2, "side": "both" if x > 20 else "first", "tools": [sheet]})


SHEET = {"thickness": 2, "radius": 3, "k_factor": 0.4}
ADDERS = {
    "extrude": (lambda d, x: kit.add(d, "extrude", {"depth1": 5}, of(rect(d, x, 0, x + 5, 5))), 125.0),
    "revolve": (lambda d, x: kit.add(d, "revolve", {"axis": "x"}, of(rect(d, x, 0, x + 5, 5))), None),
    "sweep": (swept, 375.0),
    "loft": (lofted, 196.0),
    "ruled loft": (lambda d, x: lofted(d, x, ruled=True), 196.0),
    "boundary solid": (bounded, 125.0),
    "sweep along": (lambda d, x: kit.add(d, "edge_sweep", {"size": 4, "shape": "square", "path": [{"line": [[x + 2, 10, 0], [x + 2, 10, 30]]}]}), 480.0),
    "flat base flange": (lambda d, x: kit.add(d, "base_flange", SHEET, of(rect(d, x, 0, x + 10, 10))), 200.0),
    "bent base flange": (lambda d, x: kit.add(d, "base_flange", {**SHEET, "depth": 10}, of(drawn(d, "XY", ("PLINE", "%g,0" % x, "%g,0" % (x + 20), "%g,20" % (x + 20), "")))), None),
    "guided loft": (guided, None),
    "thickened sheet": (thickened, 200.0),
}


@pytest.mark.parametrize("where, x, pieces", [("away", 60, 2), ("touching", 20, 1)])
@pytest.mark.parametrize("name", list(ADDERS))
def test_a_feature_that_adds_material_keeps_the_block_and_a_second_body_through_undo_and_save(doc, engine, tmp_path, name, where, x, pieces):
    make, gain = ADDERS[name]
    block(doc)
    second(doc)
    assert volumes(doc) == pytest.approx([SECOND, BLOCK], **CLOSE)
    built(make(doc, x))
    if gain is None:
        gain = volumes(doc)[1] - BLOCK
        assert gain > 100
    after = pytest.approx([SECOND, BLOCK + gain], **CLOSE)
    assert volumes(doc) == after
    assert solids(doc) == [1, pieces]
    doc.undo()
    assert volumes(doc) == pytest.approx([SECOND, BLOCK], **CLOSE)
    doc.redo()
    assert volumes(doc) == after
    path = str(tmp_path / "part.fcad")
    doc.save(path)
    doc.close()
    again = engine.open_doc(path)
    try:
        assert volumes(again) == after
        again.post("/part/rebuild", {"force": True})
        assert volumes(again) == after
        assert solids(again) == [1, pieces]
    finally:
        again.close()


@pytest.mark.parametrize("x", [60, 20])
def test_a_stored_body_added_to_a_part_is_a_body_of_its_own_and_the_block_stays(doc, engine, tmp_path, x):
    block(doc)
    second(doc)
    out = built(kit.add(doc, "base_body", {"blob": stored(doc), "offset": [x, 0, 0]}))
    three = pytest.approx([SECOND, BLOCK, BLOCK], **CLOSE)
    assert volumes(doc) == three
    assert kit.feature(doc, out["id"])["lane"] == out["id"]
    doc.undo()
    assert volumes(doc) == pytest.approx([SECOND, BLOCK], **CLOSE)
    doc.redo()
    assert volumes(doc) == three
    path = str(tmp_path / "part.fcad")
    doc.save(path)
    doc.close()
    again = engine.open_doc(path)
    try:
        again.post("/part/rebuild", {"force": True})
        assert volumes(again) == three
        assert kit.extents(again)[1][0] == pytest.approx(x + 20, abs=1e-6)
    finally:
        again.close()


def cylinder(doc):
    kit.extrude(doc, kit.sketch(doc, "XY", ("CIRCLE", "10,10", "10")), 20)


def bar(doc):
    kit.box(doc, 40, 6, 20)


def thin(doc):
    kit.box(doc, 20, 20, 2)


def cube(doc):
    kit.box(doc, 20, 20, 20)


def slanted(doc):
    kit.extrude(doc, kit.sketch(doc, "XZ", ("PLINE", "0,0", "40,0", "30,10", "0,10", "C")), 20)


def plate(doc):
    kit.add(doc, "base_flange", {**SHEET, "depth": 20}, of(drawn(doc, "XY", ("LINE", "0,0", "50,0", ""))))


def sheet(doc):
    kit.add(doc, "base_flange", SHEET, of(rect(doc, 0, 0, 40, 30)))


def round_face(doc):
    return next(f for f in faces_of(doc, "F2") if ":side:" in f)


def boss(doc):
    return built(kit.add(doc, "extrude", {"depth1": 3}, of(rect(doc, 1, 1, 4, 4, offset=20))))["id"]


def slot(doc):
    return built(kit.add(doc, "extrude_cut", {"end1": "through"}, of(rect(doc, 1, 1, 4, 4))))["id"]


def on_top(kind, **params):
    return lambda d: kit.add(d, kind, params, {"face": {"key": TOP}})


def swept_cut(doc):
    a, b = rect(doc, 5, 5, 8, 8), drawn(doc, "XZ", ("LINE", "5,0", "5,25", ""))
    return kit.add(doc, "sweep_cut", {}, {"sketch": {"id": a}, "path": {"id": b}})


def lofted_cut(doc):
    a, b = rect(doc, 5, 5, 10, 10), rect(doc, 6, 6, 9, 9, offset=12)
    return kit.add(doc, "loft_cut", {}, {"sections": [{"id": a}, {"id": b}]})


def closed_loft(doc):
    around = [rect(doc, 60, 0, 65, 5), rect(doc, 0, 60, 5, 65, "YZ", 0), rect(doc, -65, 0, -60, 5)]
    return kit.add(doc, "loft", {"closed": True}, {"sections": [{"id": s} for s in around]})


def ribbed(doc):
    built(kit.add(doc, "extrude", {"depth1": 4}, of(rect(doc, 20, 0, 50, 20))))
    return kit.add(doc, "rib", {"thickness": 3, "flip": True}, of(drawn(doc, "XZ", ("LINE", "20,18", "45,4", ""), offset=-10)))


def moved_hole(doc):
    fid = slot(doc)
    return kit.add(doc, "move_face", {"translate": [3, 0, 0]}, {"faces": keys(*[f for f in faces_of(doc, fid) if f.startswith(fid)])})


def relieved(doc):
    bent = built(kit.add(doc, "edge_flange", {"length": 20, "width_mode": "centered", "width": 10, "relief_mode": "off"}, {"edges": keys(END)}))
    return kit.add(doc, "bend_relief", {"bends": [bent["id"] + ".1"], "relief_type": "rect"})


STEP = {"plane": {"origin": [-10, 0, 0], "normal": [1, 0, 0]}}
ROW = [{"vector": [1, 0, 0], "count": 3, "spacing": 6}]
END, START = "e(F2:end:end|F2:seg0:ref)", "e(F2:end:start|F2:seg0:ref)"
MODIFIERS = {
    "extruded cut": (cube, lambda d: kit.add(d, "extrude_cut", {"end1": "through"}, of(rect(d, 5, 5, 8, 8)))),
    "revolved cut": (cube, lambda d: kit.add(d, "revolve_cut", {}, of(rect(d, 0, 5, 6, 8)))),
    "swept cut": (cube, swept_cut),
    "lofted cut": (cube, lofted_cut),
    "closed loft": (cube, closed_loft),
    "hole": (cube, lambda d: kit.add(d, "hole", {"diameter": 4, "end": "through"}, of(drawn(d, "XY", ("POINT", "10,10"), offset=20)))),
    "fillet": (cube, lambda d: kit.add(d, "fillet", {"radius": 2}, {"edges": keys(edge(TOP, RIGHT))})),
    "chamfer": (cube, lambda d: kit.add(d, "chamfer", {"distance": 2}, {"edges": keys(edge(TOP, RIGHT))})),
    "face fillet": (cube, lambda d: kit.add(d, "face_fillet", {"radius": 2}, {"first": keys(TOP), "second": keys(RIGHT)})),
    "full round": (bar, lambda d: kit.add(d, "full_round", {}, {"centre": {"key": TOP}})),
    "draft": (cube, lambda d: kit.add(d, "draft", {"angle": 3}, {"faces": keys(RIGHT)})),
    "thicken": (cube, lambda d: kit.add(d, "thicken", {"thickness": 3}, {"faces": keys(TOP)})),
    "thicken cut": (cube, lambda d: kit.add(d, "thicken", {"thickness": 3, "side": "second", "op": "cut"}, {"faces": keys(TOP)})),
    "pattern": (cube, lambda d: kit.add(d, "pattern", {"directions": ROW}, {"seed": {"id": boss(d)}})),
    "pattern away": (cube, lambda d: kit.add(d, "pattern", {"directions": [{**ROW[0], "spacing": 40}], "include_seed": True}, {"seed": {"id": boss(d)}})),
    "pattern of a cut": (cube, lambda d: kit.add(d, "pattern", {"op": "cut", "directions": ROW}, {"seed": {"id": slot(d)}})),
    "layout pattern": (cube, lambda d: kit.add(d, "pattern_on", {"way": "table", "table": [[0, 60, 0], [6, 0, 0]]}, {"seed": {"id": boss(d)}})),
    "mirrored feature": (cube, lambda d: kit.add(d, "mirror", STEP, {"seed": {"id": boss(d)}})),
    "wrap": (cylinder, lambda d: kit.add(d, "wrap", {"depth": 1}, {"sketch": {"id": rect(d, 8, 5, 12, 9, "XZ")}, "face": {"key": round_face(d)}})),
    "wrap cut": (cylinder, lambda d: kit.add(d, "wrap", {"depth": 1, "way": "cut"}, {"sketch": {"id": rect(d, 8, 5, 12, 9, "XZ")}, "face": {"key": round_face(d)}})),
    "thread": (cylinder, lambda d: kit.add(d, "thread", {"pitch": 2, "length": 10}, {"face": {"key": round_face(d)}})),
    "rib": (cube, ribbed),
    "pull": (cube, lambda d: kit.add(d, "push_pull", {"distance": 5}, {"faces": keys(TOP)})),
    "push": (cube, lambda d: kit.add(d, "push_pull", {"distance": -5}, {"faces": keys(TOP)})),
    "pull, sides follow": (slanted, lambda d: kit.add(d, "push_pull", {"distance": 3, "mode": "follow"}, {"faces": keys("F2:side:h256.s2")})),
    "push, sides follow": (slanted, lambda d: kit.add(d, "push_pull", {"distance": -3, "mode": "follow"}, {"faces": keys("F2:side:h256.s2")})),
    "move face": (cube, moved_hole),
    "move body": (cube, lambda d: kit.add(d, "move_body", {"translate": [5, 0, 0]})),
    "split": (cube, lambda d: kit.add(d, "split_body", {"planes": [{"origin": [0, 0, 10], "normal": [0, 0, 1]}]})),
    "split, second piece": (cube, lambda d: kit.add(d, "split_body", {"keep": 2, "planes": [{"origin": [0, 0, 10], "normal": [0, 0, 1]}]})),
    "plastic boss": (cube, on_top("plastic_boss", point=[10, 10, 20], hole_diameter=3, outer_diameter=6, height=6, draft=0, base_fillet=0)),
    "plastic rib": (cube, on_top("plastic_rib", start=[4, 10, 20], end=[16, 10, 20], thickness=2, height=6, draft=0, base_fillet=0)),
    "snap hook": (cube, on_top("snap_hook", point=[10, 10, 20])),
    "lip": (cube, on_top("plastic_lip", width=2, height=2, offset=1, draft=0)),
    "groove": (cube, on_top("plastic_groove", width=2, depth=2, offset=1, draft=0)),
    "edge flange": (plate, lambda d: kit.add(d, "edge_flange", {"length": 20}, {"edges": keys(END)})),
    "miter flange": (sheet, lambda d: kit.add(d, "miter_flange", {"length": 15}, {"edges": keys(*["e(F2:seg0:ref|F2:side:h256.s%d)" % i for i in (0, 1)])})),
    "hem": (plate, lambda d: kit.add(d, "hem", {"hem": "open", "gap": 1, "length": 8}, {"edges": keys(END)})),
    "bend relief": (plate, relieved),
    "convert to sheet": (thin, lambda d: kit.add(d, "convert_sheet", {}, {"face": {"key": TOP}})),
}


@pytest.mark.parametrize("name", list(MODIFIERS))
def test_a_feature_on_one_place_of_a_part_keeps_its_loose_lump_and_the_second_body(docs, tmp_path, name):
    base, change = MODIFIERS[name]
    alone, full = docs(), docs()
    for d in (alone, full):
        kit.metric(d)
        base(d)
    before = sum(volumes(alone))
    built(change(alone))
    lump(full)
    second(full)
    assert sum(volumes(full)) == pytest.approx(before + LUMP + SECOND, **CLOSE)
    built(change(full))
    want = sum(volumes(alone)) + LUMP + SECOND
    near = dict(rel=1e-4) if name == "closed loft" else CLOSE  # its volume is integrated over free-form faces
    assert sum(volumes(full)) == pytest.approx(want, **near)
    assert min(volumes(full), key=lambda v: abs(v - SECOND)) == pytest.approx(SECOND, **CLOSE)
    assert len(kit.bodies(full)) >= 2
    path = str(tmp_path / "part.fcad")
    full.save(path)
    again = docs.open(path)
    again.post("/part/rebuild", {"force": True})
    assert sum(volumes(again)) == pytest.approx(want, **near)


def stepped(doc):
    """A step at height 10 with a slanted end, beside a tower up to 30 with a slanted wall."""
    kit.metric(doc)
    kit.extrude(doc, kit.sketch(doc, "XZ", ("PLINE", "0,0", "40,0", "30,10", "20,10", "15,30", "0,30", "C")), 20)
    return keys("F2:side:h256.s2")


def test_pushing_a_step_down_with_its_sides_following_leaves_the_tower_beside_it(doc):
    face = stepped(doc)
    before = kit.volume(doc)
    built(kit.add(doc, "push_pull", {"distance": -3, "mode": "follow"}, {"faces": face}))
    assert kit.volume(doc) == pytest.approx(before - 3 * (10 + 12.25) / 2 * 20, **CLOSE)
    assert kit.extents(doc)[1][2] == pytest.approx(30, abs=1e-6)
    doc.undo()
    assert kit.volume(doc) == pytest.approx(before, **CLOSE)


def test_pushing_a_face_past_a_shallow_groove_leaves_the_ground_on_the_other_side(doc):
    kit.metric(doc)
    kit.extrude(doc, kit.sketch(doc, "XZ", ("PLINE", "0,0", "60,0", "60,20", "34,20", "30,16", "26,20", "0,20", "C")), 20)
    before = kit.volume(doc)
    built(kit.add(doc, "push_pull", {"distance": -8, "mode": "follow"}, {"faces": keys("F2:side:h256.s2")}))
    assert kit.volume(doc) == pytest.approx(before - 8 * (26 + 34) / 2 * 20, **CLOSE)


def test_a_step_with_a_hole_beside_a_tower_says_no_rather_than_cut_the_tower_away(doc):
    face = stepped(doc)
    built(kit.add(doc, "extrude_cut", {"end1": "through", "two": True, "end2": "through"}, of(drawn(doc, "XY", ("CIRCLE", "25,-10", "2")))))
    before = kit.volume(doc)
    assert before < 13900
    out = kit.add(doc, "push_pull", {"distance": -3, "mode": "follow"}, {"faces": face})
    assert out["state"]["status"] == "error"
    assert "other parts of the body" in out["state"]["message"]
    assert kit.volume(doc) == pytest.approx(before, **CLOSE)


def test_pushing_a_top_past_its_chamfer_still_gives_the_plain_lower_block(doc):
    block(doc)
    built(kit.add(doc, "chamfer", {"distance": 2}, {"edges": keys(edge(TOP, RIGHT))}))
    built(kit.add(doc, "push_pull", {"distance": -5, "mode": "follow"}, {"faces": keys(TOP)}))
    assert kit.volume(doc) == pytest.approx(20 * 20 * 15, **CLOSE)


def test_pulling_a_tapered_top_until_a_side_runs_out_keeps_a_lump_that_floats_above(doc):
    kit.metric(doc)
    out = kit.extrude(doc, kit.sketch(doc, "XY", ("PLINE", "0,0", "60,0", "60,37", "57,40", "0,40", "C")), 1, draft=45)
    base = kit.volume(doc)
    high = rect(doc, 200, 200, 210, 210, offset=50)
    built(kit.add(doc, "extrude", {"depth1": 10}, of(high)))
    top = "%s:cap:end" % out
    built(kit.add(doc, "push_pull", {"distance": 8, "mode": "follow"}, {"faces": keys(top)}))
    assert kit.volume(doc) > base + 1000 + 1000
    assert kit.extents(doc)[1][2] == pytest.approx(60, abs=1e-6)
    assert solids(doc) == [2]
