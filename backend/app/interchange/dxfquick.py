"""Reads the plain objects of a DXF text straight from its lines: LINE, POINT, CIRCLE, ARC, TEXT, MTEXT, LWPOLYLINE, POLYLINE, INSERT and
HATCH. Everything else, and every object that holds a value this module does not know, stays in the text for the full reader. The two are
put together again in the order of the file. An object that would come out differently here belongs to the full reader."""

import io
import logging
import math
from types import SimpleNamespace

from app.doc.entities import Arc, Circle, Hatch, Insert, Line, LwPolyline, MText, Point, Polyline3d, Text
from app.interchange import dxfcommon as C

STYLE = {8, 6, 62, 370, 48, 60, 420, 430, 440}
IGNORED = {67, 410, 284, 380, 390}
XTEXT, XREAL, XWHOLE, XPOINT = {1000, 1002, 1003, 1005}, {1040, 1041, 1042}, {1070, 1071}, {1010, 1011, 1012, 1013}
LINKED = {"VERTEX", "ATTRIB", "SEQEND"}
HUGE = 1e99
SPEC = {
    "LINE": ((10, 11), (39,)), "POINT": ((10,), (39, 50)), "CIRCLE": ((10,), (39, 40)), "ARC": ((10,), (39, 40, 50, 51)),
    "TEXT": ((10, 11), (39, 40, 1, 50, 51, 7, 41, 71, 72, 73)), "INSERT": ((10,), (2, 41, 42, 43, 50, 70, 71, 44, 45, 66)),
    "MTEXT": ((10,), (40, 41, 71, 72, 1, 7, 50, 73, 44, 46, 42, 43)), "LWPOLYLINE": ((), (90, 70, 43, 38, 39)),
    "HATCH": ((10,), (2, 70, 71)), "POLYLINE": ((10,), (66, 70, 39, 40, 41, 71, 72, 73, 74, 75)), "VERTEX": ((10,), (70, 40, 41, 42, 50, 91)),
}
NEEDED = {"LINE": (10, 11), "POINT": (10,), "CIRCLE": (10, 40), "ARC": (10, 40, 50, 51), "TEXT": (10, 40, 1), "INSERT": (10, 2), "MTEXT": (10, 40, 1), "VERTEX": (10,)}
CLASSED = {"MTEXT", "LWPOLYLINE", "HATCH"}


class Reread(Exception):
    """What was set aside does not fit the document that was read from the rest."""


class _Leave(Exception):
    """This object belongs to the full reader."""


class _Plan:
    __slots__ = ("handle", "owner", "paper", "style", "codes", "run", "at", "more")


class Set:
    """`rest` is the text without the plain objects. `spaces` holds for every block, by its name in small letters, the objects of the
    file in their order; `drawn` holds those of the section ENTITIES with the owner and the paper space mark they name. An object is
    an entity, a tuple of an entity and what the reader still has to do with it, or the handle of one that stayed in `rest`."""

    def __init__(self):
        self.rest = ""
        self.spaces: dict = {}
        self.drawn: list = []
        self.count = 0
        self.used: set = set()


def _plan(kind: str, shape: tuple):
    points, single = SPEC[kind]
    p = _Plan()
    p.handle = p.owner = p.paper = None
    p.at, p.more, p.style = {}, [], []
    classes, i, n = 0, 1, len(shape)
    first_own = second = None
    while i < n:
        c = shape[i]
        if c == 100:
            classes += 1
            if classes == 2:
                second = i
        elif c in STYLE:
            p.style.append(i)
        elif c == 5:
            if p.handle is not None or classes:
                return None
            p.handle = i
        elif c == 330:
            if p.owner is not None or classes:
                return None
            p.owner = i
        elif c == 67:
            if p.paper is not None:
                return None
            p.paper = i
        elif c in IGNORED:
            pass
        elif c in points or c == 210:
            if c in p.at or i + 1 >= n or shape[i + 1] != c + 10:
                return None
            z = i + 2 < n and shape[i + 2] == c + 20
            p.at[c] = (i, z)
            first_own = i if first_own is None else first_own
            i += 2 if z else 1
        elif c == 3 and kind == "MTEXT":
            p.more.append(i)
            first_own = i if first_own is None else first_own
        elif c in single:
            if c in p.at:
                return None
            p.at[c] = i
            first_own = i if first_own is None else first_own
        else:
            return None
        i += 1
    if len({shape[k] for k in p.style}) != len(p.style) or any(c not in p.at for c in NEEDED.get(kind, ())):
        return None
    if kind in CLASSED and (classes != 2 or first_own is not None and first_own < second):
        return None
    s = p.style
    p.codes = tuple(shape[k] for k in s)
    p.run = (s[0], s[-1] + 1) if s and s[-1] - s[0] + 1 == len(s) else None
    return p


class _Reader:
    def __init__(self, codes, vals, look, version):
        self.codes, self.vals = codes, vals
        self.look = look
        self.version = version
        self.plans: dict = {}
        self.styles: dict = {}
        self.texts: dict = {}
        self.first = self.last = None

    def plan(self, kind, a, b):
        key = (kind, *self.codes[a:b])
        try:
            p = self.plans[key]
        except KeyError:
            p = self.plans[key] = _plan(kind, key[1:])
        if p is None:
            raise _Leave
        self.last = p
        return p

    def style(self, p, a):
        v = self.vals
        key = (p.codes, *(v[a + p.run[0]:a + p.run[1]] if p.run else [v[a + i] for i in p.style]))
        st = self.styles.get(key)
        if st is None:
            st = self.styles[key] = self.look(p.codes, key[1:]) or ()
        if not st:
            raise _Leave
        return st

    def base(self, p, a) -> tuple:
        """Handle, owner, the seven values of the look, and the values every entity starts with."""
        v = self.vals
        up = p.at.get(210)
        if up is not None:
            i, z = up
            if float(v[a + i]) != 0.0 or float(v[a + i + 1]) != 0.0 or not z or float(v[a + i + 2]) != 1.0:
                raise _Leave
        t = p.at.get(39)
        return (int(v[a + p.handle], 16) if p.handle is not None else 0, "", *self.style(p, a), float(v[a + t]) if t is not None else 0.0,
                [0.0, 0.0, 1.0], "ByLayer", [], {}, [], {})

    def point(self, p, a, code) -> list:
        i, z = p.at[code]
        v = self.vals
        i += a
        return [float(v[i]), float(v[i + 1]), float(v[i + 2]) if z else 0.0]

    def num(self, p, a, code, default=0.0) -> float:
        i = p.at.get(code)
        return default if i is None else float(self.vals[a + i])

    def whole(self, p, a, code, default=0) -> int:
        i = p.at.get(code)
        return default if i is None else int(self.vals[a + i])

    def word(self, value: str) -> str:
        out = self.texts.get(value)
        if out is None:
            if "\\" in value or "\r" in value:
                raise _Leave
            out = self.texts[value] = value
        return out

    def line(self, a, b):
        p = self.plan("LINE", a, b)
        s, e = self.point(p, a, 10), self.point(p, a, 11)
        if not abs(s[0]) + abs(s[1]) + abs(s[2]) + abs(e[0]) + abs(e[1]) + abs(e[2]) < HUGE:
            raise _Leave
        return Line(*self.base(p, a), s, e)

    def point_(self, a, b):
        p = self.plan("POINT", a, b)
        at = self.point(p, a, 10)
        _sound(*at)
        return Point(*self.base(p, a), at, math.radians(self.num(p, a, 50) or 0.0))

    def circle(self, a, b):
        p = self.plan("CIRCLE", a, b)
        at, r = self.point(p, a, 10), self.num(p, a, 40)
        _sound(*at, r)
        return Circle(*self.base(p, a), at, r)

    def arc(self, a, b):
        p = self.plan("ARC", a, b)
        at, r, s, e = self.point(p, a, 10), self.num(p, a, 40), self.num(p, a, 50), self.num(p, a, 51)
        _sound(*at, r, s, e)
        return Arc(*self.base(p, a), at, r, math.radians(s), math.radians(e))

    def text(self, a, b):
        p = self.plan("TEXT", a, b)
        if self.whole(p, a, 71):
            raise _Leave
        at, h, turn, wide, lean = self.point(p, a, 10), self.num(p, a, 40), self.num(p, a, 50), self.num(p, a, 41, 1.0), self.num(p, a, 51)
        words = self.vals[a + p.at[1]]
        if "\\" in words or "^" in words:
            words = C.unesc_line(words)
        ha, va = self.whole(p, a, 72), self.whole(p, a, 73)
        end = self.point(p, a, 11) if 11 in p.at and (ha or va) else None
        _sound(*at, h, turn, wide, lean, *(end or ()))
        style = self.word(self.vals[a + p.at[7]]) if 7 in p.at else "Standard"
        return Text(*self.base(p, a), at, end, h, words, math.radians(turn), wide or 1.0, math.radians(lean), style, ha, va)

    def mtext(self, a, b):
        p = self.plan("MTEXT", a, b)
        v = self.vals
        at, h, turn, wide, gap = self.point(p, a, 10), self.num(p, a, 40), self.num(p, a, 50), self.num(p, a, 41), self.num(p, a, 44, 1.0)
        tall = self.num(p, a, 46)
        _sound(*at, h, turn, wide, gap, tall)
        words = "".join([v[a + i] for i in p.more] + [v[a + p.at[1]]])
        if not words:
            raise _Leave  # It may be an empty column of another text, which only the full reader knows.
        if "\r" in words or len(p.more) and max(p.more) > p.at[1]:
            raise _Leave
        if "\\U+" in words or "^" in words:
            words = C.unesc_multi(words)
        m = MText(*self.base(p, a), at, h, wide, self.whole(p, a, 71, 1), math.radians(turn), self.word(v[a + p.at[7]]) if 7 in p.at else "Standard",
                  words, gap or 1.0, self.whole(p, a, 73, 1) or 1, {})
        kept = {}
        if 72 in p.at:
            kept["flow_direction"] = self.whole(p, a, 72)
        if 46 in p.at:
            kept["defined_height"] = tall
        if kept:
            m.extra[C.KEEP] = {"type": "MTEXT", **kept}
        return m

    def insert(self, a, b):
        p = self.plan("INSERT", a, b)
        if self.whole(p, a, 66):
            raise _Leave
        at, sc, turn = self.point(p, a, 10), [self.num(p, a, 41, 1.0), self.num(p, a, 42, 1.0), self.num(p, a, 43, 1.0)], self.num(p, a, 50)
        _sound(*at, *sc, turn)
        rows, cols, field = self.whole(p, a, 71, 1) or 1, self.whole(p, a, 70, 1) or 1, {}
        if rows > 1 or cols > 1:
            field = {"rows": rows, "cols": cols, "row_spacing": self.num(p, a, 45), "col_spacing": self.num(p, a, 44)}
            _sound(field["row_spacing"], field["col_spacing"])
        return Insert(*self.base(p, a), self.word(self.vals[a + p.at[2]]), at, sc, math.radians(turn), [], field)

    def lwpolyline(self, a, b):
        c, v = self.codes, self.vals
        try:
            k = c.index(10, a, b)
        except ValueError:
            raise _Leave
        p = self.plan("LWPOLYLINE", a, k)
        if b - k > 3 and c[b - 3] == 210:
            if float(v[b - 3]) != 0.0 or float(v[b - 2]) != 0.0 or float(v[b - 1]) != 1.0 or c[b - 1] != 230:
                raise _Leave
            b -= 3
        verts, flags = _vertices(c, v, k, b), self.whole(p, a, 70)
        wide, high = self.num(p, a, 43), self.num(p, a, 38)
        _sound(wide, high)
        return LwPolyline(*self.base(p, a), verts, bool(flags & 1), wide, high, bool(flags & 128))

    def polyline(self, spans):
        """An old polyline: its head, its vertices and the mark behind the last one."""
        a, b = spans[0]
        p = self.plan("POLYLINE", a, b)
        self.first = p
        flags = self.whole(p, a, 70)
        if flags & 80 or 66 in p.at and not self.whole(p, a, 66):
            raise _Leave
        sw, ew = self.num(p, a, 40), self.num(p, a, 41)
        base, high = self.base(p, a), self.point(p, a, 10)[2] if 10 in p.at else 0.0
        verts, points, total = [], [], sw + ew + high
        for a, b in spans[1:-1]:
            q = self.plan("VERTEX", a, b)
            at = self.point(q, a, 10)
            total += abs(at[0]) + abs(at[1]) + abs(at[2])
            if flags & 8:
                points.append(at)
            elif not self.whole(q, a, 70) & 16:
                bulge, s, e = self.num(q, a, 42), self.num(q, a, 40, sw), self.num(q, a, 41, ew)
                total += abs(bulge) + abs(s) + abs(e)
                verts.append({"p": at[:2], "bulge": bulge, "sw": s, "ew": e})
        _sound(total)
        if flags & 8:
            return Polyline3d(*base, points, bool(flags & 1))
        out = LwPolyline(*base, verts, bool(flags & 1), 0.0, high, bool(flags & 128))
        out.extra["old_style"] = True
        return out

    def hatch(self, a, b):
        c, v = self.codes, self.vals
        try:
            k = c.index(91, a, b)
        except ValueError:
            raise _Leave
        p = self.plan("HATCH", a, k)
        paths, i = [], k + 1
        while i < b and c[i] == 92:
            i = self.path(i, b, paths)
        single, lines = {}, []
        while i < b:
            n = c[i]
            if n in (75, 76, 77, 41, 52, 47) and n not in single:
                single[n] = v[i]
                i += 1
            elif n == 78 and 78 not in single:
                single[78] = v[i]
                i = self.pattern(i + 1, b, lines)
            elif n == 98:
                if any(x not in (10, 20) for x in c[i + 1:b]) or (b - i) % 2 == 0:
                    raise _Leave
                break
            else:
                raise _Leave
        solid = bool(self.whole(p, a, 70)) if 70 in p.at else False
        h = Hatch(*self.base(p, a))
        h.solid = solid
        h.pattern = "SOLID" if solid else (self.word(v[a + p.at[2]]) if 2 in p.at else "ANSI31") or "ANSI31"
        turn, scale = float(single.get(52, 0.0)), float(single.get(41, 1.0))
        h.pattern_angle, h.pattern_scale = math.radians(turn), scale or 1.0
        h.associative, h.style = bool(self.whole(p, a, 71)), int(single.get(75, 0))
        h.elevation = self.point(p, a, 10)[2] if 10 in p.at else 0.0
        _sound(turn, scale, h.elevation)
        if any(type(row[1]) is tuple for row in paths) or lines and not solid:
            return h, paths, lines
        h.loops = loops(paths, None)
        return h

    def path(self, i, b, paths) -> int:
        """One boundary, from its group 92 to the first value that is not part of it."""
        c, v = self.codes, self.vals
        flags = int(v[i])
        i += 1
        if flags & 2:
            while i < b and c[i] in (72, 73, 93):
                i += 1
            k = i
            while i < b and c[i] in (10, 20, 42):
                i += 1
            shape = _vertices(c, v, k, i, False) if i > k else []
        else:
            if c[i] == 93:
                i += 1
            edges = []
            while i < b and c[i] == 72:
                t = int(v[i])
                if t == 1 and c[i + 1:i + 5] == [10, 20, 11, 21]:
                    x0, y0, x1, y1 = map(float, v[i + 1:i + 5])
                    _sound(x0, y0, x1, y1)
                    edges.append(SimpleNamespace(type=SimpleNamespace(name="LINE"), start=(x0, y0), end=(x1, y1)))
                    i += 5
                elif t == 2 and c[i + 1:i + 7] == [10, 20, 40, 50, 51, 73]:
                    x, y, r, s, e = map(float, v[i + 1:i + 6])
                    _sound(x, y, r, s, e)
                    ccw = bool(int(v[i + 6]))
                    edges.append(SimpleNamespace(type=SimpleNamespace(name="ARC"), center=(x, y), radius=r, start_angle=s if ccw else 360.0 - e, end_angle=e if ccw else 360.0 - s, ccw=ccw))
                    i += 7
                else:
                    raise _Leave
            shape = tuple(edges)
        source = []
        if i < b and c[i] == 97:
            i += 1
            while i < b and c[i] == 330:
                source.append(int(v[i], 16))
                i += 1
        elif i < b and c[i] == 330:
            raise _Leave
        paths.append((flags, shape, [h for h in source if h]))
        return i

    def pattern(self, i, b, lines) -> int:
        c, v = self.codes, self.vals
        while i < b and c[i] == 53:
            if c[i + 1:i + 6] != [43, 44, 45, 46, 79]:
                raise _Leave
            turn, x, y, dx, dy = map(float, v[i:i + 5])
            i += 6
            dashes = []
            while i < b and c[i] == 49:
                dashes.append(float(v[i]))
                i += 1
            _sound(turn, x, y, dx, dy, *dashes)
            lines.append(SimpleNamespace(angle=turn, base_point=(x, y), offset=(dx, dy), dash_length_items=dashes))
        return i

    def one(self, kind, a, b):
        """The object, with what FormCAD wrote beside it when there is some."""
        c, v = self.codes, self.vals
        if c[b - 1] < 1000:
            return READ[kind](self, a, b)
        x = c.index(1001, a, b)
        beside, foreign, i = None, {}, x
        while i < b:
            app, end = v[i], i + 1
            while end < b and c[end] != 1001:
                end += 1
            if app in foreign or app == C.APPID and beside:
                raise _Leave
            if app == C.APPID:
                if end == i + 1 or not v[i + 1].startswith(C.SNAP_MAGIC) or c[i + 1:end] != [1000] * (end - i - 1):
                    raise _Leave
                beside = [(1000, s) for s in v[i + 1:end]]
            elif kind == "MTEXT" or app == "ACAD" and kind in C.OWN_XDATA:
                raise _Leave
            else:
                foreign[app] = self.notes(i + 1, end)
            i = end
        got = READ[kind](self, a, x)
        if foreign:
            (got[0] if type(got) is tuple else got).xdata = foreign
        if beside is None:
            return got
        ent, paths, lines = got if type(got) is tuple else (got, None, None)
        return ent, paths, lines, beside

    def notes(self, i, end) -> list:
        """What another program wrote behind an object, value by value."""
        c, v, out = self.codes, self.vals, []
        while i < end:
            n = c[i]
            if n in XTEXT:
                out.append([n, v[i]])
            elif n in XREAL:
                out.append([n, float(v[i])])
            elif n in XWHOLE:
                out.append([n, int(v[i])])
            elif n in XPOINT and c[i + 1:i + 3] == [n + 10, n + 20] and i + 2 < end:
                out.append([n, (float(v[i]), float(v[i + 1]), float(v[i + 2]))])
                i += 2
            else:
                raise _Leave
            i += 1
        return out


READ = {"LINE": _Reader.line, "POINT": _Reader.point_, "CIRCLE": _Reader.circle, "ARC": _Reader.arc, "TEXT": _Reader.text, "MTEXT": _Reader.mtext,
        "INSERT": _Reader.insert, "LWPOLYLINE": _Reader.lwpolyline, "HATCH": _Reader.hatch}


def _sound(*numbers) -> None:
    if not sum(map(abs, numbers)) < HUGE:
        raise _Leave


def _vertices(c, v, k, b, wide: bool = True) -> list:
    n = b - k
    if c[k:b] == [10, 20] * (n // 2):
        xs, ys = list(map(float, v[k:b:2])), list(map(float, v[k + 1:b:2]))
        _sound(*xs, *ys)
        if wide:
            return [{"p": [x, y], "bulge": 0.0, "sw": 0.0, "ew": 0.0} for x, y in zip(xs, ys)]
        return [{"p": [x, y], "bulge": 0.0} for x, y in zip(xs, ys)]
    out, i, last, total = [], k, None, 0.0
    names = {42: "bulge", 40: "sw", 41: "ew"} if wide else {42: "bulge"}
    while i < b:
        n = c[i]
        if n == 10:
            if i + 1 >= b or c[i + 1] != 20:
                raise _Leave
            x, y = float(v[i]), float(v[i + 1])
            total += abs(x) + abs(y)
            last = {"p": [x, y], "bulge": 0.0, "sw": 0.0, "ew": 0.0} if wide else {"p": [x, y], "bulge": 0.0}
            out.append(last)
            i += 2
            continue
        if n in names:
            last[names[n]] = value = float(v[i])
            total += abs(value)
        elif n != 91:
            raise _Leave
        i += 1
    _sound(total)
    return out


def loops(paths: list, chain) -> list:
    out = []
    for i, (flags, shape, source) in enumerate(paths):
        verts = chain(list(shape)) if type(shape) is tuple else shape
        if len(verts) < 2:
            continue
        out.append({"vertices": verts, "sources": source, "outer": bool(flags & 1) or i == 0, "depth": 0 if (flags & 1 or i == 0) else 1})
    return out


def _looks(common, version: str):
    """The look of an object from its values, taken once from the full reader for every different set of values."""
    from ezdxf.entities import factory
    from ezdxf.lldxf.extendedtags import ExtendedTags
    from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
    from ezdxf.lldxf.tags import Tags

    doc = SimpleNamespace(dxfversion=version)
    said: list = []

    class Ear(logging.Handler):
        def emit(self, record):
            said.append(record)

    def look(codes, values):
        if any("\\" in s or "\r" in s for s in values):
            return None
        new = version > "AC1009"
        rows = [(0, "LINE")] + ([(100, "AcDbEntity")] if new else []) + list(zip(codes, values)) + ([(100, "AcDbLine")] if new else [])
        rows += [(10, "0"), (20, "0"), (30, "0"), (11, "1"), (21, "0"), (31, "0"), (0, "EOF")]
        text = "".join("%d\n%s\n" % r for r in rows)
        log, ear = logging.getLogger("ezdxf"), Ear()
        log.addHandler(ear)
        try:
            tags = Tags(tag_compiler(ascii_tags_loader(io.StringIO(text))))[:-1]
            ent = factory.load(ExtendedTags(tags), doc)
            out = Line()
            common(ent, out)
        except Exception:
            return None
        finally:
            log.removeHandler(ear)
        if said:
            said.clear()
            return None
        return out.layer, out.color, out.linetype, out.lineweight, out.ltscale, out.transparency, out.visible

    return look


def split(text: str, common) -> Set | None:
    """None when the whole file is a matter for the full reader."""
    try:
        return _split(text, common)
    except (ValueError, IndexError, KeyError, TypeError, OverflowError):
        return None


def _split(text: str, common) -> Set | None:
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    del text
    while lines and not lines[-1].strip():
        lines.pop()
    if len(lines) % 2 or lines[-1].strip() != "EOF":
        return None
    codes = lines[0::2]
    known = {s: int(s) for s in set(codes)}
    codes = list(map(known.__getitem__, codes))
    vals = lines[1::2]
    heads = [i for i, c in enumerate(codes) if c == 0]
    kinds = [vals[i].strip() for i in heads]
    heads.append(len(codes))
    if kinds[0] != "SECTION" or kinds[-1] != "EOF" or kinds.count("EOF") != 1 or not set(kinds) & (set(READ) | {"POLYLINE"}):
        return None
    sections, i = {}, 0
    while i < len(kinds) - 1:
        if kinds[i] != "SECTION" or codes[heads[i] + 1] != 2:
            return None
        end = kinds.index("ENDSEC", i)
        name = vals[heads[i] + 1]
        if name in sections or "SECTION" in kinds[i + 1:end]:
            return None
        sections[name] = (i, end)
        i = end + 1
    if "ENTITIES" not in sections or "HEADER" not in sections:
        return None
    version, seed = "AC1009", None
    a = heads[sections["HEADER"][0]]
    b = heads[sections["HEADER"][1]]
    head = vals[a:b]
    if "$ACADVER" in head:
        version = head[head.index("$ACADVER") + 1]
    if "$HANDSEED" in head:
        seed = a + head.index("$HANDSEED") + 1
        if codes[seed] != 5:
            return None
    taken, wanted, pictures = set(), set(), set()
    for name, (s, e) in sections.items():
        if name in ("HEADER", "CLASSES", "ACDSDATA", "THUMBNAILIMAGE"):
            continue
        for i in range(s, e):
            a, b, kind = heads[i], heads[i + 1], kinds[i]
            code = 105 if kind == "DIMSTYLE" else 5
            k = a + 1
            if b - a < 4 or codes[k] != code:
                k = next((k for k in range(k, min(b, a + 4)) if codes[k] == code), 0)
            if k:
                h = int(vals[k], 16)
                if h <= 0 or h in taken:
                    return None
                taken.add(h)
            if kind in ("GROUP", "VIEWPORT"):
                wanted.update(int(vals[k], 16) for k in range(a, b) if codes[k] == 340)
            elif kind == "ACAD_TABLE":
                pictures.update(vals[k].casefold() for k in range(a, b) if codes[k] == 2)
    reader = _Reader(codes, vals, _looks(common, version), version)
    out = Set()
    keep: list = []

    def objects(i, end, items) -> int:
        """Takes the objects from `i` on. `items` receives them with their owner and paper space mark."""
        while i < end:
            kind = kinds[i]
            a, b = heads[i], heads[i + 1]
            if kind in LINKED or kind in ("BLOCK", "ENDBLK"):
                return i
            last = i + 1
            while last < end and kinds[last] in LINKED:
                last += 1
            got = None
            try:
                if kind == "POLYLINE":
                    reader.first = None
                    if last - i > 1 and kinds[last - 1] == "SEQEND" and kinds[i + 1:last - 1] == ["VERTEX"] * (last - i - 2) and not blocked[0]:
                        got = reader.polyline([(heads[k], heads[k + 1]) for k in range(i, last)])
                elif kind in READ and not blocked[0]:
                    got = reader.one(kind, a, b)
                    reader.first = reader.last
                    if last > i + 1:
                        raise ValueError
            except _Leave:
                got = None
            if got is not None and wanted and (got[0] if type(got) is tuple else got).handle in wanted:
                got = None
            if got is None:
                owner, paper = _place(codes, vals, a, b)
                got = _handle(codes, vals, a, b)
                keep.append((a, heads[last]))
            else:
                out.count += 1
                p = reader.first
                owner, paper = vals[a + p.owner] if p.owner else None, p.paper is not None and int(vals[a + p.paper]) != 0
            items.append((got, owner, paper))
            i = last
        return i

    blocked = [False]
    for name, (s, e) in sections.items():
        first = heads[s]
        if name == "ENTITIES":
            keep.append((first, heads[s + 1]))
            if objects(s + 1, e, out.drawn) != e:
                return None
        elif name == "BLOCKS":
            keep.append((first, heads[s + 1]))
            i = s + 1
            while i < e:
                if kinds[i] != "BLOCK":
                    return None
                a, b = heads[i], heads[i + 1]
                title = vals[codes.index(2, a, b)].casefold()
                if title in out.spaces:
                    return None
                keep.append((a, b))
                items = out.spaces[title] = []
                blocked[0] = title in pictures
                i = objects(i + 1, e, items)
                if i >= e or kinds[i] != "ENDBLK":
                    return None
                keep.append((heads[i], heads[i + 1]))
                i += 1
            blocked[0] = False
        else:
            keep.append((first, heads[e]))
        keep.append((heads[e], heads[e + 1]))
    if not out.count:
        return None
    keep.append((heads[-2], heads[-1]))
    top = max(taken, default=0)
    if seed is None:
        lines[2 * heads[sections["HEADER"][0]] + 3] += "\n  9\n$HANDSEED\n  5\n%X" % (top + 1)
    elif int(vals[seed], 16) <= top:
        lines[2 * seed + 1] = "%X" % (top + 1)
    rest, run = [], None
    for a, b in keep:
        if run and run[1] == a:
            run[1] = b
        else:
            run = [a, b]
            rest.append(run)
    out.rest = "\n".join("\n".join(lines[2 * a:2 * b]) for a, b in rest) + "\n"
    return out


def _handle(codes, vals, a, b) -> str | None:
    for k in range(a + 1, min(b, a + 4)):
        if codes[k] == 5:
            return vals[k]
    return ""


def _place(codes, vals, a, b) -> tuple:
    """The owner an object names before its first class mark, and whether it says that it lies on paper."""
    owner, group = None, False
    for k in range(a + 1, b):
        c = codes[k]
        if c == 100:
            break
        if c == 102:
            group = vals[k].startswith("{")
        elif c == 330 and not group:
            owner = vals[k]
        elif c == 67:
            return owner, int(vals[k]) != 0
    try:
        return owner, int(vals[codes.index(67, a, b)]) != 0
    except ValueError:
        return owner, False


def of_space(found: Set, doc, layout) -> list | None:
    """The objects of a layout or block in the order of the file, each as FormCAD's own or as the full reader's."""
    name = str(layout.block_record.dxf.name).casefold()
    rows = [r[0] for r in found.spaces.get(name, ())]
    found.used.add(name)
    if name in ("*model_space", "*paper_space"):
        model, paper = (doc.block_records.get(n).dxf.handle for n in ("*Model_Space", "*Paper_Space"))
        on_paper = name == "*paper_space"
        rows += [got for got, owner, mark in found.drawn if (False if owner == model else True if owner == paper else mark) == on_paper]
        found.used.add("")
    return rows


def merged(found: Set, doc, layout) -> list:
    rows, full = of_space(found, doc, layout), list(layout)
    if sum(type(r) is str for r in rows) == len(full):
        left = iter(full)
        return [next(left) if type(r) is str else r for r in rows]
    there = {e.dxf.handle: e for e in full}
    names = {r for r in rows if type(r) is str}
    if len(there) != len(full) or not set(there) <= names:
        raise Reread
    return [there[r] if type(r) is str else r for r in rows if type(r) is not str or r in there]


def all_used(found: Set) -> bool:
    return not any(rows for name, rows in found.spaces.items() if name not in found.used)


def usable(ent) -> bool:
    """False for an object with a place or a size that is no number, or beyond anything that can be drawn."""
    todo = [v for k, v in ent.__dict__.items() if k not in C.COMMON_FIELDS or k in ("thickness", "normal", "ltscale")]
    while todo:
        v = todo.pop()
        t = type(v)
        if t is float:
            if not -HUGE < v < HUGE:
                return False
        elif t is list or t is tuple:
            todo.extend(v)
        elif t is dict:
            todo.extend(v.values())
    return True
