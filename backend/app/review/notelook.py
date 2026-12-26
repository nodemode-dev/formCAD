"""How a markup looks: the drawing that is stored in the PDF beside it, so every program shows the same picture."""

import math

from pypdf.generic import DictionaryObject, NameObject

from app.review import pictures
from app.review.pdffile import dic, name, num, nums, stream

MM = 72.0 / 25.4
COLOURS = {"red": (1.0, 0.0, 0.0), "blue": (0.0, 0.0, 1.0), "green": (0.0, 0.6, 0.0), "orange": (1.0, 0.5, 0.0), "amber": (1.0, 0.6, 0.0), "black": (0.0, 0.0, 0.0), "yellow": (1.0, 0.9, 0.0), "white": (1.0, 1.0, 1.0)}
DASHES = {"dash": (6.0, 4.0), "dot": (1.0, 3.0), "dashdot": (6.0, 3.0, 1.0, 3.0)}
WIDTH = 1.5
SIZE = 10.0
CAP = 0.718
TEXTY = ("text", "textbox", "callout", "stamp")


def rgb(c: str, default=(1.0, 0.0, 0.0)) -> tuple:
    c = str(c or "").strip().lower()
    if c in COLOURS:
        return COLOURS[c]
    if len(c) == 7 and c[0] == "#":
        try:
            return tuple(int(c[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
        except ValueError:
            pass
    return default


def colour_name(v) -> str:
    v = [min(1.0, max(0.0, float(x))) for x in v]
    if len(v) == 1:
        v = v * 3
    if len(v) == 4:
        v = [(1 - v[i]) * (1 - v[3]) for i in range(3)]
    if len(v) != 3:
        return ""
    for k, c in COLOURS.items():
        if max(abs(a - b) for a, b in zip(v, c)) < 0.004:
            return k
    return "#%02x%02x%02x" % tuple(round(x * 255) for x in v)


def _n(v: float) -> str:
    return "%.3f" % v


def _pt(*p) -> str:
    return " ".join(_n(v) for v in p)


def bounds(pts) -> tuple:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def path(pts: list, closed: bool = False) -> str:
    return " ".join("%s %s" % (_pt(*p), "l" if i else "m") for i, p in enumerate(pts)) + (" h" if closed else "")


def ring(x0, y0, x1, y1) -> list:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def cloud(pts: list, r: float = 8.0) -> str:
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))
    if area < 0:
        pts = pts[::-1]
    out = [_pt(*pts[0]) + " m"]
    for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
        long = math.hypot(bx - ax, by - ay)
        if long < 1e-6:
            continue
        n = max(1, round(long / (2 * r)))
        dx, dy = (bx - ax) / n, (by - ay) / n
        nx, ny = dy * 0.66, -dx * 0.66
        for i in range(n):
            px, py = ax + dx * i, ay + dy * i
            out.append(_pt(px + nx, py + ny, px + dx + nx, py + dy + ny, px + dx, py + dy) + " c")
    return " ".join(out) + " h"


def ellipse(x0, y0, x1, y1) -> str:
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    c = 0.5522847498
    p = [(cx + rx, cy), (cx + rx, cy + c * ry), (cx + c * rx, cy + ry), (cx, cy + ry), (cx - c * rx, cy + ry), (cx - rx, cy + c * ry), (cx - rx, cy), (cx - rx, cy - c * ry), (cx - c * rx, cy - ry), (cx, cy - ry), (cx + c * rx, cy - ry), (cx + rx, cy - c * ry), (cx + rx, cy)]
    return _pt(*p[0]) + " m " + " ".join(" ".join(_pt(*q) for q in p[i:i + 3]) + " c" for i in range(1, 13, 3)) + " h"


def head(tip, tail, size: float) -> str:
    a = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
    q = [(tip[0] - size * math.cos(a + s), tip[1] - size * math.sin(a + s)) for s in (0.4, -0.4)]
    return path([tip, *q], True) + " f"


def _pdf_string(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _latin(s: str) -> bool:
    try:
        s.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


_faces: dict = {}


HELV = dict(zip(map(chr, range(32, 127)), (278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, *[556] * 10, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833,
                                             722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500,
                                             722, 500, 500, 500, 334, 260, 334, 584)))


def _w(s: str, size: float) -> float:
    import unicodedata

    return sum(HELV.get(c) or HELV.get(unicodedata.normalize("NFD", c)[0], 556) for c in s) * size / 1000.0


def _shaped(s: str, bold: bool) -> tuple:
    from app.text import fonts, shaping

    fs = _faces.get(bold)
    if fs is None:
        face = next((f for f in (fonts.resolve(n, bold) for n in ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "Noto Sans", "Open Sans")) if not f.is_stroke), None)
        fs = _faces[bold] = fonts.FontSet(face or fonts.resolve("Arial", bold))
    chars = list(s)
    got, levels, para = shaping.shape(fs, chars)
    return [got[i] for i in shaping.visual(chars, levels, para)], fs


def wide(s: str, size: float, bold: bool = False) -> float:
    if _latin(s):
        return _w(s, size) * (1.08 if bold else 1.0)
    return sum(c.adv + c.trail for c in _shaped(s, bold)[0]) * size * CAP


def wrap(s: str, size: float, room: float) -> list:
    out = []
    for para in str(s).replace("\t", "    ").split("\n"):
        line = ""
        for word in para.split(" "):
            cand = line + " " + word if line else word
            if line and wide(cand, size) > room:
                out.append(line)
                line = word
            else:
                line = cand
            while len(line) > 1 and wide(line, size) > room:
                k = max(1, next((i for i in range(len(line), 0, -1) if wide(line[:i], size) <= room), 1))
                out.append(line[:k])
                line = line[k:]
        out.append(line)
    return out


def write(s: str, x: float, y: float, size: float, way: tuple, bold: bool = False) -> str:
    """One line of text from its left end on the base line, in the direction way. Letters outside the standard fonts are drawn as shapes."""
    c, sn = way
    if _latin(s):
        return "BT /%s %s Tf %s Tm (%s) Tj ET" % ("F2" if bold else "F1", _n(size), _pt(c, sn, -sn, c, x, y), _pdf_string(s))
    k = size * CAP
    out, pen = ["q %s cm" % _pt(c * k, sn * k, -sn * k, c * k, x, y)], 0.0
    for cl in _shaped(s, bold)[0]:
        for g, gx, gy in cl.glyphs:
            rings = getattr(g, "contours", None) or []
            lines = getattr(g, "strokes", None) or []
            if len(rings):
                out.append(" ".join(" ".join("%.4f %.4f %s" % (p[0] + pen + gx, p[1] + gy, "l" if i else "m") for i, p in enumerate(r)) + " h" for r in rings) + " f")
            elif len(lines):
                out.append("0.09 w " + " ".join(" ".join("%.4f %.4f %s" % (p[0] + pen + gx, p[1] + gy, "l" if i else "m") for i, p in enumerate(r)) for r in lines) + " S")
        pen += cl.adv + cl.trail
    out.append("Q")
    return "\n".join(out)


WAYS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}


def _block(rows: list, x: float, y: float, size: float, turn: int, bold_first: bool = False) -> list:
    """Lines of text below the point x, y as it is seen on the turned page."""
    c, s = WAYS[turn]
    return [write(r, x + s * (i * 1.3 + 1.02) * size, y - c * (i * 1.3 + 1.02) * size, size, (c, s), bold_first and i == 0) for i, r in enumerate(rows) if r]


def _far(x, y, w, h, turn) -> tuple:
    c, s = WAYS[turn]
    return bounds([(x, y), (x + c * w + s * h, y + s * w - c * h)])


def _corner(x0, y0, x1, y1, turn) -> tuple:
    return {0: (x0, y1), 90: (x0, y0), 180: (x1, y0), 270: (x1, y1)}[turn]


def four(m: dict) -> list:
    """The points of a markup in sheet millimetres; a marked line of text that was given as a box gets its four corners."""
    p = m["pts"]
    if m["kind"] not in ("highlight", "underline", "strikeout", "squiggly") or len(p) >= 4 and len(p) % 4 == 0:
        return p
    x0, y0, x1, y1 = bounds(p)
    return ring(x0, y0, x1, y1)


def quads(pts: list) -> list:
    """Corner points of the marked lines of text, each as top left, top right, bottom right, bottom left."""
    if len(pts) >= 4 and len(pts) % 4 == 0:
        return [pts[i:i + 4] for i in range(0, len(pts), 4)]
    x0, y0, x1, y1 = bounds(pts)
    return [[(x0, y1), (x1, y1), (x1, y0), (x0, y0)]]


def strokes(m: dict, pts: list) -> list:
    cuts = [c for c in m.get("cuts") or [] if 0 < c < len(pts)]
    return [pts[a:b] for a, b in zip([0, *cuts], [*cuts, len(pts)]) if b > a]


def draw(book, m: dict, pts: list, turn: int) -> dict:
    """The look of a markup whose points are in page units: its form, the rectangle it fills, and for text the box around it."""
    kind = m["kind"]
    col = rgb(m.get("colour"))
    w = float(m.get("width") or 0.0) * MM or WIDTH
    size = float(m.get("font_size") or 0.0) * MM or SIZE
    see = min(1.0, max(0.05, float(m.get("opacity") if m.get("opacity") is not None else 1.0)))
    fill = rgb(m["fill"], None) if m.get("fill") else None
    said = str(m.get("text") or "")
    ops, res = [], DictionaryObject()
    c, s = WAYS[turn]
    x0, y0, x1, y1 = bounds(pts)
    pad, box, note = w / 2 + 1.0, None, None
    paint = "B" if fill else "S"
    dash = m.get("dash")
    d = DASHES.get(dash) if isinstance(dash, str) else [float(v) * MM for v in dash or []]
    ops.append("%s RG %s rg %s w 1 j 1 J" % (_pt(*col), _pt(*(fill or col)), _n(w)))
    if d and kind not in TEXTY:
        ops.append("[%s] 0 d" % " ".join(_n(v if isinstance(dash, list) else v * max(1.0, w / 1.5)) for v in d))
    solid = "%s rg [] 0 d" % _pt(*col)
    if kind == "cloud":
        ops.append("%s %s" % (cloud(ring(x0, y0, x1, y1) if len(pts) < 3 else list(pts)), paint))
        pad += 7.0
    elif kind in ("rect", "link"):
        ops.append(("[3 2] 0 d " if kind == "link" else "") + "%s %s" % (path(ring(x0, y0, x1, y1), True), "S" if kind == "link" else paint))
    elif kind == "ellipse":
        ops.append("%s %s" % (ellipse(x0, y0, x1, y1), paint))
    elif kind == "highlight":
        see = float(m.get("opacity") if m.get("opacity") is not None else 0.4)
        for q in quads(pts):
            ops.append("%s rg %s f" % (_pt(*col), path(q, True)))
        pad = 0.0
    elif kind in ("underline", "strikeout", "squiggly"):
        for a, b, c1, d1 in quads(pts):
            t = 0.45 if kind == "strikeout" else 0.08
            p, q = [(d1[i] + (a[i] - d1[i]) * t) for i in (0, 1)], [(c1[i] + (b[i] - c1[i]) * t) for i in (0, 1)]
            if kind == "squiggly":
                long = math.dist(p, q)
                n = max(2, int(long / 3.0))
                off = ((a[0] - d1[0]) * 0.07, (a[1] - d1[1]) * 0.07)
                ops.append(path([(p[0] + (q[0] - p[0]) * i / n + off[0] * (i % 2), p[1] + (q[1] - p[1]) * i / n + off[1] * (i % 2)) for i in range(n + 1)]) + " S")
            else:
                ops.append(path([p, q]) + " S")
    elif kind in ("polygon", "area", "volume"):
        ops.append("%s %s" % (path(pts, True), paint))
        note = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)) if kind != "polygon" else None
    elif kind in ("line", "arrow"):
        ops.append(path([pts[0], pts[-1]]) + " S")
        if kind == "arrow":
            ops += [solid, head(pts[0], pts[-1], 6.0 + 2.0 * w)]
            pad += 5.0 + w
    elif kind in ("dimension", "perimeter"):
        ops += [path(pts) + " S", solid]
        if kind == "dimension":
            ops += [head(pts[0], pts[1], 4.0 + 2.0 * w), head(pts[-1], pts[-2], 4.0 + 2.0 * w)]
        i = (len(pts) - 1) // 2
        note = ((pts[i][0] + pts[i + 1][0]) / 2, (pts[i][1] + pts[i + 1][1]) / 2)
        pad += 5.0 + w
    elif kind == "angle":
        ops.append(path(pts[:3]) + " S")
        a, v, b = pts[0], pts[1], pts[2]
        r = 0.4 * min(math.dist(a, v), math.dist(b, v))
        t0, t1 = math.atan2(a[1] - v[1], a[0] - v[0]), math.atan2(b[1] - v[1], b[0] - v[0])
        turn_by = (t1 - t0 + math.pi) % math.tau - math.pi
        ops.append(path([(v[0] + r * math.cos(t0 + turn_by * i / 16), v[1] + r * math.sin(t0 + turn_by * i / 16)) for i in range(17)]) + " S")
        note = (v[0] + r * math.cos(t0 + turn_by / 2), v[1] + r * math.sin(t0 + turn_by / 2))
    elif kind == "count":
        r = 2.2 * MM / 2
        for p in pts:
            ops.append("%s S %s S" % (ellipse(p[0] - r, p[1] - r, p[0] + r, p[1] + r), path([(p[0] - r * 0.5, p[1]), (p[0] - r * 0.1, p[1] - r * 0.4), (p[0] + r * 0.6, p[1] + r * 0.5)])))
        pad += r
    elif kind == "ink":
        for q in strokes(m, pts):
            ops.append(path(q if len(q) > 1 else q * 2) + " S")
    elif kind == "image":
        try:
            pic = pictures.load(m.get("image") or "")
        except pictures.PictureError:
            pic = None
        if pic is None:
            ops += [path(ring(x0, y0, x1, y1), True) + " S", *_block(wrap(said or "Image", 8.0, max(20.0, x1 - x0)), *_corner(x0, y0, x1, y1, turn), 8.0, turn)]
        else:
            res[name("XObject")] = dic(Im=image(book, pic))
            pw, ph = pictures.size(pic)
            across, high = (x1 - x0, y1 - y0) if turn in (0, 180) else (y1 - y0, x1 - x0)
            k = min(across / pw, high / ph)
            a, b, cc, dd, e, f = pictures.placed(pic, -pw * k / 2, -ph * k / 2, pw * k, ph * k)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ops.append("q %s cm /Im Do Q" % _pt(a * c - b * s, a * s + b * c, cc * c - dd * s, cc * s + dd * c, e * c - f * s + cx, e * s + f * c + cy))
        pad = 0.0
    elif kind in ("text", "textbox", "callout", "stamp"):
        rows, at, across, high, tip = _laid(m, pts, size, turn, said)
        box = _far(*at, across, high, turn)
        bx0, by0, bx1, by1 = box
        if kind != "text" or fill:
            line = (w if kind != "stamp" else max(w, 1.5)) if kind != "text" else 0.0
            back = fill or ((1.0, 1.0, 1.0) if kind in ("callout", "textbox") else None)
            ops.append("%s%s %s" % ("%s rg " % _pt(*back) if back else "", path(ring(bx0, by0, bx1, by1), True), ("B" if back else "S") if line else "f"))
        ops.append(solid)
        if tip is not None:
            foot = edge(box, tip)
            ops += [path([tip, foot]) + " S", head(tip, foot, 5.0 + 2.0 * w)]
        pad4 = 3.0
        if kind == "stamp":
            ops += _block(rows[:1], at[0] + c * 6 + s * 4, at[1] + s * 6 - c * 4, size * 1.4, turn, True)
            ops += _block(rows[1:], at[0] + c * 6 + s * (6 + size * 1.7), at[1] + s * 6 - c * (6 + size * 1.7), size * 0.8, turn)
        else:
            ops += _block(rows, at[0] + c * pad4 + s * 1.5, at[1] + s * pad4 - c * 1.5, size, turn)
        x0, y0, x1, y1 = bounds([(bx0, by0), (bx1, by1)] + ([tip] if tip is not None else []))
        pad += 5.0 + w if tip is not None else 0.0
    elif kind in ("note", "attachment"):
        x0, y0, x1, y1 = _far(*pts[0], 20.0, 20.0, turn)
        ops = ["1 1 1 RG %s rg 0.8 w 1 j" % _pt(*col)]
        if kind == "note":
            ops += [path([(x0 + 2, y0 + 7), (x0 + 5, y0 + 7), (x0 + 5, y0 + 2), (x0 + 10, y0 + 7), (x1 - 2, y0 + 7), (x1 - 2, y1 - 2), (x0 + 2, y1 - 2)], True) + " B", "1 w", path([(x0 + 5, y1 - 6), (x1 - 5, y1 - 6)]) + " S", path([(x0 + 5, y1 - 9.5), (x1 - 7, y1 - 9.5)]) + " S"]
        else:
            ops += [path([(x0 + 4, y0 + 1), (x1 - 4, y0 + 1), (x1 - 4, y1 - 6), (x1 - 9, y1 - 1), (x0 + 4, y1 - 1)], True) + " B", path([(x1 - 9, y1 - 1), (x1 - 9, y1 - 6), (x1 - 4, y1 - 6)]) + " S"]
        pad = 0.0
    else:
        ops.append(path(pts) + " S")
    if note is not None and said:
        rows = said.split("\n")[:20]
        across = max(wide(r, size) for r in rows)
        high = size * 1.3 * len(rows)
        middle = kind in ("area", "volume")
        steep = False
        if kind in ("dimension", "perimeter"):
            i = (len(pts) - 1) // 2
            vx, vy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
            steep = abs(-s * vx + c * vy) > abs(c * vx + s * vy)
        gap = -high / 2 if middle or steep else 3.0
        back = -4.0 if steep else across / 2 if kind != "angle" else 0.0
        at = (note[0] - s * (high + gap) - c * back, note[1] + c * (high + gap) - s * back)
        ops += [solid, *_block(rows, *at, size, turn)]
        far = _far(*at, across, high, turn)
        x0, y0, x1, y1 = bounds([(x0, y0), (x1, y1), far[:2], far[2:]])
    rect = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    if see < 1.0 or kind == "highlight":
        gs = dic(Type=name("ExtGState"), ca=num(see), CA=num(see), BM=name("Multiply") if kind == "highlight" else None)
        res[name("ExtGState")] = DictionaryObject({name("G0"): book.add(gs)})
        ops.insert(0, "/G0 gs")
    form = dic(Type=name("XObject"), Subtype=name("Form"), BBox=nums(rect), Resources=res)
    if see < 1.0 or kind == "highlight":
        form[name("Group")] = dic(S=name("Transparency"))
    res[name("Font")] = DictionaryObject({name("F1"): font(book), name("F2"): font(book, True)})
    return {"form": book.add(stream(form, "\n".join(ops).encode("cp1252", "replace"))), "rect": rect, "box": box}


def _laid(m: dict, pts: list, size: float, turn: int, said: str) -> tuple:
    kind = m["kind"]
    x0, y0, x1, y1 = bounds(pts)
    if kind == "stamp":
        who = "%s, %s" % (m.get("author", ""), str(m.get("stamped") or m.get("when") or "")[:16].replace("T", " "))
        first, *more = said.split("\n")
        rows = [first.upper(), *more[:12], who]
        return rows, pts[0], max(wide(rows[0], size * 1.4, True), *(wide(r, size * 0.8) for r in rows[1:])) + 12.0, size * (1.96 + 1.04 * (len(rows) - 1)) + 8.0, None
    if kind == "textbox":
        across, high = (x1 - x0, y1 - y0) if turn in (0, 180) else (y1 - y0, x1 - x0)
        across = max(across, 20.0)
        rows = wrap(said, size, across - 6.0)
        return rows, _corner(x0, y0, x1, y1, turn), across, max(high, len(rows) * size * 1.3 + 5.0), None
    rows = wrap(said or " ", size, 400.0)
    across, high = max(wide(r, size) for r in rows) + 6.0, len(rows) * size * 1.3 + 5.0
    if kind == "callout" and len(pts) > 1:
        return rows, pts[-1], across, high, pts[0]
    return rows, pts[0], across, high, None


def edge(box: tuple, tip) -> tuple:
    """The middle of the side of the text box that is nearest to the arrow's tip."""
    x0, y0, x1, y1 = box
    return min([(x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2), ((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)], key=lambda p: math.dist(p, tip))


def font(book, bold: bool = False):
    kept = book.__dict__.setdefault("fonts", {})
    if bold not in kept:
        kept[bold] = book.add(dic(Type=name("Font"), Subtype=name("Type1"), BaseFont=name("Helvetica-Bold" if bold else "Helvetica"), Encoding=name("WinAnsiEncoding")))
    return kept[bold]


def image(book, pic: dict):
    import io

    from pypdf.generic import read_object

    def one(head_: str, data: bytes, mask=None):
        st = stream(read_object(io.BytesIO(("<< /Type /XObject /Subtype /Image /Width %d /Height %d %s >>" % (pic["w"], pic["h"], head_)).encode("latin-1")), None), data, pack=False)
        if mask is not None:
            st[NameObject("/SMask")] = mask
        return book.add(st)

    mask = one("/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode", pic["mask"]) if pic["mask"] is not None else None
    return one(pic["head"], pic["data"], mask)
