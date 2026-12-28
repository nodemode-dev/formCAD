"""Columns of a multiline text. Files before version 2018 store every further column as a text of its own, later ones store one text
with \\N where a column ends."""

from ezdxf.entities.mtext import ColumnType, MTextColumns


def read(e) -> tuple:
    """The whole text and the column setup of FormCAD, or the text as it is and an empty setup."""
    if not e.has_columns:
        return e.text, {}
    c = e.columns
    parts = [e.text] + [x.text for x in c.linked_columns]
    text = "".join(p if p.endswith("\\N") or i == len(parts) - 1 else p + "\\N" for i, p in enumerate(parts))
    if c.width <= 0 or c.column_type == ColumnType.NONE:
        return text, {}
    kind = "dynamic" if c.column_type == ColumnType.DYNAMIC else "static"
    return text, {"type": kind, "count": 0 if kind == "dynamic" and c.auto_height else max(1, int(c.count)), "gutter": float(c.gutter_width), "height": float(c.defined_height),
                  "heights": [float(h) for h in c.heights], "reversed": bool(c.reversed_column_flow)}


def write(ent, columns: dict, width: float, linked: bool = False) -> None:
    """Columns inside the text, or for older files (linked) as one text for each column."""
    kind = str(columns.get("type") or "none").lower()
    if kind not in ("static", "dynamic") or width <= 0:
        return
    c = MTextColumns()
    c.column_type = ColumnType.DYNAMIC if kind == "dynamic" else ColumnType.STATIC
    c.heights = [float(h) for h in columns.get("heights") or []] if kind == "dynamic" else []
    c.auto_height = kind == "dynamic" and not c.heights
    c.count = max(1, int(columns.get("count") or 0), len(c.heights), ent.text.count("\\N") + 1)
    c.width, c.gutter_width = float(width), max(0.0, float(columns.get("gutter") or 0.0))
    c.defined_height = 0.0 if c.heights else float(columns.get("height") or 0.0)
    c.reversed_column_flow = bool(columns.get("reversed"))
    c.update_total_width()
    c.total_height = max(c.heights, default=c.defined_height)
    if not linked:
        ent.setup_columns(c)
        return
    parts = ent.text.split("\\N")
    ent.setup_columns(c, linked=True)
    ent.text = parts[0]
    for col, text in zip(c.linked_columns, parts[1:]):
        col.text = text
    if ent.doc is not None:
        ent.add_sub_entities_to_entitydb(ent.doc.entitydb)


def to_record(c) -> dict:
    return {"col_type": 2 if c.column_type == ColumnType.DYNAMIC else 1, "col_width": float(c.width), "col_gutter": float(c.gutter_width),
            "col_auto": int(c.auto_height), "col_flow_reversed": int(c.reversed_column_flow), "col_heights": [float(h) for h in c.heights] or [0.0] * int(c.count)}


def of_record(r: dict):
    kind = int(r.get("col_type") or 0)
    if kind not in (1, 2) or float(r.get("col_width") or 0.0) <= 0:
        return None
    c = MTextColumns()
    c.column_type = ColumnType.DYNAMIC if kind == 2 else ColumnType.STATIC
    c.auto_height = kind == 2 and bool(r.get("col_auto"))
    c.heights = [float(h) for h in r.get("col_heights") or []] if kind == 2 and not c.auto_height else []
    c.width, c.gutter_width = float(r["col_width"]), max(0.0, float(r.get("col_gutter") or 0.0))
    c.count = max(1, int(r.get("col_count") or 0), len(c.heights))
    c.defined_height = float(r.get("rect_height") or 0.0)
    c.reversed_column_flow = bool(r.get("col_flow_reversed"))
    c.update_total_width()
    c.total_height = max(c.heights, default=c.defined_height)
    return c
