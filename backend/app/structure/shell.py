import math

import numpy as np

from app.structure import frame as F

NAME = "shells"
DEFAULTS = {"on": False, "size": 500.0, "base": "", "lines": [], "openings": {}, "exclude": [], "offsets": "off", "subgrade": 0.0, "roofs": True}
OFFSETS = ("auto", "on", "off")
HSPRING = 0.1
KAPPA = 5.0 / 6.0
MAX_ELEMENTS = 40000
A3 = 1.0 / math.sqrt(3.0)
QG = np.array([[-A3, -A3], [A3, -A3], [A3, A3], [-A3, A3]])
QN = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]])
TG = np.array([[2 / 3.0, 1 / 6.0, 1 / 6.0], [1 / 6.0, 2 / 3.0, 1 / 6.0], [1 / 6.0, 1 / 6.0, 2 / 3.0]])
UNITS = {"w": "mm", "u": "mm", "mx": "kNm/m", "my": "kNm/m", "mxy": "kNm/m", "nx": "kN/m", "ny": "kN/m", "nxy": "kN/m", "vm": "MPa", "vm_top": "MPa", "vm_bot": "MPa",
         "as_x_bot": "mm2/m", "as_x_top": "mm2/m", "as_y_bot": "mm2/m", "as_y_top": "mm2/m", "p": "kN/m2"}


def settings(S: dict) -> dict:
    raw = S.get("shells") or {}
    out = {k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    out.update({k: v for k, v in raw.items() if k in DEFAULTS})
    return out


def _nu(mat: dict) -> float:
    return min(max(mat["E"] / (2.0 * mat["G"]) - 1.0, 0.0), 0.3)


def _dmat(E: float, nu: float) -> np.ndarray:
    return E / (1.0 - nu * nu) * np.array([[1.0, nu, 0.0], [nu, 1.0, 0.0], [0.0, 0.0, (1.0 - nu) / 2.0]])


def _tr(a: np.ndarray) -> np.ndarray:
    return np.transpose(a, (0, 2, 1))


def _qshape(xi: float, eta: float):
    N = 0.25 * np.array([(1 - xi) * (1 - eta), (1 + xi) * (1 - eta), (1 + xi) * (1 + eta), (1 - xi) * (1 + eta)])
    dN = 0.25 * np.array([[-(1 - eta), (1 - eta), (1 + eta), -(1 + eta)], [-(1 - xi), -(1 + xi), (1 + xi), (1 - xi)]])
    return N, dN


def quads(xy: np.ndarray, E, nu, G, t) -> tuple:
    n = len(xy)
    E, nu, G, t = (np.broadcast_to(np.asarray(v, float), (n,)) for v in (E, nu, G, t))
    c = E / (1.0 - nu * nu)
    D0 = np.zeros((n, 3, 3))
    D0[:, 0, 0] = D0[:, 1, 1] = c
    D0[:, 0, 1] = D0[:, 1, 0] = c * nu
    D0[:, 2, 2] = c * (1.0 - nu) / 2.0
    Dm = D0 * t[:, None, None]
    Db = D0 * (t ** 3 / 12.0)[:, None, None]
    ds = KAPPA * G * t
    gam = E / (2.0 * (1.0 + nu)) * t
    K = np.zeros((n, 24, 24))
    Kua = np.zeros((n, 24, 4))
    Kaa = np.zeros((n, 4, 4))
    _, dN0 = _qshape(0.0, 0.0)
    J0 = np.einsum("ij,njk->nik", dN0, xy)
    det0 = J0[:, 0, 0] * J0[:, 1, 1] - J0[:, 0, 1] * J0[:, 1, 0]
    inv0 = np.stack([np.stack([J0[:, 1, 1], -J0[:, 0, 1]], -1), np.stack([-J0[:, 1, 0], J0[:, 0, 0]], -1)], 1) / det0[:, None, None]
    tie = {}
    for name, (xi, eta) in (("B", (0.0, -1.0)), ("D", (0.0, 1.0)), ("A", (-1.0, 0.0)), ("C", (1.0, 0.0))):
        N, dN = _qshape(xi, eta)
        Jt = np.einsum("ij,njk->nik", dN, xy)
        r = 0 if name in ("B", "D") else 1
        row = np.zeros((n, 24))
        row[:, 2::6] = dN[r]
        row[:, 4::6] = Jt[:, r, 0][:, None] * N[None, :]
        row[:, 3::6] = -Jt[:, r, 1][:, None] * N[None, :]
        tie[name] = row
    Bm_g, Ba_g, Bb_g, dets = [], [], [], []
    load = np.zeros((n, 4))
    hb = np.zeros((n, 3, 4, 4))
    for (xi, eta) in QG:
        N, dN = _qshape(xi, eta)
        J = np.einsum("ij,njk->nik", dN, xy)
        det = J[:, 0, 0] * J[:, 1, 1] - J[:, 0, 1] * J[:, 1, 0]
        inv = np.stack([np.stack([J[:, 1, 1], -J[:, 0, 1]], -1), np.stack([-J[:, 1, 0], J[:, 0, 0]], -1)], 1) / det[:, None, None]
        dX = np.einsum("nij,jk->nik", inv, dN)
        Bm = np.zeros((n, 3, 24))
        Bm[:, 0, 0::6] = dX[:, 0]
        Bm[:, 1, 1::6] = dX[:, 1]
        Bm[:, 2, 0::6] = dX[:, 1]
        Bm[:, 2, 1::6] = dX[:, 0]
        dP = np.array([[-2.0 * xi, 0.0], [0.0, -2.0 * eta]])
        dPx = np.einsum("nij,jk->nik", inv0, dP) * (det0 / det)[:, None, None]
        Ba = np.zeros((n, 3, 4))
        Ba[:, 0, 0:2] = dPx[:, 0]
        Ba[:, 1, 2:4] = dPx[:, 1]
        Ba[:, 2, 0:2] = dPx[:, 1]
        Ba[:, 2, 2:4] = dPx[:, 0]
        Bd = np.zeros((n, 24))
        Bd[:, 5::6] = N
        Bd[:, 1::6] -= 0.5 * dX[:, 0]
        Bd[:, 0::6] += 0.5 * dX[:, 1]
        Bb = np.zeros((n, 3, 24))
        Bb[:, 0, 4::6] = dX[:, 0]
        Bb[:, 1, 3::6] = -dX[:, 1]
        Bb[:, 2, 4::6] = dX[:, 1]
        Bb[:, 2, 3::6] = -dX[:, 0]
        gr = 0.5 * (1 - eta) * tie["B"] + 0.5 * (1 + eta) * tie["D"]
        gs = 0.5 * (1 - xi) * tie["A"] + 0.5 * (1 + xi) * tie["C"]
        Bs = np.einsum("nij,njk->nik", inv, np.stack([gr, gs], 1))
        w = det
        DBm = Dm @ Bm
        K += _tr(Bm) @ DBm * w[:, None, None]
        K += _tr(Bb) @ (Db @ Bb) * w[:, None, None]
        K += _tr(Bs) @ Bs * (ds * w)[:, None, None]
        K += Bd[:, :, None] * Bd[:, None, :] * (gam * w)[:, None, None]
        Kua += _tr(DBm) @ Ba * w[:, None, None]
        Kaa += _tr(Ba) @ (Dm @ Ba) * w[:, None, None]
        load += N[None, :] * w[:, None]
        gx, gy = dX[:, 0], dX[:, 1]
        hb[:, 0] += np.einsum("ni,nj->nij", gx, gx) * w[:, None, None]
        hb[:, 1] += np.einsum("ni,nj->nij", gy, gy) * w[:, None, None]
        hb[:, 2] += (np.einsum("ni,nj->nij", gx, gy) + np.einsum("ni,nj->nij", gy, gx)) * w[:, None, None]
        Bm_g.append(Bm)
        Ba_g.append(Ba)
        Bb_g.append(Bb)
    Ca = np.linalg.solve(Kaa, np.transpose(Kua, (0, 2, 1)))
    K -= np.einsum("nia,naj->nij", Kua, Ca)
    rec_g = []
    mc = np.zeros((n, 3, 24))
    for g in range(4):
        rm = np.einsum("nij,njk->nik", Dm, Bm_g[g] - np.einsum("nia,naj->nij", Ba_g[g], Ca))
        mc += 0.25 * rm
        rb = -np.einsum("nij,njk->nik", Db, Bb_g[g])
        rec_g.append(np.concatenate([rm, rb], 1))
    ext = np.array([_qshape(*(QN[i] * math.sqrt(3.0)))[0] for i in range(4)])
    rec = np.einsum("ig,gnrk->nirk", ext, np.stack(rec_g))
    return 0.5 * (K + np.transpose(K, (0, 2, 1))), rec, load, {"hb": hb, "mc": mc}


def tris(xy: np.ndarray, E, nu, G, t) -> tuple:
    n = len(xy)
    E, nu, G, t = (np.broadcast_to(np.asarray(v, float), (n,)) for v in (E, nu, G, t))
    c = E / (1.0 - nu * nu)
    D0 = np.zeros((n, 3, 3))
    D0[:, 0, 0] = D0[:, 1, 1] = c
    D0[:, 0, 1] = D0[:, 1, 0] = c * nu
    D0[:, 2, 2] = c * (1.0 - nu) / 2.0
    Dm = D0 * t[:, None, None]
    Db = D0 * (t ** 3 / 12.0)[:, None, None]
    gam = E / (2.0 * (1.0 + nu)) * t
    x, y = xy[:, :, 0], xy[:, :, 1]
    b = np.stack([y[:, 1] - y[:, 2], y[:, 2] - y[:, 0], y[:, 0] - y[:, 1]], 1)
    cc = np.stack([x[:, 2] - x[:, 1], x[:, 0] - x[:, 2], x[:, 1] - x[:, 0]], 1)
    A = 0.5 * (b[:, 0] * cc[:, 1] - b[:, 1] * cc[:, 0])
    dLx, dLy = b / (2 * A)[:, None], cc / (2 * A)[:, None]
    K = np.zeros((n, 18, 18))
    Bm = np.zeros((n, 3, 18))
    Bm[:, 0, 0::6] = dLx
    Bm[:, 1, 1::6] = dLy
    Bm[:, 2, 0::6] = dLy
    Bm[:, 2, 1::6] = dLx
    K += _tr(Bm) @ (Dm @ Bm) * A[:, None, None]
    for L in TG:
        Bd = np.zeros((n, 18))
        Bd[:, 5::6] = L
        Bd[:, 1::6] -= 0.5 * dLx
        Bd[:, 0::6] += 0.5 * dLy
        K += np.einsum("ni,nj->nij", Bd, Bd) * (gam * A / 3.0)[:, None, None]
    T = np.zeros((n, 12, 9))
    Mg = np.array([[0.0, -1.0], [1.0, 0.0]])
    for i in range(3):
        T[:, 2 * i:2 * i + 2, 3 * i + 1:3 * i + 3] = Mg
    for k, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
        d = xy[:, j] - xy[:, i]
        Lk = np.linalg.norm(d, axis=1)
        s = d / Lk[:, None]
        nn = np.stack([s[:, 1], -s[:, 0]], 1)
        ss = np.einsum("ni,nj->nij", s, s)
        nnm = np.einsum("ni,nj->nij", nn, nn)
        rows = slice(6 + 2 * k, 8 + 2 * k)
        T[:, rows, 3 * j] += 1.5 / Lk[:, None] * s
        T[:, rows, 3 * i] -= 1.5 / Lk[:, None] * s
        for m in (i, j):
            T[:, rows, 3 * m + 1:3 * m + 3] += np.einsum("nij,jk->nik", -0.25 * ss + 0.5 * nnm, Mg)
    mids = ((0, 1), (1, 2), (2, 0))

    def bq(L):
        dNx = np.zeros((n, 6))
        dNy = np.zeros((n, 6))
        for i in range(3):
            dNx[:, i] = (4 * L[i] - 1) * dLx[:, i]
            dNy[:, i] = (4 * L[i] - 1) * dLy[:, i]
        for k, (i, j) in enumerate(mids):
            dNx[:, 3 + k] = 4 * (L[i] * dLx[:, j] + L[j] * dLx[:, i])
            dNy[:, 3 + k] = 4 * (L[i] * dLy[:, j] + L[j] * dLy[:, i])
        B = np.zeros((n, 3, 12))
        B[:, 0, 0::2] = dNx
        B[:, 1, 1::2] = dNy
        B[:, 2, 0::2] = dNy
        B[:, 2, 1::2] = dNx
        return np.einsum("nij,njk->nik", B, T)

    pmap = [6 * i + k for i in range(3) for k in (2, 3, 4)]
    Kb = np.zeros((n, 9, 9))
    for L in TG:
        B = bq(L)
        Kb += _tr(B) @ (Db @ B) * (A / 3.0)[:, None, None]
    K[:, np.array(pmap)[:, None], np.array(pmap)[None, :]] += Kb
    rec = np.zeros((n, 3, 6, 18))
    rm = np.einsum("nij,njk->nik", Dm, Bm)
    for i in range(3):
        rb = np.zeros((n, 3, 18))
        rb[:, :, pmap] = np.einsum("nij,njk->nik", Db, bq(np.eye(3)[i]))
        rec[:, i, 0:3, :] = rm
        rec[:, i, 3:6, :] = rb
    load = np.repeat((A / 3.0)[:, None], 3, 1)
    hb = np.stack([np.einsum("ni,nj->nij", dLx, dLx), np.einsum("ni,nj->nij", dLy, dLy), np.einsum("ni,nj->nij", dLx, dLy) + np.einsum("ni,nj->nij", dLy, dLx)], 1) * A[:, None, None, None]
    return 0.5 * (K + np.transpose(K, (0, 2, 1))), rec, load, {"hb": hb, "mc": rm}


def _inpoly(P: np.ndarray, ring: np.ndarray) -> np.ndarray:
    x, y = P[:, 0], P[:, 1]
    c = np.zeros(len(P), bool)
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        if y0 == y1:
            continue
        c ^= ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
    return c


def _bdist(P: np.ndarray, ring: np.ndarray) -> np.ndarray:
    a = ring
    b = np.roll(ring, -1, axis=0)
    d = b - a
    L2 = np.maximum(np.einsum("ij,ij->i", d, d), 1e-300)
    out = np.full(len(P), np.inf)
    for s in range(0, len(P), 4096):
        Q = P[s:s + 4096]
        t = np.clip(np.einsum("pij,ij->pi", Q[:, None, :] - a[None], d) / L2, 0.0, 1.0)
        C = a[None] + t[:, :, None] * d[None]
        out[s:s + 4096] = np.min(np.linalg.norm(C - Q[:, None, :], axis=2), axis=1)
    return out


def _in_dom(pan: dict, P: np.ndarray, tol: float) -> np.ndarray:
    P = np.atleast_2d(np.asarray(P, float))
    ok = _inpoly(P, pan["outer"]) | (_bdist(P, pan["outer"]) <= tol)
    for hole in pan["holes"]:
        ok &= ~(_inpoly(P, hole) & (_bdist(P, hole) > tol))
    return ok


def _cross(a, b) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _spans(pan: dict, p0: np.ndarray, dd: np.ndarray, tol: float, lo: float = -np.inf, hi: float = np.inf) -> list:
    ts = [v for v in (lo, hi) if np.isfinite(v)]
    for loop in [pan["outer"]] + pan["holes"]:
        for i in range(len(loop)):
            a, b = loop[i], loop[(i + 1) % len(loop)]
            e = b - a
            da, db = _cross(dd, a - p0), _cross(dd, b - p0)
            if abs(da) <= tol and abs(db) <= tol:
                ts += [float(np.dot(a - p0, dd)), float(np.dot(b - p0, dd))]
                continue
            den = _cross(dd, e)
            if abs(den) > 1e-12:
                s = _cross(p0 - a, dd) / -den
                if -1e-9 <= s <= 1 + 1e-9:
                    ts.append(float(_cross(e, a - p0) / -den))
    ts = sorted(t for t in ts if lo - 1e-9 <= t <= hi + 1e-9)
    if len(ts) < 2:
        return []
    mids = [(t0, t1) for t0, t1 in zip(ts, ts[1:]) if t1 - t0 > 1e-6]
    if not mids:
        return []
    inside = _in_dom(pan, np.array([p0 + dd * (t0 + t1) / 2.0 for t0, t1 in mids]), tol)
    out = []
    for (t0, t1), ok in zip(mids, inside):
        if not ok:
            continue
        if out and abs(out[-1][1] - t0) < 1e-6:
            out[-1][1] = t1
        else:
            out.append([t0, t1])
    return [(a, b) for a, b in out if b - a > tol]


def _to2(pan: dict, X) -> np.ndarray:
    X = np.asarray(X, float) - pan["O"]
    return np.stack([X @ pan["e1"], X @ pan["e2"]], -1)


def _to3(pan: dict, p) -> np.ndarray:
    p = np.asarray(p, float)
    return pan["O"] + p[..., 0:1] * pan["e1"] + p[..., 1:2] * pan["e2"]


def _cluster(P: np.ndarray, tol: float) -> np.ndarray:
    from scipy.spatial import cKDTree

    if not len(P):
        return P
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    pairs = cKDTree(P).query_pairs(tol, output_type="ndarray")
    if not len(pairs):
        return P
    _, lab = connected_components(coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(P), len(P))), directed=False)
    _, first = np.unique(lab, return_index=True)
    return P[np.sort(first)]


def _flip_recover(P: np.ndarray, T: list, cons: set) -> list:
    edges = {}
    for k, t in enumerate(T):
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            edges.setdefault((min(a, b), max(a, b)), []).append(k)

    def orient(a, b, c):
        return (P[b, 0] - P[a, 0]) * (P[c, 1] - P[a, 1]) - (P[b, 1] - P[a, 1]) * (P[c, 0] - P[a, 0])

    def crosses(e, a, b):
        p, q = e
        if p in (a, b) or q in (a, b):
            return False
        return orient(a, b, p) * orient(a, b, q) < 0 and orient(p, q, a) * orient(p, q, b) < 0

    for a, b in sorted(cons):
        if (a, b) in edges:
            continue
        queue = [e for e in edges if crosses(e, a, b)]
        guard = 0
        while queue and guard < 20 * len(queue) + 200:
            guard += 1
            e = queue.pop(0)
            ts = edges.get(e)
            if not ts or len(ts) != 2:
                continue
            p, q = e
            r = [v for v in T[ts[0]] if v not in e][0]
            s = [v for v in T[ts[1]] if v not in e][0]
            if not (orient(p, q, r) * orient(p, q, s) < 0 and orient(r, s, p) * orient(r, s, q) < 0):
                queue.append(e)
                continue
            k1, k2 = ts
            for k in (k1, k2):
                t = T[k]
                for i in range(3):
                    u, v = t[i], t[(i + 1) % 3]
                    lst = edges.get((min(u, v), max(u, v)))
                    if lst and k in lst:
                        lst.remove(k)
            del edges[e]
            t1 = [p, s, r] if orient(p, s, r) > 0 else [p, r, s]
            t2 = [s, q, r] if orient(s, q, r) > 0 else [s, r, q]
            T[k1], T[k2] = t1, t2
            for k in (k1, k2):
                t = T[k]
                for i in range(3):
                    u, v = t[i], t[(i + 1) % 3]
                    edges.setdefault((min(u, v), max(u, v)), []).append(k)
            ne = (min(r, s), max(r, s))
            if crosses(ne, a, b):
                queue.append(ne)
    for k in [k for k, ts in edges.items() if not ts]:
        del edges[k]
    return T


def _angles_ok(Q: np.ndarray) -> float:
    worst = 1.0
    for i in range(4):
        a, b, c = Q[i - 1], Q[i], Q[(i + 1) % 4]
        u, v = c - b, a - b
        cr = _cross(u, v)
        if cr <= 0:
            return 0.0
        ang = math.degrees(math.atan2(cr, float(np.dot(u, v))))
        worst = min(worst, 1.0 - abs(ang - 90.0) / 90.0)
    return worst


def mesh2d(pan: dict, fixed: np.ndarray, cons: list, size: float, keys: np.ndarray, tol: float) -> tuple:
    from scipy.spatial import Delaunay, cKDTree

    lo = np.min(pan["outer"], axis=0)
    hi = np.max(pan["outer"], axis=0)
    axes = []
    for d in range(2):
        ks = sorted(set([lo[d], hi[d]] + [float(v) for v in keys[:, d] if lo[d] - 1 <= v <= hi[d] + 1]))
        merged = [ks[0]]
        for v in ks[1:]:
            if v - merged[-1] > 0.3 * size:
                merged.append(v)
        merged[-1] = max(merged[-1], hi[d])
        line = [merged[0]]
        for v0, v1 in zip(merged, merged[1:]):
            m = max(1, int(math.ceil((v1 - v0) / size - 1e-6)))
            line += list(np.linspace(v0, v1, m + 1)[1:])
        axes.append(np.asarray(line))
    X, Y = np.meshgrid(axes[0], axes[1], indexing="ij")
    G = np.c_[X.ravel(), Y.ravel()]
    G = G[_in_dom(pan, G, -1e-6) & (_bdist(G, pan["outer"]) > 1e-6)] if len(G) else G
    if len(G) and len(fixed):
        dfix, _ = cKDTree(fixed).query(G)
        G = G[dfix > 0.5 * size]
    if len(G) and cons:
        A = fixed[[c[0] for c in cons]]
        B = fixed[[c[1] for c in cons]]
        D = B - A
        L2 = np.maximum(np.einsum("ij,ij->i", D, D), 1e-300)
        keep = np.ones(len(G), bool)
        for s in range(0, len(G), 2048):
            Q = G[s:s + 2048]
            t = np.clip(np.einsum("pij,ij->pi", Q[:, None, :] - A[None], D) / L2, 0.0, 1.0)
            dist = np.min(np.linalg.norm(A[None] + t[:, :, None] * D[None] - Q[:, None, :], axis=2), axis=1)
            keep[s:s + 2048] = dist > 0.35 * size
        G = G[keep]
    P = np.vstack([fixed, G]) if len(G) else fixed.copy()
    if len(P) < 3:
        return P, np.zeros((0, 4), int), np.zeros((0, 3), int)
    try:
        tri = Delaunay(P)
    except Exception:
        return P, np.zeros((0, 4), int), np.zeros((0, 3), int)
    T = []
    for t in tri.simplices.tolist():
        a, b, c = t
        o = (P[b, 0] - P[a, 0]) * (P[c, 1] - P[a, 1]) - (P[b, 1] - P[a, 1]) * (P[c, 0] - P[a, 0])
        if abs(o) > 1e-12 * size * size:
            T.append([a, b, c] if o > 0 else [a, c, b])
    cset = {(min(a, b), max(a, b)) for a, b in cons if a != b}
    T = np.asarray(_flip_recover(P, T, cset), int)
    if not len(T):
        return P, np.zeros((0, 4), int), np.zeros((0, 3), int)
    C = P[T].mean(axis=1)
    ok = _inpoly(C, pan["outer"])
    for hole in pan["holes"]:
        ok &= ~_inpoly(C, hole)
    T = T[ok]
    edges = {}
    for k, t in enumerate(T.tolist()):
        for i in range(3):
            a, b = t[i], t[(i + 1) % 3]
            edges.setdefault((min(a, b), max(a, b)), []).append((k, i))
    cand = []
    for e, ts in edges.items():
        if len(ts) != 2 or e in cset:
            continue
        (k1, i1), (k2, i2) = ts
        t1, t2 = T[k1], T[k2]
        u, v, r = t1[i1], t1[(i1 + 1) % 3], t1[(i1 + 2) % 3]
        s = t2[(i2 + 2) % 3]
        quad = [u, s, v, r]
        q = _angles_ok(P[quad])
        if q >= 0.45:
            cand.append((q, k1, k2, quad))
    cand.sort(key=lambda c: -c[0])
    used = np.zeros(len(T), bool)
    Q4 = []
    for q, k1, k2, quad in cand:
        if used[k1] or used[k2]:
            continue
        used[k1] = used[k2] = True
        Q4.append(quad)
    Q4 = np.asarray(Q4, int).reshape(-1, 4)
    T3 = T[~used]
    nfix = len(fixed)
    if len(P) > nfix:
        nb = [set() for _ in range(len(P))]
        for el in list(Q4) + list(T3):
            m = len(el)
            for i in range(m):
                nb[el[i]].add(el[(i + 1) % m])
                nb[el[(i + 1) % m]].add(el[i])
        free = [i for i in range(nfix, len(P)) if nb[i]]

        def worst(Pc):
            a = Pc[Q4] if len(Q4) else np.zeros((0, 4, 2))
            vals = []
            if len(a):
                for i in range(4):
                    e1, e2 = a[:, (i + 1) % 4] - a[:, i], a[:, i - 1] - a[:, i]
                    vals.append(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
            b = Pc[T3] if len(T3) else np.zeros((0, 3, 2))
            if len(b):
                e1, e2 = b[:, 1] - b[:, 0], b[:, 2] - b[:, 0]
                vals.append(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
            return min((float(np.min(v)) for v in vals if len(v)), default=1.0)

        for _ in range(3):
            Pn = P.copy()
            for i in free:
                Pn[i] = np.mean(P[list(nb[i])], axis=0)
            if worst(Pn) > 1e-3 * size * size:
                P = Pn
            else:
                break
    return P, Q4, T3


def _mode(zs: np.ndarray, tol: float, ref: float) -> float:
    zs = np.sort(np.asarray(zs, float))
    best = None
    i = 0
    while i < len(zs):
        j = i
        while j + 1 < len(zs) and zs[j + 1] - zs[i] <= tol:
            j += 1
        z = float(np.median(zs[i:j + 1]))
        key = (-(j - i + 1), abs(z - ref))
        if best is None or key < best[0]:
            best = (key, z)
        i = j + 1
    return best[1] if best else ref


def _thickness(e: dict) -> float:
    core = [l["thickness"] for l in e.get("layers") or [] if l.get("core")]
    return float(sum(core) if core else e.get("thickness") or 0.0)


def _halfclip(P: np.ndarray, a: np.ndarray, b: float) -> np.ndarray:
    out = []
    for i in range(len(P)):
        p, q = P[i], P[(i + 1) % len(P)]
        fp, fq = float(a @ p + b), float(a @ q + b)
        if fp <= 1e-9:
            out.append(p)
        if (fp < -1e-9 and fq > 1e-9) or (fp > 1e-9 and fq < -1e-9):
            out.append(p + (q - p) * fp / (fp - fq))
    return np.asarray(out, float).reshape(-1, 2)


def _area2(ring: np.ndarray) -> float:
    return 0.5 * float(np.dot(ring[:, 0], np.roll(ring[:, 1], -1)) - np.dot(ring[:, 1], np.roll(ring[:, 0], -1)))


def _flat(z: float):
    return lambda Q: np.full(len(Q), z)


def _roofs(h: dict, e: dict, tol: float) -> list:
    from app.building import model as M

    ring = np.asarray(e.get("outline") or [], float).reshape(-1, 2)
    t = float(e.get("thickness") or 0.0)
    if t <= 0 or len(ring) < 3:
        return []
    if _area2(ring) < 0:
        ring = ring[::-1]
    zb = M.base_z(h, e)
    slope = math.radians(float(e.get("slope") or 0.0))
    if e.get("roof", "flat") == "flat" or slope <= 0:
        return [{"kind": "roof", "O": np.array([0.0, 0.0, zb + t / 2.0]), "e1": np.eye(3)[0], "e2": np.eye(3)[1], "n": np.eye(3)[2], "outer": ring, "flat": True}]
    n = len(ring)
    turns = [_cross(ring[i] - ring[i - 1], ring[(i + 1) % n] - ring[i]) for i in range(n)]
    if e["roof"] == "hip" and min(turns) < -1e-9:
        return []
    c, k = math.cos(slope), math.tan(slope)
    nin = []
    for i in range(n):
        d = (ring[(i + 1) % n] - ring[i]) / np.linalg.norm(ring[(i + 1) % n] - ring[i])
        nin.append((d, np.array([-d[1], d[0]])))
    edges = range(n) if e["roof"] == "hip" else [int(e.get("edge", 0)) % n]
    out = []
    for i in edges:
        d, ni = nin[i]
        p0 = ring[i]
        poly = ring
        if e["roof"] == "hip":
            for j in range(n):
                if j != i:
                    poly = _halfclip(poly, ni - nin[j][1], float(-(p0 @ ni) + ring[j] @ nin[j][1]))
                    if len(poly) < 3:
                        break
        if len(poly) < 3 or abs(_area2(poly)) < tol * tol:
            continue
        z0 = zb + t / (2.0 * c)
        e2 = np.array([ni[0] * c, ni[1] * c, math.sin(slope)])
        e1 = np.array([d[0], d[1], 0.0])
        outer = np.stack([(poly - p0) @ d, ((poly - p0) @ ni) / c], 1)
        out.append({"kind": "roof", "O": np.array([p0[0], p0[1], z0]), "e1": e1, "e2": e2, "n": np.cross(e1, e2), "outer": outer, "flat": False, "plan": poly,
                    "zat": (lambda Q, p0=p0, ni=ni, z0=z0: z0 + k * ((np.asarray(Q, float)[:, :2] - p0) @ ni))})
    return out


def _arc(e: dict, tol: float, size: float) -> list:
    a, b = np.asarray(e["start"], float)[:2], np.asarray(e["end"], float)[:2]
    bulge = float(e.get("bulge", 0.0))
    if abs(bulge) < 1e-9:
        return [a, b]
    theta = 4.0 * math.atan(bulge)
    chord = float(np.linalg.norm(b - a))
    r = chord / (2.0 * math.sin(abs(theta) / 2.0))
    nrm = np.array([-(b - a)[1], (b - a)[0]]) / chord
    c = (a + b) / 2.0 + nrm * math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0)) * (1 if (theta > 0) == (abs(theta) < math.pi) else -1)
    a0 = math.atan2(a[1] - c[1], a[0] - c[0])
    steps = max(1, min(max(int(math.ceil(abs(theta) / math.radians(6.0))), int(math.ceil(r * abs(theta) / size - 1e-6))), int(r * abs(theta) / (2.5 * tol))))
    pts = [c + r * np.array([math.cos(a0 + theta * k / steps), math.sin(a0 + theta * k / steps)]) for k in range(steps + 1)]
    pts[0], pts[-1] = a, b
    return pts


def _drop(h: dict, m: dict, A, B):
    from app.building import steel as ST

    e = h["elements"].get(m["parent"])
    if not e or e["kind"] != "beam" or not e.get("profile"):
        return None
    a, b = ST.axis(h, e)
    return [0.0, 0.0, float(a[2] - A[2])], [0.0, 0.0, float(b[2] - B[2])]


def _rests(h: dict, model: dict, ring: np.ndarray, ztop: float, t: float, tol: float) -> tuple:
    N = model["nodes"]
    zmin = float(model.get("zmin", 0.0))
    lo = ztop - t - 600.0
    beams, tops, base = [], set(), set()

    def inside(P):
        P = np.asarray(P, float).reshape(-1, 2)
        return bool(np.all(_inpoly(P, ring) | (_bdist(P, ring) <= tol)))

    for k, m in enumerate(model["members"]):
        A, B = np.asarray(N[m["a"]], float), np.asarray(N[m["b"]], float)
        if m["kind"] == "beam":
            dd = m["sec"]["d"]
            if all(lo - dd <= z <= ztop + tol for z in (A[2], B[2])) and inside([A[:2], B[:2], (A[:2] + B[:2]) / 2.0]):
                beams.append((k, A, B, _drop(h, m, A, B)))
        else:
            top, bot = (m["b"], m["a"]) if B[2] >= A[2] else (m["a"], m["b"])
            if abs(N[bot][2] - zmin) <= tol:
                base.add(bot)
            P = np.asarray(N[top], float)
            if lo <= P[2] <= ztop + tol and abs(P[2] - zmin) > tol and inside(P[:2]):
                tops.add(top)
    nodes = {i for k, _, _, _ in beams for i in (model["members"][k]["a"], model["members"][k]["b"])} | tops
    return beams, nodes - base


def _panels(h: dict, S: dict, model: dict, cfg: dict, tol: float) -> list:
    from app.building import model as M

    skip = {str(x) for x in cfg.get("exclude") or []}
    kinds = ("slab", "wall", "roof") if cfg.get("roofs", True) else ("slab", "wall")
    els = [e for e in sorted(h["elements"].values(), key=lambda x: x["id"]) if e["kind"] in kinds and M.visible(h, e) and e["id"] not in skip and e.get("status") != "demolish"]
    used = sorted({m["a"] for m in model["members"]} | {m["b"] for m in model["members"]})
    NU = np.asarray([model["nodes"][i] for i in used], float).reshape(-1, 3)
    X, Y, Z = np.eye(3)
    mode = str(cfg.get("offsets") or "off")
    pans, pitched = [], []
    for e in els:
        if e["kind"] == "wall":
            continue
        t = float(e.get("thickness") or 0.0)
        ring = np.asarray(e.get("outline") or [], float).reshape(-1, 2)
        if t <= 0 or len(ring) < 3:
            continue
        holes = [np.asarray(o, float).reshape(-1, 2)[:, :2] for o in ((cfg.get("openings") or {}).get(e["id"]) or []) if len(o) >= 3]
        key, mat = F.material_of(S, e)
        if e["kind"] == "roof":
            rp = _roofs(h, e, tol)
            if not rp or not rp[0]["flat"]:
                for r in rp:
                    pitched.append(dict(r, parent=e["id"], holes=[], t=t, mat_name=key, mat=mat, base=False))
                continue
            ring = rp[0]["outer"]
            ztop = M.base_z(h, e) + t
        else:
            ztop = M.base_z(h, e)
        z = ztop - t / 2.0
        zf = None
        if len(NU):
            sel = NU[np.abs(NU[:, 2] - ztop) <= t + 600.0]
            if len(sel):
                sel = sel[_inpoly(sel[:, :2], ring) | (_bdist(sel[:, :2], ring) <= tol)]
            if len(sel):
                zf = _mode(sel[:, 2], tol, z)
        ecc = None
        if mode != "off" and model["members"]:
            beams, rest = _rests(h, model, ring, ztop, t, tol)
            low = any((A[2] + B[2] + ((dr[0][2] + dr[1][2]) if dr else 0.0)) / 2.0 < z - tol for _, A, B, dr in beams)
            if rest and (mode == "on" or low):
                ecc = {"beams": beams, "nodes": rest}
        if ecc is None and zf is not None:
            z = zf
        pans.append({"parent": e["id"], "kind": e["kind"], "O": np.array([0.0, 0.0, z]), "e1": X, "e2": Y, "n": Z, "outer": ring, "holes": holes, "t": t, "mat_name": key, "mat": mat, "base": False,
                     "ecc": ecc, "zat": _flat(z)})
    slabs = list(pans) + pitched
    hosted = {}
    for o in h["elements"].values():
        if o["kind"] in ("door", "window") and o.get("host") and M.visible(h, o):
            hosted.setdefault(o["host"], []).append(o)
    for e in els:
        if e["kind"] != "wall":
            continue
        t = _thickness(e)
        if t <= 0:
            continue
        pts = _arc(e, tol, min(max(float(cfg.get("size") or 500.0), 50.0), 5000.0))
        zb0 = M.base_z(h, e)
        zb, zt = zb0, M.top_z(h, e, e["height"])
        samples = np.array(pts + [(p + q) / 2.0 for p, q in zip(pts, pts[1:])])
        snapped = []
        for zedge in (zb, zt):
            best = None
            for sp in slabs:
                plan = sp.get("plan", sp["outer"])
                near = _inpoly(samples, plan) | (_bdist(samples, plan) <= max(tol, t))
                if not near.any():
                    continue
                zs = sp["zat"](samples[near])
                if float(np.ptp(zs)) > tol:
                    continue
                zs = float(np.mean(zs))
                d = abs(zs - zedge)
                if d <= sp["t"] / float(abs(sp["n"][2]) or 1.0) + tol and (best is None or d < best[0]):
                    best = (d, zs)
            snapped.append(best[1] if best else zedge)
        zb, zt = snapped
        H = zt - zb
        if H <= 2 * tol:
            continue
        a, b = pts[0], pts[-1]
        Lc = float(np.linalg.norm(b - a))
        dch = (b - a) / Lc
        key, mat = F.material_of(S, e)
        for p, q in zip(pts, pts[1:]):
            Lf = float(np.linalg.norm(q - p))
            if Lf <= tol:
                continue
            s0, s1 = float(np.dot(p - a, dch)), float(np.dot(q - a, dch))
            e1 = np.array([(q - p)[0] / Lf, (q - p)[1] / Lf, 0.0])
            holes = []
            for o in hosted.get(e["id"], []):
                lo_s, hi_s = o["at"] - o["width"] / 2.0, o["at"] + o["width"] / 2.0
                c0, c1 = max(lo_s, min(s0, s1)), min(hi_s, max(s0, s1))
                if c1 - c0 <= tol or abs(s1 - s0) < 1e-9:
                    continue
                x0, x1 = sorted(((c0 - s0) / (s1 - s0) * Lf, (c1 - s0) / (s1 - s0) * Lf))
                y0 = zb0 + float(o.get("sill") or 0.0) - zb
                y1 = y0 + float(o["height"])
                holes.append(np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))
            pans.append({"parent": e["id"], "kind": "wall", "O": np.array([p[0], p[1], zb]), "e1": e1, "e2": Z, "n": np.cross(e1, Z), "outer": np.array([[0.0, 0.0], [Lf, 0.0], [Lf, H], [0.0, H]]),
                         "holes": holes, "t": t, "mat_name": key, "mat": mat, "base": True})
    pans += pitched
    for pan in pans:
        c3 = _to3(pan, pan["outer"])
        pan["lo"], pan["hi"] = c3.min(axis=0) - tol, c3.max(axis=0) + tol
        pan["segs"] = []
        pan["area"] = 0.5 * abs(float(np.dot(pan["outer"][:, 0], np.roll(pan["outer"][:, 1], -1)) - np.dot(pan["outer"][:, 1], np.roll(pan["outer"][:, 0], -1))))
    return pans


def _overlap(P: dict, lo, hi) -> bool:
    return bool(np.all(P["lo"] <= hi) and np.all(lo <= P["hi"]))


def _clip(pan: dict, a2, b2, tol: float) -> list:
    d = np.asarray(b2, float) - np.asarray(a2, float)
    L = float(np.linalg.norm(d))
    if L <= tol:
        return []
    dd = d / L
    return [(a2 + dd * t0, a2 + dd * t1) for t0, t1 in _spans(pan, np.asarray(a2, float), dd, tol, 0.0, L)]


def merger(model: dict, tol: float):
    nodes = model["nodes"]
    grid = {}

    def key(p):
        return tuple(int(v) for v in np.floor(np.asarray(p) / tol))

    for i, p in enumerate(nodes):
        grid.setdefault(key(p), []).append(i)

    def node(p) -> int:
        p = np.asarray(p, float)
        k = key(p)
        best = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for i in grid.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                        d = float(np.linalg.norm(nodes[i] - p))
                        if d <= tol and (best is None or d < best[0]):
                            best = (d, i)
        if best:
            return best[1]
        nodes.append(p)
        grid.setdefault(k, []).append(len(nodes) - 1)
        return len(nodes) - 1

    return node


def _loose(pans: list, vpanel: list, vnode: list, verts: list, model: dict, lines: list, ltol: float) -> set:
    roofs = [i for i, p in enumerate(pans) if p["kind"] == "roof"]
    if not roofs:
        return set()
    own = {}
    for v, (pi, g) in enumerate(zip(vpanel, vnode)):
        own.setdefault(pi, set()).add(g)
    anchor = {m["a"] for m in model["members"]} | {m["b"] for m in model["members"]}
    ok = {i for i in own if pans[i]["kind"] != "roof" or pans[i].get("ecc")}
    V = np.asarray(verts, float).reshape(-1, 3)
    VP = np.asarray(vpanel, int)
    for i in roofs:
        if i not in own:
            continue
        if own[i] & anchor:
            ok.add(i)
            continue
        P = V[VP == i]
        for a, b, _ in lines:
            d = b - a
            t = np.clip((P - a) @ d / float(d @ d), 0.0, 1.0)
            if np.any(np.linalg.norm(a + t[:, None] * d - P, axis=1) <= ltol):
                ok.add(i)
                break
    grown = True
    while grown:
        grown = False
        for i in roofs:
            if i in own and i not in ok and any(own[i] & own[j] for j in ok):
                ok.add(i)
                grown = True
    return {i for i in roofs if i in own and i not in ok}


def build(h: dict, S: dict, model: dict, node) -> dict | None:
    cfg = settings(S)
    if not cfg.get("on"):
        return None
    tol = float(S.get("tol") or 60.0)
    size = min(max(float(cfg.get("size") or 500.0), 50.0), 5000.0)
    pans = _panels(h, S, model, cfg, tol)
    if not pans:
        return None
    est = sum(p["area"] for p in pans) / (size * size)
    if est > MAX_ELEMENTS:
        raise F.StructureError("The slabs and walls would make about %d shell elements; the limit is %d. Raise the mesh size." % (est, MAX_ELEMENTS))
    used = sorted({m["a"] for m in model["members"]} | {m["b"] for m in model["members"]})
    NU = np.asarray([model["nodes"][i] for i in used], float).reshape(-1, 3)
    hard = [NU] if len(NU) else []
    for pan in pans:
        for loop in [pan["outer"]] + pan["holes"]:
            for i in range(len(loop)):
                pan["segs"] += _clip(pan, loop[i], loop[(i + 1) % len(loop)], tol)
    for i, P in enumerate(pans):
        for Q in pans[i + 1:]:
            if not _overlap(P, Q["lo"], Q["hi"]):
                continue
            D = np.cross(P["n"], Q["n"])
            if np.linalg.norm(D) < 1e-6:
                continue
            D /= np.linalg.norm(D)
            X0 = np.linalg.solve(np.vstack([P["n"], Q["n"], D]), np.array([P["n"] @ P["O"], Q["n"] @ Q["O"], 0.0]))
            sp = [_spans(R, _to2(R, X0), np.array([D @ R["e1"], D @ R["e2"]]), tol) for R in (P, Q)]
            for a0, a1 in sp[0]:
                for b0, b1 in sp[1]:
                    t0, t1 = max(a0, b0), min(a1, b1)
                    if t1 - t0 > tol:
                        A3d, B3d = X0 + t0 * D, X0 + t1 * D
                        for R in (P, Q):
                            R["segs"].append((_to2(R, A3d), _to2(R, B3d)))
    lines = []
    for ln in cfg.get("lines") or []:
        try:
            a, b = np.asarray(ln["a"], float)[:3], np.asarray(ln["b"], float)[:3]
        except (KeyError, TypeError, ValueError):
            continue
        if len(a) == 3 and len(b) == 3 and np.linalg.norm(b - a) > tol:
            lines.append((a, b, str(ln.get("kind") or "pinned")))
    pierce = []
    for pan in pans:
        ecc = pan.get("ecc")
        if ecc:
            for k, A, B, _ in ecc["beams"]:
                pan["segs"] += _clip(pan, _to2(pan, A), _to2(pan, B), tol)
            P3 = np.asarray([model["nodes"][i] for i in sorted(ecc["nodes"])], float).reshape(-1, 3)
            hard.append(P3 - np.outer((P3 - pan["O"]) @ pan["n"], pan["n"]))
        skip_m = ecc["nodes"] if ecc else ()
        segs3 = [(np.asarray(model["nodes"][m["a"]], float), np.asarray(model["nodes"][m["b"]], float)) for m in model["members"] if m["a"] not in skip_m and m["b"] not in skip_m] + [(a, b) for a, b, _ in lines]
        for A, B in segs3:
            if not _overlap(pan, np.minimum(A, B), np.maximum(A, B)):
                continue
            dA, dB = float((A - pan["O"]) @ pan["n"]), float((B - pan["O"]) @ pan["n"])
            if abs(dA) <= tol and abs(dB) <= tol:
                pan["segs"] += _clip(pan, _to2(pan, A), _to2(pan, B), tol)
            elif dA * dB < 0 and abs(dA) > tol and abs(dB) > tol:
                X = A + dA / (dA - dB) * (B - A)
                if _in_dom(pan, _to2(pan, X)[None], tol)[0]:
                    pierce.append(X)
    if pierce:
        hard.append(np.asarray(pierce))
    for pan in pans:
        segs = pan["segs"]
        hard.append(_to3(pan, np.asarray([p for s in segs for p in s])).reshape(-1, 3))
        if len(segs) > 1:
            A = np.asarray([s[0] for s in segs])
            B = np.asarray([s[1] for s in segs])
            D = B - A
            den = D[:, None, 0] * D[None, :, 1] - D[:, None, 1] * D[None, :, 0]
            W = A[None, :, :] - A[:, None, :]
            with np.errstate(divide="ignore", invalid="ignore"):
                ta = (W[:, :, 0] * D[None, :, 1] - W[:, :, 1] * D[None, :, 0]) / den
                tb = (W[:, :, 0] * D[:, None, 1] - W[:, :, 1] * D[:, None, 0]) / den
            ok = (np.abs(den) > 1e-9) & (ta > 1e-9) & (ta < 1 - 1e-9) & (tb > 1e-9) & (tb < 1 - 1e-9)
            i, j = np.nonzero(np.triu(ok, 1))
            if len(i):
                hard.append(_to3(pan, A[i] + ta[i, j][:, None] * D[i]))
    HP = _cluster(np.vstack(hard), tol) if hard else np.zeros((0, 3))
    verts, vpanel, vnode = [], [], []
    quads_, tris_ = [], []
    for pi, pan in enumerate(pans):
        near = HP[np.abs((HP - pan["O"]) @ pan["n"]) <= tol] if len(HP) else HP
        H2 = _to2(pan, near).reshape(-1, 2)
        pts, cons, keys = [], [], [pan["outer"]] + pan["holes"]
        for a, b in pan["segs"]:
            if len(H2):
                da, db = np.linalg.norm(H2 - a, axis=1), np.linalg.norm(H2 - b, axis=1)
                a = H2[np.argmin(da)] if np.min(da) <= tol else a
                b = H2[np.argmin(db)] if np.min(db) <= tol else b
            d = b - a
            L = float(np.linalg.norm(d))
            if L <= tol:
                continue
            u = d / L
            ss = [(0.0, a), (L, b)]
            if len(H2):
                s = (H2 - a) @ u
                dist = np.linalg.norm(a + s[:, None] * u - H2, axis=1)
                ok = (dist <= tol) & (s > tol) & (s < L - tol)
                ss += list(zip(s[ok].tolist(), H2[ok]))
            ss.sort(key=lambda x: x[0])
            cuts = [ss[0]]
            for v in ss[1:-1]:
                if v[0] - cuts[-1][0] > tol and L - v[0] > tol:
                    cuts.append(v)
            cuts.append(ss[-1])
            keys.append(np.asarray([c[1] for c in cuts]))
            prev = None
            for (_, c0), (_, c1) in zip(cuts, cuts[1:]):
                m = max(1, int(math.ceil(float(np.linalg.norm(c1 - c0)) / size - 1e-6)))
                for k in range(m + 1):
                    if prev is not None and k == 0:
                        continue
                    pts.append(c0 + (c1 - c0) * (k / m))
                    if prev is not None:
                        cons.append((prev, len(pts) - 1))
                    prev = len(pts) - 1
        if len(H2):
            inside = _inpoly(H2, pan["outer"]) & (_bdist(H2, pan["outer"]) > tol)
            for hole in pan["holes"]:
                inside &= ~(_inpoly(H2, hole) | (_bdist(H2, hole) <= tol))
            for p in H2[inside]:
                if not pan["segs"] or min(float(np.min(_bdist(p[None], np.asarray([a, b])))) for a, b in pan["segs"]) > tol:
                    pts.append(p)
        if not pts:
            continue
        Pf = np.asarray(pts, float)
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components
        from scipy.spatial import cKDTree

        pairs = cKDTree(Pf).query_pairs(min(tol, 0.25 * size), output_type="ndarray").reshape(-1, 2)
        _, lab = connected_components(coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(len(Pf), len(Pf))), directed=False)
        _, first, inv = np.unique(lab, return_index=True, return_inverse=True)
        fixed = Pf[first]
        cons2 = sorted({(min(inv[a], inv[b]), max(inv[a], inv[b])) for a, b in cons if inv[a] != inv[b]})
        P2, Q4, T3 = mesh2d(pan, fixed, cons2, size, np.vstack(keys), tol)
        usedv = sorted(set(Q4.ravel().tolist()) | set(T3.ravel().tolist()))
        gid = {}
        vid = {}
        for v in usedv:
            gid[v] = node(_to3(pan, P2[v]))
            vid[v] = len(verts)
            verts.append(_to3(pan, P2[v]))
            vpanel.append(pi)
            vnode.append(gid[v])
        for el in Q4.tolist():
            g = [gid[v] for v in el]
            if len(set(g)) == 4:
                quads_.append((pi, g, P2[el], [vid[v] for v in el]))
            elif len(set(g)) == 3:
                k = [i for i in range(4) if g[i] == g[i - 1]][0]
                el3 = [el[i] for i in range(4) if i != k]
                tris_.append((pi, [gid[v] for v in el3], P2[el3], [vid[v] for v in el3]))
        for el in T3.tolist():
            g = [gid[v] for v in el]
            if len(set(g)) == 3:
                tris_.append((pi, g, P2[el], [vid[v] for v in el]))
    loose = _loose(pans, vpanel, vnode, verts, model, lines, min(tol, 0.25 * size))
    if loose:
        keep = [v for v in range(len(verts)) if vpanel[v] not in loose]
        new = {v: k for k, v in enumerate(keep)}
        verts, vpanel, vnode = [verts[v] for v in keep], [vpanel[v] for v in keep], [vnode[v] for v in keep]
        quads_ = [(pi, g, xy, [new[v] for v in vv]) for pi, g, xy, vv in quads_ if pi not in loose]
        tris_ = [(pi, g, xy, [new[v] for v in vv]) for pi, g, xy, vv in tris_ if pi not in loose]
    if not quads_ and not tris_:
        return None
    links, drops = {}, {}
    VA, VP, VN = np.asarray(verts, float).reshape(-1, 3), np.asarray(vpanel, int), np.asarray(vnode, int)
    for pi, pan in enumerate(pans):
        ecc = pan.get("ecc")
        sel = np.nonzero(VP == pi)[0]
        if not ecc or not len(sel):
            continue
        P2, own = _to2(pan, VA[sel]), VN[sel]
        for i in sorted(ecc["nodes"]):
            d = np.linalg.norm(P2 - _to2(pan, model["nodes"][i]), axis=1)
            j = int(np.argmin(d))
            if d[j] <= tol:
                links.setdefault(int(i), int(own[j]))
        for k, A, B, dr in ecc["beams"]:
            a2, b2 = _to2(pan, A), _to2(pan, B)
            L = float(np.linalg.norm(b2 - a2))
            if L <= 2 * tol:
                continue
            u = (b2 - a2) / L
            s = (P2 - a2) @ u
            ok = (np.linalg.norm(a2 + s[:, None] * u - P2, axis=1) <= tol) & (s > tol) & (s < L - tol)
            for j in np.nonzero(ok)[0]:
                sl = node(A + (B - A) * (s[j] / L))
                if sl != own[j]:
                    links.setdefault(int(sl), int(own[j]))
            if dr is not None:
                drops[k] = dr
    mine = sorted(set(vnode))
    Nn = np.asarray(model["nodes"], float)
    zs = ([float(np.min(Nn[used][:, 2]))] if used else []) + [float(p["O"][2]) for p in pans if p["kind"] == "wall"]
    zlow = min(zs) if zs else 0.0
    base = cfg.get("base") or S.get("base") or "fixed"
    supports = {}
    for v, (pi, g) in enumerate(zip(vpanel, vnode)):
        pan = pans[pi]
        if pan["base"] and abs(pan["O"][2] - zlow) <= tol and abs(float((verts[v] - pan["O"]) @ pan["e2"])) <= tol:
            supports[g] = base
    for a, b, kind in lines:
        d = b - a
        L2 = float(d @ d)
        for g in mine:
            p = Nn[g]
            t = min(max(float((p - a) @ d) / L2, 0.0), 1.0)
            if np.linalg.norm(a + t * d - p) <= min(tol, 0.25 * size):
                supports[g] = kind if kind in F.SUPPORTS else "pinned"
    for g, kind in supports.items():
        model["supports"].setdefault(g, kind)
    sub = max(float(cfg.get("subgrade") or 0.0), 0.0)
    ground = []
    if sub > 0:
        zall = zs + [float(p["O"][2]) for p in pans if p["kind"] != "wall"]
        zg = min(zall)
        ground = [i for i, p in enumerate(pans) if p["kind"] == "slab" and p["O"][2] <= zg + tol]
    part = {"name": NAME, "panels": [{k: pan[k] for k in ("parent", "kind", "O", "e1", "e2", "n", "t", "mat_name", "mat", "outer", "holes")} for pan in pans],
            "verts": np.asarray(verts, float).reshape(-1, 3), "vpanel": np.asarray(vpanel, int), "vnode": np.asarray(vnode, int), "slabs": sorted({p["parent"] for p in pans if p["kind"] in ("slab", "roof")}),
            "supports": {int(k): v for k, v in supports.items()}, "links": links, "drops": drops, "ground": ground, "subgrade": sub,
            "offsets": sorted({p["parent"] for p in pans if p.get("ecc")}), "left_out": sorted({pans[i]["parent"] for i in loose})}
    for key, items, fn in (("q", quads_, quads), ("t", tris_, tris)):
        if not items:
            part[key] = None
            continue
        pidx = np.asarray([it[0] for it in items], int)
        conn = np.asarray([it[1] for it in items], int)
        xy = np.asarray([it[2] for it in items], float)
        pp = [pans[i] for i in pidx]
        E = np.asarray([p["mat"]["E"] for p in pp])
        G = np.asarray([p["mat"]["G"] for p in pp])
        nu = np.asarray([_nu(p["mat"]) for p in pp])
        t = np.asarray([p["t"] for p in pp])
        R = np.asarray([np.vstack([pans[i]["e1"], pans[i]["e2"], pans[i]["n"]]) for i in pidx])
        part[key] = {"panel": pidx, "nodes": conn, "xy": xy, "E": E, "G": G, "nu": nu, "R": R, "vid": np.asarray([it[3] for it in items], int), "t": t, "fn": key}
    return part


def _ensure(g: dict) -> dict:
    if "K" not in g:
        K, rec, load, geo = (quads if g["fn"] == "q" else tris)(g["xy"], g["E"], g["nu"], g["G"], g["t"])
        k = g["nodes"].shape[1]
        T = np.zeros((len(K), 6 * k, 6 * k))
        for b in range(2 * k):
            T[:, 3 * b:3 * b + 3, 3 * b:3 * b + 3] = g["R"]
        g.update(K=_tr(T) @ K @ T, rec=rec.astype(np.float32), load=load, hb=geo["hb"], mc=geo["mc"])
    return g


def _local(g: dict, U) -> np.ndarray:
    k = g["nodes"].shape[1]
    dofs = (6 * g["nodes"][:, :, None] + np.arange(6)).reshape(len(g["nodes"]), 6 * k)
    dg = U[dofs].reshape(-1, 2 * k, 3)
    return np.einsum("nij,naj->nai", g["R"], dg).reshape(-1, 6 * k)


def geometric(part: dict, model: dict, U) -> tuple:
    U = np.asarray(U, float).reshape(-1)
    rows, cols, vals = [], [], []
    for g in _groups(part):
        k = g["nodes"].shape[1]
        nm = np.einsum("nrk,nk->nr", g["mc"], _local(g, U))
        H = np.einsum("nr,nrij->nij", nm, g["hb"])
        for c in range(3):
            d = 6 * g["nodes"] + c
            rows.append(np.repeat(d, k, axis=1).ravel())
            cols.append(np.tile(d, (1, k)).ravel())
            vals.append(H.ravel())
    if not rows:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)


def _groups(part: dict):
    return [_ensure(part[k]) for k in ("q", "t") if part.get(k) is not None]


def stiffness(part: dict, model: dict) -> tuple:
    rows, cols, vals = [], [], []
    for g in _groups(part):
        k = g["nodes"].shape[1]
        dofs = (6 * g["nodes"][:, :, None] + np.arange(6)).reshape(len(g["nodes"]), 6 * k)
        r = np.repeat(dofs, 6 * k, axis=1).ravel()
        c = np.tile(dofs, (1, 6 * k)).ravel()
        v = g["K"].ravel()
        nz = v != 0.0
        rows.append(r[nz])
        cols.append(c[nz])
        vals.append(v[nz])
    idx, kz = _springs(part)
    for j, f in ((2, 1.0), (0, HSPRING), (1, HSPRING)):
        rows.append(6 * idx + j)
        cols.append(6 * idx + j)
        vals.append(kz * f)
    if not rows:
        return np.zeros(0, int), np.zeros(0, int), np.zeros(0)
    return np.concatenate(rows), np.concatenate(cols), np.concatenate(vals)


def _springs(part: dict) -> tuple:
    if "springs" not in part:
        k = float(part.get("subgrade") or 0.0) * 1e-6
        gs = list(part.get("ground") or [])
        idx, kz = np.zeros(0, int), np.zeros(0)
        if k > 0 and gs:
            grp = _groups(part)
            A = np.zeros(1 + max(int(g["nodes"].max()) for g in grp))
            for g in grp:
                hit = np.isin(g["panel"], gs)
                np.add.at(A, g["nodes"][hit], g["load"][hit])
            idx = np.nonzero(A)[0]
            kz = k * A[idx]
        part["springs"] = (idx, kz)
    return part["springs"]


def reactions(part: dict, model: dict, U) -> dict:
    idx, kz = _springs(part)
    if not len(idx):
        return {}
    W = np.asarray(U, float).reshape(-1, 6)[idx]
    R = np.zeros((len(idx), 6))
    R[:, 0], R[:, 1], R[:, 2] = -HSPRING * kz * W[:, 0], -HSPRING * kz * W[:, 1], -kz * W[:, 2]
    return {int(i): r.tolist() for i, r in zip(idx, R)}


def _share(p: dict, al: dict) -> float:
    slab, roof = str(al.get("slab") or ""), al.get("roof")
    if p["kind"] == "slab":
        return 1.0 if roof is None and (not slab or p["parent"] == slab) else 0.0
    if p["kind"] != "roof":
        return 0.0
    if (roof is not None and (str(roof) in ("", "*", "all") or p["parent"] == str(roof))) or (slab and p["parent"] == slab):
        return 1.0 if al.get("per") == "surface" else abs(float(p["n"][2]))
    return 0.0


def loads(part: dict, model: dict, case: dict, h: dict, S: dict) -> dict:
    F3 = np.zeros((len(model["nodes"]), 3))
    for g in _groups(part):
        pz = np.zeros(len(g["nodes"]))
        if case.get("self_weight"):
            pz -= np.asarray([part["panels"][i]["mat"]["rho"] for i in g["panel"]]) * 1000.0 * F.G_ACC * 1000.0 * g["t"]
        for al in case.get("areas") or []:
            q = float(al.get("q", 0.0)) * 1e-3
            pz -= q * np.asarray([_share(part["panels"][i], al) for i in g["panel"]])
        if np.any(pz):
            np.add.at(F3[:, 2], g["nodes"], g["load"] * pz[:, None])
    out = {}
    for i, j in zip(*np.nonzero(F3)):
        out[int(6 * i + j)] = float(F3[i, j])
    return out


def _sig(v: np.ndarray, digits: int = 4) -> list:
    return [float("%.*g" % (digits, x)) for x in np.asarray(v, float).tolist()]


def recover(part: dict, model: dict, U, case=None) -> dict:
    U = np.asarray(U, float).reshape(-1)
    nv = len(part["verts"])
    acc = np.zeros((nv, 6))
    cnt = np.zeros(nv)
    tri_idx = []
    for g in _groups(part):
        k = g["nodes"].shape[1]
        dofs = (6 * g["nodes"][:, :, None] + np.arange(6)).reshape(len(g["nodes"]), 6 * k)
        dg = U[dofs].reshape(-1, 2 * k, 3)
        dl = np.einsum("nij,naj->nai", g["R"], dg).reshape(-1, 6 * k)
        vals = np.einsum("nirk,nk->nir", g["rec"].astype(float), dl)
        np.add.at(acc, g["vid"], vals)
        np.add.at(cnt, g["vid"], 1.0)
        if k == 4:
            tri_idx += g["vid"][:, [0, 1, 2]].tolist() + g["vid"][:, [0, 2, 3]].tolist()
        else:
            tri_idx += g["vid"].tolist()
    avg = acc / np.maximum(cnt, 1.0)[:, None]
    Un = U.reshape(-1, 6)[part["vnode"], :3] if len(U) else np.zeros((nv, 3))
    nrm = np.asarray([part["panels"][i]["n"] for i in part["vpanel"]], float)
    t = np.asarray([part["panels"][i]["t"] for i in part["vpanel"]], float)
    w = np.einsum("ij,ij->i", Un, nrm)
    n3, m3 = avg[:, 0:3], avg[:, 3:6]
    out = {"w": w, "u": np.linalg.norm(Un, axis=1), "nx": n3[:, 0], "ny": n3[:, 1], "nxy": n3[:, 2], "mx": m3[:, 0] / 1000.0, "my": m3[:, 1] / 1000.0, "mxy": m3[:, 2] / 1000.0}
    for face, sgn in (("vm_top", -1.0), ("vm_bot", 1.0)):
        s = n3 / t[:, None] + sgn * 6.0 * m3 / (t * t)[:, None]
        out[face] = np.sqrt(np.maximum(s[:, 0] ** 2 - s[:, 0] * s[:, 1] + s[:, 1] ** 2 + 3 * s[:, 2] ** 2, 0.0))
    if len(_springs(part)[0]):
        out["p"] = np.where(np.isin(part["vpanel"], part["ground"]), -float(part["subgrade"]) * Un[:, 2] * 1e-3, 0.0)
    vp = part["vpanel"]
    panels = []
    for i, p in enumerate(part["panels"]):
        sel = vp == i
        ne = sum(int(np.sum(g["panel"] == i)) for g in _groups(part))
        if not ne:
            continue
        panels.append({"index": i, "parent": p["parent"], "kind": p["kind"], "material": p["mat_name"], "thickness": round(float(p["t"]), 1), "elements": ne,
                       "max_w": round(float(np.max(np.abs(out["w"][sel]))), 3), "max_m": round(float(max(np.max(np.abs(out["mx"][sel])), np.max(np.abs(out["my"][sel])))), 3),
                       "max_vm": round(float(max(np.max(out["vm_top"][sel]), np.max(out["vm_bot"][sel]))), 2)})
    ne = sum(len(g["nodes"]) for g in _groups(part))
    mx = {"w": round(float(np.max(np.abs(w))), 3) if nv else 0.0, "m": round(float(max(np.max(np.abs(out["mx"])), np.max(np.abs(out["my"])))), 3) if nv else 0.0,
          "n": round(float(max(np.max(np.abs(out["nx"])), np.max(np.abs(out["ny"])))), 3) if nv else 0.0, "vm": round(float(max(np.max(out["vm_top"]), np.max(out["vm_bot"]))), 2) if nv else 0.0}
    if "p" in out:
        mx["p"] = round(float(np.max(out["p"])), 2)
        mx["ground_kN"] = round(float(np.sum(-np.asarray(_springs(part)[1]) * U.reshape(-1, 6)[_springs(part)[0], 2])) / 1000.0, 2)
    return {"elements": ne, "quads": len(part["q"]["nodes"]) if part.get("q") else 0, "triangles": len(part["t"]["nodes"]) if part.get("t") else 0,
            "positions": np.round(part["verts"], 1).ravel().tolist(), "indices": [int(i) for tr in tri_idx for i in tr], "vpanel": part["vpanel"].tolist(), "vnode": part["vnode"].tolist(),
            "thickness": _sig(t), "panels": panels, "fields": {k: _sig(v) for k, v in out.items()}, "max": mx}


def record(S: dict, rid: str) -> dict:
    raw = ((S.get("results") or {}).get("raw") or {})
    if rid not in raw:
        raise KeyError("No results for %s; solve first." % rid)
    rec = (raw[rid].get("parts") or {}).get(NAME)
    if not rec:
        raise KeyError("No shell results for %s; turn shells on in the structure settings and solve again." % rid)
    return rec


def reinforcement(S: dict, rec: dict) -> dict:
    try:
        from app.structure import concrete, design
    except ImportError:
        concrete = None
    if concrete is None or not hasattr(concrete, "slab"):
        raise F.StructureError("Slab reinforcement needs the concrete designer, which is not installed.")
    family = design.family_of(S)
    D = S.get("design") or {}
    nv = len(rec["vpanel"])
    out = {k: np.zeros(nv) for k in ("as_x_bot", "as_x_top", "as_y_bot", "as_y_top")}
    vp = np.asarray(rec["vpanel"], int)
    f = rec["fields"]
    mx, my, mxy = (np.asarray(f[k], float) * 1000.0 for k in ("mx", "my", "mxy"))
    panels = {}
    for p in rec["panels"]:
        if p["material"] != "concrete":
            continue
        sel = vp == p["index"]
        if not sel.any():
            continue
        opts = {**((D.get("materials") or {}).get("concrete") or {}), **((D.get("members") or {}).get(p["parent"]) or {})}
        try:
            got = concrete.slab(mx[sel], my[sel], mxy[sel], float(p["thickness"]), opts, family)
        except ValueError as err:
            panels[p["index"]] = {"error": str(err)}
            continue
        for k in out:
            out[k][sel] = np.asarray(got[k[3:]], float)
        panels[p["index"]] = {"as_req": round(float(max(np.max(out[k][sel]) for k in out)), 1), "as_min": round(float(got.get("min", 0.0)), 1), "over": bool(np.any(got.get("over", False))),
                              "code": getattr(concrete, "CODES", {}).get(family, "")}
    return {"fields": out, "panels": panels, "family": family}


def field(S: dict, rec: dict, name: str, top: bool = True) -> dict:
    name = {"vm": "vm_top" if top else "vm_bot"}.get(name, name)
    if name.startswith("as_"):
        if name not in ("as_x_bot", "as_x_top", "as_y_bot", "as_y_top"):
            raise F.StructureError("A reinforcement field is as_x_bot, as_x_top, as_y_bot or as_y_top.")
        vals = reinforcement(S, rec)["fields"][name]
    elif name in rec["fields"]:
        vals = np.asarray(rec["fields"][name], float)
    else:
        raise F.StructureError("A shell field is w, u, mx, my, mxy, nx, ny, nxy, vm, as_x_bot, as_x_top, as_y_bot or as_y_top%s." % (", or p (ground pressure, with a subgrade)" if name == "p" else ""))
    lo = float(np.min(vals)) if len(vals) else 0.0
    hi = float(np.max(vals)) if len(vals) else 0.0
    return {"field": name, "unit": UNITS.get(name, ""), "min": round(lo, 4), "max": round(hi, 4), "positions": rec["positions"], "indices": rec["indices"], "values": _sig(vals)}


def summary(S: dict, rec: dict) -> dict:
    reo = None
    if any(p["material"] == "concrete" for p in rec["panels"]):
        try:
            reo = reinforcement(S, rec)
        except F.StructureError:
            reo = None
    out = []
    for p in rec["panels"]:
        row = {k: p[k] for k in ("parent", "kind", "elements", "max_w", "max_m", "max_vm", "material", "thickness")}
        if reo and p["index"] in reo["panels"]:
            row.update(reo["panels"][p["index"]])
        out.append(row)
    return {"panels": out, "elements": rec["elements"], "quads": rec.get("quads", 0), "triangles": rec.get("triangles", 0), "max": rec.get("max", {}), "family": reo["family"] if reo else None}


def preview(h: dict, S: dict) -> dict:
    model = F.build(h, S)
    part = (model.get("parts") or {}).get(NAME)
    if part is None and not any(getattr(P, "NAME", "") == NAME for P in F.PARTS):
        part = build(h, S, model, merger(model, float(S.get("tol") or 60.0)))
    if not part:
        return {"on": bool(settings(S).get("on")), "elements": 0, "quads": 0, "triangles": 0, "positions": [], "indices": [], "panels": [], "supports": 0}
    idx = []
    raw = [part[k] for k in ("q", "t") if part.get(k) is not None]
    for g in raw:
        v = g["vid"]
        idx += (v[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3) if v.shape[1] == 4 else v).ravel().tolist()
    q = len(part["q"]["nodes"]) if part.get("q") else 0
    t = len(part["t"]["nodes"]) if part.get("t") else 0
    edges = set()
    for g in raw:
        k = g["vid"].shape[1]
        for el in g["vid"].tolist():
            for i in range(k):
                a, b = el[i], el[(i + 1) % k]
                edges.add((min(a, b), max(a, b)))
    return {"on": True, "elements": q + t, "quads": q, "triangles": t, "positions": np.round(part["verts"], 1).ravel().tolist(), "indices": [int(i) for i in idx],
            "edges": [int(i) for e in sorted(edges) for i in e], "panels": [{"parent": p["parent"], "kind": p["kind"], "thickness": p["t"], "material": p["mat_name"]} for p in part["panels"]],
            "supports": len(part["supports"]), "nodes": len(set(part["vnode"].tolist())), "offsets": part.get("offsets", []), "links": len(part.get("links") or {}),
            "ground": [part["panels"][i]["parent"] for i in part.get("ground") or []], "left_out": part.get("left_out", []),
            "roofs": sorted({part["panels"][i]["parent"] for g in raw for i in set(g["panel"].tolist()) if part["panels"][i]["kind"] == "roof"})}


def brief(rec: dict) -> dict:
    return {"elements": rec.get("elements", 0), "quads": rec.get("quads", 0), "triangles": rec.get("triangles", 0), "max": rec.get("max", {})}
