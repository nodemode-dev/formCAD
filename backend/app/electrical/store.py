import copy
import math

import numpy as np

from app.electrical import calc

SCHEMA = 1
HEADER = "ELECTRICAL"
DEVICES = {"socket": (180.0, 1.0, 1, 300.0), "light": (40.0, 0.95, 1, 2600.0), "switch": (0.0, 1.0, 1, 1100.0), "appliance": (2000.0, 1.0, 1, 300.0), "heater": (2000.0, 1.0, 1, 200.0), "motor": (3000.0, 0.85, 3, 0.0), "data": (0.0, 1.0, 1, 300.0), "charger": (7400.0, 1.0, 1, 1200.0)}
SIZES = {"socket": (86, 40, 86), "light": (600, 600, 60), "switch": (86, 40, 86), "appliance": (120, 60, 120), "heater": (900, 100, 400), "motor": (400, 300, 300), "data": (86, 40, 86), "charger": (300, 150, 400)}
IFC_CLASS = {"socket": "IfcOutlet", "light": "IfcLightFixture", "switch": "IfcSwitchingDevice", "appliance": "IfcElectricAppliance", "heater": "IfcSpaceHeater", "motor": "IfcElectricMotor", "data": "IfcOutlet", "charger": "IfcElectricAppliance"}
COLOURS = {"panel": (0.55, 0.57, 0.62), "socket": (0.85, 0.85, 0.80), "light": (0.95, 0.85, 0.45), "switch": (0.80, 0.80, 0.80), "appliance": (0.60, 0.70, 0.85), "heater": (0.85, 0.45, 0.35), "motor": (0.45, 0.60, 0.50), "data": (0.45, 0.65, 0.85), "charger": (0.45, 0.75, 0.55), "conduit": (0.65, 0.62, 0.55), "tray": (0.70, 0.72, 0.75)}
WAYS = ("conduit", "tray")
SETTINGS = {"voltage": (400.0, 10.0, 1e6), "phase_voltage": (230.0, 5.0, 1e6), "drop_light": (3.0, 0.1, 20.0), "drop_power": (5.0, 0.1, 20.0), "fill_tray": (50.0, 1.0, 100.0), "slack": (10.0, 0.0, 200.0)}
MAX_ITEMS = 20000


class ElectricalError(ValueError):
    pass


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "panels": {}, "devices": {}, "circuits": {}, "ways": {}, "tables": {}, "settings": {k: v[0] for k, v in SETTINGS.items()}, "demand": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        base.update(copy.deepcopy(raw))
        base["settings"] = {**blank()["settings"], **base["settings"]}
    if int(base.get("schema", 1)) > SCHEMA:
        raise ElectricalError("This wiring was written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    return base


def save(d, E: dict) -> None:
    d.set_header(HEADER, copy.deepcopy(E))


def _id(E: dict, p: str) -> str:
    n = "%s%d" % (p, E["next"])
    E["next"] += 1
    return n


def num(v, name: str, lo: float, hi: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise ElectricalError("%s is a number." % name.capitalize())
    if not math.isfinite(x) or not lo <= x <= hi:
        raise ElectricalError("%s lies between %g and %g." % (name.capitalize(), lo, hi))
    return x


def _spot(v) -> list:
    return [num(c, "position", -1e9, 1e9) for c in [*(v or [0, 0, 0]), 0.0, 0.0][:3]]


def _get(E: dict, coll: str, ident: str) -> dict:
    x = E[coll].get(ident)
    if x is None:
        raise KeyError("No %s %s." % (coll.rstrip("s"), ident))
    return x


def _name(E: dict, coll: str, name: str, own: str = "") -> str:
    name = str(name or "").strip()[:60]
    if not name:
        raise ElectricalError("Give it a name.")
    if any(x["name"] == name and x["id"] != own for x in E[coll].values()):
        raise ElectricalError("There is already one called %s." % name)
    return name


def _cable(raw: dict, old: dict) -> dict:
    out = dict(old)
    for k, dflt in (("material", "copper"), ("insulation", "pvc")):
        v = str(raw.get(k) or out.get(k) or dflt).lower()
        if (k == "material" and v not in calc.RESISTIVITY) or (k == "insulation" and v not in ("pvc", "xlpe")):
            raise ElectricalError("A cable is copper or aluminium, with pvc or xlpe insulation.")
        out[k] = v
    if raw.get("size") not in (None, ""):
        s = num(raw["size"], "cable size", 0.5, 1000.0)
        if s not in calc.SECTIONS:
            raise ElectricalError("Cable sizes are %s mm²." % ", ".join("%g" % x for x in calc.SECTIONS))
        out["size"] = s
    out.setdefault("size", 2.5)
    if "table" in raw:
        out["table"] = str(raw["table"] or "")
    if raw.get("factor") is not None:
        out["factor"] = num(raw["factor"], "correction factor", 0.05, 2.0)
    return out


def _feeds(E: dict, a: str, b: str) -> bool:
    while b:
        if a == b:
            return True
        b = (E["panels"].get(b) or {}).get("fed_by") or ""
    return False


def panel(E: dict, raw: dict, pid: str = "") -> dict:
    old = _get(E, "panels", pid) if pid else {}
    p = dict(old)
    n = len(E["panels"]) + 1
    while not pid and any(x["name"] == "DB%d" % n for x in E["panels"].values()):
        n += 1
    p["name"] = _name(E, "panels", raw.get("name") or old.get("name") or "DB%d" % n, pid)
    p["at"] = _spot(raw["at"]) if raw.get("at") is not None else old.get("at", [0.0, 0.0, 0.0])
    p["size"] = [num(c, "size", 1.0, 1e5) for c in (raw.get("size") or old.get("size") or (500, 200, 800))[:3]]
    p["turn"] = num(raw.get("turn", old.get("turn", 0.0)) or 0.0, "rotation", -360, 360)
    p["phases"] = int(raw.get("phases") or old.get("phases") or 3)
    if p["phases"] not in (1, 3):
        raise ElectricalError("A panel has one phase or three.")
    p["main"] = num(raw.get("main") or old.get("main") or 63.0, "main breaker", 1.0, 1e5)
    p["spaces"] = int(num(raw.get("spaces") or old.get("spaces") or 24, "number of ways", 1, 500))
    fed = str(raw["fed_by"] or "") if "fed_by" in raw else old.get("fed_by", "")
    if fed:
        _get(E, "panels", fed)
        if pid and _feeds(E, pid, fed):
            raise ElectricalError("A panel cannot feed itself.")
        if p["phases"] == 3 and E["panels"][fed]["phases"] == 1:
            raise ElectricalError("A three phase panel needs a three phase supply.")
    p["fed_by"] = fed
    p["cable"] = _cable(raw.get("cable") or {}, old.get("cable") or {"size": 16.0})
    if "length" in raw:
        p["length"] = num(raw["length"] or 0.0, "length", 0.0, 1e5)
    p["id"] = pid or _id(E, "EP")
    E["panels"][p["id"]] = p
    return p


def device(E: dict, raw: dict, did: str = "") -> dict:
    old = _get(E, "devices", did) if did else {}
    if not did and len(E["devices"]) >= MAX_ITEMS:
        raise ElectricalError("A project holds at most %d devices." % MAX_ITEMS)
    kind = str(raw.get("kind") or old.get("kind") or "socket")
    if kind not in DEVICES:
        raise ElectricalError("A device is one of %s." % ", ".join(DEVICES))
    load, pf, phases, _z = DEVICES[kind]
    d = {"id": did or _id(E, "ED"), "kind": kind, "name": str(raw.get("name") or old.get("name") or kind.capitalize())[:60], "at": _spot(raw["at"]) if raw.get("at") is not None else old.get("at", [0.0, 0.0, 0.0]),
         "load": num(raw.get("load") if raw.get("load") is not None else old.get("load", load), "load", 0.0, 1e8), "pf": num(raw.get("pf") or old.get("pf") or pf, "power factor", 0.05, 1.0),
         "phases": int(raw.get("phases") or old.get("phases") or phases), "turn": num(raw.get("turn", old.get("turn", 0.0)) or 0.0, "rotation", -360, 360)}
    if d["phases"] not in (1, 3):
        raise ElectricalError("A device has one phase or three.")
    E["devices"][d["id"]] = d
    if "circuit" in raw:
        for c in E["circuits"].values():
            if d["id"] in c["devices"] and c["id"] != raw["circuit"]:
                c["devices"] = [x for x in c["devices"] if x != d["id"]]
        if raw["circuit"]:
            wire(E, str(raw["circuit"]), [d["id"]])
    return d


def wire(E: dict, cid: str, ids: list) -> dict:
    c = _get(E, "circuits", cid)
    for i in ids:
        d = _get(E, "devices", i)
        if d["phases"] == 3 and c["phases"] == 1:
            raise ElectricalError("%s needs a three phase circuit." % d["name"])
        for o in E["circuits"].values():
            if o is not c and i in o["devices"]:
                o["devices"] = [x for x in o["devices"] if x != i]
        if i not in c["devices"]:
            c["devices"].append(i)
    return c


def circuit(E: dict, raw: dict, cid: str = "") -> dict:
    old = _get(E, "circuits", cid) if cid else {}
    pid = str(raw.get("panel") or old.get("panel") or "")
    p = _get(E, "panels", pid)
    here = [c for c in E["circuits"].values() if c["panel"] == pid and c["id"] != cid]
    if len(here) >= p["spaces"]:
        raise ElectricalError("%s has no free way; it holds %d." % (p["name"], p["spaces"]))
    ids = [str(i) for i in raw.get("devices") or []]
    phases = int(raw.get("phases") or old.get("phases") or (3 if any(_get(E, "devices", i)["phases"] == 3 for i in ids) else 1))
    if phases not in (1, 3) or phases == 3 and p["phases"] == 1:
        raise ElectricalError("%s has %d phase; the circuit must fit it." % (p["name"], p["phases"]))
    names = {c["name"] for c in here}
    n = next(i for i in range(1, 10000) if str(i) not in names)
    name = str(raw.get("name") or old.get("name") or n)[:60]
    if name in names:
        raise ElectricalError("%s already has a circuit called %s." % (p["name"], name))
    ph = str(raw.get("phase") or old.get("phase") or "").upper()
    if phases == 1 and ph not in ("A", "B", "C"):
        loads = {k: 0.0 for k in "ABC"}
        for c in here:
            v = sum(E["devices"][i]["load"] for i in c["devices"] if i in E["devices"])
            for k in ("ABC" if c["phases"] == 3 else c["phase"]):
                loads[k] += v / (3.0 if c["phases"] == 3 else 1.0)
        ph = min("ABC", key=lambda k: (loads[k], k)) if p["phases"] == 3 else "A"
    c = {"id": cid or _id(E, "EC"), "name": name, "panel": pid, "phases": phases, "phase": "ABC" if phases == 3 else ph, "devices": list(old.get("devices") or []), "breaker": num(raw.get("breaker") or old.get("breaker") or 16.0, "breaker", 0.5, 1e4), "cable": _cable(raw.get("cable") or {}, old.get("cable") or {}),
         "use": str(raw.get("use") or old.get("use") or ("light" if ids and all(E["devices"][i]["kind"] in ("light", "switch") for i in ids) else "power"))}
    if c["use"] not in ("light", "power"):
        raise ElectricalError("A circuit is for light or for power.")
    if "length" in raw or old.get("length"):
        c["length"] = num(raw.get("length", old.get("length")) or 0.0, "length", 0.0, 1e5)
    E["circuits"][c["id"]] = c
    if raw.get("devices") is not None:
        c["devices"] = []
        wire(E, c["id"], ids)
    return c


def way(E: dict, raw: dict, wid: str = "") -> dict:
    old = _get(E, "ways", wid) if wid else {}
    kind = str(raw.get("kind") or old.get("kind") or "conduit")
    if kind not in WAYS:
        raise ElectricalError("A cable way is a conduit or a tray.")
    if raw.get("path") is not None or not wid:
        pts = raw.get("path")
        if not isinstance(pts, list) or len(pts) < 2:
            raise ElectricalError("A cable way follows two points or more.")
        path = [_spot(p) for p in pts[:500]]
        if any(math.dist(a, b) < 1.0 for a, b in zip(path, path[1:])):
            raise ElectricalError("Points are at least 1 mm apart.")
    else:
        path = old["path"]
    w = {"id": wid or _id(E, "EW"), "kind": kind, "name": str(raw.get("name") or old.get("name") or "")[:60], "path": path, "circuits": [str(c) for c in raw.get("circuits", old.get("circuits", []))]}
    for c in w["circuits"]:
        if c not in E["circuits"] and c not in E["panels"]:
            raise KeyError("No circuit %s." % c)
    if kind == "conduit":
        w["d"] = num(raw.get("d") or old.get("d") or 20.0, "diameter", 5.0, 500.0)
        w["inner"] = num(raw.get("inner") or (old.get("inner") if not raw.get("d") else None) or w["d"] * 0.85, "inside diameter", 3.0, 500.0)
    else:
        w["w"], w["h"] = num(raw.get("w") or old.get("w") or 200.0, "width", 20.0, 2000.0), num(raw.get("h") or old.get("h") or 60.0, "height", 10.0, 500.0)
    if old.get("laid") in w["circuits"]:
        w["laid"] = old["laid"]
    E["ways"][w["id"]] = w
    return w


def table(E: dict, raw: dict, tid: str = "") -> dict:
    old = _get(E, "tables", tid) if tid else {}
    rows = []
    for r in raw.get("rows") if raw.get("rows") is not None else old.get("rows", []):
        if not isinstance(r, (list, tuple)) or len(r) < 2:
            raise ElectricalError("A row is size mm², amperes with two loaded conductors, amperes with three, outside diameter mm.")
        s = num(r[0], "cable size", 0.5, 1000.0)
        rows.append([s, num(r[1], "current", 0.1, 1e4), num(r[2] if len(r) > 2 and r[2] not in (None, "") else r[1], "current", 0.1, 1e4), num(r[3], "outside diameter", 0.5, 300.0) if len(r) > 3 and r[3] not in (None, "") else None])
    if not rows:
        raise ElectricalError("Enter at least one row.")
    rows.sort(key=lambda r: r[0])
    t = {"id": tid or _id(E, "ET"), "name": _name(E, "tables", raw.get("name") or old.get("name"), tid), "rows": rows, "source": str(raw.get("source") or old.get("source") or "")[:200]}
    E["tables"][t["id"]] = t
    return t


def settings(E: dict, raw: dict) -> dict:
    for k, (_d, lo, hi) in SETTINGS.items():
        if raw.get(k) not in (None, ""):
            E["settings"][k] = num(raw[k], k.replace("_", " "), lo, hi)
    for k, v in (raw.get("demand") or {}).items():
        if k not in DEVICES:
            raise ElectricalError("Demand factors belong to %s." % ", ".join(DEVICES))
        E["demand"][k] = num(v, "demand factor", 0.0, 1.0)
    return {**E["settings"], "demand": E["demand"]}


def remove(E: dict, coll: str, ident: str) -> dict:
    if coll not in ("panels", "devices", "circuits", "ways", "tables"):
        raise KeyError("No such collection.")
    _get(E, coll, ident)
    if coll == "panels" and any(p["fed_by"] == ident for p in E["panels"].values()):
        raise ElectricalError("Another panel is fed from this one; feed that one from elsewhere first.")
    if coll == "panels" and any(c["panel"] == ident for c in E["circuits"].values()):
        raise ElectricalError("Remove the circuits of this panel first.")
    del E[coll][ident]
    for c in E["circuits"].values():
        c["devices"] = [d for d in c["devices"] if d != ident]
        if c["cable"].get("table") == ident:
            c["cable"]["table"] = ""
    for w in E["ways"].values():
        w["circuits"] = [c for c in w["circuits"] if c != ident]
    return {"removed": ident}


def move(E: dict, ids: list, by: list) -> dict:
    d = [num(v, "move", -1e7, 1e7) for v in [*by, 0.0, 0.0][:3]]
    for i in ids:
        x = E["panels"].get(i) or E["devices"].get(i)
        if x is not None:
            x["at"] = [a + b for a, b in zip(x["at"], d)]
        elif i in E["ways"]:
            E["ways"][i]["path"] = [[a + b for a, b in zip(p, d)] for p in E["ways"][i]["path"]]
        else:
            raise KeyError("No device, panel or cable way %s." % i)
    return {"moved": list(ids)}


def rows(E: dict, source: str) -> list:
    rep = calc.report(E)
    if source == "panel":
        return [{k: v for k, v in p.items() if isinstance(v, (str, int, float))} for p in rep["panels"]]
    return [{k: v for k, v in c.items() if isinstance(v, (str, int, float))} for c in rep["circuits"]]


def mesh(E: dict) -> dict:
    import manifold3d as mf

    from app.systems import bodies

    parts = []

    def block(x: dict, size, colour, cls):
        w, d, h = size
        m = mf.Manifold.cube([w, d, h]).translate([-w / 2.0, -d / 2.0, 0.0]).rotate([0.0, 0.0, x.get("turn") or 0.0]).translate(x["at"])
        parts.append((x["id"], cls, colour, m))

    for p in E["panels"].values():
        block(p, p["size"], COLOURS["panel"], "IfcElectricDistributionBoard")
    for d in E["devices"].values():
        block(d, SIZES[d["kind"]], COLOURS[d["kind"]], IFC_CLASS[d["kind"]])
    for w in E["ways"].values():
        fr = bodies.frames(w["path"])
        if w["kind"] == "conduit":
            body, fits = bodies.run_parts({"systems": {"": {}}}, {"id": w["id"], "kind": "pipe", "d": w["d"], "system": "", "path": w["path"]}, {})
            m = mf.Manifold.batch_boolean([body, *fits.values()], mf.OpType.Add)
        else:
            a, h, t = w["w"] / 2.0, w["h"], 2.0
            ring = [(-a, 0), (a, 0), (a, h), (a - t, h), (a - t, t), (-a + t, t), (-a + t, h), (-a, h)]
            cs = mf.CrossSection([ring], mf.FillRule.NonZero)
            m = mf.Manifold()
            for (p, q), (d, x, y) in zip(zip(w["path"], w["path"][1:]), fr):
                p, q = np.asarray(p, float), np.asarray(q, float)
                flip = -1.0 if abs(d[2]) < 0.99 and y[2] < 0 else 1.0
                m = m + mf.Manifold.extrude(cs, float(np.linalg.norm(q - p))).transform(np.column_stack([x * flip, y * flip, d, p]))
        parts.append((w["id"], "IfcCableCarrierSegment", COLOURS[w["kind"]], m))
    out = {k: [] for k in ("verts", "tris", "tstart", "colours", "ids", "guids", "classes")}
    nv = nt = 0
    for ident, cls, colour, m in parts:
        g = m.to_mesh()
        v, t = np.asarray(g.vert_properties, float)[:, :3], np.asarray(g.tri_verts, np.int64)
        if not len(t):
            continue
        out["verts"].append(v)
        out["tris"].append(t + nv)
        out["tstart"].append(nt)
        out["colours"].append([*colour, 1.0])
        out["ids"].append(len(out["ids"]) + 1)
        out["guids"].append(ident)
        out["classes"].append(cls)
        nv += len(v)
        nt += len(t)
    if not nt:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64), "guids": np.array([]), "classes": np.array([])}
    return {"verts": np.concatenate(out["verts"]), "tris": np.concatenate(out["tris"]).astype(np.uint32), "tstart": np.asarray(out["tstart"], np.int64), "colours": np.asarray(out["colours"], np.float32), "ids": np.asarray(out["ids"], np.int64), "guids": np.asarray(out["guids"]), "classes": np.asarray(out["classes"])}
