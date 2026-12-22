import math

import numpy as np


class BrepError(Exception):
    pass


class Geo:
    """A curve or a surface: a kind and its numbers. The kinds and their fields are listed in KINDS."""

    __slots__ = ("kind", "a")

    def __init__(self, kind, **a):
        self.kind = kind
        self.a = a

    def __getitem__(self, k):
        return self.a[k]

    def get(self, k, default=None):
        return self.a.get(k, default)


KINDS = {
    "line": "p d",
    "circle": "p z x r",
    "ellipse": "p z x r r2",
    "bspline": "deg poles weights knots mults",
    "plane": "p z x",
    "cylinder": "p z x r",
    "cone": "p z x r half",
    "sphere": "p z x r",
    "torus": "p z x r r2",
    "patch": "du dv poles weights ku mu kv mv",
    "extrusion": "curve d",
    "revolution": "curve p z",
    "offset": "surface dist",
}


class Vertex:
    __slots__ = ("p",)

    def __init__(self, p):
        self.p = np.asarray(p, dtype=float)


class Edge:
    __slots__ = ("v0", "v1", "curve", "same", "rgb")

    def __init__(self, v0, v1, curve, same=True):
        self.v0, self.v1, self.curve, self.same = v0, v1, curve, same
        self.rgb = None


class Loop:
    """An ordered ring of (edge, forward) pairs, or a single vertex where the face meets a point."""

    __slots__ = ("edges", "vertex")

    def __init__(self, edges, vertex=None):
        self.edges, self.vertex = edges, vertex


class Face:
    __slots__ = ("surface", "same", "loops", "rgb", "name")

    def __init__(self, surface, same, loops, rgb=None, name=""):
        self.surface, self.same, self.loops, self.rgb, self.name = surface, same, loops, rgb, name


class Shell:
    __slots__ = ("faces", "closed")

    def __init__(self, faces, closed=True):
        self.faces, self.closed = faces, closed


class Body:
    """Lengths are millimetres. Each lump is a list of closed shells, the outer one first; sheets are open shells."""

    __slots__ = ("name", "lumps", "sheets", "wires", "rgb", "layer", "extra")

    def __init__(self, name="", lumps=None, sheets=None, wires=None, rgb=None, layer=""):
        self.name = name
        self.lumps = lumps or []
        self.sheets = sheets or []
        self.wires = wires or []
        self.rgb = rgb
        self.layer = layer
        self.extra = {}

    def shells(self):
        for lump in self.lumps:
            yield from lump
        yield from self.sheets

    def faces(self):
        for s in self.shells():
            yield from s.faces


class Node:
    """One entry of a product tree: a set of bodies, placed children, or both. The matrix is 3 rows of 4, in millimetres."""

    __slots__ = ("name", "bodies", "children", "matrix", "key", "hidden", "file", "config")

    def __init__(self, name, bodies=None, children=None, matrix=None, key=None):
        self.name = name
        self.bodies = bodies or []
        self.children = children or []
        self.matrix = matrix
        self.key = key
        self.hidden = False
        self.file = self.config = ""


def vec(*v):
    return np.array(v, dtype=float)


def unit(v):
    v = np.asarray(v, dtype=float)
    n = float(np.linalg.norm(v))
    if not n > 1e-300 or not math.isfinite(n):
        raise BrepError("A direction has no length.")
    return v / n


def perp(z):
    a = vec(1, 0, 0) if abs(z[0]) < 0.9 else vec(0, 1, 0)
    return unit(np.cross(z, a))


def across(z, x):
    """x made square to z; any square direction when x is missing or runs along z."""
    z = unit(z)
    if x is not None:
        x = np.asarray(x, dtype=float)
        y = x - (x @ z) * z
        if float(np.linalg.norm(y)) > 1e-9:
            return unit(y)
    return perp(z)


def flat_knots(knots, mults):
    return np.repeat(np.asarray(knots, dtype=float), np.asarray(mults, dtype=int))


def packed_knots(flat):
    ks, ms = [], []
    for k in flat:
        if ks and k == ks[-1]:
            ms[-1] += 1
        else:
            ks.append(float(k))
            ms.append(1)
    return ks, ms


def _insert(P, U, deg, u, times):
    """Boehm's knot insertion along the first axis of P (homogeneous poles)."""
    for _ in range(times):
        k = int(np.searchsorted(U, u, side="right")) - 1
        k = min(max(k, deg), len(P) - 1)
        Q = np.empty((len(P) + 1,) + P.shape[1:])
        Q[: k - deg + 1] = P[: k - deg + 1]
        Q[k + 1 :] = P[k:]
        for i in range(k - deg + 1, k + 1):
            span = U[i + deg] - U[i]
            t = (u - U[i]) / span if span > 0 else 1.0
            Q[i] = (1 - t) * P[i - 1] + t * P[i]
        U = np.insert(U, k + 1, u)
        P = Q
    return P, U


def clamp_axis(P, U, deg):
    """The same spline with full multiplicity at both ends of its valid range."""
    U = np.asarray(U, dtype=float)
    n = len(P)
    if len(U) != n + deg + 1 or np.any(np.diff(U) < 0):
        raise BrepError("A spline has knots that do not fit its poles.")
    a, b = U[deg], U[n]
    if not b > a:
        raise BrepError("A spline has an empty range.")
    if U[0] != a:
        have = int(np.sum(U == a))
        P, U = _insert(P, U, deg, a, max(0, deg - have))
        first = int(np.searchsorted(U, a, side="right")) - deg
        P, U = P[first - 1 :], U[first - 1 :].copy()
        U[0] = a
    n = len(P)
    if U[-1] != b:
        have = int(np.sum(U == b))
        P, U = _insert(P, U, deg, b, max(0, deg - have))
        last = int(np.searchsorted(U, b, side="left"))
        P, U = P[:last], U[: last + deg + 1].copy()
        U[-1] = b
    return P, U


def homogeneous(poles, weights):
    P = np.asarray(poles, dtype=float)
    if weights is None:
        return P
    W = np.asarray(weights, dtype=float)[..., None]
    return np.concatenate([P * W, W], axis=-1)


def cartesian(H, rational):
    if not rational:
        return H, None
    W = H[..., -1]
    if np.any(~np.isfinite(W)) or np.any(W <= 0):
        raise BrepError("A spline has a weight that is zero or negative.")
    return H[..., :-1] / W[..., None], W


def _finite(a, limit=1e9):
    a = np.asarray(a, dtype=float)
    if not np.all(np.isfinite(a)) or (a.size and float(np.abs(a).max()) > limit):
        raise BrepError("The geometry holds numbers out of range.")
    return a


def bspline(deg, poles, weights, flat):
    if not 1 <= deg <= 25:
        raise BrepError("A spline has a degree out of range.")
    H, U = clamp_axis(homogeneous(_finite(poles), weights), flat, deg)
    P, W = cartesian(H, weights is not None)
    if W is not None and float(W.max() - W.min()) <= 1e-12 * float(W.max()):
        W = None
    ks, ms = packed_knots(U)
    return Geo("bspline", deg=deg, poles=P, weights=W, knots=ks, mults=ms)


def patch(du, dv, poles, weights, fu, fv):
    if not (1 <= du <= 25 and 1 <= dv <= 25):
        raise BrepError("A spline has a degree out of range.")
    H, U = clamp_axis(homogeneous(_finite(poles), weights), fu, du)
    H, V = clamp_axis(np.swapaxes(H, 0, 1), fv, dv)
    P, W = cartesian(np.swapaxes(H, 0, 1), weights is not None)
    if W is not None and float(W.max() - W.min()) <= 1e-12 * float(W.max()):
        W = None
    ku, mu = packed_knots(U)
    kv, mv = packed_knots(V)
    return Geo("patch", du=du, dv=dv, poles=P, weights=W, ku=ku, mu=mu, kv=kv, mv=mv)


def segment(g, a, b):
    """The part of a clamped spline curve from a to b. A closed curve may run over its seam: then b is not above a."""
    deg = g["deg"]
    U = flat_knots(g["knots"], g["mults"])
    H = homogeneous(g["poles"], g["weights"])
    lo, hi = U[0], U[-1]
    eps = 1e-10 * (hi - lo)

    def cut(x, y):
        P, K = H, U
        for t in (x, y):
            t = min(max(t, lo), hi)
            near = K[int(np.argmin(np.abs(K - t)))]
            t = near if abs(near - t) <= eps else t
            if lo < t < hi:
                P, K = _insert(P, K, deg, t, max(0, deg - int(np.sum(K == t))))
        x, y = (K[int(np.argmin(np.abs(K - t)))] for t in (x, y))
        i = int(np.searchsorted(K, x, side="right")) - deg - 1
        j = int(np.searchsorted(K, y, side="left"))
        inner = [k for k in K if x < k < y]
        return P[i : j], np.concatenate([[x] * (deg + 1), inner, [y] * (deg + 1)])

    if b > a + eps:
        P, K = cut(a, b)
    else:
        if hi - a <= eps:
            P, K = cut(lo, b)
        elif b - lo <= eps:
            P, K = cut(a, hi)
        else:
            P, K = cut(a, hi)
            Q, L = cut(lo, b)
            P = np.concatenate([P, Q[1:]])
            K = np.concatenate([K[:-1], L[deg + 1 :] + (hi - lo)])
    C, W = cartesian(P, g["weights"] is not None)
    ks, ms = packed_knots(K)
    return Geo("bspline", deg=deg, poles=C, weights=W, knots=ks, mults=ms)


LENGTHS = ("r", "r2", "dist")
PLACES = ("p", "poles")


def scaled(g, k):
    """The same curve or surface with every length times k. Directions, angles, weights and knots stay."""
    out = {}
    for name, v in g.a.items():
        if name in LENGTHS:
            out[name] = v * k
        elif name in PLACES:
            out[name] = np.asarray(v, dtype=float) * k
        elif isinstance(v, Geo):
            out[name] = scaled(v, k)
        else:
            out[name] = v
    return Geo(g.kind, **out)
