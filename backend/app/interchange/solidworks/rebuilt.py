"""Makes the planned steps with FormCAD's own part features and compares the result with the stored solid."""

import logging
import math
import struct

import numpy as np

from app.interchange.solidworks import history
from app.interchange.solidworks.history import Stop

CLOSE = 1e-4


def _seat(step) -> dict:
    """The step on one of the three planes when it lies along one, so that it can be edited like a part made here."""
    from app.param.sketch import PLANES

    f = step["frame"]
    for pl in PLANES.values():
        n = np.asarray(pl["normal"], float)
        if abs(abs(float(n @ f.n)) - 1.0) > 1e-12:
            continue
        x = np.asarray(pl["x"], float)
        y = np.cross(n, x)
        base = float(f.o @ n) + (0.0 if f.n @ n > 0 else -step.get("depth", 0.0))
        mirrored = float(f.n @ n) < 0
        to = lambda p: tuple(float(f.at(p) @ a) for a in (x, y))
        curves = []
        for c in step["curves"]:
            d = {**c, **{k: to(c[k]) for k in ("a", "b", "c") if k in c}}
            if mirrored and d["t"] == "arc":
                d["a"], d["b"] = d["b"], d["a"]
            curves.append(d)
        axis = next((curves[i] for i, c in enumerate(step["curves"]) if c is step.get("axis")), None)
        return {**step, "curves": curves, "axis": axis, "plane": {"origin": n * base, "x": x, "normal": n}}
    return {**step, "plane": {"origin": f.o, "x": f.x, "normal": f.n}}


def _curve(c, s):
    from app.doc.entities import Arc, Circle, Line

    p = lambda v: [v[0] / s, v[1] / s, 0.0]
    if c["t"] == "line":
        return Line(start=p(c["a"]), end=p(c["b"]))
    if c["t"] == "circle":
        return Circle(center=p(c["c"]), radius=c["r"] / s)
    a, b, m = c["a"], c["b"], c["c"]
    return Arc(center=p(m), radius=c["r"] / s, start_angle=math.atan2(a[1] - m[1], a[0] - m[0]), end_angle=math.atan2(b[1] - m[1], b[0] - m[0]))


def _sketch(doc, step, s) -> tuple:
    from app.param import sketch as K
    from app.part import tree

    d = doc.drawing
    name, n = step["sketch"], 2
    while K.S.get_sketch(d, name) is not None:
        name, n = "%s %d" % (step["sketch"], n), n + 1
    curves = list(step["curves"])
    if step.get("axis") is not None and step["axis"]["real"]:
        curves.append({**step["axis"], "real": False})
    handles, guides, axis = [], [], None
    for c in curves:
        e = _curve(c, s)
        d.add_entity(e, "model")
        handles.append(e.handle)
        if not c["real"]:
            guides.append(e.handle)
        same = step.get("axis") is not None and not c["real"] and c["t"] == "line" and c["a"] == step["axis"]["a"] and c["b"] == step["axis"]["b"]
        axis = e.handle if same else axis
    plane = step["plane"]
    free = {"origin": [float(v) / s for v in plane["origin"]], "x": [float(v) for v in plane["x"]], "normal": [float(v) for v in plane["normal"]]}
    made = tree.create_sketch(doc, name, entities=handles, free=free)
    if guides:
        K.set_construction(d, name, guides)
    return made["id"], axis


def _ends(doc, step) -> list:
    """The round edges of the part so far on which the chamfer's cones stand."""
    from app.part import store, tree
    from app.solid import work

    _fid, entry = tree.context_entry(doc, store.tree(doc.drawing)["order"][-1])
    if entry is None or entry.wid is None:
        raise Stop("a chamfer before any solid")
    sigs = work.kcall("feat_signatures", {"id": entry.wid, "edges": list(range(len(entry.edges)))}, work.SHORT)["edges"]
    out = []
    for at, z, r, _leg in step["edges"]:
        hit = [int(i) for i, g in sigs.items() if g.get("r") and abs(g["r"] - r) < history.NEAR and abs(abs(np.dot(g["n"], z)) - 1) < 1e-9
               and abs((np.asarray(g["c"]) - at) @ z) < history.NEAR and abs(np.linalg.norm(np.cross(np.asarray(g["c"]) - at, z)) - r) < history.NEAR]
        if not hit:
            raise Stop("the edges of a chamfer were not found")
        out += hit
    return [{"index": i} for i in sorted(set(out))]


def _make(doc, steps, s) -> None:
    from app.part import tree

    made = {}
    for step in steps:
        if step["do"] == "pattern":
            params = {"pattern": "linear", "op": "cut" if step["cut"] else "fuse", "directions": [{"vector": step["way"], "count": step["count"], "spacing": step["spacing"]}]}
            made = tree.add_feature(doc, "pattern", params, {"seed": {"id": made["id"]}}, step["label"])
        elif step["do"] == "chamfer":
            made = tree.add_feature(doc, "chamfer", {"distance": step["distance"] / s}, {"edges": _ends(doc, step)}, step["label"])
        else:
            step = _seat(step)
            sketch, axis = _sketch(doc, step, s)
            if step["do"] == "revolve":
                params = {"axis": "h%d" % axis, "angle1": 360.0}
            else:
                params = {"end1": "through"} if step["through"] else {"end1": "blind", "depth1": step["depth"] / s}
            made = tree.add_feature(doc, step["do"], params, {"sketch": sketch}, step["label"])
        state = made.get("state") or {}
        if state.get("status") not in (None, "ok"):
            raise Stop('"%s" could not be made: %s' % (step["label"], state.get("message") or state.get("error") or state.get("status")))


def _numbers(d) -> dict:
    from app.bodies import massprops

    rows = [massprops.body_row(d, b, None)[1] for b in massprops.pick_bodies(d, None)]
    if len(rows) != 1 or rows[0]["volume"] is None:
        raise Stop("the part has more than one body")
    body = massprops.pick_bodies(d, None)[0]
    return {"volume": float(rows[0]["volume"]), "area": float(rows[0]["area"]), "box": [float(v) for v in body.summary["bbox"]]}


def compare(new: dict, old: dict) -> str:
    size = max(math.dist(old["box"][:3], old["box"][3:]), 1e-9)
    for key in ("volume", "area"):
        if abs(new[key] - old[key]) > CLOSE * abs(old[key]):
            return "its %s would be %.6g in place of %.6g" % (key, new[key], old[key])
    if max(abs(a - b) for a, b in zip(new["box"], old["box"])) > CLOSE * size:
        return "its size would differ"
    return ""


def attempt(box, config, body, d, name, unit, report):
    """The drawing with a feature list in place of the finished solid, or None with the reason in the report."""
    from app.bodies import massprops
    from app.doc.document import Document
    from app.interchange.brep import bring
    from app.interchange.errors import InterchangeError
    from app.param import units
    from app.part.registry import PartError
    from app.solid.work import SolidError

    try:
        made = bring.blank(None, unit)
        s = units.mm_per_unit(made)
        steps, left = history.plan(box, config, body, s)
        old = _numbers(d)
        doc = Document(made, name, "", "part", made.metric)
        _make(doc, steps, s)
        why = compare(_numbers(made), old)
        if why:
            raise Stop("built from its list, " + why)
    except Stop as err:
        report.note("The feature list was not taken over: %s. The part came in as a finished solid." % err)
        return None
    except (PartError, SolidError, InterchangeError, ArithmeticError, AttributeError, LookupError, RuntimeError, TypeError, ValueError, struct.error) as err:
        logging.getLogger("formcad.interchange").info("a feature list was not taken over: %r", err)
        report.note("The feature list was not taken over: a feature could not be made again. The part came in as a finished solid.")
        return None
    for given, e in zip(massprops.pick_bodies(d, None), massprops.pick_bodies(made, None)):
        e.rgb, e.name = list(given.rgb), given.name
    report.note("The part came in with its feature list: %s. Volume, area and size agree with the solid in the file. The sketches came without their dimensions." % ", ".join(st["label"] for st in steps))
    if left:
        report.note("Left out, because nothing in this configuration uses them: %s." % ", ".join(left[:20]))
    return made
