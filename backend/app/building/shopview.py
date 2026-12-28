"""What makes a workshop drawing of a long member readable: a scale chosen by its depth, the plain length between its ends left out, and sizes that never lie on each other."""

SCALES = (5, 10, 20, 25, 50)
EDGE = 18.0
MIDDLE = 22.0


def fitting(p: dict) -> int:
    """The scale at which the section is about 20 to 45 mm deep on paper."""
    high = max(float(p.get("d") or 0.0), 1.0)
    return next((s for s in SCALES if high / s <= 45.0), SCALES[-1])


def _text(x: float, y: float, s: str, al: str, rot: float = 0.0) -> dict:
    return {"k": "t", "L": "A-DIMS", "e": "", "p": [x, y], "s": s, "h": 2.0, "al": al, "rot": rot}


def _pl(*pts) -> dict:
    return {"k": "pl", "L": "A-DIMS", "e": "", "pts": [list(q) for q in pts]}


def chain(dim, vals: list, size: float, at, way: list, off: float, scale: float) -> list:
    """Sizes from edge to edge where every number has room, else every place measured from the first edge, the numbers set apart with leaders."""
    if not vals:
        return []
    marks = [0.0] + vals + [size]
    words = lambda v: "%g" % round(v, 1)
    if all(b - a <= 0.5 or (b - a) / scale >= 1.6 * len("%d" % round(b - a)) + 0.6 for a, b in zip(marks, marks[1:])):
        return [q for a, b in zip(marks, marks[1:]) if b - a > 0.5 for q in dim(at(a), at(b), way, off * scale, scale)]
    out, step, last = [], 3.0 * scale, None
    spots = []
    for v in [0.0] + vals:
        y = v if last is None else max(v, last + step)
        spots.append(y)
        last = y
    lift = max(0.0, (spots[-1] - vals[-1] - (vals[0] - spots[1] if len(spots) > 1 else 0.0)) / 2.0)
    spots = [spots[0] - (step if spots[1] - lift < spots[0] + step else 0.0)] + [y - lift for y in spots[1:]]
    for i in range(1, len(spots)):
        spots[i] = max(spots[i], spots[i - 1] + step)
    put = lambda v, k: [at(v)[0] + way[0] * k * scale, at(v)[1] + way[1] * k * scale]
    upright = way[0] != 0
    for v, y in zip([0.0] + vals, spots):
        out.append(_pl(put(v, 1.5), put(v, off - 5.0), put(y, off - 1.0), put(y, off + 0.5)))
        out.append(_text(*put(y, off + 1.0), words(v), "mr" if way[0] < 0 else "ml" if upright else "mr" if way[1] < 0 else "ml", 0.0 if upright else 90.0))
    return out


def squeeze(prims: list, spots: list, L: float, scale: float, bands: list) -> list:
    """Leaves out the plain stretches between the places in `spots`. Every number was written before, so it stays the true one."""
    edge, middle = EDGE * scale, MIDDLE * scale
    marks = sorted({min(max(float(x), 0.0), L) for x in spots} | {0.0, L})
    cuts = [(a + edge, b - edge) for a, b in zip(marks, marks[1:]) if b - a > 2.0 * edge + 2.0 * middle]
    if not cuts:
        return prims

    def to(x: float) -> float:
        out = x
        for a, b in cuts:
            if x >= b:
                out -= b - a - middle
            elif x > a:
                out -= (x - a) * (1.0 - middle / (b - a))
        return out
    out = []
    for q in prims:
        r = dict(q)
        for k in ("p", "c"):
            if k in q:
                r[k] = [to(q[k][0]), q[k][1]]
        if "pts" in q:
            r["pts"] = [[to(x), y] for x, y in (s[:2] for s in q["pts"])]
        if "loops" in q:
            r["loops"] = [[[to(s[0]), s[1]] for s in ring] for ring in q["loops"]]
        out.append(r)
    z = 1.5 * scale
    for a, b in cuts:
        m = to((a + b) / 2.0)
        for lo, hi in bands:
            y = (lo + hi) / 2.0
            for dx in (-z, z):
                out.append(_pl([m + dx, lo - 2.0 * scale], [m + dx, y - z], [m + dx - z, y - z / 3.0], [m + dx + z, y + z / 3.0], [m + dx, y + z], [m + dx, hi + 2.0 * scale]))
    return out
