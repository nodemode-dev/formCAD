"""Ramps: flights with a constant slope and level landings, their layout, solid, railings and limits."""
import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import shapes

SHAPES = ("straight", "l", "u", "zigzag")
ADA = {"slope": 100.0 / 12.0, "rise": 762.0, "landing": 1525.0, "width": 915.0}
MOST = 60
BITE = 0.01


def normal(h: dict, raw: dict, e: dict) -> None:
    e["start"] = M.pt(raw.get("start"), "start")
    e["direction"] = M.num(raw.get("direction", 0.0), "direction", -360, 360)
    e["width"] = M.num(raw.get("width", 1200), "width", 300, 2e4)
    e["rise"] = M.num(raw.get("rise", M.storey(h, e["storey"])["height"]), "rise", 1, 2e4)
    e["slope"] = M.num(raw.get("slope", ADA["slope"]), "slope in percent", 0.5, 40)
    e["shape"] = str(raw.get("shape") or "straight")
    if e["shape"] not in SHAPES:
        raise M.BuildingError("A ramp is straight, l, u or zigzag.")
    e["turn"] = "right" if raw.get("turn") == "right" else "left"
    e["flight"] = M.num(raw.get("flight", 750), "greatest rise of a flight", 0, 2e4)
    e["landing"] = M.num(raw.get("landing", max(1525.0, e["width"])), "landing length", 300, 2e4)
    e["thickness"] = M.num(raw.get("thickness", 150), "thickness", 0, 2000)
    e["material"] = str(raw.get("material") or "Concrete")[:60]
    if count(e) > MOST:
        raise M.BuildingError("The ramp would need %d flights. Allow a greater rise for each flight." % count(e))


def count(e: dict) -> int:
    n = math.ceil(e["rise"] / e["flight"] - 1e-9) if e.get("flight") else 1
    return max(n, 1 if e["shape"] == "straight" else 2)


def layout(e: dict, z: float) -> dict:
    """Flights as (start, direction, length, low, high), landings as (corners, height), and the lines of both railings."""
    n, w, land = count(e), e["width"], e["landing"]
    up, run = e["rise"] / n, e["rise"] / n / (e["slope"] / 100.0)
    a = math.radians(e["direction"])
    u, p = np.array([math.cos(a), math.sin(a)]), np.asarray(e["start"], float)
    flights, landings, rails = [], [], {"left": [], "right": []}

    def rail(q, v, z0):
        m = np.array([-v[1], v[0]])
        for k, s in (("left", 1.0), ("right", -1.0)):
            rails[k].append([*(q + m * s * (w / 2.0 - 50.0)), z0])

    turning = {"straight": {}, "l": {(n + 1) // 2 - 1: 1}, "u": {(n + 1) // 2 - 1: 2}, "zigzag": {i: 2 for i in range(n - 1)}}[e["shape"]]
    side = 1.0 if e["turn"] == "left" else -1.0
    for i in range(n):
        low, high = z + up * i, z + up * (i + 1)
        flights.append((p, u, run, low, high))
        rail(p, u, low)
        q = p + u * run
        rail(q, u, high)
        if i == n - 1:
            p = q
            break
        t, m = turning.get(i, 0), np.array([-u[1], u[0]]) * side
        deep = max(land, w) if t else land
        wide = 2.0 * w if t == 2 else w
        a0, b0 = q - m * w / 2.0, q + m * (wide - w / 2.0)
        landings.append(([tuple(a0), tuple(a0 + u * deep), tuple(b0 + u * deep), tuple(b0)], high))
        if t:
            out = "right" if side > 0 else "left"
            f = w / 2.0 - 50.0
            rails[out].append([*(q - m * f + u * (deep - 50.0)), high])
            if t == 2:
                rails[out].append([*(q + m * (wide - w / 2.0 - 50.0) + u * (deep - 50.0)), high])
        if t == 1:
            p, u = q + u * (deep - w / 2.0) + m * w / 2.0, m
        elif t == 2:
            p, u = q + m * w, -u
            side = -side if e["shape"] == "zigzag" else side
        else:
            p = q + u * deep
    return {"flights": flights, "landings": landings, "rails": rails, "end": p, "way": u}


def _flight(f: tuple, w: float, t: float, z: float, first: bool, last: bool):
    p, u, run, low, high = f
    deep = t * math.hypot(run, high - low) / run
    a, b = 0.0 if first else -BITE, run if last else run + BITE
    under = [(a, z), (b, z)] if t <= 0 else [(a, low - deep), (0.0, low - deep), (run, high - deep), (b, high - deep)]
    ring = [*under, (b, high), (run, high), (0.0, low), (a, low)]
    m = np.array([[u[0], 0.0, u[1], p[0] - u[1] * w / 2.0], [u[1], 0.0, -u[0], p[1] + u[0] * w / 2.0], [0.0, 1.0, 0.0, 0.0]])
    return mf.CrossSection([ring], mf.FillRule.NonZero).extrude(w).transform(m)


def solid(e: dict, z: float):
    lay, w, t = layout(e, z), e["width"], e["thickness"]
    parts = [_flight(f, w, t, z, i == 0, i == len(lay["flights"]) - 1) for i, f in enumerate(lay["flights"])]
    parts += [shapes.prism(ring, z if t <= 0 else top - t, top) for ring, top in lay["landings"]]
    return mf.Manifold.batch_boolean(parts, mf.OpType.Add).trim_by_plane([0.0, 0.0, 1.0], z)


def well(e: dict, z: float, slab: float, headroom: float) -> list:
    """The parts of the ramp, seen from above, over which a slab at this height leaves less than the headroom."""
    out, w = [], e["width"]
    lay = layout(e, z)
    for p, u, run, low, high in lay["flights"]:
        s = min(max((slab - headroom - low) / (high - low), 0.0), 1.0) * run
        if run - s > 1.0:
            m = np.array([-u[1], u[0]]) * w / 2.0
            a, b = p + u * s, p + u * run
            out.append([tuple(a - m), tuple(b - m), tuple(b + m), tuple(a + m)])
    return out + [ring for ring, top in lay["landings"] if top + headroom > slab]


def length(e: dict) -> float:
    """The way walked along the middle of the flights and landings, on plan."""
    n = count(e)
    return e["rise"] / (e["slope"] / 100.0) + (n - 1) * e["landing"]


def warnings(e: dict) -> list:
    """The limits of the 2010 ADA Standards, section 405, that a ramp does not keep."""
    out = []
    if e["slope"] > ADA["slope"] + 0.005:
        out.append("the slope is 1:%.1f; for a ramp everyone can use it is 1:12 or flatter (ADA 405.2)" % (100.0 / e["slope"]))
    if e["width"] < ADA["width"] - 0.5:
        out.append("the ramp is %d mm wide; 915 mm is the least (ADA 405.5)" % round(e["width"]))
    up = e["rise"] / count(e)
    if up > ADA["rise"] + 0.5:
        out.append("a flight rises %d mm; 760 mm is the most between landings (ADA 405.6)" % round(up))
    if count(e) > 1 and e["landing"] < ADA["landing"] - 0.5:
        out.append("the landings are %d mm long; 1525 mm is the least (ADA 405.7)" % round(e["landing"]))
    return out


def report(h: dict, e: dict) -> dict:
    lay = layout(e, M.base_z(h, e))
    return {"flights": len(lay["flights"]), "landings": len(lay["landings"]), "flight_length": round(lay["flights"][0][2], 1), "length": round(length(e), 1), "slope": "1:%.1f" % (100.0 / e["slope"]),
            "end": [round(float(c), 1) for c in lay["end"]], "problems": warnings(e)}


def plan(h: dict, e: dict, scale: float) -> list:
    """The arrow and the slope of a ramp on a plan."""
    lay = layout(e, M.base_z(h, e))
    out = []
    for p, u, run, _low, _high in lay["flights"]:
        q = p + u * run
        out.append({"k": "pl", "L": "A-STAIR", "e": e["id"], "pts": [p.tolist(), q.tolist()], "arrow": True})
    p, u, run = lay["flights"][0][:3]
    out.append({"k": "t", "L": "A-STAIR", "e": e["id"], "p": (p + u * run / 2.0 + np.array([-u[1], u[0]]) * 2.5 * scale).tolist(), "s": "1:%g" % round(100.0 / e["slope"], 1), "h": 2.0, "al": "mc"})
    return out
