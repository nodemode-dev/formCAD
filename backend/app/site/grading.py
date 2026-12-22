import math

import numpy as np

from app.site import faces
from app.site import tin as T
from app.site.store import SiteError, mesh_of, new_id, set_mesh, tin_of


def _area(P: np.ndarray) -> float:
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def grade(S: dict, raw: dict, keep: str = "", cells: float = 160000.0) -> dict:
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
    side = str(raw.get("side") or ("out" if closed else "left"))
    if side not in (("out", "in") if closed else ("left", "right")):
        raise SiteError("A closed feature line grades out or in, an open one to its left or right.")
    right = (_area(pts) > 0) == (side == "out") if closed else side == "right"
    g = faces.grade(tin, pts, closed, right, cut, fill, reach, closed and side == "out")
    V, tris = faces.triangles(g["cells"])
    ring = faces.outline(V, tris)
    if closed and side == "out":
        from app.site.terrain import constrained

        inner = constrained(pts, [np.vstack([pts, pts[:1]]).tolist()], outer=pts[:, :2].tolist())
        tris = np.vstack([tris, inner["tris"] + len(V)])
        V = np.vstack([V, inner["verts"]])
        ring = [r for r in faces.outline(V, tris) if _area(np.asarray(r)) > 0]
    if not len(tris):
        raise SiteError("The feature line lies on the ground already; there is nothing to grade.")
    rec = {"id": "", "name": str(raw.get("name") or "Grading")[:80], "surface": sid, "feature": pts.tolist(), "closed": closed, "side": side,
           "cut_slope": cut, "fill_slope": fill, "reach": reach, "daylight": [[round(float(c), 2) for c in p] for r in ring[:1] for p in r], "fails": g["fails"]}
    set_mesh(rec, V, tris)
    if keep:
        rec["id"] = keep
    else:
        rec["id"] = new_id(S, "R")
    S.setdefault("gradings", {})[rec["id"]] = rec
    return {**{k: v for k, v in rec.items() if not k.startswith("mesh_")}, **volumes(S, rec["id"], cells=cells)}


def graded_tin(rec: dict) -> dict:
    if "mesh_v" in rec:
        return mesh_of(rec)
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


def volumes(S: dict, gid: str, cell: float = 0.0, cells: float = 160000.0) -> dict:
    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    g = graded_tin(rec)
    ex = tin_of(S, rec["surface"])
    lo, hi = g["verts"][:, :2].min(axis=0), g["verts"][:, :2].max(axis=0)
    span = hi - lo
    h = cell or max(float(np.sqrt(span[0] * span[1] / cells)), 100.0)
    xs = np.arange(lo[0] + h / 2, hi[0], h)
    ys = np.arange(lo[1] + h / 2, hi[1], h)
    X, Y = np.meshgrid(xs, ys)
    q = np.c_[X.ravel(), Y.ravel()]
    zg = T.sample(g, q)
    ze = T.sample(ex, q)
    ok = ~np.isnan(zg) & ~np.isnan(ze)
    dz = (ze - zg)[ok]
    a = h * h
    cut, fill = float(np.clip(dz, 0, None).sum() * a / 1e9), float(np.clip(-dz, 0, None).sum() * a / 1e9)
    return {"cut_m3": round(cut, 2), "fill_m3": round(fill, 2), "net_m3": round(cut - fill, 2), "area_m2": round(ok.sum() * a / 1e6, 2), "cell_mm": round(h, 1)}


def balance(S: dict, gid: str, target_net: float = 0.0, tol: float = 0.5) -> dict:
    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    base = np.asarray(rec["feature"], float)
    raw = {"feature": base.tolist(), "closed": rec["closed"], "surface": rec["surface"], "cut_slope": rec["cut_slope"], "fill_slope": rec["fill_slope"], "reach": rec["reach"], "side": rec["side"], "name": rec["name"]}

    def run(dz, cells=10000.0):
        f = base.copy()
        f[:, 2] += dz
        r = grade(S, {**raw, "feature": f.tolist()}, gid, cells)
        return r["net_m3"] - target_net, r

    m = 0.0
    f, r = run(0.0)
    lo, flo = 0.0, f
    b = f / max(r["area_m2"], 1.0) * 1300.0
    hi = fhi = None
    rough = max(tol, r["area_m2"] * 0.002)
    while abs(f) > rough and hi is None:
        b = math.copysign(min(max(abs(b), 20.0), 10000.0), f)
        fb, rb = run(b)
        if fb * flo <= 0:
            hi, fhi = b, fb
        elif abs(b) >= 10000.0:
            run(0.0)
            raise SiteError("No raise or drop within 10 m balances this grading to that target.")
        else:
            lo, flo, b = b, fb, b * 1.8
        if abs(fb) < abs(f):
            m, f, r = b if hi == b else lo, fb, rb
    for i in range(30):
        if hi is None or abs(f) <= rough or abs(hi - lo) < 0.5:
            break
        m = (lo + hi) / 2.0 if i % 3 == 2 else lo - flo * (hi - lo) / (fhi - flo)
        f, r = run(m)
        if f * flo > 0:
            lo, flo = m, f
        else:
            hi, fhi = m, f
    f, r = run(m, 160000.0)
    best = (abs(f), m)
    for _ in range(5):
        if abs(f) <= tol:
            break
        m += f / max(r["area_m2"], 1.0) * 1000.0
        f, r = run(m, 160000.0)
        best = min(best, (abs(f), m))
    if best[1] != m:
        m = best[1]
        f, r = run(m, 160000.0)
    return {**r, "shift_mm": round(m, 1)}


def paste(S: dict, gid: str, name: str = "") -> dict:
    rec = S.get("gradings", {}).get(gid)
    if rec is None:
        raise KeyError("No grading %s." % gid)
    return finish(S, rec["surface"], [graded_tin(rec)], name, "grading " + gid, [rec["feature"] + ([rec["feature"][0]] if rec["closed"] else [])])


def finish(S: dict, base: str, meshes: list, name: str, source: str, lines: list | None = None) -> dict:
    from app.site import merge
    from app.site import store as St

    if len(S["surfaces"]) >= St.MAX_SURFACES:
        raise SiteError("A project holds at most %d surfaces." % St.MAX_SURFACES)
    ex = tin_of(S, base)
    at = np.cumsum([0] + [len(m["verts"]) for m in meshes[:-1]])
    ex = merge.paste(ex, np.vstack([m["verts"] for m in meshes]), np.vstack([m["tris"] + k for m, k in zip(meshes, at)]))
    sid = new_id(S, "T")
    S["surfaces"][sid] = set_mesh({"id": sid, "name": (name or "Finished ground")[:80], "breaklines": lines or [], "soft_breaklines": [], "outer": None, "hides": [], "max_edge": 0.0, "source": source}, ex["verts"], ex["tris"])
    S["surfaces"][base]["hidden"] = True
    return {**St.summary_surface(S["surfaces"][sid]), "unrecovered": 0, "hidden": base}
