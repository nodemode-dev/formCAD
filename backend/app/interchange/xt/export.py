import os
import tempfile

from app.assembly import flat
from app.interchange import losses
from app.interchange.brep import stepin
from app.interchange.brep.model import BrepError
from app.interchange.errors import InterchangeError
from app.interchange.xt import write
from app.render import looks
from app.solid import work


def placed(doc, d, report, chosen):
    """Every body to write as (worker id, name, colour), in place."""
    from app.assembly import store as astore
    from app.interchange import stepio

    if doc is not None and astore.is_assembly(d):
        bodies, nodes, aparts = stepio.collect_assembly(doc, report)
        for n in nodes:
            if "body" not in n:
                continue
            b = bodies[n["body"]]
            wid = aparts.shapes(b["lp"], b["pb"]) if "lp" in b else work.worker_id(d, b["entity"])
            if n.get("matrix"):
                wid = work.kcall("transform", {"id": wid, "matrix": n["matrix"]}, work.LONG)["id"]
            yield wid, n["name"], b["rgb"]
        return
    bodies, _nodes, skipped = stepio.collect_flat(d, chosen)
    if skipped:
        report.warn("%d mesh bod%s left out: Parasolid files hold solids and surfaces." % (len(skipped), "y was" if len(skipped) == 1 else "ies were"))
    for b in bodies.values():
        yield work.worker_id(d, b["entity"]), b["name"], b["rgb"]


def write_file(drawing, path, report, options=None, doc=None):
    d = doc.drawing if doc is not None else drawing
    rows, left = [], []
    try:
        with tempfile.TemporaryDirectory(prefix="fcxt_") as tmp:
            for i, (wid, name, rgb) in enumerate(placed(doc, d, report, (options or {}).get("bodies"))):
                at = os.path.join(tmp, "b%d.step" % i)
                work.kcall("xde_write", {"path": at, "schema": "ap214", "unit": "mm", "nodes": [{"name": "body", "parent": -1, "body": "b", "matrix": None}], "bodies": {"b": {"id": wid, "name": "body", "rgb": None, "layers": []}}, "pmi": []}, work.LONG)
                body = stepin.read(at)
                try:
                    write.text([(body, name, rgb)])
                    rows.append((body, name, rgb))
                except BrepError as err:
                    left.append(name)
                    report.drop("body %s" % name)
                    report.warn('"%s" could not be written: %s' % (name, err))
    except work.SolidError as err:
        raise InterchangeError(str(err), "kernel")
    except BrepError as err:
        raise InterchangeError("The solids could not be written: %s" % err, "damaged")
    if not rows:
        raise InterchangeError("There are no solid bodies to write." if not left else "None of the bodies could be written as Parasolid.", "empty")
    out, worst = write.text(rows)
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write(out)
    report.note("%d bod%s written as Parasolid text, schema 13006, in metres." % (len(rows), "y" if len(rows) == 1 else "ies"))
    if worst > write.EXACT:
        report.warn("Some edges lie up to %.2g mm off their faces, more than the 0.00001 mm the format expects. Check and heal the body in the program that opens it." % (worst * 1000.0))
    worn = [b.ent or (inst.part.full_body(b)[1].ent if inst.part.source == "light" else None) for _n, inst, b in flat.shown(doc)[0]] + [e for e in d.entities("model") if e.kind == "solidbody"]
    report.lost(looks.loss([e for e in worn if e is not None], "Parasolid as written here"))
    losses.tell(report, d, doc, "x_t", (options or {}).get("bodies"))
    report.count("bodies", len(rows))
