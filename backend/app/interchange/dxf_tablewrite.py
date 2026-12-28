"""Writes a table as ACAD_TABLE with its style and its picture (DXF reference, ACAD_TABLE and TABLESTYLE)."""

import io
import math

from ezdxf.entities import factory
from ezdxf.entities.dxfentity import DXFTagStorage
from ezdxf.lldxf.extendedtags import ExtendedTags
from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
from ezdxf.lldxf.tags import Tags

from app.doc import tableops
from app.doc import tables as T
from app.doc.entities import Hatch, Line, MText
from app.interchange import dxfw_tables as TB

OWN_STYLE = "formCAD"
EDGES = ("top", "inside_h", "bottom", "left", "inside_v", "right")


def _aci(color, none: int = 0) -> int:
    if color is None:
        return none
    return int(color) if isinstance(color, (int, float)) else TB.nearest_aci(color) if str(color).startswith("#") else none


def _line(text: str) -> str:
    return str(text).replace("\r", "").replace("\n", "\\P").replace("^", "^ ").replace("\t", "^I")


def _load(doc, rows: list, cls=None):
    text = "".join("%d\n%s\n" % r for r in rows)
    tags = ExtendedTags(Tags(tag_compiler(ascii_tags_loader(io.StringIO(text + "0\nEOF\n"))))[:-1])
    return cls.load(tags, doc) if cls else factory.load(tags, doc)


def write_styles(w) -> None:
    """The table styles of the drawing, so that a table of another program finds the style it names."""
    shelf = w.doc.rootdict.get("ACAD_TABLESTYLE")
    if shelf is None or not hasattr(shelf, "add"):
        return
    for rec in w.d.tables["tablestyles"].values():
        name = str(rec["name"])
        if name in shelf:
            continue
        kinds = {c.get("name"): c for c in rec.get("cell_styles") or []}
        plain = T.new_tablestyle(w.d.metric)["cell_styles"]
        data, title, head = (kinds.get(k) or plain[i] for k, i in (("Data", 2), ("Title", 0), ("Header", 1)))
        rows = [(0, "TABLESTYLE"), (5, w.doc.entitydb.next_handle()), (330, shelf.dxf.handle), (100, "AcDbTableStyle"), (280, 0), (3, OWN_STYLE), (70, 0), (71, 0),
                (40, float(data.get("margin_h", 1.0))), (41, float(data.get("margin_v", 1.0))), (280, 0 if rec.get("title_row", True) else 1), (281, 0 if rec.get("header_row", True) else 1)]
        for c in (data, title, head):
            rows += [(7, c.get("text_style") or "Standard"), (140, float(c.get("text_height", 2.5))), (170, int(c.get("alignment", 4))), (62, _aci(c.get("text_color"))),
                     (63, _aci(c.get("fill"), 7)), (283, 0 if c.get("fill") is None else 1), (90, 512), (91, 0), (1, "")]
            for k, edge in enumerate(EDGES):
                b = (c.get("borders") or {}).get(edge) or {}
                rows += [(274 + k, int(b.get("lineweight", -2))), (284 + k, 1 if b.get("visible", True) else 0), (64 + k, _aci(b.get("color")))]
        obj = _load(w.doc, rows, DXFTagStorage)
        w.doc.entitydb.add(obj)
        w.doc.objects.add_object(obj)
        shelf.add(name, obj)


def picture(e, d) -> list:
    """What the table looks like, around its insertion point: fills, lines and texts."""
    ts, cover, out = tableops.style_rec(d, e.style) or {}, e.cover(), []
    c0, s0 = math.cos(e.rotation), math.sin(e.rotation)

    def at(x, y):
        return [x * c0 - y * s0, x * s0 + y * c0, 0.0]

    xs = [0.0]
    for width in e.col_widths:
        xs.append(xs[-1] + float(width))
    for part in e.parts():
        rows, ox, oy = part["rows"], float(part["dx"]), float(part["dy"])
        ys = [oy]
        for r in rows:
            ys.append(ys[-1] - float(e.row_heights[r]))
        texts = []
        for v, r in enumerate(rows):
            for c in range(e.cols()):
                an = cover.get((r, c))
                if an is not None and an[0] in rows[:v] + [r]:
                    continue
                cell, eff = e.cells[r][c], tableops.effective(d, e, r, c)
                rs, cs = cell.get("span", [1, 1])
                deep = 1
                while deep < rs and v + deep < len(rows) and rows[v + deep] == r + deep:
                    deep += 1
                x0, x1, y0, y1 = ox + xs[c], ox + xs[min(c + cs, e.cols())], ys[v], ys[v + deep]
                if eff["fill"] is not None:
                    ring = [{"p": at(x, y)[:2], "bulge": 0.0} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
                    out.append(Hatch(solid=True, pattern="SOLID", color=eff["fill"], loops=[{"vertices": ring, "sources": [], "outer": True, "depth": 0}]))
                words = str(cell.get("text", "") or "")
                if not words.strip():
                    continue
                row, col = divmod(eff["align"] - 1, 3)
                x = (x0 + eff["margin_h"], (x0 + x1) / 2.0, x1 - eff["margin_h"])[col]
                y = (y0 - eff["margin_v"], (y0 + y1) / 2.0, y1 + eff["margin_v"])[row]
                texts.append(MText(position=at(x, y), height=eff["text_height"], width=max(0.0, x1 - x0 - 2 * eff["margin_h"]), attachment=eff["align"], rotation=e.rotation,
                                   style=eff["text_style"], contents=words, color=0 if eff["text_color"] in (None, 256) else eff["text_color"]))
        runs: dict = {}
        for v in range(len(rows) + 1):
            for c in range(e.cols()):
                pair = (rows[v - 1] if v else None, rows[v] if v < len(rows) else None)
                _edge(runs, ("h", v), c, tableops.edge_border(d, e, ts, "h", pair, c, cover))
        for v, r in enumerate(rows):
            for c in range(e.cols() + 1):
                _edge(runs, ("v", c), v, tableops.edge_border(d, e, ts, "v", (c - 1 if c else None, c if c < e.cols() else None), r, cover))
        for (way, k, color, weight), steps in runs.items():
            for a, b in steps:
                ends = [at(ox + xs[a], ys[k]), at(ox + xs[b], ys[k])] if way == "h" else [at(ox + xs[k], ys[a]), at(ox + xs[k], ys[b])]
                out.append(Line(start=ends[0], end=ends[1], color=color, lineweight=weight))
        out += texts
    for x in out:
        x.linetype = "ByBlock"
    return out


def _edge(runs: dict, line: tuple, step: int, spec) -> None:
    if not spec or not spec.get("visible", True):
        return
    found = runs.setdefault((*line, spec.get("color") or 0, int(spec.get("lineweight", -2))), [])
    if found and found[-1][1] == step:
        found[-1][1] = step + 1
    else:
        found.append([step, step + 1])


def entity(w, e, name: str, owner: str):
    """The table itself. `name` is the block with its picture."""
    d, doc = w.d, w.doc
    shelf = doc.rootdict.get("ACAD_TABLESTYLE")
    style = shelf.get(e.style) or shelf.get("Standard") if shelf is not None else None
    looks = {k: v for k, v in w.props(e).items() if k not in ("thickness", "extrusion")}
    rows = [(0, "ACAD_TABLE"), (5, doc.entitydb.next_handle()), (330, owner), (100, "AcDbEntity")]
    rows += [(code, looks[k]) for k, code in (("layer", 8), ("linetype", 6), ("color", 62), ("lineweight", 370), ("ltscale", 48), ("invisible", 60), ("true_color", 420), ("transparency", 440)) if k in looks]
    p = e.position
    suppressed = (0 if e.title else 1) | (0 if e.header else 2)
    rows += [(100, "AcDbBlockReference"), (2, name), (10, float(p[0])), (20, float(p[1])), (30, float(p[2]) if len(p) > 2 else 0.0), (100, "AcDbTable"), (280, 0),
             (342, style.dxf.handle if hasattr(style, "dxf") else "0"), (343, doc.blocks.get(name).block_record_handle), (11, math.cos(e.rotation)), (21, math.sin(e.rotation)), (31, 0.0),
             (90, 22), (91, e.rows()), (92, e.cols()), (93, suppressed), (94, 0), (95, 0), (96, 0)]
    rows += [(280, 1)] * (not e.title) + [(281, 1)] * (not e.header)
    rows += [(141, float(h)) for h in e.row_heights] + [(142, float(x)) for x in e.col_widths]
    cover = e.cover()
    for r, line in enumerate(e.cells):
        for c, cell in enumerate(line):
            eff, inside = tableops.effective(d, e, r, c), (r, c) in cover
            deep, wide = (1, 1) if inside else cell.get("span", [1, 1])
            fill = eff["fill"] if cell.get("fill") is not None else None
            flags = 0x1 | 0x20 | (0x2 | 0x4 if fill is not None else 0)
            rows += [(171, 1), (172, 0), (173, int(inside)), (174, 0), (175, int(wide)), (176, int(deep)), (91, flags), (178, 0), (145, 0.0), (170, eff["align"])]
            if fill is not None:
                rows += [(283, 1), (63, _aci(fill, 7))]
            rows.append((140, float(eff["text_height"])))
            words = "" if inside else _line(cell.get("text", "") or "")
            chunks = [words[i:i + 250] for i in range(0, len(words), 250)] or [""]
            rows += [(92, 0), (301, "CELL_VALUE"), (93, 6 if words else 1), (90, 4 if words else 0)]
            if words:
                rows += [(3, s) for s in chunks[:-1]] + [(1, chunks[-1])]
            rows += [(94, 0), (300, ""), (302, words), (304, "ACVALUE_END")]
    return _load(doc, rows)


def plain(e, d) -> list:
    """The picture in the drawing itself, of lines and single texts, for files that know neither tables nor paragraphs."""
    from app.doc.entities import Text
    from ezdxf.tools.text import plain_mtext

    out = []
    for x in picture(e, d):
        if x.kind == "hatch":
            continue
        for name in x.POINTS:
            q = getattr(x, name)
            setattr(x, name, [q[0] + e.position[0], q[1] + e.position[1], 0.0])
        if x.color == 0:
            x.color = e.color
        x.layer, x.linetype, x.lineweight = e.layer, "ByLayer", -1
        if x.kind == "line":
            out.append(x)
            continue
        words = plain_mtext(x.contents, split=True)
        row, col = divmod(x.attachment - 1, 3)
        gap = x.height * 1.6
        for i, text in enumerate(words):
            down = gap * (i if row == 0 else i - (len(words) - 1) / 2.0 if row == 1 else i - len(words) + 1)
            at = [x.position[0] + down * math.sin(x.rotation), x.position[1] - down * math.cos(x.rotation), 0.0]
            out.append(Text(position=at, align_point=list(at), height=x.height, text=text, rotation=x.rotation, style=x.style, halign=col, valign=3 - row, color=x.color, layer=e.layer))
    return out
