import copy
import math
import pickle

from app.doc import ids

SCHEMA = 1
HEADER = "BUILDING"
MAX_ELEMENTS = 20000
MAX_STOREYS = 120
MAX_POINTS = 2000
KINDS = ("wall", "slab", "roof", "column", "beam", "stair", "railing", "curtain", "door", "window", "space", "mass", "object", "freeform", "connection", "rebar", "ceiling", "opening", "dormer", "ramp", "separator")
STATUS = ("new", "existing", "demolish", "temporary")
ROOFS = ("flat", "single", "hip", "gable")
PROFILES = ("rect", "circle", "i", "channel", "angle", "tee")
STAIRS = ("straight", "l", "u", "spiral", "winder", "uwinder")
HOSTED = ("door", "window")
TYPED = ("wall", "slab", "roof", "ceiling", "door", "window", "column", "beam", "stair", "railing", "curtain")
KEPT = ("expr", "history", "seq", "grid", "fab", "room")
LIMIT = 1.0e7


class BuildingError(ValueError):
    pass


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "storeys": [{"id": "L0", "name": "Level 0", "elevation": 0.0, "height": 3000.0}], "nstorey": 1,
            "grids": [], "elements": {}, "options": {"sets": {}, "active": {}}, "objects": {}, "mappings": {}, "types": {}, "zones": {}, "project": {"name": "", "site": "Site", "building": "Building"}}


def header(d) -> dict:
    from app.building import forms

    forms.know(d)
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        for k, v in clone(raw).items():
            base[k] = v
    return base


def clone(v):
    try:
        return pickle.loads(pickle.dumps(v, pickle.HIGHEST_PROTOCOL))
    except Exception:
        return copy.deepcopy(v)


def save(d, h: dict) -> list:
    from app.building import edges, identity, rebarfollow, rooms, roomtypes, worksets

    identity.keep(d, h)
    before = d.header.get(HEADER)
    before = before if isinstance(before, dict) else {}
    worksets.guard(before, h)
    if (h.get("plan") or {}).get("notes"):
        from app.building import plandims

        plandims.hold(before, h)
    edges.follow(before, h)
    rooms.follow(before, h)
    roomtypes.follow(before, h)
    rebarfollow.follow(h)
    said = h.pop("_said", [])
    d.set_header(HEADER, clone(h))
    from app.sizes import store

    store.follow_building(d, h)
    return said


def ensure(d) -> dict:
    h = header(d)
    if int(h.get("schema", 1)) > SCHEMA:
        raise BuildingError("This building was written with schema %s by a newer FormCAD; this version reads schema %d." % (h.get("schema"), SCHEMA))
    if not isinstance(d.header.get(HEADER), dict):
        save(d, h)
    return h


def num(v, name: str, lo: float = -LIMIT, hi: float = LIMIT, positive: bool = False) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise BuildingError("%s is a number." % name)
    if not math.isfinite(x) or x < lo or x > hi or (positive and x <= 0):
        raise BuildingError("%s is out of range." % name)
    return x


def pt(v, name: str) -> list:
    if not isinstance(v, (list, tuple)) or len(v) < 2:
        raise BuildingError("%s is a point [x, y]." % name)
    return [num(v[0], name), num(v[1], name)]


def poly(v, name: str, closed: bool = True) -> list:
    if not isinstance(v, (list, tuple)) or len(v) < (3 if closed else 2) or len(v) > MAX_POINTS:
        raise BuildingError("%s is a list of %d to %d points." % (name, 3 if closed else 2, MAX_POINTS))
    pts = [pt(p, name) for p in v]
    if closed and abs(area(pts)) < 1.0:
        raise BuildingError("%s encloses no area." % name)
    return pts


def area(pts: list) -> float:
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))


def storey(h: dict, sid) -> dict:
    for s in h["storeys"]:
        if s["id"] == sid:
            return s
    raise KeyError("The building has no storey %s." % sid)


def storey_index(h: dict, sid: str) -> int:
    for i, s in enumerate(h["storeys"]):
        if s["id"] == sid:
            return i
    raise KeyError("The building has no storey %s." % sid)


def add_storey(h: dict, name: str, elevation=None, height=3000.0) -> dict:
    if len(h["storeys"]) >= MAX_STOREYS:
        raise BuildingError("A building has at most %d storeys." % MAX_STOREYS)
    top = max(h["storeys"], key=lambda s: s["elevation"]) if h["storeys"] else None
    elev = num(elevation, "elevation") if elevation is not None else (top["elevation"] + top["height"] if top else 0.0)
    if any(abs(s["elevation"] - elev) < 1e-6 for s in h["storeys"]):
        raise BuildingError("A storey already sits at %g mm." % elev)
    base = ids.base_of(h)
    if base:
        sid = ids.free("L", {s["id"] for s in h["storeys"]}, base)
    else:
        sid = "L%d" % h["nstorey"]
        h["nstorey"] += 1
    s = {"id": sid, "name": str(name or "Level %d" % len(h["storeys"]))[:80], "elevation": elev, "height": num(height, "height", 1.0, 1e5)}
    h["storeys"].append(s)
    h["storeys"].sort(key=lambda x: x["elevation"])
    return s


def edit_storey(h: dict, sid: str, values: dict) -> dict:
    s = storey(h, sid)
    if "name" in values:
        s["name"] = str(values["name"] or s["name"])[:80]
    from app.building import levels

    levels.edit(h, s, values)
    return s


def remove_storey(h: dict, sid: str) -> dict:
    s = storey(h, sid)
    if len(h["storeys"]) == 1:
        raise BuildingError("A building keeps at least one storey.")
    used = [e["id"] for e in h["elements"].values() if e.get("storey") == sid or (e.get("top") or {}).get("storey") == sid]
    if used:
        raise BuildingError("%d elements stand on or reach %s; move or delete them first." % (len(used), s["name"]))
    h["storeys"] = [x for x in h["storeys"] if x["id"] != sid]
    return s


def add_grid(h: dict, name: str, axis: str, offset, start=None, end=None) -> dict:
    if axis not in ("x", "y"):
        raise BuildingError("A grid line runs along x or y.")
    g = {"id": ids.free("G", {x["id"] for x in h["grids"]}, ids.base_of(h)), "name": str(name or "")[:8] or str(len(h["grids"]) + 1), "axis": axis, "offset": num(offset, "offset"),
         "start": num(start if start is not None else -2000, "start"), "end": num(end if end is not None else 20000, "end")}
    h["grids"].append(g)
    return g


def grid_point(h: dict, a: str, b: str) -> list:
    ga = next((g for g in h["grids"] if g["name"] == a), None)
    gb = next((g for g in h["grids"] if g["name"] == b), None)
    if ga and gb and "free" in (ga["axis"], gb["axis"]):
        from app.building import authoring

        return authoring.intersect(h, a, b)
    if not ga or not gb or ga["axis"] == gb["axis"]:
        raise BuildingError("Name one x grid line and one y grid line.")
    x = ga["offset"] if ga["axis"] == "x" else gb["offset"]
    y = gb["offset"] if gb["axis"] == "y" else ga["offset"]
    return [x, y]


def _common(h: dict, raw: dict, out: dict) -> dict:
    out["storey"] = storey(h, raw.get("storey") or h["storeys"][0]["id"])["id"]
    out["name"] = str(raw.get("name") or "")[:120]
    st = str(raw.get("status") or "new").lower()
    if st not in STATUS:
        raise BuildingError("The renovation status is new, existing, demolish or temporary.")
    out["status"] = st
    from app.building import phases, worksets

    phases.take(h, raw, out)
    worksets.take(h, raw, out)
    cls =raw.get("classification")
    if cls:
        if not isinstance(cls, dict) or not cls.get("code"):
            raise BuildingError("A classification is {system, code, title}.")
        out["classification"] = {"system": str(cls.get("system") or "Uniclass 2015")[:60], "code": str(cls["code"])[:40], "title": str(cls.get("title") or "")[:120]}
    psets = raw.get("psets") or {}
    if not isinstance(psets, dict):
        raise BuildingError("psets is {set: {property: value}}.")
    out["psets"] = {str(k)[:80]: {str(p)[:80]: v for p, v in (vals or {}).items() if v is None or isinstance(v, (str, int, float, bool))} for k, vals in psets.items()}
    opt = raw.get("option")
    if opt:
        if not isinstance(opt, dict) or not opt.get("set") or not opt.get("name"):
            raise BuildingError("An option is {set, name}.")
        out["option"] = {"set": str(opt["set"])[:40], "name": str(opt["name"])[:40]}
        names = h["options"]["sets"].setdefault(out["option"]["set"], [])
        if out["option"]["name"] not in names:
            names.append(out["option"]["name"])
        h["options"]["active"].setdefault(out["option"]["set"], names[0])
    if raw.get("type") and out["kind"] in TYPED:
        out["type"] = str(raw["type"])
        if raw.get("own"):
            out["own"] = [str(k) for k in raw["own"]]
    if raw.get("keynote"):
        out["keynote"] = str(raw["keynote"])[:40]
    out["offset"] = num(raw.get("offset", 0.0), "offset")
    top = raw.get("top")
    if top:
        if not isinstance(top, dict) or not top.get("storey"):
            raise BuildingError("top is {storey, offset}.")
        out["top"] = {"storey": storey(h, top["storey"])["id"], "offset": num(top.get("offset", 0.0), "top offset")}
    return out


def _profile(raw) -> dict:
    if isinstance(raw, str) or (isinstance(raw, dict) and raw.get("name") and "w" not in raw):
        from app.building import steel

        try:
            return steel.profile(raw if isinstance(raw, str) else raw["name"])
        except steel.SteelError as err:
            raise BuildingError(str(err))
    p = raw or {"kind": "rect", "w": 300, "d": 300}
    kind = str(p.get("kind") or "rect")
    if kind not in PROFILES:
        raise BuildingError("A profile is rect, circle, i, channel, angle or tee.")
    out = {"kind": kind, "w": num(p.get("w", 300), "profile width", 1, 1e5), "d": num(p.get("d", p.get("w", 300)), "profile depth", 1, 1e5)}
    if kind in ("i", "channel", "tee"):
        out["tw"] = num(p.get("tw", 8), "web thickness", 0.5, out["w"])
        out["tf"] = num(p.get("tf", 12), "flange thickness", 0.5, out["d"] / 2)
    if kind == "angle" or (kind in ("rect", "circle") and p.get("t")):
        out["t"] = num(p.get("t", 8), "wall thickness", 0.5, min(out["w"], out["d"]) / 2)
    out["name"] = str(p.get("name") or "")[:60]
    return out


def normalise(h: dict, raw: dict) -> dict:
    kind = str(raw.get("kind") or "")
    if kind not in KINDS:
        raise BuildingError("An element kind is one of %s." % ", ".join(KINDS))
    if raw.get("type") and kind in TYPED:
        from app.building import types

        raw = types.fill(h, raw)
    if kind in ("column", "beam") and raw.get("mark"):
        from app.building import steelmarks

        mark = str(raw["mark"]).strip()
        if not steelmarks.TYPED.fullmatch(mark) or mark in h["elements"]:
            raise BuildingError("A mark has 1 to 16 letters, digits, dots, hyphens or underscores and is not the id of an element.")
        if raw.get("name") and raw["name"] != mark:
            raise BuildingError("The name of a member is its mark. Give mark or name, not both.")
        raw = {**raw, "name": mark}
    e = _common(h, raw, {"kind": kind})
    if kind == "wall":
        e["start"], e["end"] = pt(raw.get("start"), "start"), pt(raw.get("end"), "end")
        if math.dist(e["start"], e["end"]) < 1.0:
            raise BuildingError("A wall is at least 1 mm long.")
        e["bulge"] = num(raw.get("bulge", 0.0), "bulge", -1.0, 1.0)
        from app.building import kinds, types

        e["layers"] = types.layers(raw.get("layers"))
        e["thickness"] = sum(l["thickness"] for l in e["layers"]) if e["layers"] else num(raw.get("thickness", 200), "thickness", 1, 5000)
        e["height"] = num(raw.get("height", storey(h, e["storey"])["height"]), "height", 1, 1e5)
        e["external"] = bool(raw.get("external", False))
        e["material"] = str(raw.get("material") or (e["layers"][0]["material"] if e["layers"] else "Concrete"))[:60]
        e["priority"] = int(num(raw.get("priority", 50), "priority", 0, 100))
        kinds.wall_more(h, raw, e)
    elif kind in ("slab", "mass", "space"):
        e["outline"] = poly(raw.get("outline"), "outline")
        e["thickness"] = num(raw.get("thickness", 200 if kind == "slab" else 0), "thickness", 0, 1e5)
        if kind == "mass":
            e["height"] = num(raw.get("height", 9000), "height", 1, 1e6)
            e["storeys"] = int(num(raw.get("storeys", 3), "storeys", 1, 200))
            e["programme"] = [{"name": str(r.get("name") or "Room")[:60], "area": num(r.get("area"), "room area", 0.1, 1e9)} for r in (raw.get("programme") or [])][:500]
        if kind == "space":
            e["number"] = str(raw.get("number") or "")[:20]
            e["height"] = num(raw.get("height", storey(h, e["storey"])["height"]), "height", 1, 1e5)
            if not e["name"]:
                raise BuildingError("A space needs a name.")
            from app.building import kinds

            kinds.space_more(h, raw, e)
        if kind == "slab":
            from app.building import edges, kinds

            kinds.layered(h, raw, e, 200.0, "Concrete")
            edges.keep(h, raw, e)
    elif kind == "roof":
        e["outline"] = poly(raw.get("outline"), "outline")
        e["roof"] = str(raw.get("roof") or "flat")
        if e["roof"] not in ROOFS:
            raise BuildingError("A roof is flat, single, hip or gable.")
        e["slope"] = num(raw.get("slope", 30 if e["roof"] != "flat" else 0), "slope", 0, 75)
        e["edge"] = int(num(raw.get("edge", 0), "edge", 0, len(e["outline"]) - 1))
        from app.building import edges, kinds

        kinds.layered(h, raw, e, 250.0, "Roof covering")
        kinds.roof_more(h, raw, e)
        edges.keep(h, raw, e)
    elif kind == "column":
        e["at"] = pt(raw.get("at"), "at")
        e["profile"] = _profile(raw.get("profile"))
        e["height"] = num(raw.get("height", storey(h, e["storey"])["height"]), "height", 1, 1e5)
        e["rotation"] = num(raw.get("rotation", 0.0), "rotation", -360, 360)
        e["material"] = str(raw.get("material") or ("Steel" if e["profile"].get("name") else "Concrete"))[:60]
        e["grade"] = str(raw.get("grade") or "S355")[:20]
        from app.building import detailing

        e["cuts"] = detailing.norm_cuts(raw.get("cuts"))
    elif kind == "beam":
        e["start"], e["end"] = pt(raw.get("start"), "start"), pt(raw.get("end"), "end")
        e["z"] = num(raw.get("z", storey(h, e["storey"])["height"]), "z")
        e["z2"] = num(raw.get("z2", e["z"]), "z2")
        e["profile"] = _profile(raw.get("profile") or {"kind": "rect", "w": 200, "d": 400})
        e["material"] = str(raw.get("material") or "Steel")[:60]
        e["grade"] = str(raw.get("grade") or "S355")[:20]
        from app.building import detailing

        e["cuts"] = detailing.norm_cuts(raw.get("cuts"))
    elif kind == "stair":
        e["start"] = pt(raw.get("start"), "start")
        e["direction"] = num(raw.get("direction", 0.0), "direction", -360, 360)
        e["width"] = num(raw.get("width", 1000), "width", 300, 1e4)
        e["rise"] = num(raw.get("rise", storey(h, e["storey"])["height"]), "rise", 100, 2e4)
        e["risers"] = int(num(raw.get("risers", max(2, round(e["rise"] / 175))), "risers", 2, 200))
        e["going"] = num(raw.get("going", 250), "going", 100, 1000)
        e["shape"] = str(raw.get("shape") or "straight")
        if e["shape"] not in STAIRS:
            raise BuildingError("A stair is straight, l, u, winder, uwinder or spiral.")
        e["turn"] = "right" if raw.get("turn") == "right" else "left"
        from app.building import kinds

        kinds.stair_more(h, raw, e)
        if e["shape"] == "spiral":
            e["radius"] = num(raw.get("radius", 150), "centre radius", 0, 5000)
    elif kind == "railing":
        from app.building import kinds

        kinds.railing_more(h, raw, e)
        e["height"] = num(raw.get("height", 1000), "height", 100, 3000)
    elif kind == "ramp":
        from app.building import ramps

        ramps.normal(h, raw, e)
    elif kind == "separator":
        e["start"], e["end"] = pt(raw.get("start"), "start"), pt(raw.get("end"), "end")
        if math.dist(e["start"], e["end"]) < 1.0:
            raise BuildingError("A room separator is at least 1 mm long.")
    elif kind == "curtain":
        e["start"], e["end"] = pt(raw.get("start"), "start"), pt(raw.get("end"), "end")
        e["height"] = num(raw.get("height", storey(h, e["storey"])["height"]), "height", 100, 1e5)
        e["rows"] = int(num(raw.get("rows", 3), "rows", 1, 200))
        e["cols"] = int(num(raw.get("cols", 4), "cols", 1, 500))
        e["mullion"] = num(raw.get("mullion", 60), "mullion", 10, 500)
        if raw.get("panels"):
            from app.building import curtainparts

            own = curtainparts.panels(raw["panels"], e["rows"], e["cols"])
            if own:
                e["panels"] = own
    elif kind in HOSTED:
        host = h["elements"].get(str(raw.get("host") or ""))
        if not host or host["kind"] != "wall":
            raise BuildingError("A %s sits in a wall; give host, the wall's id." % kind)
        e["host"] = host["id"]
        e["storey"] = host["storey"]
        from app.building import kinds

        if kind == "door":
            kinds.in_wall(h, {**raw, "sill": raw.get("sill") or 0.0}, e, host, 900.0, 2100.0, 0.0)
        else:
            kinds.in_wall(h, raw, e, host, 1200.0, 1200.0, 900.0)
        e["swing"] = str(raw.get("swing") or "left") if kind == "door" else ""
        if raw.get("side") == "right" and kind == "door":
            e["side"] = "right"
        for k, lo, hi in (("frame", 5, 1000), ("leaves", 1, 2), ("cols", 1, 50), ("rows", 1, 50)):
            if raw.get(k) and (k, raw[k]) not in (("frame", 50.0), ("leaves", 1), ("cols", 1), ("rows", 1)):
                e[k] = num(raw[k], k, lo, hi) if k == "frame" else int(num(raw[k], k, lo, hi))
        if raw.get("material"):
            e["material"] = str(raw["material"])[:60]
        if raw.get("look"):
            from app.building import forms

            try:
                look = forms.look(raw["look"], e["width"], e["height"], e.get("type"))
            except (TypeError, ValueError) as err:
                raise BuildingError(str(err))
            if look:
                e["look"] = look
    elif kind == "ceiling":
        from app.building import kinds

        kinds.ceiling(h, raw, e)
    elif kind == "opening":
        from app.building import kinds

        kinds.opening(h, raw, e)
    elif kind == "dormer":
        from app.building import kinds

        kinds.dormer(h, raw, e)
    elif kind == "connection":
        from app.building import steel

        steel.norm_connection(h, raw, e)
    elif kind == "rebar":
        from app.building import steel

        steel.norm_rebar(h, raw, e)
    elif kind == "object":
        e["definition"] = str(raw.get("definition") or "")
        if e["definition"] not in h["objects"] and e["definition"] not in starter_names():
            raise BuildingError("No object definition %s; place one from the library." % e["definition"])
        e["at"] = pt(raw.get("at"), "at")
        e["rotation"] = num(raw.get("rotation", 0.0), "rotation", -360, 360)
        e["params"] = {str(k)[:40]: num(v, k) for k, v in (raw.get("params") or {}).items()}
        from app.building import objects

        e["ifc_class"] = str(raw.get("ifc_class") or objects.class_of(h, e["definition"]))[:40]
    elif kind == "freeform":
        mesh = raw.get("mesh") or {}
        e["ifc_class"] = str(raw.get("ifc_class") or "IfcBuildingElementProxy")[:40]
        e["source"] = str(raw.get("source") or "")[:80]
        if raw.get("material"):
            e["material"] = str(raw["material"])[:60]
        from app.building import forms

        if forms.stored(mesh):
            try:
                e["mesh"], runs = forms.check(mesh), forms.paint(raw.get("paint"))
            except (TypeError, ValueError) as err:
                raise BuildingError(str(err))
            if runs:
                e["paint"] = runs
            e["wrap"] = False
            return e
        verts, tris = mesh.get("verts") or [], mesh.get("tris") or []
        if not verts or not tris or len(tris) > 200000:
            raise BuildingError("A freeform element is a mesh of 1 to 200000 triangles.")
        e["mesh"] = {"verts": [[num(c, "vertex") for c in v[:3]] for v in verts], "tris": [[int(i) for i in t[:3]] for t in tris]}
        if any(i < 0 or i >= len(e["mesh"]["verts"]) for t in e["mesh"]["tris"] for i in t):
            raise BuildingError("A triangle names a vertex the mesh does not have.")
        e["wrap"] = bool(raw.get("wrap", True))
        e["wrap_cell"] = num(raw.get("wrap_cell", 0.0), "wrap_cell", 0, 1e6)
        e.pop("wrapped", None)
        if e["wrap"]:
            from app.building import geometry as G

            got = G.wrapped_of(e, raw.get("wrapped"))
            if got is not None:
                e["wrapped"] = got
    return e


def starter_names() -> tuple:
    from app.building import objects

    return (*objects.STARTER, *objects.kit.KIT)


PREFIX = {"wall": "W", "slab": "S", "roof": "R", "column": "C", "beam": "B", "stair": "ST", "railing": "RL", "curtain": "CW", "door": "D", "window": "WN", "space": "SP", "mass": "M", "object": "O", "freeform": "F", "connection": "CN", "rebar": "RB",
          "ceiling": "CE", "opening": "OP", "dormer": "DM", "ramp": "RP", "separator": "SL"}


def add(h: dict, raw: dict) -> dict:
    if len(h["elements"]) >= MAX_ELEMENTS:
        raise BuildingError("A building holds at most %d elements." % MAX_ELEMENTS)
    e = normalise(h, raw if raw.get("workset") or not h["options"].get("workset") else {**raw, "workset": h["options"]["workset"]})
    e["id"] = "%s%d" % (PREFIX[e["kind"]], h["next"])
    h["next"] += 1
    if not e["name"]:
        e["name"] = "%s %s" % (e["kind"].capitalize(), e["id"])
    h["elements"][e["id"]] = e
    return e


def get(h: dict, eid: str) -> dict:
    e = h["elements"].get(eid)
    if e is None:
        raise KeyError("The building has no element %s." % eid)
    return e


def renew(h: dict, eid: str, raw: dict) -> dict:
    e = normalise(h, raw)
    e["id"] = eid
    e["name"] = e["name"] or raw.get("name") or h["elements"][eid]["name"]
    for k in KEPT:
        if raw.get(k):
            e[k] = raw[k]
    h["elements"][eid] = e
    return e


def renew_children(h: dict, ids) -> list:
    lost = []
    for child in [c for c in h["elements"].values() if c.get("host") in ids]:
        try:
            renew(h, child["id"], child)
        except BuildingError:
            lost.append(child["id"])
    return lost


def edit(h: dict, eid: str, values: dict, back: bool = False) -> dict:
    from app.building import types

    old = get(h, eid)
    values = values or {}
    merged = {**clone(old), **values}
    if "status" in values and not ("phase" in values or "demolished" in values):
        merged.pop("phase", None)
        merged.pop("demolished", None)
    if "mark" in values and "name" not in values:
        merged["name"] = "" if values["mark"] else "%s %s" % (old["kind"].capitalize(), eid)
    if "height" in values and old["kind"] in ("wall", "column", "opening"):
        if "shape" not in values and old.get("shape"):
            raise BuildingError("The profile of this wall gives its height. Drag the corners of the profile, or make it a plain wall again first.")
        if "attach" not in values and (old.get("attach") or {}).get("top"):
            raise BuildingError("The top of this wall is attached to %s. Detach it first, then give the height." % old["attach"]["top"])
        if "top" not in values and old.get("top") and abs(num(values["height"], "height", 1, 1e5) - tall(h, old)) > 0.05:
            merged.pop("top")
    if merged["kind"] in HOSTED and "at" not in values:
        merged.setdefault("at", old["at"])
    if "thickness" in values and "layers" not in values and old.get("layers"):
        merged["layers"] = types.thicken(old["layers"], num(values["thickness"], "thickness", 1, 1e5))
    if merged.get("type") and merged["kind"] in TYPED and not back and merged["type"] == old.get("type"):
        merged["own"] = types.drift(h, merged)
    from app.building import edges, holding

    if old["kind"] == "curtain" and values.get("panels") and not back:
        from app.building import curtainparts

        rows, cols = (int(num(merged.get(k), k, 1, 500)) for k in ("rows", "cols"))
        said = curtainparts.panels(values["panels"], 500, 500)
        gone = [k for k in said if int(k.split("-")[0]) > rows or int(k.split("-")[1]) > cols]
        if gone:
            raise BuildingError("Panel %s is not in this curtain wall; it has %d rows and %d columns." % (gone[0], rows, cols))
        plain = [str(k) for k, v in values["panels"].items()] if isinstance(values["panels"], dict) else ["%s-%s" % (r.get("row"), r.get("col")) for r in values["panels"] if isinstance(r, dict)]
        merged["panels"] = {**{k: v for k, v in (old.get("panels") or {}).items() if k not in plain}, **said}
    if old["kind"] == "wall":
        merged["start"], merged["end"] = pt(merged["start"], "start"), pt(merged["end"], "end")
        if math.dist(merged["start"], merged["end"]) < 1.0:
            raise BuildingError("A wall is at least 1 mm long.")
        if old.get("shape") and "shape" not in values and holding.changed(old, merged):
            merged["shape"] = holding.shape(old, merged)
    if old.get("bound") and "outline" in values and "bound" not in values:
        merged["bound"] = edges.edited(old, poly(values["outline"], "outline"))
    e = renew(h, eid, merged)
    holding.children(h, old, e)
    if e["kind"] in ("wall", "curtain") and holding.reversed_(old, e):
        edges.turned(h, eid)
    return h["elements"][eid]


def remove(h: dict, ids) -> list:
    want = {i for i in ids if i in h["elements"]}
    gone = [i for i in dict.fromkeys(ids) if i in want]
    grown = want
    while grown:
        grown = {c["id"] for c in h["elements"].values() if c.get("host") in want and c["id"] not in want}
        want |= grown
        gone += sorted(grown)
    if not gone:
        raise KeyError("None of those elements exists.")
    for eid in gone:
        del h["elements"][eid]
    for e in h["elements"].values():
        a = e.get("attach")
        if a and (a.get("top") in want or a.get("base") in want):
            e["attach"] = {k: v for k, v in a.items() if v not in want}
            if not e["attach"]:
                del e["attach"]
    return gone


def set_pset(h: dict, eid: str, pset: str, values: dict) -> dict:
    e = get(h, eid)
    if not pset or not isinstance(values, dict):
        raise BuildingError("Give a property set and values.")
    cur = e["psets"].setdefault(str(pset)[:80], {})
    for k, v in values.items():
        if v is None:
            cur.pop(str(k), None)
        elif isinstance(v, (str, int, float, bool)):
            cur[str(k)[:80]] = v
        else:
            raise BuildingError("A property value is text, a number, true or false.")
    if not cur:
        e["psets"].pop(pset, None)
    return e


def chosen(h: dict, e: dict) -> bool:
    """Whether the element belongs to the design option that is active, in whichever phase."""
    opt = e.get("option")
    return not opt or h["options"]["active"].get(opt["set"]) == opt["name"]


def visible(h: dict, e: dict) -> bool:
    if "phases" in h["options"]:
        from app.building import phases

        if not phases.shown(h, e):
            return False
    return chosen(h, e)


def set_option(h: dict, set_name: str, name: str) -> dict:
    names = h["options"]["sets"].get(set_name)
    if not names or name not in names:
        raise BuildingError("No design option %s in %s." % (name, set_name))
    h["options"]["active"][set_name] = name
    return h["options"]


def base_z(h: dict, e: dict) -> float:
    return storey(h, e["storey"])["elevation"] + float(e.get("offset", 0.0))


def tall(h: dict, e: dict) -> float:
    """How high a wall, column or opening really is: a bound top or a profile counts before the stored height."""
    if e.get("shape") and e["kind"] == "wall":
        return max(p[1] for p in e["shape"])
    return top_z(h, e, float(e.get("height") or 0.0)) - base_z(h, e)


def top_z(h: dict, e: dict, default_height: float) -> float:
    if e.get("top"):
        return storey(h, e["top"]["storey"])["elevation"] + e["top"]["offset"]
    return base_z(h, e) + default_height
