"""A damaged IFC file says so however it is opened, and its original outlives every save of an older worker."""
from tests.building.test_ifc_opening import steps  # noqa: F401
from tests.support.ifctext import Ifc


def wall_file(path):
    f = Ifc()
    wall = f.wall("W", [f.push(f.rectangle(5000, 200, 2500), 3000)])
    f.write(path)
    return wall


def test_a_damaged_file_opened_as_a_project_says_what_is_missing(engine, steps, tmp_path):  # noqa: F811
    path = tmp_path / "bad.ifc"
    wall_file(path)
    assert "notice" not in engine.post("/api/docs/open", {"path": str(path)})
    path.write_text(path.read_text().replace(".MILLI.", ".MILI.", 1))
    assert "could not be read" in engine.post("/api/docs/open", {"path": str(path)})["notice"]


def test_the_original_is_kept_through_every_save_of_an_older_worker(docs, bim, tmp_path, monkeypatch):
    from app.bim import opening

    monkeypatch.setattr(opening, "can_step", lambda: False)
    path = tmp_path / "old.ifc"
    wall = wall_file(path)
    before = path.read_bytes()
    doc = docs()
    url = "/bim/models/%s" % doc.post("/bim/models", {"path": str(path)})["result"]["model"]["id"]
    for name in ("One", "Two", "Three"):
        doc.post(url + "/edit", {"op": "attr", "id": wall, "name": "Name", "value": name})
        doc.post(url + "/save", {})
        assert (tmp_path / "old.ifc.bak").read_bytes() == before
    assert b"Three" in path.read_bytes()
