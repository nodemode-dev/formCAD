import math

from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, StreamObject

from app.review import pictures
from app.review.report import _esc, _latin, _w, _wrap

K = 72.0 / 25.4


def placer(page):
    box = page.cropbox
    left, bottom, right, top = float(box.left), float(box.bottom), float(box.right), float(box.top)
    turn = int(page.get("/Rotate", 0) or 0) % 360

    def at(p) -> tuple:
        x, y = p[0] * K, p[1] * K
        if turn == 90:
            return left + y, bottom + x
        if turn == 180:
            return right - x, bottom + y
        if turn == 270:
            return right - y, top - x
        return left + x, top - y

    return at, turn


def _n(v: float) -> str:
    return "%.3f" % v


def _poly(pts: list, closed: bool) -> str:
    return " ".join("%s %s %s" % (_n(x), _n(y), "l" if i else "m") for i, (x, y) in enumerate(pts)) + (" h S" if closed else " S")


def _cloud(x0: float, y0: float, x1: float, y1: float) -> str:
    out = []
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    r = 8.0
    for (ax, ay), (bx, by) in zip(ring, ring[1:]):
        L = math.hypot(bx - ax, by - ay)
        n = max(1, round(L / (2 * r)))
        dx, dy = (bx - ax) / n, (by - ay) / n
        nx, ny = (dy / max(L / n, 1e-9), -dx / max(L / n, 1e-9))
        h = L / n * 0.66
        for i in range(n):
            px, py = ax + dx * i, ay + dy * i
            if not out:
                out.append("%s %s m" % (_n(px), _n(py)))
            out.append("%s %s %s %s %s %s c" % (_n(px + nx * h), _n(py + ny * h), _n(px + dx + nx * h), _n(py + dy + ny * h), _n(px + dx), _n(py + dy)))
    return " ".join(out) + " S"


def _head(tip: tuple, tail: tuple, size: float = 8.0) -> str:
    a = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
    q = [(tip[0] - size * math.cos(a + s), tip[1] - size * math.sin(a + s)) for s in (0.4, -0.4)]
    return "%s %s m %s %s l %s %s l h f" % tuple(_n(v) for v in (*tip, *q[0], *q[1]))


def _ellipse(x0: float, y0: float, x1: float, y1: float) -> str:
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    c = 0.5523
    p = [(cx + rx, cy), (cx + rx, cy + c * ry), (cx + c * rx, cy + ry), (cx, cy + ry), (cx - c * rx, cy + ry), (cx - rx, cy + c * ry), (cx - rx, cy), (cx - rx, cy - c * ry), (cx - c * rx, cy - ry), (cx, cy - ry), (cx + c * rx, cy - ry), (cx + rx, cy - c * ry), (cx + rx, cy)]
    s = "%s %s m" % (_n(p[0][0]), _n(p[0][1]))
    for i in range(1, 13, 3):
        s += " " + " ".join("%s %s" % (_n(x), _n(y)) for x, y in p[i:i + 3]) + " c"
    return s + " S"


def _say(text: str, x: float, y: float, size: float, turn: int, font: str = "F1") -> str:
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[turn]
    return "BT /%s %s Tf %d %d %d %d %s %s Tm (%s) Tj ET" % (font, _n(size), c, s, -s, c, _n(x), _n(y), _esc(text))


def build(writer, m: dict, pts: list, col: tuple, turn: int, text: str) -> tuple:
    kind = m["kind"]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    ops = ["%s %s %s RG %s %s %s rg 1.5 w 1 j 1 J" % tuple(_n(c) for c in (*col, *col))]
    res = DictionaryObject()
    c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[turn]
    down = (s, -c)
    pad = 2.0
    note = None
    if kind == "cloud":
        ops.append(_cloud(x0, y0, x1, y1))
        pad = 8.0
    elif kind in ("rect", "link"):
        ops.append(("[3 2] 0 d " if kind == "link" else "") + _poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True))
    elif kind == "highlight":
        g = writer._add_object(DictionaryObject({NameObject("/Type"): NameObject("/ExtGState"), NameObject("/ca"): FloatObject(0.35), NameObject("/BM"): NameObject("/Multiply")}))
        res[NameObject("/ExtGState")] = DictionaryObject({NameObject("/G0"): g})
        ops.append("/G0 gs %s %s %s %s re f" % tuple(_n(v) for v in (x0, y0, x1 - x0, y1 - y0)))
    elif kind == "ellipse":
        ops.append(_ellipse(x0, y0, x1, y1))
    elif kind in ("polygon", "area"):
        ops.append(_poly(pts, True))
        note = pts[0]
    elif kind in ("line", "arrow", "dimension", "callout"):
        ops.append(_poly([pts[0], pts[-1]], False))
        if kind in ("arrow", "callout"):
            ops.append(_head(pts[0], pts[-1]))
        if kind == "dimension":
            ops += [_head(pts[0], pts[-1], 6.0), _head(pts[-1], pts[0], 6.0)]
        note = ((pts[0][0] + pts[-1][0]) / 2, (pts[0][1] + pts[-1][1]) / 2) if kind == "dimension" else pts[-1]
        pad = 9.0
    elif kind == "image":
        try:
            pic = pictures.load(m.get("image") or "")
        except pictures.PictureError:
            pic = None
        if pic is None:
            ops.append(_poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True))
            ops.append(_say(text, x0 + 3, y0 + 4, 8, 0))
        else:
            res[NameObject("/XObject")] = DictionaryObject({NameObject("/Im"): picture(writer, pic)})
            pw, ph = pictures.size(pic)
            wide, high = (x1 - x0, y1 - y0) if turn in (0, 180) else (y1 - y0, x1 - x0)
            k = min(wide / pw, high / ph)
            a, b, cc, d, e, f = pictures.placed(pic, -pw * k / 2, -ph * k / 2, pw * k, ph * k)
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            t = (a * c - b * s, a * s + b * c, cc * c - d * s, cc * s + d * c, e * c - f * s + cx, e * s + f * c + cy)
            ops.append("q %s cm /Im Do Q" % " ".join(_n(v) for v in t))
        pad = 0.0
    elif kind in ("text", "textbox", "stamp"):
        size = 10.0
        room = max(60.0, (x1 - x0 if turn in (0, 180) else y1 - y0) - 4) if kind == "textbox" else 400.0
        rows = _wrap(_latin(text), size, room)
        if kind == "stamp":
            rows = [rows[0].upper(), _latin("%s, %s" % (m.get("author", ""), str(m.get("stamped") or m.get("when") or "")[:16].replace("T", " ")))]
        wide = max(_w(r, size) for r in rows) * 1.12 + 8
        high = len(rows) * size * 1.3 + 5
        if kind == "textbox":
            wide, high = max(wide, room), max(high, (y1 - y0) if turn in (0, 180) else (x1 - x0))
        ox, oy = pts[0]
        if kind == "textbox":
            ox, oy = {0: (x0, y1), 90: (x0, y0), 180: (x1, y0), 270: (x1, y1)}[turn]
        far = (ox + c * wide + down[0] * high, oy + s * wide + down[1] * high)
        x0, y0, x1, y1 = min(ox, far[0]), min(oy, far[1]), max(ox, far[0]), max(oy, far[1])
        if kind != "text":
            ops.append(_poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True))
        for i, r in enumerate(rows):
            lead = (i + 1) * size * 1.3 - 2
            ops.append(_say(r, ox + c * 4 + down[0] * lead, oy + s * 4 + down[1] * lead, size, turn, "F2" if kind == "stamp" and i == 0 else "F1"))
        text = ""
    else:
        ops.append(_poly(pts, False))
    if note is not None and text:
        wide = _w(_latin(text), 9.0) * 1.12 + 6
        ops.append(_say(text, note[0] + 3 * c - down[0] * 3, note[1] + 3 * s - down[1] * 3, 9, turn))
        far = (note[0] + c * wide - down[0] * 13, note[1] + s * wide - down[1] * 13)
        x0, y0, x1, y1 = min(x0, far[0]), min(y0, far[1]), max(x1, far[0]), max(y1, far[1])
    rect = (x0 - pad, y0 - pad, x1 + pad, y1 + pad)
    res[NameObject("/Font")] = DictionaryObject({NameObject("/" + k): DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/" + b), NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
                                                 for k, b in (("F1", "Helvetica"), ("F2", "Helvetica-Bold"))})
    form = StreamObject()
    form.set_data("\n".join(ops).encode("latin-1"))
    form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"), NameObject("/BBox"): ArrayObject([FloatObject(v) for v in rect]), NameObject("/Resources"): res})
    return DictionaryObject({NameObject("/N"): writer._add_object(form.flate_encode())}), rect


def picture(writer, pic: dict):
    def image(head: str, data: bytes, w: int, h: int, mask=None):
        from pypdf.generic import read_object
        import io

        st = StreamObject()
        st._data = data
        d = read_object(io.BytesIO(("<< /Type /XObject /Subtype /Image /Width %d /Height %d %s >>" % (w, h, head)).encode("latin-1")), None)
        st.update(d)
        st[NameObject("/Length")] = NumberObject(len(data))
        if mask is not None:
            st[NameObject("/SMask")] = mask
        return writer._add_object(st)

    sm = None
    if pic["mask"] is not None:
        sm = image("/ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode", pic["mask"], pic["w"], pic["h"])
    return image(pic["head"], pic["data"], pic["w"], pic["h"], sm)
