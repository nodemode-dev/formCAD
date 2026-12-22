"""Points on the surfaces and curves of Revit's stored pictures. Lengths are feet."""

import math

import numpy as np


def vec(v) -> np.ndarray:
    return np.asarray(v, dtype=np.float64)


def hermite(t, params, pts, tans):
    i = np.clip(np.searchsorted(params, t, side="right") - 1, 0, len(params) - 2)
    h = params[i + 1] - params[i]
    h = np.where(h == 0, 1.0, h)
    s = ((t - params[i]) / h)[:, None]
    h = h[:, None]
    return ((2 * s ** 3 - 3 * s ** 2 + 1) * pts[i] + (s ** 3 - 2 * s ** 2 + s) * h * tans[i]
            + (-2 * s ** 3 + 3 * s ** 2) * pts[i + 1] + (s ** 3 - s ** 2) * h * tans[i + 1])


def nurbs(t, degree, knots, poles, weights):
    n = len(poles)
    k = np.clip(np.searchsorted(knots, t, side="right") - 1, degree, n - 1)
    hom = np.concatenate([poles * weights[:, None], weights[:, None]], axis=1)
    d = hom[k[:, None] - degree + np.arange(degree + 1)[None, :]].copy()
    for r in range(1, degree + 1):
        for j in range(degree, r - 1, -1):
            lo = knots[k - degree + j]
            hi = knots[k + 1 + j - r]
            w = np.where(hi > lo, (t - lo) / np.where(hi > lo, hi - lo, 1.0), 0.0)[:, None]
            d[:, j] = (1 - w) * d[:, j - 1] + w * d[:, j]
    return d[:, degree, :3] / d[:, degree, 3:4]


def curve(c, t) -> np.ndarray:
    t = np.asarray(t, dtype=np.float64)
    k = c.kind
    if k == "GLine":
        return vec(c["m_origin"]) + t[:, None] * vec(c["m_dirVec"])
    if k == "GArc":
        return vec(c["m_center"]) + c["m_radius"] * (np.cos(t)[:, None] * vec(c["m_xVec"]) + np.sin(t)[:, None] * vec(c["m_yVec"]))
    if k == "GEllipse":
        return vec(c["m_center"]) + c["m_xLen"] * np.cos(t)[:, None] * vec(c["m_xVec"]) + c["m_yLen"] * np.sin(t)[:, None] * vec(c["m_yVec"])
    if k == "GHermiteSpline":
        nodes = c["m_NodeArray"]
        if len(nodes) > 1:
            return hermite(t, vec([n["m_iParametr"] for n in nodes]), vec([n["m_iPoint"] for n in nodes]), vec([n["m_iTangent"] for n in nodes]))
    if k == "GNurbSpline":
        w = c["m_ctrlPoints"]
        if len(c["m_Knots"]) == len(w) + c["m_Degree"] + 1 and 1 <= c["m_Degree"] < len(w):
            return nurbs(t, c["m_Degree"], vec(c["m_Knots"]), vec([p["m_Point"] for p in w]), vec([p["m_w"] for p in w]))
    raise ValueError("a curve of kind %s" % k)


def along(c, share):
    """A share from 0 to 1 as the curve's own parameter."""
    a, b = c["m_endParams"]
    return a + share * (b - a)


def surface(s, uv) -> np.ndarray:
    u, v = uv[:, 0], uv[:, 1]
    k = s.kind
    if k == "Plane":
        return vec(s["m_origin"]) + u[:, None] * vec(s["m_xVec"]) + v[:, None] * vec(s["m_yVec"])
    if k in ("CylSurf", "ConeSurf", "SurfRev"):
        c, x, y, z = (vec(s[n]) for n in ("m_center", "m_xVec", "m_yVec", "m_zVec"))
        out = np.cos(u)[:, None] * x + np.sin(u)[:, None] * y
        if k == "CylSurf":
            return c + s["m_radius"] * out + v[:, None] * z
        if k == "ConeSurf":
            return c + (v * math.sin(s["m_halfAngle"]))[:, None] * out + (v * math.cos(s["m_halfAngle"]))[:, None] * z
        p = curve(s["m_pProfileCurve"], v)
        return c + p[:, 0:1] * out + p[:, 2:3] * z
    if k == "RuledSurf":
        a = curve(s["m_pProfileCurve1"], along(s["m_pProfileCurve1"], u)) if s.get("m_pProfileCurve1") else np.repeat(vec(s["m_Point1"])[None, :], len(u), 0)
        b = curve(s["m_pProfileCurve2"], along(s["m_pProfileCurve2"], u)) if s.get("m_pProfileCurve2") else np.repeat(vec(s["m_Point2"])[None, :], len(u), 0)
        return a + v[:, None] * (b - a)
    if k == "HermiteSurf":
        return patch(s, u, v)
    raise ValueError("a surface of kind %s" % k)


def patch(s, u, v) -> np.ndarray:
    """A surface through a net of points with slopes and twists."""
    us, vs = vec(s["m_uParams"]), vec(s["m_vParams"])
    nodes = s["m_NodeArray"]
    if len(nodes) != len(us) * len(vs) or len(us) < 2 or len(vs) < 2:
        raise ValueError("a surface net of an odd size")
    shape = (len(vs), len(us), 3)
    p, du, dv, tw = (vec([f(n) for n in nodes]).reshape(shape).transpose(1, 0, 2) for f in (lambda n: n["m_iPoint"], lambda n: n["m_iTangent"][0], lambda n: n["m_iTangent"][1], lambda n: n["m_iMixedDer"]))

    def basis(t, at):
        i = np.clip(np.searchsorted(at, t, side="right") - 1, 0, len(at) - 2)
        h = at[i + 1] - at[i]
        x = (t - at[i]) / h
        return i, np.stack([2 * x ** 3 - 3 * x ** 2 + 1, -2 * x ** 3 + 3 * x ** 2], 1), np.stack([(x ** 3 - 2 * x ** 2 + x) * h, (x ** 3 - x ** 2) * h], 1)

    i, a, ad = basis(u, us)
    j, b, bd = basis(v, vs)
    out = np.zeros((len(u), 3))
    for m in (0, 1):
        for n in (0, 1):
            at = (i + m, j + n)
            out += (a[:, m] * b[:, n])[:, None] * p[at] + (ad[:, m] * b[:, n])[:, None] * du[at] + (a[:, m] * bd[:, n])[:, None] * dv[at] + (ad[:, m] * bd[:, n])[:, None] * tw[at]
    return out
