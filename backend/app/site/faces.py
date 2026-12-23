import math

import numpy as np
import pyclipper

from app.site import tin as T
from app.site.corridor import daylights

Q = 100.0
TINY = 100.0


def _ints(ring) -> list:
    return [(int(round(float(x) * Q)), int(round(float(y) * Q))) for x, y in ring]


def _area(ring) -> float:
    a = np.asarray(ring, float)
    if len(a) < 3:
        return 0.0
    a = a - a[0]
    return 0.5 * float(np.dot(a[:, 0], np.roll(a[:, 1], -1)) - np.dot(a[:, 1], np.roll(a[:, 0], -1)))


def _halve(ring: list, a: float, b: float, c: float) -> list:
    out = []
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        fp, fq = a * p[0] + b * p[1] + c, a * q[0] + b * q[1] + c
        if fp >= 0:
            out.append(p)
        if (fp >= 0) != (fq >= 0):
            t = fp / (fp - fq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def _convex(ring: list, clip: list) -> list:
    s = 1.0 if _area(clip) > 0 else -1.0
    for i, p in enumerate(clip):
        if len(ring) < 3:
            return []
        q = clip[(i + 1) % len(clip)]
        dx, dy = q[0] - p[0], q[1] - p[1]
        ring = _halve(ring, -dy * s, dx * s, (dy * p[0] - dx * p[1]) * s)
    return ring


def _split(F: np.ndarray, closed: bool, tin: dict, spacing: float) -> list:
    n = len(F)
    segs = []
    for i in range(n if closed else n - 1):
        a, b = F[i], F[(i + 1) % n]
        L = float(np.hypot(*(b - a)[:2]))
        if L < 1.0:
            continue
        m = max(1, int(math.ceil(L / spacing)))
        t = np.linspace(0.0, 1.0, m + 1)
        fine = np.linspace(0.0, 1.0, min(max(m * 4, 16), 4000) + 1)
        p = a + (b - a) * fine[:, None]
        h = T.sample(tin, p[:, :2]) - p[:, 2]
        k = np.nonzero(~np.isnan(h[:-1]) & ~np.isnan(h[1:]) & ((h[:-1] > 0) != (h[1:] > 0)))[0]
        if len(k):
            lo, hi, h0 = fine[k], fine[k + 1], h[k] > 0
            for _ in range(24):
                c = (lo + hi) / 2.0
                q = a + (b - a) * c[:, None]
                same = (T.sample(tin, q[:, :2]) - q[:, 2] > 0) == h0
                lo, hi = np.where(same, c, lo), np.where(same, hi, c)
            t = np.unique(np.r_[t, hi])
            gap = np.r_[True, np.diff(t) * L > 1.0]
            gap[-1] = True
            t = t[gap]
        segs.append({"i": i, "a": a, "b": b, "L": L, "u": (b - a)[:2] / L, "g": float(b[2] - a[2]) / L, "t": t})
    return segs


def grade(tin: dict, F: np.ndarray, closed: bool, right: bool, cut: float, fill: float, reach: float, cover: bool) -> dict:
    per = float(np.hypot(*np.diff(np.vstack([F, F[:1]]) if closed else F, axis=0)[:, :2].T).sum())
    segs = _split(F, closed, tin, min(max(per / 600.0, 500.0), 10000.0))
    o = 1.0 if right else -1.0
    for s in segs:
        s["n"] = np.array([s["u"][1], -s["u"][0]]) * o
        mid = s["a"] + (s["b"] - s["a"]) * ((s["t"][:-1] + s["t"][1:]) / 2.0)[:, None]
        h = T.sample(tin, mid[:, :2]) - mid[:, 2]
        s["up"] = np.where(np.isnan(h), False, h > 0)
    ends = {}
    for k, s in enumerate(segs):
        for v, up in ((s["i"], s["up"][0]), ((s["i"] + 1) % len(F), s["up"][-1])):
            ends.setdefault(v, []).append((k, bool(up)))
    B, D, RATE, UP, SEG, JOIN = [], [], [], [], [], []

    def grad(s, up):
        return s["g"] * s["u"] + (1.0 / cut if up else -1.0 / fill) * s["n"]

    def ray(base, d, seg, up, join):
        B.append(base)
        D.append(d)
        RATE.append(float(np.dot(grad(segs[seg], up), d)))
        UP.append(up)
        SEG.append(seg)
        JOIN.append(join)

    m = len(segs)
    for k, s in enumerate(segs):
        for j, up in enumerate(s["up"]):
            up = bool(up)
            ray(s["a"] + (s["b"] - s["a"]) * s["t"][j], s["n"], k, up, False)
            ray(s["a"] + (s["b"] - s["a"]) * s["t"][j + 1], s["n"], k, up, True)
        if k == m - 1 and not closed:
            continue
        w = segs[(k + 1) % m]
        turn = float(s["u"][0] * w["u"][1] - s["u"][1] * w["u"][0]) * o
        if turn <= 1e-6 and float(np.dot(s["u"], w["u"])) > -0.999:
            continue
        up = bool(s["up"][-1])
        ga, gb = grad(s, up), grad(w, up)
        v = np.array([-(ga - gb)[1], (ga - gb)[0]])
        Lv = float(np.hypot(*v))
        if Lv < 1e-12:
            continue
        v = v / Lv
        if np.dot(v, s["n"] + w["n"]) < 0:
            v = -v
        for seg, d0, d1 in ((k, s["n"], v), ((k + 1) % m, v, w["n"])):
            a0 = math.atan2(d0[1], d0[0])
            da = math.remainder(math.atan2(d1[1], d1[0]) - a0, 2 * math.pi)
            q = max(1, int(math.ceil(abs(da) / math.radians(15.0))))
            for j in range(q):
                for e in (j, j + 1):
                    th = a0 + da * e / q
                    ray(s["b"], np.array([math.cos(th), math.sin(th)]) if 0 < e < q else (d0 if e == 0 else d1), seg, up, e == j + 1)
    B, D, RATE, UP, SEG = np.asarray(B), np.asarray(D), np.asarray(RATE), np.asarray(UP), np.asarray(SEG)
    dist, short, off = np.zeros(len(B)), np.zeros(len(B), bool), np.zeros(len(B), bool)
    for up in (True, False):
        good = (UP == up) & (RATE * (1 if up else -1) > 1e-6)
        short |= (UP == up) & ~good
        i = np.nonzero(good)[0]
        if not len(i):
            continue
        r = _march(tin, B[i], D[i], RATE[i], reach)
        dist[i] = np.where(r["ok"], r["dist"], r["last"])
        short[i], off[i] = ~r["ok"], r["off"]
    E = np.c_[B[:, :2] + D * dist[:, None], B[:, 2] + RATE * dist]
    faces = []
    for k in range(0, len(B), 2):
        s = segs[SEG[k]]
        g = grad(s, bool(UP[k]))
        ring = [tuple(B[k, :2]), tuple(B[k + 1, :2]), tuple(E[k + 1, :2]), tuple(E[k, :2])]
        if np.allclose(B[k, :2], B[k + 1, :2]):
            ring = [ring[0], ring[2], ring[3]]
        if abs(_area(ring)) < TINY:
            continue
        faces.append({"ring": ring if _area(ring) > 0 else ring[::-1], "plane": (g[0], g[1], float(s["a"][2] - g @ s["a"][:2])), "up": bool(UP[k]), "seg": int(SEG[k])})
    cells = _envelope(faces, F[:, :2].tolist() if cover else None)
    fails = []
    for i in range(len(F)):
        on = (np.abs(B[:, 0] - F[i, 0]) < 0.5) & (np.abs(B[:, 1] - F[i, 1]) < 0.5) & short
        if on.any():
            fails.append({"vertex": i, "why": "the slope runs off the surface" if off[on].any() else "no daylight within %.0f m" % (reach / 1000.0)})
    if short.any() and not fails:
        fails.append({"vertex": int(segs[SEG[int(np.nonzero(short)[0][0])]]["i"]), "why": "the slope runs off the surface" if off.any() else "no daylight within %.0f m" % (reach / 1000.0)})
    return {"cells": cells, "fails": fails}


def _march(tin, B, D, rate, reach) -> dict:
    k = np.abs(rate)
    up = rate > 0
    out = {n: np.zeros(len(B), bool if n in ("ok", "off") else float) for n in ("ok", "dist", "off", "last")}
    for r in np.unique(np.round(k, 9)):
        for u in (True, False):
            i = np.nonzero((np.abs(k - r) < 1e-8) & (up == u))[0]
            if not len(i):
                continue
            g = T.sample(tin, B[i, :2])
            z = np.where(np.isnan(g), B[i, 2], np.where(u, np.minimum(B[i, 2], g - 1e-3), np.maximum(B[i, 2], g + 1e-3)))
            h = daylights(tin, B[i, 0], B[i, 1], D[i, 0], D[i, 1], z, 1.0 / r, 1.0 / r, reach, max(min(reach / 200.0, 250.0), 25.0))
            for n in out:
                out[n][i] = h[n]
    return out


def _envelope(faces: list, cover: list | None) -> list:
    if not faces:
        return []
    box = np.array([[min(p[0] for p in f["ring"]), min(p[1] for p in f["ring"]), max(p[0] for p in f["ring"]), max(p[1] for p in f["ring"])] for f in faces])
    out = []
    hole = _ints(cover) if cover else None
    for i, f in enumerate(faces):
        b = box[i]
        near = np.nonzero((box[:, 0] < b[2] - 1.0) & (box[:, 2] > b[0] + 1.0) & (box[:, 1] < b[3] - 1.0) & (box[:, 3] > b[1] + 1.0))[0]
        holes = []
        for j in near:
            g = faces[j]
            if j == i or (g["seg"] == f["seg"] and g["up"] == f["up"]):
                continue
            if g["up"] != f["up"]:
                if f["up"]:
                    r = _convex(f["ring"], g["ring"])
                else:
                    continue
            else:
                s = -1.0 if f["up"] else 1.0
                a, bb, c = (s * (g["plane"][k] - f["plane"][k]) for k in range(3))
                r = _convex(_halve(f["ring"], a, bb, c - 1e-6 * (1 if j > i else -1)), g["ring"])
            if len(r) >= 3 and abs(_area(r)) > TINY:
                holes.append(_ints(r))
        if not holes and hole is None:
            out.append({"rings": [f["ring"]], "plane": f["plane"], "up": f["up"]})
            continue
        pc = pyclipper.Pyclipper()
        pc.AddPath(_ints(f["ring"]), pyclipper.PT_SUBJECT, True)
        for h in holes + ([hole] if hole else []):
            try:
                pc.AddPath(h, pyclipper.PT_CLIP, True)
            except pyclipper.ClipperException:
                continue
        got = [[(x / Q, y / Q) for x, y in r] for r in pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)]
        got = [r for r in got if abs(_area(r)) > TINY]
        if got:
            out.append({"rings": got, "plane": f["plane"], "up": f["up"]})
    return out


def triangles(cells: list) -> tuple:
    import manifold3d as mf

    V, TT, base = [], [], 0
    for c in cells:
        rings = [np.asarray(r, float) for r in c["rings"]]
        o = rings[0][0]
        if len(rings) == 1 and len(rings[0]) == 3:
            t = np.array([[0, 1, 2]])
        else:
            t = np.asarray(mf.triangulate([r - o for r in rings]), np.int64).reshape(-1, 3)
        v = np.vstack(rings)
        a, b, d = c["plane"]
        V.append(np.c_[v, a * v[:, 0] + b * v[:, 1] + d])
        TT.append(t + base)
        base += len(v)
    if not V:
        return np.zeros((0, 3)), np.zeros((0, 3), np.int64)
    return np.vstack(V), np.vstack(TT)


def outline(verts: np.ndarray, tris: np.ndarray, close: float = 2.0) -> list:
    P = verts[tris][:, :, :2]
    ar = (P[:, 1, 0] - P[:, 0, 0]) * (P[:, 2, 1] - P[:, 0, 1]) - (P[:, 1, 1] - P[:, 0, 1]) * (P[:, 2, 0] - P[:, 0, 0])
    P = P[np.abs(ar) > 1.0]
    if not len(P):
        return []
    paths = [_ints(p) for p in P]
    paths = [p if pyclipper.Orientation(p) else p[::-1] for p in paths]
    while len(paths) > 1:
        nxt = []
        for k in range(0, len(paths), 256):
            pc = pyclipper.Pyclipper()
            for p in paths[k:k + 256]:
                try:
                    pc.AddPath(p, pyclipper.PT_SUBJECT, True)
                except pyclipper.ClipperException:
                    continue
            nxt += pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
        if len(nxt) >= len(paths):
            break
        paths = nxt
    off = pyclipper.PyclipperOffset(5.0)
    off.AddPaths(paths, pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    grown = off.Execute(close * Q)
    off = pyclipper.PyclipperOffset(5.0)
    off.AddPaths(grown, pyclipper.JT_MITER, pyclipper.ET_CLOSEDPOLYGON)
    back = pyclipper.CleanPolygons(off.Execute(-close * Q), 1.0 * Q)
    return [[(x / Q, y / Q) for x, y in r] for r in back if len(r) >= 3 and abs(pyclipper.Area(r)) > TINY * Q * Q]
