"""Splitting, trimming, turning and lengthening walls."""
import math

from app.building import edges, holding, identity, moving, walls
from app.building import model as M

SHORT = 10.0
DROP = ("id", "guid", "grid", "seq", "history", "name")


def _wall(h: dict, wid: str) -> dict:
    w = M.get(h, str(wid))
    if w["kind"] != "wall":
        raise M.BuildingError("%s is not a wall." % wid)
    return w


def _bend(w: dict) -> float:
    return float(w.get("bulge") or 0.0)


def split(h: dict, wid: str, near) -> dict:
    """Cuts one wall into two at the place next to a point; its doors and windows go to the part they stand in."""
    w = _wall(h, wid)
    p = M.pt(near, "point")
    L = walls.length(w)
    s = walls.nearest(w, p)[1]
    if not SHORT < s < L - SHORT:
        raise M.BuildingError("Click on the wall between its ends to split it.")
    if w.get("shape"):
        raise M.BuildingError("%s has a profile of its own. Make it a plain wall again before you split it." % w["id"])
    kids = [c for c in h["elements"].values() if c.get("host") == w["id"] and isinstance(c.get("at"), (int, float)) and c.get("width")]
    for c in kids:
        if abs(c["at"] - s) < c["width"] / 2.0 - 1e-6:
            raise M.BuildingError("The %s stands where you split. Split beside it." % holding.name_of(c))
    b = _bend(w)
    part = {"bulge": 0.0}, {"bulge": 0.0}
    _, u, _ = walls.at(w, s)
    if abs(b) < 1e-9:
        k = s / L
        cut = [w["start"][i] + (w["end"][i] - w["start"][i]) * k for i in (0, 1)]
    else:
        k = s / L
        turn = 4.0 * math.atan(b)
        chord = math.dist(w["start"], w["end"])
        r = chord / (2.0 * math.sin(abs(turn) / 2.0))
        c = 2.0 * r * math.sin(abs(turn) * k / 2.0)
        a0 = math.atan2(w["end"][1] - w["start"][1], w["end"][0] - w["start"][0]) - turn / 2.0 + turn * k / 2.0
        cut = [w["start"][0] + c * math.cos(a0), w["start"][1] + c * math.sin(a0)]
        part = {"bulge": math.tan(turn * k / 4.0)}, {"bulge": math.tan(turn * (1.0 - k) / 4.0)}
    cut = [round(x, 4) for x in cut]
    two = M.add(h, identity.fresh({**{k: v for k, v in M.clone(w).items() if k not in DROP}, "start": cut, "end": w["end"], **part[1]}))
    for k in M.KEPT:
        if k != "grid" and w.get(k):
            two[k] = M.clone(w[k])
    for c in kids:
        if c["at"] > s:
            M.renew(h, c["id"], {**c, "host": two["id"], "at": c["at"] - s})
    M.renew(h, w["id"], {**{k: v for k, v in w.items() if k != "grid"}, "end": cut, **part[0]})
    for c in kids:
        if c["at"] < s:
            M.renew(h, c["id"], c)
    edges.parted(h, w["id"], two["id"], cut, u)
    return {"walls": [w["id"], two["id"]], "at": cut}


def _cut_to(h: dict, w: dict, pick, hit) -> dict:
    a, u = w["start"], walls._unit(w["start"], w["end"])
    s, k = ((x[0] - a[0]) * u[0] + (x[1] - a[1]) * u[1] for x in (hit, pick))
    if abs(k - s) < 1e-6:
        k = math.dist(w["start"], w["end"]) / 2.0
    first = k < s
    new = {"end": hit} if first else {"start": hit}
    if math.dist(w["start"] if first else w["end"], hit) < SHORT:
        raise M.BuildingError("Nothing would be left of %s. Click on the part that stays." % w["id"])
    for c in h["elements"].values():
        if c.get("host") == w["id"] and isinstance(c.get("at"), (int, float)) and c.get("width"):
            if (c["at"] - s) * (1.0 if first else -1.0) > -1e-6:
                raise M.BuildingError("The %s stands in the part that would be cut off. Move or delete it first." % holding.name_of(c))
    return new


def trim(h: dict, one: str, near, two: str, near2, both: bool = True) -> dict:
    """Shortens or lengthens straight walls so that they meet; each keeps the part next to its point."""
    a, b = _wall(h, one), _wall(h, two)
    if a["id"] == b["id"]:
        raise M.BuildingError("Pick two different walls.")
    if abs(_bend(a)) > 1e-9 or (both and abs(_bend(b)) > 1e-9):
        raise M.BuildingError("Only straight walls are trimmed. Move the end of a curved wall instead.")
    if a["storey"] != b["storey"]:
        raise M.BuildingError("Pick walls of one storey.")
    p, q = M.pt(near, "point"), M.pt(near2, "point")
    u = walls._unit(a["start"], a["end"])
    if abs(_bend(b)) > 1e-9:
        line = walls.axis(b)
        hits = []
        for x, y in zip(line, line[1:]):
            hit = walls._meet(a["start"], u, x, walls._unit(x, y))
            if hit and -1.0 <= (hit[0] - x[0]) * walls._unit(x, y)[0] + (hit[1] - x[1]) * walls._unit(x, y)[1] <= math.dist(x, y) + 1.0:
                hits.append(hit)
        hit = min(hits, key=lambda x: math.dist(x, q), default=None)
    else:
        hit = walls._meet(a["start"], u, b["start"], walls._unit(b["start"], b["end"]))
    if hit is None:
        raise M.BuildingError("These walls run side by side and never meet.")
    hit = [round(hit[0], 4), round(hit[1], 4)]
    new = {a["id"]: _cut_to(h, a, p, hit)}
    if both:
        new[b["id"]] = _cut_to(h, b, q, hit)
    for wid, v in new.items():
        M.edit(h, wid, v)
    return {"walls": list(new), "at": hit}


def turn(h: dict, ids: list) -> list:
    """Swaps the two sides of walls, so that the outer layer comes to the other side. Doors and windows stay as they are."""
    out = []
    for i in ids:
        w = _wall(h, i)
        M.edit(h, w["id"], {"start": w["end"], "end": w["start"], "bulge": -_bend(w)})
        out.append(w["id"])
    if not out:
        raise M.BuildingError("Pick walls to turn.")
    return out


def lengthen(h: dict, wid: str, length, end: str = "end") -> dict:
    """Gives a straight wall its length. The wall that meets the moving end goes along, so the corner stays closed."""
    w = M.get(h, str(wid))
    if w["kind"] not in ("wall", "curtain"):
        raise M.BuildingError("%s is not a wall." % wid)
    if abs(_bend(w)) > 1e-9:
        raise M.BuildingError("A curved wall has no typed length. Move its ends instead.")
    if end not in ("start", "end"):
        raise M.BuildingError("A wall grows at its start or its end.")
    L = M.num(length, "length", 1.0, 1e7)
    u = walls._unit(w["start"], w["end"]) if end == "end" else walls._unit(w["end"], w["start"])
    d = L - math.dist(w["start"], w["end"])
    if abs(d) < 1e-6:
        return {"moved": [], "stretched": []}
    dx, dy = u[0] * d, u[1] * d
    for o in list(h["elements"].values()):
        if o["id"] == w["id"] or not moving.joins(o, w) or min(math.dist(w[end], o["start"]), math.dist(w[end], o["end"])) > 0.51 * max(edges.thick(o), edges.thick(w)):
            continue
        v = walls._unit(o["start"], o["end"])
        if abs(u[0] * v[1] - u[1] * v[0]) > 0.02 and abs(_bend(o)) < 1e-9:
            got = moving.move(h, [o["id"]], dx, dy)
            if abs(math.dist(M.get(h, w["id"])["start"], M.get(h, w["id"])["end"]) - L) < 0.01:
                return got
            break
    w = M.get(h, w["id"])
    other = w["start"] if end == "end" else w["end"]
    M.edit(h, w["id"], {end: [round(other[0] + u[0] * L, 4), round(other[1] + u[1] * L, 4)]})
    return {"moved": [w["id"]], "stretched": []}
