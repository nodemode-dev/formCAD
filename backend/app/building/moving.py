import math

from app.building import forms, holding, identity, walls
from app.building import model as M


def move(h: dict, ids: list, dx, dy, copy: bool = False, stretch: bool = True) -> dict:
    dx, dy = M.num(dx, "dx"), M.num(dy, "dy")
    picked = [M.get(h, str(i)) for i in ids]
    if copy:
        made = []
        mapping: dict = {}
        for e in sorted(picked, key=lambda x: (bool(x.get("host")), bool(x.get("bound")))):
            raw = {k: v for k, v in M.clone(e).items() if k not in ("id", "guid", "grid", "seq", "history")}
            if raw.get("name") == "%s %s" % (e["kind"].capitalize(), e["id"]):
                raw["name"] = ""
            if e.get("host") and e["host"] in mapping:
                raw["host"] = mapping[e["host"]]
            if e.get("bound"):
                raw["bound"] = [{**r, "w": mapping[r["w"]]} if r and r["w"] in mapping else None for r in e["bound"]]
            n = M.add(h, _shifted(h, identity.fresh(raw), dx, dy, e.get("host") in mapping))
            fab = {k: v for k, v in (raw.get("fab") or {}).items() if k not in ("set", "assembly")}
            if fab and e["kind"] in ("column", "beam"):
                n["fab"] = fab
            mapping[e["id"]] = n["id"]
            made.append(n["id"])
        for e in [x for x in list(h["elements"].values()) if x.get("host") in mapping and x["id"] not in mapping and x["id"] not in made]:
            made.append(M.add(h, _shifted(h, identity.fresh({**{k: v for k, v in M.clone(e).items() if k not in ("id", "guid", "seq", "history")}, "host": mapping[e["host"]]}), dx, dy, True))["id"])
        return {"made": made}
    moving = {e["id"] for e in picked}
    ends = _joined(h, picked, moving, dx, dy) if stretch else {}
    if ends and all(e["kind"] in LINES for e in picked) and all(math.dist(ends.get(e["id"], {}).get(k) or _by(e[k], dx, dy), e[k]) < 1e-3 for e in picked for k in ("start", "end")) and math.hypot(dx, dy) > 1e-3:
        raise M.BuildingError("Both ends of %s meet other walls, so it cannot slide along itself. Move the walls it meets, or switch off Keep walls joined." % picked[0]["id"])
    done = []
    for e in picked:
        if e.get("host") in moving:
            continue
        new = {**_shifted(h, e, dx, dy), **ends.get(e["id"], {})}
        if e.get("bound") and not all(r is None or r["w"] in moving for r in e["bound"]):
            new["bound"] = None
            holding.say(h, "The %s no longer follows its walls, because you moved it without them." % holding.name_of(e))
        _still(e, new)
        change = {k: v for k, v in new.items() if v != e.get(k)}
        if "outline" in change:
            change["bound"] = new.get("bound")
            for c in [c for c in h["elements"].values() if c.get("host") == e["id"] and c["kind"] in ("opening", "dormer")]:
                h["elements"][c["id"]] = {**_shifted(h, c, dx, dy), "bound": None}
        M.edit(h, e["id"], change)
        _regrid(h, e["id"])
        done.append(e["id"])
    rest = [i for i in ends if i not in moving]
    for i in rest:
        _still(M.get(h, i), {**M.get(h, i), **ends[i]})
        M.edit(h, i, ends[i])
        _regrid(h, i)
    return {"moved": done, "stretched": sorted(rest)}


def _regrid(h: dict, eid: str) -> None:
    """An element tied to a grid line keeps its new distance from it; one tied to a crossing lets go."""
    from app.building import authoring

    e = M.get(h, eid)
    g = e.get("grid")
    if g:
        e.pop("grid")
        if not g.get("cross"):
            authoring.bind(h, eid, g["names"])


LINES = ("wall", "curtain", "separator")


def _by(p, dx: float, dy: float) -> list:
    return [round(p[0] + dx, 4), round(p[1] + dy, 4)]


def _thick(w: dict) -> float:
    return float(w.get("thickness") or 150.0)


def _straight(w: dict) -> bool:
    return abs(float(w.get("bulge") or 0.0)) < 1e-9


def joins(o: dict, w: dict) -> bool:
    return o["kind"] in LINES and o["id"] != w["id"] and o["storey"] == w["storey"] and not o.get("unjoined") and not w.get("unjoined") and (o.get("option") or None) in (None, w.get("option"))


def _touches(q, w: dict, reach: float) -> tuple | None:
    """How a point sits on a wall: at which end (0 or 1), or None for along it."""
    for k, e in ((0, "start"), (1, "end")):
        if math.dist(q, w[e]) <= reach:
            return (k,)
    if _straight(w):
        u = walls._unit(w["start"], w["end"])
        s = (q[0] - w["start"][0]) * u[0] + (q[1] - w["start"][1]) * u[1]
        gap = abs((q[0] - w["start"][0]) * -u[1] + (q[1] - w["start"][1]) * u[0])
        t = _thick(w)
        return (None,) if gap <= reach and -t <= s <= math.dist(w["start"], w["end"]) + t else None
    return (None,) if walls.nearest(w, q)[0] <= reach else None


def _line(w: dict) -> tuple:
    return w["start"], walls._unit(w["start"], w["end"])


def _joined(h: dict, picked: list, moving: set, dx: float, dy: float) -> dict:
    """New ends that keep corners and T-joints closed, for the moved walls and for those that meet them."""
    ends: dict = {}
    for w in [e for e in picked if e["kind"] in LINES]:
        near = [o for o in h["elements"].values() if o["id"] not in moving and joins(o, w)]
        if _straight(w):
            for k in ("start", "end"):
                best = None
                for o in near:
                    if not _straight(o):
                        continue
                    on = _touches(w[k], o, max(_thick(w), _thick(o)) * 0.51)
                    hit = on and walls._meet(_by(w["start"], dx, dy), _line(w)[1], *_line(o))
                    if hit and (best is None or (on[0] is not None and best[0] is None)):
                        best = (on[0], hit)
                if best:
                    ends.setdefault(w["id"], {})[k] = [round(best[1][0], 4), round(best[1][1], 4)]
        for o in near:
            for k, other in (("start", "end"), ("end", "start")):
                on = _touches(o[k], w, max(_thick(w), _thick(o)) * 0.51)
                if on is None:
                    continue
                corner = "end" if on[0] else "start"
                new = None
                if _straight(o) and _straight(w):
                    new = walls._meet(_by(w["start"], dx, dy), _line(w)[1], *_line(o))
                    if new is None:
                        u = _line(w)[1]
                        if abs(dx * -u[1] + dy * u[0]) > 1.0:
                            holding.say(h, "%s runs on in line with %s and stays where it is." % (o["id"], w["id"]))
                            continue
                elif _straight(o) and on[0] is None:
                    v = _line(o)[1]
                    line = [_by(p, dx, dy) for p in walls.axis(w)]
                    hits = [x for a, b in zip(line, line[1:]) for x in [walls._meet(o[other], v, a, walls._unit(a, b))] if x and math.dist(a, x) + math.dist(x, b) < math.dist(a, b) + 1.0]
                    new = min(hits, key=lambda x: math.dist(x, o[k]), default=None)
                elif on[0] is not None:
                    to = ends.get(w["id"], {}).get(corner) or _by(w[corner], dx, dy)
                    new = (o[k][0] + to[0] - w[corner][0], o[k][1] + to[1] - w[corner][1])
                new = new or _by(o[k], dx, dy)
                ends.setdefault(o["id"], {})[k] = [round(new[0], 4), round(new[1], 4)]
    return ends


def _still(old: dict, new: dict) -> None:
    if old["kind"] not in LINES:
        return
    u, v = walls._unit(old["start"], old["end"]), walls._unit(new["start"], new["end"])
    if math.dist(new["start"], new["end"]) < 10.0 or u[0] * v[0] + u[1] * v[1] <= 0.0:
        raise M.BuildingError("%s would vanish or turn round. Move less far, or delete it first." % old["id"])


def _shifted(h: dict, e: dict, dx: float, dy: float, riding: bool = False) -> dict:
    out = dict(e)
    host = h["elements"].get(e.get("host") or "")
    if host is not None and host["kind"] == "wall" and "at" in e and not isinstance(e["at"], list):
        if not riding:
            c, d, _ = walls.at(host, e["at"])
            out["at"] = walls.nearest(host, (c[0] + dx, c[1] + dy))[1]
        return out
    for k in ("start", "end", "at"):
        if isinstance(e.get(k), (list, tuple)):
            out[k] = [round(e[k][0] + dx, 4), round(e[k][1] + dy, 4)]
    for k in ("outline", "path"):
        if e.get(k):
            out[k] = [[round(p[0] + dx, 4), round(p[1] + dy, 4), *p[2:]] for p in e[k]]
    if e.get("holes"):
        out["holes"] = [[[p[0] + dx, p[1] + dy] for p in r] for r in e["holes"]]
    if e.get("follow"):
        out["follow"] = [e["follow"][0] + dx, e["follow"][1] + dy]
    if e.get("mesh"):
        out["mesh"] = forms.moved(e["mesh"], dx, dy)
        out.pop("wrapped", None)
    if e.get("bars"):
        out["bars"] = [[[p[0] + dx, p[1] + dy, p[2]] for p in b] for b in e["bars"]]
    out.pop("grid", None)
    return out
