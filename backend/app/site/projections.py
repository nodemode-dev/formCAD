"""Map projections beside transverse Mercator and the Lambert cones, after the formulas of IOGP guidance note 7-2.

Each entry is (forward, inverse): radians in, metres from the natural origin out, before the false easting and northing."""
import math

import numpy as np

PI = math.pi


def _t(p, e):
    s = np.sin(p)
    return np.tan(PI / 4 - p / 2) / ((1 - e * s) / (1 + e * s)) ** (e / 2)


def _m(p, e2):
    return np.cos(p) / np.sqrt(1 - e2 * np.sin(p) ** 2)


def _lat_of_t(t, e):
    p = PI / 2 - 2 * np.arctan(t)
    for _ in range(25):
        s = np.sin(p)
        q = PI / 2 - 2 * np.arctan(t * ((1 - e * s) / (1 + e * s)) ** (e / 2))
        if np.all(np.abs(q - p) < 1e-15):
            return q
        p = q
    return p


def _q(p, e, e2):
    s = np.sin(p)
    if e < 1e-9:
        return 2.0 * s
    return (1 - e2) * (s / (1 - e2 * s * s) - 1 / (2 * e) * np.log((1 - e * s) / (1 + e * s)))


def _lat_of_q(q, e, e2):
    top = float(_q(np.array(PI / 2), e, e2))
    p = np.arcsin(np.clip(q / top, -1.0, 1.0))
    if e < 1e-9:
        return p
    for _ in range(40):
        s, c = np.sin(p), np.cos(p)
        d = (1 - e2 * s * s) ** 2 / (2 * np.maximum(c, 1e-12)) * (q - _q(p, e, e2)) / (1 - e2)
        d = np.where(np.abs(c) < 1e-7, 0.0, d)
        p = p + d
        if np.all(np.abs(d) < 1e-15):
            break
    return p


def _arc(e2):
    k = (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256 - 175 * e2 ** 4 / 16384, 3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024 + 105 * e2 ** 4 / 4096, 15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024 + 525 * e2 ** 4 / 16384, 35 * e2 ** 3 / 3072 + 175 * e2 ** 4 / 12288, 315 * e2 ** 4 / 131072)

    def arc(p):
        return k[0] * p - k[1] * np.sin(2 * p) + k[2] * np.sin(4 * p) - k[3] * np.sin(6 * p) + k[4] * np.sin(8 * p)

    def back(m):
        p = m / k[0]
        for _ in range(12):
            d = (m - arc(p)) / (k[0] - 2 * k[1] * np.cos(2 * p) + 4 * k[2] * np.cos(4 * p) - 6 * k[3] * np.cos(6 * p))
            p = p + d
            if np.all(np.abs(d) < 1e-16):
                break
        return p

    return arc, back


def albers(c, a, e2):
    e = math.sqrt(e2)
    p0, p1, p2 = (math.radians(c[k]) for k in ("lat0", "sp1", "sp2"))
    q0, q1, q2 = (float(_q(np.array(p), e, e2)) for p in (p0, p1, p2))
    m1, m2 = float(_m(p1, e2)), float(_m(p2, e2))
    n = math.sin(p1) if abs(p1 - p2) < 1e-12 else (m1 * m1 - m2 * m2) / (q2 - q1)
    C = m1 * m1 + n * q1
    r0 = a * math.sqrt(C - n * q0) / n

    def fwd(l, p):
        r = a * np.sqrt(np.maximum(C - n * _q(p, e, e2), 0.0)) / n
        return r * np.sin(n * l), r0 - r * np.cos(n * l)

    def inv(x, y):
        s = math.copysign(1.0, n)
        r = np.hypot(x, r0 - y)
        return np.arctan2(s * x, s * (r0 - y)) / n, _lat_of_q((C - (r * n / a) ** 2) / n, e, e2)

    return fwd, inv


def cassini(c, a, e2):
    arc, back = _arc(e2)
    m0 = float(arc(np.array(math.radians(c["lat0"]))))
    k2 = e2 / (1 - e2)

    def fwd(l, p):
        A, T, C = l * np.cos(p), np.tan(p) ** 2, k2 * np.cos(p) ** 2
        v = 1 / np.sqrt(1 - e2 * np.sin(p) ** 2)
        x = v * (A - T * A ** 3 / 6 - (8 - T + 8 * C) * T * A ** 5 / 120)
        return a * x, a * (arc(p) - m0 + v * np.tan(p) * (A ** 2 / 2 + (5 - T + 6 * C) * A ** 4 / 24))

    def first(x, y):
        p1 = back(m0 + y / a)
        T, s = np.tan(p1) ** 2, 1 - e2 * np.sin(p1) ** 2
        v, r = 1 / np.sqrt(s), (1 - e2) / s ** 1.5
        D = x / a / v
        return (D - T * D ** 3 / 3 + (1 + 3 * T) * T * D ** 5 / 15) / np.cos(p1), p1 - v * np.tan(p1) / r * (D ** 2 / 2 - (1 + 3 * T) * D ** 4 / 24)

    return fwd, _closed(fwd, first, a)


def _closed(fwd, first, a):
    """An inverse given by a short series is brought to agree with its forward formula."""
    def inv(x, y):
        l, p = first(x, y)
        h = 1e-6
        for _ in range(8):
            fx, fy = fwd(l, p)
            ex, ey = x - fx, y - fy
            if np.all(np.hypot(ex, ey) < 1e-6):
                break
            ax, ay = fwd(l + h, p)
            bx, by = fwd(l, p + h)
            a11, a21, a12, a22 = (ax - fx) / h, (ay - fy) / h, (bx - fx) / h, (by - fy) / h
            d = a11 * a22 - a12 * a21
            l, p = l + (ex * a22 - ey * a12) / d, p + (ey * a11 - ex * a21) / d
        return l, p

    return inv


def stereo(c, a, e2):
    e, p0 = math.sqrt(e2), math.radians(c["lat0"])
    s0 = math.sin(p0)
    r = a * math.sqrt(1 - e2) / (1 - e2 * s0 * s0)
    n = math.sqrt(1 + e2 * math.cos(p0) ** 4 / (1 - e2))
    w1 = ((1 + s0) / (1 - s0) * ((1 - e * s0) / (1 + e * s0)) ** e) ** n
    sx = (w1 - 1) / (w1 + 1)
    k = (n + s0) * (1 - sx) / ((n - s0) * (1 + sx))
    w2 = k * w1
    x0 = math.asin((w2 - 1) / (w2 + 1))
    R = 2 * r * c["k0"]

    def fwd(l, p):
        s = np.sin(p)
        w = k * ((1 + s) / (1 - s) * ((1 - e * s) / (1 + e * s)) ** e) ** n
        x, L = np.arcsin((w - 1) / (w + 1)), n * l
        B = 1 + np.sin(x) * math.sin(x0) + np.cos(x) * math.cos(x0) * np.cos(L)
        return R * np.cos(x) * np.sin(L) / B, R * (np.sin(x) * math.cos(x0) - np.cos(x) * math.sin(x0) * np.cos(L)) / B

    def inv(E, N):
        rho = np.hypot(E, N)
        C = 2 * np.arctan2(rho, R)
        z = np.where(rho > 0, rho, 1.0)
        x = np.arcsin(np.clip(np.cos(C) * math.sin(x0) + N * np.sin(C) * math.cos(x0) / z, -1, 1))
        L = np.arctan2(E * np.sin(C), rho * math.cos(x0) * np.cos(C) - N * math.sin(x0) * np.sin(C))
        L = np.where(rho > 0, L, 0.0)
        f = 0.5 * np.log((1 + np.sin(x)) / (k * (1 - np.sin(x)))) / n
        p = 2 * np.arctan(np.exp(f)) - PI / 2
        for _ in range(25):
            s = np.sin(p)
            g = np.log(np.tan(p / 2 + PI / 4) * ((1 - e * s) / (1 + e * s)) ** (e / 2))
            d = (g - f) * np.cos(p) * (1 - e2 * s * s) / (1 - e2)
            p = p - d
            if np.all(np.abs(d) < 1e-15):
                break
        return L / n, p

    return fwd, inv


def _pole(R, e, south):
    def fwd(l, p):
        r = R * _t(-p if south else p, e)
        return r * np.sin(l), r * np.cos(l) * (1.0 if south else -1.0)

    def inv(x, y):
        p = _lat_of_t(np.hypot(x, y) / R, e)
        return np.arctan2(x, y if south else -y), -p if south else p

    return fwd, inv


def _polar_k(e):
    return math.sqrt((1 + e) ** (1 + e) * (1 - e) ** (1 - e))


def polar(c, a, e2):
    e = math.sqrt(e2)
    return _pole(2 * a * c["k0"] / _polar_k(e), e, c["lat0"] < 0)


def polar_b(c, a, e2):
    e, south, p = math.sqrt(e2), c["sp1"] < 0, math.radians(abs(c["sp1"]))
    R = 2 * a / _polar_k(e) if p > PI / 2 - 1e-9 else a * float(_m(p, e2)) / float(_t(p, e))
    return _pole(R, e, south)


def hom(c, a, e2, centre):
    e, p0 = math.sqrt(e2), math.radians(c["lat0"])
    az, gc, kc = math.radians(c["az"]), math.radians(c["skew"]), c["k0"]
    B = math.sqrt(1 + e2 * math.cos(p0) ** 4 / (1 - e2))
    w = 1 - e2 * math.sin(p0) ** 2
    A = a * B * kc * math.sqrt(1 - e2) / w
    D = max(B * math.sqrt(1 - e2) / (math.cos(p0) * math.sqrt(w)), 1.0)
    F = D + math.copysign(math.sqrt(D * D - 1), p0)
    H = F * float(_t(np.array(p0), e)) ** B
    g0 = math.asin(max(-1.0, min(1.0, math.sin(az) / D)))
    l0 = -math.asin(max(-1.0, min(1.0, (F - 1 / F) / 2 * math.tan(g0)))) / B
    uc = 0.0
    if centre:
        uc = A * -l0 if abs(az - PI / 2) < 1e-9 else math.copysign(A / B * math.atan2(math.sqrt(D * D - 1), math.cos(az)), p0)

    def fwd(l, p):
        Q = H / _t(p, e) ** B
        S, T = (Q - 1 / Q) / 2, (Q + 1 / Q) / 2
        L = B * (l - l0)
        V = np.sin(L)
        U = (S * math.sin(g0) - V * math.cos(g0)) / T
        v = A * np.log((1 - U) / (1 + U)) / (2 * B)
        u = A * np.arctan2(S * math.cos(g0) + V * math.sin(g0), np.cos(L)) / B - uc
        return v * math.cos(gc) + u * math.sin(gc), u * math.cos(gc) - v * math.sin(gc)

    def inv(x, y):
        v = x * math.cos(gc) - y * math.sin(gc)
        u = y * math.cos(gc) + x * math.sin(gc) + uc
        Q = np.exp(-B * v / A)
        S, T = (Q - 1 / Q) / 2, (Q + 1 / Q) / 2
        V = np.sin(B * u / A)
        U = (V * math.cos(g0) + S * math.sin(g0)) / T
        t = (H / np.sqrt((1 + U) / (1 - U))) ** (1 / B)
        return l0 - np.arctan2(S * math.cos(g0) - V * math.sin(g0), np.cos(B * u / A)) / B, _lat_of_t(t, e)

    return fwd, inv


def laea(c, a, e2):
    e, p0 = math.sqrt(e2), math.radians(c["lat0"])
    qp = float(_q(np.array(PI / 2), e, e2))
    if abs(abs(p0) - PI / 2) < 1e-9:
        s = math.copysign(1.0, p0)

        def fwd(l, p):
            r = a * np.sqrt(np.maximum(qp - s * _q(p, e, e2), 0.0))
            return r * np.sin(l), -s * r * np.cos(l)

        def inv(x, y):
            return np.arctan2(x, -s * y), _lat_of_q(s * (qp - (x * x + y * y) / a / a), e, e2)

        return fwd, inv
    b0 = math.asin(float(_q(np.array(p0), e, e2)) / qp)
    Rq = a * math.sqrt(qp / 2)
    D = a * float(_m(p0, e2)) / (Rq * math.cos(b0))

    def fwd(l, p):
        b = np.arcsin(np.clip(_q(p, e, e2) / qp, -1, 1))
        B = Rq * np.sqrt(2 / np.maximum(1 + math.sin(b0) * np.sin(b) + math.cos(b0) * np.cos(b) * np.cos(l), 1e-12))
        return B * D * np.cos(b) * np.sin(l), B / D * (math.cos(b0) * np.sin(b) - math.sin(b0) * np.cos(b) * np.cos(l))

    def inv(x, y):
        r = np.hypot(x / D, D * y)
        C = 2 * np.arcsin(np.clip(r / 2 / Rq, -1, 1))
        z = np.where(r > 0, r, 1.0)
        b = np.arcsin(np.clip(np.cos(C) * math.sin(b0) + D * y * np.sin(C) * math.cos(b0) / z, -1, 1))
        return np.arctan2(x * np.sin(C), D * r * math.cos(b0) * np.cos(C) - D * D * y * math.sin(b0) * np.sin(C)), _lat_of_q(np.sin(b) * qp, e, e2)

    return fwd, inv


def merc(c, a, e2):
    e = math.sqrt(e2)
    k = float(_m(math.radians(c["sp1"]), e2)) if c["method"] == "merc_b" else c["k0"]
    return (lambda l, p: (a * k * l, -a * k * np.log(_t(p, e)))), (lambda x, y: (x / a / k, _lat_of_t(np.exp(-y / a / k), e)))


def webmerc(c, a, e2):
    return (lambda l, p: (a * l, a * np.log(np.tan(PI / 4 + p / 2)))), (lambda x, y: (x / a, PI / 2 - 2 * np.arctan(np.exp(-y / a))))


def polyconic(c, a, e2):
    arc, back = _arc(e2)
    m0 = float(arc(np.array(math.radians(c["lat0"]))))

    def fwd(l, p):
        s = np.sin(p)
        flat = np.abs(p) < 1e-10
        L = l * s
        ct = np.cos(p) / np.where(flat, 1.0, s) / np.sqrt(1 - e2 * s * s)
        return a * np.where(flat, l, ct * np.sin(L)), a * np.where(flat, -m0, arc(p) - m0 + ct * (1 - np.cos(L)))

    first = lambda x, y: (x / a / np.maximum(np.cos(back(m0 + y / a)), 1e-3), back(m0 + y / a))
    return fwd, _closed(fwd, first, a)


def krovak(c, a, e2):
    e, pc = math.sqrt(e2), math.radians(c["lat0"])
    ac, pp = math.radians(c["az"]), math.radians(c["sp1"])
    s0 = math.sin(pc)
    A = a * math.sqrt(1 - e2) / (1 - e2 * s0 * s0)
    B = math.sqrt(1 + e2 * math.cos(pc) ** 4 / (1 - e2))
    g0 = math.asin(s0 / B)
    t0 = math.tan(PI / 4 + g0 / 2) * ((1 + e * s0) / (1 - e * s0)) ** (e * B / 2) / math.tan(PI / 4 + pc / 2) ** B
    n = math.sin(pp)
    r0 = c["k0"] * A / math.tan(pp)

    def fwd(l, p):
        s = np.sin(p)
        U = 2 * (np.arctan(t0 * np.tan(p / 2 + PI / 4) ** B / ((1 + e * s) / (1 - e * s)) ** (e * B / 2)) - PI / 4)
        V = -B * l
        T = np.arcsin(math.cos(ac) * np.sin(U) + math.sin(ac) * np.cos(U) * np.cos(V))
        D = np.arcsin(np.clip(np.cos(U) * np.sin(V) / np.cos(T), -1, 1))
        r = r0 * math.tan(PI / 4 + pp / 2) ** n / np.tan(T / 2 + PI / 4) ** n
        return -r * np.sin(n * D), -r * np.cos(n * D)

    def inv(x, y):
        r = np.hypot(x, y)
        D = np.arctan2(-x, -y) / n
        T = 2 * (np.arctan((r0 / r) ** (1 / n) * math.tan(PI / 4 + pp / 2)) - PI / 4)
        U = np.arcsin(math.cos(ac) * np.sin(T) - math.sin(ac) * np.cos(T) * np.cos(D))
        V = np.arcsin(np.clip(np.cos(T) * np.sin(D) / np.cos(U), -1, 1))
        p = U
        for _ in range(25):
            s = np.sin(p)
            q = 2 * (np.arctan(t0 ** (-1 / B) * np.tan(U / 2 + PI / 4) ** (1 / B) * ((1 + e * s) / (1 - e * s)) ** (e / 2)) - PI / 4)
            if np.all(np.abs(q - p) < 1e-15):
                break
            p = q
        return -V / B, q

    return fwd, inv


NZ_A = (0.6399175073, -0.1358797613, 0.063294409, -0.02526853, 0.0117879, -0.0055161, 0.0026906, -0.001333, 0.00067, -0.00034)
NZ_B = (0.7557853228, 0.249204646 + 0.003371507j, -0.001541739 + 0.041058560j, -0.10162907 + 0.01727609j, -0.26623489 - 0.36249218j, -0.6870983 - 1.1651967j)


def nzmg(c, a, e2):
    p0 = c["lat0"]
    poly = lambda k, x: sum(v * x ** i for i, v in enumerate(k, 1))

    def fwd(l, p):
        z = poly(NZ_B, poly(NZ_A, (np.degrees(p) - p0) * 3600.0 * 1e-5) + 1j * l)
        return a * z.imag, a * z.real

    def inv(x, y):
        z = (np.asarray(y) + 1j * np.asarray(x)) / a
        t = z / NZ_B[0]
        for _ in range(20):
            t = t - (poly(NZ_B, t) - z) / sum(i * v * t ** (i - 1) for i, v in enumerate(NZ_B, 1))
        d = t.real / NZ_A[0]
        for _ in range(20):
            d = d - (poly(NZ_A, d) - t.real) / sum(i * v * d ** (i - 1) for i, v in enumerate(NZ_A, 1))
        return t.imag, np.radians(p0 + d * 1e5 / 3600.0)

    return fwd, inv


def urban(c, a, e2):
    p0, h0 = math.radians(c["lat0"]), c["h0"]
    v0 = a / math.sqrt(1 - e2 * math.sin(p0) ** 2)
    r0 = a * (1 - e2) / (1 - e2 * math.sin(p0) ** 2) ** 1.5
    A, B = 1 + h0 / v0, math.tan(p0) / (2 * r0 * v0)

    def fwd(l, p):
        v = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
        pm = (p0 + p) / 2
        rm = a * (1 - e2) / (1 - e2 * np.sin(pm) ** 2) ** 1.5
        return A * v * np.cos(p) * l, (1 + h0 / rm) * r0 * (p - p0 + B * (l * v * np.cos(p)) ** 2)

    first = lambda x, y: (x / A / v0 / math.cos(p0), p0 + y / (r0 + h0))
    return fwd, _closed(fwd, first, a)


def eqc(c, a, e2):
    arc, back = _arc(e2)
    k = float(_m(math.radians(c["sp1"]), e2))
    return (lambda l, p: (a * k * l, a * arc(p))), (lambda x, y: (x / a / k, back(y / a)))


KINDS = {"albers": albers, "cassini": cassini, "stereo": stereo, "polar": polar, "polar_b": polar_b, "hom_a": lambda c, a, e2: hom(c, a, e2, False), "hom_b": lambda c, a, e2: hom(c, a, e2, True), "laea": laea, "merc": merc, "merc_b": merc, "webmerc": webmerc, "polyconic": polyconic,
         "krovak": krovak, "nzmg": nzmg, "urban": urban, "eqc": eqc}
NEEDS = {"albers": ("lat0", "lon0", "sp1", "sp2"), "cassini": ("lat0", "lon0"), "stereo": ("lat0", "lon0", "k0"), "polar": ("lat0", "lon0", "k0"), "polar_b": ("sp1", "lon0"), "hom_a": ("lat0", "lon0", "az", "skew", "k0"), "hom_b": ("lat0", "lon0", "az", "skew", "k0"), "laea": ("lat0", "lon0"),
         "merc": ("lat0", "lon0", "k0"), "merc_b": ("sp1", "lon0"), "polyconic": ("lat0", "lon0"), "krovak": ("lat0", "lon0", "az", "sp1", "k0"), "nzmg": ("lat0", "lon0"), "webmerc": ("lat0", "lon0"), "urban": ("lat0", "lon0", "h0"), "eqc": ("sp1", "lon0")}
LABELS = {"tm": "Transverse Mercator", "lcc1": "Lambert Conformal Conic", "lcc2": "Lambert Conformal Conic", "albers": "Albers Equal Area", "cassini": "Cassini-Soldner", "stereo": "Oblique Stereographic", "polar": "Polar Stereographic", "polar_b": "Polar Stereographic", "hom_a": "Oblique Mercator", "hom_b": "Oblique Mercator",
          "laea": "Lambert Azimuthal Equal Area", "merc": "Mercator", "merc_b": "Mercator", "webmerc": "Pseudo Mercator", "polyconic": "Polyconic", "krovak": "Krovak", "nzmg": "New Zealand Map Grid", "urban": "Colombia Urban", "eqc": "Equidistant Cylindrical"}
