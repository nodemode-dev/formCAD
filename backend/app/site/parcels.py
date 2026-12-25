import math

import numpy as np
import pyclipper

from app.site import plan as P
from app.site.tin import SiteError

Q = 1000.0


def area(ring) -> float:
    a = np.asarray(ring, float)
    a = a - a[0]
    return 0.5 * float(np.dot(a[:, 0], np.roll(a[:, 1], -1)) - np.dot(a[:, 1], np.roll(a[:, 0], -1)))


def _clean(ring, tol: float = 1.0) -> list:
    out = []
    for p in ring:
        p = (float(p[0]), float(p[1]))
        if not out or math.dist(p, out[-1]) > tol:
            out.append(p)
    while len(out) > 1 and math.dist(out[0], out[-1]) <= tol:
        out.pop()
    return out


def _ints(ring) -> list:
    return [(int(round(x * Q)), int(round(y * Q))) for x, y in ring]


def _back(paths) -> list:
    return [[(x / Q, y / Q) for x, y in p] for p in paths]


def make(St: dict, ring, name: str = "", front: list | None = None, kind: str = "lot") -> dict:
    from app.site.store import new_id

    r = _clean(ring)
    if len(r) < 3 or abs(area(r)) < 1e4:
        raise SiteError("A parcel outline has three corners or more and encloses an area.")
    if area(r) < 0:
        r = r[::-1]
    pid = new_id(St, "L")
    n = 1 + max([int(p["number"]) for p in (St.get("parcels") or {}).values()] or [0])
    rec = {"id": pid, "number": n, "name": (name or "Lot %d" % n)[:60], "kind": kind, "ring": [[round(x, 3), round(y, 3)] for x, y in r], "front": front or []}
    St.setdefault("parcels", {})[pid] = rec
    return rec


def network(lines: list) -> list:
    segs = []
    for l in lines:
        for a, b in zip(l, l[1:]):
            if math.dist(a[:2], b[:2]) > 1.0:
                segs.append((float(a[0]), float(a[1]), float(b[0]), float(b[1])))
    if not segs:
        return []
    S = np.asarray(segs)
    if len(S) > 20000:
        raise SiteError("That is more than 20,000 line pieces; pick fewer lines.")
    lo, hi = np.minimum(S[:, :2], S[:, 2:]), np.maximum(S[:, :2], S[:, 2:])
    cuts = [[0.0, 1.0] for _ in S]
    for i in range(len(S)):
        near = i + 1 + np.nonzero((lo[i + 1:] <= hi[i] + 1.0).all(axis=1) & (hi[i + 1:] >= lo[i] - 1.0).all(axis=1))[0]
        if not len(near):
            continue
        p, r = S[i, :2], S[i, 2:] - S[i, :2]
        q, s = S[near, :2], S[near, 2:] - S[near, :2]
        d = r[0] * s[:, 1] - r[1] * s[:, 0]
        w = q - p
        Li, Lj = np.hypot(*r), np.hypot(s[:, 0], s[:, 1])
        ok = np.abs(d) > 1e-9 * Li * Lj
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[:, 0] * s[:, 1] - w[:, 1] * s[:, 0]) / d
            u = (w[:, 0] * r[1] - w[:, 1] * r[0]) / d
        for k in np.nonzero(ok)[0]:
            if -1.0 / Li <= t[k] <= 1 + 1.0 / Li and -1.0 / Lj[k] <= u[k] <= 1 + 1.0 / Lj[k]:
                cuts[i].append(min(max(float(t[k]), 0.0), 1.0))
                cuts[int(near[k])].append(min(max(float(u[k]), 0.0), 1.0))
        for k in np.nonzero(~ok)[0]:
            j = int(near[k])
            for e in (S[j, :2], S[j, 2:]):
                v = e - p
                if abs(v[0] * r[1] - v[1] * r[0]) / Li <= 1.0 and 0 < v @ r < Li * Li:
                    cuts[i].append(float(v @ r) / Li ** 2)
            for e in (S[i, :2], S[i, 2:]):
                v = e - S[j, :2]
                rj = S[j, 2:] - S[j, :2]
                if abs(v[0] * rj[1] - v[1] * rj[0]) / Lj[k] <= 1.0 and 0 < v @ rj < Lj[k] ** 2:
                    cuts[j].append(float(v @ rj) / Lj[k] ** 2)
    pts, index = [], {}

    def node(x, y):
        c = (round(x / 2.0), round(y / 2.0))
        for dx in (0, -1, 1):
            for dy in (0, -1, 1):
                n = index.get((c[0] + dx, c[1] + dy))
                if n is not None and math.dist(pts[n], (x, y)) <= 2.0:
                    return n
        index[c] = len(pts)
        pts.append((x, y))
        return len(pts) - 1

    out = {}
    for s, c in zip(segs, cuts):
        ns = [node(s[0] + (s[2] - s[0]) * t, s[1] + (s[3] - s[1]) * t) for t in sorted(set(c))]
        for a, b in zip(ns, ns[1:]):
            if a != b:
                out.setdefault(a, set()).add(b)
                out.setdefault(b, set()).add(a)
    dead = [n for n, k in out.items() if len(k) == 1]
    while dead:
        n = dead.pop()
        for m in out.pop(n, ()):
            out[m].discard(n)
            if len(out[m]) == 1:
                dead.append(m)
    order = {n: sorted(k, key=lambda m: math.atan2(pts[m][1] - pts[n][1], pts[m][0] - pts[n][0])) for n, k in out.items() if k}
    seen, faces = set(), []
    for a in order:
        for b in order[a]:
            if (a, b) in seen:
                continue
            loop, u, v = [], a, b
            while (u, v) not in seen:
                seen.add((u, v))
                loop.append(u)
                k = order[v]
                w = k[(k.index(u) - 1) % len(k)]
                u, v = v, w
            r = [pts[n] for n in loop]
            if len(r) >= 3 and area(r) > 1e4:
                faces.append(r)
    return faces


def from_lines(St: dict, raw: dict) -> dict:
    lines = [[[float(p[0]), float(p[1])] for p in l] for l in raw.get("lines") or []]
    roads = {}
    for a in raw.get("alignments") or []:
        aid, w = (a.get("id"), float(a.get("width") or 0.0)) if isinstance(a, dict) else (a, float(raw.get("road_width") or 15000.0))
        al = St["alignments"].get(str(aid))
        if al is None:
            raise KeyError("No alignment %s." % aid)
        if w <= 0:
            raise SiteError("Give the road reserve a width above zero.")
        s = _chords(al)
        roads[str(aid)] = [P.offset_points(al, s, o * w / 2.0) for o in (1, -1)]
        lines += [r.tolist() for r in roads[str(aid)]]
        for i in (0, -1):
            lines.append([roads[str(aid)][0][i].tolist(), roads[str(aid)][1][i].tolist()])
    for p in raw.get("parcels") or []:
        r = (St.get("parcels") or {}).get(str(p))
        if r is None:
            raise KeyError("No parcel %s." % p)
        lines.append(r["ring"] + [r["ring"][0]])
    faces = network(lines)
    if not faces:
        raise SiteError("Those lines do not close around any area.")
    made = []
    for r in (_straight(f) for f in faces):
        c = _inner(r)
        road = None
        for aid in roads:
            s, o = P.project(St["alignments"][aid], np.asarray([c]))
            w = float(np.hypot(*(roads[aid][0][0] - roads[aid][1][0])))
            if not np.isnan(o[0]) and abs(o[0]) < w / 2.0:
                road = aid
        front = []
        if not road:
            for aid, sides in roads.items():
                front += _shared(r, [x.tolist() for x in sides])
        made.append(make(St, r, "Road %s" % road if road else "", front, "road" if road else "lot"))
    for p in raw.get("parcels") or []:
        St["parcels"].pop(str(p), None)
    return {"made": [m["id"] for m in made], "parcels": [describe(m) for m in made]}


def _chords(al: dict) -> np.ndarray:
    out, s = [al["station"]], al["station"]
    for e in al["elements"]:
        if e["type"] == "line":
            n = 1
        else:
            R = e["radius"] if e["type"] == "arc" else min(r for r in (e["r_start"], e["r_end"]) if r)
            n = max(4, int(math.ceil(e["length"] / math.sqrt(40.0 * R))))
        out += (s + e["length"] * np.arange(1, n + 1) / n).tolist()
        s += e["length"]
    return np.asarray(out)


def _inner(ring) -> tuple:
    import manifold3d as mf

    r = np.asarray(ring, float)
    t = np.asarray(mf.triangulate([r - r[0]]))
    a = r[t]
    ar = np.abs((a[:, 1, 0] - a[:, 0, 0]) * (a[:, 2, 1] - a[:, 0, 1]) - (a[:, 1, 1] - a[:, 0, 1]) * (a[:, 2, 0] - a[:, 0, 0]))
    return tuple(a[int(ar.argmax())].mean(axis=0))


def _on(p, line, tol: float = 5.0) -> bool:
    a = np.asarray(line, float)
    d = np.diff(a, axis=0)
    w = np.asarray(p, float) - a[:-1]
    t = np.clip((w * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-9), 0, 1)
    return bool((np.hypot(*(w - d * t[:, None]).T) <= tol).any())


def _shared(ring, lines) -> list:
    out = []
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        m = ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)
        if any(_on(p, l) and _on(q, l) and _on(m, l) for l in lines):
            out.append([[p[0], p[1]], [q[0], q[1]]])
    return out


def _front_chain(rec: dict) -> list:
    r = [tuple(p) for p in rec["ring"]]
    on = [any(_on(p, f) and _on(r[(i + 1) % len(r)], f) and _on(((p[0] + r[(i + 1) % len(r)][0]) / 2, (p[1] + r[(i + 1) % len(r)][1]) / 2), f) for f in rec["front"]) for i, p in enumerate(r)]
    if not any(on):
        return []
    n = len(r)

    def sharp(i):
        a, b, c = r[i - 1], r[i], r[(i + 1) % n]
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        return abs(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])) > math.radians(40.0)

    best = []
    for s in range(n):
        if on[s] and (not on[s - 1] or sharp(s)):
            c = [r[s]]
            i = s
            while on[i % n] and i - s < n and (i == s or not sharp(i % n)):
                c.append(r[(i + 1) % n])
                i += 1
            if sum(math.dist(a, b) for a, b in zip(c, c[1:])) > sum(math.dist(a, b) for a, b in zip(best, best[1:])):
                best = c
    return best


def set_front(St: dict, pid: str, at) -> dict:
    rec = _get(St, pid)
    r = rec["ring"]
    d = []
    for i, p in enumerate(r):
        q = r[(i + 1) % len(r)]
        L2 = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2
        t = min(max(((at[0] - p[0]) * (q[0] - p[0]) + (at[1] - p[1]) * (q[1] - p[1])) / max(L2, 1e-9), 0), 1)
        d.append(math.dist(at[:2], (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))))
    i = int(np.argmin(d))
    rec["front"] = [[r[i], r[(i + 1) % len(r)]]]
    return describe(rec)


def _road_side(St: dict, ring: list) -> tuple:
    a = np.asarray(ring, float)
    b = np.roll(a, -1, axis=0)
    size = np.hypot(*(b - a).T)
    t = np.linspace(0.05, 0.95, 7)
    far = np.full(len(a), np.inf)
    for al in St["alignments"].values():
        p = (a[:, None] + (b - a)[:, None] * t[None, :, None]).reshape(-1, 2)
        off = np.abs(P.project(al, p)[1]).reshape(len(a), -1)
        far = np.minimum(far, np.where(np.isnan(off), np.inf, off).mean(axis=1))
    i = int(np.argmin(far)) if np.isfinite(far).any() else int(np.argmax(size))
    return tuple((a[i] + b[i]) / 2.0)


def _get(St: dict, pid: str) -> dict:
    p = (St.get("parcels") or {}).get(pid)
    if p is None:
        raise KeyError("No parcel %s." % pid)
    return p


def _keep(ring, p, d, near) -> tuple:
    n = (-d[1], d[0])
    B = 4.0 * max(max(abs(x - p[0]), abs(y - p[1])) for x, y in ring) + 1e4
    box = [(p[0] - d[0] * B, p[1] - d[1] * B), (p[0] + d[0] * B, p[1] + d[1] * B), (p[0] + d[0] * B + n[0] * B, p[1] + d[1] * B + n[1] * B), (p[0] - d[0] * B + n[0] * B, p[1] - d[1] * B + n[1] * B)]
    pc = pyclipper.Pyclipper()
    pc.AddPath(_ints(ring), pyclipper.PT_SUBJECT, True)
    pc.AddPath(_ints(box), pyclipper.PT_CLIP, True)
    got = _back(pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))
    if not got:
        return [], 0.0
    if len(got) > 1:
        q = _ints([near])[0]
        got.sort(key=lambda r: (pyclipper.PointInPolygon(q, _ints(r)) == 0, min(math.dist(near, v) for v in r)))
    return got[0], abs(area(got[0]))


def _minus(ring, piece) -> list:
    pc = pyclipper.Pyclipper()
    pc.AddPath(_ints(ring), pyclipper.PT_SUBJECT, True)
    pc.AddPath(_ints(piece), pyclipper.PT_CLIP, True)
    got = _back(pc.Execute(pyclipper.CT_DIFFERENCE, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))
    got = [_clean(r) for r in got if len(_clean(r)) >= 3]
    return max(got, key=lambda r: abs(area(r))) if got else []


def subdivide(St: dict, pid: str, raw: dict) -> dict:
    rec = _get(St, pid)
    amin, fmin = float(raw.get("area_m2") or 0.0) * 1e6, float(raw.get("frontage_m") or 0.0) * 1000.0
    count = int(raw.get("count") or 0)
    if amin <= 0 and fmin <= 0 and count < 2:
        raise SiteError("Give a least area, a least frontage, or a number of lots.")
    if len(_front_chain(rec)) < 2:
        set_front(St, pid, _road_side(St, rec["ring"]))
    chain = _front_chain(rec)
    if len(chain) < 2:
        raise SiteError("Pick the side of the parcel that faces the road first.")
    if raw.get("reverse"):
        chain = chain[::-1]
    c = np.asarray(chain, float)
    d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(c, axis=0).T))]
    F = float(d[-1])
    whole = [tuple(p) for p in rec["ring"]]
    total = abs(area(whole))
    sq = raw.get("bearing")
    ctr = _inner(whole)

    def at(s):
        s = min(max(s, 0.0), F)
        k = min(int(np.searchsorted(d, s, side="right")) - 1, len(d) - 2)
        u = (c[k + 1] - c[k]) / max(float(np.hypot(*(c[k + 1] - c[k]))), 1e-9)
        p = c[k] + u * (s - d[k])
        if sq not in (None, ""):
            b = math.radians(90.0 - float(sq))
            n = np.array([math.cos(b), math.sin(b)])
        else:
            n = np.array([-u[1], u[0]])
        side = np.array([-u[1], u[0]])
        if area(whole) * (1 if not raw.get("reverse") else -1) < 0:
            side = -side
        if n @ side < 0:
            n = -n
        return p, n, u

    def cut(ring, s, s0):
        p, n, u = at(s)
        q, _, _ = at((s + s0) / 2.0)
        k = 1.0 if n[1] * u[0] - n[0] * u[1] > 0 else -1.0
        return _keep(ring, p, (n[0] * k, n[1] * k), q)

    def run(goal, least):
        ring, s0, lots = whole, 0.0, []
        while True:
            rest = abs(area(ring)) if ring else 0.0
            if F - s0 < max(least, 1.0) or rest < goal * (1 - 1e-6) or len(lots) >= 500:
                break
            lo, hi = s0 + max(least, 1.0), F
            if lo > F + 1e-6:
                break
            a, v = cut(ring, lo, s0)
            if v < goal:
                _, vh = cut(ring, hi, s0)
                if vh < goal * (1 - 1e-6):
                    break
                a0, a1 = lo, hi
                for _ in range(60):
                    m = (a0 + a1) / 2.0
                    if cut(ring, m, s0)[1] < goal:
                        a0 = m
                    else:
                        a1 = m
                lo = a1
                a, v = cut(ring, lo, s0)
            if not a:
                break
            lots.append((a, lo - s0))
            nxt = _minus(ring, a)
            s0 = lo
            ring = nxt
            if not ring:
                break
        return lots, ring, F - s0

    if count >= 2:
        lots, ring, left = run(total / count * (1 - 1e-9), 0.0)
        lots = lots[:count - 1] if len(lots) >= count else lots
        ring = whole
        for a, _ in lots:
            ring = _minus(ring, a)
        lots.append((ring, F - sum(w for _, w in lots)))
        ring = None
    else:
        lots, ring, left = run(amin, fmin)
        if not lots:
            raise SiteError("The parcel holds no lot of that size: it has %.0f m² and %.1f m of frontage." % (total / 1e6, F / 1000.0))
        how = str(raw.get("rest") or "last")
        if ring and abs(area(ring)) > 1e4 and how == "spread" and len(lots) >= 1:
            n = len(lots)

            def share(goal):
                got = run(goal, fmin)[0][:n - 1]
                r = whole
                for a, _ in got:
                    r = _minus(r, a)
                w = F - sum(x for _, x in got)
                return got + [(r, w)], len(got) == n - 1 and bool(r) and abs(area(r)) >= goal and w >= fmin - 1.0

            g0, g1 = amin, total / n * (1 + 1e-9)
            for _ in range(24):
                m = (g0 + g1) / 2.0
                g0, g1 = (m, g1) if share(m)[1] else (g0, m)
            got, ok = share(g0)
            if ok:
                lots, ring = got, None
        if ring and abs(area(ring)) > 1e4 and how == "last":
            a, w = lots.pop()
            pc = pyclipper.Pyclipper()
            pc.AddPaths([_ints(a), _ints(ring)], pyclipper.PT_SUBJECT, True)
            got = _back(pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))
            lots.append((max(got, key=lambda r: abs(area(r))), w + left))
            ring = None
    made = []
    del St["parcels"][pid]
    line = [list(p) for p in chain]
    for a, _ in lots:
        made.append(make(St, _straight(a), "", [line]))
    if ring and abs(area(ring)) > 1e4:
        made.append(make(St, _straight(ring), "Remainder", [line], "rest"))
    return {"made": [m["id"] for m in made], "parcels": [describe(m) for m in made], "area_m2": round(total / 1e6, 2)}


def _straight(ring, tol: float = 0.5) -> list:
    r = _clean(ring)
    out = []
    for i, p in enumerate(r):
        a, b = r[i - 1], r[(i + 1) % len(r)]
        L = math.dist(a, b)
        if L > 0 and abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / L <= tol and (p[0] - a[0]) * (b[0] - p[0]) + (p[1] - a[1]) * (b[1] - p[1]) > 0:
            continue
        out.append(p)
    return out if len(out) >= 3 else r


def split(St: dict, pid: str, raw: dict) -> dict:
    rec = _get(St, pid)
    ring = [tuple(p) for p in rec["ring"]]
    total = abs(area(ring))
    if raw.get("line"):
        (x0, y0), (x1, y1) = raw["line"][0][:2], raw["line"][1][:2]
        L = math.dist((x0, y0), (x1, y1))
        if L < 1.0:
            raise SiteError("Pick two different points for the dividing line.")
        d, p = ((x1 - x0) / L, (y1 - y0) / L), (x0, y0)
    else:
        goal = float(raw.get("area_m2") or 0.0) * 1e6
        if not 0 < goal < total:
            raise SiteError("The part to split off is smaller than the parcel of %.1f m²." % (total / 1e6))
        b = math.radians(90.0 - float(raw.get("bearing") or 0.0))
        d = (math.cos(b), math.sin(b))
        n = (-d[1], d[0])
        t = [x * n[0] + y * n[1] for x, y in ring]
        lo, hi = min(t), max(t)
        for _ in range(80):
            m = (lo + hi) / 2.0
            v = sum(abs(area(r)) for r in _halves(ring, (n[0] * m, n[1] * m), d))
            lo, hi = (lo, m) if v < goal else (m, hi)
        p = (n[0] * lo, n[1] * lo)
    a = _halves(ring, p, d)
    b = _halves(ring, p, (-d[0], -d[1]))
    if not a or not b:
        raise SiteError("The dividing line misses the parcel.")
    del St["parcels"][pid]
    made = [make(St, _straight(r), "", rec["front"]) for r in a + b if abs(area(r)) > 1e4]
    return {"made": [m["id"] for m in made], "parcels": [describe(m) for m in made]}


def _halves(ring, p, d) -> list:
    n = (-d[1], d[0])
    B = 4.0 * max(max(abs(x - p[0]), abs(y - p[1])) for x, y in ring) + 1e4
    box = [(p[0] - d[0] * B, p[1] - d[1] * B), (p[0] + d[0] * B, p[1] + d[1] * B), (p[0] + d[0] * B + n[0] * B, p[1] + d[1] * B + n[1] * B), (p[0] - d[0] * B + n[0] * B, p[1] - d[1] * B + n[1] * B)]
    pc = pyclipper.Pyclipper()
    pc.AddPath(_ints(ring), pyclipper.PT_SUBJECT, True)
    pc.AddPath(_ints(box), pyclipper.PT_CLIP, True)
    return _back(pc.Execute(pyclipper.CT_INTERSECTION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO))


def courses(rec: dict, style: str = "quadrant") -> list:
    r = rec["ring"]
    n = len(r)
    turn = []
    for i in range(n):
        a, b, c = r[i - 1], r[i], r[(i + 1) % n]
        u, v = (b[0] - a[0], b[1] - a[1]), (c[0] - b[0], c[1] - b[1])
        turn.append(math.degrees(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])))
    start = max(range(n), key=lambda k: abs(turn[k]))
    pt = lambda k: r[(start + k) % n]

    def bend(i):
        best, m, sg = None, i + 3, turn[(start + i + 1) % n]
        while m <= n:
            t = [turn[(start + k) % n] for k in range(i + 1, m)]
            if any(x * sg <= 0 or abs(x) > 12.0 for x in t):
                break
            c = _circle(pt(i), pt((i + m) // 2), pt(m))
            if c is None or c[2] > 1e7 or any(abs(math.dist(pt(k), c[:2]) - c[2]) > 0.5 for k in range(i, m + 1)):
                break
            best = (m, c)
            m += 1
        return best

    out, i = [], 0
    while i < n:
        got = bend(i)
        a = pt(i)
        if got:
            m, c = got
            b, R = pt(m), c[2]
            ang = math.radians(abs(sum(turn[(start + k) % n] for k in range(i + 1, m)))) + math.asin(min(math.dist(a, pt(i + 1)) / 2 / R, 1.0)) + math.asin(min(math.dist(pt(m - 1), b) / 2 / R, 1.0))
            out.append({"type": "curve", "from": a, "to": b, "mid": pt((i + m) // 2), "radius_m": round(R / 1000.0, 3), "length_m": round(R * ang / 1000.0, 3), "chord_m": round(math.dist(a, b) / 1000.0, 3), "delta": round(math.degrees(ang), 4), "bearing": P.bearing_text(b[0] - a[0], b[1] - a[1], style),
                        "beside_chord_m2": math.copysign(R * R * (ang - math.sin(ang)) / 2e6, turn[(start + i + 1) % n])})
            i = m
            continue
        b = pt(i + 1)
        out.append({"type": "line", "from": a, "to": b, "length_m": round(math.dist(a, b) / 1000.0, 3), "bearing": P.bearing_text(b[0] - a[0], b[1] - a[1], style)})
        i += 1
    return out


def _circle(a, b, c):
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - a[0], c[1] - a[1]
    d = 2.0 * (ux * vy - uy * vx)
    if abs(d) < 1e-6 * math.hypot(ux, uy) * math.hypot(vx, vy):
        return None
    u2, v2 = ux * ux + uy * uy, vx * vx + vy * vy
    x, y = (vy * u2 - uy * v2) / d, (ux * v2 - vx * u2) / d
    return a[0] + x, a[1] + y, math.hypot(x, y)


def true_area(rec: dict, cs: list | None = None) -> float:
    """Square metres inside the lines and arcs of the parcel; the outline kept for drawing cuts every arc a little short."""
    cs = courses(rec) if cs is None else cs
    return abs(area([c["from"] for c in cs]) / 1e6 + sum(c.get("beside_chord_m2", 0.0) for c in cs))


def describe(rec: dict, style: str = "quadrant") -> dict:
    cs = courses(rec, style)
    ch = _front_chain(rec) if rec.get("front") else []
    a = true_area(rec, cs)
    return {"id": rec["id"], "number": rec["number"], "name": rec["name"], "kind": rec.get("kind", "lot"), "area_m2": round(a, 2), "area_ha": round(a / 1e4, 4), "perimeter_m": round(sum(c["length_m"] for c in cs), 3),
            "frontage_m": round(sum(math.dist(p, q) for p, q in zip(ch, ch[1:])) / 1000.0, 3), "courses": cs}


def table(St: dict, style: str = "quadrant") -> dict:
    rows = [describe(p, style) for p in sorted((St.get("parcels") or {}).values(), key=lambda p: p["number"])]
    lots = [r for r in rows if r["kind"] != "road"]
    return {"parcels": rows, "lots": len(lots), "lot_area_m2": round(sum(r["area_m2"] for r in lots), 2), "road_area_m2": round(sum(r["area_m2"] for r in rows if r["kind"] == "road"), 2)}
