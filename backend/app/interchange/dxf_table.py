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
    raw = str(value) if value is not None else "".join(str(v) for c, v in tags if 1 <= c <= 3)
    return plain_mtext(raw).rstrip("\n") if raw else ""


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
