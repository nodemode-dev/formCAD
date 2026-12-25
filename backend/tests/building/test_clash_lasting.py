import pytest

from tests.building.ifc_files import read, write

pytestmark = pytest.mark.bim


def test_a_judged_clash_and_an_issue_keep_their_elements_after_closing_and_reopening(docs, bim, tmp_path):
    doc = docs()
    wall = doc.post("/building/elements", {"kind": "wall", "start": [0, 0], "end": [8000, 0], "thickness": 200, "height": 3000, "name": "Front"})["result"]["id"]
    window = doc.post("/building/elements", {"kind": "window", "host": wall, "at": 6000, "width": 1200, "height": 1200, "sill": 900, "name": "Bay"})["result"]["id"]
    pipes = write(tmp_path / "pipes.ifc", [{"cls": "IfcPipeSegment", "name": "Pipe %d" % i, "at": (1000 + i * 1000, 0, 1000), "size": (100, 100, 1500), "round": True} for i in range(2)])
    linked = doc.post("/bim/models", {"path": str(pipes)})["result"]["model"]["id"]
    sid = doc.post("/bim/clash/sets", {"name": "Pipes", "a": "B", "b": linked})["result"]["id"]
    assert doc.post("/bim/clash/sets/%s/run" % sid)["result"]["new"] == 2
    items = lambda d: {i["b_name"]: i for i in d.get("/bim/clash/sets/%s/items" % sid)["items"]}
    doc.patch("/bim/clash/sets/%s/items/%s" % (sid, items(doc)["Pipe 0"]["key"]), {"status": "Approved", "assignee": "Ann", "note": "sleeve is planned"})
    doc.post("/bim/bcf/topics", {"title": "Window too wide", "model": "B", "selection": [window], "camera": {"position": [0, 0, 0], "direction": [1, 0, 0], "up": [0, 0, 1], "fov": 60}, "colours": {"FF0000": [window]}})
    project = tmp_path / "house.fcad"
    doc.post("/save", {"path": str(project)})
    doc.post("/close", {"force": True})
    again = docs.open(project)
    second = again.post("/bim/clash/sets/%s/run" % sid)["result"]
    assert (second["found"], second["new"], second["resolved"]) == (2, 0, 0)
    kept = items(again)
    assert {k: kept["Pipe 0"][k] for k in ("status", "assignee", "note")} == {"status": "Approved", "assignee": "Ann", "note": "sleeve is planned"}
    assert kept["Pipe 1"]["status"] == "Active"
    out, issues = tmp_path / "house.ifc", tmp_path / "issues.bcf"
    again.post("/building/export", {"path": str(out)})
    again.post("/bim/bcf/save", {"path": str(issues), "version": "2.1"})
    told = next(t for t in bim.call("bcf_read", {"path": str(issues)})["topics"] if t["title"] == "Window too wide")
    there = read(bim, out)
    if there is None:
        pytest.skip("the worker is a finished program, so there is no second reader")
    assert told["viewpoints"][0]["selection"] == [there["elements"]["Bay"]["guid"]]
    assert again.get("/bim/own-ids")["ids"][told["viewpoints"][0]["selection"][0]] == window


def test_an_issue_on_a_duct_carries_the_id_of_the_exported_duct(docs, bim, tmp_path):
    doc = docs()
    doc.post("/systems/systems", {"name": "Supply", "type": "supply"})
    got = doc.get("/systems")
    system = next(iter(got["systems"]))["id"] if isinstance(got["systems"], list) else next(iter(got["systems"]))
    run = doc.post("/systems/runs", {"system": system, "path": [[0, 0, 2700], [4000, 0, 2700]], "shape": "rect", "width": 400, "height": 200})["result"]
    ident = run["id"] if "id" in run else run["runs"][0]
    doc.post("/bim/bcf/topics", {"title": "Duct", "selection": [ident], "model": "Y"})
    ids = doc.get("/bim/own-ids")["ids"]
    doc.post("/systems/ifc", {"path": str(tmp_path / "duct.ifc")})
    topic = doc.get("/bim")["bcf"]["topics"][0]["viewpoints"][0]["selection"][0]
    assert ids[topic] == ident and topic in (tmp_path / "duct.ifc").read_text()
