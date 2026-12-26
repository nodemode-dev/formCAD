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
        a, b, tail = five(s[1] + d), five(s[2] + d), five(max(s[0], s[5]) + r + d)
        a, b = max(a, b), min(a, b)
        out, cut = {"A": a, "B": b, "C": tail, "D": tail, "r": r}, 2.0 * (a + b + tail) - 2.5 * r - 5.0 * d
    elif code == "15" and len(s) == 2:
        a, c = sorted((five(s[0]), five(s[1])), reverse=True)
        out, cut = {"A": a, "C": c, "r": r}, a + c
    else:
        out, cut = {**outside(s, d, r), "r": r} if 1 < len(s) <= 6 else {}, run(bar, r + h)
    return {"dims": {k: round(v) for k, v in out.items()}, "cut": math.ceil(cut / STEP - 1e-6) * STEP}


def run(bar: list, R: float) -> float:
    """Length of the centre line with its corners bent round at the radius R. A hook, or the end of a link, turns round the bar in its corner: the bend begins at R from the corner and the tail is the straight part behind it."""
    p = [np.asarray(q, float) for q in bar]
    legs = [b - a for a, b in zip(p, p[1:])]
    cut = sum(float(np.linalg.norm(v)) for v in legs)
    if len(bar) > 40:
        return cut
    for i, (u, v) in enumerate(zip(legs, legs[1:])):
        c = float(np.dot(u, v)) / ((float(np.linalg.norm(u)) * float(np.linalg.norm(v))) or 1.0)
        a = math.acos(max(-1.0, min(1.0, c)))
        if i in (0, len(legs) - 2) and (a > math.radians(100.0) or len(bar) == 7):
            cut -= R * (1.0 - a)
            continue
        a = min(a, math.radians(150.0))
        cut -= R * (2.0 * math.tan(a / 2.0) - a)
    return cut


def outside(s: list, d: float, r: float) -> dict:
    """Leg sizes over the outside of the bar: the two sides of a closed link and its tail with the bend, or the legs in order."""
    if len(s) == 6:
        return {"A": five(max(s[1], s[2]) + d), "B": five(min(s[1], s[2]) + d), "C": five(max(s[0], s[5]) + r + d)}
    return {k: five(v + (d if 0 < i < len(s) - 1 else d / 2.0)) for i, (k, v) in enumerate(zip("ABCD", s))}


BARS_US = ((3, 9.525), (4, 12.7), (5, 15.875), (6, 19.05), (7, 22.225), (8, 25.4), (9, 28.65), (10, 32.26), (11, 35.81), (14, 43.0), (18, 57.33))
INCH = 25.4


def us_size(d: float) -> str:
    n, near = min(BARS_US, key=lambda q: abs(q[1] - d))
    return "#%d" % n if abs(near - d) <= 0.06 else ""


def aci_bend(d: float, link: bool) -> float:
    """Least inside bend diameter of ACI 318: ties and stirrups up to No. 5 four bar diameters, else six up to No. 8, eight up to No. 11 and ten above."""
    if link and d <= 16.0:
        return 4.0 * d
    return (6.0 if d <= 25.5 else 8.0 if d <= 36.0 else 10.0) * d


def aci318(code: str, bar: list, d: float) -> dict:
    """Outside sizes and the length along the centre line of the bent bar, rounded up to the inch."""
    s = _segments(bar)
    D = aci_bend(d, len(bar) >= 5)
    out = {"A": s[0]} if len(s) == 1 else {**outside(s, d, D / 2.0), "r": D / 2.0} if len(s) <= 6 else {}
    return {"dims": {k: round(v) for k, v in out.items()}, "cut": math.ceil(run(bar, D / 2.0 + d / 2.0) / INCH - 1e-6) * INCH}


def bent(code: str, bar: list, d: float) -> dict:
    """The centre line of the bent bar to the millimetre, on the smallest former."""
    return {"dims": {}, "cut": float(round(run(bar, former(d) + d / 2.0)))}


RULES = {"bs8666": bs8666, "aci318": aci318, "bent": bent}
LENGTHS = {"bent": "Length along the centre line of the bent bar on a former of 4 diameters up to 16 mm and 7 above, to the millimetre; the tails of hooks are straight behind the bend.",
"bs8666": "Cutting length by the formula of BS 8666 for each shape, from outside sizes, bends taken off, rounded up to 25 mm.",
           "aci318": "Cutting length along the centre line of the bent bar with the ACI 318 bend diameters, rounded up to the inch.",
           "": "Length along the centre line from corner to corner; this table of your own gives no rule for the bends."}
