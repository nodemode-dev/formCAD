import os

from app.output import pdfwrite, plot
from app.output import request as R
from app.sheetset import fields, lists, ops, store
from app.sheetset.store import SheetSetError

FACES = ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "Segoe UI")
OPTIONS = ("lineweights", "transparency", "layers", "include_off", "hyperlinks", "min_width", "text_mode", "style_table", "display_styles", "compress")


def label(s) -> str:
    return (("%s %s" % (s["number"], s["title"])).strip()) or s["layout"]


def index_pages(st, sheets, first, width, height) -> list:
    from app.doc.document import Document
    from app.doc.entities import Line, Text
    from app.doc.model import Drawing
    from app.doc.tables import new_textstyle
    from app.output import build
    from app.text import fonts

    d = Drawing(True)
    face = next((f for f in FACES if fonts.registry.find(f) is not None), "txt")
    d.table_set("textstyles", new_textstyle("Index", font=face))
    long_side = max(width, height)
    size = 3.0 if long_side <= 450 else 3.8 if long_side <= 900 else 4.8
    margin = max(15.0, 0.03 * long_side)
    pitch = size * 2.1
    cols = max(1, int((width - 2 * margin) // (size * 48)))
    col = (width - 2 * margin) / cols
    top = height - margin - size * 5.0
    per = max(4, int((top - margin) // pitch))
    rows = []
    last = None
    for n, s in enumerate(sheets):
        g = fields.group_name(st, s)
        if g != last:
            last = g
            if g:
                if rows:
                    rows.append(None)
                rows.append(("group", g, None))
        rows.append(("sheet", s, n))
    pages = []
    cells = []
    for r in rows:
        room = per * cols
        if r is None and (not cells or len(cells) % per == 0):
            continue
        if r is not None and r[0] == "group" and len(cells) % per == per - 1:
            cells.append(None)
        if len(cells) >= room:
            pages.append(cells)
            cells = []
            if r is None:
                continue
        cells.append(r)
    if cells:
        pages.append(cells)
    out = []
    shown = max((len(s["number"]) for s in sheets), default=4)
    gap = max(size * 5.0, min(col * 0.35, shown * size * 0.95 + size))
    for k, page in enumerate(pages):
        d.spaces["model"] = []
        d.ents.clear()

        def put(text, x, y, h, right=False, wide=None):
            t = Text(position=[x, y, 0.0], align_point=[x, y, 0.0] if right else None, height=h, text=str(text).replace("%%", "%").replace("%{", "% {"), style="Index", halign=2 if right else 0)
            if wide is not None:
                got = measured(face, t.text, h)
                if got > wide:
                    t.width_factor = max(0.5, wide / got)
                    if got * 0.5 > wide:
                        t.text = t.text[: max(1, int(len(t.text) * wide / (got * 0.5)) - 3)] + "..."
            d.add_entity(t)

        put(st["name"], margin, height - margin - size * 2.0, size * 2.0, wide=width - 2 * margin)
        sub = "%d sheets" % len(sheets) + (", page %d of %d" % (k + 1, len(pages)) if len(pages) > 1 else "")
        put(sub, margin, height - margin - size * 3.8, size)
        d.add_entity(Line(start=[margin, top + pitch * 0.35, 0.0], end=[width - margin, top + pitch * 0.35, 0.0]))
        links = []
        for i, r in enumerate(page):
            if r is None:
                continue
            x = margin + (i // per) * col
            y = top - (i % per + 1) * pitch + size * 0.4
            if r[0] == "group":
                put(r[1], x, y, size * 1.15, wide=col - size)
                continue
            s, n = r[1], r[2]
            put(s["number"], x + size, y, size, wide=gap - size)
            put(s["title"], x + size + gap, y, size, wide=col - gap - size * 6)
            put(str(first + n), x + col - size * 2, y, size, right=True)
            links.append(([x, y - size * 0.5, x + col - size, y - size * 0.5 + pitch], "#sheet=%d" % n))
        doc = Document(d, "Index", "", "drawing", True)
        req = R.clean({"layout": "Model", "area": "window", "window": [0, 0, width, height], "width": width, "height": height, "landscape": width > height, "scale": "1:1", "margins": [0, 0, 0, 0], "center": False, "text_mode": "text"})
        sheet = plot.make_sheets(doc, [req], "pdf")[0][0]
        sheet.name = "Index" if len(pages) == 1 else "Index %d" % (k + 1)
        for rect, url in links:
            sheet.link(rect, url)
        sheet.layers = {}
        out.append(sheet)
    return out


def measured(face, text, h) -> float:
    from app.text import fonts, single

    return single.layout(fonts.FontSet(fonts.resolve(face)), text, h, 1.0, 0.0, False, False, 0, 0, (0.0, 0.0), None, 0.0, False).width


def row_links(doc, sheet, name, st, sheets, M) -> None:
    from app.doc.kinds.table import TableObject

    where = {s["id"]: n for n, s in enumerate(sheets)}
    for h in doc.drawing.spaces.get("layout:" + name, []):
        t = doc.drawing.ents.get(h)
        if not isinstance(t, TableObject) or not isinstance(t.link, dict) or not t.link.get("sheetset") or abs(t.rotation) > 1e-9 or (t.breaks or {}).get("enabled"):
            continue
        rows = lists.rows_of(st, t.link)
        cols = lists.columns_of(t.link.get("columns"))
        key = "number" if "number" in cols else "title" if "title" in cols else ""
        if not key:
            continue
        s, tx, ty = M
        y = t.position[1] - sum(t.row_heights[: 1 if t.title else 0])
        for r, row in enumerate(rows):
            tall = t.row_heights[(1 if t.title else 0) + r] if (1 if t.title else 0) + r < t.rows() else 0.0
            hit = next((q for q in st["sheets"] if r and q[key] and q[key] == row[cols.index(key)]), None)
            if hit is not None and hit["id"] in where:
                sheet.link([t.position[0] * s + tx, (y - tall) * s + ty, (t.position[0] + t.width()) * s + tx, y * s + ty], "#sheet=%d" % where[hit["id"]])
            y -= tall


def run(st, path, refs=None, index=True, options=None) -> dict:
    sheets = [s for s in ops.pick_many(st, refs) if refs not in (None, "", "*") or s["publish"]]
    if not sheets:
        raise SheetSetError("There are no sheets to publish.")
    if len(sheets) > R.MAX_SHEETS - 8:
        raise SheetSetError("One PDF holds at most %d sheets of a set." % (R.MAX_SHEETS - 8))
    try:
        full = plot._target(path, ".pdf")
    except R.PlotError as err:
        raise SheetSetError(str(err))
    extra = {k: v for k, v in (options or {}).items() if k in OPTIONS}
    held = dict(ops.open_docs())
    pages, notes, kept = [], [], []
    with fields.using(st):
        for s in sheets:
            src = store.file_of(st, s)
            if not store.there(st, src):
                notes.append("%s was left out: %s is missing." % (label(s), s["file"]))
                continue
            was_open = src in held
            doc = ops.drawing_of(src, held)
            with doc.lock:
                if not was_open and lists.linked(doc.drawing, st, src):
                    lists.update(doc, st)
                try:
                    req = R.clean({**extra, "layout": s["layout"]})
                    got = plot.make_sheets(doc, [req], "pdf")[0][0]
                except R.PlotError as err:
                    notes.append("%s was left out: %s" % (label(s), err))
                    continue
            kept.append(s)
            pages.append((got, doc))
        if not pages:
            raise SheetSetError("No sheet could be published. " + " ".join(notes[:3]))
        for (got, doc), s in zip(pages, kept):
            got.name = label(s)
            from app.doc import layouts as L

            name = L.find(doc.drawing, s["layout"])["name"]
            spec = R.resolve_sheet(doc.drawing, R.clean({**extra, "layout": name}), name, R.device_for({}, "pdf"))
            wl, hl = L.sheet_units(doc.drawing, spec["ps"])
            if spec["area"] == "layout":
                row_links(doc, got, name, st, kept, R.placement(spec, [0.0, 0.0, wl, hl]))
        front = []
        if index:
            w, h = pages[0][0].width, pages[0][0].height
            front = index_pages(st, kept, 2, w, h)
            if len(front) > 1:
                front = index_pages(st, kept, len(front) + 1, w, h)
    n0 = len(front)
    tree = [("Index", 0, 0)] if front else []
    last = None
    for i, s in enumerate(kept):
        g = fields.group_name(st, s)
        if g and g != last:
            tree.append((g, 0, n0 + i))
        last = g
        tree.append((label(s), 1 if g else 0, n0 + i))
    for sheet in front + [p for p, _d in pages]:
        sheet.links = [(r, "#page=%d" % (n0 + int(u[7:]))) if u.startswith("#sheet=") else (r, u) for r, u in sheet.links]
    data = pdfwrite.render(front + [p for p, _d in pages], title=st["name"], compress=extra.get("compress", True), layers=extra.get("layers", True), min_width=extra.get("min_width", R.MIN_WIDTH_DEFAULT), links=extra.get("hyperlinks", True), outline=tree, labels=["i" * (k + 1) for k in range(n0)] + [s["number"] or str(i + 1) for i, s in enumerate(kept)])
    tmp = full + ".part"
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, full)
    except OSError as err:
        raise SheetSetError("The PDF could not be written: %s" % err)
    return {"path": full, "size": len(data), "pages": n0 + len(pages), "sheets": len(pages), "index_pages": n0, "drawings": len({id(d) for _p, d in pages}), "notes": notes}
