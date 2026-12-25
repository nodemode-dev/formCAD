import math

import pytest

from app.param import units
from tests.solids import kit

pytestmark = pytest.mark.kernel

NEAR = dict(rel=1e-7)


@pytest.fixture()
def part(doc):
    kit.metric(doc)
    return doc


def plane(doc, method, name=None, **params):
    return doc.command("refgeo", kind="plane", method=method, params=params, name=name)["result"]


def boxed_cut(doc, on, x0, y0, x1, y1, depth):
    doc.command("partsketch", plane=on)
    doc.type("RECTANG", "%g,%g" % (x0, y0), "%g,%g" % (x1, y1))
    doc.type("PARTSKETCHDONE")
    label = kit.tree(doc)["features"][-1]["label"]
    return kit.cut(doc, label, depth, flip=True)


def top_face(doc):
    fid = kit.tree(doc)["features"][1]["id"]
    from app.doc.service import service
    from app.part import store

    d = service.get(doc.id).drawing
    return {"body": store.tree(d)["body"], "face": store.tree(d)["names"]["%s:cap:end" % fid]}


def test_a_sketch_on_an_offset_plane_cuts_where_the_plane_lies(part):
    kit.box(part, 60, 40, 20)
    made = plane(part, "offset", plane="XY", distance=20)
    assert made["name"] == "Plane1" and made["geometry"]["origin"] == [0, 0, 20]
    fid = boxed_cut(part, "Plane1", 10, 10, 20, 20, 5)
    assert kit.status(part, fid) == "ok"
    assert kit.volume(part) == pytest.approx(60 * 40 * 20 - 10 * 10 * 5, **NEAR)


@pytest.mark.parametrize("source", [{"kind": "refgeo", "name": "Plane1"}, {"kind": "plane", "source": "refgeo", "name": "plane1"}])
def test_the_window_and_the_file_name_the_plane_in_their_own_ways(part, source):
    plane(part, "offset", plane="top", distance=7)
    part.post("/part/sketch", {"source": source})
    got = kit.tree(part)["features"][-1]
    assert got["state"]["status"] == "ok"
    assert got["refs"]["plane"]["name"] == "Plane1"


def test_a_plane_taken_from_a_face_moves_with_it_and_takes_its_sketch_along(part):
    box = kit.box(part, 60, 40, 20)
    plane(part, "offset", name="Under top", plane=top_face(part), distance=-4)
    boxed_cut(part, "Under top", 10, 10, 20, 20, 6)
    low = 10 * 10 * 6
    assert kit.volume(part) == pytest.approx(60 * 40 * 20 - low, **NEAR)
    part.command("featedit", id=box, params={"depth1": 30})
    z = [r for r in part.get("/refgeo")["items"] if r["name"] == "Under top"][0]["geometry"]["origin"][2]
    assert z == pytest.approx(26)
    assert kit.volume(part) == pytest.approx(60 * 40 * 30 - low, **NEAR)
    assert kit.centroid(part)[2] == pytest.approx((60 * 40 * 30 * 15 - low * 23) / (60 * 40 * 30 - low), **NEAR)
    part.undo()
    assert kit.volume(part) == pytest.approx(60 * 40 * 20 - low, **NEAR)


def test_a_cut_through_the_face_a_plane_came_from_does_not_shift_the_plane(part):
    kit.box(part, 60, 40, 20)
    plane(part, "face", name="Lid", **top_face(part))
    boxed_cut(part, "Lid", 5, 5, 15, 15, 5)
    before = kit.centroid(part)
    part.command("featforcerebuild")
    part.command("featforcerebuild")
    assert kit.centroid(part) == pytest.approx(before, **NEAR)
    rest = 60 * 40 * 20 - 500
    assert before[0] == pytest.approx((60 * 40 * 20 * 30 - 500 * 10) / rest, **NEAR)


def test_moving_renaming_and_deleting_a_plane_respects_what_stands_on_it(part):
    kit.box(part, 60, 40, 20)
    plane(part, "offset", plane="XY", distance=20)
    boxed_cut(part, "Plane1", 10, 10, 20, 20, 5)
    part.command("refgeo", action="edit", name="Plane1", params={"plane": "XY", "distance": 18})
    assert kit.volume(part) == pytest.approx(60 * 40 * 20 - 500, **NEAR)
    assert kit.centroid(part)[2] == pytest.approx((48000 * 10 - 500 * 15.5) / 47500, **NEAR)
    part.command("refgeo", action="edit", name="Plane1", new_name="Shelf")
    part.command("featforcerebuild")
    assert {f["state"]["status"] for f in kit.tree(part)["features"]} == {"ok"}
    said = part.command("refgeo", action="delete", name="Shelf")["error"]
    assert "Shelf is used by" in said


def test_a_boss_is_mirrored_about_a_named_plane_and_a_hole_repeated_about_an_axis(part):
    kit.box(part, 60, 40, 20)
    plane(part, "offset", name="Middle", plane="YZ", distance=30)
    kit.sketch(part, "XY", ("CIRCLE", "10,20", "3"), offset=20)
    hole = kit.cut(part, kit.tree(part)["features"][-1]["label"], 20, flip=True)
    part.command("featadd", type="mirror", seed=hole, plane="Middle")
    assert kit.volume(part) == pytest.approx(48000 - 2 * math.pi * 9 * 20, **NEAR)
    assert kit.centroid(part)[0] == pytest.approx(30, **NEAR)
    part.command("refgeo", action="edit", name="Middle", params={"plane": "YZ", "distance": 25})
    assert kit.centroid(part)[0] == pytest.approx((48000 * 30 - math.pi * 180 * (10 + 40)) / (48000 - 2 * math.pi * 180), **NEAR)


def test_a_plane_distance_may_be_a_parameter_and_follows_it(part):
    kit.box(part, 60, 40, 20)
    part.post("/parameters", {"name": "shelf", "expr": "15 mm"})
    assert plane(part, "offset", plane="XY", distance="shelf + 1")["geometry"]["origin"][2] == pytest.approx(16)
    boxed_cut(part, "Plane1", 10, 10, 20, 20, 5)
    part.put("/parameters/shelf", {"expr": "9 mm"})
    assert kit.centroid(part)[2] == pytest.approx((48000 * 10 - 500 * 7.5) / 47500, **NEAR)


def test_an_unknown_plane_is_refused_with_the_planes_there_are(part):
    plane(part, "offset", plane="XY", distance=5)
    said = part.command("partsketch", plane="Plane9")["error"]
    assert "Plane9" in said and "Plane1" in said
    assert kit.tree(part)["features"] == []


def test_the_part_code_alone_knows_reference_planes():
    import subprocess
    import sys

    code = "from app.part import tree, registry; import sys; assert 'refgeo' in registry.PLANE_SOURCES and 'app.routers.bodies' not in sys.modules"
    done = subprocess.run([sys.executable, "-c", code], cwd=units.__file__.rsplit("/app/", 1)[0], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
