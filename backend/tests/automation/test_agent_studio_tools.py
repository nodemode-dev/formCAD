import pytest

from tests.automation.mcp_client import outside_agents, tool


@pytest.fixture()
def house(engine):
    outside_agents(engine, "allowed")
    made = tool(engine, "formcad_new_document", {"template": "bim"})["result"]["structuredContent"]["id"]
    yield made
    engine.raw("POST", "/api/docs/%s/close" % made, json={"force": True})
    outside_agents(engine, "ask")


def run(engine, doc, command, args):
    return tool(engine, "formcad_execute", {"command": command, "args": args, "document": doc})["result"]["structuredContent"]


def test_an_agent_renames_a_sheet_and_a_wrong_field_is_refused(engine, house):
    run(engine, house, "building_add", {"what": "element", "values": {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [5000, 0]}})
    run(engine, house, "sheets_edit", {"what": "make_set", "values": {"paper": "A3"}})
    sheet = run(engine, house, "sheets_edit", {"what": "list"})["sheets"][0]["id"]
    assert run(engine, house, "sheets_edit", {"what": "sheet_edit", "values": {"sheet": sheet, "name": "Ground floor", "number": "G-01"}}).get("ok") is not False
    assert run(engine, house, "sheets_edit", {"what": "sheet_edit", "values": {"sheet": sheet, "nubmer": "G-02"}})["ok"] is False
    found = run(engine, house, "sheets_edit", {"what": "list"})["sheets"][0]
    assert (found["name"], found["number"]) == ("Ground floor", "G-01")


def test_only_jobs_this_program_can_do_are_offered(engine, house):
    from app.automation import mcp
    from app.automation.views import more
    from app.cmd import registry

    by_name = {t["name"]: t for t in mcp.tool_list("all")}
    routes = {(m, r) for name in ("review", "review_pdf", "buildingtypes") for m, r in more._paths(name)}
    offered = by_name["review_edit"]["inputSchema"]["properties"]["what"]["enum"]
    for what, (method, tail) in more.REVIEW.items():
        assert (what in offered) == ((method, "/docs/{doc_id}/review" + tail) in routes)
    assert ("building_phases" in by_name) == (("GET", "/docs/{doc_id}/building/phases") in routes)
    assert ("letter" in by_name["takeoff_edit"]["inputSchema"]["properties"]["what"]["enum"]) == ("takeoffjob" in registry.COMMANDS)


def test_the_restricted_profile_has_no_steps(engine, house):
    reply = tool(engine, "formcad_steps", {"steps": [{"command": "line", "args": {"points": [[0, 0], [1, 1]]}}], "document": house}, "/mcp?profile=restricted")
    assert "error" in reply and "restricted" in reply["error"]["message"]


def test_an_agent_makes_issues_and_packs_the_steel_drawings_and_reads_a_piece_back(engine, house, tmp_path):
    from app.automation import agents

    agents.set_folder(str(tmp_path), True)
    agents.set_files_all(True)
    try:
        beam = run(engine, house, "building_add", {"what": "element", "values": {"kind": "beam", "storey": "L0", "start": [0, 0], "end": [6000, 0], "profile": "IPE300"}})["result"]["id"]
        assert beam
        made = run(engine, house, "steel_edit", {"what": "set_make", "values": {"paper": "A3"}})
        assert made.get("ok") is not False, made
        assert run(engine, house, "steel_edit", {"what": "set_issue", "values": {"text": "For approval", "by": "AB"}}).get("ok") is not False
        assert run(engine, house, "steel_edit", {"what": "set"}).get("ok") is not False
        pack = run(engine, house, "steel_edit", {"what": "package", "values": {"folder": str(tmp_path / "shop")}})
        assert pack.get("ok") is not False, pack
        pieces = [p for p in (tmp_path / "shop").rglob("*.nc1")]
        assert len(pieces) == 1 and "IPE300" in pieces[0].read_text()
        before = len(run(engine, house, "building_query", {"what": "summary"})["elements"])
        got = run(engine, house, "steel_edit", {"what": "nc1_import", "values": {"paths": [str(pieces[0])], "at": [0, 5000]}})
        assert got.get("ok") is not False, got
        assert len(run(engine, house, "building_query", {"what": "summary"})["elements"]) == before + 1
        outside = run(engine, house, "steel_edit", {"what": "nc1_import", "values": {"paths": ["/etc/passwd"]}})
        assert outside["ok"] is False and "outside the folders" in outside["error"]
        assert run(engine, house, "steel_edit", {"what": "package", "values": {"folder": "/opt/not-granted"}})["ok"] is False
    finally:
        agents.set_files_all(False)
        agents.set_folder(str(tmp_path), False)


def test_an_agent_prices_a_job_and_asks_a_question(engine, house):
    assert run(engine, house, "takeoff_edit", {"what": "prices"})["ok"]
    assert run(engine, house, "takeoff_edit", {"what": "markups", "values": {}}).get("prompt") is not None
    made = run(engine, house, "rfi", {})
    assert made["ok"] is False and made["error"]


def test_a_stamp_shows_every_line_of_its_words():
    from app.review import notelook

    one = notelook._laid({"kind": "stamp", "author": "AB"}, [(0, 0), (10, 10)], 10.0, 0, "Approved")
    three = notelook._laid({"kind": "stamp", "author": "AB"}, [(0, 0), (10, 10)], 10.0, 0, "Approved\nas noted\nJob 12")
    assert one[0][0] == "APPROVED" and three[0][:3] == ["APPROVED", "as noted", "Job 12"]
    assert one[3] == pytest.approx(38.0) and three[3] > one[3] + 15
