"""Building projects of other programs. The records are written here by hand, in the fields and units (feet) of the format;
the container around them is covered by test_files_of_other_programs."""

import numpy as np
import pytest

from tests.support.dxf import Dxf

FOOT = 304.8
LEVEL, UPPER, KIND, FAMILY, SASH, WALL, OTHER, WINDOW = 11, 12, 21, 22, 23, 31, 32, 33
WINDOWS = -2000014


class Record(dict):
    def __init__(self, kind, **fields):
        super().__init__(fields)
        self.kind = kind
        self.num = 0


class Picture:
    def __init__(self, *solids):
        self.meshes = [((0, -1), -1, np.asarray(v, float) / FOOT, np.asarray(t)) for v, t in solids]
        self.places = []
        self.failed = 0


def block(x0, x1, y0, y1, z0, z1, top=None):
    """A box, or with `top` one whose upper face has another depth."""
    a, b = top or (y0, y1)
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, a, z1), (x1, a, z1), (x1, b, z1), (x0, b, z1)]
    t = [(0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return v, t


def pierced(x0, x1, y0, y1, z0, z1, a, b, c, d):
    """A box with a rectangular hole from front to back, from a to b along x and from c to d in height."""
    v = [p for y in (y0, y1) for p in ((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1), (a, y, c), (b, y, c), (b, y, d), (a, y, d))]
    t = []
    for i in range(4):
        j = (i + 1) % 4
        for q in ((i, j, 4 + j, 4 + i), (8 + j, 8 + i, 12 + i, 12 + j), (j, i, 8 + i, 8 + j), (4 + i, 4 + j, 12 + j, 12 + i)):
            t += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
    return v, t


def numbers(**by):
    return {"m_paramSet": [{"m_paramId": int(k[1:]) * -1, "m_value": v} for k, v in by.items()]}


def wall(x0, y, x1, mark, height=2800.0):
    """A wall from left to right on the level, drawn along its middle line."""
    line = Record("GLine", m_origin=[x0 / FOOT, y / FOOT, 0.0], m_dirVec=[1.0, 0.0, 0.0], m_endParams=[0.0, (x1 - x0) / FOOT])
    return Record("SWall", m_pCurveDriver={"m_pCrv": line}, m_symbolId=KIND, m_assocLevelId=LEVEL, m_wallCrossSection=1, m_isFlipped=0, m_upToLevelId=-1,
                  m_pParamValueSetDouble=numbers(p1001105=height / FOOT, p1001108=0.0), m_pParamValueSetAString=numbers(p1001203=mark))


def window(host, x, y, sill, width, height):
    """A window whose family cuts a rectangle around its own origin."""
    corners = [(-width / 2, 0), (width / 2, 0), (width / 2, height), (-width / 2, height)]
    sides = [(np.array([a[0], 0, a[1]]) / FOOT, np.array([b[0] - a[0], 0, b[1] - a[1]]) / FOOT) for a, b in zip(corners, corners[1:] + corners[:1])]
    loop = [Record("GLine", m_origin=list(o), m_dirVec=list(d / np.linalg.norm(d)), m_endParams=[0.0, float(np.linalg.norm(d))]) for o, d in sides]
    sash = Record("FamilySymbol", m_symbolInfo={"m_name": "Fixed 1200"}, m_familyId=FAMILY, m_pCutLoops=[{"m_curves": loop}])
    placed = Record("FamilyInstance", m_hostId=host, m_symbolId=SASH, m_assocLevelId=LEVEL, m_pParamValueSetAString=numbers(p1001203="W1"),
                    m_pInstanceInfo={"m_symbolId": SASH, "m_Trf": {"m_3x3": np.eye(3).tolist(), "m_or": [x / FOOT, y / FOOT, sill / FOOT]}})
    return {SASH: sash, FAMILY: Record("Family", m_name="Casement", m_categoryId=WINDOWS)}, placed


@pytest.fixture()
def project(engine, tmp_path, monkeypatch):
    """Opens a project that holds the given walls, each with its record and its stored shape."""
    from app.interchange.revit import bring, read

    def make(walls, more=None):
        kind = Record("BasicWallType", m_symbolInfo={"m_name": "Brick and block"}, m_pCompoundStructure={"m_layers": [
            {"m_layerWidth": 100.0 / FOOT, "m_layerFunction": 4, "m_materialId": 41}, {"m_layerWidth": 200.0 / FOOT, "m_layerFunction": 1, "m_materialId": 42}]})
        records = {LEVEL: Record("Level"), UPPER: Record("Level"), KIND: kind, **(more or {}), **{n: r for n, (r, _p) in walls.items()}}

        class Reader:
            def __init__(self, _store):
                self.model = m = read.Model()
                m.levels = {LEVEL: ("Ground", 0.0), UPPER: ("First", 3000.0 / FOOT)}
                m.materials = {41: ("Brick", (150, 60, 40)), 42: ("Block", (180, 180, 180))}
                for n, (r, parts) in walls.items():
                    e = m.elements[n] = read.Element(n, r.kind, r.kind)
                    e.parts = parts
                self.raw = {n: (n, 0, 0, r.kind) for n, r in records.items()}
                self.own = {n: r.kind for n, r in records.items()}
                self.index, self.dec = {}, self

            def run(self):
                return self.model

            def lineage(self, name):
                return (name, "Symbol", "Element") if name in ("BasicWallType", "FamilySymbol") else (name, "Element")

            def loose(self, n, *_rest):
                return records[n]

        monkeypatch.setattr(bring, "Store", lambda path: None)
        monkeypatch.setattr(read, "Reader", Reader)
        monkeypatch.setattr(read, "file_info", lambda store: {})
        monkeypatch.setattr(read, "preview", lambda store: b"")
        path = tmp_path / "house.rvt"
        path.write_bytes(b"-")
        doc = engine.open_doc(path)
        opened.append(doc)
        return doc

    opened = []
    yield make
    for doc in opened:
        engine.raw("POST", doc.url("/close"), json={"force": True})


def elements(doc):
    """What the building holds, by the mark that the file gives it, with the data the properties panel shows."""
    rows = doc.get("/building")["elements"]
    told = doc.post("/bim/models/B/props", {"ids": [e["id"] for e in rows]})["elements"]
    return {p["psets"]["Parameters"]["Mark"]: {**e, **{k: p[k] for k in ("psets", "qtos")}} for e, p in zip(rows, told)}


def litres(e):
    return e["qtos"]["FormCAD_Volume"]["Volume_m3"] * 1000.0


def test_a_plain_wall_with_a_window_opens_as_editable_elements_with_layers_and_parameters(project):
    more, sash = window(WALL, 2000, 0, 900, 1200, 1400)
    doc = project({WALL: (wall(0, 0, 5000, "A1"), Picture(pierced(0, 5000, -150, 150, 0, 2800, 1400, 2600, 900, 2300))),
                   WINDOW: (sash, Picture(block(1400, 2600, -40, 40, 900, 2300)))}, more)
    assert doc.summary["kind"] == "bim"
    assert [(st["name"], st["elevation"]) for st in doc.get("/building")["storeys"]] == [("Ground", 0.0), ("First", 3000.0)]
    got = elements(doc)
    host, sash = got["A1"], got["W1"]
    assert (host["kind"], sash["kind"], sash["host"]) == ("wall", "window", host["id"])
    assert host["psets"]["Parameters"]["Unconnected Height (mm)"] == 2800.0
    assert host["qtos"]["Type"]["layers"] == "Brick 100 | Block 200"
    assert (sash["psets"]["Element"]["Family"], sash["psets"]["Element"]["Type"]) == ("Casement", "Fixed 1200")
    assert litres(host) == pytest.approx((5.0 * 2.8 - 1.2 * 1.4) * 0.3 * 1000.0, abs=0.1)
    doc.patch("/building/elements/%s" % host["id"], {"height": 3500})
    assert litres(elements(doc)["A1"]) == pytest.approx((5.0 * 3.5 - 1.2 * 1.4) * 0.3 * 1000.0, abs=0.1)


def test_a_wall_of_another_shape_keeps_its_stored_shape_and_data_through_saving(project, engine, tmp_path):
    doc = project({WALL: (wall(0, 0, 5000, "A1"), Picture(block(0, 5000, -150, 150, 0, 2800))),
                   OTHER: (wall(0, 9000, 4000, "B7"), Picture(block(0, 4000, 8850, 9150, 0, 2800, top=(8850, 9000))))})
    assert {k: e["kind"] for k, e in elements(doc).items()} == {"A1": "wall", "B7": "freeform"}
    path = tmp_path / "house.fcad"
    doc.post("/save", {"path": str(path)})
    doc.post("/close", {"force": True})
    again = engine.open_doc(path)
    try:
        kept = elements(again)["B7"]
        assert litres(kept) == pytest.approx((0.3 + 0.15) / 2.0 * 2.8 * 4.0 * 1000.0, abs=0.1)
        assert (kept["psets"]["Element"]["Category"], kept["psets"]["Element"]["Level"]) == ("Walls", "Ground")
        assert kept["psets"]["Layers"] == {"1 Brick": "100 mm, finish", "2 Block": "200 mm, structure"}
    finally:
        again.post("/close", {"force": True})


def test_a_wall_with_damaged_numbers_does_not_cost_the_others(project):
    v, t = block(0, 4000, 8850, 9150, 0, 2800)
    v[3] = (float("nan"), 1e300, 0)
    doc = project({WALL: (wall(0, 0, 5000, "A1"), Picture(block(0, 5000, -150, 150, 0, 2800))), OTHER: (wall(0, 9000, float("inf"), "B7"), Picture((v, t)))})
    got = elements(doc)
    assert list(got) == ["A1"] and got["A1"]["kind"] == "wall"
    assert litres(got["A1"]) == pytest.approx(5.0 * 2.8 * 0.3 * 1000.0, abs=0.1)


def test_a_plan_through_an_open_shape_shows_its_outline_and_no_edges_of_its_triangles(project, tmp_path):
    v, t = block(0, 4000, 0, 300, 0, 2800, top=(0, 150))
    doc = project({WALL: (wall(0, 150, 4000, "C3"), Picture((v, t[2:])))})
    assert elements(doc)["C3"]["kind"] == "freeform"
    view = doc.post("/sheets/views", {"type": "plan", "storey": "L0"})["result"]["id"]
    doc.patch("/sheets/views/%s" % view, {"dims": False, "grids": False, "cut": 1400})
    sheet = doc.post("/sheets/layout", {"views": [view], "paper": "A1"})["result"][0]["id"]
    path = doc.post("/sheets/publish", {"format": "dxf", "path": str(tmp_path / "out"), "sheets": [sheet]})["files"][0]
    lines = {layer: [e.points() for e in Dxf.read(path).entities("LWPOLYLINE") if e.layer == layer] for layer in ("A-CUT", "A-BEYOND")}
    cut = np.concatenate(lines["A-CUT"])
    assert np.ptp(cut, axis=0) == pytest.approx([40.0, 2.25], abs=0.002)
    assert lines["A-BEYOND"]
    for p, q in ((p, q) for line in lines["A-CUT"] + lines["A-BEYOND"] for p, q in zip(line, line[1:])):
        assert min(abs(p[0] - q[0]), abs(p[1] - q[1])) < 0.002
