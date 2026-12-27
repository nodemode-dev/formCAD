"""The one search an agent needs: a word finds commands, tools and what each of them takes."""

import difflib
import re

from app.automation import ops
from app.automation.ops import OpError

SYNONYMS = {
    "delete": ("erase", "remove"), "remove": ("erase", "delete"), "box": ("rectang", "extrude"), "cube": ("box",), "rectangle": ("rectang",), "polyline": ("pline",), "round": ("fillet",),
    "bevel": ("chamfer",), "drill": ("hole",), "bore": ("hole",), "resize": ("scale",), "duplicate": ("copy",), "label": ("text", "leader"), "annotate": ("dim", "text", "leader"),
    "measure": ("dist", "area", "bodies", "mass"), "weight": ("mass", "bodies"), "mass": ("bodies", "mass"), "volume": ("mass", "bodies"), "dimension": ("dim", "dimlinear", "dimradius", "dimdiameter", "dimaligned"), "print": ("plot", "additive", "export"),
    "picture": ("picture", "render", "imageattach"), "image": ("picture", "render", "imageattach"), "screenshot": ("picture", "capture"), "pdf": ("export", "plot", "publish"), "ifc": ("building_export", "bim"), "step": ("export",),
    "door": ("building_add", "bdoor"), "window": ("building_add", "bwindow"), "wall": ("building_add", "bwall"), "room": ("building_add", "spaces", "building_query", "building_data"), "house": ("building_add",), "storey": ("building_add",),
    "floor": ("building_add", "bslab"), "toolpath": ("cam", "formcad_cam_start"), "mill": ("cam",), "gcode": ("cam", "camexport"), "simulate": ("sim", "formcad_sim_start"), "stress": ("sim",),
    "estimate": ("takeoff", "costing"), "quantity": ("takeoff", "building_data"), "schedule": ("building_data",), "road": ("site_edit",), "terrain": ("site_edit",), "rebar": ("steel_edit",),
    "beam": ("building_add", "bbeam", "steel_edit"), "issue": ("bcf", "review_edit"), "comment": ("review_edit", "bcf_add"), "markup": ("review_edit",), "join": ("join", "union", "boolean"),
    "subtract": ("subtract", "boolean", "cut"), "group": ("group", "block"), "symbol": ("block", "insert"), "array": ("array", "pattern"), "pocket": ("cam", "camop"), "support": ("additive",), "supports": ("additive",), "slice": ("section", "additive"), "tag": ("sheets_edit", "leader"),
    "sheet": ("sheets_edit", "layout"), "variable": ("setvar", "variable"), "setting": ("setvar",), "translate": ("move",), "save": ("saveas", "formcad_save_document"),
}
STOP = frozenset("list a an the to of in on for with and or my this that into from is are as by at it be do how i want make create add new draw put set get show between two one all each out off up some any its their can like as new".split())
WEAK = frozenset({"object", "objects", "point", "points", "part", "drawing", "shape", "model", "thing"})
FULL = 6


def _words(text: str) -> list:
    raw = [w for w in re.split(r"[^a-z0-9]+", str(text).lower()) if w]
    kept = [w for w in raw if w not in STOP]
    return kept or raw


def _stem(w: str) -> str:
    for tail in ("ings", "ing", "ies", "es", "s", "ed"):
        if len(w) - len(tail) >= 3 and w.endswith(tail):
            return w[: -len(tail)] + ("y" if tail == "ies" else "")
    return w


def _score(words: list, name: str, names: list, label: str, text: str) -> float:
    hay = set(_words(label)) | {_stem(w) for w in _words(label)}
    body = set(_words(text)) | {_stem(w) for w in _words(text)}
    low = name.lower()
    parts = set(re.split(r"[^a-z0-9]+", low))
    total, hits = 0.0, 0
    for w in words:
        s, best = _stem(w), 0.0
        if low == w or w in names:
            best = 12.0 if len(words) == 1 else 9.0
        elif w in parts or s in parts:
            best = 8.0
        elif w in hay or s in hay:
            best = 7.0
        elif len(s) > 2 and (low.startswith(s) or low.endswith(s)):
            best = 5.0
        elif len(s) > 3 and s in low:
            best = 4.0
        elif w in body or s in body:
            best = 1.5
        for other in SYNONYMS.get(w, ()) + SYNONYMS.get(s, ()):
            if other == low or other in names:
                best = max(best, 8.5)
            elif other in parts:
                best = max(best, 4.0)
        total += best * (0.4 if w in WEAK and len(words) > 1 else 1.0)
        hits += best > 0
    return total + 2.0 * (hits - 1) if hits else 0.0


def command_view(spec, unit: str = "", full: bool = True) -> dict:
    from app.automation import forms, params

    row = {"command": spec.name, "does": (spec.description or spec.label or spec.name.title()), "changes": forms._kind_of(spec) != "read"}
    if spec.execute is None:
        row["how"] = "Only by typing: formcad_command_line {text: '%s ...'}." % spec.name.upper()
        return row
    if not full:
        return row
    row["takes"] = params.described(spec, unit)
    need = params.needed(spec)
    if need:
        row["needs"] = need
    if not row["takes"]:
        row["takes_note"] = "No parameters are known. If it asks for something, answer with inputs: a list of what a person would type."
    return row


def tool_view(tool: dict, full: bool = True) -> dict:
    text = tool["description"]
    row = {"command": tool["name"], "does": text if full else re.split(r"(?<=[.:]) ", text, maxsplit=1)[0][:200], "changes": not (tool.get("annotations") or {}).get("readOnlyHint")}
    if full:
        schema = tool["inputSchema"]
        props = {}
        for k, v in schema.get("properties", {}).items():
            if k == "document":
                continue
            said = [v["type"] if isinstance(v.get("type"), str) else ""]
            if v.get("enum"):
                said.append("one of " + ", ".join(map(str, v["enum"])))
            if v.get("description"):
                said.append(v["description"])
            props[k] = "; ".join(x for x in said if x)
        row["takes"] = props
        if schema.get("required"):
            row["needs"] = list(schema["required"])
    return row


def _unit(document: str) -> str:
    from app.automation import honest

    try:
        return honest.units(ops.document(document))["units"]
    except OpError:
        return ""


def find(query: str = "", name: str = "", limit: int = 12, document: str = "", offered=None) -> dict:
    from app.automation import forms, mcp
    from app.cmd import barred, registry

    registry.load_modules()
    unit = _unit(document)
    tools = [t for t in mcp.tool_list("all") if not t["name"].startswith("cmd_") and (offered is None or offered(t))]
    if name:
        word = name.strip()
        hit = next((t for t in tools if t["name"] == word), None)
        if hit is not None:
            return {"found": [tool_view(hit)], "run_with": "formcad_execute {command: '%s', args: {...}}" % hit["name"]}
        spec = registry.resolve(forms.command_of(word) or word)
        if spec is None:
            near = difflib.get_close_matches(word.lower(), list(registry.COMMANDS) + [t["name"] for t in tools], 5, 0.55)
            raise OpError("There is no command or tool %s.%s" % (word, " Close to it: %s." % ", ".join(near) if near else " Search with query and plain words."))
        if spec.name in barred.AGENT_BARRED:
            raise OpError("%s is not open to agents; a person runs it in the FormCAD window." % spec.name.upper())
        return {"found": [command_view(spec, unit)], "run_with": "formcad_execute {command: '%s', args: {...}}" % spec.name}
    words = _words(query)
    if not words:
        raise OpError("Give query, a few plain words such as 'round an edge', or name, one command or tool.")
    rows = []
    for t in tools:
        s = _score(words, t["name"], [], t["title"], t["description"])
        if s > 0:
            rows.append((s + 0.5, t["name"], t, None))
    for spec in registry.COMMANDS.values():
        if spec.name in barred.AGENT_BARRED:
            continue
        s = _score(words, spec.name, list(spec.aliases), spec.label, "%s %s" % (spec.description, spec.menu))
        if s > 0:
            rows.append((s + (0.3 if spec.execute is not None else 0) - (1.0 if spec.name.startswith("-") else 0), spec.name, None, spec))
    rows.sort(key=lambda r: (-r[0], len(r[1]), r[1]))
    limit = max(1, min(int(limit), 50))
    found = []
    room = 9000
    for n, (_s, _name, tool, spec) in enumerate(rows[:limit]):
        view = tool_view(tool, n < FULL) if tool is not None else command_view(spec, unit, n < FULL)
        size = len(mcp.shorten.dump(view))
        if size > room and n:
            view = tool_view(tool, False) if tool is not None else command_view(spec, unit, False)
            size = 200
        room -= size
        found.append(view)
    out = {"query": query, "total": len(rows), "found": found, "run_with": "formcad_execute {command, args}, or several at once with formcad_steps"}
    if any("takes" not in f and "how" not in f for f in found):
        out["more"] = "Ask with name for what one of the others takes."
    if not found:
        out["more"] = "Nothing matches. Try other words, such as the English name of the command."
    return out


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        return _result(find(str(a.get("query") or ""), str(a.get("name") or ""), a.get("limit", 12), str(a.get("document") or "")))

    desc = (
        "Find what FormCAD can do, by plain words ('door in a wall', 'export ifc', 'round an edge'), in about 900 commands and all further tools: "
        "buildings, sheets, takeoff, PDF review, roads, steel, machining, simulation, files. The best hits come with every parameter, its kind and unit; "
        "name gives one in full. Run it with formcad_execute or formcad_steps."
    )
    schema = _obj({
        "query": {"type": "string", "description": "Plain words for the task."},
        "name": {"type": "string", "description": "One command or tool by its exact name, instead of query."},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "The most hits to return; 12 when left out."},
        "document": DOC,
    })
    return [("formcad_search", desc, schema, _ann("Search the commands and tools", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
