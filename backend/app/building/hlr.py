import math

import numpy as np
import pyclipper

Q = 10.0
CREASE = math.cos(math.radians(20.0))
EPS_IN = 0.05
EPS_Z = 0.5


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
    outlines into a line that runs along one of them; this cannot."""
    a = np.concatenate([np.asarray(p, float) for p in polys])
    d = np.concatenate([np.roll(np.asarray(p, float), -1, axis=0) for p in polys]) - a
    out = []
    for path in paths:
        for p, q in zip(path, path[1:]):
            if p == q:
                continue
            s, u = np.asarray(p, float), np.asarray(q, float) - p
            cross = u[0] * d[:, 1] - u[1] * d[:, 0]
            w = a - s
            on = np.abs(cross) > 1e-9
            k = (w[on, 0] * d[on, 1] - w[on, 1] * d[on, 0]) / cross[on]
            m = (w[on, 0] * u[1] - w[on, 1] * u[0]) / cross[on]
            cuts = np.unique(np.concatenate([[0.0, 1.0], k[(k > 0) & (k < 1) & (m >= 0) & (m <= 1)]]))
            for lo, hi in zip(cuts[:-1], cuts[1:]):
                if (hi - lo) * math.hypot(*u) < 1.0:
                    continue
                x, y = s + u * (lo + hi) / 2.0
                up = (a[:, 1] <= y) != (a[:, 1] + d[:, 1] <= y)
                if np.count_nonzero(a[up, 0] + (y - a[up, 1]) / d[up, 1] * d[up, 0] > x) % 2 == 0:
                    out.append([tuple(np.rint(s + u * lo).astype(int).tolist()), tuple(np.rint(s + u * hi).astype(int).tolist())])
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
        it["sil"] = [floats(p) for p in union([ints(t[:, :2]) for t in it["tri"]])] if len(it["tri"]) else []
    return it["sil"]


def _hidden(segs: np.ndarray, tri: np.ndarray) -> list:
    out = [[] for _ in range(len(segs))]
    lo, hi = tri[:, :, :2].min(axis=1), tri[:, :, :2].max(axis=1)
    top = tri[:, :, 2].max(axis=1)
    slo, shi = segs[:, :, :2].min(axis=1), segs[:, :, :2].max(axis=1)
    low = segs[:, :, 2].min(axis=1)
    step = max(1, 4000000 // max(len(tri), 1))
    for s0 in range(0, len(segs), step):
        s1 = min(len(segs), s0 + step)
        hit = (slo[s0:s1, None, 0] < hi[None, :, 0]) & (shi[s0:s1, None, 0] > lo[None, :, 0]) & (slo[s0:s1, None, 1] < hi[None, :, 1]) & (shi[s0:s1, None, 1] > lo[None, :, 1]) & (low[s0:s1, None] < top[None, :] - EPS_Z)
        si, ti = np.nonzero(hit)
        if not len(si):
            continue
        si = si + s0
        A, B, T = segs[si, 0], segs[si, 1], tri[ti]
        D = B - A
        u0, u1 = np.zeros(len(si)), np.ones(len(si))

        def trim(c0, c1):
            nonlocal u0, u1
            with np.errstate(divide="ignore", invalid="ignore"):
                r = -c0 / c1
            pos, neg, flat = c1 > 1e-12, c1 < -1e-12, np.abs(c1) <= 1e-12
            u0 = np.where(pos, np.maximum(u0, r), u0)
            u1 = np.where(neg, np.minimum(u1, r), u1)
            u1 = np.where(flat & (c0 < 0), -1.0, u1)

        for k in range(3):
            p, q = T[:, k, :2], T[:, (k + 1) % 3, :2]
            e = q - p
            L = np.linalg.norm(e, axis=1) + 1e-12
            c0 = (e[:, 0] * (A[:, 1] - p[:, 1]) - e[:, 1] * (A[:, 0] - p[:, 0])) / L - EPS_IN
            c1 = (e[:, 0] * D[:, 1] - e[:, 1] * D[:, 0]) / L
            trim(c0, c1)
        n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
        nz = np.where(np.abs(n[:, 2]) < 1e-12, 1e-12, n[:, 2])
        za = T[:, 0, 2] - (n[:, 0] * (A[:, 0] - T[:, 0, 0]) + n[:, 1] * (A[:, 1] - T[:, 0, 1])) / nz
        zb = T[:, 0, 2] - (n[:, 0] * (B[:, 0] - T[:, 0, 0]) + n[:, 1] * (B[:, 1] - T[:, 0, 1])) / nz
        d0, d1 = za - A[:, 2] - EPS_Z, zb - B[:, 2] - EPS_Z
        trim(d0, d1 - d0)
        good = u1 - u0 > 1e-7
        for i, x, y in zip(si[good].tolist(), u0[good].tolist(), u1[good].tolist()):
            out[i].append((x, y))
    return out


def _visible(segs: np.ndarray, hidden: list) -> list:
    out = []
    for s, h in zip(segs, hidden):
        a, b = s[0], s[1]
        L = float(math.hypot(b[0] - a[0], b[1] - a[1]))
        gap = 0.4 / L
        at = 0.0
        free = []
        for x, y in sorted(h):
            if x > at + gap:
                free.append((at, x))
            at = max(at, y)
        if at < 1.0 - gap:
            free.append((at, 1.0))
        for x, y in free:
            out.append([[float(a[0] + (b[0] - a[0]) * x), float(a[1] + (b[1] - a[1]) * x)], [float(a[0] + (b[0] - a[0]) * y), float(a[1] + (b[1] - a[1]) * y)]])
    return out


def hide(items: list, occluders: list | None = None) -> list:
    if not items:
        return []
    done = union([ints(r) for r in (occluders or [])])
    near = np.array([it["near"] for it in items])
    far = np.array([it["far"] for it in items])
    box = np.array([it["box"] for it in items], float)
    behind = np.argsort(-far, kind="stable")
    at, out = 0, []
    for i in np.argsort(-near, kind="stable").tolist():
        it = items[i]
        fresh = []
        while at < len(behind) and far[behind[at]] >= near[i] - EPS_Z:
            if behind[at] != i:
                fresh += [ints(r) for r in outline(items[behind[at]])]
            at += 1
        if fresh:
            done = union(done + fresh)
        b = box[i]
        mixed = np.flatnonzero((far < near[i] - EPS_Z) & (near > far[i] + EPS_Z) & (box[:, 0] < b[2]) & (box[:, 2] > b[0]) & (box[:, 1] < b[3]) & (box[:, 3] > b[1]))
        tri = [items[j]["tri"] for j in mixed.tolist() if len(items[j]["tri"]) and (j != i or len(it["tri"]) > 2)]
        segs = it["segs"]
        seen = _visible(segs, _hidden(segs, np.concatenate(tri))) if tri else [[[float(p[0]), float(p[1])], [float(q[0]), float(q[1])]] for p, q in segs]
        whole = [ints(q) for q in chain(seen)]
        clear = clip_open(whole, done, pyclipper.CT_DIFFERENCE)
        if done and any(not (b[0] * Q - 5 <= x <= b[2] * Q + 5 and b[1] * Q - 5 <= y <= b[3] * Q + 5) for p in clear for x, y in p):
            clear = uncovered(whole, done)
        for p in clear:
            if len(p) >= 2:
                out.append({"k": "pl", "L": it["L"], "e": it["e"], "pts": floats(p)})
    return out
