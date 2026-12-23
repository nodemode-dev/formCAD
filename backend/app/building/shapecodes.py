import math

import numpy as np

LETTERS = ("A", "B", "C", "D", "r")
STEP = 25.0
DIM_STEP = 5.0


def former(d: float) -> float:
    """Smallest inside radius of a bend: two diameters up to 16 mm, three and a half above, in whole millimetres as published (87 for a 25 mm bar)."""
    return float(math.floor((2.0 if d <= 16.0 else 3.5) * d))


def five(v: float) -> float:
    return math.floor(v / DIM_STEP + 0.5) * DIM_STEP


def _segments(bar: list) -> list:
    p = [np.asarray(q, float) for q in bar]
    return [float(np.linalg.norm(b - a)) for a, b in zip(p, p[1:])]


def bs8666(code: str, bar: list, d: float) -> dict:
    """Outside dimensions and cutting length of a bar whose shape BS 8666 gives a formula for; other shapes keep their centre line."""
    s = _segments(bar)
    r = former(d)
    h = d / 2.0
    out: dict = {}
    if code == "00" and len(s) == 1:
        a = five(s[0])
        out, cut = {"A": a}, a
    elif code == "11" and len(s) == 2:
        a, b = sorted((five(s[0] + h), five(s[1] + h)), reverse=True)
        out, cut = {"A": a, "B": b, "r": r}, a + b - 0.5 * r - d
    elif code in ("21", "23") and len(s) == 3:
        a, b, c = five(s[0] + h), five(s[1] + d), five(s[2] + h)
        out, cut = {"A": a, "B": b, "C": c, "r": r}, a + b + c - r - 2.0 * d
    elif code == "26" and len(s) == 3:
        p = [np.asarray(q, float) for q in bar]
        t = (p[1] - p[0]) / s[0]
        off = five(float(np.linalg.norm(np.cross(p[2] - p[1], t))) + d)
        a, b, c = five(s[0]), five(s[1]), five(s[2])
        out, cut = {"A": a, "B": b, "C": c, "D": off, "r": r}, a + b + c
    elif code == "51" and len(s) == 6:
        a, b, tail = five(s[1] + d), five(s[2] + d), five(max(s[0], s[5]) + h)
        a, b = max(a, b), min(a, b)
        out, cut = {"A": a, "B": b, "C": tail, "D": tail, "r": r}, 2.0 * (a + b + tail) - 2.5 * r - 5.0 * d
    else:
        cut = sum(s)
    return {"dims": {k: round(v) for k, v in out.items()}, "cut": math.ceil(cut / STEP - 1e-6) * STEP}


RULES = {"bs8666": bs8666}
