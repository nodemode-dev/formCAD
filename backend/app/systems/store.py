import copy
import math

import numpy as np

from app.systems import sizing

SCHEMA = 1
HEADER = "SYSTEMS"
TYPES = {"supply": (0.30, 0.55, 0.85), "return": (0.55, 0.40, 0.80), "exhaust": (0.65, 0.60, 0.40), "heating": (0.85, 0.30, 0.25), "chilled": (0.25, 0.65, 0.80),
         "domestic": (0.30, 0.70, 0.45), "drainage": (0.45, 0.40, 0.35), "sprinkler": (0.85, 0.20, 0.30)}
EQUIPMENT = ("air handler", "fan", "pump", "boiler", "chiller", "terminal", "tank")
IFC_CLASS = {"air handler": "IfcUnitaryEquipment", "fan": "IfcFan", "pump": "IfcPump", "boiler": "IfcBoiler", "chiller": "IfcChiller", "terminal": "IfcAirTerminal", "tank": "IfcTank"}


class SystemsError(ValueError):
    pass


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "systems": {}, "runs": {}, "equipment": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        base.update(copy.deepcopy(raw))
    if int(base.get("schema", 1)) > SCHEMA:
        raise SystemsError("These systems were written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    return base


def save(d, Y: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(Y))


def _id(Y: dict, p: str) -> str:
    n = "%s%d" % (p, Y["next"])
    Y["next"] += 1
    return n


def add_system(Y: dict, raw: dict) -> dict:
    t = str(raw.get("type") or "supply")
    if t not in TYPES:
        raise SystemsError("A system type is one of %s." % ", ".join(TYPES))
    name = str(raw.get("name") or "").strip()[:60]
    if not name:
        raise SystemsError("A system needs a name.")
    if any(s["name"] == name for s in Y["systems"].values()):
        raise SystemsError("There is already a system called %s." % name)
    sid = _id(Y, "SY")
    Y["systems"][sid] = {"id": sid, "name": name, "type": t}
    return Y["systems"][sid]


def _pts(raw) -> list:
    if not isinstance(raw, list) or len(raw) < 2:
        raise SystemsError("A run follows two points or more, each [x, y, z].")
    out = [[float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0] for p in raw[:200]]
    if any(math.dist(a, b) < 1.0 for a, b in zip(out, out[1:])):
        raise SystemsError("Run points are at least 1 mm apart.")
    return out


def add_run(Y: dict, raw: dict) -> dict:
    kind = str(raw.get("kind") or "duct")
    if kind not in ("duct", "pipe"):
        raise SystemsError("A run is a duct or a pipe.")
    sys_id = str(raw.get("system") or "")
    if sys_id not in Y["systems"]:
        raise SystemsError("Pick the run's system first.")
    r = {"id": _id(Y, "DU" if kind == "duct" else "PI"), "kind": kind, "system": sys_id, "path": _pts(raw.get("path")), "flow": float(raw.get("flow") or 0.0)}
    if kind == "duct":
        r["shape"] = str(raw.get("shape") or "round")
        if r["shape"] not in ("round", "rect"):
            raise SystemsError("A duct is round or rect.")
        r["d"] = float(raw.get("d") or 315.0)
        r["w"], r["h"] = float(raw.get("w") or 400.0), float(raw.get("h") or 250.0)
    else:
        r["dn"] = int(raw.get("dn") or 25)
        r["d"] = dict(sizing.DN).get(r["dn"], float(raw.get("d") or 27.2)) + 6.0
    Y["runs"][r["id"]] = r
    return r


def size(Y: dict, rid: str, rate: float = 1.0, aspect: float = 2.0, vmax: float = 1.5) -> dict:
    r = Y["runs"].get(rid)
    if r is None:
        raise KeyError("No run %s." % rid)
    if r["flow"] <= 0:
        raise SystemsError("Give %s a flow before sizing it." % rid)
    if r["kind"] == "duct":
        if r["shape"] == "round":
            s = sizing.round_duct(r["flow"], rate)
            r["d"] = float(s["diameter_mm"])
        else:
            s = sizing.rect_duct(r["flow"], rate, aspect)
            r["w"], r["h"] = s["width_mm"], s["height_mm"]
    else:
        s = sizing.pipe(r["flow"], vmax)
        r["dn"] = s["dn"]
        r["d"] = s["inner_mm"] + 6.0
    r["sized"] = s
    return {"id": rid, **s}


def add_equipment(Y: dict, raw: dict) -> dict:
    kind = str(raw.get("kind") or "terminal")
    if kind not in EQUIPMENT:
        raise SystemsError("Equipment is one of %s." % ", ".join(EQUIPMENT))
    sys_id = str(raw.get("system") or "")
    if sys_id not in Y["systems"]:
        raise SystemsError("Pick the equipment's system first.")
    at = raw.get("at") or [0, 0, 0]
    sz = raw.get("size") or ([2000, 1000, 1200] if kind in ("air handler", "chiller", "boiler") else [600, 600, 300])
    e = {"id": _id(Y, "EQ"), "kind": kind, "system": sys_id, "name": str(raw.get("name") or kind.capitalize())[:60], "at": [float(at[0]), float(at[1]), float(at[2]) if len(at) > 2 else 0.0],
         "size": [float(sz[0]), float(sz[1]), float(sz[2])], "flow": float(raw.get("flow") or 0.0)}
    Y["equipment"][e["id"]] = e
    return e


def length(r: dict) -> float:
    return sum(math.dist(a, b) for a, b in zip(r["path"], r["path"][1:]))


def browser(Y: dict) -> list:
    out = []
    for s in Y["systems"].values():
        runs = [r for r in Y["runs"].values() if r["system"] == s["id"]]
        eq = [e for e in Y["equipment"].values() if e["system"] == s["id"]]
        dp = sum(length(r) / 1000.0 * r["sized"]["pa_per_m"] for r in runs if r.get("sized"))
        out.append({**s, "runs": [{"id": r["id"], "kind": r["kind"], "length_m": round(length(r) / 1000.0, 2), "flow": r["flow"],
                                   "size": ("%g mm" % r["d"] if r["kind"] == "duct" and r["shape"] == "round" else "%gx%g mm" % (r["w"], r["h"]) if r["kind"] == "duct" else "DN%d" % r["dn"])} for r in runs],
                    "equipment": [{"id": e["id"], "kind": e["kind"], "name": e["name"]} for e in eq], "length_m": round(sum(length(r) for r in runs) / 1000.0, 2),
                    "flow_max": max([r["flow"] for r in runs] + [0.0]), "friction_pa": round(dp, 1)})
    return out


def mesh(Y: dict) -> dict:
    import manifold3d as mf

    verts, tris, t0, cols, ids, guids, classes = [], [], [], [], [], [], []
    nv = nt = 0

    def add(m, colour, guid, cls):
        nonlocal nv, nt
        mm = m.to_mesh()
        v, t = np.asarray(mm.vert_properties, float)[:, :3], np.asarray(mm.tri_verts, np.int64)
        if not len(t):
            return
        verts.append(v)
        tris.append(t + nv)
        t0.append(nt)
        cols.append(list(colour) + [1.0])
        ids.append(len(ids) + 1)
        guids.append(guid)
        classes.append(cls)
        nv += len(v)
        nt += len(t)

    for r in Y["runs"].values():
        colour = TYPES[Y["systems"][r["system"]]["type"]]
        parts = None
        for a, b in zip(r["path"], r["path"][1:]):
            a, b = np.asarray(a), np.asarray(b)
            d = b - a
            L = float(np.linalg.norm(d))
            z = d / L
            x = np.cross([0.0, 0.0, 1.0], z)
            x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-9 else np.array([1.0, 0.0, 0.0])
            y = np.cross(z, x)
            M4 = np.eye(4)
            M4[0:3, 0], M4[0:3, 1], M4[0:3, 2], M4[0:3, 3] = x, y, z, a
            if r["kind"] == "duct" and r["shape"] == "rect":
                body = mf.Manifold.cube([r["w"], r["h"], L]).translate([-r["w"] / 2.0, -r["h"] / 2.0, 0.0])
            else:
                body = mf.Manifold.cylinder(L, r["d"] / 2.0, r["d"] / 2.0, 20)
            seg = body.transform(M4[0:3, :])
            parts = seg if parts is None else parts + seg
        for p in r["path"][1:-1]:
            rad = (max(r["w"], r["h"]) if r["kind"] == "duct" and r["shape"] == "rect" else r["d"]) / 2.0
            parts = parts + mf.Manifold.sphere(rad, 16).translate(p)
        add(parts, colour, r["id"], "IfcDuctSegment" if r["kind"] == "duct" else "IfcPipeSegment")
    for e in Y["equipment"].values():
        w, dd, hh = e["size"]
        body = mf.Manifold.cube([w, dd, hh]).translate([e["at"][0] - w / 2.0, e["at"][1] - dd / 2.0, e["at"][2]])
        add(body, tuple(min(1.0, c * 0.8) for c in TYPES[Y["systems"][e["system"]]["type"]]), e["id"], IFC_CLASS[e["kind"]])
    if not verts:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64), "guids": np.array([]), "classes": np.array([])}
    return {"verts": np.concatenate(verts), "tris": np.concatenate(tris).astype(np.uint32), "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32),
            "ids": np.asarray(ids, np.int64), "guids": np.asarray(guids), "classes": np.asarray(classes)}
