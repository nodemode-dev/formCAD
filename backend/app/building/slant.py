"""Walls that lean. A wall leans about its foot, to its left when the angle is positive; the walls that meet it are cut to it."""
import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import walls

LEAST = 0.05
MOST = 45.0


def of(e: dict) -> float:
    return math.tan(math.radians(float(e.get("slant") or 0.0)))


def take(raw: dict, e: dict) -> None:
    a = M.num(raw.get("slant") or 0.0, "slant", -MOST, MOST)
    if abs(a) < LEAST:
        return
    if abs(e["bulge"]) > 1e-9:
        raise M.BuildingError("A curved wall stands upright; only a straight wall leans.")
    if e.get("shape"):
        raise M.BuildingError("A wall with a profile of its own stands upright. Make it a plain wall first, then let it lean.")
    e["slant"] = a


def _across(e: dict) -> tuple:
    u = walls._unit(e["start"], e["end"])
    return -u[1], u[0]


def thick(e: dict) -> dict:
    """The wall as a level cut shows it: a leaning wall is thicker there."""
    if not e.get("slant"):
        return e
    k = 1.0 / math.cos(math.radians(e["slant"]))
    return {**e, "thickness": e["thickness"] * k, "layers": [{**l, "thickness": l["thickness"] * k} for l in e.get("layers") or []]}


def _moved(h: dict, group: list, z: float) -> list:
    """The walls of a storey as a level cut at this height finds them, corners and T-joints closed."""
    from app.building import moving

    now = {e["id"]: thick(e) for e in group}
    for e in group:
        if not e.get("slant"):
            continue
        d, n = (z - M.base_z(h, e)) * of(e), _across(e)
        ends = moving._joined({"elements": now, "options": h["options"]}, [now[e["id"]]], {e["id"]}, n[0] * d, n[1] * d)
        for i in {e["id"], *ends}:
            w = now[i]
            new = {k: ends.get(i, {}).get(k) or (moving._by(w[k], n[0] * d, n[1] * d) if i == e["id"] else w[k]) for k in ("start", "end")}
            if math.dist(new["start"], new["end"]) > 1.0:
                now[i] = {**w, **new}
    return list(now.values())


def network(h: dict, found: list) -> tuple:
    """The joints of all walls and, for walls that lean or meet one that leans, their outlines at two heights."""
    joins = walls.network(found)
    lean: dict = {}
    if not any(e.get("slant") for e in found):
        return joins, lean
    floors: dict = {}
    for e in found:
        floors.setdefault(e["storey"], []).append(e)
    for sid, group in floors.items():
        if not any(e.get("slant") for e in group):
            continue
        z0 = M.storey(h, sid)["elevation"]
        z1 = z0 + max(1000.0, M.storey(h, sid)["height"])
        low, high, cut = (walls.network(_moved(h, group, z)) for z in (z0, z1, z0 + 1200.0))
        for e in group:
            i = e["id"]
            if low[i] is high[i]:
                continue
            pair = _pairs(low[i]["rings"], high[i]["rings"])
            if pair is None:
                n = _across(e)
                pair = [(r, [(p[0] + n[0] * (z1 - z0) * of(e), p[1] + n[1] * (z1 - z0) * of(e)) for p in r]) for r in low[i]["rings"]]
            if any(math.dist(p, q) > 1e-3 for a, b in pair for p, q in zip(a, b)):
                lean[i] = {"z": (z0, z1), "rings": pair}
                joins[i] = cut[i]
    return joins, lean


def _pairs(low: list, high: list) -> list | None:
    if len(low) != len(high) or any(len(a) != len(b) for a, b in zip(low, high)):
        return None
    out = []
    for a, b in zip(low, high):
        n, c, d = len(a), np.asarray(a, float), np.asarray(b, float)
        c0, d0 = c - c.mean(axis=0), d - d.mean(axis=0)
        k = min(range(n), key=lambda k: float(np.abs(np.roll(d0, -k, axis=0) - c0).sum()))
        out.append((a, [tuple(p) for p in np.roll(d, -k, axis=0).tolist()]))
    return out


def body(lean: dict, a: float, b: float):
    """The leaning wall between two heights."""
    if b - a <= 1e-6:
        return mf.Manifold()
    z0, z1 = lean["z"]
    parts = []
    for low, high in lean["rings"]:
        p, q = np.asarray(low, float), np.asarray(high, float)
        at = [p + (q - p) * (z - z0) / (z1 - z0) for z in (a, b)]
        if M.area(at[0].tolist()) < 0:
            at = [x[::-1] for x in at]
        n = len(p)
        flat = np.asarray(mf.triangulate([at[0]]), np.int64)
        side = [[i, (i + 1) % n, n + (i + 1) % n] for i in range(n)] + [[i, n + (i + 1) % n, n + i] for i in range(n)]
        v = np.vstack([np.column_stack([x, np.full(n, z)]) for x, z in zip(at, (a, b))])
        t = np.vstack([flat[:, ::-1], flat + n, side])
        parts.append(mf.Manifold(mf.Mesh64(v, t.astype(np.uint64))))
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add)


def along(host: dict, z: float, s):
    """A door, window or opening leans with its wall."""
    k = of(host)
    if not k:
        return s
    n = _across(host)
    return s.transform(np.array([[1.0, 0.0, n[0] * k, -n[0] * k * z], [0.0, 1.0, n[1] * k, -n[1] * k * z], [0.0, 0.0, 1.0, 0.0]]))
