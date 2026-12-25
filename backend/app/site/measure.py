import math

import numpy as np

from app.site import tin as T
from app.site.tin import SiteError

SLOPES = (0.0, 2.0, 5.0, 8.0, 15.0, 25.0, 33.0, 50.0)
PAIRS = 400_000


def _cut(P: np.ndarray, n: np.ndarray, d: np.ndarray) -> tuple:
    """Convex polygons P (count n each) are cut to where d, linear over the plane and given at every corner, is zero or more."""
    k, m = P.shape[:2]
    i = np.arange(m)
    on = i < n[:, None]
    j = np.where(i + 1 < n[:, None], i + 1, 0)
    row = np.arange(k)[:, None]
    dn, Pn = d[row, j], P[row, j]
    a = on & (d >= 0)
    x = on & ((d >= 0) != (dn >= 0))
    t = np.where(x, d / np.where(x, d - dn, 1.0), 0.0)
    out = np.empty((k, 2 * m, P.shape[2]))
    out[:, 0::2] = P
    out[:, 1::2] = P + (Pn - P) * t[:, :, None]
    keep = np.empty((k, 2 * m), bool)
    keep[:, 0::2], keep[:, 1::2] = a, x
    c = keep.sum(axis=1)
    top = int(c.max()) if k else 0
    order = np.argsort(~keep, axis=1, kind="stable")[:, :max(top, 1)]
    return out[row, order], c


def _sum(P: np.ndarray, n: np.ndarray, z=None) -> np.ndarray:
    """Area of each polygon, or the volume under z over it when z is given at the corners."""
    out = np.zeros(len(P))
    for i in range(1, P.shape[1] - 1):
        on = i + 1 < n
        a, b, c = P[:, 0], P[:, i], P[:, i + 1]
        s = 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
        out += np.where(on, s if z is None else s * (z[:, 0] + z[:, i] + z[:, i + 1]) / 3.0, 0.0)
    return out


def _faces(tin: dict, o: np.ndarray) -> np.ndarray:
    f = tin["verts"][tin["tris"]] / 1000.0 - o
    a, b = f[:, 1] - f[:, 0], f[:, 2] - f[:, 0]
    s = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    f = np.where((s < 0)[:, None, None], f[:, [0, 2, 1]], f)
    return f[np.abs(s) > 1e-9]


def _planes(f: np.ndarray) -> np.ndarray:
    a, b = f[:, 1] - f[:, 0], f[:, 2] - f[:, 0]
    s = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    gx = (a[:, 2] * b[:, 1] - b[:, 2] * a[:, 1]) / s
    gy = (b[:, 2] * a[:, 0] - a[:, 2] * b[:, 0]) / s
    return np.c_[gx, gy, f[:, 0, 2] - gx * f[:, 0, 0] - gy * f[:, 0, 1]]


def _pairs(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    la, ha, lb, hb = A.min(axis=1)[:, :2], A.max(axis=1)[:, :2], B.min(axis=1)[:, :2], B.max(axis=1)[:, :2]
    lo, hi = np.maximum(la.min(axis=0), lb.min(axis=0)), np.minimum(ha.max(axis=0), hb.max(axis=0))
    if (hi <= lo).any():
        return np.zeros((0, 2), np.int64)
    n = int(min(max(math.sqrt(max(len(A), len(B)) / 2.0), 1), 1200))
    size = (hi - lo) / n

    def cells(l, h):
        k = np.nonzero(((h > lo) & (l < hi)).all(axis=1))[0]
        c0 = np.clip(((l[k] - lo) / size).astype(np.int64), 0, n - 1)
        c1 = np.clip(((h[k] - lo) / size).astype(np.int64), 0, n - 1)
        w = c1 - c0 + 1
        c = w[:, 0] * w[:, 1]
        r = np.repeat(np.arange(len(k)), c)
        i = np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
        cell = (c0[r, 1] + i // w[r, 0]) * n + c0[r, 0] + i % w[r, 0]
        s = np.argsort(cell, kind="stable")
        return cell[s], k[r[s]]

    ca, ia = cells(la, ha)
    cb, ib = cells(lb, hb)
    a0, a1 = np.searchsorted(cb, ca), np.searchsorted(cb, ca, side="right")
    out = []
    many = np.cumsum(a1 - a0)
    at = 0
    while at < len(ca):
        end = max(int(np.searchsorted(many, (many[at - 1] if at else 0) + 5_000_000)), at + 1)
        c = (a1 - a0)[at:end]
        r = np.repeat(np.arange(at, end), c)
        j = a0[r] + np.arange(c.sum()) - np.repeat(np.cumsum(c) - c, c)
        x, y = ia[r], ib[j]
        ok = ((ha[x] > lb[y]) & (la[x] < hb[y])).all(axis=1)
        out.append(np.unique(x[ok] * len(B) + y[ok]))
        at = end
    key = np.unique(np.concatenate(out)) if out else np.zeros(0, np.int64)
    return np.c_[key // len(B), key % len(B)]


def _by_edges(P: np.ndarray, n: np.ndarray, T3: np.ndarray) -> tuple:
    for i in range(3):
        a, b = T3[:, i, :2], T3[:, (i + 1) % 3, :2]
        e = b - a
        d = e[:, 0, None] * (P[:, :, 1] - a[:, 1, None]) - e[:, 1, None] * (P[:, :, 0] - a[:, 0, None])
        P, n = _cut(P, n, d)
        some = n > 2
        if not some.all():
            P, n, T3 = P[some], n[some], T3[some]
            yield some
        else:
            yield None
    yield P, n


def _overlap(P, n, T3, *carry) -> tuple:
    for step in _by_edges(P, n, T3):
        if isinstance(step, tuple):
            return (*step, *carry)
        if step is not None:
            carry = tuple(c[step] for c in carry)
    return (P, n, *carry)


def _outline(ring, o) -> np.ndarray | None:
    if not ring:
        return None
    import manifold3d as mf

    r = np.asarray([[float(p[0]), float(p[1])] for p in ring]) / 1000.0 - o[:2]
    if len(r) < 3:
        raise SiteError("An area has three corners or more.")
    if float(np.dot(r[:, 0], np.roll(r[:, 1], -1)) - np.dot(r[:, 1], np.roll(r[:, 0], -1))) < 0:
        r = r[::-1]
    return r[np.asarray(mf.triangulate([r]), np.int64)]


def between(base: dict, top: dict, ring=None) -> dict:
    """Cut and fill to turn the ground `base` into `top`, exact on the triangles of both, where both have ground."""
    if not len(base["tris"]) or not len(top["tris"]):
        raise SiteError("One of the two surfaces has no triangles.")
    o = np.append(base["verts"][:, :2].mean(axis=0) / 1000.0, 0.0)
    A, B = _faces(base, o), _faces(top, o)
    pa, pb = _planes(A), _planes(B)
    pairs = _pairs(A, B)
    inner = _outline(ring, o)
    cut = fill = area = 0.0
    high = low = 0.0
    for at in range(0, len(pairs), PAIRS):
        i, j = pairs[at:at + PAIRS].T
        P, n, g = _overlap(A[i, :, :2], np.full(len(i), 3), B[j], pb[j] - pa[i])
        parts = [(P, n, g)] if inner is None else [_overlap(P, n, np.repeat(t[None], len(P), axis=0), g) for t in inner]
        for P, n, g in parts:
            if not len(P):
                continue
            z = g[:, 0, None] * P[:, :, 0] + g[:, 1, None] * P[:, :, 1] + g[:, 2, None]
            size = _sum(P, n)
            on = (np.arange(P.shape[1]) < n[:, None]) & (size > 1e-9)[:, None]
            if on.any():
                high, low = max(high, float(z[on].max())), min(low, float(z[on].min()))
            Q = np.dstack([P, z])
            for s in (1.0, -1.0):
                U, c = _cut(Q, n, s * z)
                v = float(_sum(U, c, s * U[:, :, 2]).sum())
                fill, cut = (fill + v, cut) if s > 0 else (fill, cut + v)
            area += float(size.sum())
    if area <= 0:
        raise SiteError("The two surfaces do not lie over each other%s." % (" inside that area" if inner is not None else ""))
    return {"cut_m3": round(cut, 3), "fill_m3": round(fill, 3), "net_m3": round(cut - fill, 3), "area_m2": round(area, 3), "deepest_cut_m": round(-low, 3), "deepest_fill_m": round(high, 3)}


def report(tin: dict, ring=None, limits=SLOPES, bands: int = 8) -> dict:
    """Areas of a surface by slope and by level."""
    v = tin["verts"]
    o = np.append(v[:, :2].mean(axis=0) / 1000.0, 0.0)
    F = _faces(tin, o)
    if not len(F):
        raise SiteError("That surface has no triangles.")
    pl = _planes(F)
    inner = _outline(ring, o)
    parts = [(F[:, :, :2], np.full(len(F), 3), pl)] if inner is None else [_overlap(F[:, :, :2], np.full(len(F), 3), np.repeat(t[None], len(F), axis=0), pl) for t in inner]
    rows = []
    for P, n, g in parts:
        if len(P):
            z = g[:, 0, None] * P[:, :, 0] + g[:, 1, None] * P[:, :, 1] + g[:, 2, None]
            rows.append((np.dstack([P, z]), n, np.hypot(g[:, 0], g[:, 1])))
    plan = sum(float(_sum(Q, n).sum()) for Q, n, _ in rows)
    if plan <= 0:
        raise SiteError("That area holds no ground.")
    lim = sorted({max(float(x), 0.0) for x in limits} | {0.0})
    size, steep = np.concatenate([_sum(Q, n) for Q, n, _ in rows]), np.round(np.concatenate([s for *_, s in rows]) * 100.0, 3)
    slope = []
    for a, b in zip(lim, [*lim[1:], math.inf]):
        x = float(size[(steep >= a) & (steep < b)].sum())
        slope.append({"from": a, "to": None if b == math.inf else b, "area_m2": round(x, 2), "percent": round(x / plan * 100.0, 2)})
    on = [np.arange(Q.shape[1]) < n[:, None] for Q, n, _ in rows]
    zs = np.concatenate([Q[:, :, 2][m] for (Q, _, _), m in zip(rows, on)])
    lo, hi = float(zs.min()), float(zs.max())

    def under(level):
        out = 0.0
        for Q, n, _ in rows:
            U, c = _cut(Q, n, level - Q[:, :, 2])
            out += float(_sum(U, c).sum())
        return out

    level = []
    if hi - lo > 1e-9:
        e = np.linspace(lo, hi, max(1, min(int(bands), 40)) + 1)
        done = [0.0, *(under(x) for x in e[1:-1]), plan]
        level = [{"from": round(float(a), 3), "to": round(float(b), 3), "area_m2": round(y - x, 2), "percent": round((y - x) / plan * 100.0, 2)} for a, b, x, y in zip(e, e[1:], done, done[1:])]
    mean = sum(float(_sum(Q, n, Q[:, :, 2]).sum()) for Q, n, _ in rows) / plan
    return {"plan_area_m2": round(plan, 3), "slope_area_m2": round(float((size * np.sqrt(1.0 + (steep / 100.0) ** 2)).sum()), 3), "lowest_m": round(lo, 3), "highest_m": round(hi, 3), "mean_m": round(mean, 3),
            "mean_slope_percent": round(float((size * steep).sum()) / plan, 2), "steepest_percent": round(float(steep[size > 1e-9].max()), 2), "slopes": slope, "levels": level}


def spots(St: dict, sid: str, pts: list) -> dict:
    """Level and slope of the ground at each point, and the fall from each one to the next."""
    from app.site.store import tin_of

    tin = tin_of(St, sid)
    q = np.asarray([[float(p[0]), float(p[1])] for p in pts], float).reshape(-1, 2)
    z = T.sample(tin, q)
    e = 5.0
    gx = (T.sample(tin, q + [e, 0.0]) - T.sample(tin, q - [e, 0.0])) / (2 * e)
    gy = (T.sample(tin, q + [0.0, e]) - T.sample(tin, q - [0.0, e])) / (2 * e)
    at = q / 1000.0
    unit = 1.0
    if St.get("geo"):
        from app.site import geodesy as Z

        at, unit = Z.to_map(St["geo"], q), St["geo"]["crs"].get("unit") or 1.0
    rows = []
    for i, (x, y) in enumerate(q):
        ok = not np.isnan(z[i])
        flat = not ok or np.isnan(gx[i]) or np.isnan(gy[i])
        s = 0.0 if flat else math.hypot(gx[i], gy[i])
        rows.append({"x": float(x), "y": float(y), "z": float(z[i]) if ok else None, "east": round(float(at[i][0]), 4), "north": round(float(at[i][1]), 4), "slope_percent": None if flat else round(s * 100.0, 3),
                     "falls_to": None if s < 1e-6 else round(math.degrees(math.atan2(-gx[i], -gy[i])) % 360.0, 1)})
    legs = []
    for a, b in zip(rows, rows[1:]):
        L = math.dist((a["x"], a["y"]), (b["x"], b["y"])) / 1000.0
        d = None if a["z"] is None or b["z"] is None else (b["z"] - a["z"]) / 1000.0
        legs.append({"length_m": round(L, 3), "rise_m": None if d is None else round(d, 3), "grade_percent": None if d is None or L <= 0 else round(d / L * 100.0, 3)})
    return {"surface": sid, "unit_m": unit, "spots": rows, "legs": legs}
