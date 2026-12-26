"""A DWG file holds a spline by its control points or by its fit points, not by both. FormCAD writes the control points, which every
program draws alike, and keeps the fit points and tangents beside them. They count only while the control points are the same."""

import hashlib
import struct
from collections import namedtuple

APP = "FORMCAD_FIT"
MARK = "FCFIT"
MAX_POINTS = 1200
Tag = namedtuple("Tag", "code value")


def _seal(points) -> str:
    return hashlib.sha256(b"".join(struct.pack("<3d", *(float(c) + 0.0 for c in p)) for p in points)).hexdigest()[:32]


def tags(e, control) -> list:
    fit = [tuple(map(float, p)) for p in e.fit_points]
    if not fit or len(fit) > MAX_POINTS or e.has_xdata(APP):
        return []
    d = e.dxf
    out = [Tag(1000, MARK), Tag(1000, _seal(control)), Tag(1040, float(d.get("fit_tolerance", 0.0) or 0.0))]
    for name in ("start_tangent", "end_tangent"):
        v = d.get(name) if d.hasattr(name) else None
        out.append(Tag(1070, int(v is not None)))
        out.append(Tag(1010, tuple(map(float, v)) if v is not None else (0.0, 0.0, 0.0)))
    return out + [Tag(1010, p) for p in fit]


def given_back(e, rows: list) -> None:
    """Puts the fit points into a spline whose control points nobody has changed."""
    if len(rows) < 8 or rows[1][1] != _seal([tuple(p) for p in e.control_points]):
        return
    e.fit_points = [v for _c, v in rows[7:]]
    if rows[2][1]:
        e.dxf.fit_tolerance = rows[2][1]
    for name, at in (("start_tangent", 3), ("end_tangent", 5)):
        if rows[at][1]:
            e.dxf.set(name, rows[at + 1][1])


def is_mark(app: str, rows: list) -> bool:
    return app.upper() == APP and rows[:1] == [(1000, MARK)]


def prepare(doc) -> None:
    """Names FormCAD in a document that has splines with both kinds of points."""
    if APP not in doc.appids and any(len(e.fit_points) and len(e.control_points) for e in doc.entitydb.values() if e.dxftype() == "SPLINE"):
        doc.appids.add(APP)
