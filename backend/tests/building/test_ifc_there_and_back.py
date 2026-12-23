import struct

import numpy as np
import pytest

pytestmark = pytest.mark.bim
BOX = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def house(doc):
    doc.post("/building/storeys", {"name": "Upper", "elevation": 3200, "height": 2800})
    walls = [add(doc, kind="wall", start=a, end=b, thickness=300, height=3000, name="Wall %d" % i) for i, (a, b) in enumerate(zip(BOX, BOX[1:] + BOX[:1]))]
    add(doc, kind="door", host=walls[0], at=2000, width=1000, height=2100)
    add(doc, kind="window", host=walls[2], at=5000, width=1500, height=1200, sill=900)
    add(doc, kind="slab", outline=BOX, thickness=200, offset=-200)
    add(doc, kind="column", at=[5000, 4000], height=3000, profile={"kind": "rect", "w": 300, "d": 300})
    doc.post("/building/spaces", {"storey": "L0"})
    return walls


def parts(doc, model):
    raw = doc.engine.call("GET", doc.url("/bim/models/%s/mesh" % model)).content
    _magic, _v, nv, nt, ne, ov, ot, os_, on, _oc = struct.unpack_from("<10I", raw)
    V = np.frombuffer(raw, np.float32, nv * 3, ov).reshape(-1, 3).astype(float) / 1000.0
    T = np.frombuffer(raw, np.uint32, nt * 3, ot).reshape(-1, 3)
    starts, counts = np.frombuffer(raw, np.uint32, ne, os_), np.frombuffer(raw, np.uint32, ne, on)
    rows = doc.get("/bim/models/%s/elements" % model)["elements"]
    out: dict = {}
    for row, s, n in zip(rows, starts, counts):
        a, b, c = (V[T[s:s + n, k]] - V[T[s, 0]] for k in range(3))
        out.setdefault(row["class"], []).append(float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6.0)
    return {k: sorted(v) for k, v in out.items()}


def given(docs, tmp_path, schema="IFC4"):
    source, target = docs(), docs()
    house(source)
    path = tmp_path / "house.ifc"
    source.post("/building/export", {"path": str(path), "schema_name": schema})
    model = target.post("/bim/models", {"path": str(path)})["result"]
    return target, model


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_a_written_building_opens_with_its_elements_and_their_volumes(docs, tmp_path, schema):
    target, model = given(docs, tmp_path, schema)
    got = parts(target, model["model"]["id"])
    walls = [v for k, v in got.items() if k.startswith("IfcWall")][0]
    skin = (10.3 * 8.3 - 9.7 * 7.7) * 3.0
    assert len(walls) == 4 and sum(walls) == pytest.approx(skin - 0.3 * (1.0 * 2.1 + 1.5 * 1.2), abs=0.002)
    assert got["IfcSlab"] == pytest.approx([16.0], abs=0.001)
    assert got["IfcColumn"] == pytest.approx([0.27], abs=0.001)
    assert len(got["IfcDoor"]) == len(got["IfcWindow"]) == 1


def test_a_written_building_keeps_storeys_rooms_and_names(docs, tmp_path):
    target, model = given(docs, tmp_path)
    assert [s["name"] for s in model["summary"]["storeys"]] == ["Level 0", "Upper"]
    counts = model["summary"]["counts"]
    assert counts["IfcSpace"] == 1 and counts["IfcOpeningElement"] == 2
    ids = {e["class"]: e for e in target.get("/bim/models/%s/elements" % model["model"]["id"])["elements"]}
    wall = target.post("/bim/models/%s/props" % model["model"]["id"], {"ids": [next(e["guid"] for k, e in ids.items() if k.startswith("IfcWall"))]})["elements"][0]
    assert wall["name"].startswith("Wall ")


def test_an_ifc_building_becomes_walls_that_can_be_edited(docs, tmp_path):
    target, model = given(docs, tmp_path)
    target.post("/bim/models/%s/to-building" % model["model"]["id"], {})
    kinds = sorted(e["kind"] for e in target.get("/building")["elements"])
    assert kinds == ["column", "door", "slab", "space", "wall", "wall", "wall", "wall", "window"]
    rows = target.get("/building/schedules/wall")["rows"]
    assert sorted((r["cells"][2], r["cells"][3], r["cells"][4]) for r in rows) == [(8.0, 300.0, 3000.0)] * 2 + [(10.0, 300.0, 3000.0)] * 2


def test_a_body_whose_faces_look_both_ways_comes_in_closed_with_its_true_volume(bim, tmp_path):
    model = bim.call("create", {"schema": "IFC4"})["model"]
    corners = [[0, 0, 0], [2000, 0, 0], [2000, 1000, 0], [0, 1000, 0], [0, 0, 500], [2000, 0, 500], [2000, 1000, 500], [0, 1000, 500]]
    faces = [[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7], [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5], [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7]]
    try:
        bim.call("add_proxy", {"model": model, "name": "mixed", "mesh": {"verts": corners, "tris": [f[::-1] if i % 3 else f for i, f in enumerate(faces)]}})
        made = bim.call("geometry", {"model": model, "out": str(tmp_path / "a.npz")})
        z = np.load(tmp_path / "a.npz")
        V, T = z["verts"], z["tris"]
        a, b, c = (V[T[:, k]] for k in range(3))
        assert made["elements"] == 1 and made["triangles"] == 12
        assert float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum()) / 6e9 == pytest.approx(1.0, rel=1e-6)
    finally:
        bim.call("close", {"model": model})
