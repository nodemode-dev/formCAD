"""A large model shows its plain bodies at once and reads on in steps; the worker starts with the first model; a file with
unreadable lines is not written over."""

import math

import numpy as np
import pytest
from tests.support.engine import Refused
from tests.support.ifctext import Ifc

pytestmark = pytest.mark.bim


@pytest.fixture
def steps(bim):
    if "geometry_part" not in bim.probe()["methods"]:
        pytest.skip("this BIM worker reads a model in one go")


def rings(f, n):
    for i in range(n):
        turn = f.add("IfcRevolvedAreaSolid", f.rectangle(100, 100, 300), f.axes((1000 * i, 5000, 0)), f.add("IfcAxis1Placement", f.point(0, 0, 0), f.way(0, 1, 0)), 2 * math.pi)
        f.element("IfcBuildingElementProxy", "ring %d" % i, [turn])


def test_a_model_opens_with_its_plain_bodies_and_reads_the_rest_in_steps(docs, steps, tmp_path, monkeypatch):
    from app.bim import opening

    monkeypatch.setattr(opening, "STEP", 0.1)
    f = Ifc()
    walls = [f.wall("W%d" % i, [f.push(f.rectangle(5000, 200, 2500), 3000)], f.at((0, 1000 * i, 0))) for i in range(3)]
    rings(f, 500)
    doc = docs()
    made = doc.post("/bim/models", {"path": f.write(tmp_path / "m.ifc"), "steps": True})["result"]
    assert made["reading"] == {"done": 3, "total": 503} and made["geometry"]["elements"] == 3
    url = "/bim/models/%s" % made["model"]["id"]
    first = doc.get(url + "/elements", steps=True)
    assert sorted(e["id"] for e in first["elements"]) == sorted(walls) and first["reading"]["done"] == 3
    assert doc.get("/bim")["models"][0]["reading"] == {"done": 3, "total": 503}
    seen, state = [3], first["reading"]
    while state:
        state = doc.post(url + "/read")["reading"]
        seen.append(state["done"] if state else 503)
        assert len(seen) < 400
    assert seen == sorted(set(seen)) and len(seen) > 2
    last = doc.get(url + "/elements", steps=True)
    assert last["reading"] is None and len(last["elements"]) == 503 and last["key"] != first["key"]
    assert [e["id"] for e in last["elements"][:3]] == [e["id"] for e in first["elements"]]
    assert np.asarray(last["bbox"][1]) - np.asarray(last["bbox"][0]) == pytest.approx([499700, 5150, 3350], abs=10.0)


def test_a_check_that_needs_the_whole_model_does_not_wait_for_the_steps(docs, steps, tmp_path):
    f = Ifc()
    f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)], f.at((-1000, 5000, -1000)))
    rings(f, 3)
    doc = docs()
    made = doc.post("/bim/models", {"path": f.write(tmp_path / "m.ifc"), "steps": True})["result"]
    assert made["reading"]
    from app.bim import federation, store
    from app.doc.service import service

    rec = store.model(store.header(service.get(doc.id).drawing), made["model"]["id"])
    assert federation.geometry(doc.id, rec)["mesh_info"]["elements"] == 4
    shown = doc.get("/bim/models/%s/elements" % made["model"]["id"])
    assert shown["reading"] is None and len(shown["elements"]) == 4


def test_the_worker_counts_as_ready_and_starts_with_the_first_model(engine, docs, bim, tmp_path):
    bim.stop()
    assert engine.get("/api/bim/worker")["available"] is True
    doc = docs()
    assert doc.get("/bim")["worker"]["available"] is True
    assert bim._worker is None, "looking at a building project starts no worker"
    f = Ifc()
    f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)])
    assert doc.post("/bim/models", {"path": f.write(tmp_path / "m.ifc")})["result"]["geometry"]["elements"] == 1
    assert bim._worker is not None and engine.get("/api/bim/worker")["version"]


def test_an_older_worker_leaves_a_copy_of_the_file_it_writes_over(docs, bim, tmp_path, monkeypatch):
    from app.bim import opening

    monkeypatch.setattr(opening, "can_step", lambda: False)
    f = Ifc()
    wall = f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)])
    path = tmp_path / "old.ifc"
    f.write(path)
    before = path.read_bytes()
    doc = docs()
    url = "/bim/models/%s" % doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": "New"})
    doc.post(url + "/save", {})
    assert path.read_bytes() != before and (tmp_path / "old.ifc.bak").read_bytes() == before


@pytest.mark.parametrize("wrong", [(".MILLI.", ".MILI."), (",.METRE.);", ",.METRE."), ("*,.LENGTHUNIT.", ".LENGTHUNIT.")])
def test_a_file_with_unreadable_lines_is_not_written_over(docs, steps, tmp_path, wrong):
    f = Ifc()
    wall = f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)])
    path = tmp_path / "bad.ifc"
    f.write(path)
    text = path.read_text().replace(*wrong, 1)
    path.write_text(text)
    doc = docs()
    made = doc.post("/bim/models", {"path": str(path)})["result"]
    assert "could not be read" in made["summary"]["damage"]
    url = "/bim/models/%s" % made["model"]["id"]
    if made["summary"]["counts"].get("IfcWall"):
        doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": "New"})
    with pytest.raises(Refused) as no:
        doc.post(url + "/save", {})
    assert "under a new name" in no.value.body and path.read_text() == text
    assert "could not be read" in doc.post(url + "/save", {"path": str(tmp_path / "copy.ifc")})["result"]["warning"]
