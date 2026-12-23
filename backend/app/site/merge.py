import numpy as np
import pyclipper

from app.site import faces as F
from app.site import tin as T
from app.site.tin import SiteError


def _loc(tin: dict) -> dict:
    L = tin.get("_loc")
    if L is None:
        L = T._locator(tin["verts"], tin["tris"])
        tin["_loc"] = L
    return L


def crossed(tin: dict, A: np.ndarray, B: np.ndarray, touch: bool = False) -> np.ndarray:
    L = _loc(tin)
    P = tin["verts"][tin["tris"]][:, :, :2]
    n, o, size = L["n"], L["o"], L["size"]
    hit = np.zeros(len(tin["tris"]), bool)
    for a, b in zip(np.asarray(A, float)[:, :2], np.asarray(B, float)[:, :2]):
        c0 = np.floor((np.minimum(a, b) - o) / size - 1e-9).astype(int)
        c1 = np.floor((np.maximum(a, b) - o) / size + 1e-9).astype(int)
        c0, c1 = np.clip(c0, 0, n - 1), np.clip(c1, 0, n - 1)
        X, Y = np.meshgrid(np.arange(c0[0], c1[0] + 1), np.arange(c0[1], c1[1] + 1))
        X, Y = X.ravel(), Y.ravel()
        if len(X) > 4:
            d = b - a
            mx, my = o[0] + (X + 0.5) * size[0] - a[0], o[1] + (Y + 0.5) * size[1] - a[1]
            far = np.abs(mx * d[1] - my * d[0]) > (np.abs(d[1]) * size[0] + np.abs(d[0]) * size[1]) * 0.5001
            X, Y = X[~far], Y[~far]
        cell = Y * n + X
        s, e = L["start"][cell], L["start"][cell + 1]
        if not (e > s).any():
            continue
        t = np.unique(np.concatenate([L["tid"][i:j] for i, j in zip(s, e)]))
        t = t[~hit[t]]
        if not len(t):
            continue
        q = P[t]
        d = b - a
        side = d[0] * (q[:, :, 1] - a[1]) - d[1] * (q[:, :, 0] - a[0])
        tol = 1e-6 * max(float(np.hypot(*d)), 1.0)
        cut = (side.min(axis=1) < -tol) & (side.max(axis=1) > tol) if not touch else (side.min(axis=1) <= tol) & (side.max(axis=1) >= -tol)
        for i in range(3):
            u, v = q[:, i], q[:, (i + 1) % 3]
            w = v - u
            ref = w[:, 0] * (q[:, (i + 2) % 3, 1] - u[:, 1]) - w[:, 1] * (q[:, (i + 2) % 3, 0] - u[:, 0])
            sa = w[:, 0] * (a[1] - u[:, 1]) - w[:, 1] * (a[0] - u[:, 0])
            sb = w[:, 0] * (b[1] - u[:, 1]) - w[:, 1] * (b[0] - u[:, 0])
            k = np.sign(ref)
            eps = 1e-6 * np.hypot(w[:, 0], w[:, 1])
            cut &= (np.maximum(sa * k, sb * k) >= -eps) if touch else (np.maximum(sa * k, sb * k) > eps)
        hit[t[cut]] = True
    return hit


def _even_odd(rings: list, xy: np.ndarray) -> np.ndarray:
    out = np.zeros(len(xy), bool)
    for r in rings:
        a = np.asarray(r, float)
        lo, hi = a.min(axis=0), a.max(axis=0)
        near = np.nonzero(np.all((xy >= lo) & (xy <= hi), axis=1))[0]
        if not len(near):
            continue
        x, y = xy[near, 0], xy[near, 1]
        flip = np.zeros(len(near), bool)
        b = np.roll(a, -1, axis=0)
        for (x0, y0), (x1, y1) in zip(a, b):
            if y0 == y1:
                continue
            flip ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
        out[near] ^= flip
    return out


def _loops(tris: np.ndarray, verts: np.ndarray) -> list:
    a = verts[tris]
    ar = (a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0])
    tris = np.where((ar < 0)[:, None], tris[:, [0, 2, 1]], tris)
    seen = {}
    for t in tris.tolist():
        for u, v in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            if (v, u) in seen:
                del seen[(v, u)]
            else:
                seen[(u, v)] = True
    nxt = {}
    for u, v in seen:
        nxt.setdefault(u, []).append(v)
    out = []
    while nxt:
        u0 = next(iter(nxt))
        loop, u = [u0], u0
        while True:
            vs = nxt.get(u)
            if not vs:
                break
            v = vs.pop()
            if not vs:
                del nxt[u]
            if v == u0:
                break
            loop.append(v)
            u = v
        if len(loop) >= 3:
            out.append(loop)
    return out


def paste(ex: dict, V: np.ndarray, tris: np.ndarray) -> dict:
    import manifold3d as mf
    from scipy.spatial import cKDTree

    rings = F.outline(V, tris)
    if not rings:
        raise SiteError("There is nothing to paste into the surface.")
    add = {"verts": np.asarray(V, float), "tris": np.asarray(tris, np.int64)}
    ev, et = ex["verts"], ex["tris"]
    A = np.vstack([np.asarray(r) for r in rings])
    B = np.vstack([np.roll(np.asarray(r), -1, axis=0) for r in rings])
    inside = _even_odd(rings, ev[:, :2])
    hit = crossed(ex, A, B, True) | inside[et].any(axis=1)
    if not hit.any():
        raise SiteError("The new ground lies outside the surface.")
    H = _loops(et[hit], ev)
    pc = pyclipper.Pyclipper()
    for r in H:
        pc.AddPath(F._ints(ev[r][:, :2]), pyclipper.PT_SUBJECT, True)
    for r in rings:
        pc.AddPath(F._ints(r), pyclipper.PT_CLIP, True)
    left = pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
    left = [np.asarray(r, float) / F.Q for r in left if abs(pyclipper.Area(r)) > F.TINY * F.Q]
    parts_v, parts_t = [], []
    lost = []
    if left:
        xy = np.vstack(left)
        t = np.asarray(mf.triangulate([r - xy[0] for r in left]), np.int64).reshape(-1, 3)
        z = np.full(len(xy), np.nan)
        hv = np.unique(np.concatenate([np.asarray(r) for r in H]))
        for src, tol in ((ev[hv], 0.05), (add["verts"], 5.0)):
            d, i = cKDTree(src[:, :2]).query(xy)
            use = np.isnan(z) & (d <= tol)
            z[use] = src[i[use], 2]
        for src in (add, ex):
            m = np.isnan(z)
            if m.any():
                z[m] = T.sample(src, xy[m])
        z = np.where(np.isnan(z), np.nanmean(z), z)
        sv = np.c_[xy, z]
        used = np.setdiff1d(np.unique(et[hit]), np.unique(et[~hit]))
        used = used[~inside[used]]
        if len(used):
            d, _ = cKDTree(xy).query(ev[used, :2])
            lost = used[d > 0.05]
        sv, t = _insert(sv, t, ev[lost]) if len(lost) else (sv, t)
        parts_v.append(sv)
        parts_t.append(t)
    keep = et[~hit]
    used, inv = np.unique(keep, return_inverse=True) if len(keep) else (np.zeros(0, np.int64), np.zeros(0, np.int64))
    allv = [ev[used]] + parts_v + [add["verts"]]
    allt, base = [inv.reshape(-1, 3)], len(used)
    for v, t in zip(parts_v + [add["verts"]], parts_t + [add["tris"]]):
        allt.append(t + base)
        base += len(v)
    return {**weld(np.vstack(allv), np.vstack(allt)), "rings": rings}


def weld(v: np.ndarray, t: np.ndarray, step: float = 1.0) -> dict:
    _, first, inv = np.unique(np.round(v / step), axis=0, return_index=True, return_inverse=True)
    t = inv.reshape(-1)[t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    v = v[first]
    P = v[t]
    ar = (P[:, 1, 0] - P[:, 0, 0]) * (P[:, 2, 1] - P[:, 0, 1]) - (P[:, 1, 1] - P[:, 0, 1]) * (P[:, 2, 0] - P[:, 0, 0])
    t = np.where((ar < 0)[:, None], t[:, [0, 2, 1]], t)
    return {"verts": v, "tris": t}


def _insert(v: np.ndarray, t: np.ndarray, pts: np.ndarray) -> tuple:
    V, TT = v.tolist(), t.tolist()
    for p in pts.tolist():
        P = np.asarray(V)[np.asarray(TT)][:, :, :2]
        a, b, c = P[:, 0], P[:, 1], P[:, 2]
        s = np.stack([(q[:, 0] - r[:, 0]) * (p[1] - r[:, 1]) - (q[:, 1] - r[:, 1]) * (p[0] - r[:, 0]) for r, q in ((a, b), (b, c), (c, a))])
        w = np.nonzero(((s >= 0).all(axis=0) | (s <= 0).all(axis=0)))[0]
        if not len(w):
            continue
        k = int(w[0])
        i, j, m = TT[k]
        n = len(V)
        V.append(p)
        TT[k] = [i, j, n]
        TT += [[j, m, n], [m, i, n]]
    return np.asarray(V), np.asarray(TT, np.int64)
