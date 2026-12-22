import math

from app.systems import sizing

THREE_K = {
    "elbow": {"welded": (800.0, 0.091, 4.0), "threaded": (800.0, 0.144, 4.0), "long": (800.0, 0.056, 3.9)},
    "elbow45": {"welded": (500.0, 0.071, 4.2), "threaded": (500.0, 0.071, 4.2), "long": (500.0, 0.052, 4.0)},
    "branch": {"welded": (800.0, 0.28, 4.0), "threaded": (500.0, 0.27, 4.0)},
    "through": {"welded": (150.0, 0.05, 4.0), "threaded": (200.0, 0.09, 4.0)},
}
DUCT_K = {"elbow": 0.3, "long": 0.2, "branch": 1.0, "through": 0.2}
ENTRY, EXIT = 0.5, 1.0
INLINE_K = {"valve": 0.15, "damper": 0.2}
FIXTURES = {"washbasin": (0.5, 40), "shower": (0.6, 50), "bath": (0.8, 50), "sink": (0.8, 50), "dishwasher": (0.8, 50), "washing machine": (0.8, 50), "washing machine 12 kg": (1.5, 65),
            "wc": (2.0, 100), "wc 9 l": (2.5, 100), "floor drain": (0.8, 50)}
USE = {"dwelling": 0.5, "frequent": 0.7, "congested": 1.0, "special": 1.2}
MANNING = 0.011


def area(r: dict) -> float:
    if r["kind"] == "duct" and r["shape"] == "rect":
        return r["w"] * r["h"] / 1e6
    d = bore(r)
    return math.pi * d * d / 4.0


def bore(r: dict) -> float:
    if r["kind"] == "duct":
        return (sizing.equivalent(r["w"], r["h"]) if r["shape"] == "rect" else r["d"]) / 1000.0
    return dict(sizing.DN).get(r["dn"], r["d"] - 6.0) / 1000.0


def fluid(r: dict) -> dict:
    return sizing.AIR if r["kind"] == "duct" else sizing.WATER


def speed(r: dict, q: float) -> float:
    return abs(q) / area(r)


def velocity_pressure(r: dict, q: float) -> float:
    return fluid(r)["rho"] * speed(r, q) ** 2 / 2.0


def friction(r: dict, q: float) -> float:
    return sizing.friction(abs(q), bore(r), fluid(r)) if abs(q) > 1e-12 else 0.0


def three_k(kind: str, joint: str, r: dict, q: float) -> float:
    table = THREE_K[kind]
    k1, ki, kd = table.get(joint) or table["welded"]
    d = bore(r)
    re = max(speed(r, q) * d / fluid(r)["nu"], 100.0)
    return k1 / re + ki * (1.0 + kd / (d / 0.0254) ** 0.3)


def joint_of(r: dict) -> str:
    return "threaded" if r["dn"] <= 50 else "welded"


def elbow(r: dict, q: float, angle: float, long: bool = False) -> float:
    if r["kind"] == "duct":
        return DUCT_K["long" if long else "elbow"] * angle / 90.0
    j = "long" if long else joint_of(r)
    a, b = three_k("elbow45", j, r, q), three_k("elbow", j, r, q)
    return a * angle / 45.0 if angle <= 45.0 else a + (b - a) * (angle - 45.0) / 45.0


def leg(r: dict, q: float, straight: bool) -> float:
    kind = "through" if straight else "branch"
    return DUCT_K[kind] if r["kind"] == "duct" else three_k(kind, joint_of(r), r, q)


def step(before: dict, after: dict) -> tuple:
    a, b = area(before), area(after)
    if abs(a - b) < 1e-9:
        return 0.0, after
    if b > a:
        return (1.0 - a / b) ** 2, before
    return 0.5 * (1.0 - b / a), after


def partly_full(d: float, slope: float, fill: float = 0.5, n: float = MANNING) -> float:
    if d <= 0 or slope <= 0 or not 0 < fill <= 1:
        return 0.0
    t = 2.0 * math.acos(1.0 - 2.0 * fill)
    a = d * d / 8.0 * (t - math.sin(t))
    hyd = a / (d * t / 2.0)
    return a / n * hyd ** (2.0 / 3.0) * math.sqrt(slope)


def waste(units: float, use: str = "dwelling", biggest: float = 0.0) -> float:
    return max(USE.get(use, 0.5) * math.sqrt(max(units, 0.0)), biggest)


def drain(q_ls: float, slope: float, fill: float = 0.5, least: int = 0) -> dict:
    for dn, di in sizing.DN:
        if dn < max(40, least):
            continue
        cap = partly_full(di / 1000.0, slope, fill) * 1000.0
        if cap >= q_ls:
            return {"dn": dn, "inner_mm": di, "capacity_ls": round(cap, 2), "slope_percent": round(slope * 100.0, 3), "fill": fill}
    raise ValueError("That waste flow needs a drain larger than DN300, or a steeper fall.")


def pipe_heat(di: float, thickness: float, k: float, inside: float, around: float, surface: float = 10.0) -> float:
    r1 = di / 2000.0
    r2 = r1 + max(thickness, 0.0) / 1000.0
    res = (math.log(r2 / r1) / (2.0 * math.pi * k) if r2 > r1 else 0.0) + (1.0 / (surface * 2.0 * math.pi * r2) if surface > 0 else 0.0)
    return (inside - around) / res


def flat_heat(perimeter: float, thickness: float, k: float, inside: float, around: float, surface: float = 10.0) -> float:
    return (inside - around) * perimeter / 1000.0 / (max(thickness, 0.0) / 1000.0 / k + 1.0 / surface)
