import contextvars
import csv
import math

from app.building import data as DA
from app.building import model as M

BUILDING = ("wall", "door", "window", "space", "slab", "roof", "column", "beam", "stair", "railing", "curtain", "object", "rebar", "connection", "mass", "ceiling", "opening", "dormer")
SOURCES = BUILDING + ("element", "steel", "type", "zone", "systems_run", "systems_equipment", "systems_fitting", "circuit", "panel", "site_structure", "site_pipe", "site_pad", "punch")
LINKED = ("without", "with", "only")
DOC: contextvars.ContextVar = contextvars.ContextVar("schedule_doc", default=None)
OPS = ("=", "!=", "<", "<=", ">", ">=", "contains", "empty", "not empty")
TOTALS = ("none", "sum", "count", "avg", "min", "max")
LOCKED = {"id", "kind", "storey", "psets", "outline", "path", "start", "end", "at", "layers", "profile", "openings", "history", "expr"}
WORKED_OUT = {"layer_list", "rooms", "type_name", "zones"}
MAX_SCHEDULES = 200


class DesignerError(ValueError):
    pass


def _flat(prefix: str, d: dict, out: dict) -> None:
    for k, v in (d or {}).items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[prefix + k] = v


def _reach(h: dict, e: dict) -> tuple:
    """Points beside an element where a room can be: on both sides of a wall, a door or a window, else its own place."""
    host = h["elements"].get(e.get("host") or "", {}) if e["kind"] in M.HOSTED else e
    if host.get("kind") in ("wall", "curtain") and host.get("start") and host.get("end"):
        a, b = host["start"], host["end"]
        L = math.dist(a, b) or 1.0
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        off = float(host.get("thickness") or 100.0) / 2.0 + 200.0
        steps = [float(e["at"])] if e is not host else [L * (i + 0.5) / max(1, min(40, round(L / 500.0))) for i in range(max(1, min(40, round(L / 500.0))))]
        return [(a[0] + u[0] * s - u[1] * off * k, a[1] + u[1] * s + u[0] * off * k) for s in steps for k in (1.0, -1.0)]
    at = e.get("at") or e.get("start") or (e.get("path") or [None])[0]
    return [(float(at[0]), float(at[1]))] if isinstance(at, (list, tuple)) and len(at) >= 2 else []


def _holds(ring: list, q: tuple) -> bool:
    hit, j = False, len(ring) - 1
    for i in range(len(ring)):
        a, b = ring[i], ring[j]
        if (a[1] > q[1]) != (b[1] > q[1]) and q[0] < (b[0] - a[0]) * (q[1] - a[1]) / (b[1] - a[1]) + a[0]:
            hit = not hit
        j = i
    return hit


def rooms_of(h: dict, e: dict, spaces: dict) -> str:
    spots = _reach(h, e)
    names = []
    for s, x0, y0, x1, y1 in spaces.get(e.get("storey"), []):
        if any(x0 <= q[0] <= x1 and y0 <= q[1] <= y1 and _holds(s["outline"], q) and not any(_holds(o, q) for o in s.get("holes") or []) for q in spots):
            names.append(" ".join(x for x in (s.get("number"), s.get("name") or s["id"]) if x))
    return ", ".join(names)


def _spaces(h: dict) -> dict:
    out: dict = {}
    for s in h["elements"].values():
        if s["kind"] == "space" and s.get("outline") and M.visible(h, s):
            xs, ys = [p[0] for p in s["outline"]], [p[1] for p in s["outline"]]
            out.setdefault(s["storey"], []).append((s, min(xs), min(ys), max(xs), max(ys)))
    return out


def rows_of(doc, h: dict, source: str, linked: str = "without", only: str = "") -> list:
    if source not in SOURCES:
        raise DesignerError("A schedule lists %s." % ", ".join(SOURCES))
    doc = doc or DOC.get()
    out = []
    if linked != "only":
        out = _own(doc, h, source, only)
    if linked != "without" and doc is not None and (source in BUILDING or source == "element"):
        from app.bim import links

        title = (h.get("project") or {}).get("name") or "Building model"
        for r in out:
            r["model"] = title
        out = out + links.rows(doc, source)
    return out


def _own(doc, h: dict, source: str, only: str = "") -> list:
    names = {s["id"]: s["name"] for s in h["storeys"]}
    out = []
    if source == "type":
        from app.building import types as TY

        for x in TY.summary(h):
            r = {"id": x["id"]}
            _flat("", {k: v for k, v in x.items() if k != "id"}, r)
            out.append(r)
        return out
    if source == "zone":
        from app.building import zones

        for z in zones.summary(h):
            r = {"id": z["id"], "rooms_named": ", ".join(h["elements"][s].get("name") or s for s in z["spaces"])}
            _flat("", {k: v for k, v in z.items() if k not in ("id", "color")}, r)
            out.append(r)
        return out
    if source in ("circuit", "panel"):
        from app.electrical import store as EL

        return EL.rows(EL.header(doc.drawing), source)
    if source in BUILDING or source in ("element", "steel"):
        shapes = DA.shapes(h)
        types = h.get("types") or {}
        spaces = _spaces(h)
        some = [h["elements"][only]] if only in h["elements"] else h["elements"].values()
        for e in sorted(some, key=lambda x: (x.get("storey", ""), x["id"])):
            if source == "steel" and not (e["kind"] in ("column", "beam") and (e.get("profile") or {}).get("kind") == "i"):
                continue
            if source in BUILDING and e["kind"] != source:
                continue
            if not M.visible(h, e):
                continue
            r = {"id": e["id"], "kind": e["kind"], "storey": names.get(e.get("storey"), e.get("storey", ""))}
            _flat("", {k: v for k, v in e.items() if k not in LOCKED}, r)
            if e["kind"] == "space":
                _flat("finish_", e.get("finishes") or {}, r)
                r["zones"] = ", ".join(z["name"] for z in (h.get("zones") or {}).values() if e["id"] in z["spaces"])
            if e.get("type") in types:
                r["type_name"] = types[e["type"]]["name"]
            for k, v in DA.measure(h, e, shapes).items():
                unit, part = ("_m", 1e3) if k in ("length", "perimeter") else ("_m2", 1e6) if k.endswith("area") else ("_m3", 1e9) if k == "volume" else ("_kg", 1.0)
                r[k + unit] = round(v / part, 4)
            layers = e.get("layers") or types.get(e.get("type") or "", {}).get("layers")
            if layers:
                r["layer_list"] = " | ".join("%s %g" % (l["material"], l["thickness"]) for l in layers)
            if spaces and e["kind"] not in ("space", "slab", "roof", "ceiling", "mass"):
                r["rooms"] = rooms_of(h, e, spaces)
            if e.get("profile"):
                r["profile"] = e["profile"].get("name") or e["profile"].get("kind")
            for pset, vals in (e.get("psets") or {}).items():
                _flat(pset + ".", vals, r)
            r.update(DA.expressions(h, e))
            out.append(r)
        return out
    if source.startswith("systems"):
        from app.systems import store as Y

        Ys = Y.header(doc.drawing)
        if source == "systems_fitting":
            from app.systems import network

            for f0 in network.fittings(Ys):
                r = {"id": f0["id"], "system": (Ys["systems"].get(f0["system"]) or {}).get("name", f0["system"])}
                _flat("", {k: v for k, v in f0.items() if k not in ("id", "system")}, r)
                out.append(r)
        elif source == "systems_run":
            for r0 in Ys["runs"].values():
                r = {"id": r0["id"], "system": (Ys["systems"].get(r0["system"]) or {}).get("name", r0["system"]), "length_m": round(Y.length(r0) / 1000.0, 3)}
                _flat("", {k: v for k, v in r0.items() if k not in ("path", "id", "system")}, r)
                out.append(r)
        else:
            for e0 in Ys["equipment"].values():
                r = {"id": e0["id"], "system": (Ys["systems"].get(e0["system"]) or {}).get("name", e0["system"])}
                _flat("", {k: v for k, v in e0.items() if k not in ("id", "system", "at", "size")}, r)
                out.append(r)
        return out
    if source.startswith("site"):
        from app.site import store as SS

        St = SS.header(doc.drawing)
        coll = {"site_structure": "structures", "site_pipe": "pipes", "site_pad": "pads"}[source]
        for o in St[coll].values():
            r = {"id": o["id"]}
            _flat("", {k: v for k, v in o.items() if k not in ("id", "outline", "at")}, r)
            if source == "site_pipe":
                a, b = St["structures"].get(o["from"]), St["structures"].get(o["to"])
                if a and b:
                    L = math.dist(a["at"], b["at"])
                    r["length_m"] = round(L / 1000.0, 3)
                    r["slope_percent"] = round((o["invert_out"] - o["invert_in"]) / max(L, 1e-6) * 100.0, 3)
            out.append(r)
        return out
    from app.review import store as RS

    for p in RS.header(doc.drawing)["punch"]:
        r = {"id": p["id"]}
        _flat("", {k: v for k, v in p.items() if k not in ("at", "photos", "history", "model")}, r)
        r["photos"] = len(p.get("photos") or [])
        out.append(r)
    return out


def fields_of(rows: list) -> list:
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    return keys


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return None


def _match(v, op: str, want) -> bool:
    if op == "empty":
        return v in (None, "")
    if op == "not empty":
        return v not in (None, "")
    if op == "contains":
        return str(want).lower() in str(v if v is not None else "").lower()
    a, b = _num(v), _num(want)
    if a is not None and b is not None:
        return {"=": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    sa, sb = str(v if v is not None else ""), str(want)
    return {"=": sa == sb, "!=": sa != sb, "<": sa < sb, "<=": sa <= sb, ">": sa > sb, ">=": sa >= sb}[op]


def check(defn: dict) -> dict:
    src = str(defn.get("source") or "")
    if src not in SOURCES:
        raise DesignerError("A schedule lists %s." % ", ".join(SOURCES))
    fields = []
    for f in defn.get("fields") or []:
        key = str(f.get("key") or "").strip()
        if not key:
            continue
        tot = str(f.get("total") or "none")
        if tot not in TOTALS:
            raise DesignerError("A total is %s." % ", ".join(TOTALS))
        dec = None if f.get("decimals") in (None, "") else max(0, min(6, int(f["decimals"])))
        wid = float(f.get("width") or 0)
        fields.append({"key": key[:80], "label": str(f.get("label") or key)[:60], "total": tot, "decimals": dec, "width": max(6.0, min(120.0, wid)) if wid else None})
    if not fields:
        raise DesignerError("A schedule needs at least one field.")
    calc = []
    for c in defn.get("calc") or []:
        key = str(c.get("key") or "").strip()
        if not key.isidentifier():
            raise DesignerError("A calculated field's name is letters, digits and underscores: %s." % key)
        calc.append({"key": key, "expr": str(c.get("expr") or "")[:200]})
    filters = []
    for f in defn.get("filters") or []:
        op = str(f.get("op") or "=")
        if op not in OPS:
            raise DesignerError("A filter compares with %s." % ", ".join(OPS))
        filters.append({"key": str(f.get("key") or ""), "op": op, "value": f.get("value")})
    sort = [{"key": str(s.get("key") or ""), "desc": bool(s.get("desc"))} for s in defn.get("sort") or [] if s.get("key")]
    linked = str(defn.get("linked") or "without")
    if linked not in LINKED:
        raise DesignerError("Linked models are %s." % ", ".join(LINKED))
    return {"id": str(defn.get("id") or ""), "name": str(defn.get("name") or "Schedule")[:80], "source": src, "linked": linked, "fields": fields, "calc": calc, "filters": filters, "sort": sort,
            "group_by": str(defn.get("group_by") or ""), "totals": bool(defn.get("totals", True)), "itemise": bool(defn.get("itemise", True))}


def _fmt(v, dec):
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, float) and dec is None:
        return ("%.3f" % v).rstrip("0").rstrip(".")
    if dec is not None and _num(v) is not None:
        return "%.*f" % (dec, _num(v))
    return str(v)


def evaluate(doc, h: dict, defn: dict) -> dict:
    from app.review import plansets as PS

    d = check(defn)
    only = next((str(f["value"]) for f in d["filters"] if f["key"] == "id" and f["op"] == "="), "")
    rows = rows_of(doc, h, d["source"], d["linked"], only)
    available = fields_of(rows)[:400]
    for r in rows:
        for c in d["calc"]:
            names = {k: _num(v) for k, v in r.items() if _num(v) is not None and str(k).isidentifier()}
            try:
                r[c["key"]] = round(PS.formula(c["expr"], names), 6)
            except Exception:
                r[c["key"]] = None
    rows = [r for r in rows if all(_match(r.get(f["key"]), f["op"], f["value"]) for f in d["filters"])]
    for s in reversed(d["sort"]):
        rows.sort(key=lambda r, k=s["key"]: (_num(r.get(k)) is None, _num(r.get(k)) if _num(r.get(k)) is not None else str(r.get(k, ""))), reverse=s["desc"])
    keys = [f["key"] for f in d["fields"]]

    def totals(group: list) -> list:
        out = []
        for f in d["fields"]:
            vals = [_num(r.get(f["key"])) for r in group]
            nums = [v for v in vals if v is not None]
            t = f["total"]
            out.append(None if t == "none" else len(group) if t == "count" else (sum(nums) if t == "sum" else (sum(nums) / len(nums) if nums and t == "avg" else (min(nums) if nums and t == "min" else (max(nums) if nums and t == "max" else None)))))
        return out

    groups = []
    if d["group_by"]:
        seen = {}
        for r in rows:
            seen.setdefault(str(r.get(d["group_by"], "")), []).append(r)
        groups = list(seen.items())
    else:
        groups = [("", rows)]
    table = []
    for name, grp in groups:
        if d["group_by"]:
            table.append({"type": "group", "label": "%s: %s" % (d["group_by"], name or "(none)"), "count": len(grp)})
        if d["itemise"]:
            for r in grp:
                table.append({"type": "row", "id": r.get("id"), "cells": [r.get(k) for k in keys], "text": [_fmt(r.get(k), f["decimals"]) for k, f in zip(keys, d["fields"])]})
        if d["group_by"] and any(f["total"] != "none" for f in d["fields"]):
            tv = totals(grp)
            table.append({"type": "subtotal", "label": name, "cells": tv, "text": [_fmt(v, f["decimals"] if f["decimals"] is not None else 2) for v, f in zip(tv, d["fields"])]})
    grand = totals(rows) if d["totals"] and any(f["total"] != "none" for f in d["fields"]) else None
    if grand is not None:
        table.append({"type": "total", "label": "Total", "cells": grand, "text": [_fmt(v, f["decimals"] if f["decimals"] is not None else 2) for v, f in zip(grand, d["fields"])]})
    own = d["source"] in BUILDING or d["source"] in ("element", "steel")
    calc_keys = {c["key"] for c in d["calc"]}
    editable = [own and k not in LOCKED and k not in WORKED_OUT and not k.endswith(("_m", "_m2", "_m3")) and k != "profile" and k not in calc_keys for k in keys]
    return {"schedule": d, "columns": [{"key": f["key"], "label": f["label"], "editable": editable[i]} for i, f in enumerate(d["fields"])], "table": table,
            "count": len(rows), "available": available}


def edit_cell(h: dict, defn: dict, eid: str, key: str, value) -> dict:
    d = check(defn)
    if not (d["source"] in BUILDING or d["source"] in ("element", "steel")):
        raise DesignerError("Only building schedules can be edited; edit %s in its own panel." % d["source"].replace("_", " "))
    if key in LOCKED or key in WORKED_OUT or key.endswith(("_m", "_m2", "_m3")) or key == "profile":
        raise DesignerError("%s is measured or structural and cannot be typed in a schedule." % key)
    e = h["elements"].get(eid)
    if e is None and ":" in eid:
        raise DesignerError("That row comes from a linked model; change it in the Properties of that model.")
    if e is None:
        raise KeyError("No element %s." % eid)
    if "." in key:
        pset, prop = key.split(".", 1)
        cur = e.setdefault("psets", {}).setdefault(pset, {})
        old = cur.get(prop)
        cur[prop] = value if isinstance(value, (int, float, bool)) else str(value)[:200]
        DA.record(e, key, old, cur[prop], "schedule %s" % d["name"])
        return e
    return DA.edit_value(h, eid, key, DA._coerce(e, key, value), "schedule %s" % d["name"])


def table(doc, h: dict, defn: dict) -> dict:
    ev = evaluate(doc, h, defn)
    cols = [c["label"] for c in ev["columns"]]
    widths = [f["width"] or max(14.0, min(60.0, 2.2 * max([len(c["label"])] + [len(r["text"][i]) for r in ev["table"] if "text" in r] or [6]) + 3)) for i, (c, f) in enumerate(zip(ev["columns"], ev["schedule"]["fields"]))]
    rows = []
    for r in ev["table"]:
        if r["type"] == "group":
            rows.append([r["label"]] + [""] * (len(cols) - 1))
        elif r["type"] in ("subtotal", "total"):
            rows.append([("Subtotal " + r["label"]) if r["type"] == "subtotal" else "Total"] + r["text"][1:])
        else:
            rows.append(r["text"])
    return {"columns": cols, "widths": widths, "rows": rows}


def export(doc, h: dict, defn: dict, path: str) -> dict:
    tab = table(doc, h, defn)
    rows = [tab["columns"]] + tab["rows"]
    if path.lower().endswith(".csv"):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            csv.writer(fh).writerows(rows)
    else:
        from app.doc import xlsxwrite

        xlsxwrite.write(path, [(check(defn)["name"][:31], rows)])
    return {"path": path, "rows": len(rows) - 1}
