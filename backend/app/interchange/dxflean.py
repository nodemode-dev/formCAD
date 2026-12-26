"""Writes the plain objects of a drawing as finished text instead of through the full writer, letter for letter the same: LINE, POINT,
CIRCLE, ARC, TEXT, MTEXT, LWPOLYLINE, INSERT and HATCH that carry nothing special. Every other object takes the way through ezdxf."""

import io
import math

from ezdxf.entities import factory
from ezdxf.lldxf import validator
from ezdxf.lldxf.tagwriter import TagWriter
from ezdxf.tools.text import split_mtext_string

from app.doc import patterns
from app.interchange import dxfcommon as C
from app.interchange.dxfquick import XPOINT, XREAL, XTEXT, XWHOLE
from app.interchange.errors import Report

LOOK = ("layer", "color", "linetype", "lineweight", "ltscale", "transparency", "visible")
UP = [0.0, 0.0, 1.0]
CACHED = {"box", "old_style"}


class Lean:
    """One written object in the place of an ezdxf entity: enough of one for the tables of handles, owners and types."""

    __slots__ = ("handle", "owner", "kind", "text")
    is_alive = True
    is_virtual = False
    has_extension_dict = False
    extension_dict = xdata = reactors = appdata = None

    def __init__(self, handle, owner, kind, text):
        self.handle, self.owner, self.kind, self.text = handle, owner, kind, text

    @property
    def dxf(self):
        return self

    def dxftype(self) -> str:
        return self.kind

    def hasattr(self, name: str) -> bool:
        return name in ("handle", "owner")

    def get(self, name: str, default=None):
        return getattr(self, name) if name in ("handle", "owner") else default

    def has_xdata(self, _app: str) -> bool:
        return False

    def notify(self, _message, _data=None) -> None:
        """ezdxf tells every entity before it writes; there is nothing left to bring up to date here."""

    def export_dxf(self, tagwriter) -> None:
        if tagwriter.dxfversion >= "AC1015":
            tagwriter.write_str("  0\n%s\n  5\n%s\n330\n%s\n%s" % (self.kind, self.handle, self.owner, self.text))
        elif tagwriter.write_handles:
            tagwriter.write_str("  0\n%s\n  5\n%s\n%s" % (self.kind, self.handle, self.text))
        else:
            tagwriter.write_str("  0\n%s\n%s" % (self.kind, self.text))


def plain_extra(e) -> bool:
    return not e.extra or e.extra.keys() <= CACHED


def _p(code: int, p) -> str:
    return "%3d\n%s\n%3d\n%s\n%3d\n%s\n" % (code, float(p[0]), code + 10, float(p[1]), code + 20, float(p[2]) if len(p) > 2 else 0.0)


def _f(code: int, v) -> str:
    return "%3d\n%s\n" % (code, v)


class Writer:
    """`makers` finds the way to the text by the name of the method of the full writer it stands for."""

    def __init__(self, full):
        self.w = full
        self.doc = full.doc
        self.db = full.doc.entitydb
        self.new = full.rank >= 1
        self.looks: dict = {}
        self.names: dict = {}
        self.fills: dict = {}
        self.spaces: dict = {}
        self.makers = {"Writer.w_" + k: getattr(self, k) for k in ("line", "point", "circle", "arc", "text", "insert") + (("mtext", "lwpolyline", "hatch") if self.new else ())}
        d = full.d
        self.whole = {h for r in d.tables["groups"].values() for h in r.get("members") or ()} if "groups" in d.tables else set()
        self.whole |= {h for e in d.ents.values() if e.kind == "hatch" for loop in e.loops for h in loop.get("sources") or ()}

    def write(self, e, lay, fn) -> bool:
        """False when the object has to go through the full writer."""
        make = self.makers.get(getattr(fn, "__qualname__", ""))
        if make is None or e.handle <= 0 or e.handle in self.whole or e.reactors or e.annotation_scales or e.plot_style != "ByLayer" or e.normal != UP or not plain_extra(e):
            return False
        space = self.spaces.get(id(lay))
        if space is None:
            rec = lay.block_record
            space = self.spaces[id(lay)] = (rec.dxf.handle, rec.entity_space.entities, rec.is_any_paperspace, lay)
        handle = "%X" % e.handle
        if space[2] or handle in self.db:
            return False
        head = self.look(e)
        body = make(e) if head else None
        notes = self.notes(e.xdata) if body and e.xdata else ""
        if not body or notes is None:
            return False
        self.db.handles._handle += 3 if e.kind == "insert" else 1
        for app in e.xdata:
            self.w.appid(app)
        lean = Lean(handle, space[0], "LWPOLYLINE" if e.kind == "lwpolyline" else e.kind.upper(), head + body + notes)
        self.db._database[handle] = lean
        space[1].append(lean)
        return True

    def look(self, e) -> str:
        key = (e.layer, e.color, type(e.color), e.linetype, e.lineweight, e.ltscale, e.transparency, type(e.transparency), e.visible)
        text = self.looks.get(key)
        if text is None:
            try:
                attribs = {k: v for k, v in self.w.props(e).items() if k not in ("thickness", "extrusion")}
                out = io.StringIO()
                factory.new("LINE", attribs).export_acdb_entity(TagWriter(out, C.VERSIONS[self.w.version]))
                text = out.getvalue()
            except Exception:
                text = ""
            self.looks[key] = text
        return text

    def notes(self, xdata: dict) -> str | None:
        """What another program wrote behind the object."""
        out = []
        for app, items in xdata.items():
            if app == C.APPID or not app:
                return None
            out.append("1001\n%s\n" % app)
            for code, v in items[1:] if items and list(items[0]) == [1001, app] else items:
                if code in XTEXT and type(v) is str and "\n" not in v and "\r" not in v:
                    out.append("%d\n%s\n" % (code, v))
                elif code in XREAL and type(v) is float or code in XWHOLE and type(v) is int:
                    out.append("%d\n%s\n" % (code, v))
                elif code in XPOINT and len(v) == 3:
                    out.append(_p(code, v))
                else:
                    return None
        return "".join(out)

    def name(self, value: str) -> bool:
        ok = self.names.get(value)
        if ok is None:
            ok = self.names[value] = bool(value) and "\n" not in value and "\r" not in value and validator.is_valid_block_name(value)
        return ok

    def mark(self, name: str) -> str:
        return "100\n%s\n" % name if self.new else ""

    def line(self, e) -> str:
        return self.mark("AcDbLine") + _p(10, e.start) + _p(11, e.end) + self.thick(e)

    def thick(self, e) -> str:
        return " 39\n%s\n" % float(e.thickness) if e.thickness else ""

    def point(self, e) -> str:
        return self.mark("AcDbPoint") + _p(10, e.position) + self.thick(e) + (_f(50, math.degrees(e.angle)) if e.angle else "")

    def circle(self, e) -> str:
        return self.mark("AcDbCircle") + _p(10, e.center) + _f(40, float(e.radius)) + self.thick(e)

    def arc(self, e) -> str:
        return self.circle(e) + self.mark("AcDbArc") + _f(50, math.degrees(e.start_angle)) + _f(51, math.degrees(e.end_angle))

    def text(self, e) -> str | None:
        style, words = e.style or "Standard", C.esc_line(e.text)
        if not (e.height > 0 and e.width_factor > 0) or not self.name(style) or "\n" in words or words.endswith("^") or not (0 <= e.halign < 6 and 0 <= e.valign < 4):
            return None
        out = [self.mark("AcDbText"), _p(10, e.position), _f(40, float(e.height)), _f(1, words), self.thick(e)]
        if e.rotation:
            out.append(_f(50, math.degrees(e.rotation)))
        if e.oblique:
            out.append(_f(51, math.degrees(e.oblique)))
        if style != "Standard":
            out.append(_f(7, style))
        if abs(e.width_factor - 1.0) > 1e-12:
            out.append(_f(41, float(e.width_factor)))
        if turned := self.w.lettering(e):
            out.append(_f(71, turned["text_generation_flag"]))
        if e.halign:
            out.append(_f(72, int(e.halign)))
        if e.align_point is not None and (e.halign or e.valign):
            out.append(_p(11, e.align_point))
        out.append(self.mark("AcDbText"))
        if e.valign:
            out.append(_f(73, int(e.valign)))
        return "".join(out)

    def mtext(self, e) -> str | None:
        style = e.style or "Standard"
        if e.columns or e.thickness or not e.height > 0 or not self.name(style) or not 1 <= e.attachment < 10 or e.line_spacing_style not in (1, 2) or not 0.25 <= e.line_spacing <= 4.0:
            return None
        words = C.esc_multi(e.contents).replace("\n", "\\P")
        out = ["100\nAcDbMText\n", _p(10, e.position), _f(40, float(e.height))]
        if e.width:
            out.append(_f(41, float(e.width)))
        out.append(_f(71, int(e.attachment)))
        chunks = split_mtext_string(words, size=250) or [""]
        out += ["  3\n%s\n" % s for s in chunks[:-1]] + ["  1\n%s\n" % chunks[-1]]
        if style != "Standard":
            out.append(_f(7, style))
        if e.rotation:
            out.append(_f(50, math.degrees(e.rotation)))
        if e.line_spacing_style != 1:
            out.append(_f(73, int(e.line_spacing_style)))
        if abs(e.line_spacing - 1.0) > 1e-12:
            out.append(_f(44, float(e.line_spacing)))
        return "".join(out)

    def insert(self, e) -> str | None:
        if e.attributes or not self.name(e.block) or len(e.scale) != 3 or not all(e.scale) or e.thickness:
            return None
        rows, cols, gaps = 1, 1, (0.0, 0.0)
        if e.array:
            a = e.array
            rows, cols = int(a.get("rows", 1) or 1), int(a.get("cols", a.get("columns", 1)) or 1)
            if rows < 1 or cols < 1:
                return None
            if rows > 1 or cols > 1:
                gaps = float(a.get("col_spacing", a.get("column_spacing", 0.0)) or 0.0), float(a.get("row_spacing", 0.0) or 0.0)
        out = [self.mark("AcDbMInsertBlock" if rows > 1 or cols > 1 else "AcDbBlockReference"), "  2\n%s\n" % e.block, _p(10, e.position)]
        out += [_f(code, float(v)) for code, v in zip((41, 42, 43), e.scale) if v != 1]
        if e.rotation:
            out.append(_f(50, math.degrees(e.rotation)))
        out += [_f(code, v) for code, v in ((70, cols), (71, rows)) if v != 1]
        out += [_f(code, v) for code, v in ((44, gaps[0]), (45, gaps[1])) if v]
        return "".join(out)

    def lwpolyline(self, e) -> str | None:
        if not e.vertices:
            return None
        out = ["100\nAcDbPolyline\n 90\n%d\n 70\n%d\n" % (len(e.vertices), (1 if e.closed else 0) | (128 if e.linetype_gen else 0))]
        if e.const_width:
            out.append(_f(43, float(e.const_width)))
        if e.elevation:
            out.append(_f(38, float(e.elevation)))
        out.append(self.thick(e))
        for v in e.vertices:
            x, y = v["p"][:2]
            out.append(" 10\n%s\n 20\n%s\n" % (float(x), float(y)))
            s, w = v.get("sw", 0.0), v.get("ew", 0.0)
            if s or w:
                out.append(" 40\n%s\n 41\n%s\n" % (float(s), float(w)))
            if v.get("bulge"):
                out.append(" 42\n%s\n" % float(v["bulge"]))
        return "".join(out)

    def hatch(self, e) -> str | None:
        if e.thickness or not self.told(e) or not 0 <= e.style < 3:
            return None
        solid = e.solid
        if not solid and not self.name(e.pattern):
            return None
        out = ["100\nAcDbHatch\n", _p(10, (0.0, 0.0, e.elevation)), "210\n0.0\n220\n0.0\n230\n1.0\n  2\n%s\n 70\n%d\n 71\n%d\n 91\n%d\n" % ("SOLID" if solid else e.pattern, solid, bool(e.associative), len(e.loops))]
        for loop in e.loops:
            verts = loop["vertices"]
            arcs = any(v["bulge"] for v in verts)
            out.append(" 92\n%d\n 72\n%d\n 73\n1\n 93\n%d\n" % ((1 if loop["outer"] else 0) | 2, arcs, len(verts)))
            for v in verts:
                x, y = v["p"]
                out.append(" 10\n%s\n 20\n%s\n" % (float(x), float(y)))
                if arcs:
                    out.append(" 42\n%s\n" % float(v["bulge"]))
            out.append(" 97\n0\n")
        out.append(" 75\n%d\n 76\n%d\n" % (int(e.style), 1 if solid or patterns.known(e.pattern) else 2))
        if not solid:
            out.append(self.fill(e)[1])
        out.append(" 98\n0\n")
        return "".join(out)

    def fill(self, e) -> tuple:
        """Whether a pattern comes back from its lines as it is, and these lines as text. Its start point is the origin."""
        key = (e.pattern, e.pattern_angle, e.pattern_scale)
        got = self.fills.get(key)
        if got is None:
            from types import SimpleNamespace

            from app.interchange import dxf_read

            lines = self.w.pattern_rows(e, patterns.families_of(e), (0.0, 0.0))
            back = type(e)(pattern=e.pattern, pattern_angle=math.radians(math.degrees(e.pattern_angle)), pattern_scale=float(e.pattern_scale or 1.0))
            stub = SimpleNamespace(d=self.w.d, r=Report())
            drawn = [SimpleNamespace(angle=float(a), base_point=b, offset=o, dash_length_items=list(s)) for a, b, o, s in lines]
            dxf_read.Reader.pattern_drawn(stub, SimpleNamespace(pattern=SimpleNamespace(lines=drawn)), back)
            same = (back.pattern_lines, back.origin, back.pattern_angle, back.pattern_scale) == ([], [0.0, 0.0], e.pattern_angle, e.pattern_scale)
            text = " 52\n%s\n 41\n%s\n 77\n0\n 78\n%d\n" % (math.degrees(e.pattern_angle), float(e.pattern_scale or 1.0), len(lines))
            for a, b, o, s in lines:
                text += " 53\n%s\n 43\n%s\n 44\n%s\n 45\n%s\n 46\n%s\n 79\n%d\n" % (float(a), float(b[0]), float(b[1]), float(o[0]), float(o[1]), len(s))
                text += "".join(" 49\n%s\n" % v for v in s)
            got = self.fills[key] = (bool(lines) and same, text)
        return got

    def told(self, e) -> bool:
        """Whether a hatch comes back from a file whole without the copy that FormCAD writes beside it."""
        if e.gradient or e.background or e.gap or e.annotative or e.pattern_lines or e.origin_mode != "current" or e.origin != [0.0, 0.0]:
            return False
        if not e.loops or patterns.is_solid(e.pattern) != bool(e.solid) or e.solid and (e.pattern, e.pattern_angle, e.pattern_scale) != ("SOLID", 0.0, 1.0):
            return False
        for i, loop in enumerate(e.loops):
            verts = loop.get("vertices") or ()
            outer = loop.get("outer")
            if loop.keys() != {"vertices", "sources", "outer", "depth"} or loop["sources"] or len(verts) < 2 or type(outer) is not bool or i == 0 and not outer or loop["depth"] != (0 if outer else 1):
                return False
            if any(v.keys() != {"p", "bulge"} or len(v["p"]) != 2 for v in verts):
                return False
        return bool(e.solid) or self.fill(e)[0]
