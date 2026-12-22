import math

import numpy as np

LETTERS = ("A", "B", "C", "D", "r")
STEP = 25.0


def former(d: float) -> float:
    """Smallest inside radius of a bend: two diameters up to 16 mm, three and a half above."""
    return (2.0 if d <= 16.0 else 3.5) * d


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
        out, cut = {"A": s[0]}, s[0]
    elif code == "11" and len(s) == 2:
        a, b = sorted((s[0] + h, s[1] + h), reverse=True)
        out, cut = {"A": a, "B": b, "r": r}, a + b - 0.5 * r - d
    elif code in ("21", "23") and len(s) == 3:
        a, b, c = s[0] + h, s[1] + d, s[2] + h
        out, cut = {"A": a, "B": b, "C": c, "r": r}, a + b + c - r - 2.0 * d
    elif code == "26" and len(s) == 3:
        p = [np.asarray(q, float) for q in bar]
        t = (p[1] - p[0]) / s[0]
        off = float(np.linalg.norm(np.cross(p[2] - p[1], t))) + d
        out, cut = {"A": s[0], "B": s[1], "C": s[2], "D": off, "r": r}, sum(s)
    elif code == "51" and len(s) == 6:
        a, b, tail = s[1] + d, s[2] + d, max(s[0], s[5]) + h
        a, b = max(a, b), min(a, b)
        out, cut = {"A": a, "B": b, "C": tail, "D": tail, "r": r}, 2.0 * (a + b + tail) - 2.5 * r - 5.0 * d
    else:
        cut = sum(s)
    return {"dims": {k: round(v) for k, v in out.items()}, "cut": math.ceil(cut / STEP - 1e-6) * STEP}


RULES = {"bs8666": bs8666}
