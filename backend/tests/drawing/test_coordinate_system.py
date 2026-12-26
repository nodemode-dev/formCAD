import math

import pytest

from tests.support import geometry

C, S = math.cos(math.radians(30)), math.sin(math.radians(30))


def at(x, y, ox=100.0, oy=50.0):
    return [ox + x * C - y * S, oy + x * S + y * C]


def near(p, q):
    return geometry.close(p[0], q[0]) and geometry.close(p[1], q[1])


def turned(doc):
    doc.type("UCS", "100,50", "@10<30", "")
    assert doc.idle() and not doc.error()


def test_typed_points_and_angles_are_read_in_the_coordinate_system(doc):
    turned(doc)
    doc.type("LINE", "10,20", "@30,0", "@10<90", "*5,5", "")
    a, b, c = doc.entities("line")
    assert near(a["start"], at(10, 20)) and near(a["end"], at(40, 20))
    assert near(b["end"], at(40, 30)) and near(c["end"], [5, 5])


def test_points_from_the_window_stay_where_they_were_clicked(doc):
    turned(doc)
    doc.type("LINE")
    doc.point(7, 8)
    doc.point(20, 9)
    doc.enter()
    line = doc.only("line")
    assert near(line["start"], [7, 8]) and near(line["end"], [20, 9])


def test_reports_are_given_in_the_coordinate_system(doc):
    turned(doc)
    doc.type("ID", "12,3")
    assert "X = 12.0000  Y = 3.0000  Z = 0.0000" in doc.output()
    doc.type("DIST", "0,0", "10,0")
    text = "\n".join(doc.output())
    assert "Distance = 10.0000" in text and "Plane = 0," in text and "Delta X = 10.0000" in text


def test_the_grid_and_ortho_direction_follow_and_undo_brings_all_back(doc):
    turned(doc)
    doc.type("GETVAR", "SNAPANG")
    assert "SNAPANG = 30" in doc.output()[-1]
    doc.type("U")
    assert doc.state()["ucs"]["world"]
    doc.type("GETVAR", "SNAPANG")
    assert doc.output()[-1].split("=")[1].strip() in ("0", "0.0")


def test_named_systems_are_saved_restored_listed_deleted_and_kept_in_the_file(doc, engine, tmp_path):
    turned(doc)
    doc.type("UCS", "Save", "ramp")
    doc.type("UCS", "")
    assert doc.state()["ucs"]["world"]
    doc.type("UCS", "Restore", "RAMP")
    path = str(tmp_path / "u.fcad")
    doc.post("/save", {"path": path})
    back = engine.open_doc(path)
    got = back.state()["ucs"]
    assert got["name"] == "ramp" and geometry.close(got["angle"], 30.0) and near(got["origin"], [100, 50])
    back.type("UCS", "P")
    back.type("UCS", "D", "ramp")
    back.type("UCS", "R", "ramp")
    assert "Cannot find" in back.error()


def test_previous_z_and_object(doc):
    doc.type("LINE", "10,10", "10,40", "")
    h = doc.only("line")["handle"]
    doc.type("UCS", "Z", "90")
    assert geometry.close(doc.state()["ucs"]["angle"], 90.0)
    doc.type("UCS", "")
    doc.type("UCS", "P")
    assert geometry.close(doc.state()["ucs"]["angle"], 90.0)
    doc.type("UCS", "OB")
    doc.pick(handle=h, point=[10, 35])
    u = doc.state()["ucs"]
    assert near(u["origin"], [10, 40]) and geometry.close(abs(u["angle"]), 90.0)
    doc.type("UCS", "X")
    assert "level" in doc.error() and doc.idle()


def test_point_filters_and_text_angle_use_the_axes(doc):
    turned(doc)
    doc.type("LINE", ".X", "10,99", "77,5", "@1,0", "")
    assert near(doc.only("line")["start"], at(10, 5))
    doc.type("TEXT", "0,0", "2", "0", "abc", "")
    assert geometry.close(doc.only("text")["rotation"], math.radians(30))


@pytest.mark.parametrize("args,angle", [({"origin": [1, 2], "angle": 45}, 45), ({"origin": [0, 0], "x_point": [0, 3]}, 90), ({"action": "world"}, 0)])
def test_the_command_runs_with_values(doc, args, angle):
    doc.command("ucs", **args)
    assert geometry.close(doc.last["result"]["angle"], angle)


def test_plan_shows_the_whole_drawing(doc):
    doc.type("LINE", "1000,1000", "1200,1100", "")
    doc.type("PLAN", "W")
    view = doc.snapshot()["view"]
    assert geometry.close(view["center"][0], 1100) and view["height"] >= 100
