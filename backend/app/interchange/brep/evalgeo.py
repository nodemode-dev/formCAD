"""Points, normals and nearest points of curves and surfaces, for the procedural geometry that has to be worked out before it
can be written as splines. Unit free: whatever unit goes in comes out."""

import math

import numpy as np

from app.interchange import acis
from app.interchange.brep.model import BrepError, across, flat_knots, homogeneous, unit

TWO_PI = 2.0 * math.pi


class Line:
    period = None
    lo = hi = None

    def __init__(self, p, d):
        self.p, self.d = np.asarray(p, dtype=float), unit(d)

    def eval(self, t):
        return self.p + t * self.d

    def tangent(self, t):
        return self.d

    def nearest(self, x, hint=None):
        return float((x - self.p) @ self.d)


class Ring:
    period = TWO_PI
    lo = hi = None

    def __init__(self, p, z, x, r, r2=None):
        self.p, self.z = np.asarray(p, dtype=float), unit(z)
        self.x = across(z, x)
        self.y = np.cross(self.z, self.x)
        self.r, self.r2 = float(r), float(r if r2 is None else r2)

    def eval(self, t):
        return self.p + self.r * math.cos(t) * self.x + self.r2 * math.sin(t) * self.y

    def tangent(self, t):
        return unit(-self.r * math.sin(t) * self.x + self.r2 * math.cos(t) * self.y)

    def nearest(self, x, hint=None):
        q = x - self.p
        a, b = float(q @ self.x), float(q @ self.y)
        t = math.atan2(b / self.r2, a / self.r)
        if self.r == self.r2:
            return math.atan2(b, a)
        for _ in range(30):
            c, s = math.cos(t), math.sin(t)
            f = (self.r * c - a) * -self.r * s + (self.r2 * s - b) * self.r2 * c
            g = self.r * self.r * s * s + self.r2 * self.r2 * c * c - (self.r * c - a) * self.r * c - (self.r2 * s - b) * self.r2 * s
            if abs(g) < 1e-300:
                break
            h = f / g
            t -= max(-0.5, min(0.5, h))
            if abs(h) < 1e-14:
                break
        return t


class Spline1:
    """A spline curve kept as one polynomial for each span, so that a point costs a few multiplications."""

    def __init__(self, deg, poles, weights, flat, closed=False):
        P = np.asarray(poles, dtype=float)
        if P.shape[1] == 2:
            P = np.concatenate([P, np.zeros((len(P), 1))], axis=1)
        self.rational = weights is not None
        H = homogeneous(P, weights)
        U = np.asarray(flat, dtype=float)
        breaks = np.unique(U[deg : len(H) + 1])
        if len(breaks) < 2:
            raise BrepError("A spline has an empty range.")
        self.breaks = breaks
        self.lo, self.hi = float(breaks[0]), float(breaks[-1])
        w = 0.5 - 0.5 * np.cos(np.pi * np.arange(deg + 1) / deg)
        inv = np.linalg.inv(np.vander(w, deg + 1, increasing=True))
        rows = []
        for a, b in zip(breaks[:-1], breaks[1:]):
            k = int(np.searchsorted(U, a, side="right")) - 1
            rows.append(inv @ np.array([de_boor(deg, H, U, k, a + (b - a) * x) for x in w]))
        self.co = np.array(rows)[:, ::-1]
        first, last = self.eval(self.lo), self.eval(self.hi)
        size = float(np.abs(P).max()) + 1e-300
        self.period = self.hi - self.lo if closed or float(np.linalg.norm(first - last)) < 1e-9 * size else None
        n = max(4, min(16, 400 // len(rows) + 1))
        self.gt = np.unique(np.concatenate([np.linspace(a, b, n + 1) for a, b in zip(breaks[:-1], breaks[1:])]))
        self.gp = np.array([self.eval(t) for t in self.gt])

    def inside(self, t):
        if t < self.lo or t > self.hi:
            if self.period:
                return self.lo + (t - self.lo) % self.period
            return min(max(t, self.lo), self.hi)
        return t

    def at(self, t, order=0):
        t = self.inside(t)
        br = self.breaks
        k = min(max(int(br.searchsorted(t, side="right")) - 1, 0), len(self.co) - 1)
        h = float(br[k + 1] - br[k])
        x = (t - float(br[k])) / h
        c = self.co[k]
        p, d, e = c[0], 0.0 * c[0], 0.0 * c[0]
        for row in c[1:]:
            if order:
                if order > 1:
                    e = e * x + d
                d = d * x + p
            p = p * x + row
        if self.rational:
            w = p[3]
            q = p[:3] / w
            if not order:
                return q
            dq = (d[:3] - d[3] * q) / w
            return q, dq / h, ((2.0 * e[:3] - 2.0 * e[3] * q - 2.0 * d[3] * dq) / w) / (h * h)
        return p if not order else (p, d / h, 2.0 * e / (h * h))

    def eval(self, t):
        return self.at(t)

    def tangent(self, t):
        d = self.at(t, 1)[1]
        if float(d @ d) < 1e-300:
            h = (self.hi - self.lo) * 1e-6
            return unit(self.at(min(self.hi, t + h)) - self.at(max(self.lo, t - h)))
        return unit(d)

    def nearest(self, x, hint=None):
        q = self.gp - x
        k = int(np.einsum("ij,ij->i", q, q).argmin())
        t = float(self.gt[k])
        reach = 1.5 * (self.hi - self.lo) / max(8, len(self.gt) - 1) + float(self.gt[min(k + 1, len(self.gt) - 1)] - self.gt[max(k - 1, 0)])
        for _ in range(25):
            p, d, e = self.at(t, 2)
            r = p - x
            f = float(r @ d)
            dd = float(d @ d)
            g = dd + float(r @ e)
            if g < 0.1 * dd:
                g = dd
            if g < 1e-300:
                break
            step = max(-reach, min(reach, f / g))
            s = t - step
            s = self.lo + (s - self.lo) % self.period if self.period and not self.lo <= s <= self.hi else min(max(s, self.lo), self.hi)
            if abs(s - t) < 1e-14 * (self.hi - self.lo):
                t = s
                break
            t = s
        return t


def de_boor(p, P, U, k, t):
    d = [P[j + k - p] for j in range(p + 1)]
    for r in range(1, p + 1):
        for j in range(p, r - 1, -1):
            lo = U[j + k - p]
            span = U[j + 1 + k - r] - lo
            a = (t - lo) / span if span > 0 else 0.0
            d[j] = (1.0 - a) * d[j - 1] + a * d[j]
    return d[p]


def curve_of(g):
    if g.kind == "line":
        return Line(g["p"], g["d"])
    if g.kind == "circle":
        return Ring(g["p"], g["z"], g["x"], g["r"])
    if g.kind == "ellipse":
        return Ring(g["p"], g["z"], g["x"], g["r"], g["r2"])
    if g.kind == "bspline":
        return Spline1(g["deg"], g["poles"], g["weights"], flat_knots(g["knots"], g["mults"]))
    raise BrepError("A curve of kind %s has no evaluation." % g.kind)


class Surf:
    """eval(u, v) is the point; foot(x) is the nearest point and the natural normal there."""

    lengths = (False, False)

    def normal(self, u, v):
        h = 1e-6
        a = self.eval(u + h, v) - self.eval(u - h, v)
        b = self.eval(u, v + h) - self.eval(u, v - h)
        return unit(np.cross(a, b))


class Plane(Surf):
    def __init__(self, p, z, x):
        self.p, self.z = np.asarray(p, dtype=float), unit(z)
        self.x = across(z, x)
        self.y = np.cross(self.z, self.x)

    def eval(self, u, v):
        return self.p + u * self.x + v * self.y

    def foot(self, x, hint=None):
        return x - ((x - self.p) @ self.z) * self.z, self.z


class Cone(Surf):
    """Radius r at p, growing by slope for each unit along z."""

    def __init__(self, p, z, x, r, slope=0.0):
        self.p, self.z = np.asarray(p, dtype=float), unit(z)
        self.x = across(z, x)
        self.y = np.cross(self.z, self.x)
        self.r, self.slope = float(r), float(slope)

    def eval(self, u, v):
        return self.p + v * self.z + (self.r + v * self.slope) * (math.cos(u) * self.x + math.sin(u) * self.y)

    def foot(self, x, hint=None):
        q = x - self.p
        h = float(q @ self.z)
        flat = q - h * self.z
        rho = float(np.linalg.norm(flat))
        e = flat / rho if rho > 1e-300 else self.x
        k = 1.0 / math.sqrt(1.0 + self.slope * self.slope)
        off = (rho - (self.r + self.slope * h)) * k
        n = k * (e - self.slope * self.z)
        return x - off * n, n


class Sphere(Surf):
    def __init__(self, p, z, x, r):
        self.p, self.z = np.asarray(p, dtype=float), unit(z)
        self.x = across(z, x)
        self.y = np.cross(self.z, self.x)
        self.r = float(r)

    def eval(self, u, v):
        c = math.cos(v)
        return self.p + self.r * (c * math.cos(u) * self.x + c * math.sin(u) * self.y + math.sin(v) * self.z)

    def foot(self, x, hint=None):
        q = x - self.p
        n = unit(q) if float(np.linalg.norm(q)) > 1e-300 else self.z
        return self.p + self.r * n, n


class Torus(Surf):
    def __init__(self, p, z, x, r, r2):
        self.p, self.z = np.asarray(p, dtype=float), unit(z)
        self.x = across(z, x)
        self.y = np.cross(self.z, self.x)
        self.r, self.r2 = float(r), float(r2)

    def eval(self, u, v):
        d = self.r + self.r2 * math.cos(v)
        return self.p + d * (math.cos(u) * self.x + math.sin(u) * self.y) + self.r2 * math.sin(v) * self.z

    def foot(self, x, hint=None):
        q = x - self.p
        flat = q - (q @ self.z) * self.z
        e = unit(flat) if float(np.linalg.norm(flat)) > 1e-300 else self.x
        c = self.p + self.r * e
        n = unit(x - c) if float(np.linalg.norm(x - c)) > 1e-300 else e
        return c + self.r2 * n, n


class Patch(Surf):
    def __init__(self, du, dv, poles, weights, fu, fv, cu=False, cv=False):
        P = np.asarray(poles, dtype=float)
        nu, nv = P.shape[:2]
        w = np.ones((nu, nv)) if weights is None else np.asarray(weights, dtype=float)
        pts = np.concatenate([P, w[:, :, None]], axis=2).reshape(nu * nv, 4)
        self.s = acis.Spline({"du": du, "dv": dv, "U": [float(x) for x in fu], "V": [float(x) for x in fv], "nu": nu, "nv": nv, "pts": pts, "cu": "closed" if cu else "open", "cv": "closed" if cv else "open"}, order="v")
        self.last = None

    def eval(self, u, v):
        return self.s.eval(u, v)

    def normal(self, u, v):
        a, b = self.s.deriv(u, v)
        return unit(np.cross(a, b))

    def foot(self, x, hint=None):
        u, v = self.s.inv(x, self.last)
        self.last = (u, v)
        return self.s.eval(u, v), self.normal(u, v)


class Swept(Surf):
    """A section curve carried along a direction."""

    def __init__(self, curve, d):
        self.c, self.d = curve, unit(d)

    def eval(self, u, v):
        return self.c.eval(u) + v * self.d

    def foot(self, x, hint=None):
        t = self.c.nearest(x)
        for _ in range(30):
            p, tan = self.c.eval(t), self.c.tangent(t)
            flat = tan - (tan @ self.d) * self.d
            q = x - p
            step = float((q - (q @ self.d) * self.d) @ flat) / max(float(flat @ flat), 1e-300)
            s = self.c.nearest(p + step * tan)
            if abs(s - t) < 1e-13 * (1 + abs(t)):
                t = s
                break
            t = s
        p = self.c.eval(t)
        n = unit(np.cross(self.c.tangent(t), self.d))
        return p + ((x - p) @ self.d) * self.d, n


class Spun(Surf):
    """A profile turned round an axis: u runs along the profile and v is the angle."""

    def __init__(self, curve, p, z):
        self.c, self.p, self.z = curve, np.asarray(p, dtype=float), unit(z)

    def turn(self, q, a):
        c, s = math.cos(a), math.sin(a)
        r = q - self.p
        h = (r @ self.z) * self.z
        f = r - h
        return self.p + h + c * f + s * np.cross(self.z, f)

    def eval(self, u, v):
        return self.turn(self.c.eval(u), v)

    def angle(self, x, q):
        f = (q - self.p) - ((q - self.p) @ self.z) * self.z
        g = (x - self.p) - ((x - self.p) @ self.z) * self.z
        return math.atan2(float(np.cross(f, g) @ self.z), float(f @ g))

    def foot(self, x, hint=None):
        if self.c.lo is not None:
            ts = np.linspace(self.c.lo, self.c.hi, 33)
            t = min(ts, key=lambda s: float(np.linalg.norm(self.turn(self.c.eval(s), self.angle(x, self.c.eval(s))) - x)))
            q = self.c.eval(t)
        else:
            q = self.c.eval(self.c.nearest(x))
        a = self.angle(x, q)
        t = None
        for _ in range(60):
            s = self.c.nearest(self.turn(x, -a))
            b = self.angle(x, self.c.eval(s))
            done = t is not None and abs(b - a) < 1e-14 and abs(s - t) < 1e-13 * (1 + abs(s))
            a, t = b, s
            if done:
                break
        p = self.turn(self.c.eval(t), a)
        tan = self.turn(self.p + self.c.tangent(t), a) - self.p
        around = np.cross(self.z, p - self.p)
        return p, unit(np.cross(tan, around))


class Offset(Surf):
    def __init__(self, base, dist):
        self.base, self.dist = base, float(dist)

    def eval(self, u, v):
        return self.base.eval(u, v) + self.dist * self.base.normal(u, v)

    def foot(self, x, hint=None):
        p, n = self.base.foot(x)
        return p + self.dist * n, n


class Pipe(Surf):
    """The round of a rolling ball: a circle of radius r carried along its spine."""

    def __init__(self, spine, r):
        self.c, self.r = spine, abs(float(r))

    def foot(self, x, hint=None):
        c = self.c.eval(self.c.nearest(x))
        n = unit(x - c)
        return c + self.r * n, n


class Rim(Surf):
    """The surface that cuts a support along the line where a rolling ball touches it: square to the support there."""

    def __init__(self, spine, support):
        self.c, self.support = spine, support

    def foot(self, x, hint=None):
        t = self.c.nearest(x)
        q, n = self.support.foot(self.c.eval(t))
        m = unit(np.cross(self.c.tangent(t), n))
        return x - ((x - q) @ m) * m, m


def surface_of(g):
    k = g.kind
    if k == "plane":
        return Plane(g["p"], g["z"], g["x"])
    if k == "cylinder":
        return Cone(g["p"], g["z"], g["x"], g["r"])
    if k == "cone":
        return Cone(g["p"], g["z"], g["x"], g["r"], math.tan(g["half"]))
    if k == "sphere":
        return Sphere(g["p"], g["z"], g["x"], g["r"])
    if k == "torus":
        return Torus(g["p"], g["z"], g["x"], g["r"], g["r2"])
    if k == "patch":
        return Patch(g["du"], g["dv"], g["poles"], g["weights"], flat_knots(g["ku"], g["mu"]), flat_knots(g["kv"], g["mv"]))
    if k == "extrusion":
        return Swept(curve_of(g["curve"]), g["d"])
    if k == "revolution":
        return Spun(curve_of(g["curve"]), g["p"], g["z"])
    if k == "offset":
        return Offset(surface_of(g["surface"]), g["dist"])
    raise BrepError("A surface of kind %s has no evaluation." % k)


def meet(s1, s2, x, q, t, size):
    """The point on both surfaces in the plane through q square to t, starting from x."""
    for _ in range(30):
        p1, n1 = s1.foot(x)
        p2, n2 = s2.foot(x)
        A = np.array([n1, n2, t])
        if abs(float(np.linalg.det(A))) < 1e-9:
            y = 0.5 * (p1 + p2)
            y = y - ((y - q) @ t) * t
        else:
            y = np.linalg.solve(A, np.array([n1 @ p1, n2 @ p2, t @ q]))
        moved = float(np.linalg.norm(y - x))
        if moved > 4 * size:
            raise BrepError("An intersection curve could not be followed.")
        x = y
        if moved < 1e-13 * max(size, 1e-3):
            break
    return x


def halfway(s1, s2, a, b, g, size):
    """A point of the curve where two surfaces meet, about half way between two others."""
    along = (b - a) / size
    if isinstance(s2, Rim) and s2.support is s1:
        s1, s2 = s2, s1
    if isinstance(s1, Rim) and s1.support is s2:
        c = s1.c
        ta, tb = c.nearest(a), c.nearest(b)
        if c.period and abs(tb - ta) > 0.5 * c.period:
            tb += c.period if tb < ta else -c.period
        if tb != ta:
            m = s2.foot(c.eval(0.5 * (ta + tb)))[0]
            if float(np.linalg.norm(m - a)) < 2 * size and float(np.linalg.norm(m - b)) < 2 * size:
                return m
    try:
        return meet(s1, s2, g, g, along, size)
    except BrepError:
        mid = 0.5 * (a + b)
        return meet(s1, s2, mid, mid, along, size)


def trace(s1, s2, pts, tol, closed=False, limit=3000):
    """Points along the curve where two surfaces meet, close enough that a cubic through them stays within tol. The points
    given lie on the curve, in order."""
    pts = [np.asarray(p, dtype=float) for p in pts]
    settled = [False] * (len(pts) - 1)
    for _ in range(12):
        if all(settled) or len(pts) > limit:
            break
        fit = cubic(pts, closed)
        out, marks = [pts[0]], []
        for k in range(len(pts) - 1):
            a, b = pts[k], pts[k + 1]
            size = float(np.linalg.norm(b - a))
            if not settled[k] and size > 40 * tol:
                g = bezier_mid(fit, k)
                m = halfway(s1, s2, a, b, g, size)
                if apart(fit, k, m) > tol:
                    out += [m, b]
                    marks += [False, False]
                    continue
            out.append(b)
            marks.append(True)
        pts, settled = out, marks
    return pts


def apart(fit, k, m):
    """How far a point lies from one span of a cubic, measured across it near the middle."""
    C = fit[1][3 * k : 3 * k + 4]
    t = 0.5
    for _ in range(4):
        p, d = bezier(C, t)
        dd = float(d @ d)
        if dd < 1e-300:
            break
        t = min(1.0, max(0.0, t + float((m - p) @ d) / dd))
    return float(np.linalg.norm(m - bezier(C, t)[0]))


def bezier(C, t):
    u = 1.0 - t
    return u * u * u * C[0] + 3 * u * u * t * C[1] + 3 * u * t * t * C[2] + t * t * t * C[3], 3 * (u * u * (C[1] - C[0]) + 2 * u * t * (C[2] - C[1]) + t * t * (C[3] - C[2]))


def cubic(pts, closed=False):
    """Knots and the poles of a piecewise cubic through points, tangents from neighbouring points."""
    P = np.asarray(pts, dtype=float)
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
    if closed and len(P) > 4:
        n = len(P) - 1
        w = 2 if n < 5 else 3
        L = s[-1]
        Q = np.concatenate([P[n - w:n], P, P[1:w + 1]])
        q = np.concatenate([s[n - w:n] - L, s, s[1:w + 1] + L])
        D = acis._node_d(q, Q)[w:w + len(P)]
        D[-1] = D[0] = 0.5 * (D[0] + D[-1])
    else:
        D = acis._node_d(s, P)
    return s, acis._hermite_ctrl(s, P, D)


def bezier_mid(fit, k):
    C = fit[1]
    return (C[3 * k] + 3 * C[3 * k + 1] + 3 * C[3 * k + 2] + C[3 * k + 3]) / 8.0
