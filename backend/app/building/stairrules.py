"""Whether a stair is comfortable and safe to walk by a chosen set of limits. It warns and never forbids."""
import math

import manifold3d as mf

from app.building import model as M
from app.building import shapes, solids

DEFAULT = "usual"
RULES = {
    "usual": {"name": "Usual limits", "riser": (130, 190), "going": (240, None), "step": (590, 650), "headroom": 2000},
    "din-home": {"name": "Germany, DIN 18065, homes", "riser": (140, 200), "going": (230, 370), "step": (590, 650), "headroom": 2000},
    "din": {"name": "Germany, DIN 18065, other buildings", "riser": (140, 190), "going": (260, 370), "step": (590, 650), "headroom": 2000},
    "uk-private": {"name": "England, Approved Document K, private", "riser": (150, 220), "going": (220, 300), "step": (550, 700), "headroom": 2000},
    "uk": {"name": "England, Approved Document K, general access", "riser": (150, 170), "going": (250, 400), "step": (550, 700), "headroom": 2000},
    "irc": {"name": "USA, IRC, homes", "riser": (None, 196.9), "going": (254, None), "step": None, "headroom": 2032},
    "ibc": {"name": "USA, IBC, other buildings", "riser": (101.6, 177.8), "going": (279.4, None), "step": None, "headroom": 2032},
}
ABOVE = ("slab", "ceiling", "roof", "beam", "stair")
SAME = 5.0


def rule_of(h: dict) -> str:
    r = h.get("stair_rule")
    return r if r in RULES else DEFAULT


def choose(h: dict, rule: str) -> str:
    if rule not in RULES:
        raise M.BuildingError("The stair limits are one of %s." % ", ".join(RULES))
    h["stair_rule"] = rule
    return rule


def _mm(x: float) -> str:
    return "%g" % round(x, 1)


def _outside(what: str, x: float, lim: tuple) -> list:
    lo, hi = lim
    if hi is not None and x > hi + 0.05:
        return ["%s %s mm, more than %s mm." % (what, _mm(x), _mm(hi))]
    if lo is not None and x < lo - 0.05:
        return ["%s %s mm, less than %s mm." % (what, _mm(x), _mm(lo))]
    return []


def goings(e: dict) -> list:
    """The going of the straight steps and, for winders, along the middle of the stair."""
    out = [float(e["going"])]
    if e.get("shape") in ("winder", "uwinder"):
        out.append(math.pi / 2.0 * (e["width"] / 2.0) / int(e.get("winders") or 3))
    return out


def steps(h: dict, e: dict) -> list:
    """Riser, going, step length and equal risers."""
    r = RULES[rule_of(h)]
    riser = e["rise"] / e["risers"]
    out = _outside("The risers are", riser, r["riser"])
    for i, g in enumerate(goings(e)):
        where = "The goings of the winders are" if i else "The goings are"
        out += _outside(where, g, r["going"])
        if r["step"] and not i:
            out += _outside("Two risers and a going are", 2.0 * riser + g, r["step"])
    z = M.base_z(h, e)
    top = z + e["rise"]
    levels = [s["elevation"] for s in h["storeys"] if s["elevation"] > z + 500.0]
    near = min(levels, key=lambda v: abs(v - top), default=None)
    if near is not None and SAME < abs(near - top) < 1.5 * riser:
        out.append("The risers are not equal: the last one to the floor above is %s mm, the others %s mm." % (_mm(riser + near - top), _mm(riser)))
    return out


def headroom(h: dict, e: dict, most: float, sh: "solids.Shapes | None" = None) -> float | None:
    """The least clear height over the treads, or None when nothing is nearer than the limit."""
    sh = sh or solids.Shapes(h)
    z = M.base_z(h, e)
    lay = shapes.stair_layout(e, z)
    parts = [(ring, top) for ring, top in lay["treads"]]
    if not parts:
        return None
    foot = [min(p[0] for r, _ in parts for p in r), min(p[1] for r, _ in parts for p in r), max(p[0] for r, _ in parts for p in r), max(p[1] for r, _ in parts for p in r)]
    over = []
    for o in h["elements"].values():
        if o["id"] == e["id"] or o["kind"] not in ABOVE or not M.visible(h, o):
            continue
        s = sh.solid(o)
        if isinstance(s, tuple) or s.is_empty():
            continue
        b = s.bounding_box()
        if b[0] < foot[2] and b[3] > foot[0] and b[1] < foot[3] and b[4] > foot[1] and b[5] > z + 1.0 and b[2] < z + e["rise"] + most:
            over.append(s)
    if not over:
        return None
    whole = mf.Manifold.batch_boolean(over, mf.OpType.Add)
    best = None
    for ring, top in parts:
        hit = shapes.prism([(float(p[0]), float(p[1])) for p in ring], top + 1.0, top + most) ^ whole
        if not hit.is_empty() and hit.volume() > 1.0e4:
            free = hit.bounding_box()[2] - top
            best = free if best is None else min(best, free)
    return None if best is None else round(best, 1) if best > 1.5 else 0.0


def warnings(h: dict, e: dict, sh: "solids.Shapes | None" = None) -> list:
    out = steps(h, e)
    most = float(RULES[rule_of(h)]["headroom"])
    free = headroom(h, e, most, sh)
    if free is not None:
        out.append("The headroom is %s mm, less than %s mm. Cut the slab above or move the stair." % (_mm(free), _mm(most)))
    return out


def report(h: dict, sid: str) -> dict:
    e = M.get(h, sid)
    if e["kind"] != "stair":
        raise M.BuildingError("%s is not a stair." % sid)
    riser = e["rise"] / e["risers"]
    return {"id": sid, "rule": rule_of(h), "riser": round(riser, 1), "going": round(e["going"], 1), "step": round(2.0 * riser + e["going"], 1), "warnings": warnings(h, e)}


def rows() -> list:
    return [[k, v["name"]] for k, v in RULES.items()]
