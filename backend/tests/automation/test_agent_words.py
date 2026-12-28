"""What an agent reads about parameters is true, and a wrong word or value is refused by name."""

import re

import pytest

from tests.automation.mcp_client import outside_agents, tool
from tests.review.pdfs import sheets


@pytest.fixture()
def agent(engine):
    outside_agents(engine, "allowed")

    def call(name, args=None, doc=None):
        reply = tool(engine, "formcad_execute", {"command": name, "args": args or {}, **({"document": doc} if doc else {})})
        return reply["result"]["structuredContent"] if "result" in reply else {"ok": False, "error": reply["error"]["message"]}

    yield call
    outside_agents(engine, "ask")


@pytest.fixture()
def job(engine, monkeypatch, tmp_path):
    from app.review import store as S

    monkeypatch.setattr(S, "prices_path", lambda: str(tmp_path / "prices.json"))
    did = engine.raw("POST", "/api/docs", json={"name": "Job", "template": "bim"}).json()["id"]
    yield did
    engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})


def every():
    from app.automation import params
    from app.cmd import registry

    registry.load_modules()
    for spec in registry.COMMANDS.values():
        own = params._own(spec)
        for name in params.shown(spec):
            yield spec, name, params.about(name, spec.name, own)


def bare(text: str) -> list:
    return [w for w in re.split(r"[^a-z0-9]+", text.lower()) if w and w not in ("the", "a", "an", "of")]


def test_no_text_is_missing_or_only_repeats_the_name():
    rows = list(every())
    assert len(rows) > 4500
    assert [(s.name, n) for s, n, a in rows if not a[2]] == []
    assert [(s.name, n, a[2]) for s, n, a in rows if not a[1] and bare(a[2]) == bare(n.replace("_", " "))] == []


def test_a_name_that_only_stands_in_a_table_is_not_told_as_a_parameter():
    from app.automation import params, paramtexts
    from app.cmd import registry

    registry.load_modules()
    marked = {"bview", "layer.new"}
    for name, spec in registry.COMMANDS.items():
        shown = set(params.shown(spec))
        assert not {n for n, e in paramtexts.of(name).items() if not e[2]} & shown - set(params._own(spec)), name
        assert name not in marked or shown


POINTS = {
    "line": ["points"], "circle": ["center"], "rectang": ["p1", "p2"], "move": ["from", "to"], "copy": ["from", "to"], "rotate": ["base"], "insert": ["point"], "text": ["point"], "dimlinear": ["p13", "p14"],
    "bwall": ["start", "end"], "bcolumn": ["at"], "bramp": ["start"], "bplandim": ["at", "points"], "box": ["corner"], "stretch": ["window"], "bseparator": ["start", "end"], "crvsub": ["p0", "p1"], "facedraw": ["at"],
}


@pytest.mark.parametrize("command", sorted(POINTS))
def test_point_parameters_are_points(command):
    kinds = {n: a for s, n, a in every() if s.name == command}
    for name in POINTS[command]:
        assert "point" in kinds[name][0] and kinds[name][1] in ("length", "mm"), (name, kinds[name])


def test_a_text_fits_what_the_command_does_with_the_value():
    from app.automation import params

    known = {("bdoor", "at"), ("bwindow", "at"), ("viewdim", "a"), ("viewbase", "source"), ("harness", "to"), ("pedit", "target"), ("zoom", "factor"), ("bconnect", "end")}
    odd = [(s.name, n, a[0]) for s, n, a in every() if not params.fits(a[0], params._cache[s.name][3].get(n) or ()) and n not in params._own(s) and n != "position"]
    assert [x for x in odd if x[:2] not in known] == []


WORDS = [
    ("rfi", "to", "Who has to answer"), ("transmittal", "to", "Who has to answer"), ("layer.rename", "to", "new name"), ("box", "size", "sizes in x, y and z"), ("layer.merge", "target", "stays"), ("layer", "lineweight", "in mm"),
    ("layer.new", "lineweight", "in 1/100 mm"), ("bramp", "slope", "in percent"), ("broof", "slope", "in degrees"), ("subdmove", "vertices", "by their numbers"), ("plot", "width", "in mm"), ("smhem", "hem", "closed, open, teardrop, rolled"),
    ("smbaseflange", "k_factor", "in times"), ("srfvarfillet", "radii", "[place from 0 to 1, radius]"), ("bstatus", "status", "demolish"), ("paintface", "turn", "degrees"),
]


@pytest.mark.parametrize("command, name, words", WORDS)
def test_the_search_tells_each_command_its_own_words(engine, agent, command, name, words):
    takes = agent("formcad_search", {"name": command})["found"][0]["takes"]
    assert words in takes[name], takes[name]


def test_the_rectangle_area_is_a_number_and_a_building_names_only_what_it_takes():
    from app.automation import params
    from app.building import params as building
    from app.cmd import registry

    kinds = {(s.name, n): a for s, n, a in every() if s.name in ("rectang", *params.ELEMENTS)}
    assert kinds["rectang", "area"][:2] == ("number", "square units")
    for command in params.ELEMENTS:
        of = building.of(command[1:])
        assert of is None or set(params.shown(registry.COMMANDS[command])) <= set(of), command


JOBS = [
    ("price", {"name": "Tile", "unit": "m2", "unit_cots": 30}, "did you mean unit_cost"), ("price", {"name": "Tile", "price": 30}, "did you mean unit_cost"), ("price", {"name": "Tile", "labor": 5}, "did you mean labour"),
    ("price", {"name": "Tile"}, "what Tile costs"), ("price", {"name": "Tile", "unit_cost": "lots"}, "unit_cost is a number"), ("markups", {"lines": [{"name": "Risk", "procent": 19}]}, "did you mean percent"), ("markups", {"procent": 19}, "did you mean"), ("markups", {}, "needs lines"),
    ("crew", {"name": "A", "members": [{"role": "Mason", "wage": 30}]}, "does not know wage"), ("quote", {"company": "X", "trade": "T"}, "did you mean bidder"), ("letter", {"to_nmae": "A"}, "did you mean to_name"),
    ("price_remove", {"names": "Tile"}, "is a list"), ("currency", {"curency": "EUR"}, "did you mean currency"), ("job_prices", {"loook": True}, "did you mean look"),
]


def test_the_markups_of_a_bid_are_kept_when_asked(agent, job):
    made = agent("takeoff_edit", {"what": "bid", "values": {"overhead": 12, "save": True}}, job)
    kept = agent("takeoff_edit", {"what": "bid", "values": {}}, job)
    assert "error" not in made and [x["percent"] for x in kept["lines"] if x["id"] == "overhead"] == [12], (made, kept)


@pytest.mark.parametrize("way", ["takeoff_edit", "takeoffjob"])
@pytest.mark.parametrize("what, values, words", JOBS)
def test_a_takeoff_job_refuses_a_wrong_word_and_names_the_right_one(agent, job, way, what, values, words):
    got = agent(way, {"what": what, "values": values}, job)
    assert got["ok"] is False and words in got["error"] and "Nothing was changed" in got["error"], got
    assert agent("takeoff_edit", {"what": "prices", "values": {"q": "Tile"}}, job)["result"]["rows"] == []


def test_a_right_price_is_kept_and_an_answer_can_be_sent_back(agent, job):
    made = agent("takeoff_edit", {"what": "price", "values": {"name": "Tile", "unit": "m2", "unit_cost": 30, "labour": 5}}, job)
    assert made["ok"] and (made["result"]["unit_cost"], made["result"]["labour"]) == (30, 5), made
    again = agent("takeoff_edit", {"what": "price", "values": {**made["result"], "unit_cost": 31}}, job)
    assert again["ok"] and again["result"]["unit_cost"] == 31, again
    lines = agent("takeoff_edit", {"what": "markups", "values": {"lines": [{"id": "overhead", "percent": 10}, {"name": "Risk", "percent": 3, "on": "subtotal"}]}}, job)["result"]["lines"]
    assert agent("takeoff_edit", {"what": "markups", "values": {"lines": lines}}, job)["ok"]


def test_to_is_a_currency_for_a_price_list_and_a_list_of_sheets_for_a_copy():
    from app.automation import takeoffwords as W

    assert W.refusal({"what": "price_import", "values": {"path": "prices.csv", "to": "EUR", "rates": {"USD": 0.9}}}) == ""
    assert "to is a list" in W.refusal({"what": "copy", "values": {"ids": ["T1"], "to": "2"}})


def test_every_takeoff_job_is_described_and_its_words_are_read_by_the_engine(agent):
    import inspect

    from app.automation import takeoffwords as W
    from app.cmd.commands import takeoffjob
    from app.review import takeoff, takeoffbid, takeoffletter, takeoffprices

    assert set(W.JOBS) == set(takeoffjob.WHAT)
    code = "".join(inspect.getsource(m) for m in (takeoffjob, takeoff, takeoffbid, takeoffletter, takeoffprices))
    assert [k for row in W.JOBS.values() for k in row if '"%s"' % k not in code and "%s=" % k not in code] == []
    told = agent("formcad_search", {"name": "takeoff_edit"})["found"][0]["takes"]["values"]
    assert "unit_cost: material price per unit" in told and "bidder" in told and "percent" in told


def layers(engine, did) -> dict:
    return {r["name"]: r for r in engine.raw("GET", "/api/docs/%s/layers" % did).json()["layers"]}


def test_a_new_layer_takes_its_properties_and_refuses_a_wrong_name(engine, agent, doc):
    got = agent("layer.new", {"name": "HOLES", "color": 1, "locked": True}, doc.id)
    assert got["ok"], got
    row = layers(engine, doc.id)["HOLES"]
    assert row["color"] == 1 and row["locked"] is True
    for command, args, words in (
        ("layer.new", {"name": "A", "colour_": 3}, "color"), ("layer.new", {"name": "B", "color": "notacolour"}, "Invalid color"), ("layer.new", {"name": "C", "props": {"colr": 3}}, "colr"), ("layer.new", {"name": "D", "quux": 3}, "quux"),
        ("layer.set", {"name": "NOLAYER"}, "Say what to change"), ("layer.set", {"name": "NOLAYER", "color": 2}, "Cannot find layer"), ("layer.apply", {"ops": [{"op": "new", "name": "E", "colour_": 3}]}, "colour_"),
        ("layer.rename", {"name": "HOLES", "new": "X"}, "It takes name, to"),
    ):
        got = agent(command, args, doc.id)
        assert got["ok"] is False and words in got["error"], (command, args, got)
    assert set(layers(engine, doc.id)) & set("ABCDE") == set()
    assert "did you mean color" in agent("layer.set", {"name": "HOLES", "colour": 5}, doc.id)["error"]
    assert agent("layer.set", {"name": "HOLES", "color": 5}, doc.id)["ok"] and layers(engine, doc.id)["HOLES"]["color"] == 5
    assert agent("layer.new", {"name": "KEEP"}, doc.id)["ok"]
    assert agent("layer.merge", {"names": ["HOLES"], "target": "KEEP"}, doc.id)["ok"] and "HOLES" not in layers(engine, doc.id)


@pytest.mark.parametrize("command, args, words", [
    ("circle", {"center": [0, 0], "radius": "big"}, "'big'"), ("circle", {"center": 5, "radius": 2}, "center"), ("circle", {"center": [0, "x"], "radius": 2}, "center"), ("rectang", {"p1": [0, 0], "p2": "far"}, "p2"),
    ("offset", {"handles": [1], "distance": "wide"}, ""), ("text", {"point": [0, 0], "text": "A", "height": "tall"}, "tall"), ("polygon", {"center": [0, 0], "sides": "six", "radius": 4}, "six"),
])
def test_a_wrong_value_is_told_without_an_internal_error(agent, doc, command, args, words):
    got = agent(command, args, doc.id)
    assert got["ok"] is False and "Internal error" not in got["error"] and words in got["error"], got


def test_the_other_mistakes_that_were_silent_are_refused(engine, agent, job, tmp_path):
    from app.automation import agents

    (tmp_path / "plan.pdf").write_bytes(sheets(1))
    agents.set_folder(str(tmp_path), True)
    agents.set_files_all(True)
    try:
        sid = engine.raw("POST", "/api/docs/%s/review/sets" % job, json={"path": str(tmp_path / "plan.pdf"), "name": "Plan"}).json()
        sid = sid.get("result", sid)["id"]
        mark = {"kind": "cloud", "set": sid, "page": 1}
        off = agent("review_edit", {"what": "mark", "values": {**mark, "pts": [[-9000, -9000], [-8000, -8000]]}}, job)
        assert off["ok"] is False and "beside the sheet" in off["error"], off
        assert agent("review_edit", {"what": "mark", "values": {**mark, "pts": [[-5, 10], [50, 60]]}}, job).get("ok") is not False
        out = tmp_path / "turned.pdf"
        got = agent("review_edit", {"what": "arrange", "values": {"set": sid, "path": str(out), "pages": [{"page": 1, "trn": 90}]}}, job)
        assert got["ok"] is False and "trn" in got["error"] and not out.exists(), got
        assert agent("review_edit", {"what": "arrange", "values": {"set": sid, "path": str(out), "pages": [{"page": 1, "turn": 90}]}}, job).get("ok") is not False and out.exists()
    finally:
        agents.set_files_all(False)
        agents.set_folder(str(tmp_path), False)
    well = {"at": [0, 0], "rim": 0, "network": "storm"}
    high = agent("site_edit", {"what": "structure", "values": {**well, "invert": 5000}}, job)
    assert high["ok"] is False and "rim" in high["error"], high
    assert agent("site_edit", {"what": "structure", "values": {**well, "invert": -1500}}, job).get("ok") is not False
    view = agent("steel_edit", {"what": "nc1_view", "values": {}}, job)
    assert view["ok"] is False and "which piece" in view["error"], view


def test_a_read_only_agent_lists_markups_and_still_changes_nothing(engine, agent, job, tmp_path):
    (tmp_path / "plan.pdf").write_bytes(sheets(1))
    sid = engine.raw("POST", "/api/docs/%s/review/sets" % job, json={"path": str(tmp_path / "plan.pdf"), "name": "Plan"}).json()
    sid = sid.get("result", sid)["id"]
    mark = {"kind": "note", "set": sid, "page": 1, "pts": [[10, 10]], "text": "Look"}
    assert engine.raw("POST", "/api/docs/%s/review/marks" % job, json=mark).status_code == 200

    def state():
        from app.doc.service import service

        d = service.docs[job]
        return d.rev, len(d.undo.steps), engine.raw("GET", "/api/docs/%s/review" % job).json()

    before = state()
    outside_agents(engine, "allowed", "readonly")
    seen = agent("review_edit", {"what": "marks", "values": {}}, job)
    assert "Look" in str(seen), seen
    from app.automation import agents

    for name, whats in agents.LOOKS.items():
        for what in whats:
            got = agent(name, {"what": what, "values": {"set": sid, "page": 1, "q": "a", "label": "A", "a_set": sid, "b_set": sid}}, job)
            assert "may only read" not in str(got.get("error")), (name, what, got)
    assert state() == before
    for name, args in (("review_edit", {"what": "mark", "values": mark}), ("review_edit", {"what": "index", "values": {"set": sid}}), ("takeoff_edit", {"what": "price", "values": {"name": "A", "unit_cost": 1}}), ("review_edit", {"what": "sync", "values": {"set": sid}})):
        got = agent(name, args, job)
        assert got["ok"] is False and "may only read" in got["error"], got
    assert state() == before
