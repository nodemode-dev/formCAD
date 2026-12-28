"""An IFC model of another program made editable, and written again: what its elements carry stays with them."""
import pytest

from tests.building import ifc_files as F

pytestmark = pytest.mark.bim


def take(doc, mid):
    """The to-building step: the model read with all it carries, then adopted."""
    from app.bim import carry, store
    from app.building import model as M
    from app.doc.service import service

    held = service.get(doc.id)
    data = carry.native(store.header(held.drawing), doc.id, store.model(store.header(held.drawing), mid))
    h = M.header(held.drawing)
    out = carry.adopt(h, data)
    M.save(held.drawing, h)
    return h, out


def open_model(doc, path) -> str:
    return doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]


def older(monkeypatch):
    """A BIM worker that cannot read IFC2X3 into elements, as the published one answers."""
    from app.services import bim

    real, schemas = bim._ask, {}

    def ask(method, params=None, timeout=300.0):
        params = params or {}
        if method == "native" and schemas.get(params["model"]) == "IFC2X3":
            raise bim.BimError("Entity with name 'IfcSanitaryTerminal' not found in schema 'IFC2X3'")
        got = real(method, params, timeout)
        if method == "open":
            schemas[got["model"]] = got["schema"]
        if method == "moved":
            schemas[got["model"]] = schemas.get(params["model"])
        return got

    monkeypatch.setattr(bim, "_ask", ask)
    return schemas


ITEMS = [
    {"cls": "IfcWall", "name": "South", "at": (0, 0, 0), "size": (6000, 300, 3000), "psets": {"Pset_WallCommon": {"IsExternal": True, "FireRating": "REI 90"}, "Site notes": {"Crew": "B7"}}},
    {"cls": "IfcWall", "name": "North", "at": (0, 4000, 0), "size": (6000, 200, 3000)},
    {"cls": "IfcSlab", "name": "Floor", "at": (0, 0, -200), "size": (6000, 4200, 200)},
    {"cls": "IfcColumn", "name": "Post", "at": (3000, 2000, 0), "size": (300, 400, 3000)},
    {"cls": "IfcFlowTerminal", "name": "Basin", "at": (1000, 1000, 800), "size": (500, 400, 200)},
]


@pytest.mark.parametrize("unit", ["mm", "m", "ft"])
def test_an_ifc2x3_model_becomes_editable_with_the_published_worker(docs, bim, tmp_path, monkeypatch, unit):
    older(monkeypatch)
    doc = docs()
    path = F.write(tmp_path / "old.ifc", ITEMS, schema="IFC2X3", unit=unit)
    before = path.read_bytes()
    h, out = take(doc, open_model(doc, path))
    E = {e["name"]: e for e in h["elements"].values()}
    assert out["failed"] == [] and {k: e["kind"] for k, e in E.items()} == {"South": "wall", "North": "wall", "Floor": "slab", "Post": "column", "Basin": "freeform"}
    south = E["South"]
    assert south["start"] == pytest.approx([0, 150], abs=0.01) and south["end"] == pytest.approx([6000, 150], abs=0.01)
    assert (south["thickness"], south["height"]) == pytest.approx((300, 3000), abs=0.01) and south["external"] is True and E["North"]["external"] is False
    assert south["psets"]["Pset_WallCommon"] == {"FireRating": "REI 90"} and south["psets"]["Site notes"] == {"Crew": "B7"}
    assert south["psets"]["Identity"]["IfcGlobalId"] == F.guid("South")
    assert E["Post"]["at"] == pytest.approx([3150, 2200], abs=0.1)
    assert (E["Post"]["profile"]["w"], E["Post"]["profile"]["d"]) == pytest.approx((300, 400), abs=0.01)
    assert path.read_bytes() == before


def test_walls_that_change_their_volume_when_they_are_joined_are_named(docs, bim, tmp_path):
    doc = docs()
    items = [{"cls": "IfcWall", "name": "Long", "at": (0, 0, 0), "size": (4000, 300, 3000)}, {"cls": "IfcWall", "name": "Short", "at": (4000, 0, 0), "size": (300, 3000, 3000)}]
    h, out = take(doc, open_model(doc, F.write(tmp_path / "corner.ifc", items)))
    from app.building import solids

    E = {e["name"]: e for e in h["elements"].values()}
    sh = solids.Shapes(h)
    now = {n: sh.volume(e) / 1e9 for n, e in E.items()}
    was = {"Long": 3.6, "Short": 2.7}
    assert {r["name"] for r in out["other_volume"]} == {n for n in was if abs(now[n] - was[n]) > 0.005 * max(now[n], was[n])}
    assert all(r["now_m3"] == pytest.approx(now[r["name"]], abs=1e-3) for r in out["other_volume"]) and (not out["other_volume"] or "another volume" in out["note"])


def test_levels_of_an_ifc2x3_model_are_read_with_the_published_worker(docs, bim, tmp_path, monkeypatch):
    older(monkeypatch)
    from app.bim import links, store
    from app.doc.service import service

    doc = docs()
    mid = open_model(doc, F.write(tmp_path / "old.ifc", ITEMS, schema="IFC2X3", storeys=(("Ground", 0), ("First", 3200))))
    h = store.header(service.get(doc.id).drawing)
    h["models"][mid]["place"] = {"mode": "manual", "at": [1000.0, 0.0, 500.0], "turn": 0.0}
    got = links.levels(h, doc.id, store.model(h, mid))
    assert sorted((s["name"], round(s["elevation"])) for s in got["storeys"].values()) == [("First", 3700), ("Ground", 500)]


@pytest.mark.parametrize("schema", ["IFC2X3", "IFC4", "IFC4X3"])
def test_classes_zones_status_and_curtain_walls_come_back(docs, bim, tmp_path, schema):
    source, target = docs(), docs()
    add = lambda **what: source.post("/building/elements", what)["result"]["id"]
    box = [[0, 0], [6000, 0], [6000, 4000], [0, 4000]]
    walls = [add(kind="wall", start=a, end=b, thickness=200, height=3000, name="W%d" % i, external=True) for i, (a, b) in enumerate(zip(box, box[1:] + box[:1]))]
    glass = add(kind="curtain", start=[9000, 0], end=[13000, 3000], height=2800, rows=2, cols=3, mullion=50, name="Front", offset=100, panels={"1-2": {"kind": "solid", "thickness": 80, "material": "Dark steel"}, "2-3": "open"})
    room = add(kind="space", name="Office", number="1", outline=[[100, 100], [5900, 100], [5900, 3900], [100, 3900]], height=2700)
    source.patch("/building/elements/%s" % walls[0], {"classification": {"system": "Uniclass 2015", "code": "EF_25_10", "title": "Größe / 壁"}, "status": "existing"})
    source.post("/building/elements/%s/pset" % walls[0], {"pset": "Client data", "values": {"Asset": "A-17", "Life": 60, "Checked": True}})
    source.post("/building/zones", {"name": "Fire A", "kind": "fire", "spaces": [room]})
    path = tmp_path / "house.ifc"
    source.post("/building/export", {"path": str(path), "schema_name": schema})
    h, out = take(target, open_model(target, path))
    assert out["failed"] == [] and out["zones"] == 1 and out["as_mesh"] == 0
    E = {e["name"]: e for e in h["elements"].values()}
    assert len(E) == 6
    wall = E["W0"]
    assert wall["classification"] == {"system": "Uniclass 2015", "code": "EF_25_10", "title": "Größe / 壁"}
    assert wall["psets"]["Client data"] == {"Asset": "A-17", "Life": 60, "Checked": True}
    assert wall["external"] is True and wall["status"] == "existing"
    front = E["Front"]
    assert (front["kind"], front["rows"], front["cols"], front["mullion"], front["height"], front["offset"]) == ("curtain", 2, 3, 50, 2800, 100)
    assert front["start"] == [9000, 0] and front["end"] == [13000, 3000]
    assert front["panels"] == {"1-2": {"kind": "solid", "thickness": 80, "material": "Dark steel"}, "2-3": {"kind": "open"}}
    zone = next(iter(h["zones"].values()))
    assert (zone["name"], zone["kind"], zone["spaces"]) == ("Fire A", "fire", [E["Office"]["id"]])


def test_unsaved_edits_of_a_linked_model_are_taken_over(docs, bim, tmp_path, monkeypatch):
    older(monkeypatch)
    doc = docs()
    mid = open_model(doc, F.write(tmp_path / "old.ifc", ITEMS, schema="IFC2X3"))
    doc.post("/bim/models/%s/edit" % mid, {"op": "pset", "guid": F.guid("South"), "pset": "Site notes", "values": {"Crew": "C1"}})
    h, _out = take(doc, mid)
    assert next(e for e in h["elements"].values() if e["name"] == "South")["psets"]["Site notes"]["Crew"] == "C1"
