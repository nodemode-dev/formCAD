"""What the part looks like from an open sketch: its edges as curves in the coordinates of the sketch."""
import math

import numpy as np

from app.part import carry, direct, preview, rebuild, regions, store, tree
from app.param import units as U
from app.solid import work

FLAT = 1e-6


def later(d, rec) -> bool:
    order = store.tree(d)["order"]
    recs = store.records(d)
    after = order[order.index(rec["id"]) + 1:] if rec["id"] in order else []
    return any(f in recs and recs[f]["type"] != "sketch" and not recs[f].get("suppressed") for f in after)


def view(doc, name="") -> dict:
    d = doc.drawing
    rec = carry.active_sketch(doc, name)
    held = later(d, rec) and store.tree(d).get("rollback") != rec["id"]
    if not held:
        return {"held": False, **look(doc, rec)}
    rebuild.ensure_built(doc)
    real, shadow = preview.isolated_cache(doc)
    doc.part_cache = shadow
    doc.begin("SKETCHVIEW")
    try:
        tree.set_rollback(doc, rec["id"])
        return {"held": True, **look(doc, rec)}
    finally:
        doc.rollback()
        doc.part_cache = real
        preview.free_new(real, shadow)


def look(doc, rec) -> dict:
    d = doc.drawing
    fr = direct.frame_units(doc, rec["id"])
    m = direct.home_matrix(doc, rec)
    mm = U.mm_per_unit(d)
    fr = {"origin": direct.move_point(m, fr["origin"]), "x": direct.turn_vector(m, fr["x"]), "normal": direct.turn_vector(m, fr["normal"])}
    n = fr["normal"]
    rows = {}
    for body in d.ordered_entities():
        if body.kind == "solidbody" and d.visible(body) and body.edge_ids:
            for curve, spots in edges_of(work.worker_id(d, body), body, fr, mm):
                key = tuple(sorted((k, repr(np.round(np.asarray(v, dtype=float), 7).tolist())) if k != "t" else (k, v) for k, v in curve.items()))
                rows.setdefault(key, (curve, []))[1].extend(spots)
    curves = [{**c, "at": spots, "on": any(abs(p[2]) <= FLAT * max(1.0, abs(p[0]), abs(p[1])) for p in spots)} for c, spots in rows.values()]
    y = np.cross(n, fr["x"])
    return {"id": rec["id"], "sketch": rec["params"].get("sketch"), "face": bool((rec.get("refs") or {}).get("face")), "origin": fr["origin"], "x": fr["x"], "y": [float(v) for v in y], "normal": n,
            "curves": curves, "outline": outline(doc, rec, fr, mm)}


def outline(doc, rec, fr, mm) -> list:
    face = (rec.get("refs") or {}).get("face")
    if not face or not face.get("key"):
        return []
    try:
        got = direct.outline_of(doc, store.lane_of(rec), face["key"], direct.frame_units(doc, rec["id"]), mm)
    except (direct.PartError, direct.SolidError):
        return []
    out = []
    for row in got:
        if row[0] == "circle":
            out.append({"t": "circle", "c": row[1], "r": row[2]})
        elif row[0] == "arc" and (arc := regions.three_arc(row[1], row[2], row[3])) is not None:
            out.append({"t": "arc", "c": list(arc[0]), "r": arc[1], "a0": arc[2], "a1": arc[3]})
        elif row[0] == "poly" and len(row[1]) > 1:
            out.append({"t": "line" if len(row[1]) == 2 else "poly", "p": [list(p) for p in row[1]]})
    return out


def edges_of(wid, body, fr, mm):
    n = fr["normal"]

    def seen(p):
        q = [v / mm for v in p]
        return [*regions.uv_of(q, fr), sum((q[i] - fr["origin"][i]) * n[i] for i in range(3))]

    sigs = work.kcall("feat_signatures", {"id": wid, "edges": "all"}, work.LONG)["edges"]
    lines = None
    for key, s in sigs.items():
        k = int(key)
        if s.get("n") and s.get("r") is None:
            a, b = ([s["c"][i] + side * s["n"][i] * s["l"] / 2.0 for i in range(3)] for side in (-1.0, 1.0))
            p, q = seen(a), seen(b)
            if math.dist(p[:2], q[:2]) > 1e-9:
                yield {"t": "line", "p": [p[:2], q[:2]]}, [[p[i] + (q[i] - p[i]) * f for i in range(3)] for f in (0.5, 0.2, 0.8)]
            continue
        g = work.kcall("geometry", {"id": wid, "edge": k}, work.SHORT) if s.get("r") is not None else {"kind": "other"}
        flat = g["kind"] == "circle" and abs(sum(a * b for a, b in zip(g["axis"], n))) > 1 - 1e-9
        if not flat and lines is None:
            lines = direct.edge_lines(wid, body.summary)
        pts = [] if flat else lines.get(k) or []
        e = carry.lay({**g, "kind": "circle" if flat else "other"}, pts, fr, mm)
        if e is None:
            continue
        spots = [seen(p) for p in ([g["mid"], g["start"]] if flat else [pts[len(pts) // 2], pts[len(pts) // 4], pts[3 * len(pts) // 4]])]
        if e.kind == "circle":
            yield {"t": "circle", "c": list(e.center[:2]), "r": e.radius}, spots
        elif e.kind == "arc":
            yield {"t": "arc", "c": list(e.center[:2]), "r": e.radius, "a0": e.start_angle, "a1": e.end_angle}, spots
        elif e.kind == "line":
            yield {"t": "line", "p": [list(e.start[:2]), list(e.end[:2])]}, spots
        else:
            ring = [list(v["p"][:2]) for v in e.vertices]
            yield {"t": "poly", "p": ring + ring[:1] if e.closed else ring}, spots
