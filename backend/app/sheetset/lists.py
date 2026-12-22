import copy
import os

from app.sheetset import fields, store
from app.sheetset.store import SheetSetError

COLUMNS = {"number": "Number", "title": "Title", "group": "Group", "index": "No.", "file": "Drawing", "layout": "Layout"}


def columns_of(raw) -> list:
    cols = [str(c).strip() for c in (raw.split(",") if isinstance(raw, str) else raw or ["number", "title"]) if str(c).strip()]
    return [c.lower() if c.lower() in COLUMNS else c for c in cols] or ["number", "title"]


def rows_of(st, link: dict) -> list:
    cols = columns_of(link.get("columns"))
    out = [[COLUMNS.get(c, c) for c in cols]]
    only = str(link.get("group") or "").casefold()
    by_group = bool(link.get("grouped"))
    last = None
    for i, s in enumerate(st["sheets"]):
        g = fields.group_name(st, s)
        if only and g.casefold() != only:
            continue
        if by_group and g != last:
            last = g
            if g:
                out.append([g] + [""] * (len(cols) - 1))
        cells = []
        for c in cols:
            if c == "group":
                cells.append(g)
            elif c == "index":
                cells.append(str(i + 1))
            elif c == "file":
                cells.append(os.path.basename(s["file"]))
            elif c in COLUMNS:
                cells.append(s[c])
            else:
                cells.append(next((v for k, v in s["props"].items() if k.casefold() == c.casefold()), "") or next((v for k, v in st["props"].items() if k.casefold() == c.casefold()), ""))
        out.append(cells)
    return out


def set_path(link: dict, host: str) -> str:
    p = str(link.get("sheetset") or "")
    if not p:
        return ""
    return os.path.realpath(p if os.path.isabs(p) or not host else os.path.join(os.path.dirname(host), p))


def linked(d, st, host: str) -> list:
    return [e.handle for e in d.ents.values() if e.kind == "table" and isinstance(e.link, dict) and e.link.get("sheetset") and set_path(e.link, host) == st["path"]]


def fill(d, t, st) -> bool:
    from app.doc import tableops as O

    rows = rows_of(st, t.link)
    start = 1 if t.title else 0
    now = [[c.get("text", "") for c in row] for row in t.cells]
    head = st["name"] if t.title else None
    if now[start:] == rows and (head is None or now[0][0] == head):
        return False
    try:
        O.fill_from_rows(d, t, [[""] * len(r) for r in rows], start)
        if head is not None:
            O.set_cell(d, t, 0, 0, head, "text")
            t.cells[0][0]["span"] = [1, t.cols()]
        for r, row in enumerate(rows):
            for c, text in enumerate(row):
                O.set_cell(d, t, start + r, c, text, "text")
            if t.link.get("grouped") and r and len(row) > 1 and row[0] and not any(row[1:]) and row[0] in {g["name"] for g in st["groups"]}:
                t.cells[start + r][0]["span"] = [1, t.cols()]
        O.ensure_heights(d, t)
    except O.TableError as err:
        raise SheetSetError(str(err))
    return True


def place(ctx, st, point, columns=None, group="", grouped=False, widths=None) -> int:
    from app.cmd.commands.tables import make_table

    cols = columns_of(columns)
    link = {"sheetset": store.stored({"path": ctx.doc.path or st["path"]}, st["path"]) if ctx.doc.path else st["path"], "columns": cols, "group": str(group or ""), "grouped": bool(grouped)}
    t = make_table(ctx, len(cols), max(1, len(rows_of(st, link)) - 1), point)
    k = float(t.text_scale or 1.0)
    base = t.col_widths[0]
    t.col_widths = [float(w) for w in widths] if widths and len(widths) == len(cols) else [base * k * (0.6 if c in ("number", "index") else 2.2 if c == "title" else 1.2) for c in cols]
    t.link = link
    if not t.header:
        t.header = True
    fill(ctx.d, t, st)
    ctx.stamp(t)
    return ctx.d.add_entity(t, ctx.doc.current_space)


def update(doc, st) -> int:
    d = doc.drawing
    todo = []
    for h in linked(d, st, os.path.realpath(doc.path) if doc.path else ""):
        t = copy.deepcopy(d.ents[h])
        if not d.layer_locked(t.layer) and fill(d, t, st):
            todo.append((h, t))
    if not todo:
        return 0
    with doc.transaction("Sheet List"):
        for h, t in todo:
            d.replace(h, t)
    return len(todo)
