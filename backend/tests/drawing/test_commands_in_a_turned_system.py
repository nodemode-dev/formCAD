"""Commands that lay something level follow a turned coordinate system."""
import math

import pytest

from tests.drawing.test_coordinate_system import at, near, turned

THIRTY = math.radians(30)


def way(p, q):
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0])) % 90


def test_a_rectangle_lies_along_the_axes_also_the_next_one(doc):
    turned(doc)
    doc.type("RECTANG", "10,10", "40,30")
    v = [p["p"] for p in doc.only("lwpolyline")["vertices"]]
    assert all(any(near(p, at(*q)) for p in v) for q in ((10, 10), (40, 10), (40, 30), (10, 30)))
    doc.type("RECTANG", "0,0", "5,5")
    assert "Rotation" not in doc.output() and all(way(e["vertices"][0]["p"], e["vertices"][1]["p"]) == pytest.approx(30) for e in doc.entities("lwpolyline"))


def test_a_polygon_by_radius_has_a_level_side(doc):
    turned(doc)
    doc.type("POLYGON", "4", "0,0", "I", "10")
    v = [p["p"] for p in doc.only("lwpolyline")["vertices"]]
    assert way(v[0], v[1]) == pytest.approx(30)


def test_construction_lines_run_along_the_axes(doc):
    turned(doc)
    doc.type("XLINE", "H", "0,0", "")
    d = doc.only("xline")["direction"]
    assert math.degrees(math.atan2(d[1], d[0])) == pytest.approx(30)


def test_linear_dimensions_measure_along_the_axes(doc):
    turned(doc)
    doc.type("DIMLINEAR", "0,0", "40,30", "20,50")
    doc.type("DIMLINEAR", "0,0", "40,30", "60,15")
    doc.type("DIMLINEAR", "0,0", "40,30", "V", "20,60")
    assert [round(e["measurement"], 6) for e in doc.entities("dimension")] == [40, 30, 30]


def test_a_circle_is_measured_across_its_whole_width_in_any_direction(doc):
    h = doc.command("circle", center=[0, 0], radius=10)["result"]["handle"]
    doc.type("DIMLINEAR", "")
    doc.pick(handle=h, point=[10, 0])
    doc.type("V", "20,0")
    assert doc.only("dimension")["measurement"] == pytest.approx(20)


@pytest.mark.parametrize("ext", ["dxf", "dwg"])
def test_an_ordinate_dimension_reads_the_coordinate_and_keeps_it_in_a_file(doc, engine, tmp_path, ext):
    turned(doc)
    doc.type("DIMORDINATE", "12,7", "12,20")
    doc.type("DIMORDINATE", "12,7", "30,7")
    want = [12, 7]
    assert [e["measurement"] for e in doc.entities("dimension")] == pytest.approx(want)
    path = tmp_path / ("a." + ext)
    doc.post("/save", {"path": str(path)})
    other = engine.open_doc(path)
    back = other.entities("dimension")
    assert [e["measurement"] for e in back] == pytest.approx(want) and [e["rotation"] for e in back] == pytest.approx([THIRTY] * 2)


def test_text_clouds_and_arrays_lie_along_the_axes(doc):
    turned(doc)
    doc.type("MTEXT", "0,0", "50,-20", "Hello", "")
    assert doc.only("mtext")["rotation"] == pytest.approx(THIRTY)
    doc.type("REVCLOUD", "R", "0,0", "40,20")
    v = [p["p"] for p in doc.only("lwpolyline")["vertices"]]
    corners = [at(0, 0), at(40, 0), at(40, 20), at(0, 20)]
    assert all(min(math.dist(p[:2], c) for p in v) < 1e-6 for c in corners)
    doc.command("circle", center=[0, 0], radius=1)
    doc.type("-ARRAY", "L", "", "R", "1", "2", "10")
    a, b = (c["center"] for c in doc.entities("circle"))
    assert math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) == pytest.approx(30) and math.dist(a[:2], b[:2]) == pytest.approx(10)


@pytest.mark.parametrize("line", [("0,0", "0,10"), ("0,0", "10,0"), ("3,1", "9,4")])
@pytest.mark.parametrize("own", [False, True])
def test_a_mirrored_ordinate_dimension_keeps_its_number(doc, line, own):
    if own:
        turned(doc)
    doc.type("DIMORDINATE", "48,17", "X", "48,-9")
    doc.type("DIMORDINATE", "48,17", "Y", "70,17")
    doc.type("UCS", "W")
    doc.type("MIRROR", "ALL", "", *line, "Y")
    assert [e["measurement"] for e in doc.entities("dimension")] == pytest.approx([48, 17])


@pytest.mark.parametrize("answers, turn", [(("R", "0,0", "40,0", "70"), 70), (("R", "10", "0,30"), 80), (("R", "0,0", "30,30", "P", "0,0", "0,9"), 45), (("0,30",), 90), (("25",), 25)])
def test_rotate_reads_points_from_the_axis_as_it_reads_typed_angles(doc, answers, turn):
    turned(doc)
    doc.type("LINE", "0,0", "50,0", "")
    doc.type("ROTATE", "ALL", "", "0,0", *answers)
    e = doc.only("line")
    assert math.degrees(math.atan2(e["end"][1] - e["start"][1], e["end"][0] - e["start"][0])) == pytest.approx(30 + turn)


def test_hatch_lines_leader_texts_and_tables_follow_the_axes(doc):
    turned(doc)
    doc.type("RECTANG", "0,0", "50,50")
    doc.type("-HATCH", "P", "ANSI31", "1", "45", "25,25", "")
    assert math.degrees(doc.only("hatch")["pattern_angle"]) == pytest.approx(75)
    doc.type("LEADER", "100,0", "120,20", "", "Note", "")
    assert doc.only("mtext")["rotation"] == pytest.approx(THIRTY)
    a, b = doc.only("leader")["points"][-2:]
    assert way(a, b) == pytest.approx(30)
    doc.type("TABLE", "3", "2", "200,0")
    assert doc.only("table")["rotation"] == pytest.approx(THIRTY)


@pytest.mark.parametrize("ext", ["", "dxf"])
def test_level_texts_of_dimensions_and_centre_marks_follow_the_axes(doc, engine, tmp_path, ext):
    from app.automation import ops
    from app.dim import regen

    turned(doc)
    doc.set_var("DIMTIH", 1)
    doc.set_var("DIMTOH", 1)
    h = doc.command("circle", center=at(0, 0), radius=10)["result"]["handle"]
    doc.type("CENTERMARK", "L", "")
    assert sorted(round(way(e["start"], e["end"])) for e in doc.entities("line")) == [30, 30]
    doc.type("DIMRADIUS", "#%x" % h, "40,30")
    if ext:
        doc.post("/save", {"path": str(tmp_path / "a.dxf")})
        doc = engine.open_doc(tmp_path / "a.dxf")
    d = ops.document(doc.id)
    e, = [e for e in d.drawing.entities("model") if e.kind == "dimension"]
    assert regen.generate(d, e)[0].text_rot == pytest.approx(THIRTY)


def level(e):
    a, b = e["landing"], e["content_pos"]
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0]))


@pytest.mark.parametrize("tip, side", [((0, 0), 30), ((60, 0), -150)])
@pytest.mark.parametrize("ext", ["", "dxf"])
def test_a_multileader_follows_the_axes_and_keeps_it_in_a_file(doc, engine, tmp_path, tip, side, ext):
    turned(doc)
    doc.command("mleader", points=[at(*tip)[:2], at(30, 20)[:2]], text="Note")
    e = doc.only("mleader")
    if ext:
        doc.post("/save", {"path": str(tmp_path / "a.dxf")})
        e = engine.open_doc(tmp_path / "a.dxf").only("mleader")
    assert e["rotation"] == pytest.approx(THIRTY) and level(e) == pytest.approx(side)


def test_a_multileader_turns_and_is_mirrored_with_its_text_readable(doc):
    doc.command("mleader", points=[[0, 0], [30, 20]], text="Note")
    doc.type("ROTATE", "ALL", "", "0,0", "40")
    e = doc.only("mleader")
    assert math.degrees(e["rotation"]) == pytest.approx(40) and level(e) == pytest.approx(40)
    doc.type("MIRROR", "ALL", "", "0,0", "0,10", "Y")
    e = doc.only("mleader")
    assert math.degrees(e["rotation"]) == pytest.approx(-40) and level(e) == pytest.approx(140)


def test_quick_dimensions_start_at_the_same_point_as_in_the_world(doc):
    got = []
    for own in (False, True):
        if own:
            turned(doc)
        doc.type("RECTANG", "0,0", "50,30")
        doc.type("QDIM", "L", "", "25,60")
        e = doc.entities("dimension")[-1]
        got.append([[round(v, 6) for v in e[k][:2]] for k in ("p13", "p14")])
    assert all(near(p, at(*q)) for p, q in zip(got[1], got[0])), got
