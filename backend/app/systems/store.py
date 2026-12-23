import copy
import math

import numpy as np

from app.systems import sizing

SCHEMA = 1
HEADER = "SYSTEMS"
TYPES = {"supply": (0.30, 0.55, 0.85), "return": (0.55, 0.40, 0.80), "exhaust": (0.65, 0.60, 0.40), "heating": (0.85, 0.30, 0.25), "chilled": (0.25, 0.65, 0.80),
         "domestic": (0.30, 0.70, 0.45), "drainage": (0.45, 0.40, 0.35), "sprinkler": (0.85, 0.20, 0.30)}
EQUIPMENT = ("air handler", "fan", "pump", "boiler", "chiller", "terminal", "tank", "radiator", "fixture", "sprinkler", "outlet", "valve", "damper")
IFC_CLASS = {"air handler": "IfcUnitaryEquipment", "fan": "IfcFan", "pump": "IfcPump", "boiler": "IfcBoiler", "chiller": "IfcChiller", "terminal": "IfcAirTerminal", "tank": "IfcTank",
             "radiator": "IfcSpaceHeater", "fixture": "IfcSanitaryTerminal", "sprinkler": "IfcFireSuppressionTerminal", "outlet": "IfcDistributionChamberElement", "valve": "IfcValve", "damper": "IfcDamper"}
SIZES = {"air handler": (2000, 1000, 1200), "chiller": (2000, 1000, 1200), "boiler": (2000, 1000, 1200), "radiator": (1000, 100, 600), "fixture": (500, 450, 200), "sprinkler": (60, 60, 60), "outlet": (600, 600, 600), "valve": (120, 120, 120), "damper": (300, 300, 300)}
FIXTURE_SIZES = {"washbasin": (550, 450, 200), "shower": (900, 900, 150), "bath": (1700, 750, 550), "sink": (800, 500, 200), "dishwasher": (600, 600, 850), "washing machine": (600, 600, 850), "washing machine 12 kg": (700, 800, 1000), "wc": (370, 650, 400), "wc 9 l": (370, 650, 400),"floor drain": (150, 150, 80)}
MATERIALS = {"mineral wool": 0.035, "phenolic foam": 0.021, "nitrile rubber": 0.036, "polyurethane": 0.025}
MAX_ITEMS = 20000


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
    return edit_system(Y, sid, {k: v for k, v in raw.items() if k in SETTINGS})


SETTINGS = {"temperature": (-80.0, 400.0), "around": (-60.0, 80.0), "fill": (0.1, 1.0), "slope": (0.1, 100.0)}


def number(v, name: str, lo: float, hi: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise SystemsError("%s is a number." % name.capitalize())
    if not math.isfinite(x) or not lo <= x <= hi:
        raise SystemsError("%s lies between %g and %g." % (name.capitalize(), lo, hi))
    return x


def edit_system(Y: dict, sid: str, raw: dict) -> dict:
    from app.systems import losses

    s = Y["systems"].get(sid)
    if s is None:
        raise KeyError("No system %s." % sid)
    if raw.get("name"):
        name = str(raw["name"]).strip()[:60]
        if any(o["name"] == name for o in Y["systems"].values() if o is not s):
            raise SystemsError("There is already a system called %s." % name)
        s["name"] = name
    for k, (lo, hi) in SETTINGS.items():
        if k in raw:
            if raw[k] in (None, ""):
                s.pop(k, None)
            else:
                s[k] = number(raw[k], k, lo, hi)
    if "use" in raw:
        if raw["use"] not in losses.USE:
            raise SystemsError("The use is one of %s." % ", ".join(losses.USE))
        s["use"] = raw["use"]
    if "bends" in raw:
        s["bends"] = "long" if raw["bends"] == "long" else "short"
    for f, v in (raw.get("k") or {}).items():
        own = s.setdefault("k", {})
        if v in (None, ""):
            own.pop(str(f), None)
        else:
            own[str(f)[:120]] = number(v, "loss coefficient", 0.0, 1000.0)
    return s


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
    if len(Y["runs"]) >= MAX_ITEMS:
        raise SystemsError("A project holds at most %d runs." % MAX_ITEMS)
    r = shaped({"kind": kind, "system": sys_id, "path": _pts(raw.get("path")), "flow": number(raw.get("flow") or 0.0, "flow", 0.0, 1e6)}, raw)
    r = {"id": _id(Y, "DU" if kind == "duct" else "PI"), **r}
    Y["runs"][r["id"]] = r
    return r


def shaped(r: dict, raw: dict) -> dict:
    if r["kind"] == "duct":
        r["shape"] = str(raw.get("shape") or r.get("shape") or "round")
        if r["shape"] not in ("round", "rect"):
            raise SystemsError("A duct is round or rect.")
        for k, dflt in (("d", 315.0), ("w", 400.0), ("h", 250.0)):
            r[k] = number(raw.get(k) or r.get(k) or dflt, {"d": "diameter", "w": "width", "h": "height"}[k], 10.0, 10000.0)
    else:
        r["dn"] = int(raw.get("dn") or r.get("dn") or 25)
        r["d"] = dict(sizing.DN).get(r["dn"], number(raw.get("d") or 27.2, "diameter", 5.0, 5000.0)) + 6.0
    if "insulation" in raw:
        ins = raw["insulation"] or {}
        t = number(ins.get("thickness") or 0.0, "insulation thickness", 0.0, 500.0)
        r.pop("insulation", None)
        if t > 0:
            m = str(ins.get("material") or "mineral wool")[:60]
            r["insulation"] = {"thickness": t, "material": m, "k": number(ins.get("k") or MATERIALS.get(m, 0.035), "conductivity", 0.001, 10.0)}
    if raw.get("joined"):
        r["joined"] = True
    return r


def edit_run(Y: dict, rid: str, raw: dict) -> dict:
    r = Y["runs"].get(rid)
    if r is None:
        raise KeyError("No run %s." % rid)
    if raw.get("path") is not None:
        r["path"] = _pts(raw["path"])
    if raw.get("system"):
        if raw["system"] not in Y["systems"]:
            raise SystemsError("No system %s." % raw["system"])
        r["system"] = raw["system"]
    if raw.get("flow") is not None:
        r["flow"] = number(raw["flow"], "flow", 0.0, 1e6)
    if any(k in raw for k in ("shape", "d", "w", "h", "dn")):
        r.pop("sized", None)
    return shaped(r, raw)


def move(Y: dict, ids: list, by: list) -> dict:
    d = [number(v, "move", -1e7, 1e7) for v in [*by, 0.0, 0.0][:3]]
    held, moved = [], []
    for i in ids:
        if i in Y["equipment"]:
            e = Y["equipment"][i]
            held.append((copy.deepcopy(e), e))
        elif i in Y["runs"]:
            r = Y["runs"][i]
            r["path"] = [[c + s for c, s in zip(p, d)] for p in r["path"]]
            moved.append(i)
        else:
            raise KeyError("No run or equipment %s." % i)
    from app.systems import network

    for was, e in held:
        for r in Y["runs"].values():
            if r["id"] in ids:
                continue
            for end in (0, -1):
                if network._holds(was, r["path"][end]) and (r["system"] == e["system"] or e["kind"] in ("air handler", "tank")):
                    _drag(r, end, d)
        e["at"] = [c + s for c, s in zip(e["at"], d)]
        moved.append(e["id"])
    return {"moved": moved}


def nearest_run(Y: dict, sys_id: str, p: list) -> tuple | None:
    best = None
    for r in Y["runs"].values():
        if r["system"] != sys_id:
            continue
        for a, b in zip(r["path"], r["path"][1:]):
            n = sum((b[i] - a[i]) ** 2 for i in range(3))
            t = max(0.0, min(1.0, sum((p[i] - a[i]) * (b[i] - a[i]) for i in range(3)) / n))
            q = [a[i] + (b[i] - a[i]) * t for i in range(3)]
            d = math.dist(p, q)
            if best is None or d < best[0]:
                best = (d, q, r["id"])
    return best


def meet(Y: dict, sys_id: str, path: list, reach: float = 200.0) -> list:
    from app.systems import network

    path = [[number(c, "position", -1e9, 1e9) for c in [*p, 0.0, 0.0][:3]] for p in path]
    for end in (0, -1):
        p = path[end]
        best = None
        for e in Y["equipment"].values():
            if e["system"] != sys_id and e["kind"] not in ("air handler", "tank"):
                continue
            d = max(abs(p[0] - e["at"][0]) - e["size"][0] / 2.0, abs(p[1] - e["at"][1]) - e["size"][1] / 2.0, 0.0)
            if d <= reach and (best is None or d < best[0]):
                z = min(max(p[2], e["at"][2]), e["at"][2] + e["size"][2])
                best = (d, [e["at"][0], e["at"][1], z], True)
        for r in Y["runs"].values():
            if r["system"] != sys_id or best is not None and best[2]:
                continue
            half = (max(r["w"], r["h"]) if r["kind"] == "duct" and r["shape"] == "rect" else r["d"]) / 2.0
            for a, b in zip(r["path"], r["path"][1:]):
                flat = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2
                t = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / flat)) if flat > 1.0 else (0.0 if abs(a[2] - p[2]) < abs(b[2] - p[2]) else 1.0)
                q = [a[i] + (b[i] - a[i]) * t for i in range(3)]
                d = math.dist(q[:2], p[:2])
                if d <= max(half, reach) and (best is None or d < best[0]):
                    best = (d, q, False)
        if best is None:
            continue
        q = best[1]
        if len(path) == 2 or math.dist(path[1 if end == 0 else -2][:2], q[:2]) < 1.0:
            line = path[-1 if end == 0 else 0]
            if len(path) == 2 and min(abs(q[0] - line[0]), abs(q[1] - line[1])) > 1.0 and math.dist(p[:2], q[:2]) > 1.0:
                corner = [q[0], line[1], p[2]] if abs(p[1] - line[1]) < abs(p[0] - line[0]) else [line[0], q[1], p[2]]
                path = [path[0], corner, path[1]] if end == 0 else [path[0], corner, path[1]]
        else:
            near = path[1 if end == 0 else -2]
            i = 0 if abs(near[0] - p[0]) < abs(near[1] - p[1]) else 1
            if abs(near[i] - p[i]) < 1.0:
                near[i] = q[i]
        level = [q[0], q[1], p[2]]
        path[end] = level
        if abs(q[2] - p[2]) > 1.0:
            if end == 0:
                path.insert(0, q)
            else:
                path.append(q)
    out = [path[0]]
    for p in path[1:]:
        if math.dist(p, out[-1]) >= 1.0:
            out.append(p)
    if len(out) < 2:
        raise SystemsError("The run is too short.")
    return out


def _drag(r: dict, end: int, d: list) -> None:
    p = r["path"]
    a = p[end]
    b = p[1 if end == 0 else -2]
    along = max(range(3), key=lambda i: abs(a[i] - b[i]))
    new = [c + s for c, s in zip(a, d)]
    side = [i for i in range(3) if i != along and abs(d[i]) > 1e-9]
    if not side:
        p[end] = new
        return
    if len(p) > 2:
        c = p[2 if end == 0 else -3]
        if all(abs(b[i] - c[i]) < 1e-6 for i in range(3) if i != max(range(3), key=lambda i: abs(b[i] - c[i]))) and max(range(3), key=lambda i: abs(b[i] - c[i])) in side and len(side) == 1:
            for i in side:
                b[i] += d[i]
            p[end] = new
            return
    mid = list(a)
    mid[along] = (a[along] + b[along]) / 2.0
    far = list(new)
    far[along] = mid[along]
    p[end] = new
    at = 1 if end == 0 else len(p) - 1
    p[at:at] = [far, mid] if end == 0 else [mid, far]


def split(Y: dict, sys_id: str) -> int:
    from app.systems import network

    net = network.Net(Y, sys_id)
    joints: dict = {}
    for n, nd in enumerate(net.nodes):
        if len(nd["legs"]) > 2:
            for r in {net.edges[k]["run"] for k in nd["legs"]}:
                joints.setdefault(r, []).append(nd["p"])
    made = 0
    for rid, points in joints.items():
        r = Y["runs"][rid]
        path, pieces, cur = r["path"], [], [r["path"][0]]
        for a, b in zip(path, path[1:]):
            on = sorted((t, p) for t, off, p in ((*network._on(a, b, p), p) for p in points) if off <= network.TOL and network.TOL < t * math.dist(a, b))
            for t, p in on:
                if math.dist(p, path[-1]) <= network.TOL:
                    continue
                q = [a[i] + (b[i] - a[i]) * min(t, 1.0) for i in range(3)]
                if math.dist(q, cur[-1]) >= 1.0:
                    cur.append(q)
                if len(cur) > 1:
                    pieces.append(cur)
                cur = [q]
            if math.dist(cur[-1], b) >= 1.0:
                cur.append(b)
        if len(cur) > 1:
            pieces.append(cur)
        if len(pieces) < 2:
            continue
        r["path"] = pieces[0]
        for p in pieces[1:]:
            n = {**copy.deepcopy(r), "id": _id(Y, "DU" if r["kind"] == "duct" else "PI"), "path": p}
            Y["runs"][n["id"]] = n
            made += 1
    return made


def size_all(Y: dict, sys_id: str, rate: float = 1.0, aspect: float = 2.0, vmax: float = 1.5, cut: bool = True) -> dict:
    from app.systems import losses, network

    if sys_id not in Y["systems"]:
        raise KeyError("No system %s." % sys_id)
    made = split(Y, sys_id) if cut else 0
    s = Y["systems"][sys_id]
    out = []
    for rid, f in network.flows(Y, sys_id).items():
        r = Y["runs"][rid]
        if f["flow"] <= 0:
            continue
        r["flow"] = f["flow"]
        if s["type"] == "drainage":
            got = losses.drain(f["flow"], float(s.get("slope") or 1.0) / 100.0, float(s.get("fill") or 0.5), f["least"])
            r["dn"], r["d"], r["sized"] = got["dn"], got["inner_mm"] + 6.0, got
            out.append({"id": rid, **got})
        else:
            out.append(size(Y, rid, rate, aspect, vmax))
    if not out:
        raise SystemsError("No flow reaches these runs yet: connect terminals with a flow to a source.")
    return {"sized": out, "split": made}


def fall(Y: dict, sys_id: str, slope: float) -> dict:
    from app.systems import network

    if Y["systems"][sys_id]["type"] != "drainage":
        raise SystemsError("Only drainage is laid to a fall.")
    slope = number(slope, "fall", 0.1, 100.0)
    net = network.Net(Y, sys_id)
    src = net.sources()
    if not src:
        raise SystemsError("Place an outlet at the lowest end first.")
    z = {s: net.nodes[s]["p"][2] for s in src}
    near: dict = {}
    for k, e in enumerate(net.edges):
        a, b = net.merge[e["a"]], net.merge[e["b"]]
        near.setdefault(a, []).append((b, e, True))
        near.setdefault(b, []).append((a, e, False))
    todo = list(src)
    while todo:
        n = todo.pop(0)
        for m, e, ahead in near.get(n, ()):
            if m in z:
                continue
            p, q = net.nodes[e["a"]]["p"], net.nodes[e["b"]]["p"]
            flat = math.dist(p[:2], q[:2])
            rise = (q[2] - p[2]) * (1.0 if ahead else -1.0)
            z[m] = z[n] + (flat * slope / 100.0 if flat > abs(rise) else max(rise, 0.0))
            todo.append(m)
    for n in list(z):
        for i in range(len(net.nodes)):
            if net.merge[i] == n and i != n:
                z[i] = z[n]
    moved = 0
    shifted: dict = {}
    for r in net.runs:
        for p in r["path"]:
            i = next((i for i in z if math.dist(net.nodes[i]["p"], p) <= network.TOL), None)
            if i is not None and abs(p[2] - z[i]) > 1e-6:
                shifted[i] = z[i] - p[2]
                p[2] = round(z[i], 3)
                moved += 1
    Y["systems"][sys_id]["slope"] = slope
    high = {}
    for g, ids in net.by_gear.items():
        if any(i in shifted for i in ids) and Y["equipment"][g]["kind"] != "outlet":
            e = Y["equipment"][g]
            top = max(z[i] for i in ids)
            if top > e["at"][2] + e["size"][2] + 60.0 or top < e["at"][2] - 60.0:
                high[g] = round(top - e["at"][2], 1)
    return {"moved": moved, "slope_percent": slope, "check": high}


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
    if len(Y["equipment"]) >= MAX_ITEMS:
        raise SystemsError("A project holds at most %d pieces of equipment." % MAX_ITEMS)
    fixture = str(raw.get("fixture") or ("washbasin" if kind == "fixture" else ""))
    sz = raw.get("size") or (FIXTURE_SIZES.get(fixture) if kind == "fixture" else None) or SIZES.get(kind) or (600, 600, 300)
    e = {"kind": kind, "system": sys_id, "name": str(raw.get("name") or (fixture if kind == "fixture" else kind).capitalize())[:60], "at": [number(c, "position", -1e9, 1e9) for c in [*at, 0.0, 0.0][:3]],
         "size": [number(c, "size", 1.0, 1e5) for c in list(sz)[:3]], "flow": number(raw.get("flow") or 0.0, "flow", 0.0, 1e6)}
    _more(e, {**raw, **({"fixture": fixture} if fixture else {})})
    e = {"id": _id(Y, "EQ"), **e}
    Y["equipment"][e["id"]] = e
    return e


def _more(e: dict, raw: dict) -> None:
    from app.systems import losses

    if raw.get("fixture"):
        if raw["fixture"] not in losses.FIXTURES:
            raise SystemsError("A fixture is one of %s." % ", ".join(losses.FIXTURES))
        e["fixture"] = raw["fixture"]
    for k, name, hi in (("drop", "pressure drop", 1e7), ("k", "loss coefficient", 1000.0), ("units", "discharge units", 1000.0), ("turn", "rotation", 360.0)):
        if k in raw:
            if raw[k] in (None, ""):
                e.pop(k, None)
            else:
                e[k] = number(raw[k], name, -360.0 if k == "turn" else 0.0, hi)


def edit_equipment(Y: dict, eid: str, raw: dict) -> dict:
    e = Y["equipment"].get(eid)
    if e is None:
        raise KeyError("No equipment %s." % eid)
    if raw.get("at") is not None:
        move(Y, [eid], [number(b, "position", -1e9, 1e9) - a for a, b in zip(e["at"], [*raw["at"], e["at"][2]][:3])])
    if raw.get("size") is not None:
        e["size"] = [number(c, "size", 1.0, 1e5) for c in raw["size"][:3]]
    if raw.get("name"):
        e["name"] = str(raw["name"])[:60]
    if raw.get("flow") is not None:
        e["flow"] = number(raw["flow"], "flow", 0.0, 1e6)
    _more(e, raw)
    return e


def length(r: dict) -> float:
    return sum(math.dist(a, b) for a, b in zip(r["path"], r["path"][1:]))


def browser(Y: dict) -> list:
    out = []
    for s in Y["systems"].values():
        runs = [r for r in Y["runs"].values() if r["system"] == s["id"]]
        eq = [e for e in Y["equipment"].values() if e["system"] == s["id"]]
        dp = sum(length(r) / 1000.0 * r["sized"].get("pa_per_m", 0.0) for r in runs if r.get("sized"))
        out.append({**s, "runs": [{"id": r["id"], "kind": r["kind"], "length_m": round(length(r) / 1000.0, 2), "flow": r["flow"],
                                   "size": ("%g mm" % r["d"] if r["kind"] == "duct" and r["shape"] == "round" else "%gx%g mm" % (r["w"], r["h"]) if r["kind"] == "duct" else "DN%d" % r["dn"])} for r in runs],
                    "equipment": [{"id": e["id"], "kind": e["kind"], "name": e["name"]} for e in eq], "length_m": round(sum(length(r) for r in runs) / 1000.0, 2),
                    "flow_max": max([r["flow"] for r in runs] + [0.0]), "friction_pa": round(dp, 1)})
    return out


def mesh(Y: dict) -> dict:
    from app.systems import bodies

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

    for ident, sid, cls, body in bodies.solids(Y):
        c = TYPES[Y["systems"][sid]["type"]]
        add(body, tuple(min(1.0, x * 0.9) for x in c) if cls.endswith("Fitting") else c, ident, cls)
    for e in Y["equipment"].values():
        add(bodies.gear(e), tuple(min(1.0, c * 0.8) for c in TYPES[Y["systems"][e["system"]]["type"]]), e["id"], IFC_CLASS[e["kind"]])
    if not verts:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64), "guids": np.array([]), "classes": np.array([])}
    return {"verts": np.concatenate(verts), "tris": np.concatenate(tris).astype(np.uint32), "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32),
            "ids": np.asarray(ids, np.int64), "guids": np.asarray(guids), "classes": np.asarray(classes)}
