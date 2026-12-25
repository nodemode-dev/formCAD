"""An agent or a macro never opens a file outside the folders a person granted, whatever the field that names it is called."""
import ast
import inspect
import os
import re
import shutil
import sys
import threading
from urllib.parse import quote

import pytest

from tests.core.agent import granted_folders
from tests.electronics.kit import board
from tests.support.engine import HEADER, HOST, WINDOW_HEADER, Doc

SUFFIXES = (".fcad", ".dxf", ".json", ".csv", ".png", ".txt", ".ifc", ".pdf", ".xlsx", ".ids", ".bcf", ".epw", ".obj", ".stl", ".step", ".3dm", ".glb", ".fcdt", ".fcset", ".graph",
            ".gcode", ".kicad_pcb", ".xml", ".laz", ".las", ".tif", ".shp", ".geojson", ".asc", ".tools", ".hsmlib", ".svg", ".dwg", ".idf", ".jpg", ".exr", ".hdr", ".toml", ".xyz", ".lin", ".pat", ".gz")
FEW = (".fcad", ".json", ".csv", ".png", ".dxf")
SOME = (*FEW, ".ifc")
PATHLIKE = re.compile(r"path|file|folder|dir|out|dest|target|source|src|image|photo|picture|texture|link|template|against|other|base|sheet|graph|weather|epw", re.IGNORECASE)
SKIP = re.compile(r"^/(mcp|api/(terminal|agents|providers|assistant|team|automation|window|demos|kernel|docs/autosave|docs/recovery|bim/worker|interchange/(energyplus|dwg/tools)|render/environments|render/jobs|bsdd|bim/bcf/server|plot/print|interchange/dwg|vault|ui))|/(team|terminal|live|close|close-command|events|bcf/server|plot|energyplus|remote|play|start)(/|$)")
CLOSED = ("/api/docs/open", "/api/docs/{doc_id}/interchange/saveas", "/api/docs/{doc_id}/interchange/export", "/api/docs/{doc_id}/interchange/import", "/api/interchange/open", "/api/interchange/inspect")

_seen = threading.local()
WATCH = {"on": False, "roots": (), "hits": []}


def _listen(event, args):
    if not WATCH["on"] or event not in ("open", "os.listdir", "os.scandir", "sqlite3.connect", "shutil.copyfile") or not args:
        return
    if getattr(_seen, "busy", False):
        return
    _seen.busy = True
    try:
        if isinstance(args[0], (str, bytes)):
            real = os.path.realpath(os.path.expanduser(os.fsdecode(args[0])))
            if any(real == r or real.startswith(r + os.sep) for r in WATCH["roots"]):
                WATCH["hits"].append((event, real))
    except (OSError, ValueError):
        pass
    finally:
        _seen.busy = False


sys.addaudithook(_listen)


class Opened:
    def __init__(self, *roots):
        self.roots = tuple(os.path.realpath(str(r)) for r in roots)

    def __enter__(self):
        WATCH.update(on=True, roots=self.roots, hits=[])
        return WATCH["hits"]

    def __exit__(self, *_):
        WATCH["on"] = False


class Caller:
    """The engine's routes, called as an agent or a macro calls them from inside the engine."""

    def __init__(self, engine, who="agent", files=()):
        from fastapi.testclient import TestClient

        from app.automation.views.local import _as_caller
        from app.main import app

        self.client = TestClient(_as_caller(app, who, tuple(files)), base_url=HOST, raise_server_exceptions=False)
        self.headers = {HEADER: engine.token} if who else {HEADER: engine.token, WINDOW_HEADER: engine.window}

    def __call__(self, method, path, body=None, query=None):
        return self.client.request(method, path, json=body, params=query, headers=self.headers)


@pytest.fixture()
def outside(tmp_path_factory, engine):
    folder = tmp_path_factory.mktemp("outside")
    d = engine.new_doc()
    d.command("line", points=[[0, 0], [10, 0]])
    d.save(folder / "secret.fcad")
    d.close()
    for ext in SUFFIXES:
        if ext != ".fcad":
            (folder / ("secret" + ext)).write_text("1,2,3\n4,5,6\n")
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


def schema_of(api, sch):
    while "$ref" in sch:
        sch = api["components"]["schemas"][sch["$ref"].split("/")[-1]]
    for many in ("anyOf", "oneOf", "allOf"):
        if many in sch:
            return schema_of(api, next((s for s in sch[many] if s.get("type") != "null"), sch[many][0]))
    return sch


def sample(api, sch, depth=0):
    sch = schema_of(api, sch)
    kind = sch.get("type")
    if "enum" in sch:
        return sch["enum"][0]
    if kind == "object" or "properties" in sch:
        return {} if depth > 4 else {k: sample(api, v, depth + 1) for k, v in (sch.get("properties") or {}).items() if k in sch.get("required", ())}
    if kind == "array":
        return [sample(api, sch.get("items", {}), depth + 1) for _ in range(max(1, sch.get("minItems", 1)))] if depth < 4 else []
    return {"integer": max(1, sch.get("minimum", 1)), "number": 1.0, "boolean": False}.get(kind, "a")


def slots(api, sch, at=(), depth=0):
    """Every place in a body that takes a string, a list of strings or anything."""
    sch = schema_of(api, sch)
    if depth > 4:
        return
    if sch.get("properties"):
        for k, v in sch["properties"].items():
            yield from slots(api, v, at + (k,), depth + 1)
    elif sch.get("type") == "array":
        yield from slots(api, sch.get("items", {}), at + (0,), depth + 1)
    elif sch.get("type") in ("string", None) and "enum" not in sch and at:
        yield at
    elif sch.get("type") == "object" and at:
        yield at + ("path",)


def put(body, at, value):
    here = body
    for n, key in enumerate(at):
        last = n == len(at) - 1
        nxt = value if last else ([] if at[n + 1] == 0 else {})
        if key == 0:
            if not isinstance(here, list):
                return
            if not here:
                here.append(nxt)
            elif last:
                here[0] = value
            here = here[0]
        elif isinstance(here, dict):
            if last or not isinstance(here.get(key), (dict, list)):
                here[key] = nxt
            here = here[key]
        else:
            return


_keys: dict = {}


def free_keys(fn) -> list:
    """The names a route reads out of a body it takes as it comes."""
    home = inspect.getsourcefile(inspect.unwrap(fn))
    if home not in _keys:
        found = set()
        for node in ast.walk(ast.parse(open(home, encoding="utf-8").read())):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("get", "pop") and node.args and isinstance(node.args[0], ast.Constant):
                found.add(node.args[0].value)
            elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
                found.add(node.slice.value)
        _keys[home] = sorted({k for k in found if isinstance(k, str) and re.fullmatch(r"\w{2,24}", k)} | {"path", "name", "file"})
    return _keys[home]


def endpoints(app) -> dict:
    from fastapi.routing import iter_route_contexts

    out = {}
    for c in iter_route_contexts(app.routes):
        for m in getattr(c, "methods", None) or ():
            out[(m, c.path_format)] = c.endpoint
    return out


def survey(engine, ask, fresh, folder, only=None, thorough=False):
    """Calls each route with a file outside the folders in each string it takes; yields (route, field, file, hits)."""
    from app.main import app

    api = app.openapi()
    known = endpoints(app)
    for path, methods in api["paths"].items():
        if path in CLOSED or SKIP.search(path) or (only and not re.search(only, path)):
            continue
        ids = fresh() if "{doc_id}" in path else [""]
        for method, op in methods.items():
            method = method.upper()
            params = op.get("parameters", [])
            content = (op.get("requestBody") or {}).get("content", {}).get("application/json")
            shape = schema_of(api, content["schema"]) if content else None
            fields = [("body", at) for at in dict.fromkeys(slots(api, shape))] if shape else []
            if shape is not None and not shape.get("properties"):
                fields += [("body", (k,)) for k in free_keys(known[(method, path)]) if thorough or k == "name" or PATHLIKE.search(k)]
            fields += [(p["in"], (p["name"],)) for p in params if p["in"] in ("query", "path") and p["name"] != "doc_id" and schema_of(api, p["schema"]).get("type") in ("string", None)]
            for where, at in fields:
                name = next((str(k) for k in reversed(at) if k != 0), "")
                for ext in (SUFFIXES if PATHLIKE.search(name) else FEW) if thorough else ((SOME[len(path) % len(SOME)],) if PATHLIKE.search(name) else FEW[:1]):
                    value = str(folder / ("secret" + ext))
                    for did in ids:
                        body = sample(api, shape) if shape else None
                        query, url = {}, path.replace("{doc_id}", did)
                        for p in params:
                            if p["name"] == "doc_id":
                                continue
                            given = value if (where, at) == (p["in"], (p["name"],)) else sample(api, p["schema"]) if p.get("required") else None
                            if p["in"] == "path":
                                url = url.replace("{%s}" % p["name"], quote(str(given), safe="") if given == value else str(given))
                            elif p["in"] == "query" and given is not None:
                                query[p["name"]] = given
                        if where == "body":
                            put(body, at, value)
                        with Opened(folder) as hits:
                            r = ask(method, url, body, query)
                        if hits:
                            yield "%s %s" % (method, path), ".".join(map(str, at)), ext, list(hits), r


@pytest.fixture()
def spy(monkeypatch):
    """Also notes a file outside that is handed to a worker process, which opens it where no hook sees it."""
    from app.services import bim, kernel, mesher

    for module in (kernel, mesher, bim):
        plain = module.call

        def call(method, params=None, *rest, _plain=plain, **kw):
            text = str(params) if WATCH["on"] else ""
            for root in WATCH["roots"] if text else ():
                if repr(root)[1:-1] in text:
                    WATCH["hits"].append(("worker", method))
            return _plain(method, params, *rest, **kw)

        monkeypatch.setattr(module, "call", call)


@pytest.fixture()
def bench(engine, spy, outside, tmp_path):
    made = Bench(engine, outside, tmp_path)
    yield made
    made.close()


class Bench:
    def __init__(self, engine, outside, tmp_path):
        self.engine, self.outside, self.granted = engine, outside, tmp_path / "granted"
        self.granted.mkdir()
        self.agent, self.person = Caller(engine), Caller(engine, "")
        self.docs = []

    def doc(self, kind=""):
        self.docs.append(self.engine.new_doc(template=kind))
        return self.docs[-1]

    def close(self):
        for d in self.docs:
            self.engine.raw("POST", d.url("/close"), json={"force": True})


    def assembly(self, folder=None):
        d = self.doc("assembly")
        if folder:
            d.save(folder / "whole.fcad")
        return d

    def component(self):
        part = self.engine.new_doc(template="part")
        part.save(self.granted / "part.fcad")
        part.close()
        d = self.assembly()
        return d, d.post("/assembly/components", {"path": str(self.granted / "part.fcad")})["id"]

    def drawing_set(self):
        d = self.doc("bim")
        sheet = self.engine.new_doc()
        sheet.command("line", points=[[0, 0], [100, 50]])
        sheet.save(self.granted / "sheet.dxf")
        sheet.close()
        return d, d.post("/review/sets", {"path": str(self.granted / "sheet.dxf")})["result"]["id"]


def route(tail, key="path", kind="", method="POST", **more):
    return lambda b, p: (method, b.doc(kind).url(tail), {**more, key: p})


def plain(path, key="path", **more):
    return lambda b, p: ("POST", "/api" + path, {**more, key: p})


def _part(tail, build):
    def make(b, p):
        d, cid = b.component()
        return "POST", d.url("/assembly/components/%s/%s" % (cid, tail)), build(p)

    return make


def _mark(b, p):
    d, sid = b.drawing_set()
    return "POST", d.url("/review/marks"), {"kind": "image", "set": sid, "page": 1, "pts": [[0, 0], [20, 20]], "image": p}


def _relink(b, p):
    d, sid = b.drawing_set()
    return "POST", d.url("/review/sets/%s/relink" % sid), {"path": p}


def _graph(tail):
    def make(b, p):
        d = b.doc()
        gid = d.post("/graphs", {"name": "g"})["id"]
        return "POST", d.url("/graphs/%s/%s" % (gid, tail)), {"path": p}

    return make


def _kicad(b, p):
    d = b.doc()
    d.put("/ecad/kicad", {"enabled": True})
    return "POST", d.url("/ecad/import/kicad"), {"path": p}


def _gerber(b, p):
    d = b.doc()
    board(d)
    return "POST", d.url("/ecad/export/gerber"), {"out": p}


def _defn():
    return {"format": "formcad-graph", "version": "1.0.0", "nodes": [], "wires": []}


CASES = {
    "component": (".fcad", route("/assembly/components", kind="assembly")),
    "component replaced": (".fcad", _part("replace", lambda p: {"path": p})),
    "design table in": (".csv", route("/designtable/import", kind="part")),
    "design table out": (".csv", route("/designtable/export", kind="part")),
    "parts list out": (".csv", route("/assembly/bom/export", kind="assembly")),
    "extracted data": (".csv", route("/dataextract", "file")),
    "3dm facts": (".3dm", plain("/docs/3dm/info")),
    "graph brought in": (".graph", route("/graphs/import")),
    "graph replaced": (".graph", _graph("import")),
    "graph out": (".graph", _graph("export")),
    "graph file run": (".graph", plain("/graph/run", "graph_path")),
    "graph file described": (".graph", plain("/graph/io", "graph_path")),
    "graph on a document": (".fcad", plain("/graph/run", "doc_path", graph=_defn())),
    "toolpath read back": (".gcode", route("/additive/import/gcode")),
    "emission factors": (".csv", route("/costing/emissions/import", method="PUT")),
    "costing report": (".csv", route("/costing/export")),
    "tool file": (".json", plain("/cam/tools/file")),
    "tool file out": (".json", plain("/cam/tools/save")),
    "sheet set": (".fcset", plain("/sheetsets", action="info", args={})),
    "sheet set published": (".fcset", plain("/sheetsets/publish", out="/nowhere/out.pdf")),
    "sheet set packed": (".fcset", plain("/sheetsets/package", out="/nowhere/out.zip")),
    "layouts of a drawing": (".fcad", plain("/sheetsets/layouts")),
    "plot of another drawing": (".fcad", lambda b, p: ("POST", b.doc().url("/plot"), {"kind": "pdf", "request": {"sheets": [{"layout": "Model", "file": p}]}})),
    "plot style": (".json", lambda b, p: ("POST", b.doc().url("/plot/styles"), {"action": "load", "args": {"path": p}})),
    "ifc model": (".ifc", route("/bim/models", kind="bim")),
    "bcf in": (".bcf", route("/bim/bcf/open", kind="bim")),
    "bcf out": (".bcf", route("/bim/bcf/save", kind="bim")),
    "object mesh": (".obj", route("/building/objects", kind="bim", name="Thing")),
    "object graph": (".graph", route("/building/objects", kind="bim", name="Thing")),
    "bar shapes": (".json", plain("/rebar/shape-tables/import")),
    "nc1 looked at": (".txt", route("/building/steel/nc1/view", kind="bim")),
    "life cycle factors": (".csv", route("/perform/lifecycle", kind="bim")),
    "life cycle library": (".csv", plain("/lca/import", kind="clf")),
    "sizes looked at": (".csv", plain("/sizes/preview")),
    "sizes": (".csv", plain("/sizes/import")),
    "point cloud": (".xyz", route("/site/clouds", kind="bim")),
    "surface of points": (".xyz", route("/site/surfaces", kind="bim", name="S")),
    "landxml": (".xml", route("/site/landxml/import", kind="bim")),
    "survey": (".csv", route("/site/do/survey_import", kind="bim")),
    "map": (".geojson", route("/site/do/map_import", kind="bim")),
    "material photo": (".png", route("/concept/materials", kind="bim")),
    "review set": (".dxf", route("/review/sets", kind="bim")),
    "review set relinked": (".dxf", _relink),
    "tool set": (".json", plain("/review/toolsets/import")),
    "board file": (".kicad_pcb", _kicad),
    "size table": (".csv", plain("/toolbox/library/import", "file", family="F", kind="washer")),
    "video": (".webm", lambda b, p: ("PUT", b.doc().url("/storyboards/a/video?path=" + quote(p, safe="")), None)),
}
STATED = {"picture on a sheet": (".png", _mark), "photo of a punch item": (".png", route("/review/punch", "photo", kind="bim", title="T")),
          "search folder": ("", lambda b, p: ("PUT", b.assembly().url("/assembly/settings"), {"search_folders": [p]})),
          "searched folder": ("", _part("find", lambda p: {"folder": [p], "deep": True})), "reloaded from": ("", _part("reload", lambda p: {"folder": [p], "deep": True})),
          "toolbox folder": ("", plain("/toolbox/part", "folder", source={"kind": "washer"})), "knowledge": ("", plain("/knowledge/spaces", "folder", name="n")),
          "nc1 folder": ("/new", route("/building/steel/nc1", "folder", kind="bim")), "plates folder": ("/new", route("/building/steel/plates/dxf", "folder", kind="bim")),
          "sheets folder": ("/new", route("/sheets/publish", kind="bim", format="dxf")), "gerber": ("", _gerber),
          "tool library": ("", plain("/review/toolsets/library"))}


@pytest.mark.parametrize("what", CASES)
def test_the_person_opens_a_file_that_an_agent_may_not(bench, what):
    ext, make = CASES[what]
    path = str(bench.outside / ("secret" + ext))
    method, url, body = make(bench, path)
    with Opened(bench.outside) as hits:
        r = bench.agent(method, url, body)
    assert not hits and "outside the folders granted" in r.text, r.text
    method, url, body = make(bench, path)
    with Opened(bench.outside) as hits:
        r = bench.person(method, url, body)
    assert hits, r.text


@pytest.mark.parametrize("what", [*CASES, *STATED])
def test_a_refusal_does_not_say_whether_the_file_is_there(bench, what):
    ext, make = {**CASES, **STATED}[what]
    if ext.startswith(".") :
        paths = [bench.outside / ("secret" + ext), bench.outside / ("absent" + ext), bench.outside / "no-folder" / ("secret" + ext)]
    else:
        paths = [str(bench.outside) + ext, str(bench.outside / "absent") + ext]
    said = []
    for p in paths:
        with Opened(bench.outside) as hits:
            r = bench.agent(*make(bench, str(p)))
        assert not hits
        said.append((r.status_code, re.sub(r'"(id|doc|created|finished)":("[^"]*"|[\d.]+)', "", r.text.replace(os.path.basename(str(p)), "NAME"))))
    assert "outside the folders granted" in said[0][1]
    assert len(set(said)) == 1, said


def _mcp(name, args):
    from app.automation import mcp

    server = mcp.Server("all", "full", "", True)
    server.legacy = True
    return server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})


@pytest.mark.slow
def test_no_mcp_tool_opens_a_file_outside_the_granted_folders(bench):
    from app.automation import mcp

    kinds = (".fcad", ".json", ".csv", ".png", ".ifc", ".xyz")
    others = ("name", "id", "image", "photo", "weather", "template", "folder", "file", "ids_path", "out", "from", "model", "set", "document")
    drawing, building = bench.doc(), bench.doc("bim")
    found, tried = [], 0
    for name, _text, schema, _ann, _run in mcp.fixed_tools():
        if name in ("team_edit", "formcad_window_state", "formcad_window_capture", "formcad_motion_study", "formcad_command_line", "formcad_script", "formcad_execute"):
            continue
        props = schema["properties"]
        doc = building if "what" in props or name.startswith(("bim_", "bcf_", "ids_", "building_", "sheets_")) else drawing
        calls = []
        for ext in kinds:
            p = str(bench.outside / ("secret" + ext))
            if "values" in props and "what" in props:
                for what in props["what"].get("enum") or []:
                    calls.append({"what": what, "values": {"path": p}, "document": doc.id})
                    if ext == ".png":
                        calls.append({"what": what, "values": {**{k: p for k in others}, "path": p}, "document": doc.id})
            for key, row in props.items():
                if key != "document" and row.get("type") in ("string", None) and "enum" not in row:
                    needed = {k: sample({}, props[k]) for k in schema.get("required", ())}
                    calls.append({**needed, **({"document": doc.id} if "document" in props else {}), key: p})
        for args in calls:
            tried += 1
            with Opened(bench.outside) as hits:
                _mcp(name, args)
            if hits:
                found.append((name, args.get("what", ""), hits[0]))
    assert tried > 1000 and not found, sorted({f[:2] for f in found})


def test_an_agent_reads_a_granted_folder_but_not_through_a_link_out_of_it(bench, data_dir):
    good = bench.granted / "table.csv"
    good.write_text("Configuration,Material\nLong,\n")
    out = bench.outside / "secret.csv"
    (bench.granted / "way.csv").symlink_to(out)
    (bench.granted / "way").symlink_to(bench.outside)
    (bench.granted / "file").symlink_to(bench.outside / "secret.json")
    home = os.path.expanduser("~")
    part = bench.doc("part")
    with granted_folders(data_dir, [bench.granted]):
        assert bench.agent("POST", part.url("/designtable/export"), {"path": str(bench.granted / "made.csv")}).status_code == 200
        with Opened(bench.granted) as hits:
            bench.agent("POST", part.url("/designtable/import"), {"path": str(good)})
        assert hits
        for p in ("way.csv", "way/secret.csv", "../outside.csv", "sub/../../%s/secret.csv" % bench.outside.name):
            with Opened(bench.outside) as hits:
                r = bench.agent("POST", part.url("/designtable/import"), {"path": str(bench.granted / p)})
            assert not hits and "outside the folders granted" in r.text, (p, r.text)
        r = bench.agent("POST", part.url("/designtable/import"), {"path": "~/" + os.path.relpath(out, home)})
        assert "outside the folders granted" in r.text
        (bench.granted / "whole.csv").symlink_to(out)
        with Opened(bench.outside) as hits:
            r = bench.agent("POST", part.url("/designtable/export"), {"path": str(bench.granted / "whole")})
        assert not hits and "outside the folders granted" in r.text
        assert "secret" not in r.text
    assert out.read_text() == "1,2,3\n4,5,6\n"


def _crafted(bench, folder):
    """An assembly in a folder whose component is a part outside it, as a file edited by hand holds it."""
    part = bench.engine.new_doc(template="part")
    part.save(bench.outside / "hidden.fcad")
    part.close()
    d = bench.assembly(folder)
    d.post("/assembly/components", {"path": str(bench.outside / "hidden.fcad"), "relative": False})
    d.save()
    d.close()
    from app.assembly import parts
    from app.doc import container

    parts.forget()
    container.SEEN.discard(os.path.realpath(bench.outside / "hidden.fcad"))
    return folder / "whole.fcad"


def test_a_file_an_agent_may_open_does_not_lead_it_to_one_it_may_not(bench, data_dir):
    whole = _crafted(bench, bench.granted)
    with granted_folders(data_dir, [bench.granted]):
        opened = bench.agent("POST", "/api/docs/open", {"path": str(whole)})
        assert opened.status_code == 200
        d = Doc(bench.engine, opened.json())
        bench.docs.append(d)
        with Opened(bench.outside) as hits:
            for tail in ("/assembly/tree", "/assembly/bom"):
                assert bench.agent("GET", d.url(tail)).status_code == 200
            r = bench.agent("POST", d.url("/assembly/components/C1/edit-in-context"))
        assert not hits and r.status_code >= 400
        with Opened(bench.outside) as hits:
            d.get("/assembly/tree")
        assert hits


def test_the_links_of_a_document_the_person_keeps_elsewhere_still_work_for_an_agent(bench, data_dir):
    whole = _crafted(bench, bench.outside)
    d = bench.engine.open_doc(whole)
    bench.docs.append(d)
    with granted_folders(data_dir, [bench.granted]):
        mine, agents = d.get("/assembly/tree"), bench.agent("GET", d.url("/assembly/tree")).json()
    assert agents == mine


def test_a_picture_the_person_put_on_a_sheet_stays_theirs(bench):
    pic = bench.outside / "photo.png"
    pic.write_bytes((bench.outside / "secret.png").read_bytes())
    d, sid = bench.drawing_set()
    made = d.post("/review/punch", {"title": "Crack", "photo": str(pic)})["result"]
    r = bench.agent("PATCH", d.url("/review/punch/%s" % made["id"]), {"photos": [str(pic)], "note": "seen"})
    assert r.status_code == 200 and r.json()["result"]["photos"] == [str(pic)]
    r = bench.agent("PATCH", d.url("/review/punch/%s" % made["id"]), {"photos": [str(pic), str(bench.outside / "secret.png")]})
    assert r.status_code == 400 and "outside the folders granted" in r.text


def test_the_restricted_profile_knows_the_path_whatever_it_is_called():
    from app.automation import agents, mcp

    tools = {t["name"]: t for t in mcp.tool_list("all")}
    for name in ("cmd_insert", "cmd__insert", "cmd_compare", "cmd_standardsbatch", "cmd_newfromtemplate", "cmd_hatch_patterns", "cmd_open"):
        assert agents._path_schema(tools[name]), name
    assert not agents._path_schema(tools["cmd_line"])
    refused = lambda name, args: agents.path_refusal(tools[name], args, "restricted")
    assert refused("perform_edit", {"what": "lifecycle", "values": {"path": "/tmp/a.csv"}})
    assert refused("review_edit", {"what": "punch", "values": {"title": "T", "photos": ["/tmp/a.png"]}})
    assert refused("formcad_new_document", {"template": "/tmp/a.fcad"})
    assert not refused("formcad_new_document", {"template": "bim"})
    assert not refused("systems_edit", {"what": "run", "values": {"path": [[0, 0, 0], [1000, 0, 0]]}})
    assert not refused("building_edit", {"what": "attach", "values": {"elements": ["W1"], "target": "R1"}})
    assert agents.path_refusal(tools["perform_edit"], {"values": {"path": "/tmp/a.csv"}}, "standard") is None


def test_a_query_written_into_a_route_is_judged_like_any_other(bench):
    from app.automation import ops
    from app.automation.views import local
    from app.core import guard

    mark = guard.CALLER.set("agent")
    try:
        with pytest.raises(ops.OpError, match="names a file or folder"):
            local.call("GET", "/api/knowledge/read?path=/etc/hosts")
    finally:
        guard.CALLER.reset(mark)


def test_the_routes_that_open_any_file_are_closed_to_macros_and_to_agents():
    from app.automation.macros import SCOPE
    from app.automation.views import local
    from app.core import guard

    for path in CLOSED:
        macro = any(path.startswith(p + "/") for p in SCOPE) and guard._macro_route_ok(path, "POST")
        assert not macro, path
        if "{doc_id}" in path:
            mark = guard.CALLER.set("agent")
            try:
                assert not local.permitted("POST", path), path
            finally:
                guard.CALLER.reset(mark)


@pytest.mark.parametrize("tail, method", [("/save-check", "GET"), ("/save-check/agree", "POST")])
def test_asking_what_a_save_would_lose_does_not_look_outside(bench, tail, method):
    d = bench.doc()
    said = []
    for name in ("secret.dxf", "absent.dxf"):
        p = str(bench.outside / name)
        r = bench.agent(method, d.url(tail), {"path": p} if method == "POST" else None, {"path": p} if method == "GET" else None)
        said.append((r.status_code, r.text.replace(name, "NAME")))
    assert said[0] == said[1] and said[0][0] == 403
    assert bench.agent("GET", d.url("/save-check")).status_code == 200


@pytest.mark.slow
def test_no_route_opens_a_file_outside_the_granted_folders(bench):
    """Every route, every field that takes a string. The table above holds the calls that need more than one right field."""
    seen = []

    def fresh():
        bench.close()
        bench.docs = []
        return [bench.doc("bim").id]

    for where, field, ext, hits, _r in survey(bench.engine, bench.agent, fresh, bench.outside):
        seen.append((where, field, ext, hits[0]))
    assert not seen, seen
