import math
import threading

import numpy as np
import pyclipper

Q = 10.0
CREASE = math.cos(math.radians(20.0))
EPS_IN = 0.05
EPS_Z = 0.5
LARGE = 250000.0
WATCH = threading.local()


def ints(ring) -> list:
    return [(int(round(p[0] * Q)), int(round(p[1] * Q))) for p in ring]


def floats(path) -> list:
    return [[p[0] / Q, p[1] / Q] for p in path]


def union(paths: list) -> list:
    if not paths:
        return []
    pc = pyclipper.Pyclipper()
    good = False
    for p in paths:
        try:
            pc.AddPath(p, pyclipper.PT_SUBJECT, True)
            good = True
        except pyclipper.ClipperException:
            continue
    return pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO) if good else []


def clip_open(paths: list, polys: list, mode) -> list:
    good = [p for p in paths if len(p) >= 2 and len(set(p)) >= 2]
    if not good:
        return []
    if not polys:
        return good if mode == pyclipper.CT_DIFFERENCE else []
    pc = pyclipper.Pyclipper()
    pc.AddPaths(good, pyclipper.PT_SUBJECT, False)
    pc.AddPaths(polys, pyclipper.PT_CLIP, True)
    return pyclipper.OpenPathsFromPolyTree(pc.Execute2(mode, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))


def uncovered(paths: list, polys: list) -> list:
    """The parts of open lines outside a union of outlines, by their crossings. The clipping library can put points of the
    outlines into a line that runs along one of them, or lose a part of such a line; this cannot. A line is covered when both
    its sides are, 0.2 mm away, so one along the seam of two outlines does not show and one along their rim does."""
    p, q = (np.array([z for path in paths for z in (path[:-1] if k == 0 else path[1:])], float).reshape(-1, 2) for k in (0, 1))
    on = (p != q).any(axis=1)
    p, u = p[on], (q - p)[on]
    a = np.concatenate([np.asarray(r, float) for r in polys])
    d = np.concatenate([np.roll(np.asarray(r, float), -1, axis=0) for r in polys]) - a
    if not len(p):
        return []
    every = np.arange(len(p))
    who, at = [every, every], [np.zeros(len(p)), np.ones(len(p))]
    step = max(1, 1000000 // len(a))
    for s in range(0, len(p), step):
        ps, us = p[s:s + step], u[s:s + step]
        cross = us[:, None, 0] * d[None, :, 1] - us[:, None, 1] * d[None, :, 0]
        wx, wy = a[None, :, 0] - ps[:, None, 0], a[None, :, 1] - ps[:, None, 1]
        with np.errstate(divide="ignore", invalid="ignore"):
            k, m = (wx * d[None, :, 1] - wy * d[None, :, 0]) / cross, (wx * us[:, None, 1] - wy * us[:, None, 0]) / cross
        i, j = np.nonzero((np.abs(cross) > 1e-9) & (k > 0) & (k < 1) & (m >= 0) & (m <= 1))
        who.append(i + s)
        at.append(k[i, j])
    who, at = np.concatenate(who), np.concatenate(at)
    order = np.lexsort((at, who))
    who, at = who[order], at[order]
    size = np.hypot(u[:, 0], u[:, 1])
    k = np.flatnonzero((who[1:] == who[:-1]) & ((at[1:] - at[:-1]) * size[who[1:]] >= 1.0))
    i, lo, hi = who[k], at[k], at[k + 1]
    mid = p[i] + u[i] * ((lo + hi) / 2.0)[:, None]
    aside = np.stack([-u[i, 1], u[i, 0]], axis=1) / size[i, None] * 2.0
    free = np.zeros(len(i), bool)
    for s in range(0, len(i), step):
        for at in (mid[s:s + step] + aside[s:s + step], mid[s:s + step] - aside[s:s + step]):
            x, y = at[:, None, 0], at[:, None, 1]
            up = (a[None, :, 1] <= y) != (a[None, :, 1] + d[None, :, 1] <= y)
            with np.errstate(divide="ignore", invalid="ignore"):
                free[s:s + step] |= np.count_nonzero(up & (a[None, :, 0] + (y - a[None, :, 1]) / d[None, :, 1] * d[None, :, 0] > x), axis=1) % 2 == 0
    i, lo, hi = i[free], lo[free], hi[free]
    out = []
    for s, e in zip(np.rint(p[i] + u[i] * lo[:, None]).astype(int).tolist(), np.rint(p[i] + u[i] * hi[:, None]).astype(int).tolist()):
        s, e = tuple(s), tuple(e)
        if out and out[-1][-1] == s:
            out[-1].append(e)
        else:
            out.append([s, e])
    return out


def split(v, t, z: float) -> tuple:
    """An open shape cut level at z: the lines of the cut, and the triangles that remain below it."""
    v, t = np.asarray(v, float), np.asarray(t, np.int64)
    d = v[t][:, :, 2] - z
    low = d <= 0.0
    n = low.sum(axis=1)
    keep, more, segs = [t[n == 3]], [], []
    extra, shared = [], {}

    def point(i: int, j: int, di: float, dj: float) -> int:
        key = (i, j) if i < j else (j, i)
        if key not in shared:
            shared[key] = len(v) + len(extra)
            extra.append(v[i] + (v[j] - v[i]) * (di / (di - dj)))
        return shared[key]

    for k in np.nonzero((n == 1) | (n == 2))[0]:
        lone = int(np.nonzero(low[k] == (n[k] == 1))[0][0])
        a, b, c = (int(t[k][(lone + i) % 3]) for i in range(3))
        da, db, dc = (d[k][(lone + i) % 3] for i in range(3))
        i, j = point(a, b, da, db), point(a, c, da, dc)
        p, q = extra[i - len(v)], extra[j - len(v)]
        segs.append(((float(p[0]), float(p[1])), (float(q[0]), float(q[1]))))
        more += [[a, i, j]] if n[k] == 1 else [[i, b, c], [i, c, j]]
    if more:
        keep.append(np.asarray(more, np.int64))
        v = np.concatenate([v, np.asarray(extra)])
    return chain([s for s in segs if math.dist(*s) > 1e-3]), v, np.concatenate(keep)


def chain(segs: list) -> list:
    ends: dict = {}
    for i, s in enumerate(segs):
        for k in (0, 1):
            ends.setdefault((round(s[k][0], 2), round(s[k][1], 2)), []).append((i, k))
    used = [False] * len(segs)
    out = []
    for i, s in enumerate(segs):
        if used[i]:
            continue
        used[i] = True
        path = [s[0], s[1]]
        for side in (1, 0):
            while True:
                tip = path[-1] if side == 1 else path[0]
                nxt = next(((j, k) for j, k in ends.get((round(tip[0], 2), round(tip[1], 2)), []) if not used[j]), None)
                if nxt is None:
                    break
                j, k = nxt
                used[j] = True
                path.insert(len(path) if side == 1 else 0, segs[j][1 - k])
        out.append(path)
    return out


def item(v, f, eid: str, layer: str, sil=None) -> dict | None:
    v = np.asarray(v, np.float64)
    f = np.asarray(f, np.int64)
    if not len(f):
        return None
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    ln = np.linalg.norm(n, axis=1)
    ok = ln > 1e-9
    n[ok] /= ln[ok, None]
    front = n[:, 2] > 1e-6
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    owner = np.concatenate([np.arange(len(f))] * 3)
    key = np.sort(e, axis=1)
    order = np.lexsort((key[:, 1], key[:, 0]))
    key, owner = key[order], owner[order]
    start = np.ones(len(key), bool)
    start[1:] = (key[1:] != key[:-1]).any(axis=1)
    first = np.flatnonzero(start)
    size = np.diff(np.append(first, len(key)))
    t0 = owner[first]
    t1 = np.where(size > 1, owner[np.minimum(first + 1, len(owner) - 1)], t0)
    lone = size == 1
    dot = np.einsum("ij,ij->i", n[t0], n[t1])
    keep = np.where(lone, True if not front.any() else front[t0], (front[t0] != front[t1]) | ((front[t0] | front[t1]) & (dot < CREASE)))
    ks = key[first][keep]
    if not len(ks):
        return None
    segs = np.stack([v[ks[:, 0]], v[ks[:, 1]]], axis=1)
    flat = np.linalg.norm(segs[:, 1, :2] - segs[:, 0, :2], axis=1) > 0.05
    segs = segs[flat]
    if not len(segs):
        return None
    tri = np.stack([a, b, c], axis=1)[front]
    return {"near": float(v[:, 2].max()), "far": float(v[:, 2].min()), "e": eid, "L": layer, "segs": segs, "tri": tri, "sil": sil, "box": (*v[:, :2].min(axis=0), *v[:, :2].max(axis=0))}


def outline(it: dict) -> list:
    if it.get("sil") is None:
        it["sil"] = [floats(p) for p in union(rims(it["tri"]))] if len(it["tri"]) else []
    return it["sil"]


def rims(tri: np.ndarray) -> list:
    """Closed lines around triangles that all turn the same way. They wind as often round a point as the triangles do, so
    their union is that of the triangles, with far fewer points."""
    p = np.rint(tri[:, :, :2] * Q).astype(np.int64)
    xy, of = np.unique(p.reshape(-1, 2), axis=0, return_inverse=True)
    f, n = of.reshape(-1, 3), len(xy)
    a, b = np.concatenate([f[:, 0], f[:, 1], f[:, 2]]), np.concatenate([f[:, 1], f[:, 2], f[:, 0]])
    key, at = np.unique(np.minimum(a, b) * n + np.maximum(a, b), return_inverse=True)
    net = np.bincount(at.ravel(), weights=np.sign(b - a), minlength=len(key)).astype(np.int64)
    lo, hi = key // n, key % n
    times = np.abs(net)
    start, end = np.repeat(np.where(net > 0, lo, hi), times), np.repeat(np.where(net > 0, hi, lo), times)
    ways: dict = {}
    for s, e in zip(start.tolist(), end.tolist()):
        ways.setdefault(s, []).append(e)
    points = [tuple(q) for q in xy.tolist()]
    out = []
    for s in list(ways):
        while ways[s]:
            path, v = [], s
            while ways[v]:
                path.append(points[v])
                v = ways[v].pop()
            out.append(path)
    return out


def extent(it: dict) -> tuple:
    """The box and the highest point of every triangle of an item, and four numbers for each point under it: how far it is
    inside the three edges and how high the triangle is there, as factors of x, y and 1."""
    if "ext" not in it:
        t = it["tri"]
        sides = np.empty((len(t), 4, 3))
        e = np.roll(t[:, :, :2], -1, axis=1) - t[:, :, :2]
        e /= np.hypot(e[:, :, 0], e[:, :, 1])[:, :, None] + 1e-12
        sides[:, :3, 0], sides[:, :3, 1] = -e[:, :, 1], e[:, :, 0]
        sides[:, :3, 2] = e[:, :, 1] * t[:, :, 0] - e[:, :, 0] * t[:, :, 1] - EPS_IN
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        nz = np.where(np.abs(n[:, 2]) < 1e-12, 1e-12, n[:, 2])
        sides[:, 3, 0], sides[:, 3, 1] = -n[:, 0] / nz, -n[:, 1] / nz
        sides[:, 3, 2] = t[:, 0, 2] - EPS_Z + (n[:, 0] * t[:, 0, 0] + n[:, 1] * t[:, 0, 1]) / nz
        it["ext"] = t[:, :, :2].min(axis=1), t[:, :, :2].max(axis=1), t[:, :, 2].max(axis=1), sides
    return it["ext"]


def pairs(slo, shi, low, lo, hi, top):
    """Every line with every triangle that may lie over it. The field is halved until few are left on either side, because
    comparing all with all takes most of the time of a large view."""
    work = [(np.arange(len(slo)), np.arange(len(lo)), (-np.inf, -np.inf), (np.inf, np.inf), 0)]
    while work:
        s, t, a, b, deep = work.pop()
        if not len(s) or not len(t):
            continue
        if len(s) * len(t) > 40000 and deep < 24:
            mid = (np.maximum(slo[s], a) + np.minimum(shi[s], b)) / 2.0
            ways = []
            for k in (0, 1):
                m = float(np.median(mid[:, k]))
                sl, sr, tl, tr = s[slo[s, k] < m], s[shi[s, k] >= m], t[lo[t, k] < m], t[hi[t, k] >= m]
                ways.append((len(sl) * len(tl) + len(sr) * len(tr), k, m, sl, sr, tl, tr))
            cost, k, m, sl, sr, tl, tr = min(ways, key=lambda w: w[0])
            if cost < 0.8 * len(s) * len(t):
                work.append((sl, tl, a, (m, b[1]) if k == 0 else (b[0], m), deep + 1))
                work.append((sr, tr, (m, a[1]) if k == 0 else (a[0], m), b, deep + 1))
                continue
        step = max(1, 2000000 // len(t))
        for at in range(0, len(s), step):
            q = s[at:at + step]
            x, y = np.maximum(slo[q, None, 0], lo[None, t, 0]), np.maximum(slo[q, None, 1], lo[None, t, 1])
            hit = (slo[q, None, 0] < hi[None, t, 0]) & (shi[q, None, 0] > lo[None, t, 0]) & (slo[q, None, 1] < hi[None, t, 1]) & (shi[q, None, 1] > lo[None, t, 1]) & (low[q, None] < top[None, t] - EPS_Z)
            si, ti = np.nonzero(hit & (x >= a[0]) & (x < b[0]) & (y >= a[1]) & (y < b[1]))
            if len(si):
                yield q[si], t[ti]


def _hidden(segs: np.ndarray, ext: tuple) -> tuple:
    out = [(np.zeros(0, np.int64), np.zeros(0), np.zeros(0))]
    got, n = [], 0

    def flush():
        nonlocal got, n
        if got:
            out.append(_covered(segs, ext[3], np.concatenate([g[0] for g in got]), np.concatenate([g[1] for g in got])))
        got, n = [], 0

    for si, ti in pairs(segs[:, :, :2].min(axis=1), segs[:, :, :2].max(axis=1), segs[:, :, 2].min(axis=1), *ext[:3]):
        got.append((si, ti))
        n += len(si)
        if n > 200000:
            flush()
    flush()
    return tuple(np.concatenate([o[k] for o in out]) for k in range(3))


def _covered(segs: np.ndarray, sides: np.ndarray, si: np.ndarray, ti: np.ndarray) -> tuple:
    """From where to where, as parts of its length, each line runs below its triangle."""
    u0, u1 = np.zeros(len(si)), np.ones(len(si))
    for k in (3, 0, 1, 2):
        w, A, B = sides[ti, k], segs[si, 0], segs[si, 1]
        c0, c1 = w[:, 0] * A[:, 0] + w[:, 1] * A[:, 1] + w[:, 2], w[:, 0] * B[:, 0] + w[:, 1] * B[:, 1] + w[:, 2]
        if k == 3:
            c0, c1 = c0 - A[:, 2], c1 - B[:, 2]
        slope = c1 - c0
        with np.errstate(divide="ignore", invalid="ignore"):
            r = -c0 / slope
        u0 = np.where(slope > 1e-9, np.maximum(u0, r), u0)
        u1 = np.where(slope < -1e-9, np.minimum(u1, r), u1)
        on = (u1 - u0 > 1e-7) & ((np.abs(slope) > 1e-9) | (c0 >= 0))
        if not on.all():
            si, ti, u0, u1 = si[on], ti[on], u0[on], u1[on]
    good = u1 - u0 > 1e-7
    return si[good], u0[good], u1[good]


def _visible(segs: np.ndarray, hidden: tuple) -> list:
    """What is left of every line, from its start to its end."""
    n = len(segs)
    a, d = segs[:, 0, :2], segs[:, 1, :2] - segs[:, 0, :2]
    every = np.arange(n)
    i = np.concatenate([every, hidden[0], every])
    x = np.concatenate([np.zeros(n), hidden[1], np.ones(n)])
    y = np.concatenate([np.zeros(n), hidden[2], np.ones(n)])
    order = np.lexsort((x, i))
    i, x, y = i[order], x[order], y[order]
    done = np.maximum.accumulate(y + 2.0 * i) - 2.0 * i
    gap = 0.4 / np.hypot(d[:, 0], d[:, 1])
    k = np.flatnonzero((i[1:] == i[:-1]) & (x[1:] > done[:-1] + gap[i[1:]]))
    j = i[k]
    return np.stack([a[j] + d[j] * done[k, None], a[j] + d[j] * x[k + 1, None]], axis=1).tolist()


class Front:
    """The ground covered by what stands in front, for asking about one small box at a time. Parts of like size are joined, so
    a big one is not joined again for every small thing added to it."""

    def __init__(self, polys: list):
        self.parts = []
        self.add(polys)

    def add(self, polys: list) -> None:
        polys = union(polys)
        size = sum(map(len, polys))
        while polys and self.parts and self.parts[-1][0] < 2 * size:
            polys = union(self.parts.pop()[1] + polys)
            size = sum(map(len, polys))
        if polys:
            rings = [np.array(p, np.int64) for p in polys]
            self.parts.append((size, polys, rings, np.array([(*r.min(axis=0), *r.max(axis=0)) for r in rings])))

    def near(self, b) -> list:
        """The outlines as they are in the box. Points far outside it are left out where the edge that takes their place stays
        on the same side."""
        x0, y0, x1, y1 = (int(b[0] * Q) - 100, int(b[1] * Q) - 100, int(b[2] * Q) + 100, int(b[3] * Q) + 100)
        out, parts = [], 0
        for _, polys, rings, box in self.parts:
            on = np.flatnonzero((box[:, 0] <= x1) & (box[:, 2] >= x0) & (box[:, 1] <= y1) & (box[:, 3] >= y0)).tolist()
            parts += bool(on)
            for i in on:
                r = rings[i]
                if len(r) <= 12:
                    out.append(polys[i])
                    continue
                for k, side, at in ((0, -1, x0), (0, 1, x1), (1, -1, y0), (1, 1, y1)):
                    far = (r[:, k] - at) * side > 0
                    r = r[~(far & np.roll(far, 1) & np.roll(far, -1))]
                if len(r) > 2 and np.linalg.matrix_rank(r[1:] - r[0]) > 1:
                    out.append([tuple(p) for p in r.tolist()])
        return union(out) if parts > 1 else out


def _large(items: list) -> tuple:
    """The large triangles of all items and their lowest points, highest first. A wall or a floor reaches far back, so as a
    whole it is seldom in front of a thing; its faces are, and they hide most of a building."""
    big = [t for t in (it["tri"] for it in items) if len(t)]
    if not big:
        return np.zeros((0, 3, 3)), np.zeros(0)
    t = np.concatenate(big)
    a, b = t[:, 1, :2] - t[:, 0, :2], t[:, 2, :2] - t[:, 0, :2]
    t = t[a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0] > 2 * LARGE]
    low = t[:, :, 2].min(axis=1)
    order = np.argsort(-low, kind="stable")
    return t[order], low[order]


def _behind(b,polys: list) -> bool:
    """Whether a box lies wholly behind outlines."""
    x0, y0, x1, y1 = int(b[0] * Q) - 2, int(b[1] * Q) - 2, int(b[2] * Q) + 2, int(b[3] * Q) + 2
    pc = pyclipper.Pyclipper()
    pc.AddPath([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], pyclipper.PT_SUBJECT, True)
    pc.AddPaths(polys, pyclipper.PT_CLIP, True)
    return not pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)


def hide(items: list, occluders: list | None = None) -> list:
    if not items:
        return []
    front = Front([ints(r) for r in (occluders or [])])
    near = np.array([it["near"] for it in items])
    far = np.array([it["far"] for it in items])
    box = np.array([it["box"] for it in items], float)
    behind = np.argsort(-far, kind="stable")
    large, sill = _large(items)
    at, seat, out = 0, 0, []
    tell = getattr(WATCH, "tell", None)
    for n, i in enumerate(np.argsort(-near, kind="stable").tolist()):
        if tell:
            tell(n / len(items))
        it = items[i]
        fresh = []
        to = seat + int(np.searchsorted(-sill[seat:], -(near[i] + EPS_Z), side="right"))
        if to > seat:
            fresh = rims(large[seat:to])
            seat = to
        while at < len(behind) and far[behind[at]] >= near[i] - EPS_Z:
            if behind[at] != i:
                fresh += [ints(r) for r in outline(items[behind[at]])]
            at += 1
        if fresh:
            front.add(fresh)
        b = box[i]
        done = front.near(b)
        if done and len(it["segs"]) > 4 and _behind(b, done):
            continue
        mixed = np.flatnonzero((far < near[i] - EPS_Z) & (near > far[i] + EPS_Z) & (box[:, 0] < b[2]) & (box[:, 2] > b[0]) & (box[:, 1] < b[3]) & (box[:, 3] > b[1]))
        segs = it["segs"]
        low, over = float(segs[:, :, 2].min()), []
        for j in mixed.tolist():
            if len(items[j]["tri"]) > (2 if j == i else 0):
                lo, hi, top, sides = extent(items[j])
                on = (top > low + EPS_Z) & (lo[:, 0] < b[2]) & (hi[:, 0] > b[0]) & (lo[:, 1] < b[3]) & (hi[:, 1] > b[1])
                if on.any():
                    over.append((lo[on], hi[on], top[on], sides[on]))
        seen = _visible(segs, _hidden(segs, tuple(np.concatenate(c) for c in zip(*over)))) if over else segs[:, :, :2].tolist()
        whole = [ints(q) for q in chain(seen)]
        for p in uncovered(whole, done) if done and whole else whole:
            if len(p) >= 2:
                out.append({"k": "pl", "L": it["L"], "e": it["e"], "pts": floats(p)})
    return out
