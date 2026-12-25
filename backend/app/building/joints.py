import math

ROOT3 = math.sqrt(3.0)


def bearing(d: float, d0: float, t: float, fu: float, fub: float, e1: float, e2: float, p1: float, p2: float, g2: float) -> float:
    ab = min(fub / fu, 1.0)
    if math.isfinite(e1):
        ab = min(ab, e1 / (3.0 * d0))
    if math.isfinite(p1):
        ab = min(ab, p1 / (3.0 * d0) - 0.25)
    k1 = 2.5
    if math.isfinite(e2):
        k1 = min(k1, 2.8 * e2 / d0 - 1.7)
    if math.isfinite(p2):
        k1 = min(k1, 1.4 * p2 / d0 - 1.7)
    return max(k1, 0.0) * max(ab, 0.0) * fu * d * t / g2


def gross_shear(h: float, t: float, fy: float, g0: float) -> float:
    return h * t * fy / (1.27 * ROOT3 * g0)


def net_shear(h: float, t: float, n: int, d0: float, fu: float, g2: float) -> float:
    return max(h - n * d0, 0.0) * t * fu / (ROOT3 * g2)


def block_shear(t: float, wide: float, long: float, cols: int, rows: int, d0: float, fy: float, fu: float, g0: float, g2: float) -> float:
    ant = t * max(wide - (cols - 0.5) * d0, 0.0)
    anv = t * max(long - (rows - 0.5) * d0, 0.0)
    return 0.5 * fu * ant / g2 + fy * anv / (ROOT3 * g0)


def block_tension(t: float, width: float, long: float, cols: int, rows: int, d0: float, fy: float, fu: float, g0: float, g2: float) -> float:
    ant = t * max(width - (cols - 1) * d0, 0.0)
    anv = 2.0 * t * max(long - (rows - 0.5) * d0, 0.0)
    return fu * ant / g2 + fy * anv / (ROOT3 * g0)


def plate_tension(width: float, t: float, holes: int, d0: float, fy: float, fu: float, g0: float, g2: float) -> float:
    return min(width * t * fy / g0, 0.9 * max(width - holes * d0, 0.0) * t * fu / g2)


def tstub(leff: float, t: float, fy: float, m: float, n: float, bolts: float, d: float, g0: float) -> tuple:
    mpl = 0.25 * leff * t * t * fy / g0
    ew = 1.85 * d / 4.0
    n = min(n, 1.25 * m)
    one = (8.0 * n - 2.0 * ew) * mpl / max(2.0 * m * n - ew * (m + n), 1e-9)
    two = (2.0 * mpl + n * bolts) / (m + n)
    best = min(one, two, bolts)
    return best, 1 if best == one else 2 if best == two else 3


def cone_or_yield(m: float, e: float) -> float:
    return min(2.0 * math.pi * m, 4.0 * m + 1.25 * e)


def rows_length(rows: int, pitch: float, m: float, e: float) -> float:
    alone = cone_or_yield(m, e) * rows
    return min(alone, cone_or_yield(m, e) + (rows - 1) * pitch)


def outer_row(mx: float, ex: float, e: float, w: float, bp: float) -> float:
    return min(2.0 * math.pi * mx, math.pi * mx + w, math.pi * mx + 2.0 * e, 4.0 * mx + 1.25 * ex, e + 2.0 * mx + 0.625 * ex, 0.5 * bp, 0.5 * w + 2.0 * mx + 0.625 * ex)


def buckling_curve_c(slender: float) -> float:
    if slender <= 0.2:
        return 1.0
    phi = 0.5 * (1.0 + 0.49 * (slender - 0.2) + slender * slender)
    return min(1.0, 1.0 / (phi + math.sqrt(max(phi * phi - slender * slender, 0.0))))


def lateral_strength(slender: float, fy: float) -> float:
    pe = math.pi ** 2 * 205000.0 / max(slender, 1e-6) ** 2
    start = 0.4 * math.sqrt(math.pi ** 2 * 205000.0 / fy)
    eta = max(0.0, 7.0 * (slender - start) / 1000.0)
    phi = (fy + (eta + 1.0) * pe) / 2.0
    return pe * fy / (phi + math.sqrt(max(phi * phi - pe * fy, 0.0)))


def spread(t: float, fy: float, fjd: float, g0: float) -> float:
    return t * math.sqrt(fy / (3.0 * fjd * g0))


def footprint(p: dict, area: float, c: float, w: float, h: float) -> float:
    d, b = p["d"], p["w"]
    rect = min(d + 2.0 * c, h) * min(b + 2.0 * c, w)
    if p.get("kind") == "i":
        inner = p["d"] - 2.0 * p["tf"]
        if 2.0 * c >= inner:
            return rect
        flange = min(b + 2.0 * c, w) * (p["tf"] + c + min(c, max((h - d) / 2.0, 0.0)))
        web = (inner - 2.0 * c) * min(p["tw"] + 2.0 * c, w)
        return min(2.0 * flange + web, rect)
    if p.get("t"):
        ci, bi, di = c, b - 2.0 * p["t"], d - 2.0 * p["t"]
        if p.get("kind") == "circle":
            hole = math.pi * max(bi - 2.0 * ci, 0.0) ** 2 / 4.0
            return min(math.pi * min(b + 2.0 * c, w) ** 2 / 4.0 - hole, rect)
        return rect - max(bi - 2.0 * ci, 0.0) * max(di - 2.0 * ci, 0.0)
    return rect


def web_compression(tfb: float, a: float, tp: float, tfc: float, r: float, tw: float, dwc: float, avc: float, fy: float, g0: float, g1: float, one_sided: bool = True) -> float:
    beff = tfb + 2.0 * math.sqrt(2.0) * a + 5.0 * (tfc + r) + 2.0 * tp
    omega = 1.0 / math.sqrt(1.0 + 1.3 * (beff * tw / avc) ** 2) if one_sided else 1.0
    slender = 0.932 * math.sqrt(beff * dwc * fy / (210000.0 * tw * tw))
    rho = 1.0 if slender <= 0.72 else (slender - 0.2) / slender ** 2
    return min(omega * beff * tw * fy / g0, omega * rho * beff * tw * fy / g1)


def one_leg(rows: int, p1: float, d0: float, e2: float, area: float, t: float, fu: float, g2: float) -> float:
    """An angle in tension held by one row of bolts in one leg, EN 1993-1-8 clause 3.10.3."""
    if rows == 1:
        return 2.0 * max(e2 - 0.5 * d0, 0.0) * t * fu / g2
    low = 0.4 if rows == 2 else 0.5
    beta = low + (0.7 - low) * min(1.0, max(0.0, (p1 / d0 - 2.5) / 2.5))
    return beta * max(area - d0 * t, 0.0) * fu / g2


def whitmore(rows: int, cols: int, pitch: float, gauge: float) -> float:
    return (cols - 1) * gauge + 2.0 * (rows - 1) * pitch * math.tan(math.radians(30.0))
