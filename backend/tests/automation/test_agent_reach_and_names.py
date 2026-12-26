import pytest

from tests.automation.mcp_client import outside_agents, tool

SECRET = "Outside words nobody granted"


@pytest.fixture()
def agent(engine):
    outside_agents(engine, "allowed")
    made = []

    def call(name, args=None, doc=None):
        reply = tool(engine, "formcad_execute", {"command": name, "args": args or {}, **({"document": doc} if doc else {})})
        out = reply["result"]["structuredContent"] if "result" in reply else {"ok": False, "error": reply["error"]["message"]}
        if out.get("id") and name in ("formcad_new_document", "formcad_open_document"):
            made.append(out["id"])
        return out

    yield call
    for did in made:
        engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})
    outside_agents(engine, "ask")


def pdf(path, words):
    text = "BT /F1 18 Tf 40 100 Td (%s) Tj ET" % words
    parts = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 200] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
             "<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text), "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, at = b"%PDF-1.4\n", []
    for n, body in enumerate(parts, 1):
        at.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (n, body)).encode()
    start = len(out)
    out += ("xref\n0 6\n0000000000 65535 f \n" + "".join("%010d 00000 n \n" % a for a in at) + "trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % start).encode()
    path.write_bytes(out)


@pytest.fixture()
def project(engine, tmp_path):
    """A building project in a granted folder; the person had put a plan from another folder into it."""
    from app.automation import agents

    inside, outside = tmp_path / "granted", tmp_path / "private"
    inside.mkdir(), outside.mkdir()
    pdf(outside / "plan.pdf", SECRET)
    did = engine.raw("POST", "/api/docs", json={"name": "P", "template": "bim"}).json()["id"]
    got = engine.raw("POST", "/api/docs/%s/review/sets" % did, json={"path": str(outside / "plan.pdf"), "name": "Plan"})
    assert got.status_code == 200, got.text
    assert engine.raw("POST", "/api/docs/%s/save" % did, json={"path": str(inside / "project.fcad")}).status_code == 200
    engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})
    agents.set_folder(str(inside), True)
    yield inside, outside
    agents.set_folder(str(inside), False)


def words_of(agent, did) -> str:
    sid = next(iter(agent("review_edit", {"what": "list"}, did)["sets"]))
    sid = sid["id"] if isinstance(sid, dict) else sid
    return str([agent("review_edit", {"what": w, "values": {"set": sid, "page": 1, "q": "Outside"}}, did) for w in ("index", "text", "search")]
               + [agent("formcad_picture", {"of": "page", "name": sid + "/1"}, did), agent("formcad_read", {"route": "review/search", "query": {"q": "Outside"}}, did)])


@pytest.mark.parametrize("how", ["formcad_new_document", "new", "formcad_open_document"])
def test_a_granted_project_does_not_open_the_way_to_a_plan_outside(engine, agent, project, how):
    inside, _outside = project
    file = str(inside / "project.fcad")
    first = agent("formcad_new_document", {})["id"]
    made = agent(how, {"path": file} if how == "formcad_open_document" else {"template": file}, first if how == "new" else None)
    did = made.get("id") or made["result"]["doc"]
    seen = words_of(agent, did)
    engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})
    assert "nobody granted" not in seen and "outside the folders" in seen


def test_the_person_still_reads_that_plan_and_so_does_an_agent_in_the_document_the_person_left_unsaved(engine, agent, project):
    _inside, outside = project
    did = engine.raw("POST", "/api/docs", json={"name": "Mine", "template": "bim"}).json()["id"]
    sid = engine.raw("POST", "/api/docs/%s/review/sets" % did, json={"path": str(outside / "plan.pdf"), "name": "Plan"}).json()
    try:
        assert "nobody granted" in words_of(agent, did), sid
    finally:
        engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})


@pytest.mark.parametrize("command, args, word, meant", [
    ("building_add", {"what": "element", "values": {"kind": "column", "storey": "L0", "at": [0, 0], "profil": "HEA200"}}, "profil", "profile"),
    ("site_edit", {"what": "alignment", "values": {"name": "Road", "start": [0, 0], "bering": 45}}, "bering", "bearing"),
    ("steel_edit", {"what": "connection", "values": {"kind": "connection", "tipe": "end_plate"}}, "tipe", "did you mean"),
    ("review_edit", {"what": "mark", "values": {"set": "P1", "page": 1, "colr": "red"}}, "colr", ""),
    ("building_add", {"what": "storey", "values": {"name": "Top", "quux": 3}}, "quux", ""),
])
def test_a_name_that_nothing_reads_is_refused(engine, agent, command, args, word, meant):
    did = agent("formcad_new_document", {"template": "bim"})["id"]
    out = agent(command, args, did)
    assert out["ok"] is False and word in out["error"] and meant in out["error"] and "Nothing was changed" in out["error"]
    assert agent("building_query", {"what": "summary"}, did)["elements"] == []


def test_a_value_that_the_new_thing_does_not_carry_is_pointed_out(engine, agent):
    did = agent("formcad_new_document", {"template": "bim"})["id"]
    out = agent("systems_edit", {"what": "system", "values": {"kind": "supply", "name": "Air"}}, did)
    assert "does not carry kind" in out["check"]
    assert "check" not in agent("systems_edit", {"what": "system", "values": {"type": "supply", "name": "Air 2"}}, did)


@pytest.mark.parametrize("command", ["new", "qnew"])
def test_a_new_drawing_made_by_command_names_its_unit(engine, agent, command):
    from app.doc.service import service

    out = agent(command, {}, agent("formcad_new_document", {})["id"])["result"]
    unit = {4: "millimetres", 1: "inches"}[service.docs[out["doc"]].drawing.header["INSUNITS"]]
    assert out["units"] == unit and unit in out["units_note"] and "units (" in out["units_note"]
    engine.raw("POST", "/api/docs/%s/close" % out["doc"], json={"force": True})


def test_a_building_project_in_inches_is_refused_instead_of_misread(agent):
    out = agent("formcad_new_document", {"template": "bim", "units": "in"})
    assert out["ok"] is False and "millimetres" in out["error"]
    assert agent("formcad_new_document", {"template": "bim", "units": "mm"})["mm_per_unit"] == 1.0


@pytest.mark.parametrize("command, args", [("move", {"handles": [99999], "delta": [1, 0]}), ("erase", {"handles": [99999]}), ("offset", {"handle": 99999, "distance": 2})])
def test_working_on_an_object_that_is_not_there_is_not_called_ok(engine, agent, command, args):
    did = agent("formcad_new_document", {"units": "mm"})["id"]
    out = agent(command, args, did)
    assert out["ok"] is False and "99999" in out["error"]


def test_one_missing_object_among_others_is_named(engine, agent):
    did = agent("formcad_new_document", {"units": "mm"})["id"]
    handle = agent("circle", {"center": [0, 0], "radius": 1}, did)["result"]["handle"]
    out = agent("move", {"handles": [handle, 99999], "delta": [5, 0]}, did)
    assert out["ok"] and "99999" in out["warnings"][0]


def test_the_command_list_tells_the_parameters_when_it_is_short(agent):
    rows = agent("formcad_list_commands", {"filter": "featextrude"})["commands"]
    assert "depth1" in rows[0]["parameters"]


@pytest.mark.bim
def test_an_ifc_model_outside_is_not_read_through_a_template_either(engine, agent, tmp_path):
    from app.automation import agents

    inside, outside = tmp_path / "granted", tmp_path / "private"
    inside.mkdir(), outside.mkdir()
    url = "/api/docs/%s" % engine.raw("POST", "/api/docs", json={"name": "P", "template": "bim"}).json()["id"]
    engine.raw("POST", url + "/building/elements", json={"kind": "wall", "storey": "L0", "start": [0, 0], "end": [4000, 0], "name": "Hidden wall"})
    assert engine.raw("POST", url + "/building/export", json={"path": str(outside / "m.ifc")}).status_code == 200
    model = engine.raw("POST", url + "/bim/models", json={"path": str(outside / "m.ifc"), "name": "Outside"})
    assert model.status_code == 200, model.text
    engine.raw("POST", url + "/save", json={"path": str(inside / "project.fcad")})
    engine.raw("POST", url + "/close", json={"force": True})
    agents.set_folder(str(inside), True)
    try:
        did = agent("formcad_new_document", {"template": str(inside / "project.fcad")})["id"]
        models = agent("bim_query", {"what": "summary"}, did)["models"]
        out = agent("bim_query", {"what": "tree", "model": next(m["id"] for m in models if m["name"] == "Outside")}, did)
        assert out.get("ok") is False and "outside the folders" in out["error"]
    finally:
        agents.set_folder(str(inside), False)
