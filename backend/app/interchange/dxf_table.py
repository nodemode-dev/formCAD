import math
import re

from ezdxf.tools.text import plain_mtext

from app.doc.kinds.table import MAX_COLS, MAX_ROWS, TableObject, new_cell

SPACE = re.compile(r"\s+")


def _plain(text: str) -> str:
    return SPACE.sub("", text)


def _cells(tags) -> tuple:
    """The tags before the first cell, and one list of tags for each cell."""
    head, cells = [], []
    for tag in tags:
        if tag.code == 171:
            cells.append([])
        (cells[-1] if cells else head).append((tag.code, tag.value))
    return head, cells


def _first(tags: list, code: int, default=None):
    return next((v for c, v in tags if c == code), default)


def _text(tags: list) -> str:
    value = _first(tags, 302)
    raw = "".join(str(v) for c, v in tags if c == 303) + str(value) if value is not None else "".join(str(v) for c, v in tags if 1 <= c <= 3)
    return plain_mtext(raw).rstrip("\n") if raw else ""


def adopted(found, own) -> bool:
    """`own` is the copy FormCAD wrote beside a table, `found` what the file says now: the table, or a block reference that stands for it.
    The copy takes over where the table is now. False when another program changed what is in it."""
    if found.kind == "table":
        if any(len(a) != len(b) or any(abs(x - y) > 1e-6 * max(1.0, abs(y)) for x, y in zip(a, b)) for a, b in ((found.col_widths, own.col_widths), (found.row_heights, own.row_heights))):
            return False
        hidden = own.cover()
        for r, row in enumerate(found.cells):
            for c, cell in enumerate(row):
                if (r, c) not in hidden and _plain(cell["text"]) != _plain(plain_mtext(str(own.cells[r][c].get("text", "") or "").replace("\n", "\\P"))):
                    return False
        own.position, own.rotation = list(found.position), found.rotation if abs(math.remainder(found.rotation - own.rotation, math.tau)) > 1e-9 else own.rotation
        return True
    sx, sy = float(found.scale[0]), float(found.scale[1])
    if any(abs(v) > 1e-12 for v in found.position) and sx > 0 and sy > 0:
        own.position, own.rotation = list(found.position), own.rotation + found.rotation
        if sx != 1.0 or sy != 1.0:
            own.col_widths, own.row_heights, own.text_scale = [w * sx for w in own.col_widths], [h * sy for h in own.row_heights], own.text_scale * sy
    return True


def _drawn(block) -> dict:
    """Height and attachment of every text in the picture of the table, by its bare text."""
    out: dict = {}
    for e in block or ():
        if e.dxftype() == "MTEXT":
            out.setdefault(_plain(e.plain_text()), (float(e.dxf.get("char_height", 0.0) or 0.0), int(e.dxf.get("attachment_point", 0) or 0)))
        elif e.dxftype() == "TEXT":
            out.setdefault(_plain(e.plain_text()), (float(e.dxf.get("height", 0.0) or 0.0), 0))
    return out


def _rises(block) -> bool:
    """Whether the picture lies above the insertion point: a table that is read from the bottom up."""
    ys = [float(p[1]) for e in block or () if e.dxftype() == "LINE" for p in (e.dxf.start, e.dxf.end)]
    return bool(ys) and max(ys) > 1e-6 * max(1.0, abs(min(ys)))


def table(e, block) -> TableObject | None:
    """The table as FormCAD's own, or None when its picture has to stand for it."""
    try:
        tags = e.xtags.get_subclass("AcDbTable")
    except Exception:
        return None
    head, found = _cells(list(tags)[1:])
    rows, cols = int(_first(head, 91, 0) or 0), int(_first(head, 92, 0) or 0)
    heights = [float(v) for c, v in head if c == 141]
    widths = [float(v) for c, v in head if c == 142]
    if not (0 < rows <= MAX_ROWS and 0 < cols <= MAX_COLS) or len(heights) != rows or len(widths) != cols or len(found) != rows * cols:
        return None
    if min(heights + widths) <= 0 or any(int(_first(c, 171, 1)) != 1 for c in found) or _rises(block):
        return None
    try:
        placed = [(t.code, t.value) for t in e.xtags.get_subclass("AcDbBlockReference")]
    except Exception:
        return None
    if abs(float(_first(placed, 210, (0, 0, 1))[2]) - 1.0) > 1e-6 or any(abs(float(_first(placed, c, 1.0)) - 1.0) > 1e-9 for c in (41, 42)):
        return None
    drawn = _drawn(block)
    cells, covered = [], set()
    for r in range(rows):
        row = []
        for c in range(cols):
            tags = found[r * cols + c]
            cell = new_cell()
            if (r, c) not in covered:
                span = [max(1, min(int(_first(tags, 176, 1) or 1), rows - r)), max(1, min(int(_first(tags, 175, 1) or 1), cols - c))]
                cell["span"] = span
                covered.update((rr, cc) for rr in range(r, r + span[0]) for cc in range(c, c + span[1]))
                cell["text"] = _text(tags)
                tall, where = drawn.get(_plain(cell["text"]), (0.0, 0))
                cell["height"] = float(_first(tags, 140, 0.0) or 0.0) or tall or None
                align = int(_first(tags, 170, 0) or 0) or where
                cell["align"] = align if 1 <= align <= 9 else None
            row.append(cell)
        cells.append(row)
    way = _first(head, 11, (1.0, 0.0, 0.0))
    title = cells[0][0]["span"][1] == cols and cols > 1
    at = e.dxf.insert
    return TableObject(position=[float(at[0]), float(at[1]), float(at[2])], col_widths=widths, row_heights=heights, cells=cells, row_styles=[""] * rows,
                       title=title, header=title and rows > 1, rotation=math.atan2(float(way[1]), float(way[0])) + math.radians(float(_first(placed, 50, 0.0) or 0.0)))


def styles(doc, metric: bool) -> dict:
    """The table styles of a file as FormCAD's own, by their handles."""
    from app.doc import tables as T

    out = {}
    shelf = doc.rootdict.get("ACAD_TABLESTYLE")
    for name, obj in list(shelf.items()) if hasattr(shelf, "items") else ():
        try:
            tags = [(t.code, t.value) for t in obj.xtags.get_subclass("AcDbTableStyle")]
            rec = T.new_tablestyle(metric, str(name))
            starts = [i for i, (c, _v) in enumerate(tags) if c == 7]
            head = tags[:starts[0]]
            quiet = [v for c, v in head if c in (280, 281)][-2:]
            rec["title_row"], rec["header_row"] = (not int(v) for v in quiet)
            margins = (float(_first(head, 40, rec["margin"])), float(_first(head, 41, rec["margin"])))
            kinds = {c["name"]: c for c in rec["cell_styles"]}
            for kind, a, b in zip(("Data", "Title", "Header"), starts, starts[1:] + [len(tags)]):
                row, cell = tags[a:b], kinds[kind]
                cell.update(text_style=str(row[0][1]) or "Standard", text_height=float(_first(row, 140, cell["text_height"])), alignment=min(9, max(1, int(_first(row, 170, 5)))),
                            text_color=int(_first(row, 62, 0)), fill=int(_first(row, 63, 7)) if int(_first(row, 283, 0)) else None, margin_h=margins[0], margin_v=margins[1])
                for k, edge in enumerate(("top", "inside_h", "bottom", "left", "inside_v", "right")):
                    cell["borders"][edge] = {"visible": bool(int(_first(row, 284 + k, 1))), "color": int(_first(row, 64 + k, 0)), "lineweight": int(_first(row, 274 + k, -2))}
            rec["margin"], rec["text_height"] = margins[0], kinds["Data"]["text_height"]
            out[str(obj.dxf.handle).upper()] = rec
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            continue
    return out
