"""The outline of a flat face or a drawn area, moved in or out by a distance."""
import math

import numpy as np

from app.doc import curveops, curves2d
from app.doc import planar as P
from app.doc.entities import Circle, LwPolyline
from app.param import units as U
from app.part import direct, regions, store, tree
from app.part import features_core as FC
from app.part.registry import PartError


def loop_at(doc, body=None, face=None, sketch=None, at=None) -> tuple:
    if sketch:
        rec = tree.need(doc, sketch)
        fr, rows, _ents = direct.rows_of(doc, rec)
        m = direct.home_matrix(doc, rec)
    elif body is not None and face is not None:
        tg = direct.target_frame(doc, {"body": int(body), "face": int(face)})
        _i, _e, sig = direct.signature(doc, tg["lane"], tg["key"])
        s = U.mm_per_unit(doc.drawing)
        fr = {"origin": [v / s for v in FC.project([0.0, 0.0, 0.0], sig["c"], sig["n"])], "x": list(FC.planes.on_face(sig["c"], sig["n"])["x"]), "normal": list(sig["n"])}
        rows, m = regions.find([], direct.outline_of(doc, tg["lane"], tg["key"], fr, s)), tg["m"]
    else:
        raise PartError("Choose a flat face or a drawn area.")
    got = regions.pick(rows, regions.uv_of(direct.move_point(np.linalg.inv(m), at), fr)) if at else max(rows, key=lambda r: r["area"], default=None)
    if got is None:
        raise PartError("There is no closed area there.")
    return fr, m, regions.loop_entity(got["loop"])


def moved(ent, distance):
    d = float(distance)
    if not math.isfinite(d) or abs(d) < 1e-9:
        raise PartError("Give a distance.")
    if ent.kind == "circle":
        if ent.radius + d <= 1e-9:
            raise PartError("The outline is too small for that offset.")
        return Circle(center=list(ent.center), radius=ent.radius + d)
    turn = 1.0 if P.loop_area(ent.vertices) > 0 else -1.0
    got = curveops.offset_path(curveops.path_of(ent), -d * turn)
    out = curveops.build_entity(ent, got[0], True) if got else None
    if out is None or not one_loop(out):
        raise PartError("The outline is too small for that offset.")
    return out


def laid(ent, fr, to):
    def at(p):
        return regions.uv_of(regions.world_of(p, fr), to)

    if ent.kind == "circle":
        return Circle(center=[*at(ent.center), 0.0], radius=ent.radius)
    return LwPolyline(vertices=[{"p": at(v["p"]), "bulge": float(v.get("bulge") or 0.0)} for v in ent.vertices], closed=True)


def one_loop(ent) -> bool:
    try:
        g = P.Graph(list(curves2d.prims_of(ent)), prune=True)
    except P.TooComplex:
        return False
    return sum(1 for c in g.components() for _seq, area in g.faces_of(c) if area > g.tol * g.tol) == 1


def preview(doc, distance, **where) -> dict:
    fr, m, ent = loop_at(doc, **where)
    return {"points": [direct.move_point(m, regions.world_of(p, fr)) for p in regions.polyline(moved(ent, distance) if distance else ent)]}


def offset(doc, distance, **where) -> dict:
    fr, m, ent = loop_at(doc, **where)
    out = moved(ent, distance)
    fid = where.get("sketch")
    if not fid:
        tg = direct.target_frame(doc, {"body": int(where["body"]), "face": int(where["face"])})
        rec = direct.matching(doc, tg)
        fid = rec["id"] if rec is not None else direct.make_sketch(doc, tg)["id"]
        to = direct.frame_units(doc, fid)
        out = laid(out, fr, to)
    made = direct.add_entities(doc, fid, [out])
    rows = direct.rows_of(doc, store.get(doc.drawing, fid))[1]
    ring = [r for r in rows if set(r["sources"]) == set(made)]
    spot = direct.move_point(m, regions.world_of(ring[0]["point"], fr)) if ring else None
    return {"id": fid, "handles": made, "at": spot, "message": "Offset drawn in %s." % fid}
