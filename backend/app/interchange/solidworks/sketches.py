"""The feature list of a part and the outlines of its sketches, worked out from sample files.

The list, with names, kinds and dimensions, is XML. The sketches are in the stream of resolved features: every entity begins with
a mark, then flags, the number 1.0 and its own data. A point is 1e 00 and two numbers in metres. A curve is the numbers of its
two end points among the points of the sketch, and for an arc or a circle the way it turns, 1 anticlockwise or -1 clockwise, and the
number of its centre."""

import math
import re
import struct

from app.interchange import safexml
from app.interchange.solidworks import info

MARK = re.compile(rb"\xff{8}\x00\x00\x80\xbf")
NAME = re.compile(rb"\xff\xfe\xff[\x01-\xff]((?:[\x20-\x7e]\x00)+)")
ONE = struct.pack("<d", 1.0)
POINT = b"\x1e\x00"
MAX_POINTS = 20000
QUIET = {"Origin", "Plane", "Annotations", "Surface Bodies", "Solid Bodies", "Ambient", "Directional", "Equations", "Exploded Views", "Sensors", "Design Binder",
         "Comments", "Sheet-Metal Master", "SolidWorks Materials", "SOLIDWORKS Materials", "Lights, Cameras and Scene", "Selection Sets", "History", "Markups",
         "Favorites", "Notes", "Notes Area", "Tables", "Design Table", "Point", "Spot"}


def rows(box) -> list:
    """The features in the order they were made: id, tag, name, kind and dimensions."""
    out = []
    for e in info.xml(box, info.WORDS) if info.xml(box, info.WORDS) is not None else ():
        tag, kind = safexml.tag(e), e.get("Type") or ""
        if tag == "Configuration" or kind in QUIET or not (e.get("id") or "").isdigit():
            continue
        dims = {}
        for d in e:
            if safexml.tag(d) == "Dimension" and d.get("Name"):
                m = re.search(r"-?\d+(?:\.\d+)?", re.sub(r"<[^>]*>", "", d.text or ""))
                if m:
                    dims[d.get("Name")] = (float(m.group()), len(m.group().partition(".")[2]))
        below = [int(v) for v in re.findall(r"\d+", e.get("DissectableChildren") or "")]
        out.append({"id": int(e.get("id")), "tag": tag, "name": e.get("Name") or "", "kind": kind or tag, "dims": dims, "below": below})
    return sorted(out, key=lambda r: r["id"])


def entities(raw: bytes) -> tuple:
    """Points in millimetres and curves (real, first point, last point, centre or None) of one sketch."""
    at = [m.end() for m in MARK.finditer(raw)]
    points, curves = [], []
    for n, i in enumerate(at):
        p = raw[i:at[n + 1] - 12 if n + 1 < len(at) else len(raw)]
        one = p.find(ONE, 12, 80)
        if one < 0:
            k = p.find(ONE + POINT)
            if 0 <= k <= len(p) - 26:
                points.append(tuple(v * 1000.0 for v in struct.unpack_from("<2d", p, k + 10)))
            continue
        q = p[one + 8:]
        if len(q) >= 22 and q[4:8] in (b"\1\0\0\0", b"\0\0\0\0") and struct.unpack_from("<d", q, 8)[0] in (1.0, -1.0):
            a, b = struct.unpack_from("<2H", q)
            turn, c = struct.unpack_from("<iH", q, 16)
            if turn == -1:
                a, b = b, a
            curves.append((struct.unpack_from("<I", p, 12)[0] != 0, a, b, c if turn in (1, -1) else None))
        elif q[:2] == POINT and len(q) >= 18:
            points.append(tuple(v * 1000.0 for v in struct.unpack_from("<2d", q, 2)))
        if len(points) > MAX_POINTS:
            break
    return points, curves


def outline(raw: bytes):
    """The lines, arcs and circles of a sketch as numbers, or None when something in it was not understood."""
    points, curves = entities(raw)
    out, open_ends = [], {}
    for real, a, b, c in curves:
        if max(a, b, c or 0) >= len(points):
            if real:
                return None
            continue
        pa, pb = points[a], points[b]
        if not all(math.isfinite(v) and abs(v) < 1e7 for v in (*pa, *pb)):
            return None
        if c is None:
            if math.dist(pa, pb) < 1e-7:
                if real:
                    return None
                continue
            out.append({"t": "line", "a": pa, "b": pb, "real": real})
        else:
            m = points[c]
            r, r2 = math.dist(pa, m), math.dist(pb, m)
            if r < 1e-7 or abs(r - r2) > 1e-4 * r + 1e-6:
                if real:
                    return None
                continue
            out.append({"t": "circle", "c": m, "r": r, "real": real} if a == b else {"t": "arc", "a": pa, "b": pb, "c": m, "r": r, "real": real})
        if real and a != b:
            for p in (pa, pb):
                k = (round(p[0], 4), round(p[1], 4))
                open_ends[k] = open_ends.get(k, 0) + 1
    return {"curves": out, "points": points, "closed": all(n == 2 for n in open_ends.values()) and any(x["real"] for x in out)}


def read(box, config: int, listed: list) -> dict:
    """The outlines of all sketches of one configuration by name; the ones that were not understood are None."""
    raw = box.read("Contents/Config-%d-ResolvedFeatures" % config)
    marks = [(m.start(), m.group(1).decode("utf-16le")) for m in NAME.finditer(raw)]
    names = {r["name"] for r in listed}
    wanted = {r["name"] for r in listed if r["tag"] == "Sketch"}
    out: dict = {}
    for k, (at, name) in enumerate(marks):
        if name in wanted and name not in out:
            end = next((x for x, other in marks[k + 1:] if other in names and other != name), len(raw))
            out[name] = outline(raw[at:end])
    return out
