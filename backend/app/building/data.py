import csv
import json
import math
import os
import re
from datetime import datetime

from app.building import geometry as G
from app.building import model as M
from app.building import rooms, solids
from app.core.eastern import EASTERN

MAX_HISTORY = 50
MAX_EXPR = 24
MAX_DEFS = 400
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,39}$")
TYPES = ("text", "number", "bool")
MEASURED = ("wall", "slab", "roof", "ceiling", "beam", "column", "door", "window", "space", "curtain", "stair", "railing")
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


def shapes(h: dict):
    return solids.Shapes(h)


def measure(h: dict, e: dict, made=None) -> dict:
    """Every size of an element in mm, mm2, mm3 and kg, from its solid: area is net of openings and along the slope, gross_area holds the openings too."""
    from app.building import shapes as SH
    from app.building import steel

    out, k = {}, e["kind"]
    made = made or solids.Shapes(h)
    try:
        out["volume"] = made.volume(e)
    except Exception:
        pass
    vol, thick = out.get("volume"), float(e.get("thickness") or 0.0)
    if e.get("outline"):
        out["area"] = abs(M.area(e["outline"]))
        out["perimeter"] = sum(math.dist(e["outline"][i], e["outline"][(i + 1) % len(e["outline"])]) for i in range(len(e["outline"])))
    if k == "wall":
        pts = G.axis_points(e)
        out["length"] = float(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])))
        out["gross_area"] = out["length"] * M.tall(h, e) if made.plain_wall(e) or not thick else float(made.wall_body(e).volume()) / thick
        out["area"] = vol / thick if vol is not None and thick else out["gross_area"]
    elif k == "space":
        out["area"] -= sum(abs(M.area(q)) for q in e.get("holes") or [])
    elif k in ("slab", "ceiling", "roof"):
        plan = out["area"]
        stretch, lift = SH.roof_stretch(e) if k == "roof" else (1.0, thick)
        out["gross_area"] = plan * stretch
        if k == "roof":
            out["plan_area"] = plan
        out["area"] = out["gross_area"] * min(1.0, vol / (plan * lift)) if vol is not None and plan * lift > 0 else out["gross_area"]
    elif k in M.HOSTED:
        out["area"] = float(e["width"]) * float(e["height"])
    elif k == "curtain":
        out["length"] = math.dist(e["start"], e["end"])
        out["area"] = out["length"] * float(e["height"])
    elif k == "beam":
        out["length"] = math.dist((*e["start"], e["z"]), (*e["end"], e["z2"]))
    elif k == "column":
        out["length"] = M.tall(h, e)
    elif k == "railing":
        path = SH.rail_path(h, e)
        out["length"] = float(sum(math.dist(a, b) for a, b in zip(path, path[1:])))
    if k in ("beam", "column") and e["profile"].get("name"):
        kg = steel.catalogue().get(e["profile"]["name"], {}).get("mass") or steel.area(e["profile"]) * 1e-6 * steel.DENSITY
        out["weight"] = kg * out["length"] / 1000.0
    return out


def bill(h: dict) -> list:
    """Volume and area by element and material; rolled steel counts by its catalogue weight, which holds the root fillets."""
    from app.building import steel

    made, rows = solids.Shapes(h), []
    for e in h["elements"].values():
        if e["kind"] not in ("wall", "slab", "roof", "ceiling", "column", "beam", "stair") or not M.visible(h, e):
            continue
        m = measure(h, e, made)
        vol = m["weight"] / steel.DENSITY if m.get("weight") else m.get("volume", 0.0) / 1e9
        rows.append({"id": e["id"], "kind": e["kind"], "material": e.get("material") or "", "volume_m3": vol, "area_m2": m.get("area", 0.0) / 1e6})
    return rows


def qto(h: dict, e: dict, made=None) -> dict:
    """The standard IFC quantity set of an element, by set name: lengths in mm, areas in m2, volumes in m3, weights in kg."""
    k = e["kind"]
    if k not in MEASURED:
        return {}
    m = measure(h, e, made)
    a = {q: m[q] / 1e6 for q in ("area", "gross_area", "plan_area") if q in m}
    v, long, thick, kg = m.get("volume", 0.0) / 1e9, m.get("length", 0.0), float(e.get("thickness") or 0.0), m.get("weight")
    if k == "wall":
        name, q = "Wall", {"Length": long, "Width": thick, "Height": M.tall(h, e), "GrossSideArea": a["gross_area"], "NetSideArea": a["area"], "GrossVolume": a["gross_area"] * thick / 1000.0, "NetVolume": v}
    elif k == "slab":
        name, q = "Slab", {"Depth": thick, "Perimeter": m["perimeter"], "GrossArea": a["gross_area"], "NetArea": a["area"], "GrossVolume": a["gross_area"] * thick / 1000.0, "NetVolume": v}
    elif k == "roof":
        name, q = "Roof", {"GrossArea": a["gross_area"], "NetArea": a["area"], "ProjectedArea": a["plan_area"], "NetVolume": v}
    elif k == "ceiling":
        name, q = "Covering", {"Width": thick, "GrossArea": a["gross_area"], "NetArea": a["area"]}
    elif k in ("beam", "column"):
        name, q = k.capitalize(), {"Length": long, "GrossVolume": v, "NetVolume": v, **({"GrossWeight": kg, "NetWeight": kg} if kg else {})}
    elif k in M.HOSTED:
        name, q = k.capitalize(), {"Width": e["width"], "Height": e["height"], "Perimeter": 2.0 * (e["width"] + e["height"]), "Area": a["area"]}
    elif k == "space":
        name, q = "Space", {"Height": e["height"], "GrossFloorArea": abs(M.area(e["outline"])) / 1e6, "NetFloorArea": a["area"], "NetVolume": v}
    elif k == "curtain":
        name, q = "CurtainWall", {"Length": long, "Height": e["height"], "GrossSideArea": a["area"], "NetSideArea": a["area"]}
    elif k == "stair":
        name, q = "StairFlight" if e["shape"] == "straight" else "Stair", {"GrossVolume": v, "NetVolume": v}
    elif k == "railing":
        name, q = "Railing", {"Length": long}
    else:
        return {}
    return {"Qto_%sBaseQuantities" % name: {key: round(float(x), 6) for key, x in q.items()}}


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


def cobie(h: dict, path: str, author: str = "", drawing=None) -> dict:
    from app.building import cobie as CB

    return CB.write(h, path, author, drawing)
