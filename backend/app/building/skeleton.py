import math

import manifold3d as mf

from app.meshes import closed

EPS = 1e-7


class _V:
    __slots__ = ("a", "b", "p", "t", "v")

    def __init__(self, a, b, p, t, v):
        self.a, self.b, self.p, self.t, self.v = a, b, p, t, v

    def at(self, t: float) -> tuple:
        return self.p[0] + self.v[0] * (t - self.t), self.p[1] + self.v[1] * (t - self.t)


def clean(ring: list, speeds: list) -> tuple:
    pts = [(float(p[0]), float(p[1])) for p in ring]
    sp = list(speeds)
    area = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))
    src = list(range(len(pts)))
    if area < 0:
        n = len(pts)
        pts = pts[::-1]
        sp = [sp[(n - 2 - i) % n] for i in range(n)]
        src = [(n - 2 - i) % n for i in range(n)]
    moved = True
    while moved and len(pts) > 3:
        moved = False
        for i in range(len(pts)):
            n = len(pts)
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
            if math.dist(b, c) < 1.0:
                del pts[i], sp[i], src[i]
                moved = True
                break
            cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
            if abs(cr) < 1e-6 * math.dist(a, b) * math.dist(b, c) and dot > 0 and abs(sp[i - 1] - sp[i]) < 1e-9:
                del pts[i], sp[i], src[i]
                moved = True
                break
    return pts, sp, src


def faces(ring: list, speeds: list) -> list | None:
    pts, sp, src = clean(ring, speeds)
    n = len(pts)
    if n < 3 or n > 400:
        return None
    k0 = max(math.dist(pts[i], pts[(i + 1) % n]) for i in range(n))
    P = [(p[0] / k0, p[1] / k0) for p in pts]
    D = []
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        L = math.dist(a, b)
        D.append(((b[0] - a[0]) / L, (b[1] - a[1]) / L))
    N = [(-d[1], d[0]) for d in D]
    C = [N[i][0] * P[i][0] + N[i][1] * P[i][1] for i in range(n)]
    arcs = []

    def velocity(a: int, b: int):
        den = N[a][0] * N[b][1] - N[a][1] * N[b][0]
        if abs(den) < 1e-9:
            if N[a][0] * N[b][0] + N[a][1] * N[b][1] > 0:
                w = max(sp[a], sp[b])
                return N[a][0] * w, N[a][1] * w
            return None
        return (sp[a] * N[b][1] - sp[b] * N[a][1]) / den, (sp[b] * N[a][0] - sp[a] * N[b][0]) / den

    def record(a: int, b: int, p, tp: float, q, tq: float) -> None:
        if math.dist(p, q) > EPS or abs(tp - tq) > EPS:
            arcs.append((a, b, (p[0], p[1], tp), (q[0], q[1], tq)))

    def close(v: _V, t: float) -> tuple:
        q = v.at(t)
        record(v.a, v.b, v.p, v.t, q, t)
        return q

    first = []
    for i in range(n):
        v = velocity(i - 1 if i else n - 1, i)
        if v is None:
            return None
        first.append(_V((i - 1) % n, i, P[i], 0.0, v))
    todo = [(first, 0.0)]
    steps = 0
    while todo:
        loop, now = todo.pop()
        while True:
            steps += 1
            if steps > 40 * n + 200:
                return None
            m = len(loop)
            if m < 2:
                break
            if m == 2:
                p, q = close(loop[0], now), close(loop[1], now)
                record(loop[0].a, loop[0].b, p, now, q, now)
                break
            best = None
            for i in range(m):
                u, v = loop[i], loop[(i + 1) % m]
                e = u.b
                pu, pv = u.at(now), v.at(now)
                L = (pv[0] - pu[0]) * D[e][0] + (pv[1] - pu[1]) * D[e][1]
                S = (v.v[0] - u.v[0]) * D[e][0] + (v.v[1] - u.v[1]) * D[e][1]
                if L <= 1e-8:
                    t = now
                elif S < -1e-12:
                    t = now - L / S
                else:
                    continue
                if best is None or t < best[0] - 1e-10:
                    best = (t, "edge", i, None)
            for i in range(m):
                u = loop[i]
                a, b = u.a, u.b
                if D[a][0] * D[b][1] - D[a][1] * D[b][0] > -1e-9:
                    continue
                pu = u.at(now)
                for j in range(m):
                    e = loop[j].b
                    if e in (a, b):
                        continue
                    gap = N[e][0] * pu[0] + N[e][1] * pu[1] - C[e] - sp[e] * now
                    rate = N[e][0] * u.v[0] + N[e][1] * u.v[1] - sp[e]
                    if rate > -1e-12 or gap < -1e-8:
                        continue
                    t = now - max(gap, 0.0) / rate
                    if best is not None and t > best[0] - 1e-10:
                        continue
                    q = u.at(t)
                    s0, s1 = loop[j].at(t), loop[(j + 1) % m].at(t)
                    x0 = (q[0] - s0[0]) * D[e][0] + (q[1] - s0[1]) * D[e][1]
                    x1 = (s1[0] - q[0]) * D[e][0] + (s1[1] - q[1]) * D[e][1]
                    if x0 < -1e-7 or x1 < -1e-7:
                        continue
                    best = (t, "split", i, j)
            if best is None:
                return None
            t, kind, i, j = best
            t = max(t, now)
            if kind == "edge":
                u, v = loop[i], loop[(i + 1) % m]
                if m == 3:
                    w = loop[(i + 2) % 3]
                    q = u.at(t)
                    for x in (u, v, w):
                        r = close(x, t)
                        record(x.a, x.b, r, t, q, t)
                    break
                q = u.at(t)
                record(u.a, u.b, u.p, u.t, q, t)
                record(v.a, v.b, v.p, v.t, q, t)
                p_, q_ = u.a, v.b
                rest = [loop[(i + 2 + k) % m] for k in range(m - 2)]
                loop = _join(rest, p_, q_, q, t, velocity, record, D)
                now = t
                if loop is None:
                    return None
                continue
            u = loop[i]
            q = close(u, t)
            e = loop[j].b
            seq = [loop[(i + 1 + k) % m] for k in range(m - 1)]
            cut = next(k for k, x in enumerate(seq) if x.b == e and x is loop[j])
            one, two = seq[:cut + 1], seq[cut + 1:]
            A = _join(one, e, u.b, q, t, velocity, record, D)
            B = _join(two, u.a, e, q, t, velocity, record, D)
            if A is None or B is None:
                return None
            todo.append((B, t))
            loop, now = A, t
    out = []
    for i in range(n):
        a, b = P[i], P[(i + 1) % n]
        segs = [((a[0], a[1], 0.0), (b[0], b[1], 0.0))] + [(p, q) for x, y, p, q in arcs if i in (x, y)]
        poly = _walk(segs)
        if poly is None:
            return None
        out.append((src[i], [(x * k0, y * k0, z * k0) for x, y, z in poly]))
    whole = abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n))) / 2.0
    got = sum(max(0.0, _area(f)) for _, f in out)
    return out if abs(got - whole) < 1e-5 * whole else None


def _join(rest: list, a: int, b: int, q, t: float, velocity, record, D) -> list | None:
    rest = list(rest)
    p = q
    for _ in range(len(rest) + 2):
        if len(rest) == 0:
            return []
        if a == b:
            if len(rest) == 1:
                r = rest[0].at(t)
                record(rest[0].a, rest[0].b, rest[0].p, rest[0].t, r, t)
                return []
            return None
        v = velocity(a, b)
        if v is not None:
            return [_V(a, b, p, t, v), *rest]
        prev, nxt = rest[-1], rest[0]
        if len(rest) == 1:
            return [_V(a, b, p, t, (0.0, 0.0)), rest[0]]
        pa, pb = prev.at(t), nxt.at(t)
        la, lb = math.dist(pa, p), math.dist(pb, p)
        if abs(la - lb) < 1e-7:
            record(a, b, p, t, pa, t)
            record(prev.a, prev.b, prev.p, prev.t, pa, t)
            record(nxt.a, nxt.b, nxt.p, nxt.t, pa, t)
            a, b, p = prev.a, nxt.b, pa
            rest = rest[1:-1]
        elif la < lb:
            record(a, b, p, t, pa, t)
            record(prev.a, prev.b, prev.p, prev.t, pa, t)
            a, p = prev.a, pa
            rest = rest[:-1]
        else:
            record(a, b, p, t, pb, t)
            record(nxt.a, nxt.b, nxt.p, nxt.t, pb, t)
            b, p = nxt.b, pb
            rest = rest[1:]
    return None


def _walk(segs: list) -> list | None:
    def key(p):
        return round(p[0] * 2e5), round(p[1] * 2e5), round(p[2] * 2e5)

    nodes, near = [], {}

    def node(p) -> int:
        k = key(p)
        for dx in (0, -1, 1):
            for dy in (0, -1, 1):
                for dz in (0, -1, 1):
                    hit = near.get((k[0] + dx, k[1] + dy, k[2] + dz))
                    if hit is not None:
                        return hit
        nodes.append(p)
        near[k] = len(nodes) - 1
        return len(nodes) - 1

    links: dict = {}
    for p, q in segs:
        a, b = node(p), node(q)
        if a == b:
            continue
        links.setdefault(a, set()).symmetric_difference_update({b})
        links.setdefault(b, set()).symmetric_difference_update({a})
    a, b = node(segs[0][0]), node(segs[0][1])
    path, prev, cur = [a], a, b
    while cur != a:
        path.append(cur)
        nxt = [x for x in links.get(cur, ()) if x != prev]
        if len(nxt) != 1:
            return None
        prev, cur = cur, nxt[0]
        if len(path) > len(nodes):
            return None
    return [nodes[i] for i in path]


def _area(f: list) -> float:
    return 0.5 * sum(f[i][0] * f[(i + 1) % len(f)][1] - f[(i + 1) % len(f)][0] * f[i][1] for i in range(len(f)))


def solid(fs: list, z: float, floor: float):
    import numpy as np

    keys, verts, tris = {}, [], []

    def vid(p) -> int:
        k = (round(p[0], 2), round(p[1], 2))
        if k not in keys:
            keys[k] = len(verts)
            verts.append((p[0], p[1], z + p[2]))
        return keys[k]

    for _, f in fs:
        if _area(f) < 1e-3:
            continue
        ids = [vid(p) for p in f]
        for t in mf.triangulate([np.array([[p[0], p[1]] for p in f])]):
            tris.append((ids[t[0]], ids[t[1]], ids[t[2]]))
    n = len(verts)
    edges = {(t[i], t[(i + 1) % 3]) for t in tris for i in range(3)}
    low = [(x, y, floor) for x, y, _ in verts]
    all_t = tris + [(t[0] + n, t[2] + n, t[1] + n) for t in tris]
    for a, b in edges:
        if (b, a) not in edges:
            all_t += [(a, a + n, b + n), (a, b + n, b)]
    m = closed.solid(np.array(verts + low, np.float64), all_t)
    return mf.Manifold() if m is None else m
