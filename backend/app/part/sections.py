import math

import numpy as np

from app.part.registry import PartError

PER_SEGMENT = 13
PER_LOOP = 37
FINE = 721
STATIONS = 24
MOST = 60


def frame(fr):
    o, x, n = (np.asarray(fr[k], dtype=float) for k in ("origin", "xdir", "normal"))
    return o, x, np.cross(n, x), n


def segment_points(s, count):
    if s["t"] == "circle":
        a = np.linspace(0.0, 2.0 * math.pi, count)
        return np.stack([s["c"][0] + s["r"] * np.cos(a), s["c"][1] + s["r"] * np.sin(a)], axis=1)
    a, b = np.asarray(s["a"], dtype=float), np.asarray(s["b"], dtype=float)
    t = np.linspace(0.0, 1.0, count)[:, None]
    bulge = float(s.get("bulge", 0.0) or 0.0)
    if abs(bulge) < 1e-12:
        return a + (b - a) * t
    turn = 4.0 * math.atan(bulge)
    d = b - a
    mid = (a + b) / 2.0 + np.array([-d[1], d[0]]) * (1.0 - bulge * bulge) / (4.0 * bulge)
    w = a - mid
    ang = turn * t[:, 0]
    return mid + np.stack([w[0] * np.cos(ang) - w[1] * np.sin(ang), w[0] * np.sin(ang) + w[1] * np.cos(ang)], axis=1)


class Section:
    def __init__(self, prof):
        regions = prof.get("regions") or []
        if len(regions) != 1:
            raise PartError("Each section needs one closed outline.")
        if regions[0].get("holes"):
            raise PartError("Sections of a guided or closed loft have one outline without inner loops.")
        self.o, self.x, self.y, self.n = frame(prof["frame"])
        segs = regions[0]["outer"]["segs"]
        self.roles = [str(s.get("role") or "") for s in segs]
        self.round = len(segs) == 1 and segs[0]["t"] == "circle"
        self.parts = [self.world(segment_points(s, 2 if s["t"] == "line" else FINE)) for s in segs]
        self.close()

    def world(self, uv):
        return self.o + uv[:, :1] * self.x + uv[:, 1:2] * self.y

    def close(self):
        self.line = np.concatenate([p[:-1] for p in self.parts] + [self.parts[0][:1]])
        step = np.linalg.norm(np.diff(self.line, axis=0), axis=1)
        self.at = np.concatenate([[0.0], np.cumsum(step)])
        self.at /= self.at[-1]
        ends = np.cumsum([len(p) - 1 for p in self.parts])
        self.cuts = [0.0] + [float(self.at[i]) for i in ends[:-1]]
        self.mid = np.stack([np.interp(np.linspace(0.0, 1.0, 240, endpoint=False), self.at, self.line[:, i]) for i in range(3)], axis=1).mean(axis=0)

    def reverse(self):
        self.parts = [p[::-1] for p in self.parts[::-1]]
        self.roles = self.roles[::-1]
        self.close()

    def start_at(self, k):
        self.parts = self.parts[k:] + self.parts[:k]
        self.roles = self.roles[k:] + self.roles[:k]
        self.close()

    def turn_to(self, point):
        ring = self.line[:-1]
        k = int(np.argmin(np.linalg.norm(ring - point, axis=1)))
        ring = np.concatenate([ring[k:], ring[:k], ring[k:k + 1]])
        self.parts = [ring]
        self.close()

    def eval(self, u):
        u = np.mod(u, 1.0)
        return np.stack([np.interp(u, self.at, self.line[:, i]) for i in range(3)], axis=1)

    def gap(self, point) -> float:
        return float(np.linalg.norm(self.eval(np.array([self.near(point)]))[0] - point))

    def near(self, point) -> float:
        a, b = self.line[:-1], self.line[1:]
        ab = b - a
        t = np.clip(np.einsum("ij,ij->i", point - a, ab) / np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-300), 0.0, 1.0)
        q = a + t[:, None] * ab
        k = int(np.argmin(np.linalg.norm(q - point, axis=1)))
        return float(self.at[k] + t[k] * (self.at[k + 1] - self.at[k]))


def area_vector(s) -> np.ndarray:
    p = s.line - s.mid
    return 0.5 * np.sum(np.cross(p[:-1], p[1:]), axis=0)


def between(a, b) -> np.ndarray:
    a, b = a / max(np.linalg.norm(a), 1e-300), b / max(np.linalg.norm(b), 1e-300)
    v, c = np.cross(a, b), float(a @ b)
    if c < -0.999999:
        return np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1.0 + c)


def match(sections, loop=False) -> list:
    n = len(sections)
    ways = []
    for i in range(n):
        a, b = (sections[(i - 1) % n], sections[(i + 1) % n]) if loop else (sections[max(i - 1, 0)], sections[min(i + 1, n - 1)])
        ways.append(b.mid - a.mid)
    if float(area_vector(sections[0]) @ ways[0]) < 0:
        sections[0].reverse()
    for i in range(1, n):
        want = area_vector(sections[i - 1])
        have = area_vector(sections[i])
        if loop:
            if float(have @ want) < -0.2 * np.linalg.norm(have) * np.linalg.norm(want) or float(have @ ways[i]) * float(want @ ways[i - 1]) < 0:
                sections[i].reverse()
        elif float(have @ ways[i]) < 0:
            sections[i].reverse()
    lead = max(range(n), key=lambda i: 0 if sections[i].round else len(sections[i].parts))
    count = len(sections[lead].parts)
    order = [(i, i + 1) for i in range(lead - 1, -1, -1)] + [(i, i - 1) for i in range(lead + 1, n)]
    for i, j in order:
        s, ref = sections[i], sections[j]
        spin = between(area_vector(ref), area_vector(s))
        if s.round or len(s.parts) != count:
            s.turn_to(spin @ (ref.line[0] - ref.mid) + s.mid)
            s.cuts = list(ref.cuts)
            s.roles = list(ref.roles)
            continue
        best = min(range(count), key=lambda k: sum(float(np.linalg.norm((s.parts[(k + q) % count][0] - s.mid) - spin @ (ref.parts[q][0] - ref.mid if len(ref.parts) == count else ref.eval(np.array([ref.cuts[q]]))[0] - ref.mid))) for q in range(count)))
        s.start_at(best)
    return sections


def rail(prof) -> np.ndarray:
    runs = list(prof.get("open") or [])
    if len(runs) != 1:
        raise PartError("Each guide is a sketch with one open curve.")
    o, x, y, _n = frame(prof["frame"])
    uv = np.concatenate([segment_points(s, 241)[:-1] for s in runs[0]["segs"]] + [segment_points(runs[0]["segs"][-1], 241)[-1:]])
    return o + uv[:, :1] * x + uv[:, 1:2] * y


def hermite(p0, p1, m0, m1, t):
    t2, t3 = t * t, t * t * t
    return (2 * t3 - 3 * t2 + 1) * p0 + (t3 - 2 * t2 + t) * m0 + (-2 * t3 + 3 * t2) * p1 + (t3 - t2) * m1


class Skin:
    def __init__(self, sections, start=None, end=None, loop=False):
        self.s = sections
        self.loop = loop
        self.k = len(sections[0].cuts)
        self.start, self.end = start, end
        n = len(sections)
        gaps = [float(np.linalg.norm(sections[(i + 1) % n].mid - sections[i].mid)) for i in range(n if loop else n - 1)]
        self.gap = [max(g, 1e-9) for g in gaps]
        self.spans = len(self.gap)

    def u_of(self, i, seg, t):
        cuts = self.s[i].cuts + [1.0]
        return cuts[seg] + (cuts[seg + 1] - cuts[seg]) * t

    def ring(self, i, seg, t):
        s = self.s[i % len(self.s)]
        return s.eval(np.clip(self.u_of(i % len(self.s), seg, t), 0.0, 1.0 - 1e-12))

    def slope(self, i, seg, t):
        n = len(self.s)
        if self.loop or 0 < i < n - 1:
            a, b = (i - 1) % n, (i + 1) % n
            ga, gb = self.gap[(i - 1) % self.spans], self.gap[i % self.spans]
            p, q, r = self.ring(a, seg, t), self.ring(i, seg, t), self.ring(b, seg, t)
            return ((q - p) / ga * gb + (r - q) / gb * ga) / (ga + gb) * self.round(i, a, b)
        first = i == 0
        cond = self.start if first else self.end
        g = self.gap[0 if first else -1]
        chord = (self.ring(1, seg, t) - self.ring(0, seg, t)) / g if first else (self.ring(n - 1, seg, t) - self.ring(n - 2, seg, t)) / g
        if cond is None:
            if n == 2:
                other = self.end if first else self.start
                return chord if other is None else 1.5 * chord - 0.5 * self.pull(other, 1 if first else 0, chord)
            inner = self.slope(1 if first else n - 2, seg, t)
            return 1.5 * chord - 0.5 * inner
        return self.pull(cond, i, chord)

    def round(self, i, a, b) -> float:
        one, two = self.s[i].mid - self.s[a].mid, self.s[b].mid - self.s[i].mid
        c = float(one @ two) / max(float(np.linalg.norm(one) * np.linalg.norm(two)), 1e-300)
        turn = min(math.acos(max(-1.0, min(1.0, c))), math.radians(150.0))
        return 4.0 * math.tan(turn / 4.0) / math.sin(turn) if turn > 1e-6 else 1.0

    def pull(self, cond, i, chord):
        d = np.asarray(cond["direction"], dtype=float) if cond.get("direction") is not None else self.s[i].n
        d = d / max(np.linalg.norm(d), 1e-12)
        if float(d @ chord.mean(axis=0)) < 0:
            d = -d
        return np.repeat((d * 3.0 * float(cond["magnitude"]))[None], len(chord), axis=0)

    def at(self, w, seg, t):
        i = min(int(math.floor(w)), self.spans - 1)
        f = w - i
        g = self.gap[i]
        j = (i + 1) % len(self.s)
        return hermite(self.ring(i, seg, t), self.ring(j, seg, t), self.slope(i, seg, t) * g, self.slope(j, seg, t) * g, f)

    def whole(self, w, u):
        i = min(int(math.floor(w)), self.spans - 1)
        f = w - i
        u = u % 1.0
        cuts = [a + (b - a) * f for a, b in zip(self.s[i].cuts + [1.0], self.s[(i + 1) % len(self.s)].cuts + [1.0])]
        seg = min(max(int(np.searchsorted(cuts, u, side="right")) - 1, 0), self.k - 1)
        t = (u - cuts[seg]) / max(cuts[seg + 1] - cuts[seg], 1e-12)
        return self.at(w, seg, np.array([t]))[0]


class Guide:
    def __init__(self, line, skin):
        self.line = line
        step = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
        self.par = step / step[-1]
        self.w, self.u, where = [], [], []
        size = max(float(np.linalg.norm(s.line - s.mid, axis=1).max()) for s in skin.s)
        for i, s in enumerate(skin.s):
            d = np.array([s.gap(p) for p in line])
            off = np.abs((line - s.o) @ s.n)
            k = int(np.argmin(d + off))
            if d[k] > 0.05 * size:
                raise PartError("A guide does not meet section %d; it passes %.3g mm away from it. Snap its ends to the outline." % (i + 1, float(d[k])))
            self.w.append(i)
            self.u.append(s.near(line[k]))
            where.append(float(self.par[k]))
        if where[0] > where[-1]:
            self.line = line[::-1]
            self.par = 1.0 - self.par[::-1]
            where = [1.0 - v for v in where]
        if any(b <= a for a, b in zip(where, where[1:])):
            raise PartError("A guide must pass the sections in their order.")
        self.where = where
        for i in range(1, len(self.u)):
            while self.u[i] - self.u[i - 1] > 0.5:
                self.u[i] -= 1.0
            while self.u[i] - self.u[i - 1] < -0.5:
                self.u[i] += 1.0

    def at(self, w):
        p = float(np.interp(w, self.w, self.where))
        return np.array([np.interp(p, self.par, self.line[:, i]) for i in range(3)])

    def side(self, w):
        return float(np.interp(w, self.w, self.u))


class Stretch:
    def __init__(self, places, moves):
        p = np.asarray(places)
        self.c = p.mean(axis=0)
        self.size = max(float(np.max(np.linalg.norm(p - self.c, axis=1))), 1e-9)
        rows = np.concatenate([(p - self.c) / self.size, np.ones((len(p), 1))], axis=1)
        self.m = np.linalg.pinv(rows, rcond=1e-6) @ np.asarray(moves)

    def __call__(self, pts):
        return np.concatenate([(pts - self.c) / self.size, np.ones((len(pts), 1))], axis=1) @ self.m


def shares(us, u, sharp):
    n = len(us)
    if n == 1:
        return np.ones((1, len(u)))
    order = np.argsort(np.mod(us, 1.0))
    ring = np.mod(np.asarray(us)[order], 1.0)
    out = np.zeros((n, len(u)))
    v = np.mod(u, 1.0)
    for a in range(n):
        b = (a + 1) % n
        lo, span = ring[a], (ring[b] - ring[a]) % 1.0 or 1.0
        t = np.mod(v - lo, 1.0) / span
        inside = t < 1.0
        if n > 1 and a > 0:
            inside &= np.all(out == 0, axis=0)
        f = t if sharp else 0.5 - 0.5 * np.cos(math.pi * np.clip(t, 0, 1))
        out[order[a]] += np.where(inside, 1.0 - f, 0.0)
        out[order[b]] += np.where(inside, f, 0.0)
    return out


def stations(skin, count) -> list:
    out = []
    per = [max(2, int(round(count * g / sum(skin.gap)))) for g in skin.gap]
    while sum(per) + 1 > MOST:
        per[int(np.argmax(per))] -= 1
    for i, k in enumerate(per):
        out += [i + j / k for j in range(k)]
    return out + [float(skin.spans)]


def spec(skin, w, guides=()) -> dict:
    t = np.linspace(0.0, 1.0, PER_SEGMENT if skin.k > 1 else PER_LOOP)
    pushes, carry = [], None
    if guides and abs(w - round(w)) > 1e-9:
        pushes = [(g.side(w), g.at(w) - skin.whole(w, g.side(w))) for g in guides]
        if len(pushes) == 1:
            pushes.append(((pushes[0][0] + 0.5) % 1.0, np.zeros(3)))
        carry = Stretch([skin.whole(w, u) for u, _d in pushes], [d for _u, d in pushes])
        pushes = [(u, d - carry(skin.whole(w, u)[None])[0]) for u, d in pushes]
    i = min(int(math.floor(w)), skin.spans - 1)
    f = w - i
    cuts = [a + (b - a) * f for a, b in zip(skin.s[i].cuts + [1.0], skin.s[(i + 1) % len(skin.s)].cuts + [1.0])]
    sharp = skin.k > 2 and all(min(min(abs((u - c) % 1.0), abs((c - u) % 1.0)) for c in cuts[:-1]) < 0.01 for u, _d in pushes)
    rows = []
    for seg in range(skin.k):
        pts = skin.at(w, seg, t)
        if pushes:
            part = shares([u for u, _d in pushes], cuts[seg] + (cuts[seg + 1] - cuts[seg]) * t, sharp)
            pts = pts + carry(pts) + sum(part[q][:, None] * d for q, (_u, d) in enumerate(pushes))
        rows.append(pts)
    for a in range(len(rows)):
        rows[a][0] = rows[a - 1][-1] if len(rows) > 1 else rows[a][0]
    if len(rows) == 1:
        rows[0][-1] = rows[0][0]
        return {"segments": [{"spline": {"points": rows[0][:-1].tolist(), "closed": True}}]}
    out = []
    for r in rows:
        chord = r[-1] - r[0]
        ln = float(np.linalg.norm(chord))
        off = np.linalg.norm(np.cross(r - r[0], chord / max(ln, 1e-12)), axis=1).max()
        out.append({"line": [r[0].tolist(), r[-1].tolist()]} if off < 1e-7 * max(ln, 1.0) else {"spline": {"points": r.tolist()}})
    return {"segments": out}


def build(profiles, guides=(), start=None, end=None, loop=False) -> tuple:
    sections = match([Section(p) for p in profiles], loop)
    skin = Skin(sections, start, end, loop)
    rails = [Guide(rail(g), skin) for g in guides]
    marks = stations(skin, STATIONS * (1 if len(sections) == 2 else 2))
    return skin, rails, marks
