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
