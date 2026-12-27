import os
import re
import tempfile

import numpy as np

from app.interchange import stepio
from app.interchange.brep import check, shapetext, stepout
from app.interchange.brep.model import BrepError, Node
from app.interchange.errors import InterchangeError, Report
from app.solid import work

AGAIN = 20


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
        d = found = None
        if light is not None:
            d, found = best(light, stem, tmp, report, target, options, unit, tol)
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
    solids = [e for e in d.entities("model") if e.kind == "solidbody"]
    for e in solids:
        e.source = {**e.source, "format": fmt, "file": stem}
    if done or found is None:
        found = check.compare(d, (check.bodies_of(light) if light is not None else []) + [r[1] for r in done], solids, kept_numbers(options))
    check.said(d, found, report)
    return d


def kept_numbers(options) -> bool:
    return str((options or {}).get("unit_choice") or "").lower() == "keep"


def best(root, stem, tmp, report, target, options, unit, tol):
    """The drawing the kernel makes of a tree, and how it compares with the file. A tree that comes back wrong is tried again
    with more room between its edges and faces, and the better result is kept."""
    bodies = check.bodies_of(root)
    kept = None
    for n, room in enumerate((tol, tol, 1e-3, 1e-2) if len(bodies) <= AGAIN else (tol,)):
        if n == 1:
            turned = [f for b in bodies for f in b.extra.get("turned") or ()]
            for f in {id(f): f for f in turned}.values():
                f.same = not f.same
            if not turned:
                continue
        said = Report()
        try:
            d = through_step(root, stem, tmp, said, target, options, unit, room)
        except InterchangeError:
            if kept is None:
                raise
            continue
        if d is None:
            break
        res = check.compare(d, bodies, [e for e in d.entities("model") if e.kind == "solidbody"], kept_numbers(options))
        if kept is None or len(res["bad"]) < len(kept[1]["bad"]):
            kept = (d, res, said)
        if not any(r["why"] in ("damaged", "volume") for r in res["bad"]):
            break
    if kept is None:
        return None, None
    d, res, said = kept
    for text in said.notes:
        report.note(text)
    for text in said.warnings:
        report.warn(text)
    for k, v in said.dropped.items():
        report.drop(k, v)
    for k, v in said.counts.items():
        report.count(k, v)
    report.extra.update(said.extra)
    return d, res


def through_step(root, stem, tmp, report, target, options, unit, tol):
    mid = os.path.join(tmp, (re.sub(r"[^\w .-]", "_", stem)[:80] or "model") + ".step")
    try:
        n = stepout.write(mid, root, tol, unit)
    except (BrepError, ValueError, ArithmeticError, np.linalg.LinAlgError) as err:
        raise InterchangeError("The solids in the file could not be rebuilt: %s" % err, "damaged")
    if not n:
        return None
    inner = Report()
    d = stepio.read_into(mid, ".step", inner, target, {**(options or {}), "pmi": False, "check": False})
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
