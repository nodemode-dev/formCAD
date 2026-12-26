"""Further jobs of the building, sheet, review and takeoff tools. Each is offered only when this FormCAD has the route or command behind it."""

import importlib
from urllib.parse import urlencode

from app.automation import ops, takeoffwords
from app.automation.views import local, names
from app.automation.views.bim import _doc

PHASES = {
    "phases": ("GET", "phases"), "phase_add": ("POST", "phases"), "phase_rename": ("PATCH", "phases/{id}"), "phase_remove": ("DELETE", "phases/{id}"), "phase_show": ("POST", "phases/show"), "phase_give": ("POST", "phases/give"),
    "worksets": ("GET", "worksets"), "workset_add": ("POST", "worksets"), "workset_edit": ("PATCH", "worksets/{id}"), "workset_remove": ("DELETE", "worksets/{id}"), "workset_give": ("POST", "worksets/give"),
    "room_types": ("GET", "room-types"), "room_type_add": ("POST", "room-types"), "room_type_edit": ("PATCH", "room-types/{id}"), "room_type_remove": ("DELETE", "room-types/{id}"), "room_type_give": ("POST", "room-types/give"),
    "names": ("GET", "values"), "ids_check": ("POST", "ids-check"),
}
PHASES_TEXT = (
    "Phases, worksets and room types of the building, and its checks. 'names' lists every field each kind of element takes; 'phases', 'worksets' and 'room_types' list what there is; "
    "'phase_add' ({name, after}); 'phase_rename' ({id, name}); 'phase_give' ({elements, phase built in, demolished in}); 'phase_show' ({phase, filter all|complete|before|changes}); "
    "'workset_add' ({name}); 'workset_edit' ({id, ...name, open, visible}); 'workset_give' ({elements, workset}); 'room_type_add' and 'room_type_edit' ({id, name, floor, ceiling, finishes}) make floors and ceilings for a kind of room; "
    "'room_type_give' ({rooms, room_type}); 'ids_check' ({ids_path, schema_name, bcf_out}) checks the project's own building against an IDS file as its IFC export would be. "
    "building_add then also takes the kinds ramp and separator, and slant (degrees) for a wall."
)
REVIEW = {
    "signatures": ("GET", "/sets/{sid}/signatures"), "layers": ("GET", "/sets/{sid}/layers"), "form": ("GET", "/sets/{sid}/form"), "set_layers": ("PUT", "/sets/{sid}/layers"), "fill_form": ("PUT", "/sets/{sid}/form"),
    "redact_mark": ("POST", "/sets/{sid}/redact/mark"), "redact": ("POST", "/sets/{sid}/redact"), "linked": ("POST", "/sets/{sid}/linked"),
    "compare_sets": ("GET", "/compare-sets"), "compare_sets_sheet": ("POST", "/compare-sets/sheet"), "compare_sets_export": ("POST", "/compare-sets/export"), "carry_marks": ("POST", "/carry-marks"),
}
REVIEW_TEXT = (
    " Also: 'signatures', 'layers', 'form' ({set}) read a PDF's signatures, layers and form fields; 'set_layers' ({set, layers {name: true}}); 'fill_form' ({set, values {field: value}}); "
    "'redact_mark' ({set, words, whole, pages}) marks and 'redact' ({set, path, places [{page, box in mm}], use, pictures}) removes content for good in a new file; 'linked' ({set, path}) writes a copy with links; "
    "'compare_sets', 'compare_sets_sheet', 'compare_sets_export' ({a_set, b_set, by, a_page, b_page, path}) compare two issues; 'carry_marks' ({a_set, b_set, by, only_open, pins}) takes marks over."
)
ROUNDS = ("rfi", "submittal", "reviewround", "transmittal", "requeststep", "requestedit", "requestlist", "requestexport", "reviewshare")
STEEL = {
    "set": ("GET", "set"), "set_make": ("POST", "set"), "set_issue": ("POST", "set/issue"), "member_sheet": ("POST", "sheet"), "package": ("POST", "package"), "nc1_import": ("POST", "nc1/import"),
}
STEEL_TEXT = (
    " Also: 'set' shows the state of the shop drawing set; 'set_make' ({paper, parts}) draws all of it, arrangement, assemblies and parts; 'member_sheet' ({member, type assembly|part}) one sheet; "
    "'set_issue' ({text, by, date}) gives the changed sheets the next revision letter; 'package' ({folder}) writes drawings, NC1 files and lists; "
    "'nc1_import' ({paths of files or a folder, storey, at, copies}) brings NC1 pieces into the model."
)


def _jobs(have) -> list:
    """What the takeoff command does beyond the tool's own words."""
    from app.cmd.commands import takeoffjob

    return [w for w in takeoffjob.WHAT if w not in have]


def _paths(router: str) -> set:
    try:
        return {(m, r.path) for r in importlib.import_module("app.routers." + router).router.routes for m in getattr(r, "methods", None) or ()}
    except ImportError:
        return set()


def _wider(entry, whats, text: str, handler):
    """A tool that takes further words for what; every other word goes to the tool as it was."""
    name, desc, schema, ann, first = entry
    props = dict(schema["properties"])
    props["what"] = dict(props["what"], enum=list(dict.fromkeys([*props["what"]["enum"], *whats])))
    return name, desc + text, dict(schema, properties=props), ann, lambda a: handler(a) if str(a.get("what") or "") in whats else first(a)


def _sheet_edit(a):
    from app.automation.mcp import _result

    doc, vals = _doc(a), names.values(a)
    return _result(local.json_of("PATCH", "/api/docs/%s/sheets/sheets/%s" % (doc.id, str(vals.pop("sheet", "") or "")), body=vals))


def _review(a):
    from app.automation.mcp import _result

    doc, vals = _doc(a), names.values(a)
    method, tail = REVIEW[a["what"]]
    path = "/api/docs/%s/review%s" % (doc.id, tail.replace("{sid}", str(vals.pop("set", "") or "")) if "{sid}" in tail else tail)
    if method == "GET":
        ask = {k: str(vals.get(k)) for k in ("a_set", "b_set", "by") if vals.get(k)}
        return _result(local.json_of("GET", path + ("?" + urlencode(ask) if ask else "")))
    return _result(local.json_of(method, path, body=vals))


def _job(a):
    from app.automation.mcp import _result

    r = ops.execute(_doc(a), "takeoffjob", {"what": a["what"], "values": a.get("values") or {}})
    return _result(r, not r["ok"])


def _steel(a):
    from app.automation.mcp import _result

    doc, vals = _doc(a), names.values(a)
    method, tail = STEEL[a["what"]]
    path = "/api/docs/%s/building/steel/%s" % (doc.id, tail)
    return _result(local.json_of("GET", path) if method == "GET" else local.json_of(method, path, body=vals))


def _phases(a):
    from app.automation.mcp import _result
    from app.automation.views.services import _fill

    doc, vals = _doc(a), names.values(a)
    method, tail = PHASES[a["what"]]
    path = "/api/docs/%s/building/%s" % (doc.id, _fill(tail, vals))
    return _result(local.json_of(method, path) if method in ("GET", "DELETE") else local.json_of(method, path, body=vals))


def extend(tools: list) -> list:
    from app.automation.mcp import DOC, _ann, _obj
    from app.cmd import registry

    registry.load_modules()
    out = []
    review = _paths("review") | _paths("review_pdf")
    works = [w for w, (m, tail) in REVIEW.items() if (m, "/docs/{doc_id}/review" + tail) in review]
    for entry in tools:
        if entry[0] == "sheets_edit":
            text = " 'sheet_edit' ({sheet, name, number, paper}) changes a sheet"
            if "brevision" in registry.COMMANDS:
                text += "; it also takes revision {code, date, text, by} (every true for all sheets), cloud {box, view, rev}, cloud_remove, revision_remove and arrange"
            entry = _wider(entry, ("sheet_edit",), text + ".", _sheet_edit)
        elif entry[0] == "review_edit":
            if works:
                entry = _wider(entry, works, REVIEW_TEXT if len(works) == len(REVIEW) else " Also: %s." % ", ".join(works), _review)
            rounds = [c for c in ROUNDS if c in registry.COMMANDS]
            if rounds:
                entry = (entry[0], entry[1] + " Requests for information, submittals, review rounds and transmittals are the commands %s; formcad_search tells what each takes." % ", ".join(rounds), *entry[2:])
        elif entry[0] == "takeoff_edit" and "takeoffjob" in registry.COMMANDS:
            jobs = _jobs(entry[2]["properties"]["what"]["enum"])
            entry = _wider(entry, jobs, " Prices, crews, alternates, quotes, markups, the bid letter and quantities from DXF, DWG or IFC files, as the command takeoffjob does them: %s. With look true, file, price_import and job_prices only show the change." % ", ".join(jobs), _job)
            entry[2]["properties"]["values"] = {"type": "object", "description": "What each further job takes, prices always without the currency sign: " + takeoffwords.told()}
        elif entry[0] == "steel_edit" and ("POST", "/docs/{doc_id}/building/steel/set") in _paths("steel"):
            entry = _wider(entry, tuple(STEEL), STEEL_TEXT, _steel)
        out.append(entry)
    if ("GET", "/docs/{doc_id}/building/phases") in _paths("buildingtypes"):
        schema = _obj({"what": {"type": "string", "enum": list(PHASES), "description": "What to do."}, "values": {"type": "object", "description": "The values of what, by name."}, "document": DOC}, ["what"])
        out.append(("building_phases", PHASES_TEXT, schema, _ann("Phases, worksets and room types", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False), _phases))
    return out
