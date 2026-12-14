import numpy as np

from app.site import tin as T
from app.site.store import SiteError, new_id, tin_of


def _normals(P: np.ndarray, closed: bool) -> np.ndarray:
    n = len(P)
    N = np.zeros((n, 2))
    for i in range(n):
        acc, one = np.zeros(2), None
        for j, k in ((i - 1, i), (i, i + 1)):
            if not closed and (j < 0 or k >= n):
                continue
            a, b = P[j % n, :2], P[k % n, :2]
            d = b - a
            L = np.hypot(*d)
            if L > 0:
                nn = np.array([d[1], -d[0]]) / L
                acc += nn
                one = nn
        L = np.hypot(*acc)
        if L <= 0 or one is None:
            N[i] = (1.0, 0.0)
            continue
        u = acc / L
        N[i] = u / max(float(np.dot(u, one)), 0.25)
    return N


def _area(P: np.ndarray) -> float:
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def daylight(tin: dict, at: np.ndarray, normal: np.ndarray, cut: float, fill: float, reach: float) -> dict:
    g0 = T.sample(tin, at[None, :2])[0]
    if np.isnan(g0):
        return {"ok": False, "why": "off the surface"}
    up = g0 > at[2]
    s = cut if up else fill
    step = max(reach / 400.0, 50.0)
    prev = 0.0
    for i in range(1, 401):
        d = i * step
        xy = at[:2] + normal * d
        g = T.sample(tin, xy[None, :])[0]
        if np.isnan(g):
            return {"ok": False, "why": "the slope runs off the surface"}
        z = at[2] + (d / s) * (1 if up else -1)
        if (g - z) * (1 if up else -1) <= 0:
            lo, hi = prev, d
            for _ in range(40):
                m = (lo + hi) / 2.0
                xm = at[:2] + normal * m
                gm = T.sample(tin, xm[None, :])[0]
                zm = at[2] + (m / s) * (1 if up else -1)
                if (gm - zm) * (1 if up else -1) <= 0:
                    hi = m
                else:
                    lo = m
            xy = at[:2] + normal * hi
            return {"ok": True, "pt": [float(xy[0]), float(xy[1]), float(at[2] + (hi / s) * (1 if up else -1))], "dist": float(hi), "kind": "cut" if up else "fill"}
        prev = d
    return {"ok": False, "why": "no daylight within %.0f m" % (reach / 1000.0)}


def grade(S: dict, raw: dict) -> dict:
    pts = np.asarray([[float(c) for c in p[:3]] for p in raw.get("feature") or []], float)
    if len(pts) < 2:
        raise SiteError("A feature line has two points or more, each with x, y and z.")
    closed = bool(raw.get("closed", len(pts) >= 3 and np.allclose(pts[0], pts[-1])))
    if closed and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    sid = str(raw.get("surface") or next(iter(S["surfaces"]), ""))
    tin = tin_of(S, sid)
    cut, fill = float(raw.get("cut_slope", 2.0)), float(raw.get("fill_slope", 3.0))
    if cut <= 0 or fill <= 0:
        raise SiteError("Slopes are given as horizontal to one vertical, greater than zero.")
    reach = float(raw.get("reach", 100000.0))
    N = _normals(pts, closed)
    if closed and _area(pts) < 0:
        N = -N
    side = str(raw.get("side") or ("out" if closed else "left"))
    if side == "right" or side == "in":
        N = -N
    day, fails = [], []
    for i, (p, n) in enumerate(zip(pts, N)):
        r = daylight(tin, p, n, cut, fill, reach)
        if r["ok"]:
            day.append(r["pt"])
        else:
            fails.append({"vertex": i, "why": r["why"]})
            day.append([float(p[0] + n[0] * 1000.0), float(p[1] + n[1] * 1000.0), float(p[2])])
    gid = new_id(S, "R")
    rec = {"id": gid, "name": str(raw.get("name") or "Grading")[:80], "surface": sid, "feature": pts.tolist(), "closed": closed, "side": side,
           "cut_slope": cut, "fill_slope": fill, "reach": reach, "daylight": day, "fails": fails}
    S.setdefault("gradings", {})[gid] = rec
    return {**rec, **volumes(S, gid)}


def graded_tin(rec: dict) -> dict:
    F, D = np.asarray(rec["feature"], float), np.asarray(rec["daylight"], float)
    n = len(F)
    V = np.vstack([F, D])
    tris = []
    m = n if rec["closed"] else n - 1
    for i in range(m):
        j = (i + 1) % n
        tris += [[i, j, n + j], [i, n + j, n + i]]
    if rec["closed"] and n >= 3:
        from app.site.terrain import constrained

        inner = constrained(F, [np.vstack([F, F[:1]]).tolist()], outer=F[:, :2].tolist())
        off = len(V)
        V = np.vstack([V, inner["verts"]])
        tris += (inner["tris"] + off).tolist()
    T_ = np.asarray(tris, np.int64)
    a = V[T_[:, 1], :2] - V[T_[:, 0], :2]
    b = V[T_[:, 2], :2] - V[T_[:, 0], :2]
    cr = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    T_[cr < 0] = T_[cr < 0][:, [0, 2, 1]]
    return {"verts": V, "tris": T_[np.abs(cr) > 1e-6]}


def volumes(S: dict, gid: str, cell: float = 0.0) -> dict:
    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    g = graded_tin(rec)
    ex = tin_of(S, rec["surface"])
    lo, hi = g["verts"][:, :2].min(axis=0), g["verts"][:, :2].max(axis=0)
    span = hi - lo
    h = cell or max(float(np.sqrt(span[0] * span[1] / 160000.0)), 100.0)
    xs = np.arange(lo[0] + h / 2, hi[0], h)
    ys = np.arange(lo[1] + h / 2, hi[1], h)
    X, Y = np.meshgrid(xs, ys)
    q = np.c_[X.ravel(), Y.ravel()]
    zg = T.sample(g, q)
    ze = T.sample(ex, q)
    ok = ~np.isnan(zg) & ~np.isnan(ze)
    dz = (ze - zg)[ok]
    a = h * h
    cut, fill = float(dz[dz > 0].sum() * a / 1e9), float(-dz[dz < 0].sum() * a / 1e9)
    return {"cut_m3": round(cut, 2), "fill_m3": round(fill, 2), "net_m3": round(cut - fill, 2), "area_m2": round(ok.sum() * a / 1e6, 2), "cell_mm": round(h, 1)}


def balance(S: dict, gid: str, target_net: float = 0.0, tol: float = 0.5) -> dict:
    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    base = np.asarray(rec["feature"], float)
    raw = {"feature": base.tolist(), "closed": rec["closed"], "surface": rec["surface"], "cut_slope": rec["cut_slope"], "fill_slope": rec["fill_slope"], "reach": rec["reach"], "side": rec["side"], "name": rec["name"]}

    def run(dz):
        f = base.copy()
        f[:, 2] += dz
        S["gradings"].pop(gid, None)
        r = grade(S, {**raw, "feature": f.tolist()})
        S["gradings"].pop(r["id"], None)
        r["id"] = gid
        S["gradings"][gid] = {k: r[k] for k in ("id", "name", "surface", "feature", "closed", "side", "cut_slope", "fill_slope", "reach", "daylight", "fails")}
        return r["net_m3"] - target_net, r

    lo, hi = -10000.0, 10000.0
    flo, _ = run(lo)
    fhi, _ = run(hi)
    if flo * fhi > 0:
        run(0.0)
        raise SiteError("No raise or drop within 10 m balances this grading to that target.")
    r = None
    for _ in range(40):
        m = (lo + hi) / 2.0
        f, r = run(m)
        if abs(f) <= tol or hi - lo < 1.0:
            break
        if (f > 0) == (flo > 0):
            lo, flo = m, f
        else:
            hi = m
    return {**r, "shift_mm": round(m, 1)}


def paste(S: dict, gid: str, name: str = "") -> dict:
    from app.site import store as St
    from app.site.terrain import _inside, constrained

    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    g = graded_tin(rec)
    ex = tin_of(S, rec["surface"])
    D = np.asarray(rec["daylight"], float)
    if rec["closed"]:
        ring = D
    else:
        ring = np.vstack([np.asarray(rec["feature"], float), D[::-1]])
    keep = ex["verts"][~_inside(ex["verts"][:, :2], ring[:, :2])]
    allp = np.vstack([keep, g["verts"]])
    hard = [np.vstack([ring, ring[:1]]).tolist(), np.asarray(rec["feature"], float).tolist() + ([rec["feature"][0]] if rec["closed"] else [])]
    tin = constrained(allp, hard)
    sid = new_id(S, "T")
    S["surfaces"][sid] = {"id": sid, "name": (name or "Finished ground")[:80], "verts": np.round(tin["verts"], 2).tolist(), "tris": tin["tris"].tolist(),
                          "breaklines": hard, "soft_breaklines": [], "outer": None, "hides": [], "max_edge": 0.0, "source": "grading " + gid}
    return {**St.summary_surface(S["surfaces"][sid]), "unrecovered": tin["unrecovered"]}
