import math

import pytest

pytestmark = pytest.mark.kernel
CLOSE = dict(rel=1e-9, abs=1e-9)
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}


def ok(doc, name, /, **args):
    out = doc.command(name, **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def pulled(doc, shape, depth) -> int:
    return ok(doc, "facedraw", plane=GROUND, shapes=[shape], pull=depth)["handle"]


def rect(x0, y0, x1, y1, z=0) -> dict:
    return {"type": "poly", "points": [[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]]}


def face(doc, handle, direction) -> int:
    best = None
    for pid in range(1, 60):
        r = doc.engine.raw("GET", doc.url("/direct/face/%d/%d" % (handle, pid)))
        f = r.json() if r.status_code == 200 else {}
        if f.get("normal") and sum(a * b for a, b in zip(f["normal"], direction)) > 0.999:
            reach = sum(a * b for a, b in zip(f["center"], direction))
            best = max(best or (reach, pid), (reach, pid))
    return best[1]


def on_face(doc, handle, direction) -> str:
    fid = doc.post("/part/sketch", {"face": {"pid": face(doc, handle, direction)}})["id"]
    doc.post("/part/sketch/%s/enter" % fid, {})
    return fid


def world(view, p) -> list:
    return [view["origin"][i] + p[0] * view["x"][i] + p[1] * view["y"][i] for i in range(3)]


def corners(view, key="outline") -> set:
    return {tuple(round(v, 9) + 0.0 for v in world(view, p)) for c in view[key] if c["t"] == "line" for p in c["p"]}


def test_the_outline_of_the_sketched_face_is_the_exact_edge_of_the_part(doc):
    doc.set_var("INSUNITS", 4)
    h = pulled(doc, rect(0.1, 0.2, 40.3, 30.7), 20)
    on_face(doc, h, [1, 0, 0])
    view = doc.get("/direct/backdrop")
    assert view["face"] and not view["held"]
    assert view["normal"] == pytest.approx([1, 0, 0])
    assert corners(view) == {(40.3, y, z) for y in (0.2, 30.7) for z in (0.0, 20.0)}
    assert len([c for c in view["curves"] if c["on"]]) == 4


def test_edges_above_and_below_the_face_come_with_their_depth_and_a_boss_gives_its_centre(doc):
    doc.set_var("INSUNITS", 1)
    h = pulled(doc, rect(0, 0, 4, 3), 2)
    top = face(doc, h, [0, 0, 1])
    drawn = ok(doc, "facedraw", body=h, face=top, shapes=[{"type": "circle", "c": [1.25, 1.5, 2], "r": 0.5}])
    ok(doc, "facepull", sketch=drawn["id"], at=[1.25, 1.5, 2], distance=0.75)
    fid = doc.post("/part/sketch", {"plane": "XY"})["id"]
    doc.post("/part/sketch/%s/enter" % fid, {})
    view = doc.get("/direct/backdrop")
    [ring] = [c for c in view["curves"] if c["t"] == "circle"]
    assert ring["c"] == pytest.approx([1.25, 1.5], **CLOSE) and ring["r"] == pytest.approx(0.5, **CLOSE)
    assert {round(p[2], 9) for p in ring["at"]} == {2.0, 2.75}
    lines = [c for c in view["curves"] if c["t"] == "line"]
    assert sum(math.dist(*c["p"]) for c in lines) == pytest.approx(2 * (4 + 3), **CLOSE)


def test_an_older_sketch_shows_the_part_as_it_was_before_the_later_features_and_changes_nothing(doc):
    doc.set_var("INSUNITS", 4)
    h = pulled(doc, rect(0, 0, 40, 30), 20)
    drawn = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[rect(10, 10, 20, 20, 20)])
    ok(doc, "facepull", sketch=drawn["id"], at=[15, 15, 20], distance=-20)
    before = doc.get("/part")
    doc.post("/part/sketch/%s/enter" % drawn["id"], {})
    view = doc.get("/direct/backdrop")
    assert view["held"]
    assert corners(view, "curves") == {(x, y, 20.0) for x in (0.0, 40.0) for y in (0.0, 30.0)}
    after = doc.get("/part")
    assert after["rollback"] is None and after["rev"] == before["rev"]
    assert [f["state"]["status"] for f in after["features"]] == [f["state"]["status"] for f in before["features"]]
    assert doc.get("/solids/%d/massprops" % h)["volume"] == pytest.approx(40 * 30 * 20 - 10 * 10 * 20)
