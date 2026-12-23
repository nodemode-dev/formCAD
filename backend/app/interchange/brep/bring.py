import os
import re
import tempfile

import numpy as np

from app.interchange import stepio
from app.interchange.brep import shapetext, stepout
from app.interchange.brep.model import BrepError, Node
from app.interchange.errors import InterchangeError, Report
from app.solid import work


def split(node, M=None, trail=(), out=None):
    """The tree without its heavy bodies, and those with their place and path."""
    out = [] if out is None else out
    here = np.eye(4) if M is None else M
    if node.matrix is not None:
        step = np.eye(4)
        step[:3] = node.matrix
        here = here @ step
    light = []
    for b in node.bodies:
        if shapetext.heavy(b):
            out.append((b, here, trail + ((node.name,) if len(node.bodies) > 1 or node.children else ())))
        else:
            light.append(b)
    kids = [split(c, here, trail + (node.name,), out)[0] for c in node.children]
    kept = Node(node.name, light, [k for k in kids if k is not None], node.matrix, node.key if len(light) == len(node.bodies) else None)
    return (kept if light or kept.children else None), out


def blank(target, unit):
    from app.doc.model import Drawing

    d = Drawing(True if target is None else target.metric)
    if target is not None:
        d.header["INSUNITS"] = target.header.get("INSUNITS", 4)
    else:
        d.header["INSUNITS"] = stepio.INSUNITS.get(unit, 4)
        d.metric = unit not in ("in", "ft")
    return d


def drawing(root, path, fmt, report, target=None, options=None, unit="mm", tol=1e-5):
    """Hands a product tree to the kernel and returns the drawing with its solids. The report keeps what the reader of the file
    already said; the notes about the passing STEP file are left out."""
    stem = os.path.splitext(os.path.basename(path))[0]
    root.name = root.name or stem
    with tempfile.TemporaryDirectory(prefix="fcbrep_") as tmp:
        light, heavy = split(root)
        done = []
        for i, (body, M, trail) in enumerate(heavy):
            at = os.path.join(tmp, "b%d.brep" % i)
            if shapetext.write(at, body):
                done.append((at, body, M, trail))
            else:
                light = None
        if len(done) < len(heavy):
            light, done = root, []
        d = None
        if light is not None:
            d = through_step(light, stem, tmp, report, target, options, unit, tol)
        if d is None:
            if not done:
                raise InterchangeError("The file holds no solids or surfaces that can be read.", "empty")
            d = blank(target, unit)
        for at, body, M, trail in done:
            add(d, at, body, M, trail, stem, fmt)
        if done:
            report.count("bodies", len(done))
            if light is None:
                report.note("%d 3D bod%s read; units: document %s." % (len(done), "y" if len(done) == 1 else "ies", unit))
    row = dict(report.extra.get("interchange") or {})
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


def through_step(root, stem, tmp, report, target, options, unit, tol):
    mid = os.path.join(tmp, (re.sub(r"[^\w .-]", "_", stem)[:80] or "model") + ".step")
    try:
        n = stepout.write(mid, root, tol, unit)
    except (BrepError, ValueError, ArithmeticError, np.linalg.LinAlgError) as err:
        raise InterchangeError("The solids in the file could not be rebuilt: %s" % err, "damaged")
    if not n:
        return None
    inner = Report()
    d = stepio.read_into(mid, ".step", inner, target, {**(options or {}), "pmi": False})
    for note in inner.notes:
        if not note.startswith(("File schema", "Assembly structure read")):
            report.note(note)
    for w in inner.warnings:
        report.warn(w)
    for k, v in inner.dropped.items():
        report.drop(k, v)
    for k, v in inner.counts.items():
        report.count(k, v)
    report.extra["interchange"] = dict(inner.extra.get("interchange") or {})
    return d


def add(d, at, body, M, trail, stem, fmt):
    try:
        got = work.kcall("shape_load", {"path": at}, work.LONG * 3)
        if not np.allclose(M, np.eye(4), atol=1e-12):
            got = work.kcall("transform", {"id": got["id"], "matrix": [float(x) for x in M[:3].ravel()]}, work.LONG)
        e = work.new_body(d, got["id"], got["summary"], body.name or stem, {"op": "import", "file": stem, "format": fmt, "path": [t for t in trail if t], "def": ""}, body.rgb)
    except work.SolidError as err:
        raise InterchangeError(str(err), "kernel")
    e.layer = "0"
    d.add_entity(e, "model")
