"""Drawing files. The visible edges of every view are stored as three dimensional runs, after the image of the model's Z axis on
the sheet and the scale of the view. Where a view stands on its sheet is not known, so the views are laid out in rows at full
size, which is what cutting and measuring need."""

import math
import re
import struct

import numpy as np

from app.doc import tables as T
from app.doc.entities import Arc, Circle, Line, LwPolyline, Text
from app.interchange import safexml
from app.interchange.errors import InterchangeError
from app.interchange.solidworks import info

NAME = re.compile(rb"\xff\xfe\xff(.)((?:[^\x00]\x00|\x00[^\x00]|[^\x00][^\x00]){3,200})", re.S)
MAX_POINTS = 5_000_000
LAYER = "VIEWS"


def views(raw):
    """The views in order: name, image of the Z axis, scale and the edges."""
    n, out = len(raw), []
    i, now = 4, None
    points = 0
    while i + 24 <= n:
        if raw[i : i + 3] == b"\xff\xfe\xff":
            size = raw[i + 3] * 2
            word = raw[i + 4 : i + 4 + size].decode("utf-16-le", "replace")
            if "@" in word and now is not None:
                now["name"] = word
                out.append(now)
                now = None
            i += 4 + size
            continue
        if raw[i + 24 : i + 28] == b"\x02\0\0\0" and raw[i + 40 : i + 44] == b"\x32\0\0\0":
            z = struct.unpack_from("<3d", raw, i)
            scale = struct.unpack_from("<d", raw, i + 32)[0]
            if abs(math.hypot(*z) - 1.0) < 1e-9 and 1e-6 < scale < 1e6:
                now = {"z": z, "scale": scale, "edges": [], "name": ""}
                i += 44
                continue
        if now is not None:
            one, none, count = struct.unpack_from("<III", raw, i + 4)
            end = i + 16 + 12 * count
            if one == 1 and none == 0 and 2 <= count <= 100_000 and end <= n:
                pts = np.frombuffer(raw, "<f4", 3 * count, i + 16).reshape(-1, 3).astype(float)
                if np.all(np.isfinite(pts)) and float(np.abs(pts).max()) < 1000.0:
                    points += count
                    if points > MAX_POINTS:
                        raise InterchangeError("The drawing holds more points than allowed.", "toobig")
                    ring = None
                    if raw[end : end + 9] == b"\0\x01\0\0\0\x0c\0\0\0" and end + 105 <= n:
                        c = np.frombuffer(raw, "<f8", 12, end + 9).reshape(4, 3)
                        if np.all(np.isfinite(c)) and abs(float(np.linalg.norm(c[3])) - 1.0) < 1e-6:
                            ring = c
                            end += 105
                    now["edges"].append((pts, ring))
                    i = end
                    continue
        i += 1
    if now is not None and now["edges"]:
        out.append(now)
    return out


def frame(z):
    """The sheet's own axes for a view, as the images of the model's axes. The Y axis is taken to stand upright, which holds for
    every view that was not turned by hand."""
    z = np.array(z, dtype=float)
    k = math.hypot(z[1], z[2])
    y = np.array([0.0, z[2], -z[1]]) / k if k > 1e-9 else np.array([0.0, 1.0, 0.0])
    if y[1] < -1e-9 or (abs(y[1]) <= 1e-9 and y[2] < 0):
        y = -y
    return np.stack([np.cross(y, z), y, z], axis=1)


def flat(view):
    """The edges of a view as plane shapes in millimetres."""
    M = frame(view["z"])
    out = []
    for pts, ring in view["edges"]:
        P = pts @ M.T * 1000.0
        if ring is not None:
            c, a, b = (ring[k] @ M.T * 1000.0 for k in range(3))
            nz = float((ring[3] @ M.T)[2])
            r = float(np.linalg.norm(a[:2] - c[:2]))
            if abs(abs(nz) - 1.0) < 1e-6 and r > 1e-9:
                if float(np.linalg.norm(a - b)) < 1e-6 and float(np.linalg.norm(P[0] - P[-1])) < 1e-3:
                    out.append(("circle", c, r))
                    continue
                m = P[len(P) // 2]
                s, e, mid = (math.atan2(q[1] - c[1], q[0] - c[0]) for q in (a, b, m))
                if (mid - s) % (2 * math.pi) > (e - s) % (2 * math.pi):
                    s, e = e, s
                out.append(("arc", c, r, s, e))
                continue
        out.append(("run", P[:, :2]))
    return out


def sheet_rows(box):
    rows, notes = [], []
    root = info.xml(box, info.WORDS)
    if root is None:
        return rows, notes
    for e in safexml.each(root, "Sheet"):
        if e.get("Type") != "Sheet":
            continue
        get = lambda k: next(((c.text or "").strip() for c in e if safexml.tag(c) == k), "")
        rows.append({
            "name": e.get("Name") or "Sheet", "paper": get("PaperSize"), "scale": "%s:%s" % tuple(("%g" % float(get(k) or 1)) if re.fullmatch(r"[\d.]+", get(k) or "1") else "1" for k in ("ScaleNumerator", "ScaleDenominator")),
            "views": [(c.get("Name") or "", (c.text or "").strip()) for c in e if safexml.tag(c) == "View"],
        })
    notes = [" ".join((e.text or "").split()) for e in safexml.each(root, "Note")]
    return rows, [x for x in notes if x]


def drawing(box, path, report):
    from app.doc.model import Drawing
    from app.interchange.solidworks.bring import carry_properties

    rows, notes = sheet_rows(box)
    got = views(box.read("Contents/VBLists"))
    if not got and not rows:
        raise InterchangeError("The drawing file stores no sheets or views that can be read.", "empty")
    d = Drawing(True)
    d.header["INSUNITS"] = 4
    d.table_set("layers", T.new_layer(LAYER, color=7))
    d.table_set("layers", T.new_layer("VIEW NAMES", color=3))
    x = y = tall = 0.0
    wide = 0.0
    shapes = 0
    for view in got:
        items = flat(view)
        pts = np.concatenate([s[1] if s[0] == "run" else np.array([s[1][:2] - s[2], s[1][:2] + s[2]]) for s in items]) if items else np.zeros((1, 2))
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        size = hi - lo
        gap = max(10.0, 0.15 * float(size.max()))
        if x > 0 and x + size[0] > max(400.0, wide):
            x, y = 0.0, y - tall
            tall = 0.0
        shift = np.array([x, y - size[1]]) - lo
        for s in items:
            shapes += 1
            if s[0] == "circle":
                e = Circle(center=[*(s[1][:2] + shift).tolist(), 0.0], radius=s[2])
            elif s[0] == "arc":
                e = Arc(center=[*(s[1][:2] + shift).tolist(), 0.0], radius=s[2], start_angle=s[3], end_angle=s[4])
            elif len(s[1]) == 2:
                e = Line(start=[*(s[1][0] + shift).tolist(), 0.0], end=[*(s[1][1] + shift).tolist(), 0.0])
            else:
                e = LwPolyline.from_points((s[1] + shift).tolist())
            e.layer = LAYER
            d.add_entity(e, "model")
        model, _at, title = view["name"].partition("@")
        label = "%s, %s, scale on the sheet %g" % (title or "View", re.sub(r"-\d+$", "", model), view["scale"])
        h = min(3.5, max(0.5, float(size[0]) / (0.95 * len(label))))
        t = Text(position=[float(x), float(y - size[1] - 2.2 * h), 0.0], align_point=None, height=h, text=label)
        t.layer = "VIEW NAMES"
        d.add_entity(t, "model")
        x += size[0] + gap
        wide = max(wide, size[0])
        tall = max(tall, size[1] + 4 * h + gap)
    models = sorted({m for r in rows for _n, m in r["views"] if m})
    for r in rows:
        report.note("Sheet %s, paper %s, scale %s, %d view%s." % (r["name"], r["paper"].replace("_", " ").strip() or "not named", r["scale"], len(r["views"]), "" if len(r["views"]) == 1 else "s"))
    if models:
        report.note("The views show: %s." % ", ".join(models[:20]))
    if got:
        report.note("%d view%s read as lines, arcs and circles at full size, side by side in model space. Their place on the sheet is not stored in a form FormCAD reads." % (len(got), "" if len(got) == 1 else "s"))
    else:
        report.warn("The file stores no view lines, so only the list of sheets came in.")
    report.drop("dimension, table and title block of the drawing file")
    if notes:
        report.drop("note text without a place", len(notes))
        report.extra["notes"] = notes[:300]
    report.extra["sheets"] = rows
    report.count("views", len(got))
    report.count("sheets", len(rows))
    report.count("objects", shapes)
    carry_properties(d, info.properties(box), report)
    return d
