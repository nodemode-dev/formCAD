import csv
import functools
import heapq
import logging
import math
import os

import numpy as np

from app.core import textfile

MAX_POINTS = 5_000_000
MAX_TIN = 400_000
DISPLAY = 300_000
FAR = 1e12


class SiteError(ValueError):
    pass


def reads_a_file(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except SiteError:
            raise
        except MemoryError as err:
            raise SiteError("The file needs more memory than this computer can give. It is very large or damaged.") from err
        except OSError as err:
            raise SiteError("The file cannot be read: %s." % (err.strerror or "it is not available")) from err
        except Exception as err:
            if type(err).__module__.startswith("app."):
                raise SiteError(str(err)) from err
            logging.getLogger("formcad.site").exception("a file could not be read")
            raise SiteError("The file could not be read. It is damaged, or it holds something FormCAD does not know.") from err

    return run


@reads_a_file
def read_points(path: str) -> np.ndarray:
    from app.core import reach

    reach.need(path, SiteError)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".txt", ".xyz", ".pts"):
        p = _read_text(path, ext in (".csv", ".txt"))
    elif ext in (".las", ".laz", ".e57"):
        from app.site import clouds

        p = clouds.read_e57(path) if ext == ".e57" else clouds.read_las(path)
    else:
        raise SiteError("Points come from CSV, TXT, XYZ, LAS, LAZ or E57 files.")
    if len(p) and not (p.min() > -FAR and p.max() < FAR):
        p = p[(np.abs(p) < FAR).all(axis=1)]
    if len(p) < 3:
        raise SiteError("The file holds fewer than three points of x, y, z.")
    return p


def _read_text(path: str, survey: bool = False) -> np.ndarray:
    """A numbered survey list gives the northing first unless its first line says otherwise, as the survey import reads it."""
    from app.site.survey import first_is_north

    rows, looked, said = [], False, None
    with open(path, newline="", encoding=textfile.encoding_of(path), errors="replace") as fh:
        sample = fh.read(4096)
        fh.seek(0)
        delim = "," if sample.count(",") >= sample.count(";") and sample.count(",") else ";" if sample.count(";") else None
        reader = csv.reader(fh, delimiter=delim) if delim else (line.split() for line in fh)
        for r in reader:
            nums = []
            for c in r:
                try:
                    nums.append(float(c))
                except ValueError:
                    pass
            if survey and not looked and r:
                looked = True
                said = None if nums else first_is_north(" ".join(r))
            if len(nums) >= 4 and nums[0].is_integer():
                rows.append([nums[2], nums[1], nums[3]] if survey and said is not False else nums[1:4])
            elif len(nums) >= 3:
                rows.append([nums[1], nums[0], nums[2]] if said else nums[:3])
            if len(rows) > MAX_POINTS:
                raise SiteError("A point file holds at most %d points." % MAX_POINTS)
    if len(rows) < 3:
        raise SiteError("The file holds fewer than three points of x, y, z.")
    return np.asarray(rows, np.float64) * 1000.0


def decimate(p: np.ndarray, limit: int = DISPLAY, ground: bool = False) -> np.ndarray:
    if len(p) <= limit:
        return p
    lo, hi = p[:, :2].min(axis=0), p[:, :2].max(axis=0)
    area = max(float(np.prod(hi - lo)), 1.0)
    cell = math.sqrt(area / limit)
    key = np.floor((p[:, :2] - lo) / cell).astype(np.int64)
    k = key[:, 0] * (int((hi[1] - lo[1]) / cell) + 2) + key[:, 1]
    order = np.lexsort((p[:, 2], k)) if ground else np.argsort(k, kind="stable")
    ks = k[order]
    first = np.ones(len(ks), bool)
    first[1:] = ks[1:] != ks[:-1]
    return p[order[first]]


def distinct(p: np.ndarray) -> np.ndarray:
    q = np.round(p[:, :2] * 10.0).astype(np.int64)
    q -= q.min(axis=0)
    _, keep = np.unique(q[:, 0] * (int(q[:, 1].max()) + 1) + q[:, 1], return_index=True)
    return np.sort(keep)


def build_tin(pts: np.ndarray, breaklines: list | None = None, max_edge: float = 0.0) -> dict:
    from scipy.spatial import Delaunay, QhullError

    p = decimate(pts, MAX_TIN // 2, ground=True)
    extra = []
    for bl in breaklines or []:
        b = np.asarray(bl, float)
        for a, c in zip(b, b[1:]):
            L = float(np.linalg.norm(c[:2] - a[:2]))
            n = max(1, int(L / 2000.0))
            for i in range(n):
                extra.append(a + (c - a) * (i / n))
        extra.append(b[-1])
    if extra:
        p = np.vstack([p, np.asarray(extra)])
    p = p[(np.abs(p) < FAR).all(axis=1)]
    p = p[distinct(p)] if len(p) else p
    if len(p) < 3:
        raise SiteError("A surface needs three points or more.")
    try:
        tri = Delaunay(p[:, :2])
    except QhullError as err:
        raise SiteError("These points make no surface: they lie on one line, or a few of them are very far from the rest.") from err
    t = tri.simplices.astype(np.int64)
    if max_edge > 0:
        e = np.max([np.linalg.norm(p[t[:, i], :2] - p[t[:, (i + 1) % 3], :2], axis=1) for i in range(3)], axis=0)
        t = t[e <= max_edge]
    a = p[t[:, 1], :2] - p[t[:, 0], :2]
    b = p[t[:, 2], :2] - p[t[:, 0], :2]
    neg = (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) < 0
    t[neg] = t[neg][:, [0, 2, 1]]
    return {"verts": p, "tris": t}


def _locator(v: np.ndarray, t: np.ndarray) -> dict:
    P = v[t][:, :, :2]
    lo, hi = P.min(axis=1), P.max(axis=1)
    o = lo.min(axis=0)
    n = int(np.sqrt(len(t))) + 8
    size = np.maximum((hi.max(axis=0) - o) / n, 1e-9)
    c0 = np.clip(((lo - o) / size).astype(np.int64), 0, n - 1)
    c1 = np.clip(((hi - o) / size).astype(np.int64), 0, n - 1)
    sx, sy = c1[:, 0] - c0[:, 0] + 1, c1[:, 1] - c0[:, 1] + 1
    cnt = sx * sy
    tid = np.repeat(np.arange(len(t)), cnt)
    k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    cx = c0[tid, 0] + k % sx[tid]
    cy = c0[tid, 1] + k // sx[tid]
    cell = cy * n + cx
    order = np.argsort(cell, kind="stable")
    cell, tid = cell[order], tid[order]
    start = np.searchsorted(cell, np.arange(n * n + 1))
    a, b, c = P[:, 0], P[:, 1], P[:, 2]
    d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    return {"o": o, "size": size, "n": n, "start": start, "tid": tid, "c": c, "d": np.where(np.abs(d) < 1e-12, 1e-12, d), "b": b}


def sample(tin: dict, xy: np.ndarray) -> np.ndarray:
    v, t = tin["verts"], tin["tris"]
    xy = np.asarray(xy, float).reshape(-1, 2)
    out = np.full(len(xy), np.nan)
    if not len(t) or not len(xy):
        return out
    L = tin.get("_loc")
    if L is None:
        L = _locator(v, t)
        tin["_loc"] = L
    n = L["n"]
    q = np.floor((xy - L["o"]) / L["size"]).astype(np.int64)
    inb = (q[:, 0] >= 0) & (q[:, 1] >= 0) & (q[:, 0] <= n) & (q[:, 1] <= n)
    q = np.clip(q, 0, n - 1)
    cell = q[:, 1] * n + q[:, 0]
    s, e = L["start"][cell], L["start"][cell + 1]
    cnt = np.where(inb, e - s, 0)
    qi = np.repeat(np.arange(len(xy)), cnt)
    k = np.arange(cnt.sum()) - np.repeat(np.cumsum(cnt) - cnt, cnt)
    ti = L["tid"][s[qi] + k]
    p = xy[qi]
    c, b, d = L["c"][ti], L["b"][ti], L["d"][ti]
    l1 = ((b[:, 1] - c[:, 1]) * (p[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[:, 1] - c[:, 1])) / d
    a = v[t[ti, 0], :2]
    l2 = ((c[:, 1] - a[:, 1]) * (p[:, 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[:, 1] - c[:, 1])) / d
    l3 = 1.0 - l1 - l2
    eps = -1e-9
    hit = (l1 >= eps) & (l2 >= eps) & (l3 >= eps)
    if hit.any():
        zz = v[t[ti], 2]
        z = l1 * zz[:, 0] + l2 * zz[:, 1] + l3 * zz[:, 2]
        out[qi[hit][::-1]] = z[hit][::-1]
    return out


def volume_to_plane(tin: dict, polygon: list, z0: float) -> dict:
    import pyclipper

    v, t = tin["verts"], tin["tris"]
    Q = 10.0
    poly = [(int(round(x * Q)), int(round(y * Q))) for x, y in polygon]
    cut = fill = area = 0.0
    xs = np.array([p[0] for p in polygon])
    ys = np.array([p[1] for p in polygon])
    box = v[t][:, :, :2]
    lo, hi = box.min(axis=1), box.max(axis=1)
    near = (hi[:, 0] >= xs.min()) & (lo[:, 0] <= xs.max()) & (hi[:, 1] >= ys.min()) & (lo[:, 1] <= ys.max())
    for tri in t[near]:
        P = v[tri]
        pc = pyclipper.Pyclipper()
        pc.AddPath([(int(round(x * Q)), int(round(y * Q))) for x, y in P[:, :2]], pyclipper.PT_SUBJECT, True)
        pc.AddPath(poly, pyclipper.PT_CLIP, True)
        res = pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)
        if not res:
            continue
        n = np.cross(P[1] - P[0], P[2] - P[0])
        if abs(n[2]) < 1e-12:
            continue

        def z_at(x, y):
            return P[0][2] - (n[0] * (x - P[0][0]) + n[1] * (y - P[0][1])) / n[2]

        for ring in res:
            r = [(x / Q, y / Q) for x, y in ring]
            for i in range(1, len(r) - 1):
                tri2 = [r[0], r[i], r[i + 1]]
                c, f, a = _prism(tri2, z_at, z0)
                cut += c
                fill += f
                area += a
    return {"cut_m3": round(cut / 1e9, 3), "fill_m3": round(fill / 1e9, 3), "net_m3": round((cut - fill) / 1e9, 3), "area_m2": round(area / 1e6, 3)}


def _prism(tri: list, z_at, z0: float) -> tuple:
    pts = [(x, y, z_at(x, y) - z0) for x, y in tri]
    a = abs((tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1]) - (tri[2][0] - tri[0][0]) * (tri[1][1] - tri[0][1])) / 2.0
    if a < 1e-9:
        return 0.0, 0.0, 0.0
    hs = [p[2] for p in pts]
    if all(h >= 0 for h in hs):
        return a * sum(hs) / 3.0, 0.0, a
    if all(h <= 0 for h in hs):
        return 0.0, -a * sum(hs) / 3.0, a
    pos, neg = [], []
    n = 3
    for i in range(n):
        p, q = pts[i], pts[(i + 1) % n]
        (pos if p[2] >= 0 else neg).append(p)
        if (p[2] >= 0) != (q[2] >= 0):
            s = p[2] / (p[2] - q[2])
            m = (p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s, 0.0)
            pos.append(m)
            neg.append(m)
    return _poly_vol(pos), -_poly_vol(neg), a


def _poly_vol(pts: list) -> float:
    vol = 0.0
    for i in range(1, len(pts) - 1):
        a, b, c = pts[0], pts[i], pts[i + 1]
        ar = abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) / 2.0
        vol += ar * (a[2] + b[2] + c[2]) / 3.0
    return vol


def contours(tin: dict, interval: float, packed: bool = False) -> list:
    v, t = tin["verts"], tin["tris"]
    if interval <= 0:
        raise SiteError("A contour interval is above zero.")
    zmin, zmax = float(v[:, 2].min()), float(v[:, 2].max())
    if (zmax - zmin) / interval > 400:
        raise SiteError("That interval gives more than 400 contour levels.")
    out = []
    levels = np.arange(math.ceil(zmin / interval) * interval, zmax + 1e-9, interval)
    P = v[t]
    tz0, tz1 = P[:, :, 2].min(axis=1), P[:, :, 2].max(axis=1)
    for lv in levels:
        sel = np.nonzero((tz0 < lv) & (tz1 >= lv))[0]
        if not len(sel):
            continue
        Q = P[sel]
        z = Q[:, :, 2] - lv
        hits = []
        for i in range(3):
            a, b = Q[:, i], Q[:, (i + 1) % 3]
            za, zb = z[:, i], z[:, (i + 1) % 3]
            cross = (za < 0) != (zb < 0)
            s = np.where(cross, za / np.where(za == zb, 1.0, za - zb), 0.0)
            hits.append((cross, a[:, :2] + (b[:, :2] - a[:, :2]) * s[:, None]))
        on = np.stack([h[0] for h in hits])
        at = np.stack([h[1] for h in hits])
        two = np.nonzero(on.sum(axis=0) == 2)[0]
        if len(two):
            i = on[:, two].argmax(axis=0)
            j = 2 - on[::-1, two].argmax(axis=0)
            seg = np.full((len(two), 2, 3), float(lv))
            seg[:, 0, :2], seg[:, 1, :2] = at[i, two], at[j, two]
            seg = seg[np.abs(seg[:, 0, :2] - seg[:, 1, :2]).max(axis=1) > 0.01]
            if not len(seg):
                continue
            out.append({"z": float(lv), "segments": seg if packed else seg.tolist()})
    return out


def slopes(tin: dict, every: int = 1) -> list:
    v, t = tin["verts"], tin["tris"]
    out = []
    for tri in t[::max(1, every)]:
        P = v[tri]
        n = np.cross(P[1] - P[0], P[2] - P[0])
        if abs(n[2]) < 1e-9:
            continue
        g = -np.array([n[0], n[1]]) / n[2]
        s = float(np.linalg.norm(g))
        if s < 1e-6:
            continue
        out.append({"at": P.mean(axis=0).tolist(), "dir": (-g / s).tolist(), "slope_percent": round(s * 100.0, 2)})
    return out


def grid(tin: dict, cell: float) -> tuple:
    v = tin["verts"]
    lo, hi = v[:, :2].min(axis=0), v[:, :2].max(axis=0)
    nx, ny = int((hi[0] - lo[0]) / cell) + 1, int((hi[1] - lo[1]) / cell) + 1
    if nx * ny > 1_000_000:
        raise SiteError("The grid would have more than a million cells; use a larger cell.")
    gx, gy = np.meshgrid(lo[0] + np.arange(nx) * cell, lo[1] + np.arange(ny) * cell)
    z = sample(tin, np.column_stack([gx.ravel(), gy.ravel()])).reshape(ny, nx)
    return lo, z


def rain(tin: dict, cell: float = 1000.0, pond: float = 50.0, storm: dict | None = None) -> dict:
    lo, z = grid(tin, cell)
    from app.site import runoff

    W = runoff.basin(z)
    return runoff.report(lo, z, W, cell, pond, storm)


def route(tin: dict, a: list, b: list, cell: float = 2000.0, max_slope: float = 15.0) -> dict:
    lo, z = grid(tin, cell)
    ny, nx = z.shape
    ia = (int(round((a[1] - lo[1]) / cell)), int(round((a[0] - lo[0]) / cell)))
    ib = (int(round((b[1] - lo[1]) / cell)), int(round((b[0] - lo[0]) / cell)))
    for p in (ia, ib):
        if not (0 <= p[0] < ny and 0 <= p[1] < nx) or np.isnan(z[p]):
            raise SiteError("Both ends of a route lie on the surface.")
    dist = {ia: 0.0}
    prev = {}
    heap = [(0.0, ia)]
    while heap:
        d, p = heapq.heappop(heap)
        if p == ib:
            break
        if d > dist.get(p, math.inf):
            continue
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                q = (p[0] + dy, p[1] + dx)
                if (dy or dx) and 0 <= q[0] < ny and 0 <= q[1] < nx and not np.isnan(z[q]):
                    run = cell * math.hypot(dy, dx)
                    s = abs(z[q] - z[p]) / run * 100.0
                    if s > max_slope:
                        continue
                    nd = d + run * (1.0 + (s / 5.0) ** 2)
                    if nd < dist.get(q, math.inf):
                        dist[q] = nd
                        prev[q] = p
                        heapq.heappush(heap, (nd, q))
    if ib not in dist:
        raise SiteError("No route stays under %.0f percent slope." % max_slope)
    path = [ib]
    while path[-1] != ia:
        path.append(prev[path[-1]])
    pts = [[float(lo[0] + x * cell), float(lo[1] + y * cell), float(z[y, x])] for y, x in reversed(path)]
    L = sum(math.dist(p, q) for p, q in zip(pts, pts[1:]))
    return {"points": pts, "length_m": round(L / 1000.0, 2), "cost": round(dist[ib] / 1000.0, 2)}


def bands(z: np.ndarray, n: int = 8) -> np.ndarray:
    lo, hi = float(z.min()), float(z.max())
    t = np.clip((z - lo) / max(hi - lo, 1e-9), 0.0, 1.0)
    q = np.floor(t * n) / n
    c0, c1 = np.array([0.24, 0.48, 0.30]), np.array([0.78, 0.66, 0.44])
    return c0[None, :] * (1 - q[:, None]) + c1[None, :] * q[:, None]
