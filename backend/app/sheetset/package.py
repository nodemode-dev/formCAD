import json
import os
import posixpath
import time
import zipfile

from app.core import outputs
from app.sheetset import ops, store
from app.sheetset.store import SheetSetError

MAX_TOTAL = 4 * 1024 * 1024 * 1024


def gather(st) -> tuple:
    names, missing, clashes = {}, [], []
    held = dict(ops.open_docs())
    base = os.path.dirname(st["path"])
    sheets = {}
    for s in st["sheets"]:
        full = store.file_of(st, s)
        if store.there(st, full):
            sheets.setdefault(full, s)
        elif s["file"] not in [m["path"] for m in missing]:
            missing.append({"what": "drawing", "path": s["file"], "used_by": s["number"]})
    root = root_of(base, sheets)
    todo = []
    for full in sheets:
        rel = inside(full, root)
        name = rel or free(names, "drawings/" + os.path.basename(full))
        names[name] = full
        todo.append(name)
    while todo:
        name = todo.pop(0)
        full = names[name]
        if os.path.splitext(full)[1].lower() not in ops.DRAWINGS:
            continue
        try:
            doc = ops.drawing_of(full, held)
        except SheetSetError as err:
            missing.append({"what": "drawing", "path": full, "used_by": "", "why": str(err)})
            continue
        folder = posixpath.dirname(name)
        refs = [(r["path"], r["full"]) for r in ops.references(doc) if r["found"]] + [(os.path.basename(f), f) for f in shape_fonts(doc, full) + plot_styles(doc, full)]
        missing += [{"what": r["what"].replace("the ", "", 1), "path": r["path"], "used_by": os.path.basename(full)} for r in ops.references(doc) if not r["found"]]
        for path, ref in refs:
            ops.allowed(ref)
            want = posixpath.normpath(posixpath.join(folder, path.replace("\\", "/")))
            if os.path.isabs(path) or want.startswith("..") or ":" in want or os.path.realpath(os.path.join(os.path.dirname(full), path)) != ref:
                want = posixpath.join(folder, os.path.basename(ref))
            if names.get(want) == ref:
                continue
            if want in names:
                clashes.append("%s: two files called %s are needed beside it." % (name, os.path.basename(ref)))
                continue
            names[want] = ref
            todo.append(want)
    return names, missing, clashes, root


def inside(full, root) -> str:
    try:
        rel = os.path.relpath(full, root)
    except ValueError:
        return ""
    return "" if rel.startswith("..") or os.path.isabs(rel) else rel.replace(os.sep, "/")


def free(names, want) -> str:
    root, ext = os.path.splitext(want)
    n = 2
    while want in names:
        want = "%s (%d)%s" % (root, n, ext)
        n += 1
    return want


def root_of(base, sheets) -> str:
    try:
        common = os.path.commonpath([base] + [os.path.dirname(f) for f in sheets])
    except ValueError:
        return base
    return common if common != os.path.dirname(common) and len(os.path.relpath(base, common).split(os.sep)) <= 2 else base


def shape_fonts(doc, full) -> list:
    folder = os.path.dirname(full)
    out = []
    for rec in doc.drawing.tables["textstyles"].values():
        for name in (rec.get("font"), rec.get("big_font")):
            leaf = os.path.basename(str(name or "").replace("\\", "/"))
            if leaf.lower().endswith((".shx", ".ttf", ".otf")) and os.path.isfile(os.path.join(folder, leaf)):
                out.append(os.path.realpath(os.path.join(folder, leaf)))
    return out


def plot_styles(doc, full) -> list:
    """The .ctb and .stb files that the layouts name and that lie beside the drawing or in the folder of plot styles."""
    from app.doc import layouts
    from app.output import ctbfile, plotstyle

    kept = plotstyle.drawing_tables(doc.drawing)
    out = []
    for name in layouts.names(doc.drawing):
        table = str(layouts.page_setup(doc.drawing, name).get("style_table") or "")
        got = None if table.casefold() in kept else ctbfile.beside(full, table)
        if got is not None and os.path.realpath(got["file"]) not in out:
            out.append(os.path.realpath(got["file"]))
    return out


def system_fonts(doc, packed) -> list:
    """The fonts of the text styles that are not in the package: the other computer needs them itself."""
    have = {os.path.basename(n).casefold() for n in packed}
    used = {str(rec.get(k) or "").strip() for rec in doc.drawing.tables["textstyles"].values() for k in ("font", "big_font")}
    return sorted(n for n in used if n and os.path.basename(n.replace("\\", "/")).casefold() not in have and n.casefold() not in ("txt", "txt.shx", "formcad-stroke"))


def drawing(doc, path) -> dict:
    """Packs one drawing, as it is on the screen, with every file it needs into a zip."""
    if not doc.path:
        raise SheetSetError("Save the drawing first, so that the files beside it can be found.")
    try:
        full = outputs.checked(str(path), (".zip",), ".zip")
    except outputs.OutputRefused as err:
        raise SheetSetError(str(err))
    source = os.path.realpath(doc.path)
    st = {"path": os.path.join(os.path.dirname(source), "drawing"), "name": os.path.basename(source), "sheets": [{"file": source, "number": ""}]}
    with doc.lock:
        names, missing, clashes, _root = gather(st)
        fresh, unsaved = None, []
        if doc.dirty and source.lower().endswith(".fcad"):
            from app.doc import container

            fresh = container.encode(doc.drawing, doc.name, doc.created, doc.kind)
        elif doc.dirty:
            unsaved = [doc.name]
        fonts = system_fonts(doc, names)
    if not names:
        raise SheetSetError("The drawing was not found on the disk; save it first.")
    if sum(os.path.getsize(f) for f in names.values()) > MAX_TOTAL:
        raise SheetSetError("The files of the drawing are larger than 4 GB together.")
    sizes = {n: len(fresh) if fresh is not None and f == source else os.path.getsize(f) for n, f in names.items()}
    report = {"set": st["name"], "made": time.strftime("%Y-%m-%d %H:%M"), "sheets": 0, "files": [{"name": n, "size": sizes[n]} for n in sorted(names)], "missing": missing, "unsaved": unsaved, "clashes": clashes, "fonts": fonts}

    def fill(zf):
        for n, f in sorted(names.items()):
            if fresh is not None and f == source:
                zf.writestr(n, fresh)
            else:
                zf.write(f, n)
        zf.writestr("contents.txt", listing(report))

    write(full, fill)
    return {"path": full, "size": os.path.getsize(full), "files": len(names), "names": sorted(names), "missing": missing, "unsaved": unsaved, "clashes": clashes, "fonts": fonts}


def write(full, fill) -> None:
    tmp = full + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            fill(zf)
        os.replace(tmp, full)
    except OSError as err:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise SheetSetError("The package could not be written: %s" % err)


def run(st, path) -> dict:
    try:
        full = outputs.checked(str(path), (".zip",), ".zip")
    except outputs.OutputRefused as err:
        raise SheetSetError(str(err))
    unsaved = [d.name for f, d in ops.open_docs().items() if d.dirty and any(store.file_of(st, s) == f for s in st["sheets"])]
    names, missing, clashes, root = gather(st)
    if not names:
        raise SheetSetError("None of the drawings of the set was found.")
    if sum(os.path.getsize(f) for f in names.values()) > MAX_TOTAL:
        raise SheetSetError("The files of the set are larger than 4 GB together.")
    mine = inside(st["path"], root) or os.path.basename(st["path"])
    at = {full: name for name, full in reversed(list(names.items()))}
    clone = {k: v for k, v in st.items() if k != "path"}
    home = posixpath.dirname(mine)
    clone["sheets"] = []
    for s in st["sheets"]:
        f = at.get(store.file_of(st, s))
        clone["sheets"].append({**s, "file": posixpath.relpath(f, home or ".") if f else s["file"]})
    report = {"set": st["name"], "made": time.strftime("%Y-%m-%d %H:%M"), "sheets": len(st["sheets"]), "files": [{"name": n, "size": os.path.getsize(f)} for n, f in sorted(names.items())], "missing": missing, "unsaved": unsaved, "clashes": clashes}

    def fill(zf):
        zf.writestr(mine, json.dumps(clone, ensure_ascii=False, indent=1))
        for n, f in sorted(names.items()):
            zf.write(f, n)
        zf.writestr("contents.txt", listing(report))

    write(full, fill)
    return {"path": full, "size": os.path.getsize(full), "files": len(names) + 1, "names": [mine] + sorted(names), "missing": missing, "unsaved": unsaved, "clashes": clashes}


def listing(r) -> str:
    out = ["%s, packed %s%s" % (r["set"], r["made"], ", %d sheets" % r["sheets"] if r["sheets"] else ""), ""]
    out += ["%10d  %s" % (f["size"], f["name"]) for f in r["files"]]
    if r["missing"]:
        out += ["", "Missing files:"] + ["%s %s%s" % (m["what"], m["path"], " (used by %s)" % m["used_by"] if m["used_by"] else "") for m in r["missing"]]
    if r["clashes"]:
        out += ["", "Files left out because of their names:"] + r["clashes"]
    if r.get("fonts"):
        out += ["", "Fonts that the other computer needs itself:"] + r["fonts"]
    if r["unsaved"]:
        out += ["", "Open drawings with changes that were not saved, so not in this package:"] + r["unsaved"]
    return "\n".join(out) + "\n"
