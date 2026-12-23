"""Reinforcing bars. A Revit file keeps no 3D shape of a bar but its centre line, the places it is repeated at, its size and
the box it fills, against which the line is checked."""

import math

import numpy as np

from app.building import model as M
from app.building import rebar
from app.interchange.revit import names as N
from app.interchange.revit.decode import bare, ident
from app.interchange.revit.picture import transform

FOOT = N.FOOT
MAX_BARS = 2000


def number(x) -> float:
    return float(bare(x) or 0.0)


def arc(c, k: int) -> np.ndarray:
    o, x, y, r = (np.asarray(c[n], float) for n in ("m_center", "m_xVec", "m_yVec", "m_radius"))
    a = np.linspace(*(float(v) for v in c["m_endParams"]), k)
    return o + r * (np.cos(a)[:, None] * x + np.sin(a)[:, None] * y)


def line(c) -> np.ndarray:
    o, u = np.asarray(c["m_origin"], float), np.asarray(c["m_dirVec"], float)
    return np.asarray([o + u * float(k) for k in c["m_endParams"]])


def path(curves) -> tuple:
    """The centre line as corners, with bends up to a right angle drawn sharp as FormCAD keeps them, and as it runs."""
    pts, true = [], []
    for i, c in enumerate(curves):
        if c.kind == "GLine":
            a = line(c)
            true += list(a)
            pts += list(a)
        elif c.kind == "GArc":
            true += list(arc(c, 9))
            turn = abs(float(c["m_endParams"][1]) - float(c["m_endParams"][0]))
            if turn < math.radians(95.0) and 0 < i < len(curves) - 1 and curves[i - 1].kind == curves[i + 1].kind == "GLine":
                a = arc(c, 3)
                mid, r = np.asarray(c["m_center"], float), float(c["m_radius"])
                way = a[1] - mid
                if pts:
                    pts.pop()
                pts.append(mid + way / np.linalg.norm(way) * r / math.cos(turn / 2.0))
                pts.append(None)
            else:
                pts += list(arc(c, max(3, int(turn / math.radians(30.0)) + 1)))
        else:
            raise ValueError("a bar runs along a curve of another kind")
    out, skip = [], False
    for p in pts:
        if p is None:
            skip = True
            continue
        if skip:
            skip = False
            continue
        if not out or np.linalg.norm(p - out[-1]) > 1e-6:
            out.append(p)
    return np.asarray(out), np.asarray(true)


def bars(o, diameter: float) -> list | None:
    """All bars of a set in millimetres, or None when they do not fill the stored box."""
    inst = o["m_oInstance"]
    cache = inst["m_oCacheData"]
    rows = cache["m_selfIntersectingCenterlineCurves"]
    places = [transform(t) for t in inst["m_barPositionsRelativeToFirstBarArr"]] or [np.eye(4)]
    own = [transform(t) for t in inst.get("m_individualBarsTrf") or ()]
    shown = list(inst.get("m_includedBars") or ())
    if not rows or len(places) > MAX_BARS or len(rows) not in (1, len(places)):
        return None
    made, true = [], []
    for i, at in enumerate(places):
        if i < len(shown) and not shown[i]:
            continue
        if i < len(own):
            at = own[i] @ at
        row = rows[i if len(rows) > 1 else 0]
        curves = row["m_centerlineCurves"] if isinstance(row, dict) else row
        p, q = path(curves)
        if len(rows) > 1:
            at = np.eye(4)
        made.append((p @ at[:3, :3].T + at[:3, 3]) * FOOT)
        true.append((q @ at[:3, :3].T + at[:3, 3]) * FOOT)
    if not made:
        return None
    allp = np.concatenate(true)
    box = np.asarray(bare(cache["m_bbox"]), float) * FOOT
    slack = diameter / 2.0 + 2.0
    lo, hi = allp.min(axis=0) - box[0], box[1] - allp.max(axis=0)
    if min(lo.min(), hi.min()) < -2.0 or max(lo.max(), hi.max()) > slack:
        return None
    return made


def add(h: dict, facts, num: int, hosts: dict, level_of) -> dict | None:
    o = facts.get(num) or {}
    try:
        tid = ident(o["m_oInstance"]["m_barTypeId"])
        kind = facts.get(tid) or {}
        d = number(kind.get("m_barNominalDiameter")) * FOOT
        got = bars(o, d) if d >= 4.0 else None
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return None
    if not got:
        return None
    psets = facts.about(num, tid, "Rebar", -1, o)
    psets["Element"].update({"Bars": len(got), "Bar length (mm)": round(number(o["m_oInstance"].get("m_barLength")) * FOOT, 1), "Cover": "not read"})
    sid = level_of(min(float(p[:, 2].min()) for p in got))
    raw = {"kind": "rebar", "storey": sid, "name": facts.label(tid) or "Bars", "psets": psets, "bars": [[[round(float(c), 3) for c in q] for q in p] for p in got], "diameter": round(d, 3),
           "host": hosts.get(ident(o.get("m_hostId")), ""), "covers": {k: 0.0 for k in rebar.FACES}, "grade": "-", "mark": str(o.get("m_schedMark") or "")[:20]}
    try:
        return M.add(h, raw)
    except (M.BuildingError, ValueError):
        return None
