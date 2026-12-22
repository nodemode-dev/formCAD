import math
from collections import OrderedDict

import pyclipper

RANK = {"structure": 5, "substrate": 4, "insulation": 3, "membrane": 2, "finish": 1}
FUNCTIONS = tuple(RANK)
ARC_STEP = math.radians(6.0)
Q = 1000.0
KEEP = 60000
_CACHE: "OrderedDict[tuple, dict]" = OrderedDict()


def axis(e: dict) -> list:
    a, b = e["start"], e["end"]
    ax, ay, bx, by = float(a[0]), float(a[1]), float(b[0]), float(b[1])
    bulge = float(e.get("bulge") or 0.0)
    if abs(bulge) < 1e-9:
        return [(ax, ay), (bx, by)]
    theta = 4.0 * math.atan(bulge)
    chord = math.hypot(bx - ax, by - ay)
    r = chord / (2.0 * math.sin(abs(theta) / 2.0))
    nx, ny = -(by - ay) / chord, (bx - ax) / chord
    d = math.sqrt(max(r * r - (chord / 2.0) ** 2, 0.0))
    s = d if (theta > 0) == (abs(theta) < math.pi) else -d
    cx, cy = (ax + bx) / 2.0 + nx * s, (ay + by) / 2.0 + ny * s
    a0 = math.atan2(ay - cy, ax - cx)
    n = max(2, int(abs(theta) / ARC_STEP) + 1)
    return [(cx + r * math.cos(a0 + theta * k / n), cy + r * math.sin(a0 + theta * k / n)) for k in range(n + 1)]


def length(e: dict) -> float:
    p = axis(e)
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def at(e: dict, s: float) -> tuple:
    p = axis(e)
    left = s
    for i, (a, b) in enumerate(zip(p, p[1:])):
        L = math.dist(a, b)
        if left <= L or i == len(p) - 2:
            d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            return (a[0] + d[0] * left, a[1] + d[1] * left), d, (-d[1], d[0])
        left -= L
    raise ValueError("The wall has no length.")


def frame_at(e: dict, s: float, width: float) -> tuple:
    if abs(float(e.get("bulge") or 0.0)) < 1e-9:
        c, d, n = at(e, s)
        return c, d, n, 0.0
    a, _, _ = at(e, s - width / 2.0)
    b, _, _ = at(e, s + width / 2.0)
    m, _, _ = at(e, s)
    L = math.dist(a, b) or 1.0
    d = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
    n = (-d[1], d[0])
    c = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    sag = (m[0] - c[0]) * n[0] + (m[1] - c[1]) * n[1]
    return (c[0] + n[0] * sag / 2.0, c[1] + n[1] * sag / 2.0), d, n, abs(sag)


def nearest(e: dict, q) -> tuple:
    p = axis(e)
    best, run = None, 0.0
    for a, b in zip(p, p[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        u = max(0.0, min(1.0, ((q[0] - a[0]) * dx + (q[1] - a[1]) * dy) / L2))
        d = math.hypot(a[0] + u * dx - q[0], a[1] + u * dy - q[1])
        L = math.sqrt(L2)
        if best is None or d < best[0]:
            side = dx * (q[1] - a[1]) - dy * (q[0] - a[0])
            best = (d, run + u * L, 1.0 if side >= 0 else -1.0)
        run += L
    return best


def function_of(layers: list, l: dict) -> str:
    f = l.get("function")
    if f in RANK:
        return f
    if l.get("core") or not any(x.get("core") or x.get("function") in RANK for x in layers):
        return "structure"
    return "finish"


def strata(e: dict) -> list:
    t = float(e["thickness"])
    layers = e.get("layers") or []
    if not layers:
        return [(-t / 2.0, t / 2.0, RANK["structure"])]
    out, at_ = [], -t / 2.0
    for l in layers:
        out.append((at_, at_ + float(l["thickness"]), RANK[function_of(layers, l)]))
        at_ += float(l["thickness"])
    return out


def _meet(p, d, q, e):
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 0.02:
        return None
    s = ((q[0] - p[0]) * e[1] - (q[1] - p[1]) * e[0]) / den
    return p[0] + d[0] * s, p[1] + d[1] * s


def _unit(a, b) -> tuple:
    L = math.dist(a, b) or 1.0
    return (b[0] - a[0]) / L, (b[1] - a[1]) / L


class _Wall:
    __slots__ = ("id", "e", "pts", "t", "sig", "box", "rank")

    def __init__(self, e: dict):
        self.id, self.e = e["id"], e
        self.pts = axis(e)
        self.t = float(e["thickness"])
        layers = tuple((float(l["thickness"]), function_of(e["layers"], l)) for l in e.get("layers") or [])
        self.rank = (int(e.get("priority", 50)), self.t)
        self.sig = (self.id, tuple(self.pts[0]), tuple(self.pts[-1]), float(e.get("bulge") or 0.0), self.t, layers, self.rank[0], bool(e.get("unjoined")))
        xs, ys = [p[0] for p in self.pts], [p[1] for p in self.pts]
        m = self.t * 0.52
        self.box = (min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m)

    def end(self, k: int) -> tuple:
        if k == 0:
            return self.pts[0], _unit(self.pts[0], self.pts[1])
        return self.pts[-1], _unit(self.pts[-1], self.pts[-2])


def _side(w: _Wall, o: float) -> list:
    p = w.pts
    n = len(p)
    out = []
    for i in range(n):
        d = _unit(p[max(i - 1, 0)], p[min(i + 1, n - 1)])
        k = 1.0
        if 0 < i < n - 1:
            u = _unit(p[i - 1], p[i])
            k = 1.0 / max(0.5, u[0] * d[0] + u[1] * d[1])
        out.append((p[i][0] - d[1] * o * k, p[i][1] + d[0] * o * k))
    return out


def _cap(w: _Wall, k: int, near: list):
    c, d = w.end(k)
    if w.e.get("unjoined"):
        return None
    ends = []
    for o in near:
        if o.e.get("unjoined"):
            continue
        reach = max(o.t, w.t) * 0.51
        for j in (0, 1):
            p, q = o.end(j)
            if math.dist(p, c) < reach:
                ends.append((o, j, p, q))
    if not ends:
        return None
    mine = math.atan2(d[1], d[0])
    around = sorted(ends, key=lambda x: (math.atan2(x[3][1], x[3][0]) - mine) % (2.0 * math.pi))
    node = c
    if len(ends) == 1:
        hit = _meet(c, d, ends[0][2], ends[0][3])
        if hit is not None and math.dist(hit, c) < 2.0 * max(w.t, ends[0][0].t):
            node = hit
    else:
        node = (sum(x[2][0] for x in ends + [(w, k, c, d)]) / (len(ends) + 1), sum(x[2][1] for x in ends + [(w, k, c, d)]) / (len(ends) + 1))
    n = (-d[1], d[0])
    half = w.t / 2.0

    def corner(o, sign):
        q, f = o[2], o[3]
        m = (-f[1], f[0])
        a = (c[0] + n[0] * half * sign, c[1] + n[1] * half * sign)
        b = (q[0] - m[0] * o[0].t / 2.0 * sign, q[1] - m[1] * o[0].t / 2.0 * sign)
        hit = _meet(a, d, b, f)
        if hit is None or math.dist(hit, node) > 3.0 * max(w.t, o[0].t):
            s = (node[0] - a[0]) * d[0] + (node[1] - a[1]) * d[1]
            return a[0] + d[0] * s, a[1] + d[1] * s
        return hit

    left, right = corner(around[0], 1.0), corner(around[-1], -1.0)
    kink = None
    if len(ends) > 1:
        off = (node[0] - c[0]) * n[0] + (node[1] - c[1]) * n[1]
        if -half < off < half:
            kink = (off, node)
    stops = [(-half, right)] + ([kink] if kink else []) + [(half, left)]
    if k == 1:
        stops = [(-o, p) for o, p in reversed(stops)]

    def cap(o: float) -> tuple:
        for (o0, p0), (o1, p1) in zip(stops, stops[1:]):
            if o <= o1 + 1e-9:
                u = (o - o0) / ((o1 - o0) or 1.0)
                return p0[0] + (p1[0] - p0[0]) * u, p0[1] + (p1[1] - p0[1]) * u
        return stops[-1][1]

    return cap, [o for o, _ in stops[1:-1]]


def _touch(c, d, w: _Wall, near: list):
    best = None
    for o in near:
        if o.e.get("unjoined"):
            continue
        run, total = 0.0, sum(math.dist(a, b) for a, b in zip(o.pts, o.pts[1:]))
        for a, b in zip(o.pts, o.pts[1:]):
            L = math.dist(a, b)
            u = _unit(a, b)
            s = (c[0] - a[0]) * u[0] + (c[1] - a[1]) * u[1]
            if -1.0 <= s <= L + 1.0:
                gap = abs((c[0] - a[0]) * -u[1] + (c[1] - a[1]) * u[0])
                edge = min(run + s, total - run - s)
                if gap < max(o.t * 0.51, w.t * 0.51) and edge > 0.51 * max(w.t, o.t) - 1.0 and abs(d[0] * u[1] - d[1] * u[0]) > 0.17:
                    if best is None or gap < best[0]:
                        side = 1.0 if (d[0] * -u[1] + d[1] * u[0]) > 0 else -1.0
                        best = (gap, o, a, u, side)
            run += L
    return best


def _stop(rank: int, o: _Wall, side: float) -> float:
    rows = strata(o.e)
    if side > 0:
        rows = [(-hi, -lo, r) for lo, hi, r in reversed(rows)]
    for lo, _hi, r in rows:
        if r >= rank:
            return -lo if side > 0 else lo
    return 0.0


def _ring(lo_pts: list, hi_pts: list) -> list:
    ring = lo_pts + hi_pts[::-1]
    a = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[(i + 1) % len(ring)][0] * ring[i][1] for i in range(len(ring)))
    return ring if a > 0 else ring[::-1]


def _bands(w: _Wall, near: list) -> list:
    caps, stems = [None, None], [None, None]
    for k in (0, 1):
        caps[k] = _cap(w, k, near)
        if caps[k] is None and not w.e.get("unjoined"):
            c, d = w.end(k)
            stems[k] = _touch(c, d, w, near)
    out = []
    for lo, hi, rank in strata(w.e):
        sides = []
        for o in (lo, hi):
            line = _side(w, o)
            for k, i, j in ((0, 0, 1), (1, -1, -2)):
                if caps[k] is not None:
                    line[i] = caps[k][0](o)
                elif stems[k] is not None:
                    _, host, a, u, side = stems[k]
                    m = (-u[1], u[0])
                    s = _stop(rank, host, side)
                    hit = _meet(line[i], _unit(line[j], line[i]), (a[0] + m[0] * s, a[1] + m[1] * s), u)
                    if hit is not None:
                        line[i] = hit
            sides.append(line)
        for k, first in ((0, True), (1, False)):
            if caps[k] is not None:
                for o in caps[k][1]:
                    if lo < o < hi:
                        p = caps[k][0](o)
                        sides[0] = [p, *sides[0]] if first else [*sides[0], p]
        out.append((_ring(sides[0], sides[1]), rank))
    return out


def _path(ring: list) -> list:
    return [(int(round(p[0] * Q)), int(round(p[1] * Q))) for p in ring]


def _back(paths: list) -> list:
    return [[(x / Q, y / Q) for x, y in p] for p in paths if len(p) >= 3]


def _less(paths: list, cut: list) -> list:
    pc = pyclipper.Pyclipper()
    pc.AddPaths(paths, pyclipper.PT_SUBJECT, True)
    try:
        pc.AddPaths(cut, pyclipper.PT_CLIP, True)
    except pyclipper.ClipperException:
        return paths
    return pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)


def union(paths: list) -> list:
    pc = pyclipper.Pyclipper()
    pc.AddPaths(paths, pyclipper.PT_SUBJECT, True)
    return pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO)


def _crossing(a: _Wall, b: _Wall) -> bool:
    if a.e.get("unjoined") or b.e.get("unjoined"):
        return False
    lim = 0.51 * max(a.t, b.t)
    ta, tb = sum(math.dist(p, q) for p, q in zip(a.pts, a.pts[1:])), sum(math.dist(p, q) for p, q in zip(b.pts, b.pts[1:]))
    ra = 0.0
    for p, q in zip(a.pts, a.pts[1:]):
        la, u = math.dist(p, q), _unit(p, q)
        rb = 0.0
        for r, s in zip(b.pts, b.pts[1:]):
            lb, v = math.dist(r, s), _unit(r, s)
            hit = _meet(p, u, r, v)
            if hit is not None:
                i, j = (hit[0] - p[0]) * u[0] + (hit[1] - p[1]) * u[1], (hit[0] - r[0]) * v[0] + (hit[1] - r[1]) * v[1]
                if -1e-6 <= i <= la + 1e-6 and -1e-6 <= j <= lb + 1e-6 and lim < ra + i < ta - lim and lim < rb + j < tb - lim:
                    return True
            rb += lb
        ra += la
    return False


def _shape(w: _Wall, near: list) -> dict:
    rows = _bands(w, near)
    layers = [[ring] for ring, _ in rows]
    cut = False
    for o in near:
        for k in (0, 1):
            if _cap(o, k, [x for x in near if x is not o] + [w]) is not None:
                continue
            c, d = o.end(k)
            hit = _touch(c, d, o, [w])
            if hit is None:
                continue
            stem = _bands(o, [w])
            for i, (_, rank) in enumerate(rows):
                strips = [_path(r) for r, sr in stem if sr > rank]
                if strips:
                    layers[i] = _back(_less([_path(r) for r in layers[i]], strips))
                    cut = True
        if _crossing(w, o):
            theirs = _bands(o, [])
            wins = (w.rank, w.id) > (o.rank, o.id)
            for i, (_, rank) in enumerate(rows):
                strips = [_path(r) for r, sr in theirs if sr > rank or (sr == rank and not wins)]
                if strips:
                    layers[i] = _back(_less([_path(r) for r in layers[i]], strips))
                    cut = True
    if len(rows) == 1:
        return {"rings": layers[0], "layers": layers}
    uneven = cut or any(_cap(w, k, near) is None and w.end(k) and _touch(*w.end(k), w, near) is not None for k in (0, 1))
    if uneven:
        return {"rings": _back(union([_path(r) for l in layers for r in l])), "layers": layers}
    whole = dict(w.e, layers=[])
    return {"rings": [_bands(_Wall(whole), near)[0][0]], "layers": layers}


def network(walls: list) -> dict:
    out = {}
    floors: dict = {}
    for e in walls:
        floors.setdefault(e["storey"], []).append(_Wall(e))
    for group in floors.values():
        size = 4000.0
        grid: dict = {}
        cells = []
        for i, w in enumerate(group):
            x0, y0, x1, y1 = (int(math.floor(v / size)) for v in w.box)
            if (x1 - x0 + 1) * (y1 - y0 + 1) > 4000:
                mine = [("far",)]
            else:
                mine = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
            cells.append(mine)
            for c in mine:
                grid.setdefault(c, []).append(i)
        far = grid.get(("far",), [])
        for i, w in enumerate(group):
            seen = set(far) if cells[i] != [("far",)] else set(range(len(group)))
            for c in cells[i]:
                seen.update(grid[c])
            seen.discard(i)
            b = w.box
            near = [group[j] for j in sorted(seen) if group[j].box[0] <= b[2] and group[j].box[2] >= b[0] and group[j].box[1] <= b[3] and group[j].box[3] >= b[1]]
            key = (w.sig, tuple(n.sig for n in near))
            hit = _CACHE.get(key)
            if hit is None:
                hit = _shape(w, near)
                hit["key"] = hash(key)
                _CACHE[key] = hit
                if len(_CACHE) > KEEP:
                    _CACHE.popitem(last=False)
            out[w.id] = hit
    return out
