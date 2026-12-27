"""Which walls, floors, ceilings, doors and windows enclose a room, and where: the surfaces an energy program reads."""
import math

import numpy as np
import pyclipper

from app.building import geometry as G
from app.building import model as M
from app.building import walls

NEAR = 6.0
LEAST = 20.0
LEVEL = 50.0


def _paths(rings: list) -> list:
    return [[(int(round(x * 100)), int(round(y * 100))) for x, y in r] for r in rings]


def _common(room: list, other: list) -> list:
    """The shared area of two plans: [outline, *holes] of every piece."""
    pc = pyclipper.Pyclipper()
    try:
        pc.AddPaths(_paths(room), pyclipper.PT_SUBJECT, True)
        pc.AddPath(_paths([other])[0], pyclipper.PT_CLIP, True)
        tree = pc.Execute2(pyclipper.CT_INTERSECTION, pyclipper.PFT_EVENODD, pyclipper.PFT_NONZERO)
    except pyclipper.ClipperException:
        return []
    out, todo = [], list(tree.Childs)
    while todo:
        n = todo.pop()
        rings = [[(x / 100.0, y / 100.0) for x, y in c.Contour] for c in (n, *n.Childs)]
        if abs(M.area([list(p) for p in rings[0]])) > 1e4:
            out.append(rings)
        for c in n.Childs:
            todo += c.Childs
    return out


class _Barriers:
    def __init__(self, h: dict, storey: str) -> None:
        self.segs, self.of = [], []
        for w in h["elements"].values():
            if w["storey"] != storey or w["kind"] not in ("wall", "curtain") or not M.visible(h, w):
                continue
            pts = G.axis_points(w) if w["kind"] == "wall" else [np.asarray(w["start"], float), np.asarray(w["end"], float)]
            half = float(w["thickness"]) / 2.0 if w["kind"] == "wall" else 75.0
            z0 = M.base_z(h, w)
            for a, b in zip(pts, pts[1:]):
                self.segs.append((*a[:2], *b[:2], half + NEAR, 0.1 if w.get("bulge") else 0.01))
                self.of.append((w, z0, z0 + M.tall(h, w)))
        self.S = np.asarray(self.segs, float).reshape(-1, 6)

    def along(self, a, b) -> list:
        """(wall, base, top, from, to) for every wall beside the line from a to b."""
        if not len(self.S):
            return []
        S, L = self.S, math.dist(a, b)
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        p, q = S[:, 0:2] - a, S[:, 2:4] - a
        d0, d1 = p[:, 0] * -u[1] + p[:, 1] * u[0], q[:, 0] * -u[1] + q[:, 1] * u[0]
        t0, t1 = p @ u, q @ u
        lo, hi = np.maximum(np.minimum(t0, t1), 0.0), np.minimum(np.maximum(t0, t1), L)
        size = np.maximum(np.abs(t1 - t0), 1.0)
        ok = (np.abs(d0 - d1) <= S[:, 5] * size + 1.0) & (np.abs(d0 + d1) / 2.0 <= S[:, 4] + S[:, 5] * size * 0.1) & (hi - lo > min(LEAST, 0.4 * L))
        return sorted(((*self.of[i], float(lo[i]), float(hi[i])) for i in np.nonzero(ok)[0]), key=lambda r: (r[3], r[4]))


def _upright(line: list, z0: float, z1: float) -> dict:
    return {"line": [[float(p[0]), float(p[1])] for p in line], "z": z0, "height": z1 - z0}


def _gaps(L: float, taken: list) -> list:
    out, at = [], 0.0
    for lo, hi in sorted(taken):
        if lo - at > LEVEL:
            out.append((at, lo))
        at = max(at, hi)
    if L - at > LEVEL:
        out.append((at, L))
    return out


def find(h: dict, sh, outside=None) -> tuple:
    """Rows {space, element, outside, line or rings, parent} and the open sides that two rooms share."""
    rows, open_, near = [], [], {}
    flat = []
    for e in h["elements"].values():
        if not M.visible(h, e) or not e.get("outline"):
            continue
        z = M.base_z(h, e)
        if e["kind"] == "slab":
            flat.append((e, z - e["thickness"], z))
        elif e["kind"] == "ceiling":
            flat.append((e, z + e["height"], z + e["height"] + e["thickness"]))
        elif e["kind"] == "roof" and (e["roof"] == "flat" or not e.get("slope")):
            flat.append((e, z, z + e["thickness"]))
    for s in sorted((e for e in h["elements"].values() if e["kind"] == "space" and M.visible(h, e)), key=lambda e: e["id"]):
        z0 = M.base_z(h, s)
        z1 = z0 + float(s["height"])
        if s["storey"] not in near:
            near[s["storey"]] = _Barriers(h, s["storey"])
        rings = [s["outline"], *(s.get("holes") or [])]
        for ring in rings:
            run = None
            first = len(rows)
            for a, b in zip(ring, ring[1:] + ring[:1]):
                L = math.dist(a, b)
                if L < 1.0:
                    continue
                on = lambda t: (a[0] + (b[0] - a[0]) * t / L, a[1] + (b[1] - a[1]) * t / L)
                taken = []
                for w, lo, hi, t0, t1 in near[s["storey"]].along(a, b):
                    lo, hi = max(lo, z0), min(hi, z1)
                    if hi - lo < 10.0 or any(min(t1, y) - max(t0, x) > 0.9 * (t1 - t0) for x, y in taken):
                        continue
                    taken.append((t0, t1))
                    p, q = on(t0), on(t1)
                    if run and w.get("bulge") and run["element"] == w["id"] and math.dist(run["face"]["line"][-1], p) < 2.0 * NEAR:
                        run["face"]["line"].append([q[0], q[1]])
                        at = run
                    else:
                        at = {"space": s["id"], "element": w["id"], "outside": bool(outside(w) if outside else w.get("external")), "face": _upright((p, q), lo, hi), "name": "%s-%s" % (s["id"], w["id"])}
                        rows.append(at)
                    run = at
                    for o in sh.hosted.get(w["id"], []) if w["kind"] == "wall" else []:
                        c, u, _n, _sag = walls.frame_at(w, float(o["at"]), float(o["width"]))
                        k = (c[0] - a[0]) * (b[0] - a[0]) / L + (c[1] - a[1]) * (b[1] - a[1]) / L
                        if not t0 - 1.0 <= k <= t1 + 1.0:
                            continue
                        half = float(o["width"]) / 2.0
                        k0, k1 = max(t0, k - half), min(t1, k + half)
                        y0 = M.base_z(h, w) + float(o["sill"])
                        y0, y1 = max(lo, y0), min(hi, y0 + float(o["height"]))
                        if k1 - k0 > LEAST and y1 - y0 > LEAST:
                            rows.append({"space": s["id"], "element": o["id"], "outside": bool(outside(o)) if outside else bool(w.get("external")), "face": _upright((on(k0), on(k1)), y0, y1),
                                         "name": "%s-%s" % (s["id"], o["id"]), "parent": at["name"]})
                for t0, t1 in _gaps(L, taken):
                    open_.append((s, on(t0), on(t1), z0, z1))
            if len(ring) > 2 and len(rows) - first > 1 and run and run is not rows[first] and run["element"] == rows[first]["element"] and h["elements"][run["element"]].get("bulge") and math.dist(run["face"]["line"][-1], rows[first]["face"]["line"][0]) < 2.0 * NEAR:
                rows[first]["face"]["line"] = run["face"]["line"] + rows[first]["face"]["line"][1:]
                rows.remove(run)
        lids = [f for f in flat if f[0]["kind"] == "ceiling" and z0 + 1000.0 < f[1] < z1 + LEVEL and f[0]["storey"] == s["storey"]]
        for e, low, top in flat:
            if abs(top - z0) <= LEVEL:
                z, up = z0, False
            elif (e, low, top) in lids or (abs(low - z1) <= LEVEL and not lids):
                z, up = low, True
            else:
                continue
            for piece in _common(rings, e["outline"]):
                rows.append({"space": s["id"], "element": e["id"], "outside": bool(e.get("external")), "face": {"rings": piece, "z": z, "up": up}, "name": "%s-%s" % (s["id"], e["id"])})
    seen: dict = {}
    for r in rows:
        n = seen[r["name"]] = seen.get(r["name"], 0) + 1
        r["key"] = r["name"] if n == 1 else "%s-%d" % (r["name"], n)
    return rows, _shared(open_)


def _shared(open_: list) -> list:
    out = []
    for i, (s, a, b, z0, z1) in enumerate(open_):
        L = math.dist(a, b)
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        for q, c, d, y0, y1 in open_[i + 1:]:
            if q is s or min(z1, y1) - max(z0, y0) < 10.0:
                continue
            off = [abs((p[0] - a[0]) * -u[1] + (p[1] - a[1]) * u[0]) for p in (c, d)]
            t = sorted((p[0] - a[0]) * u[0] + (p[1] - a[1]) * u[1] for p in (c, d))
            lo, hi = max(0.0, t[0]), min(L, t[1])
            if max(off) <= 2.0 * NEAR and hi - lo > LEVEL:
                line = [(a[0] + u[0] * k, a[1] + u[1] * k) for k in (lo, hi)]
                out.append({"spaces": [s["id"], q["id"]], "face": _upright(line, max(z0, y0), min(z1, y1)), "key": "%s-%s-%d" % (s["id"], q["id"], len(out) + 1), "storey": s["storey"]})
    return out
