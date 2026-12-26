import copy
import math

from app.building import edges, forms, identity, types
from app.building import model as M
from app.building.walls import nearest
from app.doc import ids

ARC_STEPS = 48


def _gid(h: dict) -> str:
    return ids.free("G", {g["id"] for g in h["grids"]}, ids.base_of(h))


def _name(h: dict, name) -> str:
    n = str(name or "")[:8] or str(len(h["grids"]) + 1)
    if any(g["name"] == n for g in h["grids"]):
        raise M.BuildingError("A grid line is already named %s." % n)
    return n


def add_line(h: dict, name, a, b) -> dict:
    p0, p1 = M.pt(a, "start"), M.pt(b, "end")
    if math.dist(p0, p1) < 1.0:
        raise M.BuildingError("A grid line needs two different points.")
    g = {"id": _gid(h), "name": _name(h, name), "axis": "free", "kind": "line", "p0": p0, "p1": p1}
    h["grids"].append(g)
    return g


def add_arc(h: dict, name, center, radius, a0=0.0, a1=90.0) -> dict:
    g = {"id": _gid(h), "name": _name(h, name), "axis": "free", "kind": "arc", "center": M.pt(center, "center"), "radius": M.num(radius, "radius", 1.0, 1e7),
         "a0": M.num(a0, "start angle", -720, 720), "a1": M.num(a1, "end angle", -720, 720)}
    if abs(g["a1"] - g["a0"]) < 0.01:
        raise M.BuildingError("An arc grid needs a start and an end angle that differ.")
    h["grids"].append(g)
    return g


def add_ray(h: dict, name, center, angle, r0=0.0, r1=20000.0) -> dict:
    g = {"id": _gid(h), "name": _name(h, name), "axis": "free", "kind": "ray", "center": M.pt(center, "center"), "angle": M.num(angle, "angle", -720, 720),
         "r0": M.num(r0, "inner radius", 0.0, 1e7), "r1": M.num(r1, "outer radius", 1.0, 1e7)}
    if g["r1"] <= g["r0"]:
        raise M.BuildingError("A radial grid line's outer radius is larger than its inner one.")
    p = geom(g)
    g["p0"], g["p1"] = p[0], p[-1]
    h["grids"].append(g)
    return g


def geom(g: dict) -> list:
    k = g.get("kind") or "axis"
    if k == "axis":
        if g["axis"] == "x":
            return [[g["offset"], g["start"]], [g["offset"], g["end"]]]
        return [[g["start"], g["offset"]], [g["end"], g["offset"]]]
    if k == "line":
        return [list(g["p0"]), list(g["p1"])]
    if k == "ray":
        a = math.radians(g["angle"])
        c = g["center"]
        return [[c[0] + g["r0"] * math.cos(a), c[1] + g["r0"] * math.sin(a)], [c[0] + g["r1"] * math.cos(a), c[1] + g["r1"] * math.sin(a)]]
    c, r = g["center"], g["radius"]
    n = max(2, int(ARC_STEPS * abs(g["a1"] - g["a0"]) / 360.0) + 1)
    return [[c[0] + r * math.cos(math.radians(g["a0"] + (g["a1"] - g["a0"]) * i / (n - 1))), c[1] + r * math.sin(math.radians(g["a0"] + (g["a1"] - g["a0"]) * i / (n - 1)))] for i in range(n)]


def _line_of(g: dict):
    p = geom(g)
    return p[0], p[-1]


def _seg_hits(p, q, r, s) -> list:
    d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0])
    if abs(d) < 1e-12:
        return []
    t = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d
    return [[p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])]]


def _line_circle(p, q, c, r) -> list:
    dx, dy = q[0] - p[0], q[1] - p[1]
    fx, fy = p[0] - c[0], p[1] - c[1]
    a = dx * dx + dy * dy
    b = 2 * (fx * dx + fy * dy)
    cc = fx * fx + fy * fy - r * r
    disc = b * b - 4 * a * cc
    if a < 1e-12 or disc < 0:
        return []
    out = []
    for sgn in (-1, 1):
        t = (-b + sgn * math.sqrt(disc)) / (2 * a)
        out.append([p[0] + t * dx, p[1] + t * dy])
    return out


def _on_arc(g: dict, pt) -> bool:
    ang = math.degrees(math.atan2(pt[1] - g["center"][1], pt[0] - g["center"][0]))
    lo, hi = sorted((g["a0"], g["a1"]))
    return any(lo - 1e-6 <= ang + k * 360 <= hi + 1e-6 for k in (-2, -1, 0, 1, 2))


def intersect(h: dict, a: str, b: str, near=None) -> list:
    ga = next((g for g in h["grids"] if g["name"] == a), None)
    gb = next((g for g in h["grids"] if g["name"] == b), None)
    if not ga or not gb or ga is gb:
        raise M.BuildingError("Name two different grid lines.")
    arcs = [g for g in (ga, gb) if g.get("kind") == "arc"]
    if len(arcs) == 2:
        raise M.BuildingError("Two arc grids are not intersected; pick an arc and a straight grid line.")
    if arcs:
        straight = gb if arcs[0] is ga else ga
        p, q = _line_of(straight)
        hits = [x for x in _line_circle(p, q, arcs[0]["center"], arcs[0]["radius"]) if _on_arc(arcs[0], x)]
    else:
        p, q = _line_of(ga)
        r, s = _line_of(gb)
        hits = _seg_hits(p, q, r, s)
    if not hits:
        raise M.BuildingError("Grid lines %s and %s do not meet." % (a, b))
    ref = near or hits[0]
    best = min(hits, key=lambda x: math.dist(x, ref))
    return [round(best[0], 6), round(best[1], 6)]


def _frame(g: dict):
    p, q = _line_of(g)
    L = math.dist(p, q) or 1.0
    u = [(q[0] - p[0]) / L, (q[1] - p[1]) / L]
    return p, u, [-u[1], u[0]]


def _local(g: dict, pt) -> tuple:
    if g.get("kind") == "arc":
        c = g["center"]
        return ("arc", math.atan2(pt[1] - c[1], pt[0] - c[0]), math.dist(pt, c) - g["radius"])
    o, u, n = _frame(g)
    d = [pt[0] - o[0], pt[1] - o[1]]
    return ("line", d[0] * u[0] + d[1] * u[1], d[0] * n[0] + d[1] * n[1])


def _world(g: dict, loc: tuple) -> list:
    if loc[0] == "arc":
        c, r = g["center"], g["radius"] + loc[2]
        return [c[0] + r * math.cos(loc[1]), c[1] + r * math.sin(loc[1])]
    o, u, n = _frame(g)
    return [o[0] + loc[1] * u[0] + loc[2] * n[0], o[1] + loc[1] * u[1] + loc[2] * n[1]]


POINT_KEYS = {"column": ("at",), "object": ("at",), "wall": ("start", "end"), "beam": ("start", "end"), "curtain": ("start", "end"), "stair": ("start",), "ramp": ("start",)}


def bind(h: dict, eid: str, grids: list) -> dict:
    e = M.get(h, eid)
    keys = POINT_KEYS.get(e["kind"])
    if not keys:
        raise M.BuildingError("Only columns, objects, walls, beams, curtain walls, stairs and ramps follow grid lines.")
    names = [str(n) for n in grids if str(n)]
    if not names or len(names) > 2:
        raise M.BuildingError("Name one or two grid lines.")
    gs = []
    for n in names:
        g = next((x for x in h["grids"] if x["name"] == n), None)
        if g is None:
            raise M.BuildingError("No grid line %s." % n)
        gs.append(g)
    e["grid"] = {"names": names, "points": {k: _local(gs[0], e[k]) for k in keys}}
    if len(gs) == 2 and keys == ("at",):
        e["grid"]["cross"] = True
    return e


def move_grid(h: dict, gid: str, values: dict) -> dict:
    g = next((x for x in h["grids"] if x["id"] == gid or x["name"] == gid), None)
    if g is None:
        raise M.BuildingError("No grid line %s." % gid)
    bound = [e for e in h["elements"].values() if g["name"] in ((e.get("grid") or {}).get("names") or [])]
    before = {e["id"]: {k: list(e[k]) for k in POINT_KEYS[e["kind"]]} for e in bound}
    kind = g.get("kind") or "axis"
    if kind == "axis":
        for k in ("offset", "start", "end"):
            if k in values:
                g[k] = M.num(values[k], k)
    elif kind == "line":
        for k in ("p0", "p1"):
            if k in values:
                g[k] = M.pt(values[k], k)
    elif kind == "ray":
        for k in ("angle", "r0", "r1"):
            if k in values:
                g[k] = M.num(values[k], k)
        if "center" in values:
            g["center"] = M.pt(values["center"], "center")
        p = geom(g)
        g["p0"], g["p1"] = p[0], p[-1]
    else:
        for k in ("radius", "a0", "a1"):
            if k in values:
                g[k] = M.num(values[k], k)
        if "center" in values:
            g["center"] = M.pt(values["center"], "center")
    moved = []
    for e in bound:
        b = e["grid"]
        if b.get("cross"):
            new = {"at": intersect(h, b["names"][0], b["names"][1], e["at"])}
        elif b["names"][0] == g["name"]:
            new = {k: [round(c, 6) for c in _world(g, tuple(loc))] for k, loc in b["points"].items()}
        else:
            continue
        if before[e["id"]] != {**before[e["id"]], **new}:
            M.edit(h, e["id"], new)
            moved.append(e["id"])
    return {"grid": g, "moved": moved}


def insert_storey(h: dict, ref: str, where: str = "above", height=3000.0, name: str = "") -> dict:
    s = M.storey(h, ref)
    hgt = M.num(height, "height", 1.0, 1e5)
    if where not in ("above", "below"):
        raise M.BuildingError("A storey goes above or below another.")
    elev = s["elevation"] + s["height"] if where == "above" else s["elevation"]
    for o in h["storeys"]:
        if o["elevation"] >= elev - 1e-6:
            o["elevation"] += hgt
    new = M.add_storey(h, name, elev, hgt)
    return new


def _family(h: dict, ids: list) -> list:
    """The picked elements with all they carry, each one after what it stands on."""
    want = dict.fromkeys(M.get(h, str(i))["id"] for i in ids)
    grown = True
    while grown:
        more = [e["id"] for e in h["elements"].values() if e["id"] not in want and (e.get("host") in want or (e["kind"] == "connection" and all(m in want for m in e["members"])))]
        want.update(dict.fromkeys(more))
        grown = bool(more)
    out, done = [], set()
    left = [h["elements"][i] for i in want]
    while left:
        ready = [e for e in left if not any(i in want and i not in done for i in _leans(e))] or left
        out += ready
        done |= {e["id"] for e in ready}
        left = [e for e in left if e["id"] not in done]
    return out


def _leans(e: dict) -> list:
    return [i for i in [e.get("host"), e.get("room"), *(e.get("members") or []), *(e.get("attach") or {}).values(), *(r["w"] for r in e.get("bound") or [] if r)] if i]


def _twin(e: dict) -> str:
    return repr(sorted((k, v) for k, v in e.items() if k not in ("id", "guid", "name", "number", "history", "seq", "grid", "bar_marks", "mark", "wrapped", *([] if e.get("host") else ["host"]))))


def copy_to_storeys(h: dict, ids: list, targets: list, source: str = "") -> dict:
    """Copies elements, or all of one storey, to other storeys with their doors, windows, openings, bars and connections."""
    if source:
        sid = M.storey(h, source)["id"]
        ids = [e["id"] for e in h["elements"].values() if e["storey"] == sid]
        if not ids:
            raise M.BuildingError("Nothing stands on %s." % M.storey(h, sid)["name"])
    if not ids:
        raise M.BuildingError("Pick elements to copy.")
    dests = [M.storey(h, str(t))["id"] for t in dict.fromkeys(targets)]
    if not dests:
        raise M.BuildingError("Choose the storeys to copy to.")
    family = _family(h, ids)
    order = [s["id"] for s in h["storeys"]]
    made, there = [], 0
    per = {}
    for dest in dests:
        mapping: dict = {}
        known = {_twin(e): e["id"] for e in h["elements"].values() if e["storey"] == dest}
        first = len(made)
        for e in family:
            raw = identity.fresh(copy.deepcopy(e))
            for k in ("id", "guid", "grid", "seq", "history", "wrapped"):
                raw.pop(k, None)
            if raw.get("name") == "%s %s" % (e["kind"].capitalize(), e["id"]):
                raw["name"] = ""
            shift = order.index(dest) - order.index(e["storey"])
            up = M.storey(h, dest)["elevation"] - M.storey(h, e["storey"])["elevation"]
            raw["storey"] = dest
            if raw.get("top"):
                ti = order.index(raw["top"]["storey"]) + shift
                if 0 <= ti < len(order):
                    raw["top"]["storey"] = order[ti]
                elif e["kind"] == "opening" or "height" in raw:
                    raw["height"] = M.top_z(h, e, 0.0) - M.base_z(h, e)
                    del raw["top"]
                else:
                    raise M.BuildingError("%s reaches a storey that does not exist above %s." % (e["id"], M.storey(h, dest)["name"]))
            if e.get("host") in mapping:
                raw["host"] = mapping[e["host"]]
            if e.get("room"):
                raw["room"] = mapping.get(e["room"])
            if e.get("host") in mapping:
                pass
            elif e.get("host") and e["host"] in h["elements"]:
                continue
            if e.get("members"):
                raw["members"] = [mapping.get(m, "") for m in e["members"]]
            if e.get("attach"):
                raw["attach"] = {k: mapping[i] for k, i in e["attach"].items() if i in mapping}
            if e.get("bound"):
                raw["bound"] = [{**r, "w": mapping[r["w"]]} if r and r["w"] in mapping else None for r in e["bound"]]
            if e.get("bars"):
                raw["bars"] = [[[p[0], p[1], p[2] + up] for p in b] for b in e["bars"]]
            if e.get("mesh"):
                raw["mesh"] = forms.moved(e["mesh"], 0.0, 0.0, up)
            if (e.get("fab") or {}).get("set"):
                raw["fab"] = {**e["fab"], "set": "-".join(mapping.get(w, w) for w in str(e["fab"]["set"]).split("-"))}
            if (e.get("fab") or {}).get("assembly"):
                raw["fab"] = {**e["fab"], "assembly": "%s-%s" % (e["fab"]["assembly"], dest)}
            probe = M.normalise(h, raw)
            twin = known.get(_twin({**probe, **{k: raw[k] for k in M.KEPT if raw.get(k)}}))
            if twin:
                mapping[e["id"]] = twin
                there += 1
                continue
            n = M.add(h, raw)
            for k in M.KEPT:
                if raw.get(k):
                    n[k] = raw[k]
            mapping[e["id"]] = n["id"]
            made.append(n["id"])
        per[dest] = len(made) - first
    return {"made": made, "storeys": per, "already": there}


def adopt(h: dict, data: dict) -> dict:
    smap = {}
    for s in data.get("storeys") or []:
        hit = next((x for x in h["storeys"] if abs(x["elevation"] - float(s["elevation"])) < 1.0), None)
        if hit is None:
            hit = M.add_storey(h, s.get("name") or "", s["elevation"], max(1.0, float(s.get("height") or 3000.0)))
        smap[s["guid"]] = hit["id"]
    made, failed, walls = [], [], {}
    recs = sorted(data.get("elements") or [], key=lambda r: r["kind"] in (*M.HOSTED, "opening"))
    kinds = _adopt_types(h, data.get("types") or [], recs)
    for r in recs:
        raw = {k: v for k, v in r.items() if k not in ("guid", "storey_guid", "host_guid", "type_guid", "near")}
        raw["storey"] = smap.get(r.get("storey_guid") or "", h["storeys"][0]["id"])
        raw["psets"] = {"Identity": {"IfcGlobalId": r.get("guid", "")}}
        if r["kind"] in (*M.HOSTED, "opening"):
            host = walls.get(r.get("host_guid") or "")
            if host is None:
                failed.append({"guid": r.get("guid"), "kind": r["kind"], "reason": "host element not adopted"})
                continue
            raw["host"] = host
            if r.get("near"):
                raw["at"] = nearest(h["elements"][host], r["near"])[1]
        tid = kinds.get(r.get("type_guid") or "")
        if tid:
            raw["type"] = tid
            raw["own"] = types.drift(h, {**types.DEFAULTS[r["kind"]], **raw})
        try:
            e = M.add(h, raw)
        except M.BuildingError as err:
            failed.append({"guid": r.get("guid"), "kind": r["kind"], "reason": str(err)})
            continue
        if e["kind"] in ("wall", "slab"):
            walls[r.get("guid", "")] = e["id"]
        made.append(e["id"])
    solid = 0
    for r in data.get("meshes") or []:
        try:
            e = M.add(h, {"kind": "freeform", "storey": smap.get(r.get("storey_guid") or "", h["storeys"][0]["id"]), "name": r.get("name") or r["class"][3:], "mesh": r["mesh"], "ifc_class": r["class"],
                          "source": "IFC", "wrap": False, "psets": {"Identity": {"IfcGlobalId": r["guid"]}}})
        except M.BuildingError as err:
            failed.append({"guid": r.get("guid"), "kind": "freeform", "reason": str(err)})
            continue
        made.append(e["id"])
        solid += 1
    return {"added": made, "storeys": smap, "failed": failed, "skipped": {} if solid else data.get("skipped") or {}, "types": len(kinds), "as_mesh": solid}


def _adopt_types(h: dict, rows: list, recs: list) -> dict:
    out = {}
    for t in rows:
        kind = t["kind"]
        if kind not in types.DRIVEN:
            continue
        found = next((x for x in h["types"].values() if x.get("guid") == t["guid"]), None)
        if found:
            out[t["guid"]] = found["id"]
            continue
        first = next((r for r in recs if r.get("type_guid") == t["guid"] and r["kind"] == kind), {})
        raw = {**{k: first[k] for k in types.DRIVEN[kind] if first.get(k) not in (None, "", [])}, **{k: v for k, v in t.items() if v not in (None, "", [])}}
        for k in ("cols", "rows", "leaves", "priority"):
            if k in raw:
                raw[k] = int(raw[k])
        raw["name"] = types.free_name(h, kind, str(t["name"]))
        try:
            out[t["guid"]] = types.add(h, raw)["id"]
        except M.BuildingError:
            continue
    return out


def _offset_edge(outline: list, i: int, d: float) -> list:
    n = len(outline)
    a, b = outline[i], outline[(i + 1) % n]
    L = math.dist(a, b)
    if L < 1e-9:
        raise M.BuildingError("That edge has no length.")
    nx, ny = (b[1] - a[1]) / L, -(b[0] - a[0]) / L
    if M.area(outline) < 0:
        nx, ny = -nx, -ny
    out = [list(p) for p in outline]
    for j in (i, (i + 1) % n):
        out[j] = [out[j][0] + nx * d, out[j][1] + ny * d]
    return out


def push_pull(h: dict, eid: str, face: str, distance) -> dict:
    e = M.clone(M.get(h, eid))
    was = M.clone(e)
    d = M.num(distance, "distance", -1e6, 1e6)
    k = e["kind"]
    f = str(face or "")
    if k in ("wall", "curtain"):
        if f == "top":
            if e.get("top"):
                e["top"]["offset"] += d
            else:
                e["height"] = M.num(e["height"] + d, "height", 1, 1e5)
        elif f in ("start", "end"):
            a, b = e["start"], e["end"]
            L = math.dist(a, b)
            u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L]
            if f == "end":
                e["end"] = [b[0] + u[0] * d, b[1] + u[1] * d]
            else:
                e["start"] = [a[0] - u[0] * d, a[1] - u[1] * d]
            if math.dist(e["start"], e["end"]) < 1.0:
                raise M.BuildingError("The wall would vanish.")
        elif f in ("left", "right") and k == "wall":
            t = e["thickness"] + d
            if t < 1:
                raise M.BuildingError("The wall would vanish.")
            a, b = e["start"], e["end"]
            L = math.dist(a, b)
            n = [-(b[1] - a[1]) / L, (b[0] - a[0]) / L]
            s = (d / 2) if f == "left" else (-d / 2)
            e["start"] = [a[0] + n[0] * s, a[1] + n[1] * s]
            e["end"] = [b[0] + n[0] * s, b[1] + n[1] * s]
            if e.get("layers"):
                e["layers"][-1 if f == "left" else 0]["thickness"] = M.num(e["layers"][-1 if f == "left" else 0]["thickness"] + d, "layer thickness", 1, 2000)
                e["thickness"] = sum(x["thickness"] for x in e["layers"])
            else:
                e["thickness"] = t
        else:
            raise M.BuildingError("A wall's faces are top, start, end, left and right.")
    elif k in ("slab", "roof", "space", "mass"):
        if f in ("top", "bottom"):
            key = "height" if k in ("space", "mass") else "thickness"
            e[key] = M.num(e[key] + d, key, 1 if key == "height" else 0, 1e6)
            if f == "bottom" and k in ("slab", "roof"):
                e["offset"] = float(e.get("offset", 0.0)) - d
        elif f.startswith("edge"):
            try:
                i = int(f[4:])
            except ValueError:
                raise M.BuildingError("Name an edge as edge0, edge1 and so on.")
            if not 0 <= i < len(e["outline"]):
                raise M.BuildingError("That outline has %d edges." % len(e["outline"]))
            out = _offset_edge(e["outline"], i, d)
            if abs(M.area(out)) < 1.0:
                raise M.BuildingError("The outline would vanish.")
            if e.get("bound"):
                e["bound"] = edges.pulled(h, e, i, out)
            e["outline"] = out
        else:
            raise M.BuildingError("Faces are top, bottom and edge0, edge1 and so on.")
    elif k == "column":
        if f != "top":
            raise M.BuildingError("A column's face here is its top.")
        e["height"] = M.num(e["height"] + d, "height", 1, 1e5)
    elif k == "beam":
        if f not in ("start", "end"):
            raise M.BuildingError("A beam's faces here are start and end.")
        a, b = e["start"], e["end"]
        L = math.dist(a, b)
        u = [(b[0] - a[0]) / L, (b[1] - a[1]) / L]
        if f == "end":
            e["end"] = [b[0] + u[0] * d, b[1] + u[1] * d]
        else:
            e["start"] = [a[0] - u[0] * d, a[1] - u[1] * d]
    else:
        raise M.BuildingError("Push and pull works on walls, curtain walls, slabs, roofs, spaces, masses, columns and beams.")
    change = {n: v for n, v in e.items() if v != was.get(n)}
    if "outline" in change and was.get("bound"):
        change["bound"] = e["bound"]
    return M.edit(h, eid, change)
