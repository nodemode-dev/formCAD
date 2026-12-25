import math

import numpy as np

from .errors import SolverFault

TAU = 2.0 * math.pi

GEOMETRIC = (
    "coincident", "collinear", "concentric", "fix", "parallel", "perpendicular",
    "horizontal", "vertical", "tangent", "smooth", "symmetric", "equal", "midpoint", "block", "regular", "centre",
)


class SplineMeta:
    __slots__ = ("p", "knots", "w", "uniq", "nc", "periodic", "lo", "hi")

    def __init__(self, p, knots, w, uniq, nc, periodic):
        self.p = p
        self.knots = knots
        self.w = w
        self.uniq = uniq
        self.nc = nc
        self.periodic = periodic
        self.lo = knots[p]
        self.hi = knots[nc]


def _span(m, u):
    U = m.knots
    n = m.nc - 1
    if u >= U[n + 1]:
        return n
    if u <= U[m.p]:
        return m.p
    lo, hi = m.p, n + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if u < U[mid]:
            hi = mid
        else:
            lo = mid
    return lo


def _spline_at(x, o, m, u, deriv):
    p, U = m.p, m.knots
    s = _span(m, u)
    N = [0.0] * (p + 1)
    D = [0.0] * (p + 1)
    left = [0.0] * (p + 1)
    right = [0.0] * (p + 1)
    N[0] = 1.0
    for j in range(1, p + 1):
        left[j] = u - U[s + 1 - j]
        right[j] = U[s + j] - u
        saved = 0.0
        if j == p and deriv:
            for r in range(p):
                den = U[s + r + 1] - U[s + r + 1 - p]
                f = p * N[r] / den if den else 0.0
                D[r] -= f
                D[r + 1] += f
        for r in range(j):
            den = right[r + 1] + left[j - r]
            t = N[r] / den if den else 0.0
            N[r] = saved + right[r + 1] * t
            saved = left[j - r] * t
        N[j] = saved
    ax = ay = aw = dx = dy = dw = 0.0
    for j in range(p + 1):
        i = (s - p + j) % m.uniq
        wt = m.w[s - p + j] if m.w else 1.0
        cx, cy = x[o + 2 * i], x[o + 2 * i + 1]
        ax += N[j] * wt * cx
        ay += N[j] * wt * cy
        aw += N[j] * wt
        dx += D[j] * wt * cx
        dy += D[j] * wt * cy
        dw += D[j] * wt
    if aw == 0.0:
        aw = 1.0
    px, py = ax / aw, ay / aw
    return px, py, (dx - dw * px) / aw, (dy - dw * py) / aw


def spline_point(x, o, m, u):
    if m.periodic:
        span = m.hi - m.lo
        return _spline_at(x, o, m, m.lo + (u - m.lo) % span, False)[:2]
    if u < m.lo or u > m.hi:
        b = m.lo if u < m.lo else m.hi
        px, py, tx, ty = _spline_at(x, o, m, b, True)
        return px + tx * (u - b), py + ty * (u - b)
    return _spline_at(x, o, m, u, False)[:2]


def spline_project(x, o, m, q):
    span = m.hi - m.lo
    n = max(16, 24 * (m.nc - m.p))
    best, bu = None, m.lo
    for k in range(n + 1):
        u = m.lo + span * k / n
        px, py = spline_point(x, o, m, u)
        d = (px - q[0]) ** 2 + (py - q[1]) ** 2
        if best is None or d < best:
            best, bu = d, u
    for _ in range(20):
        px, py, tx, ty = _spline_at(x, o, m, min(max(bu, m.lo), m.hi), True)
        g = tx * tx + ty * ty
        if g < 1e-24:
            break
        step = ((q[0] - px) * tx + (q[1] - py) * ty) / g
        bu = min(max(bu + step, m.lo), m.hi)
        if abs(step) < 1e-14 * max(1.0, span):
            break
    return bu
DIMENSIONAL = ("distance", "hdistance", "vdistance", "angle", "radius", "diameter")
PREFIX = {"distance": "d", "hdistance": "d", "vdistance": "d", "angle": "ang", "radius": "rad", "diameter": "dia"}


def split_ref(sk, ref):
    if isinstance(ref, (tuple, list)):
        eid, part = ref[0], str(ref[1])
    else:
        eid, part = ref, "whole"
    ent = sk.ents.get(eid)
    if ent is None:
        raise SolverFault("unknown entity %s" % (eid,))
    return ent, part


def pointlike(ent, part):
    return ent.kind == "point" or part != "whole"


def point_fn(ent, part):
    o = ent.off
    k = ent.kind
    if k == "point" and part in ("whole", "point"):
        return (lambda x: (x[o], x[o + 1])), [o, o + 1]
    if k == "line":
        if part == "start":
            return (lambda x: (x[o], x[o + 1])), [o, o + 1]
        if part == "end":
            return (lambda x: (x[o + 2], x[o + 3])), [o + 2, o + 3]
        if part == "mid":
            return (lambda x: (0.5 * (x[o] + x[o + 2]), 0.5 * (x[o + 1] + x[o + 3]))), [o, o + 1, o + 2, o + 3]
    if k in ("circle", "arc", "ellipse") and part == "center":
        return (lambda x: (x[o], x[o + 1])), [o, o + 1]
    if k == "arc":
        if part == "start":
            return (lambda x: (x[o] + x[o + 2] * math.cos(x[o + 3]), x[o + 1] + x[o + 2] * math.sin(x[o + 3]))), [o, o + 1, o + 2, o + 3]
        if part == "end":
            return (lambda x: (x[o] + x[o + 2] * math.cos(x[o + 4]), x[o + 1] + x[o + 2] * math.sin(x[o + 4]))), [o, o + 1, o + 2, o + 4]
        if part == "mid":
            def mid(x):
                a = x[o + 3] + 0.5 * ((x[o + 4] - x[o + 3]) % TAU)
                return x[o] + x[o + 2] * math.cos(a), x[o + 1] + x[o + 2] * math.sin(a)
            return mid, [o, o + 1, o + 2, o + 3, o + 4]
    if k == "ellipse":
        if part == "major":
            return (lambda x: (x[o] + x[o + 2], x[o + 1] + x[o + 3])), [o, o + 1, o + 2, o + 3]
        if ent.n == 7 and part in ("start", "end"):
            t = 5 if part == "start" else 6

            def ep(x):
                c = math.cos(x[o + t])
                s = math.sin(x[o + t]) * x[o + 4]
                return x[o] + c * x[o + 2] - s * x[o + 3], x[o + 1] + c * x[o + 3] + s * x[o + 2]
            return ep, [o, o + 1, o + 2, o + 3, o + 4, o + t]
    if k == "spline" and part in ("start", "end") and not ent.meta.periodic:
        m = ent.meta
        u = m.lo if part == "start" else m.hi
        s = _span(m, u)
        idx = sorted({o + 2 * ((s - m.p + j) % m.uniq) + c for j in range(m.p + 1) for c in (0, 1)})
        return (lambda x: spline_point(x, o, m, u)), idx
    raise SolverFault("%s has no reference '%s'" % (ent.kind, part))


def line_fn(ent):
    o = ent.off
    return (lambda x: (x[o], x[o + 1], x[o + 2], x[o + 3])), [o, o + 1, o + 2, o + 3]


def _dir(x, o):
    dx = x[o + 2] - x[o]
    dy = x[o + 3] - x[o + 1]
    L = math.hypot(dx, dy)
    if L < 1e-12:
        L = 1e-12
    return dx, dy, L


def signed_line_dist(x, o, px, py):
    dx, dy, L = _dir(x, o)
    return (dx * (py - x[o + 1]) - dy * (px - x[o])) / L


def on_curve(ent):
    o = ent.off
    k = ent.kind
    if k == "line":
        return (lambda x, px, py: signed_line_dist(x, o, px, py)), [o, o + 1, o + 2, o + 3]
    if k in ("circle", "arc"):
        return (lambda x, px, py: math.hypot(px - x[o], py - x[o + 1]) - x[o + 2]), [o, o + 1, o + 2]

    if k == "ellipse":
        def ell(x, px, py):
            a = math.hypot(x[o + 2], x[o + 3])
            a = max(a, 1e-12)
            b = max(a * x[o + 4], 1e-12)
            e1x, e1y = x[o + 2] / a, x[o + 3] / a
            u = (px - x[o]) * e1x + (py - x[o + 1]) * e1y
            v = -(px - x[o]) * e1y + (py - x[o + 1]) * e1x
            return (math.sqrt((u / a) ** 2 + (v / b) ** 2) - 1.0) * a
        return ell, [o, o + 1, o + 2, o + 3, o + 4]
    raise SolverFault("cannot place a point on %s" % k)


def _sign(v):
    return -1.0 if v < 0 else 1.0


def _wrap(a):
    return math.atan2(math.sin(a), math.cos(a))


def _need(refs, n, kind):
    if len(refs) != n:
        raise SolverFault("%s expects %d reference(s)" % (kind, n))


def _kind_of(ent, part):
    return "point" if pointlike(ent, part) else ent.kind


def _expand_line(sk, refs):
    if len(refs) == 1:
        ent, part = split_ref(sk, refs[0])
        if ent.kind == "line" and part == "whole":
            return [(ent.id, "start"), (ent.id, "end")]
    return refs


def _met(sk, ea, eb):
    """The end (of ea, of eb) where the two are held together, or None. A tangency there is a right angle to the radius."""
    pair = sk.joints.get((ea.id, eb.id))
    if pair is not None:
        return pair
    pair = sk.joints.get((eb.id, ea.id))
    return None if pair is None else (pair[1], pair[0])


def _joint_tangent(ea, eb, met, touch):
    pa, pb = met
    if ea.kind == "line":
        lo, c = ea.off, eb.off
        touch(ea, [lo, lo + 1, lo + 2, lo + 3])
        touch(eb, [c, c + 1])
        if pa != "whole":
            at = lo if pa == "start" else lo + 2

            def fn(x):
                dx, dy, L = _dir(x, lo)
                return np.array([(dx * (x[at] - x[c]) + dy * (x[at + 1] - x[c + 1])) / L])
            return fn
        k = c + (3 if pb == "start" else 4)
        touch(eb, [c + 2, k])

        def fn(x):
            dx, dy, L = _dir(x, lo)
            return np.array([x[c + 2] * (dx * math.cos(x[k]) + dy * math.sin(x[k])) / L])
        return fn
    if pa == "whole":
        ea, eb, pa = eb, ea, pb
    a, b = ea.off, eb.off
    k = a + (3 if pa == "start" else 4)
    touch(ea, [a, a + 1, k])
    touch(eb, [b, b + 1])
    return lambda x: np.array([math.cos(x[k]) * (x[a + 1] - x[b + 1]) - math.sin(x[k]) * (x[a] - x[b])])


def _block(sk, refs, x0, ctx, touch):
    pts, scal, angs, vecs = [], [], [], []
    for ref in refs:
        ent, part = split_ref(sk, ref)
        if part != "whole":
            raise SolverFault("A block holds whole objects")
        o, k = ent.off, ent.kind
        touch(ent, list(range(o, o + ent.n)))
        if k == "point":
            pts.append(o)
        elif k == "line":
            pts += [o, o + 2]
        elif k == "circle":
            pts.append(o)
            scal.append(o + 2)
        elif k == "arc":
            pts.append(o)
            scal.append(o + 2)
            angs += [o + 3, o + 4]
        elif k == "ellipse":
            pts.append(o)
            vecs.append(o + 2)
            scal += list(range(o + 4, o + ent.n))
        elif k == "spline":
            pts += [o + 2 * i for i in range(ent.n // 2)]
        else:
            raise SolverFault("A block cannot hold %s" % k)
    if len(pts) < 2:
        raise SolverFault("A block needs at least two points")
    a = pts[0]
    b = next((p for p in pts[1:] if math.hypot(x0[p] - x0[a], x0[p + 1] - x0[a + 1]) > 1e-9), None)
    if b is None:
        raise SolverFault("A block needs two separate points")

    def frame(x):
        dx, dy = x[b] - x[a], x[b + 1] - x[a + 1]
        L = math.hypot(dx, dy) or 1e-12
        return dx / L, dy / L, L

    if "block" not in ctx:
        c, s, L = frame(x0)
        loc = [[float((x0[p] - x0[a]) * c + (x0[p + 1] - x0[a + 1]) * s), float(-(x0[p] - x0[a]) * s + (x0[p + 1] - x0[a + 1]) * c)] for p in pts if p not in (a, b)]
        ctx["block"] = {"L": float(L), "loc": loc, "scal": [float(x0[i]) for i in scal], "ang": [float(x0[i] - math.atan2(s, c)) for i in angs],
                        "vec": [[float(x0[v] * c + x0[v + 1] * s), float(-x0[v] * s + x0[v + 1] * c)] for v in vecs]}
    B = ctx["block"]
    others = [p for p in pts if p not in (a, b)]
    if len(B["loc"]) != len(others) or len(B["scal"]) != len(scal) or len(B["ang"]) != len(angs) or len(B["vec"]) != len(vecs):
        raise SolverFault("The block's objects changed")

    def fn(x):
        c, s, L = frame(x)
        th = math.atan2(s, c)
        out = [L - B["L"]]
        for p, (u, v) in zip(others, B["loc"]):
            dx, dy = x[p] - x[a], x[p + 1] - x[a + 1]
            out += [dx * c + dy * s - u, -dx * s + dy * c - v]
        out += [x[i] - v for i, v in zip(scal, B["scal"])]
        out += [_wrap(x[i] - th - v) for i, v in zip(angs, B["ang"])]
        for vi, (u, v) in zip(vecs, B["vec"]):
            out += [x[vi] * c + x[vi + 1] * s - u, -x[vi] * s + x[vi + 1] * c - v]
        return np.array(out)

    return fn, 1 + 2 * len(others) + len(scal) + len(angs) + 2 * len(vecs)


def build(sk, kind, refs, value, ctx):
    x0 = sk._x
    ents = []
    vars_ = []

    def touch(ent, idx):
        if ent.id not in ents:
            ents.append(ent.id)
        vars_.extend(idx)

    def pt(ref):
        ent, part = split_ref(sk, ref)
        if not pointlike(ent, part):
            raise SolverFault("%s needs a point reference" % kind)
        f, idx = point_fn(ent, part)
        touch(ent, idx)
        return f

    def lin(ref):
        ent, part = split_ref(sk, ref)
        if ent.kind != "line" or part != "whole":
            raise SolverFault("%s needs a line" % kind)
        f, idx = line_fn(ent)
        touch(ent, idx)
        return ent.off

    def crv(ref):
        ent, part = split_ref(sk, ref)
        if ent.kind not in ("circle", "arc", "ellipse") or part != "whole":
            raise SolverFault("%s needs a circle, arc or ellipse" % kind)
        touch(ent, [ent.off, ent.off + 1])
        return ent

    if kind in DIMENSIONAL and value is None:
        raise SolverFault("%s needs a value" % kind)

    if kind == "block":
        fn, rows = _block(sk, refs, x0, ctx, touch)
        return fn, sorted(set(vars_)), rows, ents

    if kind == "coincident":
        _need(refs, 2, kind)
        ea, pa = split_ref(sk, refs[0])
        eb, pb = split_ref(sk, refs[1])
        if pointlike(ea, pa) and pointlike(eb, pb):
            fa, fb = pt(refs[0]), pt(refs[1])
            fn = lambda x: np.array([fb(x)[0] - fa(x)[0], fb(x)[1] - fa(x)[1]])
            rows = 2
        elif pointlike(ea, pa) or pointlike(eb, pb):
            pref, cref = (refs[0], refs[1]) if pointlike(ea, pa) else (refs[1], refs[0])
            fp = pt(pref)
            cent, cpart = split_ref(sk, cref)
            if cpart != "whole":
                raise SolverFault("coincident needs a point and a curve")
            if cent.kind == "spline":
                m, so = cent.meta, cent.off
                aux = sk.aux_param(spline_project(x0, so, m, fp(x0)))
                ui = aux.off
                touch(cent, list(range(so, so + cent.n)))
                touch(aux, [ui])

                def fn(x):
                    px, py = fp(x)
                    sx, sy = spline_point(x, so, m, x[ui])
                    return np.array([sx - px, sy - py])
                rows = 2
            else:
                fc, idx = on_curve(cent)
                touch(cent, idx)
                fn = lambda x: np.array([fc(x, *fp(x))])
                rows = 1
        else:
            raise SolverFault("coincident needs at least one point")
    elif kind == "midpoint":
        _need(refs, 2, kind)
        ea, pa = split_ref(sk, refs[0])
        pref, cref = (refs[1], refs[0]) if not pointlike(ea, pa) else (refs[0], refs[1])
        cent, cpart = split_ref(sk, cref)
        if cent.kind not in ("line", "arc") or cpart != "whole":
            raise SolverFault("midpoint needs a point and a line or arc")
        fp = pt(pref)
        if any(e == cent.id for e in ents) and split_ref(sk, pref)[1] in ("start", "end"):
            raise SolverFault("an end of a line or arc cannot be its own midpoint")
        fm = pt((cent.id, "mid"))
        fn = lambda x: np.array([fp(x)[0] - fm(x)[0], fp(x)[1] - fm(x)[1]])
        rows = 2
    elif kind == "collinear":
        _need(refs, 2, kind)
        a, b = lin(refs[0]), lin(refs[1])

        def fn(x):
            d1x, d1y, L1 = _dir(x, a)
            d2x, d2y, L2 = _dir(x, b)
            return np.array([(d1x * d2y - d1y * d2x) / (L1 * L2), signed_line_dist(x, a, x[b], x[b + 1])])
        rows = 2
    elif kind == "concentric":
        _need(refs, 2, kind)
        a, b = crv(refs[0]).off, crv(refs[1]).off
        fn = lambda x: np.array([x[b] - x[a], x[b + 1] - x[a + 1]])
        rows = 2
    elif kind == "fix":
        _need(refs, 1, kind)
        ent, part = split_ref(sk, refs[0])
        if pointlike(ent, part):
            f = pt(refs[0])
            px, py = ctx["pt"] if "pt" in ctx else f(x0)
            ctx["pt"] = [float(px), float(py)]
            fn = lambda x: np.array([f(x)[0] - px, f(x)[1] - py])
            rows = 2
        else:
            idx = list(range(ent.off, ent.off + ent.n))
            touch(ent, idx)
            base = np.array(ctx["base"], dtype=float) if "base" in ctx else np.array([x0[i] for i in idx], dtype=float)
            ctx["base"] = [float(v) for v in base]
            fn = lambda x: x[idx] - base
            rows = len(idx)
    elif kind in ("parallel", "perpendicular"):
        _need(refs, 2, kind)
        a, b = lin(refs[0]), lin(refs[1])
        if kind == "parallel":
            def fn(x):
                d1x, d1y, L1 = _dir(x, a)
                d2x, d2y, L2 = _dir(x, b)
                return np.array([(d1x * d2y - d1y * d2x) / (L1 * L2)])
        else:
            def fn(x):
                d1x, d1y, L1 = _dir(x, a)
                d2x, d2y, L2 = _dir(x, b)
                return np.array([(d1x * d2x + d1y * d2y) / (L1 * L2)])
        rows = 1
    elif kind in ("horizontal", "vertical"):
        ax = 1 if kind == "horizontal" else 0
        if len(refs) == 1:
            ent, part = split_ref(sk, refs[0])
            if ent.kind == "line" and part == "whole":
                o = lin(refs[0])
                fn = lambda x: np.array([x[o + 2 + ax] - x[o + ax]])
            elif ent.kind == "ellipse" and part == "whole":
                touch(ent, [ent.off + 2, ent.off + 3])
                o = ent.off
                fn = lambda x: np.array([x[o + 2 + ax]])
            else:
                raise SolverFault("%s needs a line, an ellipse or two points" % kind)
        else:
            _need(refs, 2, kind)
            fa, fb = pt(refs[0]), pt(refs[1])
            fn = lambda x: np.array([fb(x)[ax] - fa(x)[ax]])
        rows = 1
    elif kind in ("tangent", "smooth"):
        _need(refs, 2, kind)
        ea, _ = split_ref(sk, refs[0])
        eb, _ = split_ref(sk, refs[1])
        if eb.kind == "line" and ea.kind != "line":
            ea, eb = eb, ea
        met = _met(sk, ea, eb) if ea.kind in ("line", "arc", "circle") and eb.kind in ("circle", "arc") else None
        if met is not None:
            fn = _joint_tangent(ea, eb, met, touch)
        elif ea.kind == "line" and eb.kind in ("circle", "arc"):
            lo = lin((ea.id, "whole"))
            ce = crv((eb.id, "whole"))
            c = ce.off
            touch(ce, [c + 2])
            if "s" not in ctx:
                ctx["s"] = _sign(signed_line_dist(x0, lo, x0[c], x0[c + 1]))
            s = ctx["s"]
            fn = lambda x: np.array([signed_line_dist(x, lo, x[c], x[c + 1]) - s * x[c + 2]])
        elif ea.kind == "line" and eb.kind == "ellipse":
            lo = lin((ea.id, "whole"))
            ee = crv((eb.id, "whole"))
            c = ee.off
            touch(ee, [c + 2, c + 3, c + 4])

            def support(x):
                dx, dy, L = _dir(x, lo)
                nx, ny = -dy / L, dx / L
                a = math.hypot(x[c + 2], x[c + 3])
                a = max(a, 1e-12)
                mn = nx * x[c + 2] + ny * x[c + 3]
                mp = (-nx * x[c + 3] + ny * x[c + 2]) / a
                return math.sqrt(mn * mn + (a * x[c + 4] * mp) ** 2)
            if "s" not in ctx:
                ctx["s"] = _sign(signed_line_dist(x0, lo, x0[c], x0[c + 1]))
            s = ctx["s"]
            fn = lambda x: np.array([signed_line_dist(x, lo, x[c], x[c + 1]) - s * support(x)])
        elif ea.kind in ("circle", "arc") and eb.kind in ("circle", "arc"):
            ca, cb = crv((ea.id, "whole")).off, crv((eb.id, "whole")).off
            touch(ea, [ca + 2])
            touch(eb, [cb + 2])
            if "mode" not in ctx:
                d = math.hypot(x0[cb] - x0[ca], x0[cb + 1] - x0[ca + 1])
                r1, r2 = x0[ca + 2], x0[cb + 2]
                if abs(d - (r1 + r2)) <= abs(d - abs(r1 - r2)):
                    ctx["mode"] = 0.0
                else:
                    ctx["mode"] = _sign(r1 - r2)
            mode = ctx["mode"]
            if mode == 0.0:
                fn = lambda x: np.array([math.hypot(x[cb] - x[ca], x[cb + 1] - x[ca + 1]) - (x[ca + 2] + x[cb + 2])])
            else:
                fn = lambda x: np.array([math.hypot(x[cb] - x[ca], x[cb + 1] - x[ca + 1]) - mode * (x[ca + 2] - x[cb + 2])])
        else:
            raise SolverFault("tangent is defined for line with circle, arc or ellipse, and for circle or arc pairs")
        rows = 1
    elif kind == "regular":
        n = len(refs)
        if n < 3:
            raise SolverFault("regular needs a closed shape of three or more straight sides")
        off = [lin(r) for r in refs]
        if "turn" not in ctx:
            a, b = off[0], off[1]
            ctx["turn"] = _sign((x0[a + 2] - x0[a]) * (x0[b + 3] - x0[b + 1]) - (x0[a + 3] - x0[a + 1]) * (x0[b + 2] - x0[b]))
        cos, sin = math.cos(TAU / n), math.sin(TAU / n) * ctx["turn"]

        def fn(x):
            out = []
            for a, b, c in zip(off, off[1:], off[2:]):
                ux, uy = x[b] - x[a], x[b + 1] - x[a + 1]
                out += [x[c] - x[b] - cos * ux + sin * uy, x[c + 1] - x[b + 1] - sin * ux - cos * uy]
            return np.array(out)
        rows = 2 * (n - 2)
    elif kind == "centre":
        if len(refs) < 3:
            raise SolverFault("a centre needs a point and the corners around it")
        fp, corners = pt(refs[0]), [pt(r) for r in refs[1:]]

        def fn(x):
            got = [f(x) for f in corners]
            px, py = fp(x)
            return np.array([px - sum(g[0] for g in got) / len(got), py - sum(g[1] for g in got) / len(got)])
        rows = 2
    elif kind == "symmetric":
        _need(refs, 3, kind)
        axis = lin(refs[2])
        ea, pa = split_ref(sk, refs[0])
        eb, pb = split_ref(sk, refs[1])

        def mirror_rows(fa, fb):
            def r(x):
                ax_, ay_ = fa(x)
                bx_, by_ = fb(x)
                dx, dy, L = _dir(x, axis)
                return [((bx_ - ax_) * dx + (by_ - ay_) * dy) / L,
                        signed_line_dist(x, axis, 0.5 * (ax_ + bx_), 0.5 * (ay_ + by_))]
            return r

        if pointlike(ea, pa) and pointlike(eb, pb):
            r0 = mirror_rows(pt(refs[0]), pt(refs[1]))
            fn = lambda x: np.array(r0(x))
            rows = 2
        elif ea.kind in ("circle", "arc") and eb.kind in ("circle", "arc"):
            ca, cb = crv(refs[0]), crv(refs[1])
            touch(ca, [ca.off + 2])
            touch(cb, [cb.off + 2])
            r0 = mirror_rows(lambda x: (x[ca.off], x[ca.off + 1]), lambda x: (x[cb.off], x[cb.off + 1]))
            fn = lambda x: np.array(r0(x) + [x[ca.off + 2] - x[cb.off + 2]])
            rows = 3
        elif ea.kind == "line" and eb.kind == "line":
            la, lb = lin(refs[0]), lin(refs[1])
            if "swap" not in ctx:
                dx, dy, L = _dir(x0, axis)
                sd0 = signed_line_dist(x0, axis, x0[lb], x0[lb + 1])
                mx_ = x0[lb] - 2 * sd0 * (-dy / L)
                my_ = x0[lb + 1] - 2 * sd0 * (dx / L)
                near = math.hypot(mx_ - x0[la], my_ - x0[la + 1])
                far = math.hypot(mx_ - x0[la + 2], my_ - x0[la + 3])
                ctx["swap"] = 1.0 if far < near else 0.0
            sw = ctx["swap"]
            ia, ib = (0, 2) if sw else (0, 0)
            ja, jb = (2, 0) if sw else (2, 2)
            r1 = mirror_rows(lambda x: (x[la + ia], x[la + ia + 1]), lambda x: (x[lb + ib], x[lb + ib + 1]))
            r2 = mirror_rows(lambda x: (x[la + ja], x[la + ja + 1]), lambda x: (x[lb + jb], x[lb + jb + 1]))
            fn = lambda x: np.array(r1(x) + r2(x))
            rows = 4
        else:
            raise SolverFault("symmetric needs two points, two lines or two circles, and an axis line")
    elif kind == "equal":
        _need(refs, 2, kind)
        ea, _ = split_ref(sk, refs[0])
        eb, _ = split_ref(sk, refs[1])
        if ea.kind == "line" and eb.kind == "line":
            a, b = lin(refs[0]), lin(refs[1])
            fn = lambda x: np.array([_dir(x, a)[2] - _dir(x, b)[2]])
        elif ea.kind in ("circle", "arc") and eb.kind in ("circle", "arc"):
            a, b = crv(refs[0]), crv(refs[1])
            touch(a, [a.off + 2])
            touch(b, [b.off + 2])
            oa, ob = a.off, b.off
            fn = lambda x: np.array([x[oa + 2] - x[ob + 2]])
        else:
            raise SolverFault("equal needs two lines or two circles or arcs")
        rows = 1
    elif kind in ("distance", "hdistance", "vdistance"):
        v = float(value)
        if v < 0:
            raise SolverFault("a distance cannot be negative")
        refs = _expand_line(sk, refs)
        _need(refs, 2, kind)
        ea, pa = split_ref(sk, refs[0])
        eb, pb = split_ref(sk, refs[1])
        if kind == "distance" and (ea.kind == "line" and pa == "whole" or eb.kind == "line" and pb == "whole"):
            lref, pref = (refs[0], refs[1]) if ea.kind == "line" and pa == "whole" else (refs[1], refs[0])
            lo = lin(lref)
            fp = pt(pref)
            if "s" not in ctx:
                ctx["s"] = _sign(signed_line_dist(x0, lo, *fp(x0)))
            s = ctx["s"]
            fn = lambda x: np.array([s * signed_line_dist(x, lo, *fp(x)) - v])
        else:
            fa, fb = pt(refs[0]), pt(refs[1])
            if kind == "distance":
                fn = lambda x: np.array([math.hypot(fb(x)[0] - fa(x)[0], fb(x)[1] - fa(x)[1]) - v])
            else:
                ax = 0 if kind == "hdistance" else 1
                if "s" not in ctx:
                    ctx["s"] = _sign(fb(x0)[ax] - fa(x0)[ax])
                s = ctx["s"]
                fn = lambda x: np.array([fb(x)[ax] - fa(x)[ax] - s * v])
        rows = 1
    elif kind == "angle":
        v = math.radians(float(value))
        if len(refs) == 2:
            if abs(float(value)) > 180.0 + 1e-9:
                raise SolverFault("an angle between two lines must be within 180 degrees")
            a, b = lin(refs[0]), lin(refs[1])

            def fn(x):
                d1x, d1y, _ = _dir(x, a)
                d2x, d2y, _ = _dir(x, b)
                return np.array([_wrap(math.atan2(d1x * d2y - d1y * d2x, d1x * d2x + d1y * d2y) - v)])
        else:
            _need(refs, 1, kind)
            ent, part = split_ref(sk, refs[0])
            if ent.kind != "arc" or part != "whole":
                raise SolverFault("angle needs two lines or an arc")
            if not 0.0 < float(value) <= 360.0:
                raise SolverFault("an arc sweep must be within 0 to 360 degrees")
            o = ent.off
            touch(ent, [o + 3, o + 4])
            fn = lambda x: np.array([_wrap(x[o + 4] - x[o + 3] - v)])
        rows = 1
    elif kind in ("radius", "diameter"):
        _need(refs, 1, kind)
        ent = crv(refs[0])
        if ent.kind == "ellipse":
            raise SolverFault("%s needs a circle or arc" % kind)
        if float(value) <= 0:
            raise SolverFault("%s must be positive" % kind)
        o = ent.off
        touch(ent, [o + 2])
        k = 1.0 if kind == "radius" else 2.0
        v = float(value)
        fn = lambda x: np.array([k * x[o + 2] - v])
        rows = 1
    else:
        raise SolverFault("unknown constraint kind '%s'" % kind)

    return fn, sorted(set(vars_)), rows, ents
