import os
import re
import tempfile

import numpy as np

from app.interchange import stepio
from app.interchange.brep import stepout
from app.interchange.brep.model import BrepError
from app.interchange.errors import InterchangeError, Report


def drawing(root, path, fmt, report, target=None, options=None, unit="mm", tol=1e-5):
    """Hands a product tree to the kernel as STEP text and returns the drawing with its solids. The report keeps what the
    reader of the file already said; the notes about the passing STEP file are left out."""
    stem = os.path.splitext(os.path.basename(path))[0]
    root.name = root.name or stem
    with tempfile.TemporaryDirectory(prefix="fcbrep_") as tmp:
        mid = os.path.join(tmp, (re.sub(r"[^\w .-]", "_", stem)[:80] or "model") + ".step")
        try:
            n = stepout.write(mid, root, tol, unit)
        except (BrepError, ValueError, ArithmeticError, np.linalg.LinAlgError) as err:
            raise InterchangeError("The solids in the file could not be rebuilt: %s" % err, "damaged")
        if not n:
            raise InterchangeError("The file holds no solids or surfaces that can be read.", "empty")
        inner = Report()
        d = stepio.read_into(mid, ".step", inner, target, {**(options or {}), "pmi": False})
    for note in inner.notes:
        if not note.startswith("File schema"):
            report.note(note)
    for w in inner.warnings:
        report.warn(w)
    for k, v in inner.dropped.items():
        report.drop(k, v)
    for k, v in inner.counts.items():
        report.count(k, v)
    row = dict(inner.extra.get("interchange") or {})
    row.update(kind=fmt, schema="")
    report.extra["interchange"] = row
    broken = []
    for e in d.entities("model"):
        if e.kind == "solidbody":
            e.source = {**e.source, "format": fmt, "file": stem}
            s = e.summary or {}
            if not s.get("valid") or (s.get("solids") and not s.get("closed")):
                broken.append(e.name)
    if broken:
        report.warn("%d bod%s did not pass the kernel's check: %s." % (len(broken), "y" if len(broken) == 1 else "ies", ", ".join(broken[:8])))
    return d
