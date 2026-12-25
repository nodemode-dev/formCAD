import math
import re
from functools import lru_cache

UNITS = {"m": {"m": 1.0, "ft": 1.0 / 0.3048, "yd": 1.0 / 0.9144}, "m2": {"m2": 1.0, "ft2": 1.0 / 0.3048 ** 2, "yd2": 1.0 / 0.9144 ** 2, "sq": 0.01 / 0.3048 ** 2, "ha": 1e-4},
         "m3": {"m3": 1.0, "ft3": 1.0 / 0.3048 ** 3, "yd3": 1.0 / 0.9144 ** 3, "l": 1000.0}, "kg": {"kg": 1.0, "t": 0.001, "lb": 1.0 / 0.45359237}, "each": {"each": 1.0}}
DIMENSION = {u: base for base, row in UNITS.items() for u in row}
IMPERIAL = {"m": "ft", "m2": "ft2", "m3": "yd3", "kg": "lb", "each": "each"}
COLOURS = ("#2563eb", "#d9480f", "#0f8a5f", "#9333ea", "#0891b2", "#be123c", "#4d7c0f", "#a16207")
PATTERNS = ("solid", "lines", "cross", "outline")
GRID = 1e6
PITCH = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(%|°|deg|:\s*(\d+(?:[.,]\d+)?))?\s*$")


def cents(v: float) -> float:
    return math.floor(abs(v) * 100.0 + 0.5 + 1e-7) / 100.0 * (1.0 if v >= 0 else -1.0)


def shoelace(pts) -> float:
    return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))) / 2.0


def length(pts, closed: bool = False) -> float:
    n = len(pts)
    return sum(math.dist(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1))


def _rings(path: tuple) -> list:
    return [(round(x * GRID), round(y * GRID)) for x, y in path]


@lru_cache(maxsize=4096)
def region(outer: tuple, holes: tuple = ()) -> tuple:
    """The covered area in sheet units and what was odd about the outline: 'crossed' or 'holes'."""
    import pyclipper as C

    plain = shoelace(outer)
    solid = C.Pyclipper()
    try:
        solid.AddPath(_rings(outer), C.PT_SUBJECT, True)
    except C.ClipperException:
        return 0.0, ("crossed",)
    whole = solid.Execute(C.CT_UNION, C.PFT_NONZERO, C.PFT_NONZERO)
    full = sum(C.Area(p) for p in whole) / GRID ** 2
    odd = []
    if abs(full - plain) > 1e-6 * max(full, 1.0):
        odd.append("crossed")
        plain = full
    if not holes:
        return plain, tuple(odd)
    cut = C.Pyclipper()
    cut.AddPaths(whole, C.PT_SUBJECT, True)
    for h in holes:
        try:
            ring = _rings(h)
            cut.AddPath(ring if C.Orientation(ring) else ring[::-1], C.PT_CLIP, True)
        except C.ClipperException:
            pass
    left = sum(C.Area(p) for p in cut.Execute(C.CT_DIFFERENCE, C.PFT_NONZERO, C.PFT_NONZERO)) / GRID ** 2
    simple = plain - sum(shoelace(h) for h in holes)
    if abs(left - simple) > 1e-6 * max(plain, 1.0):
        return left, (*odd, "holes")
    return simple, tuple(odd)


def flat(pts, kx: float, ky: float) -> tuple:
    return tuple((p[0] * kx / 1000.0, p[1] * ky / 1000.0) for p in pts)


def convert(value: float, base: str, unit: str) -> float:
    return value * UNITS[base].get(unit, 1.0)


def pitch(v) -> float:
    """A pitch as a slope in percent, from 25, '25%', '30°' or '4:12'."""
    if isinstance(v, (int, float)):
        return float(v)
    m = PITCH.match(str(v or "0"))
    if not m:
        raise ValueError("A slope is a percentage such as 25%, an angle such as 30° or a rise over run such as 4:12.")
    a = float(m.group(1).replace(",", "."))
    if not m.group(2) or m.group(2) == "%":
        return a
    if m.group(3):
        run = float(m.group(3).replace(",", "."))
        if run <= 0:
            raise ValueError("The run of a pitch is more than zero.")
        return a / run * 100.0
    if a >= 89.0:
        raise ValueError("A pitch is below 89°.")
    return math.tan(math.radians(a)) * 100.0


def packed(qty: float, pack: float) -> float:
    return math.ceil(qty / pack - 1e-9) * pack if pack > 0 else qty


SIZE = re.compile(r"(\d+\s*/\s*\d+|\d+(?:[.,]\d+)?)\s*(mm|cm|m|ft|in|'|\"|′|″)?", re.I)
SIZE_MM = {"": 1.0, "mm": 1.0, "cm": 10.0, "m": 1000.0, "ft": 304.8, "'": 304.8, "′": 304.8, "in": 25.4, '"': 25.4, "″": 25.4}


def mm(v) -> float:
    """A size in mm, from a number of mm or a text such as 2.4m, 8'6", 6in or 3/4in."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v or "0").strip()
    total, end, last = 0.0, 0, ""
    for m in SIZE.finditer(s):
        if s[end:m.start()].strip(" -"):
            break
        a = m.group(1).replace(" ", "").replace(",", ".")
        n = float(a.split("/")[0]) / float(a.split("/")[1]) if "/" in a and float(a.split("/")[1]) else float(a) if "/" not in a else 0.0
        u = (m.group(2) or "").lower()
        if not u and last in ("ft", "'", "′"):
            u = "in"
        total += n * SIZE_MM[u]
        last, end = u, m.end()
    if s[end:].strip() or not s:
        raise ValueError("A size is millimetres, or a number with its unit such as 2.4m, 8'6\" or 6in.")
    return total
