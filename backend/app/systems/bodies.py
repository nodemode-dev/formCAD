import math

import manifold3d as mf
import numpy as np

from app.systems import network

ELBOW = 1.0
UP = np.array([0.0, 0.0, 1.0])


def half(r: dict, bare: bool = False) -> tuple:
    t = 0.0 if bare else float((r.get("insulation") or {}).get("thickness") or 0.0)
    if r["kind"] == "duct" and r["shape"] == "rect":
        return r["w"] / 2.0 + t, r["h"] / 2.0 + t
    return r["d"] / 2.0 + t, r["d"] / 2.0 + t


def is_rect(r: dict) -> bool:
    return r["kind"] == "duct" and r["shape"] == "rect"


def frames(path: list) -> list:
    out = []
    side = None
    dirs = [np.asarray(b, float) - np.asarray(a, float) for a, b in zip(path, path[1:])]
    dirs = [d / np.linalg.norm(d) for d in dirs]
    level = next((d for d in dirs if abs(d[2]) < 0.99), None)
    first = np.cross(UP, level) if level is not None else np.array([1.0, 0.0, 0.0])
    side = first / np.linalg.norm(first)
    for d in dirs:
        if abs(d[2]) < 0.99:
            side = np.cross(UP, d)
            side = side / np.linalg.norm(side)
        else:
            side = side - d * float(side @ d)
            side = side / np.linalg.norm(side)
        out.append((d, side, np.cross(d, side)))
    return out


def profile(r: dict, grow: float = 0.0, bare: bool = False, n: int = 20):
    a, b = half(r, bare)
    if is_rect(r):
        return mf.CrossSection.square((2.0 * (a + grow), 2.0 * (b + grow)), True)
    return mf.CrossSection.circle(a + grow, n)


def bar(r: dict, a, b, frame, grow: float = 0.0, bare: bool = False):
    d, x, y = frame
    n = float(np.linalg.norm(np.asarray(b) - np.asarray(a)))
    if n < 0.5:
        return mf.Manifold()
    return mf.Manifold.extrude(profile(r, grow, bare), n).transform(np.column_stack([x, y, d, np.asarray(a, float)]))


def taper(r0: dict, p0, f0, r1: dict, p1, f1):
    pts = []
    for r, p, f in ((r0, p0, f0), (r1, p1, f1)):
        for ring in profile(r).to_polygons():
            for u, v in ring:
                pts.append(np.asarray(p, float) + f[1] * u + f[2] * v)
    return mf.Manifold.hull_points(np.asarray(pts, float))


def bends(r: dict, long: bool = False) -> list:
    path = [np.asarray(p, float) for p in r["path"]]
    fr = frames(r["path"])
    out = []
    for i in range(1, len(path) - 1):
        d1, d2 = fr[i - 1][0], fr[i][0]
        turn = math.acos(max(-1.0, min(1.0, float(d1 @ d2))))
        if turn < math.radians(1.0) or turn > math.radians(170.0):
            out.append(None)
            continue
        n1 = d2 - d1 * float(d1 @ d2)
        n1 = n1 / np.linalg.norm(n1)
        a, b = half(r)
        reach = abs(a * float(fr[i - 1][1] @ n1)) + abs(b * float(fr[i - 1][2] @ n1)) if is_rect(r) else a
        room = 0.45 * min(np.linalg.norm(path[i] - path[i - 1]), np.linalg.norm(path[i + 1] - path[i]))
        radius = min(max((3.0 if long else 2.0) * reach, reach + 10.0), max(room / math.tan(turn / 2.0), 1.0))
        out.append({"i": i, "turn": turn, "n1": n1, "d1": d1, "radius": radius, "cut": radius * math.tan(turn / 2.0), "reach": reach, "frame": fr[i - 1]})
    return out


def elbow(r: dict, p, b: dict):
    if b["radius"] <= b["reach"] * 1.02:
        return None
    d1, n1 = b["d1"], b["n1"]
    k = np.cross(d1, n1)
    start = np.asarray(p, float) - d1 * b["cut"]
    centre = start + n1 * b["radius"]
    out = -n1
    ring = []
    for poly in profile(r).to_polygons():
        for u, v in poly:
            w = b["frame"][1] * u + b["frame"][2] * v
            ring.append((b["radius"] + float(w @ out), float(w @ k)))
    cs = mf.CrossSection([ring], mf.FillRule.NonZero)
    solid = mf.Manifold.revolve(cs, 48, math.degrees(b["turn"]))
    return solid.transform(np.column_stack([out, d1, k, centre]))


def run_parts(S: dict, r: dict, trims: dict) -> tuple:
    long = (S["systems"].get(r["system"]) or {}).get("bends") == "long"
    path = [np.asarray(p, float) for p in r["path"]]
    fr = frames(r["path"])
    bs = bends(r, long)
    body = []
    fits = {}
    for i in range(len(path) - 1):
        a, b = path[i], path[i + 1]
        lo = bs[i - 1]["cut"] if i > 0 and bs[i - 1] else 0.0
        hi = bs[i]["cut"] if i < len(bs) and bs[i] else 0.0
        if i == 0:
            lo = max(lo, trims.get((r["id"], 0), 0.0))
        if i == len(path) - 2:
            hi = max(hi, trims.get((r["id"], 1), 0.0))
        d = fr[i][0]
        if float((b - a) @ d) - lo - hi > 0.5:
            body.append(bar(r, a + d * lo, b - d * hi, fr[i]))
    for i, b in enumerate(bs):
        if b is None:
            continue
        s = elbow(r, path[b["i"]], b)
        if s is None or s.is_empty():
            s = bar(r, path[b["i"]] - b["d1"] * b["cut"], path[b["i"]], fr[b["i"] - 1]) + bar(r, path[b["i"]], path[b["i"]] + fr[b["i"]][0] * b["cut"], fr[b["i"]])
        fits["%s-%d" % (r["id"], b["i"])] = s
    return mf.Manifold.batch_boolean(body, mf.OpType.Add) if len(body) > 1 else (body[0] if body else mf.Manifold()), fits


def gear(e: dict):
    w, d, h = e["size"]
    if e["kind"] == "outlet":
        return mf.Manifold.cylinder(h, w / 2.0, w / 2.0, 24).translate(e["at"])
    m = mf.Manifold.cube([w, d, h]).translate([-w / 2.0, -d / 2.0, 0.0])
    if e.get("turn"):
        m = m.rotate([0.0, 0.0, float(e["turn"])])
    return m.translate(e["at"])


def solids(S: dict) -> list:
    out = []
    joints = []
    trims: dict = {}
    for sid in S["systems"]:
        net = network.Net(S, sid)
        for f in net.fits():
            if f["kind"] in network.INLINE:
                continue
            n = f["node"]
            p = np.asarray(net.nodes[n]["p"], float)
            legs = [(net.edges[k], np.asarray(net.away(k, n))) for k in f["legs"]]
            own = {e["run"] for e, _d in legs}
            if f["kind"] in ("elbow",) and len(own) == 1:
                continue
            biggest = max(max(half(e["r"])) for e, _d in legs)
            parts = []
            for e, d in legs:
                r = e["r"]
                ends = [k for k, q in ((0, r["path"][0]), (1, r["path"][-1])) if math.dist(q, p) <= network.TOL]
                reach = biggest * (1.25 if f["kind"] != "reducer" else 0.9) + 20.0
                reach = min(reach, 0.45 * max(e["length"] * 1000.0, 1.0))
                for k in ends:
                    trims[(r["id"], k)] = reach
                parts.append((r, d, reach))
            joints.append((f, sid, p, parts))
    for r in S["runs"].values():
        body, fits = run_parts(S, r, trims)
        duct = r["kind"] == "duct"
        if not body.is_empty():
            out.append((r["id"], r["system"], "IfcDuctSegment" if duct else "IfcPipeSegment", body))
        for ident, s in fits.items():
            out.append((ident, r["system"], "IfcDuctFitting" if duct else "IfcPipeFitting", s))
    for f, sid, p, parts in joints:
        duct = parts[0][0]["kind"] == "duct"
        if f["kind"] == "reducer":
            (r0, d0, a0), (r1, d1, a1) = parts
            s = taper(r0, p + d0 * a0, frames([[0, 0, 0], d0.tolist()])[0], r1, p + d1 * a1, frames([[0, 0, 0], d1.tolist()])[0])
        else:
            s = mf.Manifold()
            for r, d, a in parts:
                s = s + bar(r, p, p + d * a, frames([[0, 0, 0], d.tolist()])[0], 3.0)
            if f["kind"] == "elbow":
                s = s + mf.Manifold.sphere(min(half(parts[0][0])) + 3.0, 20).translate(p)
        out.append((f["id"], sid, "IfcDuctFitting" if duct else "IfcPipeFitting", s))
    return out
