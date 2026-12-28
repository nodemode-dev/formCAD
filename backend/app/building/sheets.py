import copy
import math
import os
import re
from datetime import datetime

from app.building import annotate as N
from app.building import drawer
from app.building import drawings as D
from app.building import model as M
from app.building import phases
from app.building import sheetwork as W
from app.core.eastern import EASTERN
from app.core.outputs import checked
from app.doc import layouts as LO
from app.doc import papers
from app.doc import tables as T
from app.doc.document import Document
from app.doc.entities import Arc, Circle, Hatch, LwPolyline, Text
from app.doc.model import Drawing, layout_space
from app.site import plansheets as SITE

SCHEMA = 1
HEADER = "SHEETS"
TYPES = ("plan", "section", "elevation", "axon", "schedule", "drawlist", "member", "bending", "assembly", "arrangement", "part", "bars", "legend") + SITE.TYPES
DRAWN = ("plan", "section", "elevation", "axon")
TABLES = ("schedule", "drawlist", "bending", "legend", "sitetable")
PAGED = ("schedule", "drawlist", "bending")
TEMPLATE = ("scale", "detail", "renovation", "cut", "dims", "grids", "hide", "tags", "marks", "fill", "look", "phase", "phase_filter")
LEGENDS = ("wall", "slab", "roof", "ceiling", "door", "window", "column", "beam", "stair", "keynote", "room", "department", "occupancy", "floor", "zone")
SIDES = ("north", "south", "east", "west")
DETAILS = ("auto", "coarse", "medium", "fine")
SCALES = (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000)
SHEET_KEYS = ("number", "name", "paper", "revision", "every", "revision_remove", "cloud", "cloud_remove", "arrange")
SHEET_SCALES = (50, 100, 200, 500, 1000)
SEEN = 1500
MAX_VIEWS = 500
MAX_SHEETS = 256
BORDER = (20.0, 10.0, 10.0, 10.0)
STRIP = 70.0
GAP = 12.0
TITLE_BAND = 12.0
ROW = 6.0
TITLE_FIELDS = ("office", "client", "number", "author", "checker", "issue", "status")
LAYERS = {
    "A-CUT": (7, 50, "Continuous"), "A-CUT-PATT": (8, 9, "Continuous"), "A-CUT-LAYR": (8, 13, "Continuous"),
    "A-BEYOND": (7, 18, "Continuous"), "A-FURN": (8, 13, "Continuous"), "A-STAIR": (7, 18, "Continuous"),
    "A-OVHD": (8, 13, "HIDDEN"), "A-DEMO": (1, 25, "DASHED"), "A-DOOR": (7, 25, "Continuous"), "A-GLAZ": (5, 18, "Continuous"),
    "A-TAGS": (7, 18, "Continuous"), "A-AREA-IDEN": (7, 25, "Continuous"), "A-GRID": (8, 13, "CENTER"), "A-GRID-IDEN": (7, 18, "Continuous"),
    "A-DIMS": (7, 13, "Continuous"), "A-SECT-MARK": (7, 35, "Continuous"), "A-ELEV-MARK": (7, 35, "Continuous"), "A-GRND": (7, 70, "Continuous"),
    "A-LEVL": (8, 13, "DASHED"), "A-CLNG": (8, 13, "Continuous"), "A-HOLE": (8, 13, "DASHED"), "A-AREA-PATT": (9, 9, "Continuous"), "A-ANNO-NOTE": (7, 18, "Continuous"), "A-ANNO-LOST": (1, 25, "Continuous"),
    "A-DETL": (7, 25, "Continuous"), "A-DETL-DASH": (7, 18, "DASHED"), "A-DETL-PATT": (8, 9, "Continuous"), "A-ANNO-CROP": (8, 9, "Continuous"), "A-CALL-MARK": (7, 35, "DASHED"), "A-ANNO-TTLB": (7, 25, "Continuous"), "A-ANNO-BRDR": (7, 50, "Continuous"), "A-ANNO-TEXT": (7, 18, "Continuous"),
    "A-ANNO-TABL": (7, 18, "Continuous"), "A-ANNO-REVC": (1, 35, "Continuous"), "S-REBAR": (1, 25, "Continuous"), "S-REBAR-TAG": (1, 13, "Continuous"),
    **SITE.LAYERS,
}


HATCH_SCALE = {"AR-CONC": 0.3, "NET": 0.5, "DOTS": 0.5, "ANSI31": 0.6, "ANSI33": 0.6}


class SheetError(ValueError):
    pass


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "views": {}, "sheets": [], "rules": [], "titles": {k: "" for k in TITLE_FIELDS}, "templates": {}, "keynotes": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        for k, v in copy.deepcopy(raw).items():
            base[k] = v
    else:
        base["made"] = []
    if int(base.get("schema", 1)) > SCHEMA:
        raise SheetError("These sheets were written with schema %s by a newer FormCAD; this version reads schema %d." % (base.get("schema"), SCHEMA))
    base["_site"] = lambda: _site_header(d)
    base["_house"] = lambda: M.header(d)
    return base


def _site_header(d) -> dict:
    from app.site.store import header as site_header

    return site_header(d)


def site_of(S: dict) -> dict:
    if "_site" not in S:
        raise SheetError("The project has no site to draw.")
    return S["_site"]()


def save(d, S: dict) -> None:
    d.set_header(HEADER, copy.deepcopy({k: v for k, v in S.items() if k not in ("_site", "_house")}))


def _new_id(S: dict, prefix: str) -> str:
    while True:
        n = "%s%d" % (prefix, S["next"])
        S["next"] += 1
        if n not in S["views"] and n not in S.get("templates", {}) and not any(s["id"] == n for s in S["sheets"]):
            return n


def _scale(v) -> int:
    try:
        s = int(round(float(v)))
    except (TypeError, ValueError):
        raise SheetError("A scale is a number, 100 for 1:100.")
    if s not in SCALES:
        raise SheetError("A scale is one of %s." % ", ".join("1:%d" % x for x in SCALES))
    return s


def _label(S: dict) -> str:
    used = {v.get("label") for v in S["views"].values()}
    for i in range(26 * 27):
        lab = chr(65 + i % 26) if i < 26 else chr(64 + i // 26) + chr(65 + i % 26)
        if lab not in used:
            return lab
    return "?"


def norm_view(h: dict, S: dict, raw: dict, old: dict | None = None) -> dict:
    v = dict(old or {})
    v.update({k: raw[k] for k in raw if raw[k] is not None})
    t = str(v.get("type") or "")
    if t not in TYPES:
        raise SheetError("A view is one of %s." % ", ".join(TYPES))
    out = {"id": v.get("id") or "", "type": t, "name": str(v.get("name") or "")[:80], "scale": _scale(v.get("scale", 100 if t in ("plan", "section", "elevation", "arrangement") else 200 if t == "axon" else 1))}
    out["detail"] = str(v.get("detail") or "auto")
    if out["detail"] not in DETAILS:
        raise SheetError("Detail is auto, coarse, medium or fine.")
    out["renovation"] = str(v.get("renovation") or "all")
    if out["renovation"] not in D.RENOVATION:
        raise SheetError("A renovation filter is all, existing or proposed.")
    if t in DRAWN:
        known = {x["id"] for x in phases.of(h)["list"]}
        out.update(phases.wanted(h, {**v, "phase": v.get("phase") if v.get("phase") in known or "phase" in raw else None}))
    if t in SITE.TYPES:
        return SITE.norm(site_of(S), v, out)
    if t == "plan":
        sid = str(v.get("storey") or "")
        st = M.storey(h, sid)
        out["storey"] = sid
        out["cut"] = M.num(v.get("cut", 1200.0), "cut height", 1.0, 1e5)
        out["dims"] = bool(v.get("dims", True))
        out["grids"] = bool(v.get("grids", True))
        out["name"] = out["name"] or "%s plan" % st["name"]
    elif t == "section":
        out["p0"], out["p1"] = M.pt(v.get("p0"), "p0"), M.pt(v.get("p1"), "p1")
        if math.dist(out["p0"], out["p1"]) < 10.0:
            raise SheetError("A section line is at least 10 mm long.")
        out["depth"] = M.num(v.get("depth", 20000.0), "depth", 10.0, 1e6)
        out["label"] = str(v.get("label") or (old or {}).get("label") or _label(S))[:3]
        out["name"] = out["name"] or "Section %s" % out["label"]
    elif t == "elevation":
        out["side"] = str(v.get("side") or "south")
        if out["side"] not in SIDES:
            raise SheetError("An elevation looks from north, south, east or west.")
        out["label"] = str(v.get("label") or (old or {}).get("label") or _label(S))[:3]
        out["name"] = out["name"] or "%s elevation" % out["side"].capitalize()
    elif t == "arrangement":
        sid = str(v.get("storey") or "")
        st = M.storey(h, sid)
        out["storey"] = sid
        out["name"] = out["name"] or "%s steel arrangement" % st["name"]
    elif t == "bars":
        from app.building import rebarviews

        out["element"] = rebarviews.member_of(h, str(v.get("element") or ""))["id"]
        if "scale" not in raw and not old:
            out["scale"] = rebarviews.fitting(h, out["element"])
        out["name"] = out["name"] or "Bars of %s" % out["element"]
    elif t == "part":
        from app.building import fabrication

        out["element"], out["piece"] = str(v.get("element") or ""), str(v.get("piece") or "")
        kind, p = fabrication.piece(h, out["element"], out["piece"])
        if "scale" not in raw and not old:
            span = max(p["w"], p["h"]) if kind == "plate" else p["L"]
            out["scale"] = next((s for s in SCALES if s >= 2 and span / s <= 110.0), SCALES[-1])
        out["name"] = out["name"] or out["piece"]
    elif t in ("member", "assembly"):
        eid = str(v.get("element") or "")
        el = h["elements"].get(eid)
        if el is None or el["kind"] not in ("column", "beam"):
            raise SheetError("A shop or assembly drawing names a column or a beam.")
        out["element"] = eid
        if "scale" not in raw and not old:
            from app.building import steel

            a, b = steel.axis(h, el)
            span = float(math.dist(a, b)) + 60.0 * 20
            out["scale"] = next((s for s in SCALES if s >= 10 and span / s <= 260.0), SCALES[-1])
        out["name"] = out["name"] or "%s %s" % (eid, el["profile"].get("name") or "")
    elif t == "bending":
        out["name"] = out["name"] or "Bending schedule"
    elif t == "axon":
        out["azimuth"] = M.num(v.get("azimuth", 225.0), "azimuth", -360, 360)
        out["altitude"] = M.num(v.get("altitude", 30.0), "altitude", 5, 85)
        out["name"] = out["name"] or "3D view"
    elif t == "legend":
        out["of"] = str(v.get("of") or "wall")
        if out["of"] not in LEGENDS:
            raise SheetError("A legend lists one of %s." % ", ".join(LEGENDS))
        out["name"] = out["name"] or {"keynote": "Keynotes", "floor": "Floor finishes"}.get(out["of"], "%s legend" % out["of"].capitalize())
    elif t == "schedule":
        out["schedule"] = str(v.get("schedule") or "door")
        own = (h.get("schedules") or {}).get(out["schedule"])
        if out["schedule"] not in D.SCHEDULES and own is None:
            raise SheetError("A schedule lists doors, windows or spaces, or names one of the project's schedules.")
        if own is not None and own["source"] not in ("wall", "door", "window", "space", "slab", "roof", "column", "beam", "stair", "railing", "curtain", "object", "rebar", "connection", "mass", "element", "steel"):
            raise SheetError("Only schedules of the building, steel and rebar go on sheets.")
        out["name"] = out["name"] or (own["name"] if own else "%s schedule" % out["schedule"].capitalize())
    else:
        out["name"] = out["name"] or "Drawing list"
    if t in DRAWN:
        _more(h, S, v, out)
    if t in PAGED and v.get("page"):
        out["page"] = v["page"]
    return out


def _more(h: dict, S: dict, v: dict, out: dict) -> None:
    hide = [str(k) for k in v.get("hide") or [] if k in M.KINDS]
    if hide:
        out["hide"] = sorted(set(hide))
    if v.get("without"):
        out["without"] = sorted({str(k)[:80] for k in v["without"]})[:200]
    for k in ("tags", "marks"):
        if v.get(k) is False:
            out[k] = False
    if v.get("template"):
        if v["template"] not in S["templates"]:
            raise SheetError("No view template %s." % v["template"])
        out["template"] = v["template"]
    crop = v.get("crop")
    if crop:
        c = [M.num(x, "crop") for x in crop][:4]
        if len(c) != 4:
            raise SheetError("A crop is [x0, y0, x1, y1] in the view.")
        c = [min(c[0], c[2]), min(c[1], c[3]), max(c[0], c[2]), max(c[1], c[3])]
        if c[2] - c[0] < 10.0 or c[3] - c[1] < 10.0:
            raise SheetError("A crop is at least 10 mm wide and high.")
        out["crop"] = c
    if v.get("notes"):
        out["notes"] = v["notes"]
    if v.get("parent") in S["views"]:
        out["parent"] = v["parent"]
        out["label"] = str(v.get("label") or _label(S))[:3]
    if out["type"] == "plan":
        if v.get("look") == "up":
            out["look"] = "up"
            if v.get("name") in (None, "", "%s plan" % M.storey(h, out["storey"])["name"]):
                out["name"] = "%s ceiling plan" % M.storey(h, out["storey"])["name"]
        fill = str(v.get("fill") or "")
        if fill not in N.FILLS:
            raise SheetError("An area plan is coloured by %s." % ", ".join(N.FILLS[1:]))
        if fill:
            out["fill"] = fill
    if out["type"] == "elevation":
        if v.get("p0") and v.get("p1"):
            out["p0"], out["p1"] = M.pt(v["p0"], "p0"), M.pt(v["p1"], "p1")
            if math.dist(out["p0"], out["p1"]) < 10.0:
                raise SheetError("An elevation line is at least 10 mm long.")
            out["depth"] = M.num(v.get("depth", 50000.0), "depth", 10.0, 1e6)
        if v.get("mark"):
            out["mark"] = M.pt(v["mark"], "mark")


def add_view(h: dict, S: dict, raw: dict) -> dict:
    if len(S["views"]) >= MAX_VIEWS:
        raise SheetError("A project holds at most %d views." % MAX_VIEWS)
    v = norm_view(h, S, raw)
    v["id"] = _new_id(S, "V")
    S["views"][v["id"]] = v
    return v


def edit_view(h: dict, S: dict, vid: str, raw: dict) -> dict:
    old = S["views"].get(vid)
    if old is None:
        raise SheetError("No view %s." % vid)
    pin(h, S, vid)
    v = norm_view(h, S, {k: x for k, x in raw.items() if k not in ("id", "type", "notes", "parent")}, old)
    v["id"] = vid
    S["views"][vid] = v
    return v


def remove_view(S: dict, vid: str) -> None:
    if S["views"].pop(vid, None) is None:
        raise SheetError("No view %s." % vid)
    for v in S["views"].values():
        if v.get("parent") == vid:
            v.pop("parent")
    for s in S["sheets"]:
        s["views"] = [p for p in s["views"] if p["view"] != vid]
        if s.get("clouds"):
            s["clouds"] = [c for c in s["clouds"] if c.get("view") != vid]


def _paper(name) -> dict:
    rec = papers.lookup(name or "A1")
    if rec is None:
        raise SheetError('Paper "%s" is not known.' % name)
    return rec


def sheet_of(S: dict, sid: str) -> dict:
    for s in S["sheets"]:
        if s["id"] == sid or s["number"] == sid:
            return s
    raise SheetError("No sheet %s." % sid)


def add_sheet(S: dict, raw: dict) -> dict:
    if len(S["sheets"]) >= MAX_SHEETS:
        raise SheetError("A set holds at most %d sheets." % MAX_SHEETS)
    paper = _paper(raw.get("paper") or "A1")
    used = {s["number"] for s in S["sheets"]}
    number = str(raw.get("number") or next(n for n in ("A-%03d" % k for k in range(101, 10000)) if n not in used))[:20]
    if any(s["number"] == number for s in S["sheets"]):
        raise SheetError("Sheet number %s is taken." % number)
    s = {"id": _new_id(S, "S"), "number": number, "name": str(raw.get("name") or "Sheet")[:80], "paper": paper["name"], "views": []}
    S["sheets"].append(s)
    return s


def edit_sheet(S: dict, sid: str, raw: dict) -> dict:
    s = sheet_of(S, sid)
    wrong = sorted(set(raw) - set(SHEET_KEYS))
    if wrong:
        raise SheetError("A sheet has no %s. It takes %s." % (", ".join(wrong), ", ".join(SHEET_KEYS)))
    if raw.get("number") is not None:
        n = str(raw["number"])[:20]
        if any(o["number"] == n and o is not s for o in S["sheets"]):
            raise SheetError("Sheet number %s is taken." % n)
        s["number"] = n
    if raw.get("name") is not None:
        s["name"] = str(raw["name"])[:80]
    if raw.get("paper") is not None:
        s["paper"] = _paper(raw["paper"])["name"]
    if raw.get("revision") is not None:
        for o in S["sheets"] if raw.get("every") else [s]:
            W.revise(o, raw["revision"])
    if raw.get("revision_remove"):
        W.unrevise(s, str(raw["revision_remove"]))
    if raw.get("cloud") is not None:
        W.cloud(S, s, raw["cloud"])
    if raw.get("cloud_remove"):
        W.uncloud(s, str(raw["cloud_remove"]))
    if raw.get("arrange"):
        settle(S["_house"](), S, s)
    return s


def remove_sheet(S: dict, sid: str) -> None:
    s = sheet_of(S, sid)
    S["sheets"].remove(s)


def place(S: dict, sid: str, vid: str, at=None) -> dict:
    s = sheet_of(S, sid)
    if vid not in S["views"]:
        raise SheetError("No view %s." % vid)
    old = next((p for p in s["views"] if p["view"] == vid), None)
    rec = {**(old or {}), "view": vid}
    if at is not None:
        rec["at"] = M.pt(at, "at")
    if old is None:
        s["views"].append(rec)
    else:
        s["views"][s["views"].index(old)] = rec
    return s


def markers(S: dict, h: dict) -> list:
    out = []
    on = sheets_of(S)
    for v in S["views"].values():
        if v.get("parent"):
            continue
        rec = {"type": v["type"], "label": v.get("label", ""), "sheet": on.get(v["id"], ""), "view": v["id"]}
        if v["type"] == "section":
            out.append({**rec, "p0": v["p0"], "p1": v["p1"], "depth": v["depth"]})
        elif v["type"] == "elevation":
            try:
                p0, p1, depth = N.line_of(h, v)
            except D.DrawingError:
                continue
            out.append({**rec, "p0": p0, "p1": p1, "depth": depth, "mark": v.get("mark")})
    return out


def sheets_of(S: dict) -> dict:
    return {p["view"]: s["number"] for s in S["sheets"] for p in s["views"]}


def effective(S: dict, v: dict) -> dict:
    t = (S.get("templates") or {}).get(v.get("template") or "")
    return {**v, **{k: x for k, x in t["fields"].items() if k in TEMPLATE and (k in v or k in ("hide", "tags", "marks", "fill", "look", "phase", "phase_filter"))}} if t else v


def _key(state: str, v: dict) -> tuple:
    return state, repr({k: v.get(k) for k in ("type", "storey", "scale", "detail", "renovation", "cut", "dims", "grids", "hide", "without", "tags", "look", "p0", "p1", "depth", "side", "azimuth", "altitude")})


def _made(h: dict, v: dict) -> tuple:
    s = v["scale"]
    opts = {k: v.get(k) for k in ("detail", "renovation", "hide", "without", "look") if v.get(k)}
    opts["tags"] = v.get("tags", True)
    if v["type"] == "plan":
        got = D.plan(h, v["storey"], s, {**opts, "cut": v["cut"], "dims": v["dims"], "grids": v["grids"]})
    elif v["type"] == "axon":
        got = D.axon(h, s, {**opts, "azimuth": v["azimuth"], "altitude": v["altitude"]})
    else:
        p0, p1, depth = N.line_of(h, v)
        got = D.section(h, p0, p1, depth, s, opts, v["type"] == "section")
    return got, D._bbox(got) or [0.0, 0.0, 1.0, 1.0]


def _body(h: dict, v: dict) -> tuple:
    h = phases.view(h, v)
    return drawer.body(_key(D.signature(h), v), lambda: _made(h, v))


def to_draw(h: dict, S: dict, sheets: list) -> tuple:
    """The state of the building, how many of the views on some sheets are drawn from it, and those of them not drawn yet."""
    state, rows = D.signature(h), {}
    for sheet in sheets:
        for p in sheet["views"]:
            v = S["views"].get(p["view"])
            if v is not None and v["type"] in DRAWN:
                v = effective(S, v)
                seen = phases.view(h, v)
                rows[_key(state if seen is h else D.signature(seen), v)] = (seen, v)
    return state, len(rows), [(k, lambda seen=seen, v=v: _made(seen, v)) for k, (seen, v) in rows.items() if not drawer.known(k)]


def _callouts(S: dict, v: dict, s: float) -> list:
    out = []
    on = sheets_of(S)
    for c in S["views"].values():
        if c.get("parent") != v["id"] or not c.get("crop"):
            continue
        x0, y0, x1, y1 = c["crop"]
        r = 5.0 * s
        tip = [x1 + 6.0 * s, y1 + 6.0 * s]
        k = r / math.sqrt(2.0)
        out += [{"k": "pg", "L": "A-CALL-MARK", "e": "", "pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}, {"k": "pl", "L": "A-SECT-MARK", "e": "", "pts": [[x1, y1], [tip[0], tip[1]]]},
                {"k": "c", "L": "A-SECT-MARK", "e": "", "c": [tip[0] + k, tip[1] + k], "r": r}]
        out += D._bubble([tip[0] + k, tip[1] + k], c.get("label", ""), on.get(c["id"], ""), s, "A-SECT-MARK")
    return out


def set_template(h: dict, S: dict, tid: str, raw: dict) -> dict:
    old = S["templates"].get(tid) if tid else None
    if tid and old is None:
        raise SheetError("No view template %s." % tid)
    name = str(raw.get("name") or (old or {}).get("name") or "").strip()[:60]
    if not name:
        raise SheetError("A view template needs a name.")
    got = {**(old or {}).get("fields", {}), **{k: x for k, x in (raw.get("fields") or {}).items() if k in TEMPLATE}}
    probe = norm_view(h, S, {"type": "plan", "storey": h["storeys"][0]["id"], **got})
    rec = {"id": tid or _new_id(S, "VT"), "name": name, "fields": {k: probe[k] for k in got if k in probe}}
    S["templates"][rec["id"]] = rec
    return rec


def drop_template(S: dict, tid: str) -> dict:
    if S["templates"].pop(tid, None) is None:
        raise SheetError("No view template %s." % tid)
    for v in S["views"].values():
        if v.get("template") == tid:
            v.pop("template")
    return {"removed": tid}


def set_keynotes(S: dict, rows: dict, replace: bool = False) -> dict:
    out = {} if replace else dict(S["keynotes"])
    for k, x in (rows or {}).items():
        code = str(k).strip()[:40]
        if not code:
            continue
        if x in (None, ""):
            out.pop(code, None)
        else:
            out[code] = str(x)[:300]
    if len(out) > 5000:
        raise SheetError("A project keeps at most 5000 keynotes.")
    S["keynotes"] = dict(sorted(out.items()))
    return S["keynotes"]


def view_of(S: dict, vid: str) -> dict:
    v = S["views"].get(vid)
    if v is None:
        raise SheetError("No view %s." % vid)
    return v


def pin(h: dict, S: dict, vid: str) -> None:
    v = S["views"].get(vid)
    for s in S["sheets"]:
        for p in s["views"]:
            if p["view"] == vid and "at" in p and "o" not in p and v and v["type"] in DRAWN and not v.get("crop"):
                box, _, _ = _paper_box(view_prims(h, S, v), effective(S, v)["scale"])
                p["o"] = [round(box[0], 3), round(box[1], 3)]


def add_note(h: dict, S: dict, vid: str, raw: dict) -> dict:
    v = view_of(S, vid)
    pin(h, S, vid)
    if raw.get("type") == "row":
        raw = {"type": "dim", "refs": N.row_of(h, v, M.pt(raw.get("p0"), "p0"), M.pt(raw.get("p1"), "p1")), "at": raw.get("at") or raw.get("p0"), "dir": raw.get("dir")}
    notes = v.setdefault("notes", [])
    if len(notes) >= 2000:
        raise SheetError("A view holds at most 2000 notes.")
    n = N.normal(h, effective(S, v), raw)
    n["id"] = _new_id(S, "N")
    notes.append(n)
    return n


def edit_note(h: dict, S: dict, vid: str, nid: str, raw: dict) -> dict:
    v = view_of(S, vid)
    for i, n in enumerate(v.get("notes") or []):
        if n["id"] == nid:
            pin(h, S, vid)
            got = N.normal(h, effective(S, v), raw, n)
            got["id"] = nid
            v["notes"][i] = got
            return got
    raise SheetError("No note %s in %s." % (nid, v["name"]))


def drop_note(S: dict, vid: str, nid: str) -> dict:
    v = view_of(S, vid)
    left = [n for n in v.get("notes") or [] if n["id"] != nid]
    if len(left) == len(v.get("notes") or []):
        raise SheetError("No note %s in %s." % (nid, v["name"]))
    v["notes"] = left
    return {"removed": nid}


def tag_all(h: dict, S: dict, vid: str, kind: str, what: str) -> dict:
    v = view_of(S, vid)
    pin(h, S, vid)
    have = {(n["e"], n["what"]) for n in v.get("notes") or [] if n["type"] == "tag"}
    here = v.get("storey")
    s = effective(S, v)["scale"]
    made = []
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] != kind or not M.visible(h, e) or (here and e["storey"] != here) or (e["id"], what) in have:
            continue
        base = N.place(h, v, {"t": "mid", "e": e["id"]})
        up = (0.0, 6.0 * s) if kind in ("wall", "beam") else (0.0, 0.0)
        made.append(add_note(h, S, vid, {"type": "tag", "e": e["id"], "what": what, "p": [base[0] + up[0], base[1] + up[1]]})["id"])
    return {"added": made}


def callout(h: dict, S: dict, vid: str, raw: dict) -> dict:
    v = view_of(S, vid)
    if v["type"] not in ("plan", "section", "elevation"):
        raise SheetError("A callout enlarges part of a plan, a section or an elevation.")
    pin(h, S, vid)
    keep = {k: x for k, x in v.items() if k not in ("id", "notes", "name", "label", "crop", "parent", "template")}
    keep["dims"] = False
    c = add_view(h, S, {**keep, "scale": raw.get("scale") or 20, "detail": raw.get("detail") or "fine", "crop": raw.get("crop"), "parent": vid, "label": _label(S), "name": raw.get("name") or ""})
    c["name"] = str(raw.get("name") or "Detail %s" % c["label"])[:80]
    return c


def placed(h: dict, S: dict, sheet: dict, cache: dict | None = None) -> list:
    cache = {} if cache is None else cache
    _, _, area = sheet_area(_paper(sheet["paper"]))
    out = []
    for p in sheet["views"]:
        v = S["views"].get(p["view"])
        if v is None:
            continue
        v = effective(S, v)
        if v["id"] not in cache:
            try:
                cache[v["id"]] = view_prims(h, S, v)
            except D.DrawingError as err:
                cache[v["id"]] = [{"k": "t", "L": "A-ANNO-LOST", "e": "", "p": [0.0, 0.0], "s": str(err), "h": 2.5, "al": "bl"}]
        prims = cache[v["id"]]
        box, vw, vh = _paper_box(prims, v["scale"])
        out.append({"p": p, "view": v, "prims": prims, "box": box, "w": vw, "h": vh, "tables": all(q.get("paper") for q in prims)})
    taken = [[r["p"]["at"][0], r["p"]["at"][1], r["p"]["at"][0] + r["w"], r["p"]["at"][1] + r["h"] + TITLE_BAND] for r in out if "at" in r["p"]]
    for r in out:
        p, v = r["p"], r["view"]
        if "at" in p:
            r["at"] = p["at"]
        else:
            spot = _free_spot(area, taken, r["w"], r["h"] + TITLE_BAND)
            r["at"], r["full"] = spot or [area[0], area[1]], spot is None
            taken.append([r["at"][0], r["at"][1], r["at"][0] + r["w"], r["at"][1] + r["h"] + TITLE_BAND])
        pad = 0.0 if r["tables"] else 4.0
        r["origin"] = v["crop"][:2] if v.get("crop") else p.get("o") or [r["box"][0], r["box"][1]]
        r["base"] = [r["at"][0] + pad, r["at"][1] + TITLE_BAND + pad]
    return out


def anchor(h: dict, S: dict, sheet: dict) -> dict:
    for r in placed(h, S, sheet):
        p = r["p"]
        if "at" not in p:
            if r.get("full"):
                raise SheetError("Sheet %s has no free place for %s, which needs %d x %d mm; put it on another sheet, or choose a larger sheet or a smaller scale." % (sheet["number"], r["view"]["name"], math.ceil(r["w"]), math.ceil(r["h"] + TITLE_BAND)))
            p["at"] = [round(r["at"][0], 1), round(r["at"][1], 1)]
        if "o" not in p and r["view"]["type"] in DRAWN and not r["view"].get("crop"):
            p["o"] = [round(r["origin"][0], 3), round(r["origin"][1], 3)]
    return sheet


def view_prims(h: dict, S: dict, v: dict) -> list:
    if v["type"] in SITE.TYPES:
        return SITE.prims(site_of(S), v)
    v = effective(S, v)
    s = v["scale"]
    if v["type"] in DRAWN:
        body, box = _body(h, v)
        h = phases.view(h, v)
        out = list(body)
        if v["type"] == "plan":
            out = N.area_fill(h, v) + out
            if v.get("marks", True):
                for mk in D.spread(markers(S, h), box, s):
                    out += D._marker(mk, s)
        crop = v.get("crop")
        if crop:
            out = N.clip(out, crop, s)
        return W.clear_numbers(out + _callouts(S, v, s) + N.prims(h, S, v), s)
    if v["type"] == "legend":
        return N.legend(h, S, v)
    if v["type"] == "member":
        return D.member(h, v["element"], s)
    if v["type"] == "assembly":
        return D.assembly(h, v["element"], s)
    if v["type"] == "part":
        from app.building import fabrication

        return fabrication.drawing(h, v["element"], v["piece"], s)
    if v["type"] == "arrangement":
        return W.clear_numbers(D.arrangement(h, v["storey"], s), s)
    if v["type"] == "bars":
        from app.building import rebarviews

        return rebarviews.prims(h, v["element"], s)
    if v["type"] == "bending":
        from app.building import steel

        bs = steel.bending_schedule(h)
        more = bs["letters"]
        return _paged({"columns": ["Member", "Bar mark", "Size", "No.", "Length m", "Shape", "Total m", "kg", *more], "widths": [20, 26, 12, 10, 22, 14, 20, 18] + [14] * len(more),
                       "rows": [[r["member"], r["mark"], r["size_name"], r["number"], r["length_m"], r["shape"], r["total_m"], r["mass_kg"], *(r["dims"].get(k, "") for k in more)] for r in bs["rows"]]
                       + [["", "Total", "", "", "", "", bs["total_m"], bs["mass_kg"], *([""] * len(more))]]}, v)
    if v["type"] == "schedule":
        own = (h.get("schedules") or {}).get(v["schedule"])
        if own is not None:
            from app.building import designer as DS

            return _paged(DS.table(None, h, own), v)
        return _paged(D.schedule(h, v["schedule"]), v)
    return _paged(drawing_list(S), v)


def _paged(tab: dict, v: dict) -> list:
    """A long table goes on in columns beside each other, and then in the next view."""
    page = v.get("page")
    if not page:
        return _table_prims(tab)
    down, across, n, last = page["down"], page["across"], page["n"], page["last"]
    rows = tab["rows"][n * down * across:] if last else tab["rows"][n * down * across:(n + 1) * down * across]
    wide = sum(tab["widths"]) + ROW
    parts = [rows[i:i + down] for i in range(0, len(rows), down)] or [[]]
    out = []
    for k, part in enumerate(parts):
        lift = (min(down, len(rows)) - len(part)) * ROW
        for p in _table_prims({**tab, "rows": part}):
            q = dict(p)
            if "pts" in q:
                q["pts"] = [[x + k * wide, y + lift] for x, y in q["pts"]]
            else:
                q["p"] = [q["p"][0] + k * wide, q["p"][1] + lift]
            out.append(q)
    return out


def _pages(h: dict, S: dict, vid: str, area: list) -> list:
    """Splits a table that is too tall for the paper; says which views hold it now."""
    v = S["views"][vid]
    if v["type"] not in PAGED or v.get("page"):
        return [vid]
    _, w, hgt = _paper_box(view_prims(h, S, v), v["scale"])
    if hgt + TITLE_BAND <= area[3] - area[1] or w > area[2] - area[0]:
        return [vid]
    down = int((area[3] - area[1] - TITLE_BAND) / ROW) - 1
    across = max(1, int((area[2] - area[0] + ROW) / (w + ROW)))
    n = max(1, math.ceil((round(hgt / ROW) - 1) / (down * across)))
    out = [vid]
    for k in range(n):
        page = {"down": down, "across": across, "n": k, "last": k == n - 1}
        if k == 0:
            v["page"] = page
        else:
            out.append(add_view(h, S, {**{x: y for x, y in v.items() if x not in ("id", "name", "notes")}, "name": "%s (%d)" % (v["name"][:70], k + 1), "page": page})["id"])
    return out


def drawing_list(S: dict) -> dict:
    rows = []
    for s in S["sheets"]:
        last = (s.get("revisions") or [{}])[-1]
        rows.append([s["number"], s["name"], s["paper"].split(" (")[0], last.get("code", ""), last.get("date", "")])
    return {"columns": ["Number", "Name", "Paper", "Rev", "Date"], "widths": [24, 80, 20, 12, 24], "rows": rows}


def _table_prims(tab: dict) -> list:
    rh = ROW
    W = sum(tab["widths"])
    rows = [tab["columns"]] + tab["rows"]
    H = rh * len(rows)
    out = [{"k": "pg", "L": "A-ANNO-TABL", "e": "", "pts": [[0, 0], [W, 0], [W, H], [0, H]], "paper": True}]
    for i in range(1, len(rows)):
        y = H - i * rh
        out.append({"k": "pl", "L": "A-ANNO-TABL", "e": "", "pts": [[0, y], [W, y]], "paper": True})
    x = 0.0
    for w in tab["widths"][:-1]:
        x += w
        out.append({"k": "pl", "L": "A-ANNO-TABL", "e": "", "pts": [[x, 0], [x, H]], "paper": True})
    for i, r in enumerate(rows):
        x = 0.0
        y = H - (i + 0.5) * rh
        for w, cell in zip(tab["widths"], r):
            out.append({"k": "t", "L": "A-ANNO-TABL", "e": "", "p": [x + 1.5, y], "s": str(cell), "h": max(1.0, min(2.5 if i == 0 else 2.0, (w - 2.0) / max(1.0, 0.8 * len(str(cell))))), "al": "ml", "paper": True})
            x += w
    return out


def _paper_box(prims: list, scale: float) -> tuple:
    tables = all(p.get("paper") for p in prims)
    box = D._bbox(prims, 1.0 if tables else scale)
    if box is None:
        return [0.0, 0.0, 10.0, 10.0], 10.0, 10.0
    k = 1.0 if tables else 1.0 / scale
    pad = 0.0 if tables else 4.0
    return box, (box[2] - box[0]) * k + 2 * pad, (box[3] - box[1]) * k + 2 * pad


def sheet_area(paper: dict) -> tuple:
    w, h = max(paper["width"], paper["height"]), min(paper["width"], paper["height"])
    x0, y0 = BORDER[0] + GAP / 2, BORDER[3] + GAP / 2
    x1, y1 = w - BORDER[2] - STRIP - GAP / 2, h - BORDER[1] - GAP / 2
    return w, h, [x0, y0, x1, y1]


def _pack(sizes: list, area: list) -> list | None:
    """Rows of views that stand on one line, with the paper that is left over shared out between them."""
    wide, high = area[2] - area[0], area[3] - area[1]
    rows: list = []
    for w, hgt in sizes:
        if w > wide or hgt > high:
            return None
        if not rows or sum(r[0] + GAP for r in rows[-1]) + w > wide:
            rows.append([])
        rows[-1].append((w, hgt))
    tall = [max(hgt for _, hgt in r) for r in rows]
    left = high - sum(tall) - GAP * (len(rows) - 1)
    if left < 0.0:
        return None
    more = min(left / len(rows), 30.0)
    out = []
    y = area[3] - more / 2.0
    for r, t in zip(rows, tall):
        extra = min((wide - sum(w for w, _ in r) - GAP * (len(r) - 1)) / len(r), 30.0)
        x = area[0] + extra / 2.0
        for w, _ in r:
            out.append([x, y - t])
            x += w + GAP + extra
        y -= t + GAP + more
    return out


def _free_spot(area: list, taken: list, w: float, hgt: float) -> list | None:
    step = 5.0
    y = area[3] - hgt
    while y >= area[1] - 1e-6:
        x = area[0]
        while x + w <= area[2] + 1e-6:
            if all(x + w + GAP <= r[0] or x >= r[2] + GAP or y + hgt + GAP <= r[1] or y >= r[3] + GAP for r in taken):
                return [round(x, 1), round(y, 1)]
            x += step
        y -= step
    return None


def layout_views(h: dict, S: dict, vids: list, paper_name: str = "A1", start_name: str = "") -> list:
    paper = _paper(paper_name)
    _, _, area = sheet_area(paper)
    pending = []
    for vid in vids:
        view_of(S, vid)
    for vid in [x for y in vids for x in _pages(h, S, y, area)]:
        v = S["views"][vid]
        _, w, hgt = _paper_box(view_prims(h, S, v), v["scale"])
        hgt += TITLE_BAND
        if w > area[2] - area[0] or hgt > area[3] - area[1]:
            raise SheetError("View %s does not fit on %s at 1:%d; choose a larger sheet or a smaller scale." % (v["name"], paper["name"], v["scale"]))
        pending.append((vid, w, hgt))
    made = []
    while pending:
        sheet = add_sheet(S, {"paper": paper["name"], "name": start_name or S["views"][pending[0][0]]["name"]})
        take = []
        for i in range(len(pending)):
            trial = take + [pending[i]]
            if _pack([(w, hg) for _, w, hg in trial], area) is not None:
                take = trial
        spots = _pack([(w, hg) for _, w, hg in take], area)
        for (vid, w, hg), at in zip(take, spots):
            sheet["views"].append({"view": vid, "at": [round(at[0], 1), round(at[1], 1)]})
        done = {vid for vid, _, _ in take}
        pending = [p for p in pending if p[0] not in done]
        if len(take) > 1 and not start_name:
            sheet["name"] = _named(S, sheet)
        made.append(sheet)
    return made


def clear_set(S: dict) -> None:
    """Takes away what `default_set` made and nothing else. A project saved before the set was remembered loses its building
    sheets, as it always did, and keeps every sheet that holds a drawing of the site."""
    made = S.get("made")
    if made is None:
        views = {k for k, v in S["views"].items() if v["type"] not in SITE.TYPES}
        sheets = {s["id"] for s in S["sheets"] if all(p["view"] in views for p in s["views"])}
    else:
        views = sheets = set(made)
    S["issued"] = {s["number"]: s["revisions"] for s in S["sheets"] if s["id"] in sheets and s.get("revisions")}
    S["sheets"] = [s for s in S["sheets"] if s["id"] not in sheets]
    for vid in [k for k in S["views"] if k in views]:
        remove_view(S, vid)
    S["made"] = []


def default_set(h: dict, S: dict, paper_name: str = "A1") -> list:
    had = {*S["views"], *(s["id"] for s in S["sheets"])}
    made = _default_set(h, S, paper_name)
    issued = S.pop("issued", {})
    for s in made:
        if s["number"] in issued:
            s["revisions"] = issued[s["number"]]
    S["made"] = [i for i in [*S["views"], *(s["id"] for s in S["sheets"])] if i not in had]
    return made


def _scale_for(sizes: list, area: list, start: int = 50) -> int:
    """The largest common scale at which every view has room on the paper, with 90 mm round it for dimensions and titles."""
    wide, high = area[2] - area[0] - 90.0, area[3] - area[1] - 90.0
    return next((s for s in SHEET_SCALES if s >= start and all(w / s <= wide and t / s <= high for w, t in sizes)), SHEET_SCALES[-1])


def _laid(h: dict, S: dict, ids: list, paper: str, name: str, scale: int, few: int = 0) -> list:
    """Lays views out at a scale, or at the next smaller one while they do not fit or need more than `few` sheets."""
    ways = [s for s in SHEET_SCALES if s >= scale]
    for i, s in enumerate(ways):
        for vid in ids:
            S["views"][vid]["scale"] = s
        keep, was = list(S["sheets"]), S["next"]
        try:
            made = layout_views(h, S, ids, paper, name)
        except SheetError:
            if i == len(ways) - 1:
                raise
            S["sheets"], S["next"] = keep, was
            continue
        if few and len(made) > few and i < min(2, len(ways) - 1):
            S["sheets"], S["next"] = keep, was
            continue
        for x in made if len(made) > 1 else []:
            x["name"] = _named(S, x)
        return made
    return []


def _named(S: dict, sheet: dict) -> str:
    names = [S["views"][p["view"]]["name"] for p in sheet["views"]]
    return (" and ".join(names[:2]) + (" and more" if len(names) > 2 else ""))[:80]


def _default_set(h: dict, S: dict, paper_name: str) -> list:
    plans, cuts, tabs = [], [], []
    box = D.model_box(h)
    _, _, area = sheet_area(_paper(paper_name))
    w, d, t = box[3] - box[0], box[4] - box[1], box[5] - box[2]
    s = _scale_for([(w, d)], area)
    for st in h["storeys"]:
        v = add_view(h, S, {"type": "plan", "storey": st["id"], "scale": s})
        try:
            view_prims(h, S, v)
            plans.append(v["id"])
        except D.DrawingError:
            S["views"].pop(v["id"], None)
    cx, cy = (box[0] + box[3]) / 2.0, (box[1] + box[4]) / 2.0
    s = _scale_for([(w, t), (d, t)], area, s)
    ways = [k for k in SHEET_SCALES if k >= s][:3]
    s = next((k for k in ways if _pack([(x / k + 65.0, y / k + 30.0) for x, y in ((w, t), (d, t)) * 3 + (((w + d) * 0.75, (w + d) * 0.36 + t),)], area)), ways[-1])
    few = len(h["elements"]) > 2 * SEEN
    for side in ("south", "east") if few else ("south", "east", "north", "west"):
        cuts.append(add_view(h, S, {"type": "elevation", "side": side, "scale": s})["id"])
    cuts.append(add_view(h, S, {"type": "section", "p0": [box[0] - 2500.0, cy], "p1": [box[3] + 2500.0, cy], "depth": d + 2000.0, "scale": s})["id"])
    if not few:
        cuts.append(add_view(h, S, {"type": "section", "p0": [cx, box[1] - 2500.0], "p1": [cx, box[4] + 2500.0], "depth": w + 2000.0, "scale": s})["id"])
    if len(h["elements"]) <= SEEN:
        cuts.append(add_view(h, S, {"type": "axon", "scale": s})["id"])
    has = {e["kind"] for e in h["elements"].values()}
    tabs.append(add_view(h, S, {"type": "drawlist"})["id"])
    for k in ("door", "window", "space"):
        if k in has:
            tabs.append(add_view(h, S, {"type": "schedule", "schedule": k})["id"])
    made = []
    if plans:
        made += _laid(h, S, plans, paper_name, "Plans", S["views"][plans[0]]["scale"])
    drawn = []
    for vid in cuts:
        try:
            view_prims(h, S, S["views"][vid])
            drawn.append(vid)
        except D.DrawingError:
            remove_view(S, vid)
    if drawn:
        made += _laid(h, S, drawn, paper_name, "Sections and elevations", s, 1)
    last = layout_views(h, S, tabs, paper_name, "Schedules")
    for sheet in last:
        settle(h, S, sheet)
    return made + last


def settle(h: dict, S: dict, sheet: dict) -> dict:
    """Arranges the views of a sheet anew, in their order, with room between them."""
    _, _, area = sheet_area(_paper(sheet["paper"]))
    spots = _pack([(r["w"], r["h"] + TITLE_BAND) for r in placed(h, S, sheet)], area)
    if spots is None:
        raise SheetError("The views on sheet %s need more room than the paper has; choose a larger sheet or a smaller scale." % sheet["number"])
    for p, at in zip(sheet["views"], spots):
        p["at"] = [round(at[0], 1), round(at[1], 1)]
    return sheet


def _today() -> str:
    return datetime.now(EASTERN).strftime("%Y-%m-%d")


def autotext(text: str, h: dict, S: dict, sheet: dict, scales: str) -> str:
    idx = next((i for i, s in enumerate(S["sheets"]) if s is sheet), 0) + 1
    vals = {"project": h["project"].get("name") or "Project", "building": h["project"].get("building", ""), "site": h["project"].get("site", ""), "sheet": sheet["number"], "title": sheet["name"],
            "date": _today(), "scale": scales, "index": str(idx), "count": str(len(S["sheets"]))}
    vals.update({k: S["titles"].get(k, "") for k in TITLE_FIELDS})
    if sheet.get("revisions"):
        vals["issue"] = sheet["revisions"][-1]["code"]
    vals.update({k: str(v) for k, v in (sheet.get("fields") or {}).items() if k in ("author", "checker", "date") and v})
    return re.sub(r"\{([a-z]+)\}", lambda m: vals.get(m.group(1), m.group(0)), text)


def _match(rule: dict, e: dict | None) -> bool:
    if e is None:
        return False
    for key in ("kind", "status", "storey"):
        if rule.get(key) and e.get(key) != rule[key]:
            return False
    if rule.get("external") is not None and bool(e.get("external")) != bool(rule["external"]):
        return False
    if rule.get("material") and rule["material"].lower() not in str(e.get("material", "")).lower():
        return False
    return True


def set_rules(S: dict, rules: list) -> list:
    out = []
    for r in (rules or [])[:64]:
        if not isinstance(r, dict):
            raise SheetError("A rule is an object.")
        rec = {k: r.get(k) for k in ("kind", "status", "storey", "external", "material") if r.get(k) not in (None, "")}
        if rec.get("kind") and rec["kind"] not in M.KINDS:
            raise SheetError("A rule's kind is an element kind.")
        if r.get("color") is not None:
            c = int(r["color"])
            if not 1 <= c <= 255:
                raise SheetError("A rule's colour is a colour number from 1 to 255.")
            rec["color"] = c
        if r.get("lineweight") is not None:
            lw = int(r["lineweight"])
            if not 0 <= lw <= 211:
                raise SheetError("A rule's lineweight is in hundredths of a millimetre, 0 to 211.")
            rec["lineweight"] = lw
        if r.get("pattern"):
            rec["pattern"] = str(r["pattern"])[:40]
        if r.get("hide"):
            rec["hide"] = True
        if len(rec) == 0:
            raise SheetError("A rule names what it matches and what it changes.")
        out.append(rec)
    S["rules"] = out
    return out


class _Pen:
    def __init__(self, d: Drawing, space: str, h: dict, rules: list):
        self.d, self.space, self.h, self.rules = d, space, h, rules

    def _style(self, ent, p: dict):
        ent.layer = p["L"]
        if p.get("color"):
            ent.color = int(p["color"])
        e = self.h["elements"].get(p.get("e") or "")
        for r in self.rules:
            if _match(r, e):
                if r.get("hide"):
                    return None
                if "color" in r:
                    ent.color = r["color"]
                if "lineweight" in r:
                    ent.lineweight = r["lineweight"]
                if "pattern" in r and isinstance(ent, Hatch) and not ent.solid:
                    ent.pattern = r["pattern"]
                break
        return ent

    def add(self, ent, p: dict) -> None:
        ent = self._style(ent, p)
        if ent is not None:
            ent.owner = self.space
            self.d.add_entity(ent, self.space)

    def emit(self, prims: list, tf) -> None:
        for p in prims:
            k = p["k"]
            paper = p.get("paper")
            f = (lambda q: [q[0] + tf[2][0] - tf[1][0], q[1] + tf[2][1] - tf[1][1]]) if paper else (lambda q: [(q[0] - tf[1][0]) / tf[0] + tf[2][0], (q[1] - tf[1][1]) / tf[0] + tf[2][1]])
            r = (lambda x: x) if paper else (lambda x: x / tf[0])
            if k in ("pl", "pg"):
                pts = [f(q) for q in p["pts"]]
                if len(pts) >= 2:
                    self.add(LwPolyline(vertices=[{"p": q, "bulge": 0.0} for q in pts], closed=k == "pg"), p)
                    if p.get("arrow") and len(pts) >= 2:
                        a, b = pts[-2], pts[-1]
                        dx, dy = b[0] - a[0], b[1] - a[1]
                        L = math.hypot(dx, dy) or 1.0
                        ux, uy = dx / L, dy / L
                        tri = [b, [b[0] - ux * 2.5 - uy * 1.0, b[1] - uy * 2.5 + ux * 1.0], [b[0] - ux * 2.5 + uy * 1.0, b[1] - uy * 2.5 - ux * 1.0]]
                        self.add(LwPolyline(vertices=[{"p": q, "bulge": 0.0} for q in tri], closed=True), p)
            elif k == "h":
                loops = [{"vertices": [{"p": f(q), "bulge": 0.0} for q in lo], "sources": [], "outer": True, "depth": 0} for lo in p["loops"]]
                if p.get("solid"):
                    ent = Hatch(pattern="SOLID", solid=True, loops=loops, style=0)
                else:
                    ent = Hatch(pattern=p.get("pattern", "ANSI31"), loops=loops, pattern_scale=HATCH_SCALE.get(p.get("pattern"), 1.0), style=0)
                self.add(ent, p)
            elif k == "c":
                self.add(Circle(center=[*f(p["c"]), 0.0], radius=r(p["r"])), p)
            elif k == "a":
                self.add(Arc(center=[*f(p["c"]), 0.0], radius=r(p["r"]), start_angle=float(p["a0"]), end_angle=float(p["a1"])), p)
            elif k == "t":
                pos = [*f(p["p"]), 0.0]
                al = p.get("al", "bl")
                hal = {"l": 0, "c": 1, "r": 2}[al[1]]
                val = {"b": 0, "m": 2, "t": 3}[al[0]]
                self.add(Text(position=pos, align_point=pos if (hal or val) else None, height=float(p.get("h", 2.5)), text=str(p["s"]), rotation=math.radians(float(p.get("rot", 0.0))), halign=hal, valign=val), p)
                if p.get("box"):
                    w = len(str(p["s"])) * p.get("h", 2.5) * 0.75 + 2.0
                    hh = p.get("h", 2.5) + 2.0
                    self.add(LwPolyline(vertices=[{"p": q, "bulge": 0.0} for q in ([pos[0] - w / 2, pos[1] - hh / 2], [pos[0] + w / 2, pos[1] - hh / 2], [pos[0] + w / 2, pos[1] + hh / 2], [pos[0] - w / 2, pos[1] + hh / 2])], closed=True), p)


def _text(pen, p, s, hgt, al="bl", layer="A-ANNO-TEXT"):
    pen.add(Text(position=[p[0], p[1], 0.0], align_point=[p[0], p[1], 0.0] if al != "bl" else None, height=hgt, text=s, halign={"l": 0, "c": 1, "r": 2}[al[1]], valign={"b": 0, "m": 2, "t": 3}[al[0]]), {"L": layer})


def _rect(pen, x0, y0, x1, y1, layer):
    pen.add(LwPolyline(vertices=[{"p": q, "bulge": 0.0} for q in ([x0, y0], [x1, y0], [x1, y1], [x0, y1])], closed=True), {"L": layer})


def _line(pen, a, b, layer):
    pen.add(LwPolyline(vertices=[{"p": a, "bulge": 0.0}, {"p": b, "bulge": 0.0}]), {"L": layer})


def _title_block(pen, h: dict, S: dict, sheet: dict, w: float, hgt: float, scales: str) -> None:
    x1, y0, y1 = w - BORDER[2], BORDER[3], hgt - BORDER[1]
    _rect(pen, BORDER[0], y0, x1, y1, "A-ANNO-BRDR")
    x0 = x1 - STRIP
    _line(pen, [x0, y0], [x0, y1], "A-ANNO-BRDR")
    rows = [
        (28.0, [("{sheet}", 9.0, "Sheet")]),
        (22.0, [("{title}", 4.0, "Title")]),
        (14.0, [("{scale}", 3.0, "Scale"), ("{date}", 3.0, "Date")]),
        (14.0, [("{author}", 3.0, "Drawn"), ("{checker}", 3.0, "Checked")]),
        (14.0, [("{number}", 3.0, "Project number"), ("{index} of {count}", 3.0, "Sheet")]),
        (22.0, [("{project}", 4.0, "Project")]),
        (14.0, [("{client}", 3.0, "Client")]),
        (14.0, [("{issue}", 3.0, "Issue"), ("{status}", 3.0, "Status")]),
        (16.0, [("{office}", 3.5, "Office")]),
    ]
    y = y0
    for rh, cells in rows:
        cw = STRIP / len(cells)
        for i, (txt, th, cap) in enumerate(cells):
            cx = x0 + i * cw
            if i:
                _line(pen, [cx, y], [cx, y + rh], "A-ANNO-TTLB")
            _text(pen, [cx + 2.0, y + rh - 2.0], cap, 1.8, "tl", "A-ANNO-TTLB")
            val = autotext(txt, h, S, sheet, scales).strip()
            words = val.split()
            line, lines = "", []
            per = max(6, int((cw - 4.0) / (th * 0.95)))
            for wd in words:
                if line and len(line) + 1 + len(wd) > per:
                    lines.append(line)
                    line = wd
                else:
                    line = (line + " " + wd).strip()
            if line:
                lines.append(line)
            for j, ln in enumerate(lines[:3]):
                _text(pen, [cx + 2.0, y + 3.0 + (min(len(lines), 3) - 1 - j) * th * 1.4], ln, th, "bl", "A-ANNO-TTLB")
        y += rh
        _line(pen, [x0, y], [x1, y], "A-ANNO-TTLB")
    W.table(pen, sheet, x0, x1, y, y1, _text, _line)


def _view_title(pen, x: float, y: float, w: float, num: int, v: dict) -> None:
    r = 4.0
    pen.add(Circle(center=[x + r, y + r + 1.0, 0.0], radius=r), {"L": "A-ANNO-TEXT"})
    _text(pen, [x + r, y + r + 1.0], str(num), 3.0, "mc")
    _text(pen, [x + 2 * r + 3.0, y + r + 2.0], v["name"], 3.5, "bl")
    if v["type"] not in TABLES:
        _text(pen, [x + 2 * r + 3.0, y + 1.0], "1:%d" % v["scale"], 2.5, "bl")
    _line(pen, [x + 2 * r + 2.0, y + r + 1.0], [x + max(w, 60.0), y + r + 1.0], "A-ANNO-TEXT")


def _prepare(d: Drawing) -> None:
    for name, (col, lw, lt) in LAYERS.items():
        d.tables["layers"].put(T.new_layer(name, color=col, lineweight=lw, linetype=lt))


def compose(h: dict, S: dict, sheet_ids: list | None = None, fmt: str = "pdf") -> Document:
    d = Drawing(True)
    d.populate_defaults()
    _prepare(d)
    W.lettering(d, fmt)
    if len(LO.names(d)) > 1:
        LO.delete(d, LO.names(d)[-1])
    chosen = [s for s in S["sheets"] if not sheet_ids or s["id"] in sheet_ids or s["number"] in sheet_ids]
    if not chosen:
        raise SheetError("There is no sheet to publish; make the set first.")
    cache = {}
    first = True
    for sheet in chosen:
        paper = _paper(sheet["paper"])
        w, hgt, _ = sheet_area(paper)
        lname = _layout_name(sheet)
        if first and LO.names(d):
            LO.rename(d, LO.names(d)[0], lname)
            LO.set_page_setup(d, lname, {"paper": paper["name"], "orientation": "landscape", "margins": [0.0, 0.0, 0.0, 0.0]})
        else:
            LO.create(d, lname, {"paper": paper["name"], "width": paper["width"], "height": paper["height"], "landscape": True, "margins": [0.0, 0.0, 0.0, 0.0]})
        first = False
        space = layout_space(lname)
        pen = _Pen(d, space, h, S["rules"])
        rows = placed(h, S, sheet, cache)
        scales = sorted({r["view"]["scale"] for r in rows if r["view"]["type"] not in TABLES})
        _title_block(pen, h, S, sheet, w, hgt, ", ".join("1:%d" % s for s in scales) or "As shown")
        for num, r in enumerate(rows, 1):
            pen.emit(r["prims"], (float(r["view"]["scale"]), r["origin"], r["base"]))
            _view_title(pen, r["at"][0], r["at"][1], r["w"], num, r["view"])
        W.draw_clouds(pen, sheet, rows, _text)
    return Document(d, name="Sheets", kind="drawing")


def _layout_name(sheet: dict) -> str:
    raw = ("%s %s" % (sheet["number"], sheet["name"])).strip()
    return re.sub(r"[<>/\\\":;?*|=`,]", " ", raw)[:200].strip() or sheet["id"]


def sheet_map(h: dict, S: dict, sid: str) -> dict:
    sheet = sheet_of(S, sid)
    paper = _paper(sheet["paper"])
    w, hgt, _ = sheet_area(paper)
    out = []
    marks = markers(S, h)
    rows = placed(h, S, sheet)
    for r in rows:
        v, s = r["view"], (1.0 if r["tables"] else float(r["view"]["scale"]))
        o, b = r["origin"], r["base"]

        def at(q):
            return [round((q[0] - o[0]) / s + b[0], 3), round((q[1] - o[1]) / s + b[1], 3)]

        rec = {"view": v["id"], "type": v["type"], "name": v["name"], "scale": s, "origin": o, "base": b, "at": r["at"], "rect": [r["at"][0], r["at"][1], r["at"][0] + r["w"], r["at"][1] + r["h"] + TITLE_BAND], "notes": [], "marks": [], "calls": []}
        notes = {n["id"]: n for n in v.get("notes") or []}
        boxes: dict = {}
        for p in r["prims"]:
            if p.get("n"):
                q = D._bbox([p], s)
                c = boxes.get(p["n"])
                boxes[p["n"]] = q if c is None else [min(c[0], q[0]), min(c[1], q[1]), max(c[2], q[2]), max(c[3], q[3])]
        for nid, q in boxes.items():
            n = notes[nid]
            hot = None
            if n["type"] in ("text", "tag", "level"):
                base = N.place(h, v, n["to"]) or n["last"]
                hot = [base[0] + n["d"][0], base[1] + n["d"][1]]
            elif n["type"] == "dim":
                u, m = N._axes(n["dir"], n["last"])
                k = n["last"][0][0] * m[0] + n["last"][0][1] * m[1] + n["off"]
                mid = [(n["last"][0][i] + n["last"][-1][i]) / 2.0 for i in (0, 1)]
                k -= mid[0] * m[0] + mid[1] * m[1]
                hot = [mid[0] + m[0] * k, mid[1] + m[1] * k]
            rec["notes"].append({"id": nid, "type": n["type"], "what": n.get("what"), "s": n.get("s"), "box": [*at(q[:2]), *at(q[2:])], "hot": at(hot) if hot else None})
        if v["type"] == "plan" and v.get("marks", True):
            box = _body(h, v)[1]
            for mk in D.spread(marks, box, s):
                if mk["type"] == "section":
                    rec["marks"].append({"view": mk["view"], "type": "section", "label": mk["label"], "p0": at(mk["p0"]), "p1": at(mk["p1"]), "depth": round(mk["depth"] / s, 3)})
                else:
                    rec["marks"].append({"view": mk["view"], "type": "elevation", "label": mk["label"], "at": at(mk["spot"])})
        for c in S["views"].values():
            if c.get("parent") == v["id"] and c.get("crop"):
                rec["calls"].append({"view": c["id"], "label": c.get("label", ""), "box": [*at(c["crop"][:2]), *at(c["crop"][2:])]})
        if v.get("crop"):
            rec["crop"] = [*at(v["crop"][:2]), *at(v["crop"][2:])]
        out.append(rec)
    clouds = [{**c, "box": [round(x, 3) for x in q]} for c in sheet.get("clouds") or [] for q in [W.on_paper(c, rows)] if q]
    return {"paper": [w, hgt], "views": out, "clouds": clouds}


def preview_svg(h: dict, S: dict, sid: str) -> bytes:
    from app.output import plot

    sheet = sheet_of(S, sid)
    doc = compose(h, S, [sheet["id"]])
    return plot.export_svg(doc, {"layouts": [_layout_name(sheet)]})["data"]


def publish(h: dict, S: dict, fmt: str, path: str, sheet_ids: list | None = None) -> dict:
    fmt = str(fmt or "pdf").lower()
    if fmt not in ("pdf", "dxf", "dwg"):
        raise SheetError("Publish to pdf, dxf or dwg.")
    chosen = [s for s in S["sheets"] if not sheet_ids or s["id"] in sheet_ids or s["number"] in sheet_ids]
    if not chosen:
        raise SheetError("There is no sheet to publish; make the set first.")
    if fmt == "pdf":
        from app.output import plot

        doc = compose(h, S, [s["id"] for s in chosen])
        full = path if path.lower().endswith(".pdf") else path + ".pdf"
        res = plot.run(doc, {"sheets": [{"layout": _layout_name(s)} for s in chosen], "path": full, "title": h["project"].get("name") or "Sheets"}, "pdf")
        return {"format": "pdf", "files": [res["path"]], "sheets": len(chosen), "bytes": res["size"]}
    from app.interchange import files

    folder = path
    os.makedirs(folder, exist_ok=True)
    out, failed = [], []
    for s in chosen:
        doc = compose(h, S, [s["id"]], fmt)
        name = re.sub(r"[^A-Za-z0-9 ._-]", " ", "%s %s" % (s["number"], s["name"])).strip() or s["id"]
        try:
            full = checked(os.path.join(folder, name + "." + fmt), ("." + fmt,))
            files.write_any(doc.drawing, full, doc=doc)
            out.append(full)
        except Exception as err:
            failed.append({"sheet": s["number"], "error": str(err)})
    if failed and not out:
        raise SheetError(failed[0]["error"])
    return {"format": fmt, "files": out, "failed": failed, "sheets": len(chosen)}
