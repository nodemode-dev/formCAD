import math

import numpy as np
import pyclipper

from app.building import geometry as G
from app.building import model as M

SCALE = 1000.0
TOL = 1.0


def _segments(walls: list) -> list:
    segs = []
    for w in walls:
        pts = G.axis_points(w)
        for a, b in zip(pts, pts[1:]):
            segs.append((np.asarray(a, float), np.asarray(b, float), w))
    return segs


def _split(segs: list) -> list:
    cuts = [[0.0, 1.0] for _ in segs]
    for i, (a, b, _w) in enumerate(segs):
        for j, (c, d, _o) in enumerate(segs):
            if i == j:
                continue
            r, s = b - a, d - c
            den = r[0] * s[1] - r[1] * s[0]
            if abs(den) < 1e-9:
                for p in (c, d):
                    L2 = float(r @ r)
                    u = float((p - a) @ r) / L2
                    if 0 < u < 1 and np.linalg.norm(a + u * r - p) < TOL:
                        cuts[i].append(u)
                continue
            q = c - a
            u = (q[0] * s[1] - q[1] * s[0]) / den
            v = (q[0] * r[1] - q[1] * r[0]) / den
            if -1e-9 <= u <= 1 + 1e-9 and -1e-9 <= v <= 1 + 1e-9:
                cuts[i].append(min(max(u, 0.0), 1.0))
    out = []
    for (a, b, w), us in zip(segs, cuts):
        us = sorted(set(round(u, 9) for u in us))
        for u0, u1 in zip(us, us[1:]):
            if (u1 - u0) * np.linalg.norm(b - a) > TOL:
                out.append((a + (b - a) * u0, a + (b - a) * u1, w))
    return out


def _key(p) -> tuple:
    return (round(float(p[0]) / TOL), round(float(p[1]) / TOL))


def faces(walls: list) -> list:
    edges = _split(_segments(walls))
    nodes, adj = {}, {}
    for a, b, w in edges:
        ka, kb = _key(a), _key(b)
        if ka == kb:
            continue
        nodes[ka], nodes[kb] = a, b
        adj.setdefault(ka, {})[kb] = w
        adj.setdefault(kb, {})[ka] = w
    order = {}
    for k, nb in adj.items():
        p = nodes[k]
        order[k] = sorted(nb, key=lambda q: math.atan2(nodes[q][1] - p[1], nodes[q][0] - p[0]))
    used = set()
    rings = []
    for u in adj:
        for v in adj[u]:
            if (u, v) in used:
                continue
            ring, walls_on = [], []
            a, b = u, v
            for _ in range(10000):
                used.add((a, b))
                ring.append(nodes[a])
                walls_on.append(adj[a][b])
                lst = order[b]
                i = lst.index(a)
                c = lst[(i - 1) % len(lst)]
                a, b = b, c
                if (a, b) == (u, v):
                    break
            else:
                continue
            pts = [[float(p[0]), float(p[1])] for p in ring]
            if len(pts) >= 3 and M.area(pts) > 1e4:
                rings.append((pts, walls_on))
    return rings


def _inset(pts: list, d: float) -> list:
    co = pyclipper.PyclipperOffset()
    co.AddPath([(int(p[0] * SCALE), int(p[1] * SCALE)) for p in pts], pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    res = co.Execute(-d * SCALE)
    if not res:
        return []
    best = max(res, key=lambda r: abs(pyclipper.Area(r)))
    return [[x / SCALE, y / SCALE] for x, y in best]


def detect(h: dict, storey: str) -> list:
    walls = [w for w in h["elements"].values() if w["kind"] == "wall" and w["storey"] == storey and M.visible(h, w)]
    out = []
    for pts, on in faces(walls):
        half = sum(w["thickness"] for w in on) / (2.0 * len(on))
        inner = _inset(pts, half)
        if len(inner) >= 3 and abs(M.area(inner)) > 1e4:
            out.append({"outline": inner, "centreline_area": abs(M.area(pts))})
    return out


def make_spaces(h: dict, storey: str, prefix: str = "") -> list:
    st = M.storey(h, storey)
    existing = [e for e in h["elements"].values() if e["kind"] == "space" and e["storey"] == storey]
    made = []
    n = len(existing)
    for r in detect(h, storey):
        c = np.mean(np.asarray(r["outline"]), axis=0)
        if any(_inside(c, e["outline"]) for e in existing):
            continue
        n += 1
        number = "%s%02d" % (prefix or st["name"].split()[-1][:3], n)
        made.append(M.add(h, {"kind": "space", "storey": storey, "outline": r["outline"], "name": "Room %s" % number, "number": number}))
    return made


def _inside(p, ring) -> bool:
    x, y = float(p[0]), float(p[1])
    c = False
    for i in range(len(ring)):
        a, b = ring[i], ring[i - 1]
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / ((b[1] - a[1]) or 1e-12) + a[0]:
            c = not c
    return c


def measure(h: dict, e: dict) -> dict:
    a = abs(M.area(e["outline"]))
    per = sum(math.dist(e["outline"][i], e["outline"][(i + 1) % len(e["outline"])]) for i in range(len(e["outline"])))
    return {"area_m2": round(a / 1e6, 3), "perimeter_m": round(per / 1000, 3), "volume_m3": round(a * e["height"] / 1e9, 3)}
