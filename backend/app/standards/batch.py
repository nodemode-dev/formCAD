import csv
import html
import io
import os
import zipfile

from app.core import outputs
from app.doc import container
from app.standards import check as K
from app.standards.check import StandardsError

MAX_FILES = 2000


def expand(files) -> list:
    out = []
    for f in [files] if isinstance(files, str) else list(files or []):
        full = os.path.realpath(os.path.expanduser(str(f)))
        if os.path.isdir(full):
            for root, dirs, names in os.walk(full):
                dirs[:] = sorted(n for n in dirs if not n.startswith("."))
                out += [os.path.join(root, n) for n in sorted(names) if os.path.splitext(n)[1].lower() in K.DRAWINGS and not n.startswith((".", "~"))]
        elif full.lower().endswith(".fcset"):
            from app.sheetset import store

            try:
                st = store.load(full)
            except store.SheetSetError as err:
                raise StandardsError(str(err))
            out += [store.file_of(st, s) for s in st["sheets"]]
        else:
            out.append(full)
    seen = []
    for f in dict.fromkeys(out):
        seen.append(f)
    if not seen:
        raise StandardsError("Name the drawings, folders or sheet sets to check.")
    if len(seen) > MAX_FILES:
        raise StandardsError("At most %d drawings are checked at once." % MAX_FILES)
    return seen


def run(std: dict, files, fix: bool = False, report: str = "") -> dict:
    from app.sheetset import ops
    from app.sheetset.store import SheetSetError

    rows = []
    for full in expand(files):
        row = {"file": full, "problems": [], "count": 0, "fixed": 0, "saved": False, "error": ""}
        rows.append(row)
        try:
            live = ops.open_docs().get(full)
            doc = ops.drawing_of(full, {} if live is None else {full: live})
            d = doc.drawing
            row["problems"] = K.check(d, std, d.header.get("STANDARDSIGNORE") or [])
            row["count"] = sum(1 for p in row["problems"] if not p["ignored"])
            if fix and row["count"]:
                if live is not None:
                    row["error"] = "The drawing is open here; fix it in its window."
                elif not full.lower().endswith(".fcad"):
                    row["error"] = "Only formCAD drawings are fixed in a batch; open this one, fix it and save it."
                else:
                    row["fixed"] = len(K.fix(d, std, [p["id"] for p in row["problems"] if not p["ignored"]])["fixed"])
                    with zipfile.ZipFile(full) as zf:
                        made = container.read_manifest(zf)
                    container.save(full, d, str(made.get("title") or doc.name), str(made.get("created") or ""), True, str(made.get("kind") or "drawing"))
                    row["saved"] = True
        except (SheetSetError, StandardsError, container.ContainerError, OSError) as err:
            row["error"] = str(err)
    out = {"standard": std["name"], "files": rows, "problems": sum(r["count"] for r in rows), "failed": sum(1 for r in rows if r["error"]), "fixed": sum(r["fixed"] for r in rows)}
    if report:
        out["report"] = write_report(out, report)
    return out


def write_report(res: dict, path: str) -> str:
    try:
        full = outputs.checked(str(path), (".html", ".csv", ".txt"), ".html")
    except outputs.OutputRefused as err:
        raise StandardsError(str(err))
    ext = os.path.splitext(full)[1].lower()
    if ext == ".csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Drawing", "Kind", "Name", "Problem", "Details", "Ignored"])
        for r in res["files"]:
            if r["error"]:
                w.writerow([r["file"], "", "", "error", r["error"], ""])
            for p in r["problems"]:
                w.writerow([r["file"], K.WORD[p["table"]], p["name"], p["problem"], p["text"], "yes" if p["ignored"] else ""])
        text = "\ufeff" + buf.getvalue()
    elif ext == ".txt":
        text = text_of(res)
    else:
        text = page(res)
    with open(full, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    return full


def text_of(res: dict) -> str:
    out = ["Standard: %s" % res["standard"]]
    for r in res["files"]:
        out.append("%s: %s" % (r["file"], r["error"] if r["error"] and not r["problems"] else "%d problem(s)%s" % (r["count"], ", %d fixed and saved" % r["fixed"] if r["saved"] else "")))
        out += ["  %s%s" % (p["text"], " (ignored)" if p["ignored"] else "") for p in r["problems"]]
        if r["error"] and r["problems"]:
            out.append("  " + r["error"])
    out.append("%d drawing(s), %d problem(s)." % (len(res["files"]), res["problems"]))
    return "\n".join(out) + "\n"


def page(res: dict) -> str:
    e = html.escape
    out = ["<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Standards check</title><style>body{font:14px/1.45 system-ui,sans-serif;margin:32px;max-width:960px}h1{font-size:20px}h2{font-size:15px;margin:24px 0 4px}td,th{text-align:left;padding:3px 12px 3px 0;vertical-align:top;border-bottom:1px solid #ddd}.ok{color:#267a3e}.bad{color:#a5341f}</style></head><body>",
           "<h1>Standards check: %s</h1><p>%d drawing(s), %d problem(s).</p>" % (e(res["standard"]), len(res["files"]), res["problems"])]
    for r in res["files"]:
        out.append("<h2>%s</h2>" % e(r["file"]))
        if r["error"]:
            out.append("<p class=\"bad\">%s</p>" % e(r["error"]))
        if r["saved"]:
            out.append("<p class=\"ok\">%d fixed and saved.</p>" % r["fixed"])
        if not r["problems"] and not r["error"]:
            out.append("<p class=\"ok\">Meets the standard.</p>")
        if r["problems"]:
            out.append("<table><tr><th>Kind</th><th>Name</th><th>Problem</th></tr>" + "".join("<tr><td>%s</td><td>%s</td><td>%s%s</td></tr>" % (K.WORD[p["table"]], e(p["name"]), e(p["text"]), " (ignored)" if p["ignored"] else "") for p in r["problems"]) + "</table>")
    return "".join(out) + "</body></html>"
