import numpy as np
import pytest

from tests.assembly.helpers import axis, flat, instances, matrix, plane, point, pose
from tests.solids import kit

pytestmark = pytest.mark.kernel


def put(top, path, at=(0, 0, 0), fixed=False):
    made = top.post("/assembly/components", {"path": str(path), "transform": flat(pose(None, at)), "fixed": fixed})
    return made.get("id") or made["component"]["id"]


def hinge(top, a, b):
    top.post("/mates", {"kind": "concentric", "refs": [axis(a, (100, 0, 0), (0, 0, 1)), axis(b, (0, 0, 0), (0, 0, 1))]})
    top.post("/mates", {"kind": "coincident", "refs": [plane(a, (0, 0, 5), (0, 0, 1)), plane(b, (0, 0, 0), (0, 0, -1))]})


def test_a_hinged_sub_assembly_in_inches_inside_one_in_millimetres_follows_the_hand_without_opening_its_hinge(docs, engine, tmp_path, kernel):
    bar = kit.metric(docs())
    kit.box(bar, 110, 10, 5)
    bar.save(str(tmp_path / "bar.fcad"))
    inner = engine.new_doc("inner", "assembly")
    inner.set_var("INSUNITS", 1)
    hinge(inner, put(inner, tmp_path / "bar.fcad", fixed=True), put(inner, tmp_path / "bar.fcad"))
    inner.save(str(tmp_path / "inner.fcad"))
    top = kit.metric(engine.new_doc("top", "assembly"))
    put(top, tmp_path / "inner.fcad", fixed=True)
    top.post("/assembly/flexible", {"component": "C1"})
    tip = point(instances(top)["C1/C2"]["world"], (100, 0, 0))
    top.post("/mates/drag", {"component": "C1/C2", "point": list(tip), "target": [100, 100, 5], "commit": True})
    arm = matrix(instances(top)["C1/C2"]["world"])
    assert np.allclose(point(arm, (0, 0, 0)), (100, 0, 5), atol=1e-6)
    assert np.allclose(point(arm, (100, 0, 0)), (100, 100, 5), atol=1e-3)
    for doc in (inner, top):
        engine.raw("POST", doc.url("/close"), json={"force": True})


def test_a_cover_follows_the_holes_of_the_plate_under_it_until_its_link_is_frozen(docs, engine, tmp_path, kernel):
    plate = kit.metric(docs())
    kit.box(plate, 100, 60, 10)
    kit.cut(plate, kit.sketch(plate, "XY", ("CIRCLE", "20,20", "4"), offset=10), 5, flip=True)
    plate.save(str(tmp_path / "plate.fcad"))
    cover = kit.metric(docs())
    kit.box(cover, 100, 60, 5)
    cover.save(str(tmp_path / "cover.fcad"))
    cover.close()
    top = kit.metric(engine.new_doc("", "assembly"))
    under, over = put(top, tmp_path / "plate.fcad", fixed=True), put(top, tmp_path / "cover.fcad", (0, 0, 40))
    top.save(str(tmp_path / "top.fcad"))

    top.post("/assembly/components/%s/edit-in-context" % over)
    part = docs.open(tmp_path / "cover.fcad")
    for face in range(8):
        got = engine.raw("POST", part.url("/assembly/context/links"), json={"key": under, "on": "face", "index": face, "take": "holes"})
        if got.status_code == 200:
            break
    points = lambda: [e["position"][:2] for e in part.entities("point")]
    assert points() == [pytest.approx([20, 20], abs=1e-9)]

    def shift(by):
        ring = next(e for e in plate.entities("circle"))
        sketch = [f for f in kit.tree(plate)["features"] if f["type"] == "sketch"][-1]["id"]
        plate.post("/part/sketch/%s/enter" % sketch)
        plate.type("MOVE")
        plate.select(handles=[ring["handle"]])
        plate.type("", "0,0", by)
        plate.post("/part/sketch/exit")
        plate.save()
        top.post("/assembly/components/%s/reload" % under)
        part.post("/assembly/context/links/update", {})

    shift("7,-3")
    assert points() == [pytest.approx([27, 17], abs=1e-9)]
    part.post("/assembly/context/links/freeze", {"frozen": True})
    shift("5,0")
    assert points() == [pytest.approx([27, 17], abs=1e-9)]
    engine.raw("POST", top.url("/close"), json={"force": True})
