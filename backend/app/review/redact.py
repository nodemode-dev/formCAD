"""Takes what lies in marked boxes out of a PDF for good: letters, lines, pictures, links, form fields and the words where they are repeated. The new file is read back before it counts.

Runs in a helper process, started through app.core.pdfwork."""

import io
import math
import os
import re

import numpy as np
from pypdf.generic import ArrayObject, ByteStringObject, ContentStream, DictionaryObject, IndirectObject, NameObject, NumberObject, StreamObject, TextStringObject

from app.core.pdfwork import PDFIUM, PdfError
from app.review import notes as N
from app.review.pdffile import Book, dic, got, name, num, number, numbers, nums, raw, said, stream, text, value
from app.review.pdfread import _boxed, opened, pdf_point, picture, visible

CORE = (0.03, 0.12, 0.72)
PICTURE_DPI = 250.0
ONE = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
SPOKEN = ("/ActualText", "/Alt", "/E")
PAINT = {b"S": (0, 1, 0), b"s": (0, 1, 1), b"f": (1, 0, 0), b"F": (1, 0, 0), b"f*": (2, 0, 0), b"B": (1, 1, 0), b"B*": (2, 1, 0), b"b": (1, 1, 1), b"b*": (2, 1, 1), b"n": (0, 0, 0)}
SETS = (b"Tc", b"Tw", b"TL", b"Ts", b"Tr", b"g", b"G", b"rg", b"RG", b"k", b"K", b"cs", b"CS", b"sc", b"SC", b"scn", b"SCN", b"Tf", b"Tz", b"w", b"J", b"j", b"M", b"d", b"ri", b"i", b"gs", b"BMC", b"BDC", b"EMC", b"MP", b"DP")
COLOURS = (b"g", b"G", b"rg", b"RG", b"k", b"K", b"cs", b"CS", b"sc", b"SC", b"scn", b"SCN")
SHOWN = re.compile(rb"\b(?:Tj|TJ|Do|BI)\b|\)\s*['\"]")
GRID = 1000.0


class Hard(Exception):
    """Something on the page that is not taken apart here; the page is then kept as a picture."""


def mul(a, b) -> tuple:
    return a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]


def at(m, x, y) -> tuple:
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def back(m) -> tuple:
    d = m[0] * m[3] - m[1] * m[2]
    if abs(d) < 1e-12:
        raise Hard("a flat matrix")
    return m[3] / d, -m[1] / d, -m[2] / d, m[0] / d, (m[2] * m[5] - m[3] * m[4]) / d, (m[1] * m[4] - m[0] * m[5]) / d


def hull(pts) -> tuple:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def meet(a, b) -> bool:
    return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]


def _n(v: float) -> str:
    return "%.4f" % v


class Letters:
    """The codes of a font and how wide they are."""

    def __init__(self, font) -> None:
        self.kind = str(got(font, "/Subtype"))
        self.two = self.kind == "/Type0"
        self.scale = 0.001
        self.tall = CORE[1:]
        self.wide: dict = {}
        self.other = 0.0
        if self.two:
            if str(got(font, "/Encoding")) != "/Identity-H":
                raise Hard("a font with its own code table")
            low = value((got(font, "/DescendantFonts", ArrayObject) or [None])[0])
            self.other = number(raw(low, "/DW"), 1000.0) if raw(low, "/DW") is not None else 1000.0
            row = [value(v) for v in got(low, "/W", ArrayObject) or []]
            i = 0
            while i + 1 < len(row):
                a = int(number(row[i]))
                if isinstance(row[i + 1], ArrayObject):
                    for k, v in enumerate(row[i + 1]):
                        self.wide[a + k] = number(v)
                    i += 2
                elif i + 2 < len(row):
                    for k in range(a, min(int(number(row[i + 1])), a + 65535) + 1):
                        self.wide[k] = number(row[i + 2])
                    i += 3
                else:
                    break
            return
        rows = got(font, "/Widths", ArrayObject)
        about = got(font, "/FontDescriptor", DictionaryObject)
        if about is not None:
            self.other = number(raw(about, "/MissingWidth"))
        if rows is not None:
            first = int(number(raw(font, "/FirstChar")))
            self.wide = {first + i: number(v) for i, v in enumerate(rows)}
        else:
            self._standard(font)
        if self.kind == "/Type3":
            m = numbers(raw(font, "/FontMatrix"))
            b = numbers(raw(font, "/FontBBox"))
            if len(m) != 6 or m[1] or m[2] or len(b) != 4 or b[3] - b[1] <= 0:
                raise Hard("a drawn font without a size")
            self.scale = m[0]
            self.tall = (-min(b[1], b[3]) * m[3], max(b[1], b[3]) * m[3])

    def _standard(self, font) -> None:
        try:
            from pypdf.generic._font import Font

            f = Font.from_font_resource(font)
        except Exception:
            raise Hard("a font without widths")
        if not f.character_widths:
            raise Hard("a font without widths")
        enc = f.encoding if isinstance(f.encoding, dict) else {}
        for code in range(256):
            w = f.character_widths.get(chr(code), f.character_widths.get(enc.get(code, ""), None))
            if w is not None:
                self.wide[code] = float(w)
        self.other = 500.0

    def codes(self, s: bytes) -> list:
        if self.two:
            return [(s[i:i + 2], int.from_bytes(s[i:i + 2], "big")) for i in range(0, len(s), 2)]
        return [(s[i:i + 1], s[i]) for i in range(len(s))]

    def of(self, code: int) -> float:
        return self.wide.get(code, self.other) * self.scale


class State:
    def __init__(self, ctm) -> None:
        self.ctm = ctm
        self.font, self.size = None, 0.0
        self.tc = self.tw = self.tl = self.rise = 0.0
        self.tz, self.mode = 1.0, 0
        self.lw = 1.0
        self.tiles: dict = {}

    def copy(self) -> "State":
        s = State(self.ctm)
        s.__dict__.update(self.__dict__)
        return s


def _bytes(v) -> bytes:
    if isinstance(v, ByteStringObject):
        return bytes(v)
    if isinstance(v, TextStringObject):
        return v.original_bytes
    raise Hard("text that is no text")


class Sweep:
    """Goes through a content stream and writes it again without what lies in the boxes."""

    def __init__(self, book, boxes: list) -> None:
        self.book, self.boxes = book, boxes
        self.count = {"letters": 0, "lines": 0, "pictures": 0}
        self.fonts: dict = {}
        self.old: set = set()
        self.depth = 0

    def hit(self, box) -> bool:
        return any(meet(box, b) for b in self.boxes)

    def run(self, data, res, ctm) -> tuple:
        """Gives the new stream as bytes, the resources it needs, and whether anything was taken out."""
        self.depth += 1
        if self.depth > 12:
            raise Hard("forms inside forms")
        ops = ContentStream(data, None, "bytes").operations
        st, stack = State(ctm), []
        tm = tl = ONE
        path: list = []
        rawpath: list = []
        cur = start = (0.0, 0.0)
        clip = None
        more: dict = {}
        used: set = set()
        before = dict(self.count)
        out_ = io.BytesIO()

        def write(a, op) -> None:
            for v in a:
                v.write_to_stream(out_)
                out_.write(b" ")
            out_.write(op + b"\n")

        # After letters are taken out of a text, moves and gaps wait until something is shown again and are written as one.
        # Otherwise the way from letter to letter would spell the widths of the word.
        quiet = {"on": False, "at": None, "gap": 0.0}

        def settle(gap: bool = True) -> None:
            if quiet["at"]:
                kind, v = quiet["at"]
                quiet["at"] = None
                write([num(x) for x in v], kind)
            if gap and quiet["gap"]:
                unit, far = st.size * st.tz, quiet["gap"]
                quiet["gap"] = 0.0
                if abs(unit) > 1e-9:
                    write([ArrayObject([num(round(-far * 1000.0 / unit))])], b"TJ")

        def move(kind, v) -> None:
            quiet["gap"] = 0.0
            was = quiet["at"]
            if kind == b"Tm" or was is None:
                quiet["at"] = (kind, v)
            elif was[0] == b"Td":
                quiet["at"] = (b"Td", [was[1][0] + v[0], was[1][1] + v[1]])
            else:
                quiet["at"] = (b"Tm", list(mul((1, 0, 0, 1, *v), was[1])))

        def put(a, op) -> None:
            if op in (b"BT", b"ET"):
                quiet.update(on=False, at=None, gap=0.0)
            elif quiet["on"] and op in (b"Td", b"TD", b"T*", b"Tm"):
                v = [0.0, -st.tl] if op == b"T*" else [f(x) for x in a]
                if op == b"TD":
                    write([num(-v[1])], b"TL")
                move(b"Tm" if op == b"Tm" else b"Td", v)
                return
            elif quiet["on"] and op not in SETS:
                settle()
            write(a, op)

        def removed(row) -> None:
            """Shows what is left of a text from which letters were taken. The gap at its end waits."""
            quiet["on"] = True
            unit = st.size * st.tz
            row, last = list(row), None
            if row and isinstance(row[-1], (int, float)):
                last = float(row.pop())
            if not row:
                quiet["gap"] += -(last or 0.0) * unit / 1000.0
                return
            settle(False)
            if quiet["gap"] and abs(unit) > 1e-9:
                first = -quiet["gap"] * 1000.0 / unit + (float(row.pop(0)) if isinstance(row[0], (int, float)) else 0.0)
                row.insert(0, num(round(first)))
            quiet["gap"] = -(last or 0.0) * unit / 1000.0
            write([ArrayObject(row)], b"TJ")

        def f(v) -> float:
            return float(v) if isinstance(v, (int, float)) else number(v)

        for a, op in ops:
            if op == b"INLINE IMAGE":
                box = hull([at(st.ctm, *p) for p in ((0, 0), (1, 0), (1, 1), (0, 1))])
                if self.hit(box):
                    key = self._inline(a, res, st.ctm)
                    if key is not None:
                        more[key[0]] = key[1]
                        out_.write(("/%s Do\n" % key[0]).encode())
                    continue
                self._keep_inline(a, out_)
                continue
            if op == b"q":
                stack.append((st.copy(), tm, tl))
                put(a, op)
            elif op == b"Q":
                if stack:
                    st = stack.pop()[0]
                    put((), op)
            elif op == b"cm" and len(a) == 6:
                st.ctm = mul([f(v) for v in a], st.ctm)
                put(a, op)
            elif op == b"w":
                st.lw = f(a[0]) if a else 1.0
                put(a, op)
            elif op == b"gs":
                g = got(got(res, "/ExtGState"), str(a[0])) if a else None
                if isinstance(got(g, "/SMask"), DictionaryObject):
                    raise Hard("a soft mask")
                ft = got(g, "/Font", ArrayObject)
                if ft is not None:
                    raise Hard("a font set by a graphics state")
                if raw(g, "/LW") is not None:
                    st.lw = number(raw(g, "/LW"))
                put(a, op)
            elif op in COLOURS:
                last = got(got(res, "/Pattern"), str(a[-1]), StreamObject) if a and isinstance(a[-1], NameObject) else None
                st.tiles = {**st.tiles, op.isupper(): last is not None and bool(SHOWN.search(last.get_data()))}
                put(a, op)
            elif op in (b"m", b"l", b"c", b"v", b"y", b"h", b"re"):
                rawpath.append((a, op))
                v = [f(x) for x in a]
                m = st.ctm
                if op == b"m" and len(v) == 2:
                    cur = start = (v[0], v[1])
                    path.append([[at(m, *cur)], False])
                elif op == b"re" and len(v) == 4:
                    x, y, w, h = v
                    path.append([[at(m, *p) for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))], True])
                    cur = start = (x, y)
                elif op == b"h":
                    if path:
                        path[-1][1] = True
                    cur = start
                else:
                    if not path or path[-1][1]:
                        path.append([[at(m, *cur)], False])
                    if op == b"l" and len(v) == 2:
                        cur = (v[0], v[1])
                        path[-1][0].append(at(m, *cur))
                    else:
                        if op == b"c" and len(v) == 6:
                            p = [cur, (v[0], v[1]), (v[2], v[3]), (v[4], v[5])]
                        elif op == b"v" and len(v) == 4:
                            p = [cur, cur, (v[0], v[1]), (v[2], v[3])]
                        elif op == b"y" and len(v) == 4:
                            p = [cur, (v[0], v[1]), (v[2], v[3]), (v[2], v[3])]
                        else:
                            raise Hard("a path that is not read")
                        q = [at(m, *x) for x in p]
                        long = sum(math.dist(q[i], q[i + 1]) for i in range(3))
                        k = max(4, min(64, int(long / 1.5) + 4))
                        for i in range(1, k + 1):
                            t = i / k
                            s = 1 - t
                            path[-1][0].append(tuple(s ** 3 * q[0][j] + 3 * s * s * t * q[1][j] + 3 * s * t * t * q[2][j] + t ** 3 * q[3][j] for j in (0, 1)))
                        cur = p[3]
            elif op in (b"W", b"W*"):
                clip = 1 if op == b"W" else 2
                rawpath.append((a, op))
            elif op in PAINT:
                self._paint(path, rawpath, op, clip, st, put, out_)
                path, rawpath, clip = [], [], None
            elif op == b"BT":
                tm = tl = ONE
                put(a, op)
            elif op == b"Tf" and len(a) == 2:
                st.font, st.size = str(a[0]), f(a[1])
                put(a, op)
            elif op in (b"Tc", b"Tw", b"Tz", b"TL", b"Ts", b"Tr"):
                v = f(a[0]) if a else 0.0
                if op == b"Tz":
                    v /= 100.0
                setattr(st, {b"Tc": "tc", b"Tw": "tw", b"Tz": "tz", b"TL": "tl", b"Ts": "rise", b"Tr": "mode"}[op], v)
                put(a, op)
            elif op in (b"Td", b"TD") and len(a) == 2:
                if op == b"TD":
                    st.tl = -f(a[1])
                tl = tm = mul((1, 0, 0, 1, f(a[0]), f(a[1])), tl)
                put(a, op)
            elif op == b"Tm" and len(a) == 6:
                tl = tm = tuple(f(v) for v in a)
                put(a, op)
            elif op == b"T*":
                tl = tm = mul((1, 0, 0, 1, 0, -st.tl), tl)
                put(a, op)
            elif op in (b"Tj", b"TJ", b"'", b'"'):
                row = a
                lead = ()
                if op in (b"'", b'"'):
                    if op == b'"' and len(a) == 3:
                        st.tw, st.tc = f(a[0]), f(a[1])
                        lead = (([a[0]], b"Tw"), ([a[1]], b"Tc"))
                    tl = tm = mul((1, 0, 0, 1, 0, -st.tl), tl)
                    lead = (*lead, ([], b"T*"))
                    row = a[-1:]
                if not row:
                    continue
                parts = list(row[0]) if op == b"TJ" else [row[0]]
                tm, new, took = self._show(parts, res, st, tm)
                if not took:
                    put(a, op)
                    continue
                for la, lop in lead:
                    put(la, lop)
                removed(new)
            elif op == b"Do" and a:
                self._object(a, res, st, put, more, used)
            elif op in (b"BDC", b"DP") and len(a) == 2 and isinstance(a[1], DictionaryObject):
                put([a[0], DictionaryObject({k: v for k, v in dict.items(a[1]) if k not in SPOKEN})], op)
            elif op in (b"BDC", b"DP") and len(a) == 2:
                p = got(got(res, "/Properties"), str(a[1]), DictionaryObject)
                if p is not None and any(k in p for k in SPOKEN):
                    put([a[0], DictionaryObject({k: v for k, v in dict.items(p) if k not in SPOKEN and not isinstance(v, IndirectObject)})], op)
                else:
                    put(a, op)
            else:
                put(a, op)
        for _ in stack:
            out_.write(b"Q\n")
        self.depth -= 1
        new = DictionaryObject(dict.items(res)) if isinstance(res, DictionaryObject) else DictionaryObject()
        have = got(new, "/XObject", DictionaryObject)
        if have is not None or more:
            new[name("XObject")] = DictionaryObject({**{k: v for k, v in dict.items(have or {}) if str(k) in used}, **{NameObject("/" + k): v for k, v in more.items()}})
        props = got(new, "/Properties", DictionaryObject)
        if props is not None and any(isinstance(value(v), DictionaryObject) and any(k in value(v) for k in SPOKEN) for v in dict.values(props)):
            new[name("Properties")] = DictionaryObject({k: v for k, v in dict.items(props) if not any(s in (value(v) or {}) for s in SPOKEN)})
        return out_.getvalue(), new, self.count != before

    def _show(self, parts: list, res, st, tm) -> tuple:
        """One line of shown text: the matrix after it, and the same text with gaps where letters were taken."""
        font = got(got(res, "/Font"), st.font or "", DictionaryObject)
        if font is None:
            raise Hard("text without a font")
        key = id(font)
        if key not in self.fonts:
            self.fonts[key] = Letters(font)
        ft = self.fonts[key]
        new, took = ArrayObject(), False
        low, high = (-ft.tall[0], ft.tall[1])
        hold = b""

        def flush() -> None:
            nonlocal hold
            if hold:
                new.append(ByteStringObject(hold))
                hold = b""

        def gap(v: float) -> None:
            """Gaps that follow each other become one, so that the widths of the letters taken do not spell the word."""
            if new and isinstance(new[-1], (int, float)):
                v += float(new.pop())
            new.append(num(round(v)))

        for v in parts:
            v = value(v)
            if isinstance(v, (int, float)):
                tm = mul((1, 0, 0, 1, -float(v) / 1000.0 * st.size * st.tz, 0), tm)
                flush()
                gap(float(v))
                continue
            for some, code in ft.codes(_bytes(v)):
                w = ft.of(code)
                step = (w * st.size + st.tc + (st.tw if some == b" " else 0.0)) * st.tz
                m = mul((st.size * st.tz, 0, 0, st.size, 0, st.rise), mul(tm, st.ctm))
                x = CORE[0] * w
                box = hull([at(m, *p) for p in ((x, low), (w - x, low), (w - x, high), (x, high))])
                if w > 0 and self.hit(box):
                    self.count["letters"] += 1
                    took = True
                    flush()
                    unit = st.size * st.tz
                    if abs(unit) > 1e-9:
                        gap(-step * 1000.0 / unit)
                else:
                    hold += some
                tm = mul((1, 0, 0, 1, step, 0), tm)
        flush()
        return tm, new, took

    def _paint(self, path, rawpath, op, clip, st, put, out) -> None:
        import pyclipper as C

        fill, line, close = PAINT[op]
        scale = math.sqrt(abs(st.ctm[0] * st.ctm[3] - st.ctm[1] * st.ctm[2]))
        fat = (max(st.lw * scale, 0.2) / 2.0 + 0.05) if line else 0.0
        box = hull([p for q, _c in path for p in q]) if path else None
        if box is None or not self.hit((box[0] - fat, box[1] - fat, box[2] + fat, box[3] + fat)):
            for a, o in rawpath:
                put(a, o)
            put((), op)
            return
        if fill and st.tiles.get(False) or line and st.tiles.get(True):
            raise Hard("a fill pattern with words or pictures in it")
        frame = clip and len(path) == 1 and rawpath[0][1] == b"re"
        if frame and op == b"n":
            for a, o in rawpath:
                put(a, o)
            put((), op)
            return
        inv = back(st.ctm)

        def lay(rings, closed) -> None:
            for q in rings:
                for i, p in enumerate(q):
                    x, y = at(inv, *p)
                    out.write(("%s %s %s\n" % (_n(x), _n(y), "l" if i else "m")).encode())
                if closed:
                    out.write(b"h\n")

        def left(rule) -> list:
            c = C.Pyclipper()
            for q, _c in path:
                try:
                    c.AddPath([(round(x * GRID), round(y * GRID)) for x, y in q], C.PT_SUBJECT, True)
                except C.ClipperException:
                    pass
            for b in self.boxes:
                c.AddPath([(round(x * GRID), round(y * GRID)) for x, y in ((b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3]))], C.PT_CLIP, True)
            how = C.PFT_NONZERO if rule == 1 else C.PFT_EVENODD
            return [[(x / GRID, y / GRID) for x, y in q] for q in c.Execute(C.CT_DIFFERENCE, how, C.PFT_NONZERO)]

        drawn = False
        if fill:
            rest = left(fill)
            if rest:
                lay(rest, True)
                out.write(b"f*\n")
            drawn = True
        if line:
            kept = []
            for q, c in path:
                kept += self._cut(q + q[:1] if (c or close) and len(q) > 1 else q, fat)
            if kept:
                lay(kept, False)
                out.write(b"S\n")
            drawn = True
        if drawn:
            self.count["lines"] += 1
        if clip:
            rest = left(clip) if not frame else None
            if frame:
                for a, o in rawpath:
                    put(a, o)
                put((), b"n")
            elif rest:
                lay(rest, True)
                out.write(b"W* n\n")
            else:
                out.write(b"0 0 0 0 re W n\n")

    def _cut(self, q: list, fat: float) -> list:
        """The parts of an open line that lie outside of all boxes."""
        rows, cur = [], []
        for a, b in zip(q, q[1:]):
            d = (b[0] - a[0], b[1] - a[1])
            holes = []
            for x0, y0, x1, y1 in self.boxes:
                lo, hi = 0.0, 1.0
                for p, v, l_, h_ in ((a[0], d[0], x0 - fat, x1 + fat), (a[1], d[1], y0 - fat, y1 + fat)):
                    if abs(v) < 1e-12:
                        if not l_ < p < h_:
                            lo, hi = 1.0, 0.0
                    else:
                        t0, t1 = sorted(((l_ - p) / v, (h_ - p) / v))
                        lo, hi = max(lo, t0), min(hi, t1)
                if lo < hi or lo == hi == 0.0 and d == (0.0, 0.0):
                    holes.append((lo, hi))
            holes.sort()
            pos = 0.0
            for lo, hi in [*holes, (1.0, 1.0)]:
                if lo > pos or not holes:
                    p, r = (a[0] + d[0] * pos, a[1] + d[1] * pos), (a[0] + d[0] * lo, a[1] + d[1] * lo)
                    if not cur:
                        cur = [p]
                    cur.append(r)
                if lo < 1.0 or hi > lo:
                    if cur:
                        rows.append(cur)
                    cur = []
                pos = max(pos, hi)
        if cur:
            rows.append(cur)
        return rows

    def _object(self, a, res, st, put, more, used) -> None:
        obj = got(got(res, "/XObject"), str(a[0]), StreamObject)
        ref = raw(got(res, "/XObject"), str(a[0]))

        def keep() -> None:
            used.add(str(a[0]))
            put(a, b"Do")

        if obj is None:
            keep()
            return
        if str(got(obj, "/Subtype")) == "/Form":
            m = numbers(raw(obj, "/Matrix"))
            m = mul(m if len(m) == 6 else ONE, st.ctm)
            b = numbers(raw(obj, "/BBox"))
            if len(b) == 4 and not self.hit(hull([at(m, x, y) for x in (b[0], b[2]) for y in (b[1], b[3])])):
                keep()
                return
            own = got(obj, "/Resources", DictionaryObject)
            data, new, took = self.run(obj, own if own is not None else res, m)
            if not took:
                keep()
                return
            if isinstance(ref, IndirectObject):
                self.old.add(ref.idnum)
            head = DictionaryObject({k: v for k, v in dict.items(obj) if k not in ("/Length", "/Filter", "/DecodeParms", "/Resources", "/Metadata", "/PieceInfo", "/StructParent", "/StructParents")})
            head[name("Resources")] = new
            ref = self.book.add(stream(head, data))
        elif str(got(obj, "/Subtype")) == "/Image":
            if not self.hit(hull([at(st.ctm, *p) for p in ((0, 0), (1, 0), (1, 1), (0, 1))])):
                keep()
                return
            if isinstance(ref, IndirectObject):
                self.old.add(ref.idnum)
            ref = self._image(obj, st.ctm)
            if ref is None:
                return
        else:
            keep()
            return
        key = "FcR%d" % ref.idnum
        more[key] = ref
        put([name(key)], b"Do")

    def _holes(self, w: int, h: int, ctm) -> np.ndarray | None:
        """The pixels of a picture that lie in a box, or None when all of them do."""
        inv = back(ctm)
        mask = np.zeros((h, w), bool)
        rx, ry = 1.0 / w, 1.0 / h
        for b in self.boxes:
            q = [at(inv, x, y) for x in (b[0], b[2]) for y in (b[1], b[3])]
            u0, v0, u1, v1 = hull(q)
            c0, c1 = max(0, math.floor(u0 * w) - 1), min(w, math.ceil(u1 * w) + 1)
            r0, r1 = max(0, math.floor((1 - v1) * h) - 1), min(h, math.ceil((1 - v0) * h) + 1)
            if c1 <= c0 or r1 <= r0:
                continue
            if abs(ctm[1]) + abs(ctm[2]) < 1e-9 or abs(ctm[0]) + abs(ctm[3]) < 1e-9:
                mask[r0:r1, c0:c1] = True
                continue
            u = (np.arange(c0, c1) + 0.5) * rx
            v = 1.0 - (np.arange(r0, r1) + 0.5) * ry
            uu, vv = np.meshgrid(u, v)
            x, y = ctm[0] * uu + ctm[2] * vv + ctm[4], ctm[1] * uu + ctm[3] * vv + ctm[5]
            ex, ey = abs(ctm[0]) * rx + abs(ctm[2]) * ry, abs(ctm[1]) * rx + abs(ctm[3]) * ry
            mask[r0:r1, c0:c1] |= (x > b[0] - ex) & (x < b[2] + ex) & (y > b[1] - ey) & (y < b[3] + ey)
        return None if mask.all() else mask

    def _image(self, obj, ctm):
        w, h = int(number(raw(obj, "/Width"))), int(number(raw(obj, "/Height")))
        if w < 1 or h < 1 or w * h > 200_000_000:
            raise Hard("a picture without a size")
        self.count["pictures"] += 1
        holes = self._holes(w, h, ctm)
        if holes is None:
            return None
        if isinstance(got(obj, "/Mask"), ArrayObject):
            raise Hard("a picture with a see-through colour")
        stencil = str(value(raw(obj, "/ImageMask"))) == "True"
        px = self._pixels(obj, w, h)
        if stencil:
            ink = px[:, :, 0] < 128
            ink[holes] = False
            return self.book.add(stream(dic(Type=name("XObject"), Subtype=name("Image"), Width=NumberObject(w), Height=NumberObject(h), ImageMask=N._yes(), BitsPerComponent=NumberObject(1)), np.packbits(~ink, axis=1).tobytes()))
        px[holes] = 0
        extra = {}
        for key in ("/SMask", "/Mask"):
            m = got(obj, key, StreamObject)
            if m is None:
                continue
            mw, mh = int(number(raw(m, "/Width"))), int(number(raw(m, "/Height")))
            mp = self._pixels(m, mw, mh)[:, :, 0]
            mh_ = self._holes(mw, mh, ctm)
            if key == "/SMask":
                mp = mp.copy()
                mp[mh_ if mh_ is not None else slice(None)] = 255
                extra["SMask"] = self.book.add(stream(dic(Type=name("XObject"), Subtype=name("Image"), Width=NumberObject(mw), Height=NumberObject(mh), ColorSpace=name("DeviceGray"), BitsPerComponent=NumberObject(8)), mp.tobytes()))
            else:
                ink = mp < 128
                ink[mh_ if mh_ is not None else slice(None)] = True
                extra["Mask"] = self.book.add(stream(dic(Type=name("XObject"), Subtype=name("Image"), Width=NumberObject(mw), Height=NumberObject(mh), ImageMask=N._yes(), BitsPerComponent=NumberObject(1)), np.packbits(~ink, axis=1).tobytes()))
        return self.book.add(image_of(px, extra))

    def _pixels(self, obj, w: int, h: int) -> np.ndarray:
        """The picture as it is drawn, one pixel for one pixel."""
        import pypdfium2 as pdfium

        small = N.Small(self.book)
        plain = StreamObject()
        plain._data = obj._data
        plain.update({k: v for k, v in dict.items(obj) if k not in ("/SMask", "/Mask", "/OC", "/Metadata", "/Alternates")})
        if raw(obj, "/ImageMask") is not None and str(value(raw(obj, "/ImageMask"))) == "True":
            plain[name("ImageMask")] = N._yes()
        ref = self.book.add(plain)
        try:
            out = io.BytesIO()
            small.write(out, ref, (w, 0, 0, h, 0, 0), (0, 0, w, h), 0)
        finally:
            self.book.fresh.pop(ref.idnum, None)
        with PDFIUM:
            pdf = pdfium.PdfDocument(out.getvalue())
            try:
                bm = pdf[0].render(scale=1.0, rev_byteorder=True, fill_color=(255, 255, 255, 255))
                px = np.asarray(bm.to_numpy())[:, :, :3].copy()
            finally:
                pdf.close()
        if px.shape[:2] != (h, w):
            raise Hard("a picture of an odd size")
        return px

    def _inline(self, a, res, ctm):
        short = {"/W": "/Width", "/H": "/Height", "/BPC": "/BitsPerComponent", "/CS": "/ColorSpace", "/F": "/Filter", "/DP": "/DecodeParms", "/IM": "/ImageMask", "/D": "/Decode", "/I": "/Interpolate"}
        names = {"/G": "/DeviceGray", "/RGB": "/DeviceRGB", "/CMYK": "/DeviceCMYK", "/I": "/Indexed", "/AHx": "/ASCIIHexDecode", "/A85": "/ASCII85Decode", "/LZW": "/LZWDecode", "/Fl": "/FlateDecode", "/RL": "/RunLengthDecode", "/CCF": "/CCITTFaxDecode", "/DCT": "/DCTDecode"}

        def full(v):
            v = value(v)
            if isinstance(v, NameObject):
                return NameObject(names.get(str(v), str(v)))
            return ArrayObject([full(x) for x in v]) if isinstance(v, ArrayObject) else v

        st = StreamObject()
        st._data = bytes(a["data"])
        for k, v in dict.items(a["settings"]):
            k = short.get(str(k), str(k))
            v = full(v)
            if k == "/ColorSpace" and isinstance(v, NameObject) and got(got(res, "/ColorSpace"), str(v)) is not None:
                v = raw(got(res, "/ColorSpace"), str(v))
            st[NameObject(k)] = v
        st[name("Type")], st[name("Subtype")] = name("XObject"), name("Image")
        ref = self._image(st, ctm)
        return None if ref is None else ("FcR%d" % ref.idnum, ref)

    @staticmethod
    def _keep_inline(a, out) -> None:
        out.write(b"BI\n")
        for k, v in dict.items(a["settings"]):
            NameObject(k).write_to_stream(out)
            out.write(b" ")
            v.write_to_stream(out)
            out.write(b"\n")
        out.write(b"ID " + bytes(a["data"]) + b"\nEI\n")


def image_of(px: np.ndarray, extra: dict | None = None) -> StreamObject:
    h, w = px.shape[:2]
    gray = bool((px[:, :, 0] == px[:, :, 1]).all() and (px[:, :, 1] == px[:, :, 2]).all())
    bits, data = 8, px
    if gray:
        g = px[:, :, 0]
        data = g
        if bool(((g == 0) | (g == 255)).all()):
            bits, data = 1, np.packbits(g > 127, axis=1)
    return stream(dic(Type=name("XObject"), Subtype=name("Image"), Width=NumberObject(w), Height=NumberObject(h), ColorSpace=name("DeviceGray" if gray else "DeviceRGB"), BitsPerComponent=NumberObject(bits), **(extra or {})), np.ascontiguousarray(data).tobytes())


def _parts(page) -> bytes:
    body = value(raw(page.obj, "/Contents"))
    rows = [value(v) for v in body] if isinstance(body, ArrayObject) else [body]
    return b"\n".join(v.get_data() for v in rows if isinstance(v, StreamObject))


def _covers(boxes: list) -> bytes:
    return b"q 0 g\n" + b"".join(("%s %s %s %s re f\n" % (_n(b[0]), _n(b[1]), _n(b[2] - b[0]), _n(b[3] - b[1]))).encode() for b in boxes) + b"Q\n"


def _clean_notes(book, page, boxes: list) -> tuple:
    """Links, fields and markups that touch a box go away whole."""
    rows = got(page.obj, "/Annots", ArrayObject)
    if not rows:
        return 0, 0
    drop, fields = set(), 0
    for ref in rows:
        a = value(ref)
        r = numbers(raw(a, "/Rect")) if isinstance(a, DictionaryObject) else []
        if len(r) == 4 and any(meet((min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])), b) for b in boxes) and str(got(a, "/Subtype")) != "/Popup":
            drop.add(id(a))
    if not drop:
        return 0, 0
    left = ArrayObject()
    n = 0
    for ref in rows:
        a = value(ref)
        up = got(a, "/Parent") if isinstance(a, DictionaryObject) and str(got(a, "/Subtype")) == "/Popup" else None
        root = a
        for _ in range(50):
            more = got(root, "/IRT", DictionaryObject) if isinstance(root, DictionaryObject) else None
            if more is None:
                break
            root = more
        if id(a) in drop or id(up) in drop or id(root) in drop:
            n += 1
            if isinstance(a, DictionaryObject) and str(got(a, "/Subtype")) == "/Widget":
                fields += 1
                f = a
                for _ in range(20):
                    if not isinstance(f, DictionaryObject):
                        break
                    for k in ("/V", "/DV", "/RV", "/MK", "/AP"):
                        f.pop(NameObject(k), None)
                    f = got(f, "/Parent")
            continue
        left.append(ref)
    page.obj[name("Annots")] = left
    return n, fields


def words_in(src, boxes: dict) -> dict:
    """The text whose letters have their middle in the boxes of each page (sheet millimetres), one entry for each run. A letter
    that a box only touches does not count: how wide it is depends on the fonts of the computer."""
    import ctypes

    import pypdfium2.raw as praw

    out = {}
    with opened(src) as pdf:
        for n, rows in boxes.items():
            pg = pdf[int(n) - 1]
            tp = pg.get_textpage()
            frame, turn = visible(pg), pg.get_rotation()
            letters = []
            for i in range(tp.count_chars()):
                c = praw.FPDFText_GetUnicode(tp.raw, i)
                v = [ctypes.c_double() for _ in range(4)]
                if c in (0, 10, 13, 0xFFFE):
                    letters.append(("\n", None))
                elif chr(c).isspace() or not praw.FPDFText_GetCharBox(tp.raw, i, *(ctypes.byref(x) for x in v)):
                    letters.append((" ", None))
                else:
                    x, y = (v[0].value + v[1].value) / 2, (v[2].value + v[3].value) / 2
                    letters.append((chr(c), _boxed((x, y, x, y), frame, turn)))
            got_ = []
            for b in rows:
                run = "".join(c if at is None or b[0] <= at[0] <= b[2] and b[1] <= at[1] <= b[3] else "\n" for c, at in letters)
                got_ += [" ".join(x.split()) for x in run.split("\n") if x.strip()]
            out[n] = got_
            pg.close()
    return out


# A sheet number such as A1, B-204 or E3.1. Beside a name in the same line it is no secret of its own: it would take every bookmark of that sheet along.
SHEET = re.compile(r"[A-Za-z]{1,2}[-. ]?\d{1,4}(?:[-.]\d{1,3})?")
BROKEN = r"(?:[-\u2010\u00ad]?\s*[\r\n\ufffe\x02]\s*)?"


def as_set(words: str) -> str:
    """A pattern for words as a sheet may set them: letters spaced out, S O L V E I G, or a word broken over two lines."""
    out = []
    for w in words.lower().split():
        letters = [re.escape(c) for c in w]
        out.append(r"(?:%s|%s)" % (BROKEN.join(letters), r"[ \u00a0\t]{1,8}".join(letters)) if len(w) > 2 else "".join(letters))
    return r"\s+".join(out)


def _closed(words: str) -> str:
    """S O L V E I G as SOLVEIG; other words as they are."""
    parts = words.split()
    return "".join(parts) if len(parts) > 2 and all(len(p) == 1 for p in parts) else words


def _bare(words: str) -> str:
    """Words without the signs around them: a comma that went along must not hide a name in the bookmarks."""
    return re.sub(r"^[\W_]+|[\W_]+$", "", words)


def letters_left(src, boxes: dict) -> int:
    import ctypes

    import pypdfium2.raw as praw

    n = 0
    with opened(src) as pdf:
        for page, rows in boxes.items():
            pg = pdf[int(page) - 1]
            tp = pg.get_textpage()
            frame, turn = visible(pg), pg.get_rotation()
            for i in range(tp.count_chars()):
                if praw.FPDFText_GetUnicode(tp.raw, i) in (0, 10, 13, 32, 0xFFFE):
                    continue
                v = [ctypes.c_double() for _ in range(4)]
                if not praw.FPDFText_GetCharBox(tp.raw, i, *(ctypes.byref(x) for x in v)):
                    continue
                x0, x1, y0, y1 = (x.value for x in v)
                if x1 - x0 <= 0 or y1 - y0 <= 0:
                    continue
                c = _boxed(((x0 + x1) / 2, (y0 + y1) / 2, (x0 + x1) / 2, (y0 + y1) / 2), frame, turn)
                n += any(b[0] + 0.1 < c[0] < b[2] - 0.1 and b[1] + 0.1 < c[1] < b[3] - 0.1 for b in rows)
            pg.close()
    return n


def _dark(src, page: int, boxes: list) -> bool:
    """Whether every box is one even black in the picture of the page."""
    for b in boxes:
        w, h = b[2] - b[0], b[3] - b[1]
        dpi = min(200.0, 25.4 * 1500.0 / max(w, h))
        px = picture(src, page, dpi, True, b)
        e = 2
        inner = px[e:-e, e:-e] if min(px.shape[:2]) > 2 * e + 1 else px
        if inner.size and int(inner.max()) > 60:
            return False
    return True


def _scrub(s: str, phrases: list) -> str:
    for p in phrases:
        edge = "" if len(p) >= 4 else r"\b"
        s = re.sub(edge + re.escape(p).replace(r"\ ", r"\s+") + edge, "\u2588" * min(len(p), 12), s, flags=re.I)
    return s


def _elsewhere(book, phrases: list, pages: set) -> dict:
    """Takes the removed words out of the bookmarks, the names and the facts about the file."""
    done = {"bookmarks": 0, "facts": 0}
    root = book.root
    top = got(root, "/Outlines", DictionaryObject)
    todo, seen = [raw(top, "/First")] if top is not None else [], set()
    while todo and len(seen) < 50000:
        node = value(todo.pop())
        if not isinstance(node, DictionaryObject) or id(node) in seen:
            continue
        seen.add(id(node))
        was = said(raw(node, "/Title"))
        new = _scrub(was, phrases)
        if new != was:
            node[name("Title")] = text(new)
            done["bookmarks"] += 1
        todo += [raw(node, "/First"), raw(node, "/Next")]
    info = value(raw(book.reader.trailer, "/Info"))
    if isinstance(info, DictionaryObject):
        for k in list(dict.keys(info)):
            v = value(raw(info, k))
            if isinstance(v, str) and _scrub(said(v), phrases) != said(v):
                info[NameObject(k)] = text(_scrub(said(v), phrases))
                done["facts"] += 1
    for k in ("/Metadata", "/PieceInfo"):
        if raw(root, k) is not None:
            root.pop(NameObject(k), None)
    for n in pages:
        for k in ("/PieceInfo", "/Thumb", "/Metadata", "/LastModified"):
            book.page(n).obj.pop(NameObject(k), None)
    return done


PLACES = {"/URI": "link addresses", "/Name": "layer names", "/P": "page labels", "/V": "form fields", "/DV": "form fields", "/RC": "markup texts", "/Title": "bookmarks", "/Dest": "links"}


def _texts(o, where: str):
    """Every text that lies in one object of the file, with a word for where."""
    if isinstance(o, DictionaryObject):
        for k in list(o):
            yield from _texts(raw(o, k), PLACES.get(str(k), where))
    elif isinstance(o, ArrayObject):
        for v in list.__iter__(o):
            yield from _texts(v, where)
    elif isinstance(o, (TextStringObject, ByteStringObject)):
        yield where, said(o)


def _plain(s: str) -> str:
    return " %s " % " ".join(re.sub(r"[\W_]+", " ", s.lower()).split())


def _tiles(book):
    """The text of every fill pattern; the text of a page does not have it."""
    for o in range(1, int(book.reader.trailer.get("/Size", 0))):
        tile = value(IndirectObject(o, 0, book.reader))
        b = numbers(raw(tile, "/BBox")) if isinstance(tile, StreamObject) and number(raw(tile, "/PatternType")) == 1 else []
        if len(b) != 4 or not SHOWN.search(tile.get_data()):
            continue
        form = StreamObject()
        form._data = tile._data
        form.update({k: v for k, v in dict.items(tile) if k not in ("/Matrix", "/Type")})
        form[name("Subtype")] = name("Form")
        one = io.BytesIO()
        N.Small(book).write(one, book.add(form), ONE, b, 0)
        with opened((one.getvalue(), "")) as pdf:
            yield pdf[0].get_textpage().get_text_range() or ""


def _alone(phrases: list) -> list:
    """Each word of a short phrase that is written like a name: a surname can stand elsewhere without the first name."""
    words = {w for p in phrases if 2 <= len(p.split()) <= 4 for w in map(_bare, p.split()) if len(w) >= 4 and w[0].isupper() and not SHEET.fullmatch(w)}
    return [*phrases, *sorted(words - set(phrases))]


TOLD, TOLD_SHEETS = 1000, 20


def _still(target: str, phrases: list) -> list:
    """Where the removed words can still be read in the new file. Places outside the sheets come first, then the words that stand on the fewest sheets, each with
    its first sheets and the number of all: a name must not get lost behind the ordinary words of a title block."""
    if not phrases:
        return []
    phrases = _alone(phrases)
    want = [(p, " ".join(p.lower().split())) for p in phrases]
    out, on = [], {}
    set_as = {p: re.compile(r"\b%s\b" % re.escape(q) if len(q) < 4 else as_set(q)) for p, q in want}
    with opened((target, "")) as pdf:
        for i in range(len(pdf)):
            pg = pdf[i]
            t = (pg.get_textpage().get_text_range() or "").lower()
            pg.close()
            for p, q in want:
                if set_as[p].search(t):
                    on.setdefault(("page", p), []).append(i + 1)
    book = Book((target, ""))
    for n, pg in enumerate(book.pages, 1):
        for ref in got(pg.obj, "/Annots", ArrayObject) or []:
            a = value(ref)
            told = " ".join(" ".join(said(raw(a, k)) for k in ("/Contents", "/Subj", "/V", "/T", "/TU") if isinstance(value(raw(a, k)), str)).lower().split()) if isinstance(a, DictionaryObject) else ""
            for p, q in want:
                if q in told:
                    at = on.setdefault(("markup or field", p), [])
                    at += [n] if n not in at[-1:] else []
    want = [(p, _plain(p)) for p in phrases if _plain(p).strip()]
    places = dict.fromkeys((where, p) for o in range(1, int(book.reader.trailer.get("/Size", 0))) for where, t in _texts(value(IndirectObject(o, 0, book.reader)), "file") for p, q in want if q in _plain(t))
    out += [{"where": where, "page": 0, "text": p} for where, p in places]
    tiled = [_plain(t) for t in _tiles(book)]
    out += [{"where": "Hatches","page": 0, "text": p} for p, q in want if any(q in t for t in tiled)]
    names = got(book.root, "/Names", DictionaryObject)
    if names is not None and raw(names, "/EmbeddedFiles") is not None:
        out.append({"where": "attached files", "page": 0, "text": ""})
    rows = sorted(on.items(), key=lambda x: len(x[1]))
    some = max(1, min(TOLD_SHEETS, TOLD // max(len(rows), 1)))
    out += [{"where": where, "page": n, "text": p, "pages": len(at)} for (where, p), at in rows for n in at[:some]]
    return out[:TOLD]


def _unshare(book, old: set, done) -> list:
    """Pages often name pictures that they do not draw. The old ones must not travel in the new file that way."""
    out = []
    for n, page in enumerate(book.pages, 1):
        res = page.inherited("/Resources")
        have = got(res, "/XObject", DictionaryObject) if isinstance(res, DictionaryObject) else None
        if n in done or have is None:
            continue
        hits = [k for k, v in dict.items(have) if isinstance(v, IndirectObject) and v.idnum in old]
        if not hits:
            continue
        body = _parts(page)
        drop = [k for k in hits if not re.search(re.escape(str(k).encode()) + rb"\s+Do\b", body)]
        if len(drop) < len(hits):
            out.append({"where": "picture", "page": n, "text": ""})
        if drop:
            page.obj[name("Resources")] = DictionaryObject({**dict(dict.items(res)), NameObject("/XObject"): DictionaryObject({k: v for k, v in dict.items(have) if k not in drop})})
    return out


def as_picture(book, page, src, n: int, boxes: list, sheet: list) -> None:
    px = picture(src, n, PICTURE_DPI, False).copy()
    h, w = px.shape[:2]
    frame, turn = page.frame()
    size = (frame[2] - frame[0], frame[3] - frame[1])
    if turn in (90, 270):
        size = size[::-1]
    kx, ky = w / (size[0] * 25.4 / 72.0), h / (size[1] * 25.4 / 72.0)
    for b in sheet:
        px[max(0, math.floor(b[1] * ky) - 1):math.ceil(b[3] * ky) + 1, max(0, math.floor(b[0] * kx) - 1):math.ceil(b[2] * kx) + 1] = 0
    px = np.rot90(px, turn // 90).copy() if turn else px
    ref = book.add(image_of(px))
    cm = "%s 0 0 %s %s %s" % (_n(frame[2] - frame[0]), _n(frame[3] - frame[1]), _n(frame[0]), _n(frame[1]))
    page.obj[name("Contents")] = book.add(stream(DictionaryObject(), ("q %s cm /FcPage Do Q\n" % cm).encode() + _covers(boxes)))
    page.obj[name("Resources")] = dic(XObject=dic(FcPage=ref))


def remove(src, target: str, boxes: dict, marks: list, gone: dict, uid: str, pictures: bool = False) -> dict:
    """Writes a copy without what lies in the boxes. boxes: page number to rows of [x0, y0, x1, y1] in sheet millimetres."""
    from app.review import pdfpages as PP

    book = Book(tuple(src))
    boxes = {int(k): [[float(x) for x in b] for b in v] for k, v in boxes.items() if v}
    if not boxes:
        raise PdfError("Nothing is marked for removal.")
    told = words_in(src, boxes)
    parts = [_closed(x) for rows in told.values() for row in rows for x in (row, *(w for w in re.split(r"[:;,|]\s", row) if not SHEET.fullmatch(_bare(w))))]
    phrases = sorted({w for w in map(_bare, parts) if len(w.replace(" ", "")) >= 2}, key=len, reverse=True)
    by: dict = {}
    for m in marks:
        by.setdefault(int(m["page"]), []).append(m)
    total = {"letters": 0, "lines": 0, "pictures": 0, "notes": 0, "fields": 0}
    as_pictures = []
    old: set = set()
    for n in range(1, len(book.pages) + 1):
        if n in by or str(n) in gone or got(book.pages[n - 1].obj, "/Annots", ArrayObject) is not None:
            N.apply(book, n, by.get(n, []), set(gone.get(str(n)) or ()), uid)
    for n, sheet in boxes.items():
        page = book.page(n)
        frame, turn = page.frame()
        user = []
        for b in sheet:
            p, q = pdf_point(b[:2], frame, turn), pdf_point(b[2:], frame, turn)
            user.append((min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])))
        k, f = _clean_notes(book, page, user)
        total["notes"] += k - f
        total["fields"] += f
        sweep = Sweep(book, user)
        try:
            if pictures:
                raise Hard("asked for")
            res = page.inherited("/Resources")
            body = StreamObject()
            body._data = _parts(page)
            data, new, _took = sweep.run(body, res if isinstance(res, DictionaryObject) else DictionaryObject(), ONE)
            page.obj[name("Contents")] = book.add(stream(DictionaryObject(), b"q\n" + data + b"Q\n" + _covers(user)))
            page.obj[name("Resources")] = new
        except (PdfError, MemoryError):
            raise
        except Exception:
            as_picture(book, page, src, n, user, sheet)
            as_pictures.append(n)
        old |= sweep.old
        for c in ("letters", "lines", "pictures"):
            total[c] += sweep.count[c]
    other = _elsewhere(book, phrases, set(boxes))
    shared = _unshare(book, old, set(boxes))
    part = "%s.%s.check.pdf" % (target, os.urandom(4).hex())
    try:
        for last in (False, True):
            done = PP.assemble([{"src": src, "page": i} for i in range(1, len(book.pages) + 1)], part, {src[0]: book})
            bad = [n for n in boxes if letters_left((part, ""), {n: boxes[n]}) or not _dark((part, ""), n, boxes[n])]
            if not bad:
                break
            if last:
                raise PdfError("The check of the new file still found something in a marked place on page %d. Nothing was saved." % bad[0])
            for n in bad:
                page = book.page(n)
                frame, turn = page.frame()
                user = [(min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])) for p, q in ((pdf_point(b[:2], frame, turn), pdf_point(b[2:], frame, turn)) for b in boxes[n])]
                as_picture(book, page, src, n, user, boxes[n])
                if n not in as_pictures:
                    as_pictures.append(n)
        still = _still(part, phrases) + shared
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.unlink(part)
    return {**total, **other, "places": sum(len(v) for v in boxes.values()), "pages": done["pages"], "as_pictures": sorted(as_pictures), "still": still, "signatures": done.get("signatures", 0), "unprotected": done["unprotected"], "checked": True, "words": phrases}


def find(src, words: list, pages: list | None = None, whole: bool = False, most: int = 5000) -> list:
    """Every place of the given words, letter by letter, as boxes in sheet millimetres."""
    import ctypes

    import pypdfium2.raw as praw

    out = []
    with opened(src) as pdf:
        for n in pages or range(1, len(pdf) + 1):
            pg = pdf[n - 1]
            tp = pg.get_textpage()
            count = tp.count_chars()
            chars = "".join(chr(praw.FPDFText_GetUnicode(tp.raw, i)) if praw.FPDFText_GetUnicode(tp.raw, i) else " " for i in range(count)).lower()
            frame, turn = visible(pg), pg.get_rotation()
            for w in words:
                pat = re.compile(as_set(w))
                for m in pat.finditer(chars):
                    a, b = m.span()
                    if whole and (a and chars[a - 1].isalnum() or b < count and chars[b].isalnum()):
                        continue
                    row = []
                    for i in range(a, b):
                        v = [ctypes.c_double() for _ in range(4)]
                        if chars[i].isspace() or not praw.FPDFText_GetCharBox(tp.raw, i, *(ctypes.byref(x) for x in v)):
                            continue
                        size = praw.FPDFText_GetFontSize(tp.raw, i)
                        c = _boxed((v[0].value, v[2].value, v[1].value, v[3].value), frame, turn)
                        row.append((c, size))
                    if not row:
                        continue
                    for box in _lines([r[0] for r in row]):
                        out.append({"page": n, "box": [round(box[0] - 0.4, 2), round(box[1] - 0.4, 2), round(box[2] + 0.4, 2), round(box[3] + 0.4, 2)], "text": w})
                    if len(out) >= most:
                        return out
            pg.close()
    return out


def _lines(rows: list) -> list:
    """Boxes of letters joined to one box for each line of text."""
    out: list = []
    for b in rows:
        if out:
            a = out[-1]
            side = max(a[3] - a[1], b[3] - b[1], a[2] - a[0] if len(rows) > 1 and a[3] - a[1] > a[2] - a[0] else 0.0, 1.0)
            if b[0] - a[2] < 1.5 * side and a[0] - b[2] < 1.5 * side and b[1] - a[3] < 1.5 * side and a[1] - b[3] < 1.5 * side and (min(a[3], b[3]) > max(a[1], b[1]) - 0.3 * side or min(a[2], b[2]) > max(a[0], b[0]) - 0.3 * side):
                out[-1] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                continue
        out.append(list(b))
    return out

