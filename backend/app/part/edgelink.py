"""Sketch lines taken from the edges of the part that follow those edges when the part changes."""

import copy

from app.param import adapt, ops
from app.param import store as S
from app.param import units as U
from app.part import names, store
from app.part.registry import PartError
from app.solid import work

SLOT = "links"
FIELDS = {"line": ("start", "end"), "circle": ("center", "radius"), "arc": ("center", "radius", "start_angle", "end_angle"), "lwpolyline": ("vertices", "closed")}


def shape_of(wid, k, summary, fr, mm):
    from app.part import carry, direct

    g = work.kcall("geometry", {"id": wid, "edge": k}, work.SHORT)
    pts = [g["start"], g["end"]]
    if g["kind"] != "line":
        pts = direct.edge_lines(wid, summary).get(k) or pts
    return carry.lay(g, pts, fr, mm)


def convert(doc, edges, faces=(), name="") -> dict:
    from app.part import carry, direct, tree

    d = doc.drawing
    rec = carry.active_sketch(doc, name)
    fr = direct.frame_units(doc, rec["id"])
    mm = U.mm_per_unit(d)
    order = store.tree(d)["order"]
    at = order.index(rec["id"])
    before = order[at - 1] if at else None
    want = []
    for ref in list(edges or []) + list(faces or []):
        body = d.get(int(ref["body"]))
        if body is None or body.kind != "solidbody":
            raise PartError("Choose edges or faces of a solid body.")
        wid = work.worker_id(d, body)
        if ref.get("edge") is not None:
            if int(ref["edge"]) not in body.edge_ids:
                raise PartError("That edge is not there any more.")
            picked = [body.edge_ids.index(int(ref["edge"]))]
        else:
            if int(ref["face"]) not in body.face_ids:
                raise PartError("That face is not there any more.")
            f = body.face_ids.index(int(ref["face"]))
            picked = [i for i, fs in enumerate(work.kcall("feat_topology", {"id": wid}, work.SHORT)["adjacency"]) if f in fs]
        want += [(body, wid, k) for k in picked if (body, wid, k) not in want]
    shapes, links = [], []
    for body, wid, k in want:
        ent = shape_of(wid, k, body.summary, fr, mm)
        if ent is None or not ent.valid():
            continue
        try:
            links.append(tree.make_ref(doc, "edge", {"pid": int(body.edge_ids[k])}, before) if before else None)
        except PartError:
            links.append(None)
        shapes.append(ent)
    if not shapes:
        raise PartError("Nothing of that lies in the sketch.")
    made = direct.add_entities(doc, rec["id"], shapes)
    kept = [{**ref, "into": h} for h, ref in zip(made, links) if ref is not None]
    if kept:
        for row in kept:
            pin(d, rec["params"]["sketch"], row["into"])
        now = copy.deepcopy(store.get(d, rec["id"]))
        refs = now.setdefault("refs", {})
        refs[SLOT] = list(refs.get(SLOT) or []) + kept
        store.put(d, now)
        tree.after_edit(doc, start=rec["id"])
    return {"sketch": rec["id"], "label": rec["label"], "handles": made, "linked": [r["into"] for r in kept]}


def pin(d, sketch, h) -> None:
    ent = d.get(h)
    parts = ["v%d" % i for i in range(len(ent.vertices))] if ent.kind == "lwpolyline" else ["whole"]
    for part in parts:
        S.put_con(d, {"id": S.next_id(d), "kind": "fix", "refs": [[h, part]], "sketch": sketch, "label": "", "expr": "", "value": None, "driving": True, "ctx": {}, "auto": True, "link": True})
    ops.mark(d)
    settle(d, [h], {})


def settle(d, handles, old) -> bool:
    """Hold the linked shapes where their edges are and let the rest of the sketch follow."""
    mine = set(handles)
    for r in S.constraints(d):
        if r.get("link") and mine & set(adapt.handles_of(r)):
            S.put_con(d, {**r, "ctx": {}})
    net = adapt.load(d, seeds=list(handles))
    for h, was in old.items():
        net.hold_changed(h, was, 1e8)
    rep = net.sk.solve(analyse=False)
    if not rep.ok:
        return False
    for cid, c in net.sk.cons.items():
        r = S.get_con(d, cid) if cid < S.IMPLICIT_BASE else None
        if r is not None and r.get("link") and not r.get("ctx"):
            S.put_con(d, {**r, "ctx": copy.deepcopy(c.ctx)})
    net.write_back()
    ops.touch(d, net.bind.keys())
    ops.refresh_driven(d, net)
    return True


def index_of(step, ref):
    k = step.key_index("edges").get(ref.get("key") or "")
    if k is not None:
        return step.sibling("edges", ref, k, []) if ref.get("sig") else k
    return names.match_signature(ref.get("sig") or {}, step.signatures("edges"), step.diag(), set()) if ref.get("sig") else None


def follow(step, frame) -> None:
    refs = step.refs(SLOT)
    d = step.d
    if not refs or d.recorder is None:
        return
    fr = {"origin": [v / step.mm for v in frame["origin"]], "x": list(frame["xdir"]), "normal": list(frame["normal"])}
    old, gone = {}, 0
    for ref in refs:
        h = int(ref.get("into") or 0)
        ent = d.get(h)
        if ent is None:
            continue
        k = index_of(step, ref) if step.base is not None else None
        now = shape_of(step.base, k, step.prev.summary, fr, step.mm) if k is not None else None
        if now is None or now.kind != ent.kind:
            gone += 1
            continue
        a, b = adapt.params_of(ent), adapt.params_of(now)
        if len(a) == len(b) and all(len(p) == len(q) and all(abs(x - y) <= 1e-9 * max(1.0, abs(x)) for x, y in zip(p, q)) for p, q in zip(a, b)):
            continue
        old[h] = copy.deepcopy(ent)
        ent = d.modify(h)
        for field in FIELDS[ent.kind]:
            setattr(ent, field, copy.deepcopy(getattr(now, field)))
    if gone:
        step.warn("%d linked edge(s) are no longer there; their sketch lines stay where they were." % gone)
    if old and not settle(d, list(old), old):
        step.warn("The linked edges moved, but the relations and sizes of the sketch do not allow it to follow them.")
