import csv
import json
import math
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from app.building import geometry as G
from app.building import model as M
from app.building import rooms

EASTERN = ZoneInfo("America/New_York")
MAX_HISTORY = 50
MAX_EXPR = 24
MAX_DEFS = 400
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
TYPES = ("text", "number", "bool")
SCHEDULES = {
    "door": (("id", "Mark", False), ("storey", "Storey", False), ("host", "Wall", False), ("width", "Width", True), ("height", "Height", True), ("swing", "Swing", True), ("status", "Status", True), ("name", "Name", True)),
    "window": (("id", "Mark", False), ("storey", "Storey", False), ("host", "Wall", False), ("width", "Width", True), ("height", "Height", True), ("sill", "Sill", True), ("status", "Status", True), ("name", "Name", True)),
    "space": (("id", "Id", False), ("number", "Number", True), ("name", "Name", True), ("storey", "Storey", False), ("height", "Height", True), ("area_m2", "Area m2", False), ("perimeter_m", "Perimeter m", False), ("volume_m3", "Volume m3", False)),
    "wall": (("id", "Id", False), ("storey", "Storey", False), ("length_m", "Length m", False), ("thickness", "Thickness", True), ("height", "Height", True), ("external", "External", True), ("material", "Material", True), ("status", "Status", True)),
    "element": (("id", "Id", False), ("kind", "Kind", False), ("storey", "Storey", False), ("name", "Name", True), ("status", "Status", True), ("material", "Material", True)),
}


class DataError(ValueError):
    pass


def now() -> str:
    return datetime.now(EASTERN).isoformat(timespec="seconds")


def variables(h: dict, e: dict) -> dict:
    out = {k: float(v) for k, v in e.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    out.update(measure(h, e))
    for ps in (e.get("psets") or {}).values():
        for k, v in ps.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and NAME.match(str(k)):
                out.setdefault(str(k), float(v))
    return out


def measure(h: dict, e: dict) -> dict:
    out = {}
    if e["kind"] == "wall":
        pts = G.axis_points(e)
        out["length"] = float(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])))
        out["area"] = out["length"] * float(e.get("height", 0.0))
    if e["kind"] in ("space", "slab", "mass", "roof") and e.get("outline"):
        out["area"] = abs(M.area(e["outline"]))
        out["perimeter"] = sum(math.dist(e["outline"][i], e["outline"][(i + 1) % len(e["outline"])]) for i in range(len(e["outline"])))
    if e["kind"] in M.HOSTED:
        out["area"] = float(e["width"]) * float(e["height"])
    try:
        out["volume"] = G.solid_volume(h, e)
    except Exception:
        pass
    return out


def set_expression(h: dict, eid: str, name: str, formula: str) -> dict:
    from app.calc import engine

    e = h["elements"].get(eid)
    if e is None:
        raise KeyError("No element %s." % eid)
    if not NAME.match(str(name or "")):
        raise DataError("An expression name starts with a letter and holds letters, digits and underscores.")
    ex = dict(e.get("expr") or {})
    if not str(formula or "").strip():
        ex.pop(name, None)
    else:
        if len(ex) >= MAX_EXPR and name not in ex:
            raise DataError("An element holds at most %d expressions." % MAX_EXPR)
        try:
            engine.evaluate(str(formula), variables(h, e))
        except Exception as err:
            raise DataError("The expression does not work: %s" % err)
        ex[name] = str(formula)[:400]
    e["expr"] = ex
    return {"id": eid, "expr": ex, "values": expressions(h, e)}


def expressions(h: dict, e: dict) -> dict:
    from app.calc import engine

    out = {}
    if not e.get("expr"):
        return out
    vars_ = variables(h, e)
    for k, f in e["expr"].items():
        try:
            v = engine.evaluate(f, vars_)
            out[k] = round(float(v), 6) if isinstance(v, (int, float)) else str(v)
        except Exception as err:
            out[k] = "error: %s" % err
    return out


def record(e: dict, prop: str, old, new, source: str) -> None:
    if old == new:
        return
    hist = list(e.get("history") or [])
    hist.append({"prop": str(prop)[:80], "old": old, "new": new, "source": str(source)[:120], "when": now()})
    e["history"] = hist[-MAX_HISTORY:]


def edit_value(h: dict, eid: str, prop: str, value, source: str) -> dict:
    e = h["elements"].get(eid)
    if e is None:
        raise KeyError("No element %s." % eid)
    if "." in prop:
        pset, name = prop.split(".", 1)
        ps = dict((e.get("psets") or {}).get(pset) or {})
        old = ps.get(name)
        if value is None or value == "":
            ps.pop(name, None)
        else:
            ps[name] = value
        psets = dict(e.get("psets") or {})
        psets[pset] = ps
        out = M.edit(h, eid, {"psets": psets})
    else:
        old = e.get(prop)
        out = M.edit(h, eid, {prop: value})
    record(h["elements"][eid], prop, old, value, source)
    return out


def schedule(h: dict, kind: str) -> dict:
    spec = SCHEDULES.get(kind)
    if spec is None:
        raise DataError("A schedule lists %s." % ", ".join(SCHEDULES))
    names = {s["id"]: s["name"] for s in h["storeys"]}
    rows = []
    for e in sorted(h["elements"].values(), key=lambda x: (x["storey"], x["id"])):
        if kind != "element" and e["kind"] != kind:
            continue
        if not M.visible(h, e):
            continue
        extra = rooms.measure(h, e) if e["kind"] == "space" else {}
        if e["kind"] == "wall":
            extra["length_m"] = round(measure(h, e).get("length", 0.0) / 1000.0, 3)
        row = []
        for key, _, _ in spec:
            v = extra.get(key, e.get(key, ""))
            if key == "storey":
                v = names.get(v, v)
            row.append(v)
        rows.append({"id": e["id"], "cells": row, "expr": expressions(h, e)})
    return {"kind": kind, "columns": [{"key": k, "label": l, "editable": ed} for k, l, ed in spec], "rows": rows}


def _coerce(e: dict, key: str, raw):
    cur = e.get(key)
    if isinstance(cur, bool):
        return raw if isinstance(raw, bool) else str(raw).strip().lower() in ("1", "true", "yes", "y")
    if isinstance(cur, (int, float)):
        try:
            return float(raw)
        except (TypeError, ValueError):
            raise DataError("%s is a number." % key)
    return str(raw if raw is not None else "")[:200]


def edit_cell(h: dict, kind: str, eid: str, key: str, value) -> dict:
    spec = {k: ed for k, _, ed in SCHEDULES.get(kind, ())}
    if not spec.get(key):
        raise DataError("Column %s of the %s schedule cannot be edited." % (key, kind))
    e = h["elements"].get(eid)
    if e is None:
        raise KeyError("No element %s." % eid)
    return edit_value(h, eid, key, _coerce(e, key, value), "schedule %s" % kind)


def export_schedule(h: dict, kind: str, path: str) -> dict:
    sch = schedule(h, kind)
    head = [c["label"] for c in sch["columns"]]
    ex = sorted({k for r in sch["rows"] for k in r["expr"]})
    rows = [head + ex] + [r["cells"] + [r["expr"].get(k, "") for k in ex] for r in sch["rows"]]
    if path.lower().endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
    else:
        from app.doc import xlsxwrite

        xlsxwrite.write(path, [(kind.capitalize() + " schedule", rows)])
    return {"path": path, "rows": len(rows) - 1}


def _defs_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "attributes.json")


def definitions() -> list:
    try:
        with open(_defs_path(), encoding="utf-8") as fh:
            raw = json.load(fh)
        return [d for d in raw if isinstance(d, dict)][:MAX_DEFS] if isinstance(raw, list) else []
    except (OSError, ValueError):
        return []


def set_definitions(raw: list) -> list:
    out, seen = [], set()
    for d in (raw or [])[:MAX_DEFS]:
        if not isinstance(d, dict):
            raise DataError("An attribute definition is an object.")
        name = str(d.get("name") or "")
        pset = str(d.get("pset") or "")
        if not NAME.match(name) or not re.match(r"^[A-Za-z][A-Za-z0-9_]{0,59}$", pset):
            raise DataError("An attribute has a name and a property set name made of letters, digits and underscores.")
        t = str(d.get("type") or "text")
        if t not in TYPES:
            raise DataError("An attribute type is text, number or bool.")
        kinds = [k for k in (d.get("kinds") or []) if k in M.KINDS]
        key = (pset, name)
        if key in seen:
            raise DataError("%s.%s is defined twice." % key)
        seen.add(key)
        default = d.get("default")
        if t == "number" and default not in (None, ""):
            default = float(default)
        if t == "bool" and default not in (None, ""):
            default = bool(default)
        out.append({"name": name, "pset": pset, "type": t, "kinds": kinds, "default": default, "description": str(d.get("description") or "")[:200]})
    path = _defs_path()
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    os.replace(tmp, path)
    return out


def apply_definitions(h: dict) -> dict:
    added = 0
    for d in definitions():
        for e in h["elements"].values():
            if d["kinds"] and e["kind"] not in d["kinds"]:
                continue
            ps = (e.get("psets") or {}).get(d["pset"]) or {}
            if d["name"] in ps:
                continue
            psets = dict(e.get("psets") or {})
            psets[d["pset"]] = {**ps, d["name"]: d["default"] if d["default"] is not None else ("" if d["type"] == "text" else 0 if d["type"] == "number" else False)}
            e["psets"] = psets
            record(e, "%s.%s" % (d["pset"], d["name"]), None, psets[d["pset"]][d["name"]], "attribute manager")
            added += 1
    return {"added": added, "definitions": len(definitions())}


COBIE_SHEETS = ("Contact", "Facility", "Floor", "Space", "Zone", "Type", "Component", "System", "Attribute")


def cobie(h: dict, path: str, author: str = "") -> dict:
    from app.doc import xlsxwrite

    who = author or "author@example.com"
    when = now()
    p = h["project"]
    names = {s["id"]: s["name"] for s in h["storeys"]}
    head = ["Name", "CreatedBy", "CreatedOn"]
    contact = [["Email", "CreatedBy", "CreatedOn", "Category", "Company", "Phone"], [who, who, when, "Author", "", ""]]
    facility = [head + ["Category", "ProjectName", "SiteName", "LinearUnits", "AreaUnits", "VolumeUnits", "AreaMeasurement"], [p.get("building") or "Building", who, when, "", p.get("name") or "Project", p.get("site") or "Site", "millimeters", "square meters", "cubic meters", "Net area from space outlines"]]
    floor = [head + ["Category", "Elevation", "Height"]] + [[s["name"], who, when, "Floor", s["elevation"], s["height"]] for s in h["storeys"]]
    space = [head + ["Category", "FloorName", "Description", "RoomTag", "NetFloorArea"]]
    zone = [head + ["Category", "SpaceNames"]]
    types, comps, attrs = {}, [], [head + ["Category", "SheetName", "RowName", "Value", "Unit"]]
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] == "space":
            m = rooms.measure(h, e)
            space.append([e.get("number") or e["id"], who, when, (e.get("classification") or {}).get("code", ""), names.get(e["storey"], e["storey"]), e["name"], e.get("number") or "", m["area_m2"]])
            continue
        if e["kind"] in ("mass",):
            continue
        cls = G.IFC.get(e["kind"], "IfcBuildingElementProxy") if e["kind"] not in ("object", "freeform") else e.get("ifc_class", "IfcBuildingElementProxy")
        tname = "%s %s" % (cls[3:], e.get("material") or (e.get("definition") or ""))
        if e["kind"] in M.HOSTED:
            tname = "%s %dx%d" % (cls[3:], round(e["width"]), round(e["height"]))
        types.setdefault(tname.strip(), (cls, e))
        comps.append([e.get("name") or e["id"], who, when, tname.strip(), "", names.get(e["storey"], e["storey"]), e.get("status", "new"), e["id"]])
        for pset, vals in (e.get("psets") or {}).items():
            for k, v in vals.items():
                attrs.append(["%s.%s" % (pset, k), who, when, "Requirement", "Component", e.get("name") or e["id"], v, ""])
    type_rows = [head + ["Category", "Description", "AssetType"]] + [[n, who, when, (e.get("classification") or {}).get("code", ""), cls, "Fixed"] for n, (cls, e) in sorted(types.items())]
    comp_rows = [head + ["TypeName", "Space", "Description", "SerialNumber", "TagNumber"]] + [[c[0], c[1], c[2], c[3], c[5], c[6], "", c[7]] for c in comps]
    system = [head + ["Category", "ComponentNames"]]
    xlsxwrite.write(path, [("Contact", contact), ("Facility", facility), ("Floor", floor), ("Space", space), ("Zone", zone), ("Type", type_rows), ("Component", comp_rows), ("System", system), ("Attribute", attrs)])
    return {"path": path, "floors": len(floor) - 1, "spaces": len(space) - 1, "types": len(type_rows) - 1, "components": len(comp_rows) - 1, "attributes": len(attrs) - 1}
