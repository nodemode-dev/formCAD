import math

from app.building import kinds, ramps, shapes, solids, walls
from app.building import model as M

FAR = 1000.0


def wall_near(h: dict, storey: str, p: list) -> tuple:
    best = None
    for w in h["elements"].values():
        if w["kind"] != "wall" or (storey and w["storey"] != storey) or not M.visible(h, w):
            continue
        d, s, side = walls.nearest(w, p)
        if best is None or d < best[0]:
            best = (d, w["id"], s, side)
    if best is None or best[0] > FAR:
        raise M.BuildingError("Click on a wall to place it.")
    return best[1], best[2], best[3]


def host_under(h: dict, kind: str, storey: str, p) -> str:
    hits = [e for e in h["elements"].values() if e["kind"] == kind and M.visible(h, e) and shapes.inside(p, e["outline"])]
    here = [e for e in hits if e["storey"] == storey] or hits
    if not here:
        raise M.BuildingError("There is no %s at that point." % kind)
    return min(here, key=lambda e: abs(M.base_z(h, e) - M.storey(h, storey or e["storey"])["elevation"]))["id"]


def resolve(h: dict, raw: dict) -> dict:
    raw = dict(raw)
    kind = raw.get("kind")
    storey = str(raw.get("storey") or "")
    if raw.get("grid"):
        a, b = raw.pop("grid")
        raw["at"] = M.grid_point(h, str(a), str(b))
    near = raw.pop("near", None)
    if kind == "opening" and raw.get("outline") and not raw.get("host") and raw.get("through"):
        ring = M.poly(raw["outline"], "outline")
        raw["host"] = host_under(h, str(raw.pop("through")), storey, (sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)))
    if near is None or raw.get("host"):
        return raw
    p = M.pt(near, "near")
    if kind in M.HOSTED or kind == "opening":
        raw["host"], raw["at"], side = wall_near(h, storey, p)
        if kind == "door" and "side" not in raw and side < 0:
            raw["side"] = "right"
    elif kind == "dormer":
        raw["host"], raw["at"] = host_under(h, "roof", storey, p), p
    elif kind == "railing":
        best = None
        for s in h["elements"].values():
            if s["kind"] not in ("stair", "ramp") or (storey and s["storey"] != storey):
                continue
            lay = (ramps.layout if s["kind"] == "ramp" else shapes.stair_layout)(s, 0.0)
            for side, line in lay["rails"].items():
                for a, b in zip(line, line[1:]):
                    L2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 or 1.0
                    u = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / L2))
                    d = math.dist(p, (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u))
                    if best is None or d < best[0]:
                        best = (d, s["id"], side)
        if best is None or best[0] > FAR * 1.5:
            raise M.BuildingError("Click near the side of a stair or a ramp to place its railing.")
        raw["host"], raw["side"] = best[1], best[2]
    return raw


def _spots(w: dict) -> list:
    """Points along the middle and just inside both faces of a wall: a roof drawn to the axis of a wall lies over half of it."""
    L, o = walls.length(w), max(w["thickness"] / 2.0 - 2.0, 0.0)
    out = []
    for k in (0.015, 0.03, *(i / 10.0 for i in range(1, 10)), 0.97, 0.985):
        c, _, n = walls.at(w, L * k)
        out += [(c[0] + n[0] * s, c[1] + n[1] * s) for s in (0.0, o, -o)]
    return out


def attach(h: dict, ids: list, target: str = "", end: str = "top") -> dict:
    if end not in ("top", "base"):
        raise M.BuildingError("A wall is attached at its top or its base.")
    done, missed = [], []
    for i in ids:
        w = M.get(h, str(i))
        if w["kind"] != "wall":
            continue
        t = target
        if not t:
            spots = _spots(w)
            z = M.base_z(h, w)
            found = []
            for e in h["elements"].values():
                if e["kind"] in kinds.SPANNING and e["kind"] != "ceiling" and M.visible(h, e):
                    ze = M.base_z(h, e)
                    over = sum(shapes.inside(p, e["outline"]) for p in spots) if ((ze > z + 500.0) if end == "top" else (ze <= z + 1.0)) else 0
                    if over:
                        found.append((over < len(spots) // 4, abs(ze - z), 0 if e["kind"] == "roof" else 1, e["id"]))
            if not found:
                missed.append(w["id"])
                continue
            t = min(found)[3]
        M.edit(h, w["id"], {"attach": {**(w.get("attach") or {}), end: t}})
        done.append(w["id"])
    if not done:
        raise M.BuildingError("Nothing to attach: there is no roof or slab over these walls." if end == "top" else "Nothing to attach: there is no slab under these walls.")
    return {"attached": done, "missed": missed}


def detach(h: dict, ids: list) -> list:
    out = []
    for i in ids:
        w = M.get(h, str(i))
        if w.pop("attach", None):
            out.append(w["id"])
    return out


def stair_opening(h: dict, sid: str, headroom=2000.0, gap=0.0) -> dict:
    e = M.get(h, sid)
    if e["kind"] not in ("stair", "ramp"):
        raise M.BuildingError("%s is not a stair or a ramp." % sid)
    label = "%s %s" % (e["kind"].capitalize(), sid)
    z0 = M.base_z(h, e)
    top = z0 + e["rise"]
    made = []
    for s in list(h["elements"].values()):
        if s["kind"] not in ("slab", "ceiling") or not M.visible(h, s):
            continue
        zs = M.base_z(h, s) + (s["height"] if s["kind"] == "ceiling" else -s["thickness"])
        if not z0 + 500.0 < zs < top + 1.0:
            continue
        try:
            ring = shapes.stair_well(h, e, zs, M.num(headroom, "headroom", 0, 10000), M.num(gap, "gap", 0, 2000))
        except M.BuildingError:
            continue
        if not any(shapes.inside(p, s["outline"]) for p in ring):
            continue
        old = next((o for o in h["elements"].values() if o["kind"] == "opening" and o.get("host") == s["id"] and o["name"] == label), None)
        if old:
            made.append(M.edit(h, old["id"], {"outline": ring})["id"])
        else:
            made.append(M.add(h, {"kind": "opening", "host": s["id"], "outline": ring, "name": label})["id"])
    if not made:
        raise M.BuildingError("No slab lies between the foot and the top of this %s." % e["kind"])
    return {"openings": made}


def ceiling_from_space(h: dict, sid: str, raw: dict) -> dict:
    s = M.get(h, sid)
    if s["kind"] != "space":
        raise M.BuildingError("%s is not a room." % sid)
    from app.building import edges

    def ring(q: list) -> dict:
        got = edges.along(h, q, s["storey"]) if s.get("follow") else None
        return {"outline": got[0], "bound": got[1]} if got else {"outline": q}

    e = M.add(h, {**raw, "kind": "ceiling", "storey": s["storey"], **ring(s["outline"]), "name": raw.get("name") or "Ceiling %s" % (s.get("number") or s["name"])})
    for q in s.get("holes") or []:
        M.add(h, {"kind": "opening", "host": e["id"], **ring(q)})
    return e


def edges_of(h: dict, rid: str) -> list:
    r = M.get(h, rid)
    if r["kind"] != "roof":
        raise M.BuildingError("%s is not a roof." % rid)
    sl = shapes.slopes(r)
    ring = r["outline"]
    return [{"edge": i, "start": ring[i], "end": ring[(i + 1) % len(ring)], "length": round(math.dist(ring[i], ring[(i + 1) % len(ring)]), 1), "slope": s, "gable": s is None} for i, s in enumerate(sl)]


def wall_view(h: dict, wid: str) -> dict:
    w = M.get(h, wid)
    if w["kind"] != "wall":
        raise M.BuildingError("%s is not a wall." % wid)
    L = walls.length(w)
    z = M.base_z(h, w)
    H = M.top_z(h, w, w["height"]) - z
    sh = solids.Shapes(h)
    b = sh.box(w)
    holes = [{"id": o["id"], "kind": o["kind"], "ring": [[o["at"] + p[0], o["sill"] + p[1]] for p in shapes.opening_ring(o)]} for o in sh.hosted.get(wid, []) if "at" in o]
    return {"id": wid, "length": L, "height": H, "top": (b[5] - z) if b else H, "shape": w.get("shape") or [[0.0, 0.0], [L, 0.0], [L, H], [0.0, H]], "edited": bool(w.get("shape")), "openings": holes, "attached": w.get("attach") or {}}
