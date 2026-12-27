import math

import numpy as np

from app.part import direct, features_reshape, lanes, reshape, store, tree
from app.part.registry import PartError
from app.solid import work

KINDS = ("long", "short")


def geometry(doc, lane):
    e = direct.tip_of(doc, lane)
    got = work.kcall("feat_signatures", {"id": e.wid, "faces": "all", "edges": "all"}, work.SHORT)
    return e, got["faces"], got["edges"]


def on_edge(edges, wanted, p, near):
    """The edge a point lies on and where on it, from 0 to 1."""
    for i in wanted:
        s = edges[str(i)]
        if s.get("k") != 0 or not s.get("n"):
            continue
        a, b = features_reshape.ends_of(s)
        k = sum((p[j] - a[j]) * s["n"][j] for j in range(3))
        if -near <= k <= s["l"] + near and math.dist([a[j] + s["n"][j] * k for j in range(3)], p) <= near:
            return i, max(0.0, min(1.0, k / s["l"]))
    return None


def fold(doc, lane, line=None, face=None, middle=None) -> tuple:
    """The two edges a new line on a face runs between, the places on them, the face and its normal."""
    e, faces, edges = geometry(doc, lane)
    around = {f: [k for k, two in enumerate(e.adjacency or []) if f in two] for f in range(len(e.faces))}
    flat = [f for f in around if (faces.get(str(f)) or {}).get("k") == 0] if face is None else [face]
    if middle:
        if middle not in KINDS:
            raise PartError("The ridge runs along the long or the short side.")
        if face is None:
            raise PartError("Choose the flat face to raise.")
        rows = around[face]
        if len(rows) != 4 or any(edges[str(k)].get("k") != 0 for k in rows):
            raise PartError("A ridge needs a face with four straight sides. Draw a line across the face and move that.")
        pair = [rows[0], next((k for k in rows[1:] if not shared(edges[str(rows[0])], edges[str(k)])), None)]
        if pair[1] is None:
            raise PartError("A ridge needs a face with four straight sides. Draw a line across the face and move that.")
        other = [k for k in rows if k not in pair]
        size = [sum(edges[str(k)]["l"] for k in two) for two in (pair, other)]
        ends = pair if (size[0] <= size[1]) == (middle == "long") else other
        return ends, [0.5, 0.5], face, faces[str(face)]["n"]
    near = reshape.SPOT * max([1.0] + [s["l"] for s in edges.values()]) * 10
    for f in flat:
        got = [on_edge(edges, around[f], p, near) for p in line]
        if None not in got and got[0][0] != got[1][0]:
            return [g[0] for g in got], [g[1] for g in got], f, faces[str(f)]["n"]
    raise PartError("The line must run across a flat face from edge to edge.")


def shared(a, b) -> bool:
    return any(math.dist(p, q) < 1e-5 for p in features_reshape.ends_of(a) for q in features_reshape.ends_of(b))


def body_of(doc, sketch) -> int:
    rec = tree.need(doc, sketch)
    if not (rec.get("refs") or {}).get("face"):
        raise PartError("The line is not on a face of a body.")
    return direct.handle_of(doc, "", store.lane_of(rec))


def again(doc, lane, keys, corners, m):
    """The last step of this body when it moved the same edge or corner, and the way it went."""
    rec = direct.last_in(doc, lane)
    if rec is None or rec["type"] != "reshape" or rec.get("suppressed") or direct.plain(rec["params"].get("distance")) is None:
        return None
    refs = rec.get("refs") or {}
    way = direct.unit(rec["params"].get("direction") or [0, 0, 1])
    was = [v * float(rec["params"]["distance"]) for v in way]
    if keys and not corners:
        if refs.get("ends") and len(keys) == 1 and keys[0].partition("#")[0] == "%s:moved" % rec["id"]:
            return rec, was
        if not refs.get("ends") and not refs.get("corners") and sorted(r["key"] for r in refs.get("edges") or []) == sorted(keys):
            return rec, was
    if corners and not keys and not refs.get("ends") and not refs.get("edges") and len(refs.get("corners") or []) == len(corners):
        s = work.mm(doc.drawing)
        now = [[v / s + w for v, w in zip(r["sig"]["p"], was)] for r in refs["corners"]]
        if all(min(math.dist(p, q) for q in now) < 1e-6 * max(1.0, max(map(abs, p))) for p in corners):
            return rec, was
    return None


def move(doc, body=None, edges=(), corners=(), line=None, face=None, middle=None, vector=None, distance=None, sketch=None, handle=None) -> dict:
    if body is None and sketch:
        body = body_of(doc, sketch)
    if body is None:
        raise PartError("Choose the body.")
    if not (edges or corners or line or middle):
        raise PartError("Choose the edge, the corner or the line to move.")
    _path, _ids, lane, m = direct.spot(doc, body)
    back = np.linalg.inv(m)
    keys = direct.keys_of(doc, body, edges)
    local = [direct.move_point(back, p) for p in corners]
    refs, params, normal = {}, {}, None
    if line or middle:
        i = direct.tip_of(doc, lane).faces.index(direct.keys_of(doc, body, [face])[0]) if face is not None else None
        s = work.mm(doc.drawing)
        ends, at, f, normal = fold(doc, lane, [[v * s for v in direct.move_point(back, p)] for p in line] if line else None, i, middle)
        refs, params = {"ends": [{"index": k} for k in ends], "face": {"index": f}}, {"at": at}
    if vector is not None:
        way = direct.turn_vector(back, vector)
    elif distance is not None and normal is not None:
        way = [v * float(distance) for v in normal]
    else:
        raise PartError("Give the way it moves as three numbers.")
    size = math.sqrt(sum(v * v for v in way))
    if not math.isfinite(size) or size < direct.SAME:
        raise PartError("Give a distance.")
    old = None if line or middle else again(doc, lane, keys, local, m)
    if old is not None:
        rec, was = old
        total = [a + b for a, b in zip(was, way)]
        size = math.sqrt(sum(v * v for v in total))
        if size < direct.SAME:
            tree.delete_feature(doc, rec["id"])
            return {"id": rec["id"], "label": rec["label"], "deleted": True, "state": {"status": "ok", "message": ""}, "handle": body}
        return {**direct.whole(tree.edit_feature(doc, rec["id"], None, sized(total, rec["params"].get("direction")))), "handle": body}
    if edges:
        refs["edges"] = [{"pid": int(p)} for p in edges]
    if corners:
        refs["corners"] = [{"p": p} for p in local]
    out = direct.whole(tree.add_feature(doc, "reshape", {**params, **sized(way)}, refs, None, lanes.tail(doc.drawing), False, lane))
    if sketch and handle and doc.drawing.get(int(handle)) is not None:
        direct.rub_out(doc, sketch, [int(handle)])
    return {**out, "handle": body}


def sized(way, before=None) -> dict:
    """Length and direction; the direction keeps its sign, so the number says which way it went."""
    size = math.sqrt(sum(v * v for v in way))
    to = [v / size for v in way]
    lead = before if before else [0.0, 0.0, 0.0]
    side = sum(a * b for a, b in zip(to, lead))
    if side < 0 or (not before and next((v for v in reversed(to) if abs(v) > 1e-9), 1.0) < 0):
        return {"distance": -size, "direction": [-v + 0.0 for v in to]}
    return {"distance": size, "direction": to}
