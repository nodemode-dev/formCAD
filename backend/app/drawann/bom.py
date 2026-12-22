import os

from app.drawann import settings

COLUMN_KEYS = settings.BOM_COLUMNS


class BomError(Exception):
    pass


def norm(raw: dict, n: int) -> dict:
    g = lambda *ks: next((str(raw[k]) for k in ks if raw.get(k) not in (None, "")), "")
    try:
        qty = int(float(raw.get("qty", raw.get("quantity", 1))))
    except (TypeError, ValueError):
        qty = 1
    return {"item": g("item", "number", "find") or str(n), "part_number": g("part_number", "pn"), "description": g("description", "label", "name"), "material": g("material"), "qty": qty, "key": g("key", "cid")}


def from_rows(rows) -> list:
    if not isinstance(rows, list) or not rows:
        raise BomError("Give at least one BOM row.")
    return [norm(r, i + 1) for i, r in enumerate(rows) if isinstance(r, dict)]


def leaf(inst) -> bool:
    lp = inst.part
    return lp is not None and not getattr(lp, "is_assembly", False)


def from_instances(instances) -> list:
    groups = {}
    order = []
    for inst in instances:
        if inst.suppressed or not leaf(inst):
            continue
        rec = inst.record
        ref = rec.get("ref") or {}
        ident = (ref.get("abs") or ref.get("path") or "embedded:" + str(rec.get("id")), rec.get("config", ""))
        if ident not in groups:
            lp = inst.part
            props = dict(getattr(lp, "props", {}) or {})
            stem = os.path.splitext(os.path.basename(ref.get("path") or ""))[0]
            groups[ident] = {"item": "", "part_number": props.get("part_number") or stem or str(rec.get("label", "")), "description": props.get("description") or str(rec.get("label", "")), "material": props.get("material") or lp.material_of(rec.get("config", "")), "qty": 0, "key": inst.key, "keys": []}
            order.append(ident)
        groups[ident]["qty"] += 1
        groups[ident]["keys"].append(inst.key)
    out = []
    for i, ident in enumerate(order):
        g = groups[ident]
        g["item"] = str(i + 1)
        out.append(g)
    return out


def collect(doc) -> list:
    from app.assembly import bom as asm_bom
    from app.assembly.store import AssemblyError

    try:
        info = asm_bom.build(doc, "flat")
    except AssemblyError as err:
        raise BomError(str(err))
    rows = []
    for r in info["rows"]:
        rows.append({"item": str(r.get("find", "")), "part_number": r.get("part_number", ""), "description": r.get("description") or r.get("name", ""), "material": r.get("material", ""), "revision": r.get("revision", ""), "config": r.get("config", ""), "props": dict(r.get("props") or {}), "qty": int(r.get("ext_qty", r.get("qty", 1))), "key": str((r.get("keys") or [r.get("cid", "")])[0]), "keys": [str(k) for k in (r.get("keys") or [])]})
    return rows


def value(row, column) -> str:
    if column.startswith(settings.OWN):
        return str((row.get("props") or {}).get(column[len(settings.OWN):], ""))
    return str(row.get(column, ""))


def cells(rows, columns) -> list:
    return [[value(r, c) for c in columns] for r in rows]


def widths(rows, columns, th) -> list:
    out = []
    for c in columns:
        longest = max([len(settings.column_title(c))] + [len(value(r, c)) for r in rows])
        out.append(max(8.0, 0.85 * th * longest + 3.0 * th * 0.6))
    return out


def fill(d, t, rows, columns, title) -> None:
    from app.doc import tableops as O

    st = settings.get(d)
    th = st["bom_text_height"]
    body = cells(rows, columns)
    t.col_widths = widths(rows, columns, th)
    t.text_height = th
    need = len(body) + int(t.title) + int(t.header)
    while len(t.cells) < need:
        t.cells.append([O.new_cell_blank() if hasattr(O, "new_cell_blank") else dict(t.cells[0][0], text="", formula="", span=[1, 1]) for _ in columns])
        t.row_heights.append(st["bom_row_height"])
        t.row_styles.append("")
    del t.cells[need:], t.row_heights[need:], t.row_styles[need:]
    r0 = 0
    if t.title:
        O.set_cell(d, t, 0, 0, title)
        r0 = 1
    if t.header:
        for c, name in enumerate(columns):
            O.set_cell(d, t, r0, c, settings.column_title(name), "text")
        r0 += 1
    for r, row in enumerate(body):
        for c, v in enumerate(row):
            O.set_cell(d, t, r0 + r, c, v, "text")
    for r in range(len(t.row_heights)):
        t.row_heights[r] = max(t.row_heights[r], st["bom_row_height"])
    O.ensure_heights(d, t)


def shown(t) -> list:
    return [[c.get("text", "") for c in row] for row in t.cells[int(t.title) + int(t.header):]]


def of_model(source) -> bool:
    return isinstance(source, dict) and not source.get("rows") and not source.get("path") and bool(source.get("self") or source.get("view"))


def follow(doc) -> None:
    """Parts lists and balloons of this assembly take over what changed in it."""
    from app.assembly import store
    from app.drawann import viewops, viewsrc

    d = doc.drawing
    if not store.is_assembly(d):
        return
    tables = [e for e in d.ents.values() if e.kind == "table" and of_model(((e.extra or {}).get("bom") or {}).get("source"))]
    marks = [e for e in d.ents.values() if e.kind == "balloon" and e.part_key]
    if not tables and not marks:
        return
    rows = collect(doc)
    for t in tables:
        meta = t.extra["bom"]
        if not d.layer_locked(t.layer) and shown(t) != cells(rows, meta["columns"]) and rows:
            fill(d, d.modify(t.handle), rows, meta["columns"], meta["title"])
    owner = {k: r for r in rows for k in r["keys"]}
    seen = {}
    for b in marks:
        if d.layer_locked(b.layer):
            continue
        row = owner.get(b.part_key) or owner.get(str((b.tip_link or {}).get("e") or "").partition("@")[2])
        if row is None:
            continue
        if b.part_key not in owner:
            d.modify(b.handle).part_key = row["key"]
        if b.text != row["item"] and b.text == b.item:
            m = d.modify(b.handle)
            m.text = m.item = row["item"]
        view = d.ents.get((b.tip_link or {}).get("h") or (b.extra or {}).get("view"))
        if view is None or not viewsrc.is_view(view):
            continue
        if view.handle not in seen:
            seen[view.handle] = {ed["id"]: ed for ed in viewsrc.edges(d, view)}
        ed = seen[view.handle].get((b.tip_link or {}).get("e"))
        if ed is not None and ed.get("component", "") in row["keys"]:
            continue
        got = viewops.anchor_for(d, view, row["keys"], (b.position[0], b.position[1]), near=True)
        if got is not None:
            m = d.modify(b.handle)
            m.tip, m.tip_link = [got[1][0], got[1][1], 0.0], got[2]
