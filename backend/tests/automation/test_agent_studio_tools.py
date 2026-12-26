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
    routes = {(m, r) for name in ("review", "buildingtypes") for m, r in more._paths(name)}
    offered = by_name["review_edit"]["inputSchema"]["properties"]["what"]["enum"]
    for what, (method, tail) in more.REVIEW.items():
        assert (what in offered) == ((method, "/docs/{doc_id}/review" + tail) in routes)
    assert ("building_phases" in by_name) == (("GET", "/docs/{doc_id}/building/phases") in routes)
    assert ("letter" in by_name["takeoff_edit"]["inputSchema"]["properties"]["what"]["enum"]) == ("takeoffjob" in registry.COMMANDS)


def test_the_restricted_profile_has_no_steps(engine, house):
    reply = tool(engine, "formcad_steps", {"steps": [{"command": "line", "args": {"points": [[0, 0], [1, 1]]}}], "document": house}, "/mcp?profile=restricted")
    assert "error" in reply and "restricted" in reply["error"]["message"]
