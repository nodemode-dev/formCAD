import copy

from app.building import model as M
from app.building import walls

DRIVEN = {
    "wall": ("layers", "thickness", "material", "priority"), "slab": ("layers", "thickness", "material"), "roof": ("layers", "thickness", "material"), "ceiling": ("layers", "thickness", "material", "tile"),
    "door": ("width", "height", "material", "frame", "form", "leaves"), "window": ("width", "height", "sill", "material", "frame", "form", "cols", "rows"),
    "column": ("profile", "material", "grade"), "beam": ("profile", "material", "grade"), "stair": ("width", "going", "waist", "material"),
    "railing": ("height", "spacing", "infill", "material"), "curtain": ("rows", "cols", "mullion", "material"),
}
LAYERED = ("wall", "slab", "roof", "ceiling")
DEFAULTS = {
    "wall": {"thickness": 200.0, "material": "Concrete", "priority": 50}, "slab": {"thickness": 200.0, "material": "Concrete"}, "roof": {"thickness": 250.0, "material": "Roof covering"},
    "ceiling": {"thickness": 20.0, "material": "Plasterboard", "tile": 0.0}, "door": {"width": 900.0, "height": 2100.0, "material": "Timber", "frame": 50.0, "form": "rect", "leaves": 1},
    "window": {"width": 1200.0, "height": 1200.0, "sill": 900.0, "material": "Timber", "frame": 50.0, "form": "rect", "cols": 1, "rows": 1},
    "column": {"profile": {"kind": "rect", "w": 300, "d": 300}, "material": "Concrete", "grade": "S355"}, "beam": {"profile": {"kind": "rect", "w": 200, "d": 400}, "material": "Steel", "grade": "S355"},
    "stair": {"width": 1000.0, "going": 250.0, "waist": 0.0, "material": "Concrete"}, "railing": {"height": 1000.0, "spacing": 1000.0, "infill": "none", "material": "Steel"},
    "curtain": {"rows": 3, "cols": 4, "mullion": 60.0, "material": "Glass"},
}
TEXTS = ("fire", "acoustic", "keynote", "description", "manufacturer", "article")
NUMBERS = {"u_value": (0.01, 20.0), "shgc": (0.0, 1.0), "vt": (0.0, 1.0), "cost": (0.0, 1e9)}
FORMS = ("rect", "arch", "round")
INFILL = ("none", "balusters", "rails", "glass")
MAX_TYPES = 2000


def layers(raw) -> list:
    out = []
    for l in (raw or [])[:16]:
        if not isinstance(l, dict):
            raise M.BuildingError("A layer is {material, thickness, function}.")
        rec = {"material": str(l.get("material") or "Material")[:60], "thickness": M.num(l.get("thickness"), "layer thickness", 0.1, 2000), "core": bool(l.get("core", False))}
        f = str(l.get("function") or "")
        if f:
            if f not in walls.FUNCTIONS:
                raise M.BuildingError("A layer's function is one of %s." % ", ".join(walls.FUNCTIONS))
            rec["function"] = f
            rec["core"] = f == "structure"
        for k, lo, hi in (("k", 1e-4, 1000.0), ("rho", 0.1, 30000.0), ("cp", 1.0, 20000.0)):
            if l.get(k) not in (None, ""):
                rec[k] = M.num(l[k], {"k": "conductivity", "rho": "density", "cp": "specific heat"}[k], lo, hi)
        out.append(rec)
    return out


def thicken(rows: list, thickness: float) -> list:
    out = copy.deepcopy(rows)
    core = max(range(len(out)), key=lambda i: (walls.RANK[walls.function_of(out, out[i])], out[i]["thickness"]))
    rest = sum(l["thickness"] for i, l in enumerate(out) if i != core)
    if thickness - rest < 0.1:
        raise M.BuildingError("The other layers are %g mm thick already; change the layers." % rest)
    out[core]["thickness"] = thickness - rest
    return out


def _values(kind: str, raw: dict, base: dict) -> dict:
    out = {}
    for key in DRIVEN[kind]:
        v = raw.get(key, base.get(key))
        if key == "layers":
            got = layers(v)
            if got:
                out["layers"] = got
        elif key in ("material", "grade"):
            out[key] = str(v or "")[:60]
        elif key == "profile":
            out[key] = M._profile(v)
        elif key == "form":
            out[key] = str(v or "rect")
            if out[key] not in FORMS:
                raise M.BuildingError("An opening is rect, arch or round.")
        elif key == "infill":
            out[key] = str(v or "none")
            if out[key] not in INFILL:
                raise M.BuildingError("A railing's infill is %s." % ", ".join(INFILL))
        elif key in ("priority", "leaves", "cols", "rows"):
            hi = {"priority": 100, "leaves": 2, "cols": 500, "rows": 200}[key]
            out[key] = int(M.num(v, key, 0 if key == "priority" else 1, hi))
        else:
            lo, hi = {"waist": (0.0, 2000.0), "sill": (0.0, 1e4), "tile": (0.0, 5000.0), "frame": (5.0, 1000.0)}.get(key, (0.1, 1e5))
            out[key] = M.num(v, key, lo, hi)
    if out.get("layers"):
        out["thickness"] = sum(l["thickness"] for l in out["layers"])
        if "material" not in raw:
            core = next((l for l in out["layers"] if walls.function_of(out["layers"], l) == "structure"), out["layers"][0])
            out["material"] = core["material"]
    return out


def _name(h: dict, kind: str, name: str, skip: str = "") -> str:
    name = str(name or "").strip()[:80]
    if not name:
        raise M.BuildingError("A type needs a name.")
    if any(t["kind"] == kind and t["name"].lower() == name.lower() and t["id"] != skip for t in h["types"].values()):
        raise M.BuildingError("There is already a %s type called %s." % (kind, name))
    return name


def free_name(h: dict, kind: str, name: str) -> str:
    have = {t["name"].lower() for t in h["types"].values() if t["kind"] == kind}
    n, k = name[:76], 2
    while n.lower() in have:
        n = "%s %d" % (name[:74], k)
        k += 1
    return n


def normal(h: dict, raw: dict, old: dict | None = None) -> dict:
    kind = str((old or raw).get("kind") or "")
    if kind not in DRIVEN:
        raise M.BuildingError("Types are for %s." % ", ".join(DRIVEN))
    t = {"kind": kind, "name": _name(h, kind, raw.get("name") if raw.get("name") is not None else (old or {}).get("name"), (old or {}).get("id", ""))}
    base = {**DEFAULTS[kind], **{k: v for k, v in (old or {}).items() if k in DRIVEN[kind]}}
    given = {k: v for k, v in raw.items() if k in DRIVEN[kind] and v is not None}
    if "thickness" in given and "layers" not in given and base.get("layers"):
        base["layers"] = thicken(base["layers"], M.num(given["thickness"], "thickness", 0.1, 1e5))
    t.update(_values(kind, given, base))
    for k in TEXTS:
        v = raw.get(k, (old or {}).get(k))
        if v:
            t[k] = str(v)[:200]
    for k, (lo, hi) in NUMBERS.items():
        v = raw.get(k, (old or {}).get(k))
        if v not in (None, ""):
            t[k] = M.num(v, k.replace("_", " "), lo, hi)
    ext = raw.get("external", (old or {}).get("external"))
    if ext is not None:
        t["external"] = bool(ext)
    for k in ("guid", "psets", "classification"):
        v = raw.get(k, (old or {}).get(k))
        if v:
            t[k] = copy.deepcopy(v)
    return t


def add(h: dict, raw: dict) -> dict:
    if len(h["types"]) >= MAX_TYPES:
        raise M.BuildingError("A building holds at most %d types." % MAX_TYPES)
    t = normal(h, raw)
    t["id"] = "T%d" % h["next"]
    h["next"] += 1
    h["types"][t["id"]] = t
    return t


def get(h: dict, tid: str) -> dict:
    t = h["types"].get(str(tid or ""))
    if t is None:
        raise KeyError("The building has no type %s." % tid)
    return t


def users(h: dict, tid: str) -> list:
    return [e for e in h["elements"].values() if e.get("type") == tid]


def fill(h: dict, raw: dict) -> dict:
    tid = raw.get("type")
    if not tid:
        return raw
    t = get(h, tid)
    if t["kind"] != raw.get("kind"):
        raise M.BuildingError("%s is a %s type, not for a %s." % (t["name"], t["kind"], raw.get("kind")))
    own = [k for k in raw.get("own") or [] if k in DRIVEN[t["kind"]] or k == "external"]
    out = dict(raw)
    for k in DRIVEN[t["kind"]]:
        if k in own:
            continue
        if k in t:
            out[k] = copy.deepcopy(t[k])
        else:
            out.pop(k, None)
    if t.get("external") is not None and "external" not in own:
        out["external"] = t["external"]
    out["own"] = own
    return out


def drift(h: dict, merged: dict) -> list:
    t = h["types"].get(merged.get("type") or "")
    if t is None:
        return []
    out = []
    for k in DRIVEN[t["kind"]]:
        usual = DEFAULTS[t["kind"]].get(k)
        a, b = merged.get(k, usual), t.get(k, usual)
        if (a or None) != (b or None):
            out.append(k)
    if t.get("external") is not None and "external" in merged and bool(merged["external"]) != t["external"]:
        out.append("external")
    return out


def edit(h: dict, tid: str, values: dict) -> dict:
    old = get(h, tid)
    t = normal(h, values or {}, old)
    t["id"] = tid
    h["types"][tid] = t
    return {"type": t, "changed": settle(h, tid)}


def settle(h: dict, tid: str) -> list:
    hit = users(h, tid)
    bad = []
    for e in hit:
        try:
            M.renew(h, e["id"], e)
        except M.BuildingError as err:
            bad.append((e["id"], str(err)))
    if bad:
        raise M.BuildingError("%d of %d elements cannot take this: %s" % (len(bad), len(hit), "; ".join("%s: %s" % b for b in bad[:3])))
    ids = {e["id"] for e in hit}
    lost = M.renew_children(h, ids)
    if lost:
        raise M.BuildingError("Doors, windows or openings would no longer fit: %s." % ", ".join(lost[:6]))
    return [e["id"] for e in hit]


def duplicate(h: dict, tid: str, name: str = "") -> dict:
    t = copy.deepcopy(get(h, tid))
    t.pop("id")
    t.pop("guid", None)
    t["name"] = name.strip()[:80] if name else free_name(h, t["kind"], t["name"])
    return add(h, t)


def remove(h: dict, tid: str, into: str = "") -> dict:
    t = get(h, tid)
    hit = users(h, tid)
    if hit and not into:
        raise M.BuildingError("%d elements use %s; name the type they should change to." % (len(hit), t["name"]))
    if into:
        assign(h, [e["id"] for e in hit], into)
    del h["types"][tid]
    return {"removed": tid, "moved": len(hit)}


def assign(h: dict, ids: list, tid: str) -> list:
    if tid:
        get(h, tid)
    done = []
    for i in ids:
        e = M.get(h, str(i))
        if not tid:
            e.pop("type", None)
            e.pop("own", None)
            done.append(e["id"])
            continue
        done.append(M.edit(h, e["id"], {"type": tid, "own": []})["id"])
    return done


def clear_own(h: dict, ids: list) -> list:
    return [M.edit(h, str(i), {"own": [], "type": M.get(h, str(i)).get("type")}, back=True)["id"] for i in ids if M.get(h, str(i)).get("type")]


def label(kind: str, t: dict) -> str:
    if t.get("layers"):
        return "%s %g" % (t["material"], t["thickness"])
    if kind in ("door", "window"):
        return "%s %g x %g" % (kind.capitalize(), t["width"], t["height"])
    if kind in ("column", "beam"):
        p = t["profile"]
        return "%s %s" % (t["material"], p.get("name") or "%s %gx%g" % (p["kind"], p["w"], p["d"]))
    if "thickness" in t:
        return "%s %g" % (t["material"], t["thickness"])
    return kind.capitalize()


def from_elements(h: dict, kinds=None) -> dict:
    from app.building import solids

    groups: dict = {}
    for e in h["elements"].values():
        if e["kind"] in DRIVEN and not e.get("type") and (not kinds or e["kind"] in kinds):
            vals = {k: e[k] for k in DRIVEN[e["kind"]] if e.get(k) not in (None, "", [])}
            groups.setdefault((e["kind"], solids.pack(sorted(vals.items(), key=lambda x: x[0]))), (vals, []))[1].append(e["id"])
    made = {}
    for (kind, _), (vals, ids) in groups.items():
        t = normal(h, {**vals, "kind": kind, "name": "?%d" % h["next"]})
        t["name"] = free_name(h, kind, label(kind, t))
        t = add(h, t)
        assign(h, ids, t["id"])
        made[t["id"]] = len(ids)
    return {"types": made}


def summary(h: dict) -> list:
    n: dict = {}
    own: dict = {}
    for e in h["elements"].values():
        if e.get("type"):
            n[e["type"]] = n.get(e["type"], 0) + 1
            if e.get("own"):
                own[e["type"]] = own.get(e["type"], 0) + 1
    from app.perform import constructions as C

    out = []
    for t in sorted(h["types"].values(), key=lambda t: (t["kind"], t["name"].lower())):
        row = {**t, "used": n.get(t["id"], 0), "with_own": own.get(t["id"], 0)}
        if t.get("layers"):
            row["u_calc"] = C.u_of_layers(t["layers"], t["kind"])
        out.append(row)
    return out


def _l(material: str, thickness: float, function: str, k: float, rho: float, cp: float) -> dict:
    return {"material": material, "thickness": thickness, "function": function, "k": k, "rho": rho, "cp": cp}


STARTERS = (
    {"kind": "wall", "name": "Brick cavity 380", "external": True, "fire": "REI 120", "layers": [_l("Brick", 100, "finish", 0.77, 1700, 800), _l("Mineral wool", 150, "insulation", 0.035, 30, 1030), _l("Concrete block", 115, "structure", 0.51, 1400, 1000), _l("Plaster", 15, "finish", 0.57, 1300, 1000)]},
    {"kind": "wall", "name": "Concrete insulated 350", "external": True, "fire": "REI 120", "layers": [_l("Render", 20, "finish", 1.0, 1800, 1000), _l("EPS insulation", 120, "insulation", 0.035, 20, 1450), _l("Concrete", 200, "structure", 2.0, 2400, 1000), _l("Plaster", 10, "finish", 0.57, 1300, 1000)]},
    {"kind": "wall", "name": "Timber frame 300", "external": True, "fire": "REI 60", "layers": [_l("Timber cladding", 25, "finish", 0.13, 500, 1600), _l("Wood fibre", 60, "insulation", 0.04, 160, 2100), _l("Timber stud and wool", 190, "structure", 0.045, 60, 1100), _l("Plasterboard", 25, "finish", 0.25, 900, 1000)]},
    {"kind": "wall", "name": "Stud partition 125", "external": False, "fire": "EI 60", "layers": [_l("Plasterboard", 25, "finish", 0.25, 900, 1000), _l("Metal stud and wool", 75, "structure", 0.06, 40, 1030), _l("Plasterboard", 25, "finish", 0.25, 900, 1000)]},
    {"kind": "wall", "name": "Block partition 130", "external": False, "fire": "EI 90", "layers": [_l("Plaster", 15, "finish", 0.57, 1300, 1000), _l("Concrete block", 100, "structure", 0.51, 1400, 1000), _l("Plaster", 15, "finish", 0.57, 1300, 1000)]},
    {"kind": "slab", "name": "Ground floor 370", "layers": [_l("Screed", 70, "finish", 1.4, 2000, 1000), _l("EPS insulation", 100, "insulation", 0.035, 20, 1450), _l("Concrete", 200, "structure", 2.0, 2400, 1000)]},
    {"kind": "slab", "name": "Concrete floor 270", "fire": "REI 90", "layers": [_l("Screed", 70, "finish", 1.4, 2000, 1000), _l("Concrete", 200, "structure", 2.0, 2400, 1000)]},
    {"kind": "roof", "name": "Tiled roof 280", "layers": [_l("Clay tiles", 40, "finish", 1.0, 2000, 800), _l("Mineral wool", 200, "insulation", 0.035, 30, 1030), _l("Timber boarding", 40, "structure", 0.13, 500, 1600)]},
    {"kind": "roof", "name": "Flat roof 430", "layers": [_l("Bitumen", 10, "membrane", 0.23, 1100, 1000), _l("PIR insulation", 200, "insulation", 0.023, 30, 1400), _l("Concrete", 220, "structure", 2.0, 2400, 1000)]},
    {"kind": "ceiling", "name": "Plasterboard 13", "thickness": 12.5, "material": "Plasterboard"},
    {"kind": "ceiling", "name": "Mineral tiles 600", "thickness": 20, "material": "Mineral tile", "tile": 600},
    {"kind": "door", "name": "Internal 900 x 2100", "width": 900, "height": 2100, "material": "Timber", "fire": "EI 30"},
    {"kind": "door", "name": "Entrance 1000 x 2200", "width": 1000, "height": 2200, "material": "Aluminium", "u_value": 1.3, "external": True},
    {"kind": "door", "name": "Double 1800 x 2100", "width": 1800, "height": 2100, "leaves": 2, "material": "Timber", "fire": "EI 30"},
    {"kind": "window", "name": "Window 1200 x 1200", "width": 1200, "height": 1200, "sill": 900, "material": "Timber", "u_value": 1.1, "shgc": 0.5, "vt": 0.7, "external": True},
    {"kind": "window", "name": "Window 1800 x 1500, two panes", "width": 1800, "height": 1500, "sill": 800, "cols": 2, "material": "Aluminium", "u_value": 1.2, "shgc": 0.5, "vt": 0.7, "external": True},
    {"kind": "column", "name": "Concrete 400 x 400", "profile": {"kind": "rect", "w": 400, "d": 400}, "material": "Concrete", "fire": "R 90"},
    {"kind": "beam", "name": "Concrete 300 x 500", "profile": {"kind": "rect", "w": 300, "d": 500}, "material": "Concrete", "fire": "R 90"},
    {"kind": "stair", "name": "Concrete stair 1200", "width": 1200, "going": 280, "waist": 180, "material": "Concrete"},
    {"kind": "railing", "name": "Balustrade 1000", "height": 1000, "spacing": 1200, "infill": "balusters", "material": "Steel"},
    {"kind": "curtain", "name": "Glazed wall 4 x 3", "rows": 3, "cols": 4, "mullion": 60, "material": "Aluminium"},
)


def starters(h: dict) -> list:
    have = {(t["kind"], t["name"].lower()) for t in h["types"].values()}
    return [add(h, dict(s))["id"] for s in STARTERS if (s["kind"], s["name"].lower()) not in have]
