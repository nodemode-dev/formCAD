import os
import re

from app.doc import layouts as L
from app.sheetset import fields, store
from app.sheetset.store import SheetSetError

NUMBER = re.compile(r"^(.*?)(\d+)(\D*)$")
DRAWINGS = (".fcad", ".dxf", ".dwg")


def allowed(full: str) -> None:
    from app.cmd import barred

    why = barred.path_refusal(full)
    if why:
        raise SheetSetError(why)


def open_docs() -> dict:
    from app.doc.service import service

    return {os.path.realpath(d.path): d for d in list(service.docs.values()) if d.path}


def drawing_of(full: str, held=None):
    if held is not None and full in held:
        return held[full]
    from app.output import plot
    from app.output.request import PlotError

    allowed(full)
    try:
        doc = plot.source_doc(None, full)
    except PlotError as err:
        raise SheetSetError(str(err))
    if held is not None:
        held[full] = doc
    return doc


def pick(st, ref) -> dict:
    key = str(ref or "").strip()
    for s in st["sheets"]:
        if s["id"] == key:
            return s
    hits = [s for s in st["sheets"] if s["number"].casefold() == key.casefold()] or [s for s in st["sheets"] if s["title"].casefold() == key.casefold()]
    if len(hits) != 1:
        raise SheetSetError('There is no sheet "%s".' % key if not hits else 'Several sheets are called "%s"; use the sheet id.' % key)
    return hits[0]


def pick_many(st, refs) -> list:
    if refs in (None, "", "*", ["*"]):
        return list(st["sheets"])
    out = []
    for r in refs if isinstance(refs, (list, tuple)) else [refs]:
        g = group_of(st, r)
        for s in [x for x in st["sheets"] if x["group"] == g["id"]] if g is not None else [pick(st, r)]:
            if s not in out:
                out.append(s)
    return out


def group_of(st, ref):
    key = str(ref or "").strip().casefold()
    return next((g for g in st["groups"] if g["id"].casefold() == key or g["name"].casefold() == key), None) if key else None


def ensure_group(st, name) -> str:
    name = str(name or "").strip()
    if not name:
        return ""
    g = group_of(st, name)
    if g is None:
        g = {"id": store.new_id("g"), "name": name[:200]}
        st["groups"].append(g)
    return g["id"]


def next_number(st, last="") -> str:
    m = NUMBER.match(last or next((s["number"] for s in reversed(st["sheets"]) if s["number"]), ""))
    used = {s["number"].casefold() for s in st["sheets"]}
    if m is None:
        head, n, width, tail = "", len(st["sheets"]) + 1, 2, ""
    else:
        head, n, width, tail = m.group(1), int(m.group(2)) + 1, len(m.group(2)), m.group(3)
    while True:
        got = "%s%0*d%s" % (head, width, n, tail)
        if got.casefold() not in used:
            return got
        n += 1


def add(st, file: str, layouts=None, group: str = "", numbers=None, titles=None, before=None) -> list:
    raw = os.path.expanduser(str(file or "").strip().strip('"'))
    full = os.path.realpath(raw if os.path.isabs(raw) else os.path.join(os.path.dirname(st["path"]), raw))
    if os.path.splitext(full)[1].lower() not in DRAWINGS:
        raise SheetSetError("A sheet comes from a formCAD, DXF or DWG drawing.")
    doc = drawing_of(full, open_docs())
    names = L.names(doc.drawing)
    want = [layouts] if isinstance(layouts, str) else list(layouts or [])
    chosen = []
    for w in want:
        hit = next((n for n in names if n.casefold() == str(w).strip().casefold()), None)
        if hit is None:
            raise SheetSetError('%s has no layout "%s".' % (os.path.basename(full), w))
        chosen.append(hit)
    have = {(store.file_of(st, s), s["layout"].casefold()) for s in st["sheets"]}
    fresh = [n for n in (chosen or names) if (full, n.casefold()) not in have]
    if not fresh:
        raise SheetSetError("%s has no layout that is not in the set yet." % os.path.basename(full) if names else "%s has no layouts." % os.path.basename(full))
    gid = ensure_group(st, group)
    made = []
    for i, n in enumerate(fresh):
        number = str(numbers[i]) if numbers and i < len(numbers) else next_number(st, made[-1]["number"] if made else "")
        title = str(titles[i]) if titles and i < len(titles) else (n if not re.fullmatch(r"(?i)layout\s*\d*|sheet\s*\d*", n) else os.path.splitext(os.path.basename(full))[0] + ("" if len(fresh) == 1 else " " + n))
        s = {"id": store.new_id("s"), "group": gid, "number": number, "title": title, "file": store.stored(st, full), "layout": n, "publish": True, "props": {}}
        st["sheets"].append(s)
        made.append(s)
    if before is not None:
        move(st, [s["id"] for s in made], before=before)
    return made


def edit(st, ref, changes: dict) -> dict:
    s = pick(st, ref)
    for key in ("number", "title", "layout"):
        if changes.get(key) is not None:
            s[key] = str(changes[key]).strip()
    if changes.get("file") is not None:
        full = os.path.realpath(os.path.expanduser(str(changes["file"])))
        s["file"] = store.stored(st, full)
    if changes.get("publish") is not None:
        s["publish"] = bool(changes["publish"])
    if changes.get("group") is not None:
        s["group"] = ensure_group(st, changes["group"])
    if isinstance(changes.get("props"), dict):
        put_props(s["props"], changes["props"])
    return s


def put_props(have: dict, changes: dict) -> dict:
    for k, v in changes.items():
        k = str(k).strip()
        if not k or any(c in k for c in "}{:%"):
            raise SheetSetError("A field name holds no brace, colon or percent sign.")
        old = next((x for x in have if x.casefold() == k.casefold()), None)
        if old is not None:
            del have[old]
        if v is not None:
            have[k] = str(v)
    return have


def renumber(st, refs=None, start=None, prefix=None, suffix=None, step=1, digits=None) -> list:
    sheets = pick_many(st, refs)
    if not sheets:
        raise SheetSetError("There are no sheets to number.")
    m = NUMBER.match(sheets[0]["number"])
    head = str(prefix) if prefix is not None else (m.group(1) if m else "")
    tail = str(suffix) if suffix is not None else (m.group(3) if m else "")
    first = str(start).strip() if start is not None else (m.group(2) if m else "1")
    f = NUMBER.match(first)
    if f is None:
        raise SheetSetError("The first number needs digits, such as 101.")
    if f.group(1) and prefix is None:
        head = f.group(1)
    if f.group(3) and suffix is None:
        tail = f.group(3)
    width = int(digits) if digits else len(f.group(2))
    try:
        step = int(step or 1)
    except (TypeError, ValueError):
        step = 0
    if step < 1:
        raise SheetSetError("The step is a whole number from 1.")
    new = ["%s%0*d%s" % (head, width, int(f.group(2)) + i * step, tail) for i in range(len(sheets))]
    taken = {s["number"].casefold(): s for s in st["sheets"] if s not in sheets}
    clash = next((n for n in new if n.casefold() in taken), None)
    if clash is not None:
        raise SheetSetError('The number %s is already used by "%s".' % (clash, taken[clash.casefold()]["title"]))
    for s, n in zip(sheets, new):
        s["number"] = n
    return sheets


def move(st, refs, before=None, after=None, group=None, index=None) -> list:
    sheets = pick_many(st, refs)
    ids = {s["id"] for s in sheets}
    rest = [s for s in st["sheets"] if s["id"] not in ids]
    anchor = pick(st, before if before is not None else after) if before is not None or after is not None else None
    if anchor is not None and anchor["id"] in ids:
        return sheets
    if anchor is not None:
        gid = anchor["group"]
        at = rest.index(anchor) + (0 if before is not None else 1)
    else:
        gid = ensure_group(st, group) if group is not None else sheets[0]["group"]
        mine = [i for i, s in enumerate(rest) if s["group"] == gid]
        k = len(mine) if index is None else max(0, min(int(index), len(mine)))
        at = mine[k] if k < len(mine) else (mine[-1] + 1 if mine else len(rest))
    for s in sheets:
        s["group"] = gid
    st["sheets"] = rest[:at] + sheets + rest[at:]
    st["sheets"] = store.arranged(st)
    return sheets


def remove(st, refs) -> int:
    ids = {s["id"] for s in pick_many(st, refs)}
    st["sheets"] = [s for s in st["sheets"] if s["id"] not in ids]
    return len(ids)


def edit_group(st, ref, name=None, index=None, delete=False, create=False) -> dict:
    if create:
        if group_of(st, name) is not None:
            raise SheetSetError('There is already a group "%s".' % name)
        gid = ensure_group(st, name)
        if not gid:
            raise SheetSetError("A group needs a name.")
        g = group_of(st, gid)
    else:
        g = group_of(st, ref)
    if g is None:
        raise SheetSetError('There is no group "%s".' % ref)
    if delete:
        st["groups"].remove(g)
        for s in st["sheets"]:
            if s["group"] == g["id"]:
                s["group"] = ""
        st["sheets"] = store.arranged(st)
        return g
    if name is not None and not create:
        other = group_of(st, name)
        if other is not None and other is not g:
            raise SheetSetError('There is already a group "%s".' % name)
        if not str(name).strip():
            raise SheetSetError("A group needs a name.")
        g["name"] = str(name).strip()[:200]
    if index is not None:
        st["groups"].remove(g)
        st["groups"].insert(max(0, min(int(index), len(st["groups"]))), g)
        st["sheets"] = store.arranged(st)
    return g


def refresh_open(st) -> dict:
    from app.sheetset import lists

    fields.forget()
    done = {"drawings": 0, "tables": 0}
    mine = {store.file_of(st, s) for s in st["sheets"]}
    for full, doc in open_docs().items():
        linked = lists.linked(doc.drawing, st, full)
        if full not in mine and not linked:
            continue
        with doc.lock:
            if linked and not doc.in_tx():
                done["tables"] += lists.update(doc, st)
            if full in mine:
                done["drawings"] += 1
                doc.bump("sheetset")
    return done


def change(path: str, fn):
    st, got = store.change(path, fn)
    return st, got, refresh_open(st)


def check(st, deep=True) -> list:
    out = []
    held = dict(open_docs())
    seen = {}

    def say(kind, text, sheet=None, file=""):
        out.append({"kind": kind, "sheet": sheet["id"] if sheet else "", "number": sheet["number"] if sheet else "", "file": file, "text": text})

    done = set()
    for s in st["sheets"]:
        name = "%s %s" % (s["number"], s["title"])
        key = s["number"].casefold()
        if not s["number"]:
            say("number", '"%s" has no number.' % s["title"], s)
        elif key in seen:
            say("number", 'The number %s is used by "%s" and "%s".' % (s["number"], seen[key]["title"], s["title"]), s)
        seen.setdefault(key, s)
        full = store.file_of(st, s)
        if not store.there(st, full):
            say("file", "%s: the drawing %s is missing." % (name.strip(), s["file"]), s, s["file"])
            continue
        if not deep:
            continue
        try:
            doc = drawing_of(full, held)
        except SheetSetError as err:
            say("file", "%s: %s" % (name.strip(), err), s, s["file"])
            continue
        if L.find(doc.drawing, s["layout"]) is None:
            say("layout", '%s: %s has no layout "%s".' % (name.strip(), s["file"], s["layout"]), s, s["file"])
        if full not in done:
            done.add(full)
            for ref in references(doc):
                if not ref["found"]:
                    say("reference", "%s needs %s %s, which is missing." % (s["file"], ref["what"], ref["path"]), s, ref["path"])
    return out


def references(doc) -> list:
    from app.cmd.commands.tables import resolve_link
    from app.doc import underlays as U
    from app.doc import xref

    d = doc.drawing
    out = []
    seen = set()

    def put(what, path, full):
        key = (what, full or path)
        if path and key not in seen:
            seen.add(key)
            out.append({"what": what, "path": path, "full": full if full and os.path.isfile(full) else "", "found": bool(full and os.path.isfile(full))})

    for rec in xref.tops(d):
        full, _status, _why = xref.resolve(rec["xref"].get("path", ""), doc.path)
        put("the outside drawing", rec["xref"].get("path", ""), full or "")
    folder = U.folder_of(doc)
    for e in d.ents.values():
        if e.kind == "underlay":
            put("the PDF" if e.source == "pdf" else "the picture", e.path, U.resolve(e.path, folder))
        elif e.kind == "table" and isinstance(e.link, dict) and e.link.get("path"):
            put("the data file", e.link["path"], resolve_link(e.link["path"], folder))
    return out


def view(st, check_files=True) -> dict:
    out = {k: st[k] for k in ("path", "id", "rev", "name", "description", "props", "groups")}
    docs = open_docs()
    out["sheets"] = []
    for i, s in enumerate(st["sheets"]):
        full = store.file_of(st, s)
        d = docs.get(full)
        out["sheets"].append({**s, "index": i + 1, "found": store.there(st, full) if check_files else True, "full": full, "doc": d.id if d is not None else ""})
    return out
