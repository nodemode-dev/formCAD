import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import shapes

TINY = 1e-6


class Voids:
    def __init__(self, h: dict, host: dict):
        self.kind = host["kind"]
        self.rings: list = []
        self.edge: list = []
        self._cut: dict = {}
        mine = [o for o in h["elements"].values() if M.visible(h, o) and o["kind"] in (*M.HOSTED, "opening")]
        if self.kind == "slab":
            self.z1 = M.base_z(h, host)
            self.z0 = self.z1 - host["thickness"]
            self.edge = [tuple(p[:2]) for p in host["outline"]]
            mid = (self.z0 + self.z1) / 2.0
            for o in mine:
                if o["kind"] != "opening" or not o.get("outline"):
                    continue
                if o.get("host"):
                    hit = o["host"] == host["id"]
                else:
                    lo, hi = M.base_z(h, o) + 1.0, M.top_z(h, o, o["height"]) + 1.0
                    hit = lo < mid < hi
                if hit:
                    self.rings.append((o["id"], [tuple(p[:2]) for p in o["outline"]]))
        elif self.kind == "wall" and abs(host.get("bulge") or 0.0) < 1e-9:
            a, b = np.asarray(host["start"], float), np.asarray(host["end"], float)
            self.a = a
            self.t = (b - a) / (np.linalg.norm(b - a) or 1.0)
            self.n = np.array([-self.t[1], self.t[0]])
            self.half = host["thickness"] / 2.0
            self.base = M.base_z(h, host)
            for o in mine:
                if o.get("host") == host["id"]:
                    self.rings.append((o["id"], [(o["at"] + x, o["sill"] + z) for x, z in shapes.opening_ring(o)]))

    def flat(self, p) -> tuple | None:
        if self.kind == "slab":
            return (p[0], p[1]) if self.z0 - 1.0 <= p[2] <= self.z1 + 1.0 else None
        rel = np.asarray(p[:2], float) - self.a
        if abs(float(rel @ self.n)) > self.half + 1.0:
            return None
        return float(rel @ self.t), float(p[2]) - self.base

    def _zone(self, angle: float, along: float, across: float, outside: bool) -> list:
        key = (round(angle, 6), round(along, 3), round(across, 3), outside)
        if key not in self._cut:
            k = max(along, 0.01) / max(across - 0.02, 0.01)
            turn = -math.degrees(angle)
            src = [self.edge] if outside else [r for _, r in self.rings]
            cs = mf.CrossSection([shapes._ccw(r) for r in src], mf.FillRule.NonZero).rotate(turn).scale((1.0, k))
            cs = cs.offset(-max(along, 0.01) if outside else max(along, 0.01), mf.JoinType.Miter, 2.0).scale((1.0, 1.0 / k))
            self._cut[key] = [np.asarray(r, float) for r in cs.to_polygons()]
        return self._cut[key]

    def _spans(self, p, q, along: float, across: float, outside: bool = False) -> list:
        p, q = np.asarray(p, float), np.asarray(q, float)
        L = float(np.linalg.norm(q - p))
        if L < TINY:
            return []
        ang = math.atan2(q[1] - p[1], q[0] - p[0]) % math.pi
        c, s = math.cos(ang), math.sin(ang)
        x0, x1 = p[0] * c + p[1] * s, q[0] * c + q[1] * s
        y = -p[0] * s + p[1] * c
        hits = []
        for r in self._zone(ang, along, across, outside):
            for (ax, ay), (bx, by) in zip(r, np.roll(r, -1, axis=0)):
                if (ay <= y < by) or (by <= y < ay):
                    hits.append(ax + (y - ay) / (by - ay) * (bx - ax))
        hits.sort()
        out = []
        for lo, hi in zip(hits[::2], hits[1::2]):
            u, v = sorted(((lo - x0) / (x1 - x0), (hi - x0) / (x1 - x0)))
            if v > TINY and u < 1.0 - TINY:
                out.append((max(u, 0.0), min(v, 1.0)))
        return sorted(out)

    def runs(self, p, q, along: float, across: float) -> list:
        """The parts of a straight line that keep the cover to the edge of the slab and to its openings, as shares of its length."""
        keep = self._spans(p, q, along, across, True)
        for lo, hi in self._spans(p, q, along, across):
            keep = [w for u, v in keep for w in ((u, min(v, lo)), (max(u, hi), v)) if w[1] - w[0] > TINY]
        return keep

    def cut(self, bar: list, d: float, along: float, across: float) -> list:
        if not self.rings or len(bar) > 200:
            return [bar]
        pts = [np.asarray(p, float) for p in bar]
        pieces, cur, hurt = [], [pts[0]], False
        for a, b in zip(pts, pts[1:]):
            fa, fb = self.flat(a), self.flat(b)
            if fa is not None and fb is not None:
                for lo, hi in self._spans(fa, fb, along, across + d / 2.0):
                    hurt = True
                    if lo > TINY:
                        cur.append(a + (b - a) * lo)
                    pieces.append(cur)
                    cur = [a + (b - a) * hi] if hi < 1.0 - TINY else []
            if not cur or float(np.linalg.norm(b - cur[-1])) > TINY:
                cur.append(b)
        pieces.append(cur)
        if not hurt:
            return [bar]
        long = lambda w: sum(float(np.linalg.norm(q - p)) for p, q in zip(w, w[1:]))
        return [[[round(float(c), 3) for c in p] for p in w] for w in pieces if len(w) > 1 and long(w) >= 4.0 * d]


def cut_all(voids: list, bars: list, d: float, cov: dict) -> list:
    for v in voids:
        side = cov["ends"] if v.kind == "wall" else cov["sides"]
        bars = [w for b in bars for w in v.cut(b, d, cov["ends"], side)]
    return bars


def touching(v: Voids, bars: list, d: float, cov: dict) -> int:
    side = cov["ends"] if v.kind == "wall" else cov["sides"]
    return sum(1 for b in bars if v.cut(b, d, cov["ends"] - 0.5, side - 0.5) != [b])


def outside(v: Voids, bars: list, d: float, cov: dict) -> int:
    n = 0
    for b in bars:
        for p, q in zip(b, b[1:]):
            fp, fq = v.flat(p), v.flat(q)
            if fp is None or fq is None or math.dist(fp, fq) < TINY:
                continue
            got = v._spans(fp, fq, cov["ends"] - 0.5, cov["sides"] + d / 2.0 - 0.5, True)
            if len(got) != 1 or got[0][0] > TINY or got[0][1] < 1.0 - TINY:
                n += 1
                break
    return n


def recut(h: dict) -> dict:
    """Cuts every bar set of a slab or a wall again at the openings it has now."""
    from app.building import rebar as RB

    known: dict = {}
    sets, bars = [], 0
    for e in list(h["elements"].values()):
        host = h["elements"].get(e.get("host") or "")
        if e["kind"] != "rebar" or host is None or host["kind"] not in ("slab", "wall"):
            continue
        v = known.get(host["id"]) or known.setdefault(host["id"], Voids(h, host))
        cov = e.get("covers") or RB.covers(e.get("cover"))
        hurt = touching(v, e["bars"], e["diameter"], cov)
        if not hurt:
            continue
        left = cut_all([v], e["bars"], e["diameter"], cov)
        bars += hurt
        sets.append(e["id"])
        if left:
            e["bars"], e["bar_marks"] = left, []
        else:
            M.remove(h, [e["id"]])
    return {"sets": sets, "bars": bars}


def trim_slab(h: dict, slab: dict, o: dict, only: str = "") -> list:
    from app.building import rebar as RB

    v = Voids(h, slab)
    rings = [(i, r) for i, r in v.rings if not only or i == only]
    if not rings:
        return []
    R = RB.rules(h)
    cov = RB.covers(o.get("cover"), 30.0)
    d = float(o.get("bar_d", 12.0))
    spacing = float(o.get("spacing", 200.0))
    reach = R["anchorage"] * d
    pitch = max(50.0, 3.0 * d)
    taken = [(e["diameter"], [(p[0], p[1], q[0], q[1], p[2]) for b in e["bars"] for p, q in zip(b, b[1:]) if abs(p[2] - q[2]) < 1.0]) for e in h["elements"].values() if e["kind"] == "rebar" and e.get("host") == slab["id"]]
    made = []
    for layer in o.get("layers") or ("bottom",):
        sg = 1.0 if layer == "bottom" else -1.0
        z0 = v.z0 + cov["bottom"] + d / 2.0 if layer == "bottom" else v.z1 - cov["top"] - d / 2.0
        for oid, ring in rings:
            pts = [np.asarray(p, float) for p in shapes._ccw(ring)]
            if len(pts) > 6:
                lo, hi = np.min(pts, axis=0), np.max(pts, axis=0)
                pts = [lo, np.array([hi[0], lo[1]]), hi, np.array([lo[0], hi[1]])]
            bars = []
            for i, a in enumerate(pts):
                b = pts[(i + 1) % len(pts)]
                L = float(np.linalg.norm(b - a))
                if L < 50.0:
                    continue
                t = (b - a) / L
                n = np.array([t[1], -t[0]])
                flat = abs(t[1]) < 1e-3
                z = z0 + sg * (0.0 if flat else d if abs(t[0]) < 1e-3 else 2.0 * d)
                wide = max(float((p - a) @ -n) for p in pts)
                want = int(o["trim_bars"]) if o.get("trim_bars") else max(2, math.ceil(wide / spacing / 2.0))
                if not 1 <= want <= 12:
                    raise RB.RebarError("Put 1 to 12 bars on each side of the opening.")
                off, got = cov["sides"] + d / 2.0, 0
                while got < want and off < cov["sides"] + d / 2.0 + 4.0 * want * pitch:
                    p, q = a + n * off - t * reach, b + n * off + t * reach
                    clash = 0.0
                    for dia, segs in taken:
                        for x0, y0, x1, y1, zz in segs:
                            if abs(zz - z) < (dia + d) / 2.0 - 0.1 and abs((x1 - x0) * t[1] - (y1 - y0) * t[0]) < 1.0:
                                gap = (x0 - p[0]) * n[0] + (y0 - p[1]) * n[1]
                                u, w = sorted(((x0 - p[0]) * t[0] + (y0 - p[1]) * t[1], (x1 - p[0]) * t[0] + (y1 - p[1]) * t[1]))
                                if abs(gap) < (dia + d) / 2.0 + 1.0 and w > 0.0 and u < L + 2.0 * reach:
                                    clash = max(clash, gap + (dia + d) / 2.0 + 2.0)
                    if clash > 0.0:
                        off += clash
                        continue
                    off += pitch
                    got += 1
                    for lo, hi in v.runs(p, q, cov["ends"], cov["sides"] + d / 2.0):
                        A, B = p + (q - p) * lo, p + (q - p) * hi
                        if float(np.linalg.norm(B - A)) >= 10.0 * d:
                            bars.append([[float(A[0]), float(A[1]), z], [float(B[0]), float(B[1]), z]])
            if bars:
                made.append(RB._add(h, slab, bars, d, cov, "%s-T%s" % (oid, layer[0].upper()), "EDGE"))
    return made
