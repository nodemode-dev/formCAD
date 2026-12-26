"""The plan of a storey as a place to draw in: what is seen, what can be picked and what a drag does."""
import math

from app.building import annotate as N
from app.building import authoring, holding, moving, ramps, rooms, shapes, walls
from app.building import drawings as D
from app.building import geometry as G
from app.building import model as M
from app.building import plandims, service
from app.building import sheets as SH

LINES = ("face", "centre", "left", "right")
TOUCH = 0.51


def _box(b, grow: float = 0.0) -> list:
    return [[b[0] - grow, b[1] - grow], [b[3] + grow, b[1] - grow], [b[3] + grow, b[4] + grow], [b[0] - grow, b[4] + grow]]


def _strip(a, b, t: float) -> list:
    u = walls._unit(a, b)
    n = (-u[1] * t / 2.0, u[0] * t / 2.0)
    return [[a[0] + n[0], a[1] + n[1]], [a[0] - n[0], a[1] - n[1]], [b[0] - n[0], b[1] - n[1]], [b[0] + n[0], b[1] + n[1]]]


def _pick(h: dict, sh, e: dict) -> dict | None:
    k = e["kind"]
    out = {"id": e["id"], "kind": k, "name": e["name"], "cls": G.IFC.get(k, "")}
    if k == "wall":
        out.update(rings=(sh.joins.get(e["id"]) or {"rings": [_strip(e["start"], e["end"], e["thickness"])]})["rings"], a=e["start"], b=e["end"], t=e["thickness"], bulge=e.get("bulge") or 0.0)
    elif e.get("host") and isinstance(e.get("at"), (int, float)) and e.get("width"):
        host = h["elements"].get(e["host"])
        if host is None:
            return None
        c, d, n, _ = walls.frame_at(host, e["at"], e["width"])
        a, b = ([c[i] + d[i] * e["width"] / 2.0 * s for i in (0, 1)] for s in (-1.0, 1.0))
        out.update(rings=[_strip(a, b, max(host["thickness"], 100.0))], a=a, b=b, host=host["id"], width=e["width"], swing=e.get("swing"), side=e.get("side"))
    elif k == "ramp":
        lay = ramps.layout(e, 0.0)
        out.update(rings=[_strip(p, p + u * run, e["width"]) for p, u, run, _, _ in lay["flights"]] + [[[float(c) for c in p] for p in ring] for ring, _ in lay["landings"]], at=e["start"])
    elif k in ("beam", "curtain", "separator"):
        out.update(rings=[_strip(e["start"], e["end"], 200.0)], a=e["start"], b=e["end"])
    elif k == "stair":
        out.update(rings=[[[float(p[0]), float(p[1])] for p in ring] for ring, _ in shapes.stair_layout(e, 0.0)["treads"]], at=e["start"])
    elif k == "railing" and e.get("path"):
        out.update(rings=[_strip(p, q, 150.0) for p, q in zip(e["path"], e["path"][1:]) if math.dist(p[:2], q[:2]) > 1.0])
    elif e.get("outline"):
        out.update(rings=[e["outline"]], holes=e.get("holes") or [], free=not e.get("bound") and not e.get("follow"))
        if k == "space":
            c = D._centroid(e["outline"])
            out.update(number=e.get("number") or "", at=c, area=rooms.measure(h, e)["area_m2"])
    elif isinstance(e.get("at"), (list, tuple)):
        b = sh.box(e)
        if b is None:
            return None
        out.update(rings=[_box(b)], at=list(e["at"][:2]))
    else:
        return None
    return out


def _slim(p: dict) -> dict:
    out = {k: v for k, v in p.items() if v is not None and v is not False and v != ""}
    for k in ("pts", "p", "c"):
        if k in out:
            v = out[k]
            out[k] = [round(v[0], 1), round(v[1], 1)] if k != "pts" else [[round(q[0], 1), round(q[1], 1)] for q in v]
    if "loops" in out:
        out["loops"] = [[[round(q[0], 1), round(q[1], 1)] for q in r] for r in out["loops"]]
    return out


def look(h: dict, storey: str, scale: float = 100.0, detail: str = "fine", cut: float = 1200.0, overall: bool = False, tags: bool = True) -> dict:
    v = {**SH.norm_view(h, SH.blank(), {"type": "plan", "storey": storey, "scale": scale, "detail": detail, "cut": cut, "dims": overall}), "tags": tags}
    try:
        prims, box = SH._body(h, v)
        prims = list(prims)
    except D.DrawingError:
        prims, box = [], None
        if h["grids"]:
            prims = D._grid_prims(h, [-1000.0, -1000.0, 11000.0, 9000.0], v["scale"])
            box = D._bbox(prims)
    s = v["scale"]
    dims = []
    for n in plandims.notes(h, storey):
        got = N.pieces(h, v, n)
        prims += got
        texts = [p for p in got if p["k"] == "t"]
        rows = plandims.spans(h, n, storey)
        dims.append({"id": n["id"], "locked": bool(n.get("held")), "lost": not rows, "dir": n["dir"], "refs": n["refs"],
                     "parts": [{"p": [round(c, 1) for c in t["p"]], "rot": t.get("rot", 0.0), "value": round(r["value"], 2), "a": r["a"], "b": r["b"]} for t, r in zip(texts, rows)]})
    if dims:
        box = D._bbox([p for p in prims if p["k"] != "t"])
    sh = D.shapes_of(h)
    numbers = service.numbers(h)
    picks = []
    for e in h["elements"].values():
        if e["storey"] == storey and M.visible(h, e) and e["kind"] not in ("rebar", "connection"):
            got = _pick(h, sh, e)
            if got:
                picks.append({**got, "n": numbers[e["id"]]})
    grids = [{"id": g["id"], "name": g["name"], "kind": g.get("kind") or "axis", "axis": g["axis"]} for g in h["grids"]]
    return {"storey": storey, "scale": s, "prims": [_slim(p) for p in prims], "picks": picks, "dims": dims, "grids": grids, "box": box}


def _ends_at(h: dict, w: dict, p) -> list:
    """The walls and their ends that meet at a place."""
    out = []
    for o in h["elements"].values():
        if o["kind"] in moving.LINES and o["storey"] == w["storey"] and (o["id"] == w["id"] or moving.joins(o, w)):
            for k in ("start", "end"):
                if math.dist(o[k], p) <= TOUCH * max(moving._thick(o), moving._thick(w)):
                    out.append((o["id"], k))
    return out


def drag(h: dict, eid: str, grip: str, to=None, by=None, joined: bool = True, copy: bool = False) -> dict:
    """What a grip does: the whole element, one end, one jamb or one corner goes to a place."""
    e = M.get(h, eid)
    if grip == "body":
        if e.get("host") and isinstance(e.get("at"), (int, float)):
            return _slide(h, e, M.pt(to, "to"))
        d = M.pt(by, "by")
        return moving.move(h, [eid], d[0], d[1], copy=copy, stretch=joined)
    q = M.pt(to, "to")
    if grip in ("start", "end") and e["kind"] in (*moving.LINES, "beam"):
        if e["kind"] == "beam":
            M.edit(h, eid, {grip: q})
            return {"moved": [eid]}
        was = {i: M.clone(o) for i, o in h["elements"].items() if o["kind"] == "wall" and o["storey"] == e["storey"]}
        ends = _ends_at(h, e, e[grip]) if joined else [(eid, grip)]
        if (eid, grip) not in ends:
            ends.append((eid, grip))
        for i, k in ends:
            M.edit(h, i, {k: q})
        _reach(h, was, {i for i, _ in ends})
        return {"moved": sorted({i for i, _ in ends})}
    if grip in ("left", "right") and e.get("host") and e.get("width"):
        host = M.get(h, e["host"])
        s = walls.nearest(host, q)[1]
        lo, hi = e["at"] - e["width"] / 2.0, e["at"] + e["width"] / 2.0
        lo, hi = (s, hi) if grip == "left" else (lo, s)
        if hi - lo < 100.0:
            raise M.BuildingError("An opening is at least 100 mm wide.")
        M.edit(h, eid, {"at": (lo + hi) / 2.0, "width": hi - lo})
        return {"moved": [eid]}
    if grip.startswith("v") and grip[1:].isdigit() and e.get("outline"):
        i = int(grip[1:])
        if i >= len(e["outline"]):
            raise M.BuildingError("%s has %d corners." % (eid, len(e["outline"])))
        M.edit(h, eid, {"outline": [q if k == i else p for k, p in enumerate(e["outline"])]})
        return {"moved": [eid]}
    raise M.BuildingError("A drag takes hold of the body, start, end, left, right or a corner v0, v1 and so on.")


def _reach(h: dict, was: dict, moved: set) -> None:
    """Walls that ran into a wall that turned still end on it."""
    for i in moved:
        old, new = was.get(i), h["elements"].get(i)
        if old is None or new is None or not moving._straight(new):
            continue
        for o in list(h["elements"].values()):
            if o["id"] in moved or o["id"] not in was or not moving.joins(o, new) or not moving._straight(o):
                continue
            for k in ("start", "end"):
                if moving._touches(o[k], old, TOUCH * max(moving._thick(o), moving._thick(old))) != (None,):
                    continue
                hit = walls._meet(new["start"], walls._unit(new["start"], new["end"]), o["start"], walls._unit(o["start"], o["end"]))
                if hit and moving._touches(hit, new, 1.0) and math.dist(hit, o["end" if k == "start" else "start"]) > 10.0:
                    M.edit(h, o["id"], {k: [round(hit[0], 4), round(hit[1], 4)]})


def _slide(h: dict, e: dict, q) -> dict:
    best = None
    host = M.get(h, e["host"])
    for w in h["elements"].values():
        if w["kind"] != "wall" or w["storey"] != host["storey"] or not M.visible(h, w):
            continue
        d, s, _ = walls.nearest(w, q)
        if w["id"] == host["id"]:
            d -= 600.0
        if walls.length(w) >= e["width"] and (best is None or d < best[0]):
            best = (d, w, s)
    if best is None:
        raise M.BuildingError("No wall here is long enough for the %s." % e["kind"])
    _, w, s = best
    L, half = walls.length(w), e["width"] / 2.0
    s = min(max(s, half), L - half)
    M.edit(h, e["id"], {"host": w["id"], "at": s} if w["id"] != host["id"] else {"at": s})
    return {"moved": [e["id"]], "host": w["id"]}


def _shifted(p, u, o: float) -> list:
    return [round(p[0] - u[1] * o, 4), round(p[1] + u[0] * o, 4)]


def wall(h: dict, raw: dict) -> dict:
    """A wall drawn along its middle or along its left or right face. With the wall before it, the corner between them closes."""
    raw = dict(raw)
    line, prev, first = str(raw.pop("line", "") or "centre"), raw.pop("prev", None), raw.pop("first", None)
    if line not in LINES[1:]:
        raise M.BuildingError("A wall is drawn along its centre, left or right face.")
    w = M.add(h, {**raw, "kind": "wall"})
    k = {"centre": 0.0, "left": -0.5, "right": 0.5}[line]
    if k:
        u = walls._unit(w["start"], w["end"])
        w = M.edit(h, w["id"], {"start": _shifted(w["start"], u, k * w["thickness"]), "end": _shifted(w["end"], u, k * w["thickness"])})
        for other, mine, theirs in ((prev, "start", "end"), (first, "end", "start")):
            o = h["elements"].get(str(other or ""))
            if o is None or o["id"] == w["id"] or o["kind"] != "wall":
                continue
            hit = walls._meet(w["start"], walls._unit(w["start"], w["end"]), o["start"], walls._unit(o["start"], o["end"]))
            if hit is None:
                continue
            hit = [round(hit[0], 4), round(hit[1], 4)]
            M.edit(h, o["id"], {theirs: hit})
            w = M.edit(h, w["id"], {mine: hit})
    return w


def box(h: dict, raw: dict) -> dict:
    """Four walls around a rectangle, their outer layer outside, and the room in them when it is asked for."""
    raw = dict(raw)
    a, b = M.pt(raw.pop("a", None), "a"), M.pt(raw.pop("b", None), "b")
    line, room = str(raw.pop("line", "") or "centre"), raw.pop("room", None)
    if line not in ("centre", "inner", "outer"):
        raise M.BuildingError("The rectangle gives the centre, the inner or the outer faces.")
    x0, x1, y0, y1 = min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1])
    if x1 - x0 < 100.0 or y1 - y0 < 100.0:
        raise M.BuildingError("The rectangle is at least 100 mm wide and deep.")
    ring = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    made: list = []
    side = {"centre": "centre", "outer": "right", "inner": "left"}[line]
    for i in range(4):
        made.append(wall(h, {**raw, "start": ring[i], "end": ring[(i + 1) % 4], "line": side, "prev": made[-1] if made else None, "first": made[0] if i == 3 else None})["id"])
    out = {"walls": made}
    if room is not None:
        try:
            out["rooms"] = [e["id"] for e in rooms.make_spaces(h, h["elements"][made[0]]["storey"], at=[(x0 + x1) / 2.0, (y0 + y1) / 2.0], name=str(room or ""))]
        except M.BuildingError:
            out["rooms"] = []
            holding.say(h, "The walls stand. No room was added, because there is one in their middle already.")
    return out


def flip(h: dict, ids: list, what: str = "") -> list:
    """Turns a door over: first the hinge, then the side, so that four presses come back to the start. A wall swaps its sides."""
    out = []
    for i in ids:
        e = M.get(h, str(i))
        if e["kind"] == "door":
            swing, side = e.get("swing") or "left", e.get("side") or "left"
            if swing not in ("left", "right"):
                raise M.BuildingError("This door does not swing.")
            hinge = what == "hinge" or (not what and (swing == "left") == (side == "left"))
            M.edit(h, e["id"], {"swing": "right" if swing == "left" else "left"} if hinge else {"side": "right" if side == "left" else "left"})
        elif e["kind"] == "wall":
            from app.building import cutting

            cutting.turn(h, [e["id"]])
        else:
            raise M.BuildingError("Doors and walls can be flipped.")
        out.append(e["id"])
    return out
