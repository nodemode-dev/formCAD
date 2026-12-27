"""The kernel's own shape text (.brep) as a file to open and to save. It holds shapes only: no unit, no names, no colours."""

import os
import re
import shutil
import tempfile

from app.interchange.brep import bring, check
from app.interchange.errors import InterchangeError
from app.solid import work

EXT = (".brep", ".brp")
MAX_BYTES = 512 * 1024 * 1024
ROOT = re.compile(r"\n([+-])(\d+) (\d+)\s*$")
GROUP = re.compile(r"(?:^|\n)Co\s*\n\s*[01]{7}\s*\n([^*]*)\*\s*$")


def parts(text) -> list:
    """The text once for each member of the group at the top, so that every solid becomes a body of its own."""
    top = ROOT.search(text)
    if top is None:
        raise InterchangeError("The shape file is damaged or cut short.", "damaged")
    if top.group(3) != "0" or top.group(2) != "1":
        return [text]
    group = GROUP.search(text[:top.start()])
    kids = re.findall(r"([+-])(\d+) (\d+)", group.group(1)) if group else []
    if not 1 < len(kids) <= 2000 or top.group(1) != "+":
        return [text]
    return [text[:top.start()] + "\n%s%s %s \n" % k for k in kids]


def drawing(path, report, target=None, options=None):
    if os.path.getsize(path) > MAX_BYTES:
        raise InterchangeError("The file is larger than the 512 MB limit.", "toolarge")
    with open(path, "rb") as fh:
        raw = fh.read()
    if b"CASCADE Topology V" not in raw[:400]:
        raise InterchangeError("The file is not a shape text of the 3D kernel. A binary shape file is not read; save it as text, or as STEP.", "unsupported")
    stem = os.path.splitext(os.path.basename(path))[0]
    texts = parts(raw.decode("latin-1").rstrip() + "\n")
    d = bring.blank(target, "mm")
    ents = []
    with tempfile.TemporaryDirectory(prefix="fcshape_") as tmp:
        for i, text in enumerate(texts):
            at = os.path.join(tmp, "s%d.brep" % i)
            with open(at, "wb") as fh:
                fh.write(text.encode("latin-1"))
            try:
                got = work.kcall("shape_load", {"path": at}, work.LONG)
            except work.SolidError as err:
                raise InterchangeError("The shapes in the file could not be read: %s" % err, "damaged")
            if not (got["summary"] or {}).get("faces"):
                report.drop("shape without faces")
                continue
            e = work.new_body(d, got["id"], got["summary"], stem if len(texts) == 1 else "%s %d" % (stem, i + 1), {"op": "import", "file": stem, "format": "brep", "path": [], "def": ""}, None)
            d.add_entity(e, "model")
            ents.append(e)
    if not ents:
        raise InterchangeError("The file holds no solids or surfaces.", "empty")
    report.count("bodies", len(ents))
    report.note("%d 3D bod%s read. The format carries no unit, no names and no colours; millimetres are assumed." % (len(ents), "y" if len(ents) == 1 else "ies"))
    check.said(d, check.compare(d, None, ents), report)
    report.extra["interchange"] = {"kind": "brep", "schema": "", "unit": "mm", "document_unit": "", "mismatch": False, "choice": "", "bodies": len(ents), "layers": [], "assemblies": 0}
    return d


def write_file(drawing_, path, report, options=None, doc=None):
    from app.interchange.xt.export import placed

    d = doc.drawing if doc is not None else drawing_
    try:
        rows = list(placed(doc, d, report, (options or {}).get("bodies")))
        if not rows:
            raise InterchangeError("There are no solid bodies to write.", "empty")
        if len(rows) > 1:
            raise InterchangeError("A shape file holds one body, and there are %d. Pick one body first, or choose STEP for all of them." % len(rows), "toomany")
        with tempfile.TemporaryDirectory(prefix="fcshape_") as tmp:
            at = os.path.join(tmp, "one.brep")
            work.kcall("shape_save", {"id": rows[0][0], "path": at}, work.LONG)
            shutil.copyfile(at, path)
    except work.SolidError as err:
        raise InterchangeError(str(err), "kernel")
    report.count("bodies", 1)
    report.warn("A shape file keeps the shape only: the name, the colour, the layer and the unit are not in it. One unit is 1 mm.")
