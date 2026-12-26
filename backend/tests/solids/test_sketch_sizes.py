import math
import time

import pytest

from tests.support.engine import Refused


def start(doc):
    doc.type("PARTSKETCH", "XY")


def rows(doc):
    return doc.get("/constraints")["constraints"]


def sizes(doc):
    return {r["name"]: (r["type"], r["value"]) for r in doc.get("/parameters")["dimensional"]}


def state(doc):
    return doc.get("/constraintstatus", sketch="Sketch1")


def set_to(doc, name, value):
    return doc.put("/parameters/%s" % name, {"expr": str(value)})


def box(ent):
    pts = [v["p"] for v in ent["vertices"]]
    return [min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)]


def test_sizes_typed_while_drawing_become_dimensions_that_drive(doc):
    start(doc)
    doc.type("RECTANG", "0,0", "@120,80")
    assert sizes(doc) == {"d1": ("distance", 120), "d2": ("distance", 80)}
    assert state(doc)["status"] == "fully"
    set_to(doc, "d1", 150)
    assert box(doc.entities()[0]) == pytest.approx([0, 0, 150, 80], abs=1e-9)
    doc.type("CIRCLE", "30,30", "D", "12")
    doc.type("CIRCLE", "70,30", "7.5")
    assert sizes(doc)["dia1"] == ("diameter", 12) and sizes(doc)["rad1"] == ("radius", 7.5)
    doc.type("UNDO", "1")
    assert "rad1" not in sizes(doc)


def test_typed_lines_slots_and_polygons_keep_the_sizes_they_were_given(doc):
    start(doc)
    doc.type("LINE", "0,0", "@100,0", "@0,50", "@-60,0", "")
    got = [v for _k, v in sizes(doc).values()]
    assert got == [100, 50, 60] and state(doc)["status"] == "fully"
    doc.type("LINE", "200,0", "@40<30", "")
    doc.type("LINE", "200,60", "@30,12", "")
    named = list(sizes(doc).values())[3:]
    assert named == [("distance", 40), ("hdistance", 30), ("vdistance", 12)]
    doc.type("SLOT", "0,200", "@50,0", "8")
    assert list(sizes(doc).values())[-2:] == [("distance", 50), ("radius", 8)]
    before = len(sizes(doc))
    doc.type("POLYGON", "6", "300,200", "I", "20")
    assert len(sizes(doc)) == before + 1
    name = list(sizes(doc))[-1]
    set_to(doc, name, 30)
    hexagon = [e for e in doc.entities("lwpolyline")][-1]
    c = [sum(v["p"][k] for v in hexagon["vertices"]) / 6 for k in (0, 1)]
    assert [math.dist(v["p"][:2], c) for v in hexagon["vertices"]] == pytest.approx([30] * 6, abs=1e-7)


def test_points_from_the_pointer_and_shapes_outside_a_sketch_get_no_sizes(doc):
    doc.type("RECTANG", "0,0", "@20,10")
    assert not doc.get("/parameters")["dimensional"]
    start(doc)
    doc.type("RECTANG")
    doc.point(1.5, 2.25)
    doc.point(41.5, 32.25)
    doc.type("LINE", "100,0")
    doc.type("@33.123456789<21.7654321", "")
    assert not sizes(doc)
    doc.command("constraintsettings", sketch_dims=0)
    doc.type("CIRCLE", "0,0", "5")
    assert not sizes(doc)
    doc.command("constraintsettings", sketch_dims=1)
    doc.type("SKETCHRELATIONS", "Skip", "CIRCLE", "0,50", "5")
    assert not sizes(doc)


def test_the_rest_of_a_plate_is_sized_in_one_step_and_every_size_drives(doc):
    start(doc)
    doc.type("RECTANG")
    doc.point(0, 0)
    doc.point(120, 80)
    plate = doc.entities()[0]["handle"]
    doc.type("FILLET", "R", "10", "P")
    doc.pick(handle=plate, point=[60, 0])
    for x, y in ((20, 20), (100, 20), (100, 60), (20, 60)):
        doc.type("CIRCLE")
        doc.point(x, y)
        doc.point(x + 5, y)
    shapes = doc.entities()
    assert state(doc)["dof"] == 14
    began = time.perf_counter()
    res = doc.command("sketchdefine")["result"]
    assert time.perf_counter() - began < 6
    assert res["status"] == "fully" and res["before"] == 14 and state(doc)["status"] == "fully"
    assert len(res["dimensions"]) == 7 and not state(doc)["redundant"]
    for a, b in zip(shapes, doc.entities()):
        for k in ("center", "radius"):
            if k in a:
                assert a[k] == pytest.approx(b[k], abs=1e-7)
    dims = sizes(doc)
    hole = next(n for n, (k, _v) in dims.items() if k == "diameter")
    wide = next(n for n, (_k, v) in dims.items() if v == 120)
    set_to(doc, hole, 8)
    set_to(doc, wide, 140)
    assert [c["radius"] for c in doc.entities("circle")] == pytest.approx([4] * 4)
    outline = doc.entities("lwpolyline")[0]
    assert box(outline) == pytest.approx([0, 0, 140, 80], abs=1e-7)
    assert sorted(abs(v["bulge"]) for v in outline["vertices"])[4:] == pytest.approx([math.tan(math.pi / 8)] * 4)
    doc.type("UNDO", "3")
    assert state(doc)["dof"] == 14


def test_slanted_loose_lines_and_arcs_are_defined_too(doc):
    start(doc)
    for a, b in (((10, 5), (43.25, 30.5)), ((43.25, 30.5), (80, 12)), ((90, 90), (130, 70))):
        doc.type("LINE")
        doc.point(*a)
        doc.point(*b)
        doc.enter()
    doc.type("ARC")
    for p in ((0, 100), (20, 120), (40, 100)):
        doc.point(*p)
    before = [(e.get("start"), e.get("end"), e.get("center")) for e in doc.entities()]
    res = doc.command("sketchdefine")["result"]
    assert res["dof"] == 0 and state(doc)["status"] == "fully"
    for a, b in zip(before, [(e.get("start"), e.get("end"), e.get("center")) for e in doc.entities()]):
        assert [v for p in a if p for v in p] == pytest.approx([v for p in b if p for v in p], abs=1e-6)
    assert doc.command("sketchdefine")["result"]["dimensions"] == []


def test_text_and_conditions_drive_a_size(doc):
    start(doc)
    doc.type("CIRCLE", "0,0", "5")
    doc.post("/parameters", {"name": "screw", "expr": '"M8"'})
    doc.post("/parameters", {"name": "hole", "expr": 'if(screw = "M8", 9, if(screw = "M10", 11, 7))'})
    set_to(doc, "rad1", "hole / 2")
    assert doc.entities("circle")[0]["radius"] == pytest.approx(4.5)
    doc.put("/parameters/screw", {"expr": '"m10"'})
    assert doc.entities("circle")[0]["radius"] == pytest.approx(5.5)
    listed = {r["name"]: r["shown"] for r in doc.get("/parameters")["user"]}
    assert listed == {"screw": "m10", "hole": "11.0000"}
    with pytest.raises(Refused, match="is text"):
        set_to(doc, "rad1", "screw * 2")
    doc.type("PARAMETERS", "Set", "n", "and(hole > 10, 2 <= 3) + max(1, 2, 7) + mod(17, 5) + roundto(12.3, 5)")
    assert doc.get("/parameters")["user"][-1]["value"] == 1 + 7 + 2 + 10


def test_the_status_line_speaks_of_the_open_sketch(doc):
    start(doc)
    doc.type("RECTANG")
    doc.point(0, 0)
    doc.point(50, 30)
    doc.type("CIRCLE")
    doc.point(20, 10)
    doc.point(24, 10)
    said = doc.type("CONSTRAINTSTATUS")["history"]
    assert "Degrees of freedom: 5, under." in said
    free = [s for s in said if "can still move in" in s]
    assert [s.split()[0] for s in free] == ["Polyline", "Circle"] and "in 3 ways" in free[1]


def test_a_new_size_for_a_sized_circle_changes_its_dimension_and_one_too_many_is_a_reference(doc):
    start(doc)
    doc.type("CIRCLE", "0,0", "6")
    h = doc.handles()[0]
    doc.type("SKETCHDIM")
    doc.pick(handle=h, point=[6, 0])
    doc.enter()
    doc.type("20")
    assert doc.entities()[0]["radius"] == pytest.approx(10) and sizes(doc) == {"rad1": ("radius", 10)}
    doc.type("RECTANG", "50,0", "@30,20")
    plate = doc.handles()[-1]
    doc.type("SKETCHDIM")
    doc.pick(handle=plate, point=[65, 0])
    doc.pick(handle=plate, point=[65, 20])
    doc.type("25")
    rec = doc.get("/parameters")["dimensional"][-1]
    assert rec["driving"] is False and rec["value"] == pytest.approx(20)
    set_to(doc, "d2", 28)
    assert doc.get("/parameters")["dimensional"][-1]["value"] == pytest.approx(28)


def test_the_labels_stand_beside_the_shape_with_the_points_they_measure(doc):
    start(doc)
    doc.type("RECTANG", "0,0", "@120,80")
    doc.type("CIRCLE", "30,20", "5")
    doc.command("sketchdefine")
    dims = [d for rows in doc.get("/constraintbar")["dims"].values() for d in rows]
    by = {d["name"]: d for d in dims}
    wide = by["d1"]
    assert wide["a"] == [0, 0] and wide["b"] == [120, 0] and wide["p"][1] < 0
    assert by["d2"]["p"][0] > 120 or by["d2"]["p"][0] < 0
    assert by["rad1"]["c"][:2] == [30, 20] and math.dist(by["rad1"]["a"], [30, 20]) == pytest.approx(5)
    for d in dims:
        if "u" in d:
            assert abs(sum((d["b"][k] - d["a"][k]) * d["u"][k] for k in (0, 1))) == pytest.approx(d["value"], abs=1e-6)
    below = sorted(d["p"][1] for d in dims if "u" in d and d["u"][1] == 0)
    assert len(set(below)) == len(below)


def test_dragging_a_sized_plate_moves_nothing_and_a_free_one_keeps_its_shape_and_answers_quickly(doc):
    start(doc)
    doc.type("RECTANG", "0,0", "@120,80")
    plate = doc.handles()[0]
    doc.type("FILLET", "R", "10", "P")
    doc.pick(handle=plate, point=[60, 0])
    for k in range(12):
        doc.type("CIRCLE", "%d,%d" % (20 + 7 * k, 40), "2")
    doc.post("/grip", {"handle": plate, "grip": "v2", "to": [150, 120]})
    assert box(doc.entities("lwpolyline")[0]) == pytest.approx([0, 0, 120, 80], abs=1e-6)
    doc.put("/parameters/d1", {"driving": False})
    doc.put("/parameters/d2", {"driving": False})
    began = time.perf_counter()
    for x, y in ((140, 90), (90, 60), (30, 25), (200, 150)):
        grip = min(range(8), key=lambda i: -sum(doc.entities("lwpolyline")[0]["vertices"][i]["p"][:2]))
        doc.post("/grip", {"handle": plate, "grip": "v%d" % grip, "to": [x, y]})
        e = doc.entities("lwpolyline")[0]
        assert [abs(v["bulge"]) for v in e["vertices"]].count(0) == 4
        assert sorted(abs(v["bulge"]) for v in e["vertices"])[4:] == pytest.approx([math.tan(math.pi / 8)] * 4, abs=1e-7)
        assert box(e)[:2] == pytest.approx([0, 0], abs=1e-6)
    assert time.perf_counter() - began < 4
    assert box(doc.entities("lwpolyline")[0])[2] > 150


def test_sizes_text_and_conditions_are_still_there_after_saving_and_opening(doc, engine, tmp_path):
    start(doc)
    doc.type("RECTANG", "0,0", "@120,80")
    doc.post("/parameters", {"name": "size", "expr": '"large"'})
    set_to(doc, "d1", 'if(size = "large", 120, 60)')
    doc.type("PARTSKETCHDONE")
    doc.save(tmp_path / "plate.fcad")
    doc.close()
    again = engine.open_doc(tmp_path / "plate.fcad")
    assert [r["value"] for r in again.get("/parameters")["dimensional"]] == [120, 80]
    again.put("/parameters/size", {"expr": '"small"'})
    assert [r["value"] for r in again.get("/parameters")["dimensional"]] == [60, 80]
    wide = next(d for rows in again.get("/constraintbar")["dims"].values() for d in rows if d["name"] == "d1")
    assert wide["b"][0] - wide["a"][0] == pytest.approx(60, abs=1e-9)
    again.close()
