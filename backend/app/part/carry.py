import math

from app.doc.entities import Arc, Circle, Line, LwPolyline
from app.param import store as S
from app.param import units as U
from app.part import direct, regions, store, tree
from app.part.registry import PartError
from app.solid import work
from app.solid.work import SolidError


def active_sketch(doc, name="") -> dict:
    d = doc.drawing
    recs = store.records(d)
    if name:
        hit = next((r for r in recs.values() if r["type"] == "sketch" and (r["id"] == name or r["label"].casefold() == str(name).casefold())), None)
    else:
        space = str(doc.current_space or "")
        label = space[len("sketch:"):] if space.startswith("sketch:") else ""
        hit = next((r for r in recs.values() if r["type"] == "sketch" and r["params"].get("sketch") == label), None) if label else None
    if hit is None:
        raise PartError("Start or open a sketch first.")
    return hit


def lay(g, points, fr, mm):
    def flat(p):
        return regions.uv_of([v / mm for v in p], fr)

    n = fr["normal"]
    if g["kind"] == "line":
        a, b = flat(g["start"]), flat(g["end"])
        return Line(start=[*a, 0.0], end=[*b, 0.0]) if math.dist(a, b) > 1e-9 else None
    if g["kind"] == "circle" and abs(sum(a * b for a, b in zip(g["axis"], n))) > 1 - 1e-9:
        if math.dist(g["start"], g["end"]) < 1e-6:
            return Circle(center=[*flat(g["centre"]), 0.0], radius=g["radius"] / mm)
        got = regions.three_arc(flat(g["start"]), flat(g["mid"]), flat(g["end"]))
        if got is not None:
            c, r, a0, a1 = got
            return Arc(center=[*c, 0.0], radius=r, start_angle=a0, end_angle=a1)
    pts = []
    for p in points:
        q = flat(p)
        if not pts or math.dist(pts[-1], q) > 1e-9:
            pts.append(q)
    if len(pts) < 2:
        return None
    if len(pts) == 2 or all(abs((q[0] - pts[0][0]) * (pts[-1][1] - pts[0][1]) - (q[1] - pts[0][1]) * (pts[-1][0] - pts[0][0])) < 1e-9 for q in pts):
        return Line(start=[*pts[0], 0.0], end=[*pts[-1], 0.0]) if math.dist(pts[0], pts[-1]) > 1e-9 else None
    closed = math.dist(pts[0], pts[-1]) < 1e-9
    return LwPolyline(vertices=[{"p": p, "bulge": 0.0} for p in (pts[:-1] if closed else pts)], closed=closed)


def put(doc, rec, ents) -> dict:
    ents = [e for e in ents if e is not None and e.valid()]
    if not ents:
        raise PartError("Nothing of that lies in the sketch.")
    made = direct.add_entities(doc, rec["id"], ents)
    return {"sketch": rec["id"], "label": rec["label"], "handles": made}


def project(doc, edges, faces=(), name="") -> dict:
    d = doc.drawing
    rec = active_sketch(doc, name)
    fr = direct.frame_units(doc, rec["id"])
    mm = U.mm_per_unit(d)
    ents, seen = [], set()
    for ref in list(edges or []) + list(faces or []):
        body = d.get(int(ref["body"]))
        if body is None or body.kind != "solidbody":
            raise PartError("Choose edges or faces of a solid body.")
        wid = work.worker_id(d, body)
        if ref.get("edge") is not None:
            if int(ref["edge"]) not in body.edge_ids:
                raise PartError("That edge is not there any more.")
            want = [body.edge_ids.index(int(ref["edge"]))]
        else:
            if int(ref["face"]) not in body.face_ids:
                raise PartError("That face is not there any more.")
            f = body.face_ids.index(int(ref["face"]))
            want = [i for i, fs in enumerate(work.kcall("feat_topology", {"id": wid}, work.SHORT)["adjacency"]) if f in fs]
        lines = None
        for k in want:
            if (body.handle, k) in seen:
                continue
            seen.add((body.handle, k))
            g = work.kcall("geometry", {"id": wid, "edge": k}, work.SHORT)
            pts = [g["start"], g["end"]]
            if g["kind"] != "line":
                if lines is None:
                    lines = direct.edge_lines(wid, body.summary)
                pts = lines.get(k) or pts
            ents.append(lay(g, pts, fr, mm))
    return put(doc, rec, ents)


def intersect(doc, handles=None, name="") -> dict:
    d = doc.drawing
    rec = active_sketch(doc, name)
    fr = direct.frame_units(doc, rec["id"])
    mm = U.mm_per_unit(d)
    origin = [v * mm for v in fr["origin"]]
    n = fr["normal"]
    ents = []
    for body in d.ordered_entities():
        if body.kind != "solidbody" or not d.visible(body) or handles and body.handle not in handles or not (body.summary or {}).get("solids"):
            continue
        wid = work.worker_id(d, body)
        try:
            got = work.kcall("split", {"body": wid, "planes": [{"origin": origin, "normal": n}], "tools": [], "fuzzy": 1e-6}, work.LONG)
        except SolidError as err:
            if "does not pass" in str(err):
                continue
            raise PartError(str(err))
        for p in got["pieces"]:
            old = {v for row in (p.get("faces") or {}).values() for v in row.get("to") or []}
            sigs = work.kcall("feat_signatures", {"id": p["id"], "faces": "all"}, work.SHORT)["faces"]
            caps = [int(i) for i, s in sigs.items() if int(i) not in old and s.get("k") == 0 and sum(a * b for a, b in zip(s["n"], n)) > 1 - 1e-9]
            if caps:
                lines = None
                for k, fs in enumerate(work.kcall("feat_topology", {"id": p["id"]}, work.SHORT)["adjacency"]):
                    if not set(caps) & set(fs):
                        continue
                    g = work.kcall("geometry", {"id": p["id"], "edge": k}, work.SHORT)
                    pts = [g["start"], g["end"]]
                    if g["kind"] != "line":
                        if lines is None:
                            lines = direct.edge_lines(p["id"], p["summary"])
                        pts = lines.get(k) or pts
                    ents.append(lay(g, pts, fr, mm))
        work.kcall("shape_free", {"ids": [p["id"] for p in got["pieces"]]}, work.SHORT)
    return put(doc, rec, ents)


def construction(doc, handles, flag=None, name="") -> dict:
    from app.param import sketch as K

    d = doc.drawing
    rec = active_sketch(doc, name)
    label = rec["params"]["sketch"]
    sk = S.get_sketch(d, label)
    missing = [int(h) for h in handles if int(h) not in sk["entities"] and d.get(int(h)) is not None and d.get(int(h)).owner == tree.sketch_space(label)]
    if missing:
        K.add_entities(d, label, missing)
    now = set(S.get_sketch(d, label).get("construction") or [])
    on = [h for h in handles if (int(h) not in now if flag is None else bool(flag))]
    off = [h for h in handles if h not in on]
    if on:
        K.set_construction(d, label, on, True)
    if off:
        K.set_construction(d, label, off, False)
    tree.after_edit(doc, start=rec["id"])
    return {"sketch": rec["id"], "construction": len(on), "normal": len(off)}
