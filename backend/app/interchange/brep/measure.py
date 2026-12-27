"""The volume of a body worked out from the faces and edges of its file alone, without the kernel. It says whether the solid the
kernel made is the one the file describes. A few parts in a thousand are enough for that; None means it cannot be told."""

import math
import time

import numpy as np

from app.interchange.brep import evalgeo as E
from app.interchange.brep.model import BrepError, across, flat_knots, homogeneous, unit

TAU = 2.0 * math.pi
GRID = 128
SECONDS = 4.0
MOST = 160
FAULTS = (BrepError, ArithmeticError, IndexError, KeyError, TypeError, ValueError, np.linalg.LinAlgError)
ROUND = ("cylinder", "cone", "sphere", "torus")


class Unknown(Exception):
    pass


def place(c, p):
    """Where a point lies on a curve. The ends come first: a thread has other turns close by."""
    if c.lo is not None:
        near = min((c.lo, c.hi), key=lambda t: float(np.linalg.norm(c.eval(t) - p)))
        if float(np.linalg.norm(c.eval(near) - p)) < 1e-4:
            return near
    return c.nearest(p)


class Meter:
    def __init__(self, origin, until):
        self.o, self.until = origin, until
        self.lines, self.keep, self.turned = {}, [], []

    def points(self, e):
        """An edge as points, from its first vertex to its last."""
        got = self.lines.get(id(e))
        if got is not None:
            return got
        self.keep.append(e)
        g, a, b = e.curve, e.v0.p, e.v1.p
        if g.kind == "line":
            out = a + np.linspace(0.0, 1.0, 17)[:, None] * (b - a)
        else:
            c = E.curve_of(g)
            lo, hi = place(c, a), place(c, b)
            if c.lo is not None and e.v0 is e.v1:
                lo, hi = (c.lo, c.hi) if e.same else (c.hi, c.lo)
            elif c.period:
                p = c.period
                if e.v0 is e.v1:
                    hi = lo + p if e.same else lo - p
                elif e.same and hi <= lo:
                    hi += p
                elif not e.same and hi >= lo:
                    hi -= p
            n = 96 if g.kind != "bspline" else min(960, 48 + 4 * len(g["knots"]))
            ts = np.linspace(lo, hi, n + 1)
            if c.period and c.lo is not None:
                ts = c.lo + (ts - c.lo) % c.period
                if lo == c.lo and hi == c.hi:
                    ts[-1] = c.hi
            if g.kind == "bspline":
                out = spline_points(g, ts)
            else:
                out = c.p + c.r * np.cos(ts)[:, None] * c.x + c.r2 * np.sin(ts)[:, None] * c.y
        self.lines[id(e)] = out
        return out

    def ring(self, lp):
        rows = [self.points(e) if fwd else self.points(e)[::-1] for e, fwd in lp.edges]
        return np.concatenate([r[:-1] for r in rows] + [rows[-1][-1:]])

    def face(self, f):
        """The share of one face in the volume, by the divergence theorem about the origin of the body. The way its rings run
        says which side is out; a face whose own flag says otherwise is kept in `turned`."""
        if time.monotonic() > self.until:
            raise Unknown("time")
        g = f.surface
        rings = [self.ring(lp) for lp in f.loops if lp.vertex is None]
        side = 1.0 if f.same else -1.0
        if g.kind == "plane":
            n = unit(g["z"])
            area = np.zeros(3)
            for r in rings:
                q = r - self.o
                area += 0.5 * np.cross(q[:-1], q[1:]).sum(axis=0)
            flat = float(area @ n)
            self.settle(f, flat * side)
            return flat * float((g["p"] - self.o) @ n) / 3.0
        s = Sheet(g)
        if not rings:
            return side * self.whole(g)
        chains = [s.flat(r) for r in rings]
        turns = [np.array([c[-1, k] - c[0, k] for c in chains]) for k in (0, 1)]
        wraps = [bool(np.any(np.abs(t) > 0.5 * (s.period[k] or math.inf))) for k, t in enumerate(turns)]
        if wraps[0] and wraps[1]:
            raise Unknown("both ways")
        k = 1 if wraps[1] else 0
        for c in chains[1:]:
            for j in (0, 1):
                if s.period[j] and not wraps[j]:
                    c[:, j] += s.period[j] * round((chains[0][:, j].mean() - c[:, j].mean()) / s.period[j])
        ends = None
        if wraps[k] and abs(sum(turns[k])) > 0.5 * s.period[k]:
            ends = s.pole(k, float(sum(turns[k])) * side, chains)
        area, vol = s.integrals(chains, k, ends, self.o)
        if ends is None and wraps[k] and s.period[1 - k]:
            full = s.whole_band(k, self.o)
            if area * side < 0:
                area, vol = area + side * full[0], vol + side * full[1]
        if ends is None:
            self.settle(f, area * side)
        return vol

    def settle(self, f, agree):
        if agree < 0:
            self.turned.append(f)

    def whole(self, g):
        if g.kind == "sphere":
            return 4.0 / 3.0 * math.pi * g["r"] ** 3
        if g.kind == "torus" and g["r"] > g["r2"]:
            return 2.0 * math.pi ** 2 * g["r"] * g["r2"] ** 2
        raise Unknown("no edges")


def basis(deg, flat, n, ts, order=0):
    from scipy.interpolate import BSpline

    b = BSpline(np.asarray(flat, dtype=float), np.eye(n), deg, extrapolate=False)
    ts = np.clip(ts, flat[deg], flat[n])
    return np.nan_to_num(b(ts, order))


def spline_points(g, ts):
    H = homogeneous(g["poles"], g["weights"])
    P = basis(g["deg"], flat_knots(g["knots"], g["mults"]), len(H), ts) @ H
    return P if g["weights"] is None else P[:, :3] / P[:, 3:]


class Sheet:
    """A surface with its natural normal along dS/da x dS/db, and the way back from points to (a, b)."""

    def __init__(self, g):
        self.g = g
        k = g.kind
        self.period = [None, None]
        self.base = None
        if k in ROUND:
            self.z = unit(g["z"])
            self.x = across(self.z, g["x"])
            self.y = np.cross(self.z, self.x)
            self.period = [TAU, TAU if k == "torus" else None]
        elif k == "patch":
            self.fu, self.fv = flat_knots(g["ku"], g["mu"]), flat_knots(g["kv"], g["mv"])
            P = g["poles"]
            size = float(np.abs(P).max()) + 1e-300
            self.shape = E.surface_of(g)
            for j, (a, b, f) in enumerate(((P[0], P[-1], self.fu), (P[:, 0], P[:, -1], self.fv))):
                if float(np.abs(a - b).max()) < 1e-9 * size:
                    self.period[j] = float(f[-1] - f[0])
        elif k == "extrusion":
            self.c, self.d = E.curve_of(g["curve"]), unit(g["d"])
            self.period = [self.c.period, None]
            self.shape = E.Swept(self.c, self.d)
        elif k == "revolution":
            self.c, self.z = E.curve_of(g["curve"]), unit(g["z"])
            self.period = [TAU, self.c.period]
            self.shape = E.Spun(self.c, g["p"], self.z)
        elif k == "offset":
            self.base = Sheet(g["surface"])
            self.period = self.base.period
            self.shape = E.surface_of(g["surface"])
        else:
            raise Unknown(k)

    def back(self, pts):
        g, k = self.g, self.g.kind
        if k in ROUND:
            q = pts - g["p"]
            X, Y, Z = q @ self.x, q @ self.y, q @ self.z
            rho = np.hypot(X, Y)
            a = np.arctan2(Y, X)
            if k == "cone" and abs(math.tan(g["half"])) > 0:
                r = g["r"] + Z * math.tan(g["half"])
                a = np.where(r < 0, a + math.pi, a)
            b = Z if k in ("cylinder", "cone") else np.arctan2(Z, rho) if k == "sphere" else np.arctan2(Z, rho - g["r"])
            lost = rho < 1e-7 * (1.0 + abs(g["r"]))
            if lost.any() and not lost.all():
                at = np.arange(len(a))
                good = at[~lost]
                a = np.where(lost, a[good[np.abs(at[:, None] - good[None, :]).argmin(axis=1)]], a)
            return np.stack([a, b], axis=1)
        if k == "patch":
            some = np.unique(np.linspace(0, len(pts) - 1, min(len(pts), MOST)).round().astype(int))
            out, last = [], None
            for p in pts[some]:
                last = self.shape.s.inv(p, last)
                out.append(last)
            return np.array(out, dtype=float)
        if k == "extrusion":
            t = np.array([self.c.nearest(self.shape.foot(p)[0] if self.c.lo is None else p - ((p - self.c.eval(self.c.lo)) @ self.d) * self.d) for p in pts])
            return np.array([[u, float((p - self.c.eval(u)) @ self.d)] for u, p in zip(t, pts)])
        if k == "revolution":
            out = []
            for p in pts:
                q = self.shape.foot(p)[0]
                a = self.shape.angle(q, self.c.eval(self.c.lo if self.c.lo is not None else 1.0))
                t = min((self.c.nearest(self.shape.turn(q, s)) for s in (-a, math.pi - a)), key=lambda s: float(np.linalg.norm(self.shape.turn(self.c.eval(s), self.shape.angle(q, self.c.eval(s))) - q)))
                out.append([self.shape.angle(q, self.c.eval(t)), t])
            return np.array(out)
        return self.base.back(np.array([self.shape.foot(p)[0] for p in pts]))

    def flat(self, pts):
        """A ring in (a, b), followed over the seams."""
        c = self.back(pts)
        if not np.all(np.isfinite(c)):
            raise Unknown("numbers")
        for j in (0, 1):
            if self.period[j]:
                c[:, j] = np.unwrap(c[:, j], period=self.period[j])
        return c

    def pole(self, k, way, chains):
        """Where a cap that has one ring only ends: the pole or the tip."""
        g = self.g
        if k == 0 and g.kind == "sphere":
            return math.copysign(0.5 * math.pi, way)
        if k == 0 and g.kind == "cone" and g["half"]:
            return -g["r"] / math.tan(g["half"])
        if k == 0 and g.kind == "revolution" and self.c.lo is not None:
            return self.c.hi if way > 0 else self.c.lo
        if g.kind == "patch":
            f = self.fv if k == 0 else self.fu
            up = way > 0 if k == 0 else way < 0
            return float(f[-1] if up else f[0])
        raise Unknown("open")

    def grid(self, A, B):
        g, k = self.g, self.g.kind
        if k in ROUND:
            ring = np.cos(A)[:, None] * self.x + np.sin(A)[:, None] * self.y
            if k in ("cylinder", "cone"):
                r, h = g["r"] + B * (math.tan(g["half"]) if k == "cone" else 0.0), B
            elif k == "sphere":
                r, h = g["r"] * np.cos(B), g["r"] * np.sin(B)
            else:
                r, h = g["r"] + g["r2"] * np.cos(B), g["r2"] * np.sin(B)
            return g["p"] + r[None, :, None] * ring[:, None, :] + h[None, :, None] * self.z
        if k == "patch":
            wrap = lambda T, f, p: f[0] + (T - f[0]) % p if p else T
            H = homogeneous(g["poles"], g["weights"])
            M = basis(g["du"], self.fu, H.shape[0], wrap(A, self.fu, self.period[0])) @ H.reshape(H.shape[0], -1)
            M = np.einsum("jk,ikd->ijd", basis(g["dv"], self.fv, H.shape[1], wrap(B, self.fv, self.period[1])), M.reshape(len(A), H.shape[1], -1))
            return M if g["weights"] is None else M[..., :3] / M[..., 3:]
        if k == "extrusion":
            return np.array([self.c.eval(t) for t in A])[:, None, :] + B[None, :, None] * self.d
        if k == "revolution":
            C = np.array([self.c.eval(t) for t in B]) - g["p"]
            h = (C @ self.z)[:, None] * self.z
            f = C - h
            return g["p"] + h + np.cos(A)[:, None, None] * f + np.sin(A)[:, None, None] * np.cross(self.z, f)
        S = self.base.grid(A, B)
        N = np.cross(np.gradient(S, A, axis=0, edge_order=2), np.gradient(S, B, axis=1, edge_order=2))
        return S + self.g["dist"] * N / np.maximum(np.linalg.norm(N, axis=2), 1e-300)[..., None]

    def steps(self, m, span):
        """More steps where a face winds round many times or has many pieces, as a thread has."""
        g = self.g
        if g.kind == "patch":
            return int(min(8 * GRID, max(GRID, 6 * len(g["kv" if m else "ku"]))))
        if self.period[m]:
            return int(min(8 * GRID, max(GRID, 64 * span / self.period[m])))
        return GRID

    def measured(self, A, B, o):
        S = self.grid(A, B) - o
        N = np.cross(np.gradient(S, A, axis=0, edge_order=2), np.gradient(S, B, axis=1, edge_order=2))
        return np.linalg.norm(N, axis=2), np.einsum("ijk,ijk->ij", S, N) / 3.0

    def whole_band(self, k, o):
        A = np.linspace(0.0, self.period[0] or 1.0, GRID + 1) + (self.fu[0] if self.g.kind == "patch" else 0.0)
        B = np.linspace(0.0, self.period[1] or 1.0, GRID + 1) + (self.fv[0] if self.g.kind == "patch" else 0.0)
        return [float(np.trapezoid(np.trapezoid(F, B, axis=1), A)) for F in self.measured(A, B, o)]

    def integrals(self, chains, k, end, o):
        """Area and volume inside the rings, as integrals along them of what lies between them and a fixed line."""
        P = np.concatenate(chains)
        lo, hi = P.min(axis=0), P.max(axis=0)
        j = 1 - k
        if end is not None:
            lo[j], hi[j] = min(lo[j], end), max(hi[j], end)
        if self.g.kind == "patch":
            for m, f in ((0, self.fu), (1, self.fv)):
                if not self.period[m]:
                    lo[m], hi[m] = max(lo[m], f[0]), min(hi[m], f[-1])
        if not np.all(hi > lo):
            return 0.0, 0.0
        A, B = (np.linspace(lo[m], hi[m], self.steps(m, hi[m] - lo[m]) + 1) for m in (0, 1))
        out = []
        for F in self.measured(A, B, o):
            T, W = (B, F) if k == 0 else (A, F.T)
            H = np.concatenate([np.zeros((len(W), 1)), np.cumsum(0.5 * (W[:, 1:] + W[:, :-1]) * np.diff(T), axis=1)], axis=1)
            if end is not None and end > 0.5 * (T[0] + T[-1]):
                H = H - H[:, -1:]
            R = A if k == 0 else B
            total = 0.0
            for c in chains:
                h = between(H, R, T, c[:, k], c[:, j])
                step = np.diff(c[:, k])
                total += float(np.sum(0.5 * (h[1:] + h[:-1]) * step))
            out.append(-total if k == 0 else total)
        return out[0], out[1]


def between(H, R, T, r, t):
    i = np.clip((r - R[0]) / (R[-1] - R[0]) * (len(R) - 1), 0, len(R) - 1 - 1e-9)
    j = np.clip((t - T[0]) / (T[-1] - T[0]) * (len(T) - 1), 0, len(T) - 1 - 1e-9)
    a, b = i.astype(int), j.astype(int)
    x, y = i - a, j - b
    return (1 - x) * (1 - y) * H[a, b] + x * (1 - y) * H[a + 1, b] + (1 - x) * y * H[a, b + 1] + x * y * H[a + 1, b + 1]


def faces_out(f) -> int:
    """1 when the flag of a face agrees with the way its rings run, -1 when it does not, 0 when that cannot be told."""
    m = Meter(np.zeros(3), time.monotonic() + SECONDS)
    try:
        m.face(f)
    except (Unknown, *FAULTS):
        return 0
    return -1 if m.turned else 1


def volume(body, seconds=SECONDS):
    """(volume, how far it may be off) of the solids of a body, or None. Faces that say the wrong side is out go into
    `body.extra["turned"]`."""
    corners = [p for f in (f for lump in body.lumps for sh in lump for f in sh.faces) for lp in f.loops for p in ([lp.vertex.p] if lp.vertex is not None else [e.v0.p for e, _ in lp.edges])]
    if not body.lumps:
        return None
    m = Meter(np.mean(corners, axis=0) if corners else np.zeros(3), time.monotonic() + seconds)
    total = off = 0.0
    try:
        for lump in body.lumps:
            for n, shell in enumerate(lump):
                rows = [m.face(f) for f in shell.faces]
                total += math.copysign(abs(sum(rows)), 1.0 if n == 0 else -1.0)
                off += 1e-3 * sum(abs(v) for v in rows)
    except (Unknown, *FAULTS):
        return None
    body.extra["turned"] = m.turned
    return (total, off) if math.isfinite(total) and total > 0 else None
