import math

import numpy as np

from app.bim import federation, store
from app.bim.store import BimStoreError
from app.building import authoring
from app.building import model as M
from app.services import bim

MODES = ("origin", "shared", "manual")
FLAT = {"E": 0.0, "N": 0.0, "H": 0.0, "turn": 0.0, "crs": ""}
_moved: dict = {}
_georef: dict = {}
_rows: dict = {}

CLASSES = {
    "wall": ("IfcWall", "IfcWallStandardCase"), "door": ("IfcDoor", "IfcDoorStandardCase"), "window": ("IfcWindow", "IfcWindowStandardCase"), "space": ("IfcSpace",), "slab": ("IfcSlab", "IfcSlabStandardCase"), "roof": ("IfcRoof",),
    "column": ("IfcColumn", "IfcColumnStandardCase"), "beam": ("IfcBeam", "IfcBeamStandardCase"), "stair": ("IfcStair", "IfcStairFlight"), "railing": ("IfcRailing",), "curtain": ("IfcCurtainWall",), "ceiling": ("IfcCovering",),
    "object": ("IfcFurniture", "IfcFurnishingElement", "IfcSanitaryTerminal", "IfcSystemFurnitureElement"), "rebar": ("IfcReinforcingBar", "IfcReinforcingMesh"), "connection": ("IfcPlate", "IfcElementAssembly", "IfcMechanicalFastener"),
}


def survey(h: dict) -> dict:
    return {**FLAT, **(h.get("survey") or {})}


def set_survey(h: dict, raw: dict) -> dict:
    cur = survey(h)
    for k in ("E", "N", "H", "turn"):
        if raw.get(k) is not None:
            cur[k] = M.num(raw[k], {"E": "easting", "N": "northing", "H": "height", "turn": "angle"}[k], -1e9, 1e9)
    if raw.get("crs") is not None:
        cur["crs"] = str(raw["crs"])[:80]
    h["survey"] = cur
    return cur


def to_shared(s: dict, p) -> list:
    a = math.radians(s["turn"])
    x, y = float(p[0]) / 1000.0, float(p[1]) / 1000.0
    return [s["E"] + x * math.cos(a) - y * math.sin(a), s["N"] + x * math.sin(a) + y * math.cos(a), s["H"] + float(p[2] if len(p) > 2 else 0.0) / 1000.0]


def from_shared(s: dict, q) -> list:
    a = math.radians(s["turn"])
    dx, dy = float(q[0]) - s["E"], float(q[1]) - s["N"]
    return [(dx * math.cos(a) + dy * math.sin(a)) * 1000.0, (-dx * math.sin(a) + dy * math.cos(a)) * 1000.0, (float(q[2] if len(q) > 2 else s["H"]) - s["H"]) * 1000.0]


def georef(doc_id: str, rec: dict) -> dict | None:
    cur = federation.live(doc_id, rec)
    key = (doc_id, rec["id"])
    sig = (cur["handle"], tuple(cur["applied"]))
    hit = _georef.get(key)
    if hit is None or hit[0] != sig:
        g = bim.call("georef_read", {"model": cur["handle"]})
        mc = g.get("map_conversion") if g.get("supported") else None
        got = None
        if mc:
            k = float(g.get("map_unit_m") or 1.0)
            got = {"E": float(mc.get("Eastings") or 0.0) * k, "N": float(mc.get("Northings") or 0.0) * k, "H": float(mc.get("OrthogonalHeight") or 0.0) * k,
                   "turn": math.degrees(math.atan2(float(mc.get("XAxisOrdinate") or 0.0), float(mc.get("XAxisAbscissa") if mc.get("XAxisAbscissa") is not None else 1.0))), "crs": (g.get("crs") or {}).get("Name") or ""}
        hit = (sig, got)
        _georef[key] = hit
    return hit[1]


def position(h: dict, doc_id: str, rec: dict) -> dict:
    p = rec.get("place") or {"mode": "origin"}
    if p["mode"] == "manual":
        return {"mode": "manual", "at": list(p["at"]), "turn": float(p["turn"])}
    if p["mode"] == "shared":
        g = georef(doc_id, rec)
        if g is None:
            return {"mode": "shared", "at": [0.0, 0.0, 0.0], "turn": 0.0, "missing": True}
        s = survey(h)
        return {"mode": "shared", "at": from_shared(s, [g["E"], g["N"], g["H"]]), "turn": g["turn"] - s["turn"]}
    return {"mode": "origin", "at": [0.0, 0.0, 0.0], "turn": 0.0}


def matrix(p: dict) -> np.ndarray:
    a = math.radians(p["turn"])
    m = np.eye(4)
    m[0, 0], m[0, 1], m[1, 0], m[1, 1] = math.cos(a), -math.sin(a), math.sin(a), math.cos(a)
    m[:3, 3] = p["at"]
    return m


def still(m: np.ndarray) -> bool:
    return bool(np.allclose(m, np.eye(4), atol=1e-6))


def set_place(h: dict, doc_id: str, mid: str, raw: dict) -> dict:
    rec = store.model(h, mid)
    mode = str(raw.get("mode") or "manual")
    if mode not in MODES:
        raise BimStoreError("A linked model sits at its own origin, by shared coordinates, or where you put it.")
    if mode == "shared" and georef(doc_id, rec) is None:
        raise BimStoreError("%s holds no georeferencing, so it cannot be placed by shared coordinates." % rec["name"])
    if mode == "manual":
        old = position(h, doc_id, rec)
        at = raw.get("at") if raw.get("at") is not None else old["at"]
        at = [M.num(c, "position", -1e10, 1e10) for c in [*at, 0.0, 0.0][:3]]
        if raw.get("by"):
            at = [a + M.num(b, "move", -1e10, 1e10) for a, b in zip(at, [*raw["by"], 0.0, 0.0][:3])]
        rec["place"] = {"mode": "manual", "at": at, "turn": M.num(raw.get("turn") if raw.get("turn") is not None else old["turn"], "rotation", -3600, 3600)}
    elif mode == "origin":
        rec.pop("place", None)
    else:
        rec["place"] = {"mode": "shared"}
    return {"id": mid, **position(h, doc_id, rec)}


def acquire(h: dict, doc_id: str, mid: str) -> dict:
    rec = store.model(h, mid)
    g = georef(doc_id, rec)
    if g is None:
        raise BimStoreError("%s holds no georeferencing to take over." % rec["name"])
    p = position(h, doc_id, rec)
    turn = g["turn"] - p["turn"]
    a = math.radians(turn)
    x, y = p["at"][0] / 1000.0, p["at"][1] / 1000.0
    return set_survey(h, {"E": g["E"] - (x * math.cos(a) - y * math.sin(a)), "N": g["N"] - (x * math.sin(a) + y * math.cos(a)), "H": g["H"] - p["at"][2] / 1000.0, "turn": turn, "crs": g["crs"]})


def save_position(h: dict, name: str, use: bool = False, drop: bool = False) -> dict:
    name = str(name or "").strip()[:60]
    if not name:
        raise BimStoreError("Name the position.")
    P = h.setdefault("positions", {})
    if drop:
        if P.pop(name, None) is None:
            raise BimStoreError("No position %s." % name)
        return {"removed": name}
    if use:
        if name not in P:
            raise BimStoreError("No position %s." % name)
        return set_survey(h, P[name])
    P[name] = survey(h)
    return {name: P[name]}


def moved_arrays(h: dict, doc_id: str, rec: dict, arrays: dict) -> tuple:
    m = matrix(position(h, doc_id, rec))
    if still(m):
        return arrays, ""
    v = np.asarray(arrays["verts"], np.float64) @ m[:3, :3].T + m[:3, 3]
    return {**arrays, "verts": v}, "-" + "_".join("%.3f" % x for x in (*m[:3, 3], m[0, 0], m[1, 0]))


def handle(h: dict, doc_id: str, rec: dict) -> str:
    cur = federation.live(doc_id, rec)
    m = matrix(position(h, doc_id, rec))
    if still(m):
        return cur["handle"]
    key = (doc_id, rec["id"])
    sig = (cur["handle"], tuple(cur["applied"]), tuple(m.ravel().round(6).tolist()))
    hit = _moved.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    if hit and hit[0][0] == cur["handle"]:
        try:
            bim.call("close", {"model": hit[1]})
        except bim.BimError:
            pass
    got = bim.call("moved", {"model": cur["handle"], "matrix": m.tolist()}, timeout=600.0)["model"]
    _moved[key] = (sig, got)
    return got


def stamp(h: dict, path: str) -> bool:
    s = h.get("survey")
    if not s:
        return False
    s = survey(h)
    a = math.radians(s["turn"])
    got = bim.call("open", {"path": path})["model"]
    try:
        bim.call("georef_write", {"model": got, "metres": True, "crs": {"Name": s["crs"] or "Site"}, "map_conversion": {"Eastings": s["E"], "Northings": s["N"], "OrthogonalHeight": s["H"], "XAxisAbscissa": math.cos(a), "XAxisOrdinate": math.sin(a)}})
        bim.call("save", {"model": got, "path": path}, timeout=600.0)
    finally:
        bim.call("close", {"model": got})
    return True


def levels(h: dict, doc_id: str, rec: dict) -> dict:
    got = bim.call("native", {"model": handle(h, doc_id, rec)}, timeout=600.0)
    return {"storeys": {s["guid"]: {"what": "storey", "name": s["name"], "elevation": s["elevation"], "height": s["height"]} for s in got["storeys"]},
            "grids": {g["guid"]: {"what": "grid", "name": g["name"], "points": g["points"]} for g in got.get("grids") or [] if g["name"]}}


def copy_levels(b: dict, mid: str, name: str, found: dict, what=("storey", "grid")) -> dict:
    mon = b.setdefault("monitor", {}).setdefault(mid, {"name": name, "items": {}})
    made = {"storeys": 0, "grids": 0, "matched": 0}
    if "storey" in what:
        for guid, s in sorted(found["storeys"].items(), key=lambda x: x[1]["elevation"]):
            ours = next((x for x in b["storeys"] if abs(x["elevation"] - s["elevation"]) < 1.0), None)
            if ours is None:
                ours = M.add_storey(b, s["name"], s["elevation"], max(1.0, s["height"]))
                made["storeys"] += 1
            else:
                made["matched"] += 1
            mon["items"][guid] = {**s, "ours": ours["id"]}
    if "grid" in what:
        for guid, g in found["grids"].items():
            ours = next((x for x in b["grids"] if x["name"] == g["name"][:8]), None)
            if ours is None:
                ours = _grid(b, g)
                made["grids"] += 1
            else:
                made["matched"] += 1
            mon["items"][guid] = {**g, "ours": ours["id"]}
    return made


def _grid(b: dict, g: dict) -> dict:
    a, z = g["points"][0], g["points"][-1]
    if len(g["points"]) == 2 and abs(a[0] - z[0]) < 0.5:
        return M.add_grid(b, g["name"], "x", a[0], min(a[1], z[1]), max(a[1], z[1]))
    if len(g["points"]) == 2 and abs(a[1] - z[1]) < 0.5:
        return M.add_grid(b, g["name"], "y", a[1], min(a[0], z[0]), max(a[0], z[0]))
    return authoring.add_line(b, g["name"], a, z)


def _off(a: list, z: list, p: list, q: list) -> float:
    L = math.dist(a, z) or 1.0
    u = ((z[0] - a[0]) / L, (z[1] - a[1]) / L)
    return max(abs((c[0] - a[0]) * -u[1] + (c[1] - a[1]) * u[0]) for c in (p, q))


def compare(b: dict, mid: str, found: dict) -> dict:
    mon = (b.get("monitor") or {}).get(mid)
    if not mon:
        raise BimStoreError("Copy the levels and grids of this model first.")
    now = {**found["storeys"], **found["grids"]}
    rows = []
    for guid, it in mon["items"].items():
        cur = now.get(guid)
        kind = it["what"]
        ours = next((x for x in b["storeys" if kind == "storey" else "grids"] if x["id"] == it["ours"]), None)
        rec = {"guid": guid, "what": kind, "name": it["name"], "ours": it["ours"]}
        if cur is None:
            rows.append({**rec, "change": "gone", "text": "is no longer in the linked model"})
            continue
        if ours is None:
            rows.append({**rec, "change": "ours gone", "text": "was removed from this building"})
            continue
        if kind == "storey":
            d = cur["elevation"] - ours["elevation"]
            if abs(d) > 0.5:
                theirs = abs(cur["elevation"] - it["elevation"]) > 0.5
                rows.append({**rec, "change": "moved" if theirs else "ours moved", "by": round(d, 1), "text": ("moved by %+.0f mm in the linked model" if theirs else "stands %+.0f mm away from ours") % d})
        else:
            p = authoring.geom(ours)
            d = _off(p[0], p[-1], cur["points"][0], cur["points"][-1])
            if d > 0.5:
                theirs = _off(it["points"][0], it["points"][-1], cur["points"][0], cur["points"][-1]) > 0.5
                rows.append({**rec, "change": "moved" if theirs else "ours moved", "by": round(d, 1), "text": ("moved by %.0f mm in the linked model" if theirs else "lies %.0f mm away from ours") % d})
        if cur["name"] != it["name"]:
            rows.append({**rec, "change": "renamed", "to": cur["name"], "text": "is called %s now" % cur["name"]})
    for guid, cur in now.items():
        if guid not in mon["items"]:
            rows.append({"guid": guid, "what": cur["what"], "name": cur["name"], "ours": "", "change": "new", "text": "is new in the linked model"})
    return {"model": mid, "watched": len(mon["items"]), "changes": rows}


def settle(b: dict, mid: str, found: dict, guids: list, accept: bool) -> dict:
    mon = (b.get("monitor") or {}).get(mid)
    if not mon:
        raise BimStoreError("Copy the levels and grids of this model first.")
    now = {**found["storeys"], **found["grids"]}
    rows = compare(b, mid, found)["changes"]
    want = set(guids or [r["guid"] for r in rows])
    done, moved = [], []
    for g in sorted(want, key=lambda g: -float((now.get(g) or {}).get("elevation") or 0.0)):
        cur, it = now.get(g), mon["items"].get(g)
        if cur is None:
            mon["items"].pop(g, None)
            done.append(g)
            continue
        if accept and it is None:
            copy_levels(b, mid, mon["name"], {"storeys": {g: cur} if cur["what"] == "storey" else {}, "grids": {g: cur} if cur["what"] == "grid" else {}})
        elif accept and cur["what"] == "storey" and any(s["id"] == it["ours"] for s in b["storeys"]):
            M.edit_storey(b, it["ours"], {"elevation": cur["elevation"], "name": cur["name"]})
            moved.append(it["ours"])
        elif accept and cur["what"] == "grid" and any(x["id"] == it["ours"] for x in b["grids"]):
            ours = next(x for x in b["grids"] if x["id"] == it["ours"])
            a, z = cur["points"][0], cur["points"][-1]
            if ours["axis"] in ("x", "y"):
                i = 0 if ours["axis"] == "x" else 1
                if abs(a[i] - z[i]) < 0.5:
                    moved += authoring.move_grid(b, ours["id"], {"offset": a[i]})["moved"]
            elif ours.get("kind") == "line":
                moved += authoring.move_grid(b, ours["id"], {"p0": a, "p1": z})["moved"]
        if it is not None:
            mon["items"][g] = {**cur, "ours": it["ours"]}
        done.append(g)
    return {"done": done, "moved": moved}


def rows(doc, source: str) -> list:
    h = store.header(doc.drawing)
    want = None if source == "element" else {c for c in CLASSES.get(source, ())}
    out = []
    for mid in h["order"]:
        rec = h["models"][mid]
        cur = federation.geometry(doc.id, rec)
        sig = (cur["mesh_key"], len(rec["journal"]), cur["handle"])
        hit = _rows.get((doc.id, mid))
        if hit is None or hit[0] != sig:
            hit = (sig, {}, federation.load_npz(cur["mesh"]))
            _rows[(doc.id, mid)] = hit
        a = hit[2]
        t0 = [*a["tstart"].tolist(), len(a["tris"])]
        need = [i for i, c in enumerate(a["classes"].tolist()) if want is None or str(c) in want]
        ask = [str(a["guids"][i]) for i in need if str(a["guids"][i]) not in hit[1]]
        for k in range(0, len(ask), 200):
            for p in bim.call("props", {"model": cur["handle"], "ids": ask[k:k + 200]}, timeout=600.0).get("elements") or []:
                hit[1][str(p["guid"])] = p
        for i in need:
            p = hit[1].get(str(a["guids"][i]))
            if p is None:
                continue
            tri = a["verts"][a["tris"][t0[i]:t0[i + 1]]]
            vol = abs(float(np.einsum("ij,ij->i", tri[:, 0], np.cross(tri[:, 1], tri[:, 2])).sum())) / 6.0 if len(tri) else 0.0
            r = {"id": "%s:%s" % (mid, p["guid"]), "model": rec["name"], "kind": source if source != "element" else str(p["class"])[3:].lower(), "class": p["class"], "name": (p.get("attributes") or {}).get("Name") or "", "storey": (p.get("container") or {}).get("name") or "",
                 "type_name": (p.get("type") or {}).get("name") or "", "volume_m3": round(vol / 1e9, 4)}
            for key, attr in (("width", "OverallWidth"), ("height", "OverallHeight"), ("number", "Tag")):
                v = (p.get("attributes") or {}).get(attr)
                if v not in (None, ""):
                    r[key] = v
            for sets in (p.get("psets") or {}, p.get("qtos") or {}):
                for ps, vals in sets.items():
                    for k2, v in (vals or {}).items():
                        if isinstance(v, (str, int, float, bool)):
                            r["%s.%s" % (ps, k2)] = v
            out.append(r)
    return out
