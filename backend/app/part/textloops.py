import math

import numpy as np

SCALE = 1.0e5
STROKE = 0.14
MAX_LOOPS = 3000
SHORT = 1.0e-6


class TextLoops(ValueError):
    pass


def laid(d, e):
    from app.text import fonts, mtext, single

    style = d.tables["textstyles"].get(e.style) or {}
    fs = fonts.FontSet(fonts.resolve(style.get("font", "txt")))
    height = float(style.get("height") or 0.0) or float(e.height)
    wide, slant = float(style.get("width_factor", 1.0) or 1.0), float(style.get("oblique", 0.0) or 0.0)
    at = (float(e.position[0]), float(e.position[1]))
    if e.kind == "text":
        to = (float(e.align_point[0]), float(e.align_point[1])) if e.align_point else None
        return height, single.layout(fs, e.text or "", height, float(e.width_factor or 1.0) * wide, float(e.oblique or 0.0) + slant, bool(style.get("backwards")), bool(style.get("upside_down")), int(e.halign), int(e.valign), at, to, float(e.rotation), False)
    return height, mtext.layout(fs, e.contents or "", height, float(e.width or 0.0), int(e.attachment or 1), float(e.rotation), at, float(e.line_spacing or 1.0), int(e.line_spacing_style or 1), e.columns or {}, wide, slant, False, fs.desc)


def cleaned(ring, tol):
    pts = [p for i, p in enumerate(ring) if math.dist(p, ring[i - 1]) > tol]
    out = []
    n = len(pts)
    for i in range(n):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        if abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) > tol * max(math.dist(a, c), tol):
            out.append(b)
    return out


def rings(d, e) -> list:
    import pyclipper as pc

    height, got = laid(d, e)
    k = SCALE / max(height, SHORT)
    outlines, strokes = [], []
    for p in got.prims:
        if p.get("t") != "pl":
            continue
        xy = np.asarray(p["pts"], dtype=float).reshape(-1, 2)
        if len(xy) >= 2:
            (outlines if p.get("closed") and len(xy) >= 3 else strokes).append([(int(round(x * k)), int(round(y * k))) for x, y in xy])
    paths = list(outlines)
    if strokes:
        off = pc.PyclipperOffset(2.0, SCALE * 0.004)
        off.AddPaths(strokes, pc.JT_ROUND, pc.ET_OPENROUND)
        paths += list(off.Execute(SCALE * STROKE / 2.0))
    if not paths:
        return []
    clip = pc.Pyclipper()
    clip.AddPaths(paths, pc.PT_SUBJECT, True)
    out = [cleaned([[x / k, y / k] for x, y in ring], height * 2e-4) for ring in clip.Execute(pc.CT_UNION, pc.PFT_NONZERO, pc.PFT_NONZERO)]
    out = [r for r in out if len(r) >= 3]
    if len(out) > MAX_LOOPS:
        raise TextLoops("The text has too many outlines for a sketch; use less of it.")
    return out
