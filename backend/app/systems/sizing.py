import math

AIR = {"rho": 1.204, "nu": 1.516e-5, "rough": 0.00009}
WATER = {"rho": 998.0, "nu": 1.004e-6, "rough": 0.000045}
ROUND = (100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600)
DN = ((15, 16.0), (20, 21.6), (25, 27.2), (32, 35.9), (40, 41.8), (50, 53.0), (65, 68.8), (80, 80.8), (100, 105.3), (125, 130.0), (150, 155.4), (200, 204.0), (250, 254.5), (300, 304.8))


def friction(q: float, d: float, fluid: dict) -> float:
    a = math.pi * d * d / 4.0
    v = q / a
    re = v * d / fluid["nu"]
    if re < 2300:
        f = 64.0 / max(re, 1e-9)
    else:
        f = 0.25 / math.log10(fluid["rough"] / (3.7 * d) + 5.74 / re ** 0.9) ** 2
    return f * fluid["rho"] * v * v / (2.0 * d)


def velocity(q: float, d: float) -> float:
    return q / (math.pi * d * d / 4.0)


def round_duct(q: float, rate: float = 1.0) -> dict:
    if q <= 0 or rate <= 0:
        raise ValueError("Give an airflow and a friction rate above zero.")
    lo, hi = 0.02, 5.0
    for _ in range(80):
        mid = math.sqrt(lo * hi)
        if friction(q, mid, AIR) > rate:
            lo = mid
        else:
            hi = mid
    exact = hi * 1000.0
    std = next((s for s in ROUND if s >= exact - 0.5), None)
    d = (std or exact) / 1000.0
    return {"exact_mm": round(exact, 1), "diameter_mm": std or round(exact), "velocity_ms": round(velocity(q, d), 2), "pa_per_m": round(friction(q, d, AIR), 3)}


def equivalent(a: float, b: float) -> float:
    return 1.30 * (a * b) ** 0.625 / (a + b) ** 0.25


def rect_duct(q: float, rate: float = 1.0, aspect: float = 2.0, step: float = 50.0) -> dict:
    r = round_duct(q, rate)
    de = r["exact_mm"]
    aspect = max(1.0, min(aspect, 8.0))
    h = step
    while equivalent(h * aspect, h) < de and h < 5000:
        h += step
    w = h * aspect
    w = math.ceil(w / step) * step
    while equivalent(w - step, h) >= de and w - step >= h:
        w -= step
    d_eq = equivalent(w, h) / 1000.0
    return {"width_mm": w, "height_mm": h, "equivalent_mm": round(d_eq * 1000.0, 1), "velocity_ms": round(q / (w * h / 1e6), 2), "pa_per_m": round(friction(q, d_eq, AIR), 3)}


def pipe(q_ls: float, vmax: float = 1.5, rate_max: float = 400.0) -> dict:
    if q_ls <= 0:
        raise ValueError("Give a flow above zero.")
    q = q_ls / 1000.0
    for dn, di in DN:
        d = di / 1000.0
        v, r = velocity(q, d), friction(q, d, WATER)
        if v <= vmax and r <= rate_max:
            return {"dn": dn, "inner_mm": di, "velocity_ms": round(v, 2), "pa_per_m": round(r, 1)}
    raise ValueError("The flow needs a pipe larger than DN300; split it.")
