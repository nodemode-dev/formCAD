import copy
import math

import numpy as np

from app.assembly import dress as AD
from app.concept import strokes
from app.param import sketch as K
from app.param import store as S
from app.param import units as U
from app.part import components as CO
from app.part import features_core as FC
from app.part import lanes, names, rebuild, regions, store, tree
from app.part.registry import PartError
from app.render import looks as LK
from app.solid import scene, work
from app.solid.work import SolidError

SAME = 1e-9
FLAT = 1e-6
HAIR = 2e-6


def inside_of(doc) -> list:
    raw = str(getattr(doc, "inside", "") or "")
    if not raw:
        return []
    ids = raw.split("/")
    try:
        CO.find(CO.header(doc.drawing), ids)
    except PartError:
        doc.inside = ""
        return []
    return ids


def whole(out: dict) -> dict:
    st = out.get("state") or {}
    if st.get("status") == "error":
        raise PartError(st.get("message") or "The change could not be built.")
    return out


def move_point(m: np.ndarray, p) -> list:
    q = m @ np.array([float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0, 1.0])
    return [float(v) for v in q[:3]]


def turn_vector(m: np.ndarray, v) -> list:
    q = m[:3, :3] @ np.array([float(c) for c in v])
    return [float(c) for c in q]


def spot(doc, handle):
    path = lanes.adopt(doc, handle)
    ids, lane = CO.split_path(path)
    _rec, m = CO.find(CO.header(doc.drawing), ids)
    return path, ids, lane, m


def last_in(doc, lane):
    d = doc.drawing
    t = store.tree(d)
    order = t["order"]
    if t["rollback"] in order:
        order = order[: order.index(t["rollback"]) + 1]
    recs = store.records(d)
    mine = [recs[f] for f in order if f in recs and store.lane_of(recs[f]) == lane]
    return mine[-1] if mine else None


def keys_of(doc, handle, pids) -> list:
    inv = tree.inverse_names(store.tree(doc.drawing))
    out = []
    for p in pids:
        key = inv.get(int(p))
        if key is None:
            raise PartError("That face is not there any more.")
        out.append(key)
    return out


def plain(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def push(doc, handle, pids, distance, mode="straight", merge=True) -> dict:
    d = float(distance)
    if not math.isfinite(d) or abs(d) < SAME:
        raise PartError("Give a distance.")
    if mode not in ("straight", "follow"):
        raise PartError("The sides go straight or follow.")
    _path, _ids, lane, _m = spot(doc, handle)
    keys = keys_of(doc, handle, pids)
    if merge and len(keys) == 1:
        got = stretch(doc, lane, keys[0], d, mode)
        if got is not None:
            return got
    out = tree.add_feature(doc, "push_pull", {"distance": d, "mode": mode}, {"faces": [{"pid": int(p)} for p in pids]}, None, lanes.tail(doc.drawing), False, lane)
    return whole(out)


def stretch(doc, lane, key, d, mode):
    rec = last_in(doc, lane)
    if rec is None or rec.get("suppressed"):
        return None
    p = rec.get("params") or {}
    if rec["type"] == "push_pull" and p.get("mode") == mode and key in ("%s:thicken:front" % rec["id"], "%s:moved" % rec["id"]):
        have = plain(p.get("distance"))
        if have is None:
            return None
        if abs(have + d) < SAME:
            tree.delete_feature(doc, rec["id"])
            return {"id": rec["id"], "label": rec["label"], "deleted": True, "state": {"status": "ok", "message": ""}}
        if (have > 0) != (have + d > 0):
            return None
        return whole(tree.edit_feature(doc, rec["id"], None, {"distance": have + d}))
    if rec["type"] in ("extrude", "extrude_cut") and key == "%s:cap:end" % rec["id"]:
        have = plain(p.get("depth1"))
        if have is None or p.get("end1") != "blind" or p.get("two") or p.get("draft") or p.get("thin"):
            return None
        new = have + d if rec["type"] == "extrude" else have - d
        if new <= SAME:
            return None
        return whole(tree.edit_feature(doc, rec["id"], None, {"depth1": new}))
    return None


def tip_of(doc, lane):
    _f, e = tree.context_entry(doc, None, lane)
    if e is None or e.wid is None:
        raise PartError("There is no body to work on.")
    return e


def signature(doc, lane, key):
    e = tip_of(doc, lane)
    if key not in e.faces:
        raise PartError("That face is not there any more.")
    i = e.faces.index(key)
    return i, e, work.kcall("feat_signatures", {"id": e.wid, "faces": [i]}, work.SHORT)["faces"][str(i)]


def points_out(doc, handle, pid, sig) -> bool:
    d = doc.drawing
    body = d.get(int(handle))
    mesh = scene.parse(work.mesh_for(d, body, 1.0))
    tri = np.flatnonzero(mesh["tri_face"] == body.face_ids.index(int(pid)))
    if not len(tri):
        return True
    v = mesh["idx"].reshape(-1, 3)[tri[0]][0]
    axis = np.asarray(sig["n"], float)
    w = mesh["pos"][v].astype(float) - np.asarray(sig["c"], float)
    out = w - axis * float(w @ axis)
    return float(out @ mesh["nor"][v].astype(float)) > 0


def set_radius(doc, handle, pid, radius) -> dict:
    r = float(radius)
    if not math.isfinite(r) or r <= SAME:
        raise PartError("The radius must be positive.")
    _path, ids, lane, _m = spot(doc, handle)
    key = keys_of(doc, handle, [pid])[0]
    _i, _e, sig = signature(doc, lane, key)
    if sig.get("k") != 1:
        raise PartError("Choose a cylindrical face.")
    maker = store.get(doc.drawing, names.creator(key))
    if maker is not None and maker["type"] == "fillet" and not (maker.get("params") or {}).get("sizes"):
        return whole(tree.edit_feature(doc, maker["id"], None, {"radius": r}))
    s = work.mm(doc.drawing)
    now = float(sig["r"]) / s
    if abs(r - now) < SAME:
        raise PartError("The face has that radius already.")
    first = next((p for p, h in (store.tree(doc.drawing).get("lanes") or {}).items() if p.rpartition(":")[2] == lane), "")
    h = (store.tree(doc.drawing).get("lanes") or {}).get(first) if lane else store.tree(doc.drawing)["body"]
    base_sig = sig
    if ids or first != lane:
        _r, m = CO.find(CO.header(doc.drawing), CO.split_path(first)[0])
        base_sig = {**sig, "n": turn_vector(m, sig["n"]), "c": [v * s for v in move_point(m, [c / s for c in sig["c"]])]}
    grow = points_out(doc, h, pid, base_sig)
    return push(doc, handle, [pid], (r - now) if grow else (now - r))


def move_faces(doc, handle, pids, translate, rotate=None) -> dict:
    _path, _ids, lane, m = spot(doc, handle)
    back = np.linalg.inv(m)
    keys_of(doc, handle, pids)
    params = {"translate": turn_vector(back, translate or [0, 0, 0])}
    if rotate:
        params["rotate"] = {"origin": move_point(back, rotate.get("origin") or [0, 0, 0]), "axis": turn_vector(back, rotate.get("axis") or [0, 0, 1]), "degrees": float(rotate.get("degrees") or 0.0)}
    return whole(tree.add_feature(doc, "move_face", params, {"faces": [{"pid": int(p)} for p in pids]}, None, lanes.tail(doc.drawing), False, lane))


def delete_faces(doc, handle, pids, mode="heal") -> dict:
    _path, _ids, lane, _m = spot(doc, handle)
    keys_of(doc, handle, pids)
    return whole(tree.add_feature(doc, "delete_face", {"mode": mode}, {"faces": [{"pid": int(p)} for p in pids]}, None, lanes.tail(doc.drawing), False, lane))


def dress(doc, handle, kind, params, refs) -> dict:
    _path, _ids, lane, _m = spot(doc, handle)
    return whole(tree.add_feature(doc, kind, params, refs, None, lanes.tail(doc.drawing), False, lane))


def outline_of(doc, lane, key, fr, mm) -> list:
    i, e, _sig = signature(doc, lane, key)
    out = []
    small = None
    for k, faces in enumerate(e.adjacency or []):
        if i not in faces:
            continue
        g = work.kcall("geometry", {"id": e.wid, "edge": k}, work.SHORT)

        def flat(p):
            return regions.uv_of([v / mm for v in p], fr)

        if g["kind"] == "line":
            out.append(("poly", [flat(g["start"]), flat(g["end"])]))
        elif g["kind"] == "circle" and math.dist(g["start"], g["end"]) < 1e-6:
            out.append(("circle", flat(g["centre"]), g["radius"] / mm))
        elif g["kind"] == "circle":
            out.append(("arc", flat(g["start"]), flat(g["mid"]), flat(g["end"])))
        else:
            if small is None:
                small = edge_lines(e.wid, e.summary)
            out.append(("poly", [flat(p) for p in small.get(k, [])]))
    return out


def edge_lines(wid, summary) -> dict:
    import os
    import tempfile

    linear, angular = work.detail_params(summary, 1.0)
    with tempfile.TemporaryDirectory(prefix="fcmesh_") as tmp:
        path = os.path.join(tmp, "edges.mesh")
        work.kcall("tessellate", {"id": wid, "linear": linear, "angular": angular, "path": path}, work.LONG)
        with open(path, "rb") as fh:
            mesh = scene.parse(fh.read())
    out = {}
    for k, row in enumerate(mesh["edges"]):
        at, count = int(row[1]), int(row[2])
        out[k] = [[float(c) for c in p] for p in mesh["epos"][at:at + count]]
    return out


def frame_units(doc, fid) -> dict:
    rebuild.ensure_built(doc)
    e = rebuild.cache_of(doc).entries.get(fid)
    if e is None or e.profile is None:
        raise PartError("The drawing on that face could not be read.")
    fr = e.profile["frame"]
    s = U.mm_per_unit(doc.drawing)
    return {"origin": [v / s for v in fr["origin"]], "x": list(fr["xdir"]), "normal": list(fr["normal"])}


def sketch_entities(d, rec) -> dict:
    sk = S.get_sketch(d, (rec.get("params") or {}).get("sketch") or "")
    if sk is None:
        return {}
    skip = {int(h) for h in sk.get("construction", [])}
    return {h: d.get(h) for h in S.members(d, sk) if h not in skip and d.get(h) is not None}


def rows_of(doc, rec):
    d = doc.drawing
    fr = frame_units(doc, rec["id"])
    face = (rec.get("refs") or {}).get("face")
    outline = None
    if face:
        try:
            outline = outline_of(doc, store.lane_of(rec), face["key"], fr, U.mm_per_unit(d))
        except (PartError, SolidError):
            outline = None
    ents = sketch_entities(d, rec)
    marked = []
    for h, e in ents.items():
        c = e.copy_as_new()
        c.handle = h
        marked.append(c)
    return fr, regions.find(marked, outline), ents


def unused(d) -> list:
    t = store.tree(d)
    kids = tree.children_map(d, t)
    recs = store.records(d)
    return [recs[f] for f in t["order"] if f in recs and recs[f]["type"] == "sketch" and not kids.get(f) and not recs[f].get("suppressed") and (recs[f].get("state") or {}).get("status") != "rolled"]


def shown_matrix(doc, lane) -> np.ndarray:
    C = CO.header(doc.drawing)
    ids = inside_of(doc)
    if ids and lane in C["defs"][CO.find(C, ids)[0]["def"]]["lanes"]:
        return CO.find(C, ids)[1]
    path = next((p for p in store.tree(doc.drawing).get("lanes") or {} if p.rpartition(":")[2] == lane), None)
    if path is None or ":" not in path:
        return np.eye(4)
    return CO.find(C, CO.split_path(path)[0])[1]


def home_matrix(doc, rec) -> np.ndarray:
    C = CO.header(doc.drawing)
    if (rec.get("refs") or {}).get("face"):
        return shown_matrix(doc, store.lane_of(rec))
    home = rec.get("home")
    if not home:
        return np.eye(4)
    ids = inside_of(doc)
    if ids and CO.find(C, ids)[0]["def"] == home:
        return CO.find(C, ids)[1]
    return np.eye(4)


def drawings(doc) -> list:
    out, seen = [], {}
    kept = getattr(doc, "direct_drawings", None) or {}
    here = inside_of(doc)
    C = CO.header(doc.drawing)
    now =CO.find(C, here)[0]["def"] if here else ""
    for rec in unused(doc.drawing):
        if (rec.get("home") or "") != now and not (rec.get("refs") or {}).get("face"):
            continue
        try:
            m = home_matrix(doc, rec)
            key = state_of(doc, rec, m)
            old = kept.get(rec["id"])
            if old is not None and old[0] == key:
                seen[rec["id"]] = old
                out.append({**old[1], "label": rec["label"]})
                continue
            fr, rows, ents = rows_of(doc, rec) if key[-1] else (frame_units(doc, rec["id"]), [], {})
        except (PartError, SolidError, KeyError, ValueError):
            continue

        def world(q):
            return [round(v, 6) for v in move_point(m, regions.world_of(q, fr))]

        out.append({"id": rec["id"], "label": rec["label"], "normal": turn_vector(m, fr["normal"]), "origin": world([0, 0]), "x": turn_vector(m, fr["x"]), "face": bool((rec.get("refs") or {}).get("face")),
                    "curves": [{"handle": h, "kind": e.kind, "points": [world(p) for p in regions.polyline(e)]} for h, e in ents.items()],
                    "regions": [{"ring": [world(p) for p in r["ring"]], "holes": [[world(p) for p in h] for h in r["hole_rings"]], "area": r["area"], "at": world(r["point"]), "drawn": r["drawn"]} for r in rows if r["drawn"]]})
        seen[rec["id"]] = (key, out[-1])
    doc.direct_drawings = seen
    return out


def state_of(doc, rec, m) -> tuple:
    rebuild.ensure_built(doc)
    e = rebuild.cache_of(doc).entries.get(rec["id"])
    ents = [(h, repr(x.to_dict())) for h, x in sketch_entities(doc.drawing, rec).items()]
    return (e.hash if e is not None else "", U.mm_per_unit(doc.drawing), m.tobytes(), ents)


def target_frame(doc, target):
    face = target.get("face")
    if face is not None:
        path, ids, lane, m = spot(doc, target["body"])
        key = keys_of(doc, target["body"], [face])[0]
        _i, _e, sig = signature(doc, lane, key)
        if sig.get("k") != FC.PLANE_KIND:
            raise PartError("Draw on a flat face.")
        return {"face": {"pid": int(face)}, "key": key, "lane": lane, "m": m}
    m = np.eye(4)
    home = ""
    ids = inside_of(doc)
    if ids:
        rec, m = CO.find(CO.header(doc.drawing), ids)
        home = rec["def"]
    n = turn_vector(np.linalg.inv(m), unit(target.get("normal") or [0, 0, 1]))
    x = turn_vector(np.linalg.inv(m), unit(target.get("x") or [1, 0, 0]))
    o = move_point(np.linalg.inv(m), target.get("origin") or [0, 0, 0])
    return {"plane": {"origin": o, "x": x, "normal": n}, "m": m, "home": home, "lane": ""}


def unit(v) -> list:
    n = math.sqrt(sum(float(c) ** 2 for c in v))
    if n < 1e-12:
        raise PartError("A direction has no length.")
    return [float(c) / n for c in v]


def make_sketch(doc, tg) -> dict:
    after = lanes.tail(doc.drawing)
    if tg.get("face"):
        out = tree.create_sketch(doc, None, "XY", 0.0, tg["face"], None, None, after)
    else:
        out = tree.create_sketch(doc, None, "XY", 0.0, None, None, None, after, (), None, tg["plane"])
        if tg.get("home"):
            store.put(doc.drawing, {**store.get(doc.drawing, out["id"]), "home": tg["home"]})
    whole(out)
    return out


def matching(doc, tg):
    for rec in reversed(unused(doc.drawing)):
        face = (rec.get("refs") or {}).get("face")
        if tg.get("face"):
            if face and face.get("key") == tg["key"]:
                return rec
            continue
        if face or (rec.get("home") or "") != (tg.get("home") or ""):
            continue
        fr = frame_units(doc, rec["id"])
        n, o = tg["plane"]["normal"], tg["plane"]["origin"]
        if sum(a * b for a, b in zip(fr["normal"], n)) > 1 - FLAT and abs(sum((o[i] - fr["origin"][i]) * n[i] for i in range(3))) < FLAT * max(1.0, max(abs(v) for v in o)):
            return rec
    return None


def add_entities(doc, fid, ents) -> list:
    d = doc.drawing
    rec = store.get(d, fid)
    name = rec["params"]["sketch"]
    space = (S.get_sketch(d, name) or {}).get("space") or tree.sketch_space(name)
    d.ensure_space(space)
    made = []
    for e in ents:
        if not e.valid():
            raise PartError("That shape is too small to draw.")
        made.append(d.add_entity(e, space))
    K.add_entities(d, name, made)
    tree.after_edit(doc, start=fid)
    return made


def draw(doc, target, shapes, pulled=False) -> dict:
    if not shapes:
        raise PartError("There is nothing to draw.")
    if len(shapes) > regions.MAX_SHAPES:
        raise PartError("Draw at most %d shapes at once." % regions.MAX_SHAPES)
    tg = target_frame(doc, target)
    rec = matching(doc, tg)
    fid = rec["id"] if rec is not None else make_sketch(doc, tg)["id"]
    fr = frame_units(doc, fid)
    back = np.linalg.inv(tg["m"])
    ents = [regions.entity(local_shape(s, back), fr) for s in shapes]
    closed = all(e.kind == "circle" or e.kind == "lwpolyline" and e.closed for e in ents)
    had = areas_of(doc, fid) if closed and rec is not None else set()
    made = add_entities(doc, fid, ents)
    now = areas_of(doc, fid) if closed and had is not None else None
    if now is not None and now <= had:
        if tg.get("face") and over_opening(doc, tg, fr, ents):
            rub_out(doc, fid, made)
            m = tg["m"]
            return draw(doc, {"origin": move_point(m, fr["origin"]), "normal": turn_vector(m, fr["normal"]), "x": turn_vector(m, fr["x"])}, shapes, pulled)
        if pulled:
            return {"id": fid, "handles": made}
        raise PartError("This outline makes no new area, because its lines lie on edges or lines that are there already. Pull that face or area itself.")
    return {"id": fid, "handles": made}


def areas_of(doc, fid) -> set | None:
    """The drawn areas of a sketch, or None when there are too many lines to tell."""
    try:
        rows = rows_of(doc, store.get(doc.drawing, fid))[1]
    except PartError:
        return None
    return {(round(r["area"], 6), *(round(v, 5) for v in r["point"])) for r in rows if r["drawn"]}


def over_opening(doc, tg, fr, ents) -> bool:
    """Whether the outline goes over a hole of the face, as a lid does over the rim of a box."""
    rims = [h for r in regions.find([], outline_of(doc, tg["lane"], tg["key"], fr, U.mm_per_unit(doc.drawing))) for h in r["hole_rings"]]
    for h in rims:
        p = regions.inner_point({"ring": h, "hole_rings": []})
        if any(regions.P.point_in_ring(p[0], p[1], regions.polyline(e)) for e in ents):
            return True
    return False


def stroke(doc, target, points, tolerance=0.0) -> dict:
    tg = target_frame(doc, target)
    s = U.mm_per_unit(doc.drawing)
    if tg.get("face"):
        _i, _e, sig = signature(doc, tg["lane"], tg["key"])
        n = sig["n"]
        o = [v / s for v in FC.project([0.0, 0.0, 0.0], sig["c"], n)]
        x = list(FC.planes.on_face(sig["c"], n)["x"])
    else:
        n, o, x = tg["plane"]["normal"], tg["plane"]["origin"], tg["plane"]["x"]
    n, o, x = turn_vector(tg["m"], n), move_point(tg["m"], o), turn_vector(tg["m"], x)
    y = np.cross(n, x).tolist()
    flat = [[sum((float(p[k]) - o[k]) * a[k] for k in range(3)) for a in (x, y)] for p in points]
    got = strokes.tidy(flat, float(tolerance or 0.0))

    def lift(q):
        return [o[k] + x[k] * q[0] + y[k] * q[1] for k in range(3)]

    shapes = [{k: lift(v) if k in ("a", "b", "m", "c") else v for k, v in r.items()} for r in got["shapes"]]
    out = draw(doc, target, shapes)
    return {**out, "closed": got["closed"], "at": lift(got["at"]), "shapes": shapes}


def local_shape(s, back) -> dict:
    out = dict(s)
    for k in ("a", "b", "m", "c"):
        if k in s:
            out[k] = move_point(back, s[k])
    if "points" in s:
        out["points"] = [move_point(back, p) for p in s["points"]]
    return out


def rub_out(doc, fid, handles) -> None:
    d = doc.drawing
    rec = store.get(d, fid)
    name = rec["params"]["sketch"]
    for h in handles:
        if d.get(int(h)) is not None:
            d.erase_entity(int(h))
    K.prune(d, name)
    if not sketch_entities(d, rec):
        tree.delete_feature(doc, fid)
    else:
        tree.after_edit(doc, start=fid)


def undraw(doc, handles) -> dict:
    d = doc.drawing
    want = {int(h) for h in handles}
    n = 0
    for rec in unused(d):
        mine = want & set(sketch_entities(d, rec))
        if mine:
            rub_out(doc, rec["id"], mine)
            n += len(mine)
    if not n:
        raise PartError("Those lines belong to a feature; edit its sketch instead.")
    return {"erased": n}


def pull(doc, at, distance, sketch=None, target=None, mode="auto") -> dict:
    d = float(distance)
    if not math.isfinite(d) or abs(d) < SAME:
        raise PartError("Give a distance.")
    if mode not in ("auto", "new", "add", "cut"):
        raise PartError("A pull adds, cuts, or makes a new body.")
    D = doc.drawing
    source = None
    if sketch:
        source = tree.need(doc, sketch)
        fr, rows, ents = rows_of(doc, source)
        m = home_matrix(doc, source)
        face = (source.get("refs") or {}).get("face")
        tg = {"face": {"key": face["key"]}, "key": face["key"], "lane": store.lane_of(source), "m": m} if face else {"plane": fr, "m": m, "home": source.get("home") or "", "lane": ""}
    else:
        tg = target_frame(doc, target or {})
        if not tg.get("face"):
            raise PartError("Choose a drawn area or a face.")
        ents = {}
        i, e, sig = signature(doc, tg["lane"], tg["key"])
        s = U.mm_per_unit(D)
        n = sig["n"]
        fr = {"origin": [v / s for v in FC.project([0.0, 0.0, 0.0], sig["c"], n)], "x": list(FC.planes.on_face(sig["c"], n)["x"]), "normal": list(n)}
        rows = regions.find([], outline_of(doc, tg["lane"], tg["key"], fr, s))
        m = tg["m"]
        if at is None and rows:
            at = move_point(m, regions.world_of(rows[0]["point"], fr))
    got = regions.pick(rows, regions.uv_of(move_point(np.linalg.inv(m), at), fr))
    if got is None:
        raise PartError("There is no closed area there.")
    used = [h for h in got["sources"] if h != regions.FACE]
    alone = source is not None and set(used) == set(ents) and regions.FACE not in got["sources"] and sum(1 for r in rows if r["drawn"] and regions.FACE not in r["sources"]) == 1
    if alone:
        fid = source["id"]
    else:
        fid = make_sketch(doc, tg)["id"]
        add_entities(doc, fid, [regions.loop_entity(v) for v in [got["loop"]] + got["holes"]])
    on_face = bool(tg.get("face"))
    t = store.tree(D)
    cut = mode == "cut" or (mode == "auto" and on_face and d < 0)
    if cut and on_face:
        d = level_with(doc, tg["lane"], fr, d)
    if mode == "new" or not on_face:
        lane = "" if not on_face and mode != "cut" and not t.get("body") and not t.get("lanes") and not tg.get("home") and not has_main(D, t) else "new"
        if cut:
            raise PartError("Cut from a face of the body, or subtract one body from another.")
    else:
        lane = tg["lane"]
    out = whole(tree.add_feature(doc, "extrude_cut" if cut else "extrude", {"depth1": abs(d), "flip": d < 0}, {"sketch": {"id": fid}}, None, lanes.tail(D), False, lane))
    if lane == "new":
        settle_in(doc, out["id"])
    if source is not None and not alone:
        others = {h for r in rows if r is not got and r["drawn"] and (regions.FACE not in r["sources"]) for h in r["sources"]}
        done = [h for h in used if h not in others]
        if done:
            rub_out(doc, source["id"], done)
    return {**out, "handle": handle_of(doc, out["id"], lane)}


def level_with(doc, lane, fr, d) -> float:
    e = tip_of(doc, lane)
    s = U.mm_per_unit(doc.drawing)
    near = max(1.0, abs(d), max(abs(v) for v in fr["origin"])) * HAIR
    for sig in work.kcall("feat_signatures", {"id": e.wid, "faces": "all"}, work.SHORT)["faces"].values():
        n = sig.get("n")
        if sig.get("k") != FC.PLANE_KIND or n is None or abs(sum(a * b for a, b in zip(n, fr["normal"]))) < 1 - FLAT:
            continue
        there = sum((sig["c"][i] / s - fr["origin"][i]) * fr["normal"][i] for i in range(3))
        if SAME < abs(there - d) < near:
            return there
    return d


def has_main(d, t) -> bool:
    recs = store.records(d)
    return any(f in recs and recs[f]["type"] != "sketch" and not store.lane_of(recs[f]) for f in t["order"])


def handle_of(doc, fid, lane):
    t = store.tree(doc.drawing)
    if not lane:
        return t["body"]
    key = fid if lane == "new" else lane
    ids = inside_of(doc)
    held = t.get("lanes") or {}
    path = "%s:%s" % ("/".join(ids), key) if ids else key
    return held.get(path) or next((h for p, h in held.items() if p.rpartition(":")[2] == key), 0)


def settle_in(doc, lane) -> None:
    ids = inside_of(doc)
    if not ids:
        return
    d = doc.drawing
    C = CO.header(d)
    C["defs"][CO.find(C, ids)[0]["def"]]["lanes"].append(lane)
    keep_handles(doc, C)


def keep_handles(doc, C) -> None:
    d = doc.drawing
    t = store.tree(d)
    old = CO.header(d)
    held = dict(t.get("lanes") or {})
    names_now = {p.rpartition(":")[2] for p in held}
    was = {p: (l, spot_key(r)) for p, l, r in CO.leaves(old, sorted(names_now))}
    now = {p: (l, spot_key(r)) for p, l, r in CO.leaves(C, sorted(names_now))}
    pool = {}
    for p, sig in was.items():
        if p in held and now.get(p) != sig:
            pool.setdefault(sig, []).append(p)
    fresh = {p: h for p, h in held.items() if now.get(p) == was.get(p)}
    for p, sig in now.items():
        if p not in fresh and pool.get(sig):
            fresh[p] = held[pool[sig].pop(0)]
    left = [h for p, h in held.items() if h not in fresh.values()]
    for h in left:
        if d.get(h) is not None:
            d.erase_entity(h)
    if fresh:
        t["lanes"] = fresh
    else:
        t.pop("lanes", None)
    store.save_tree(d, t)
    CO.save(d, C)
    rebuild.rebuild(doc)


def spot_key(rows):
    return tuple(round(v, 6) + 0.0 for v in (rows or CO.UNIT))


def erased(doc, handles) -> None:
    d = doc.drawing
    t = store.tree(d)
    gone = {h for h in handles}
    paths = [p for p, h in (t.get("lanes") or {}).items() if h in gone]
    C = CO.header(d)
    dead, out = [], set()
    for p in paths:
        ids, lane = CO.split_path(p)
        if not ids:
            dead.append(lane)
        elif all(h in gone for q, h in t["lanes"].items() if q.startswith(ids[0] + "/") or q.startswith(ids[0] + ":")):
            out.add(ids[0])
        else:
            dead.append(lane)
    for i in out:
        C["placed"].pop(i, None)
    dead += CO.drop_unused_groups(C)
    CO.save(d, C)
    remove_lanes(doc, dead)


def remove_lanes(doc, dead) -> None:
    d = doc.drawing
    recs = store.records(d)
    todo = [f for f in store.tree(d)["order"] if f in recs and store.lane_of(recs[f]) in dead]
    done = False
    for f in todo:
        if store.get(d, f) is not None:
            tree.delete_feature(doc, f, True, True)
            done = True
    if not done:
        rebuild.rebuild(doc)


def delete_bodies(doc, handles) -> dict:
    d = doc.drawing
    t = store.tree(d)
    mine = [int(h) for h in handles]
    rest = [h for h in mine if lanes.path_of(d, h, t) is None]
    if t.get("body") in mine:
        remove_lanes(doc, [""])
        mine.remove(t["body"])
    owned = [h for h in mine if h not in rest and d.get(h) is not None]
    for h in rest:
        if d.get(h) is not None and d.get(h).kind in scene.BODY_KINDS:
            d.erase_entity(h)
    if owned:
        ids = inside_of(doc)
        if ids:
            delete_inside(doc, ids, owned)
        else:
            erased(doc, owned)
    return {"deleted": len(handles)}


def delete_inside(doc, ids, handles) -> None:
    d = doc.drawing
    t = store.tree(d)
    C = CO.header(d)
    box = CO.box_of(C, ids)
    dead = []
    for p, h in (t.get("lanes") or {}).items():
        if h not in handles:
            continue
        at, lane = CO.split_path(p)
        if at == ids:
            dead.append(lane)
        elif at[: len(ids)] == ids:
            box.pop(at[len(ids)], None)
    dead += CO.drop_unused_groups(C)
    CO.save(d, C)
    remove_lanes(doc, dead)


def round_edges(doc, handle, edges, size, kind="fillet") -> dict:
    s = float(size)
    if not math.isfinite(s) or s <= SAME:
        raise PartError("The size must be positive.")
    if kind not in ("fillet", "chamfer"):
        raise PartError("Round or chamfer the edges.")
    _path, _ids, lane, _m = spot(doc, handle)
    keys_of(doc, handle, edges)
    return whole(tree.add_feature(doc, kind, {"radius" if kind == "fillet" else "distance": s}, {"edges": [{"pid": int(p)} for p in edges]}, None, lanes.tail(doc.drawing), False, lane))


def sweep(doc, handle=None, edges=(), sketch=None, at=None, shape="round", size=5.0, height=None, op="add", path=None) -> dict:
    d = doc.drawing
    refs, params = {}, {"op": "cut" if op == "cut" else "add", "shape": shape, "size": float(size)}
    if height is not None:
        params["height"] = float(height)
    lane, m = "", np.eye(4)
    if handle is not None:
        _path, _ids, lane, m = spot(doc, handle)
        keys_of(doc, handle, edges)
        refs["edges"] = [{"pid": int(p)} for p in edges]
    if path:
        back = np.linalg.inv(m)
        params["path"] = [{k: [move_point(back, p) for p in pts] for k, pts in seg.items()} for seg in path]
    if sketch:
        rec = tree.need(doc, sketch)
        fr, rows, ents = rows_of(doc, rec)
        got = regions.pick(rows, regions.uv_of(move_point(np.linalg.inv(home_matrix(doc, rec)), at), fr)) if at is not None else next((r for r in rows if r["drawn"] and regions.FACE not in r["sources"]), None)
        if got is None:
            raise PartError("Draw a closed outline for the profile first.")
        refs["sketch"] = {"id": sketch}
    if handle is None or op == "new":
        lane = "" if not has_main(d, store.tree(d)) and not store.tree(d).get("lanes") and not inside_of(doc) else "new"
        if refs.get("edges"):
            e = tip_of(doc, spot(doc, handle)[2])
            segs = []
            for p in edges:
                g = work.kcall("geometry", {"id": e.wid, "edge": e.edges.index(keys_of(doc, handle, [p])[0])}, work.SHORT)
                from app.part.features_direct import edge_segment

                seg = edge_segment(g)
                if seg is None or "circle" in seg:
                    raise PartError("A new body can follow straight edges and arcs.")
                k = next(iter(seg))
                segs.append({k: [[v / work.mm(d) for v in q] for q in seg[k]]})
            params["path"] = segs
            del refs["edges"]
    out = whole(tree.add_feature(doc, "edge_sweep", params, refs, None, lanes.tail(d), False, lane))
    if lane == "new":
        settle_in(doc, out["id"])
    return {**out, "handle": handle_of(doc, out["id"], lane)}


def same_place(paths) -> list:
    spots = {tuple(CO.split_path(p)[0]) for p in paths}
    if len(spots) != 1:
        raise PartError("Choose bodies of the same group or component, or make them loose first.")
    return list(next(iter(spots)))


def join(doc, handles, op="add", keep=False, force=False) -> dict:
    if op not in ("add", "subtract", "common"):
        raise PartError("Choose add, subtract or common.")
    ids = list(dict.fromkeys(int(h) for h in handles))
    if len(ids) < 2:
        raise PartError("Choose two bodies or more.")
    paths = [lanes.adopt(doc, h) for h in ids]
    same_place(paths)
    lane = CO.split_path(paths[0])[1]
    others = [CO.split_path(p)[1] for p in paths[1:]]
    out = whole(tree.add_feature(doc, "join_bodies", {"op": op, "keep_tools": bool(keep), "force": bool(force)}, {"bodies": [{"id": l} for l in others]}, None, lanes.tail(doc.drawing), False, lane))
    return {**out, "handle": ids[0]}


def join_owned(doc, bodies, op, keep, force):
    d = doc.drawing
    t = store.tree(d)
    made = set((t.get("lanes") or {}).values())
    if not any(b.handle in made for b in bodies):
        return None, bodies
    out = join(doc, [b.handle for b in bodies], op, keep, force)
    body = d.get(bodies[0].handle)
    return {"handle": body.handle, "name": body.name, "op": op, "erased": [b.handle for b in bodies[1:] if d.get(b.handle) is None], "feature": out["id"], "summary": body.summary, "diagnostics": {}, "message": "Added %s to the feature tree." % out["label"]}, bodies


def split_owned(doc, bodies, planes, tools, force):
    d = doc.drawing
    b = bodies[0]
    if b.handle not in set((store.tree(d).get("lanes") or {}).values()):
        return None, bodies
    _path, _ids, lane, m = spot(doc, b.handle)
    back = np.linalg.inv(m)
    specs = [{"origin": move_point(back, p["origin"]), "normal": turn_vector(back, p["normal"])} if isinstance(p, dict) and p.get("normal") else p for p in planes]
    out = whole(tree.add_feature(doc, "split_body", {"planes": specs, "tools": [x.handle for x in tools], "keep": 1, "force": bool(force)}, {}, None, lanes.tail(d), False, lane))
    mine = [h for k, h in sorted((store.tree(d).get("sides") or {}).items()) if k.startswith(out["id"] + ":")]
    return {"handles": [b.handle] + mine, "erased": [], "feature": out["id"], "message": "Added %s to the feature tree: %d pieces." % (out["label"], 1 + len(mine)), "diagnostics": {}}, bodies


def around(params, k=1) -> np.ndarray:
    m = np.eye(4)
    step = CO.motion(params.get("translate"), params.get("rotate"))
    for _i in range(k):
        m = step @ m
    return m


def local_motion(params, m) -> dict:
    back = np.linalg.inv(m)
    out = {}
    if params.get("translate") is not None:
        out["translate"] = turn_vector(back, params["translate"])
    if params.get("rotate") is not None:
        r = params["rotate"]
        out["rotate"] = {"origin": move_point(back, r.get("origin") or [0, 0, 0]), "axis": turn_vector(back, r["axis"]), "degrees": float(r.get("degrees") or 0.0)}
    return out


def shift_lane(doc, lane, params) -> None:
    rec = last_in(doc, lane)
    if rec is not None and rec["type"] == "move_body" and not rec.get("suppressed") and not params.get("rotate") and not (rec.get("params") or {}).get("rotate"):
        have = (rec["params"].get("translate") or [0, 0, 0])
        if all(plain(v) is not None for v in have):
            total = [float(a) + float(b) for a, b in zip(have, params["translate"])]
            if all(abs(v) < SAME for v in total):
                tree.delete_feature(doc, rec["id"])
            else:
                whole(tree.edit_feature(doc, rec["id"], None, {"translate": total}))
            return
    whole(tree.add_feature(doc, "move_body", params, {}, None, lanes.tail(doc.drawing), False, lane))


def targets(doc, handles):
    d = doc.drawing
    t = store.tree(d)
    here = inside_of(doc)
    loose, placed, rest = [], [], []
    for h in handles:
        p = lanes.path_of(d, h, t)
        if p is None:
            rest.append(h)
            continue
        ids, lane = CO.split_path(p)
        if ids == here:
            if lane not in loose:
                loose.append(lane)
        elif ids[: len(here)] == here:
            if ids[len(here)] not in placed:
                placed.append(ids[len(here)])
        elif ids[0] not in placed:
            raise PartError("That body is outside the group you are editing.")
    return loose, placed, rest


def move_owned(doc, bodies, params):
    d = doc.drawing
    t = store.tree(d)
    main = int(t.get("body") or 0)
    mine = [b.handle for b in bodies if b.handle != main]
    loose, placed, rest = targets(doc, mine)
    if not loose and not placed:
        return [], bodies
    ids = inside_of(doc)
    C = CO.header(d)
    _r, m = CO.find(C, ids)
    for lane in loose:
        shift_lane(doc, lane, local_motion(params, m))
    if placed:
        C = CO.header(d)
        box = CO.box_of(C, ids)
        world = np.linalg.inv(m) @ around(params) @ m
        for i in placed:
            box[i]["matrix"] = CO.flat(world @ CO.square(box[i]["matrix"]))
        CO.save(d, C)
        rebuild.rebuild(doc)
    done = [b.handle for b in bodies if b.handle != main and b.handle not in rest]
    return done, [b for b in bodies if b.handle not in done]


def copy_owned(doc, bodies, params, count):
    d = doc.drawing
    t = store.tree(d)
    main = int(t.get("body") or 0)
    loose, placed, rest = targets(doc, [b.handle for b in bodies if b.handle != main])
    if not loose and not placed:
        return [], bodies
    ids = inside_of(doc)
    before = set((t.get("lanes") or {}).values()) | set((t.get("sides") or {}).values())
    _r, m = CO.find(CO.header(d), ids)
    for lane in loose:
        out = whole(tree.add_feature(doc, "copy_body", {**local_motion(params, m), "count": count}, {}, None, lanes.tail(d), False, lane))
        if ids:
            for k in range(1, count + 1):
                h = (store.tree(d).get("sides") or {}).get("%s:%d" % (out["id"], k))
                if h:
                    settle_in(doc, lanes.adopt(doc, h))
    if placed:
        C = CO.header(d)
        box = CO.box_of(C, ids)
        if len(box) + len(placed) * count > CO.MAX_PLACED:
            raise PartError("A model holds at most %d placed components." % CO.MAX_PLACED)
        for i in placed:
            for k in range(1, count + 1):
                n = CO.new_id(C, "I")
                box[n] = {"id": n, "def": box[i]["def"], "matrix": CO.flat(np.linalg.inv(m) @ around(params, k) @ m @ CO.square(box[i]["matrix"])), "name": ""}
        CO.save(d, C)
        rebuild.rebuild(doc)
    t = store.tree(d)
    made = sorted((set((t.get("lanes") or {}).values()) | set((t.get("sides") or {}).values())) - before)
    kept = {b.handle for b in bodies if b.handle == main or b.handle in rest}
    return made, [b for b in bodies if b.handle in kept]


def scale_body(doc, handle, aff) -> list:
    _path, _ids, lane, m = spot(doc, handle)
    a = CO.square(aff.rows12())
    rows = CO.flat(np.linalg.inv(m) @ a @ m)
    whole(tree.add_feature(doc, "scale_body", {"matrix": rows}, {}, None, lanes.tail(doc.drawing), False, lane))
    return [int(handle)]


def mirror(doc, handle, plane, keep=True, merge=False) -> dict:
    _path, _ids, lane, m = spot(doc, handle)
    back = np.linalg.inv(m)
    pl = {"origin": move_point(back, plane.get("origin") or [0, 0, 0]), "normal": turn_vector(back, unit(plane["normal"]))}
    return whole(tree.add_feature(doc, "mirror", {"mode": "body", "plane": pl, "merge": bool(merge)}, {}, None, lanes.tail(doc.drawing), False, lane))


def make_component(doc, handles, name="", kind="component") -> dict:
    if kind not in CO.KINDS:
        raise PartError("Make a component or a group.")
    d = doc.drawing
    want = list(dict.fromkeys(int(h) for h in handles))
    if not want:
        raise PartError("Choose the bodies first.")
    for h in want:
        if lanes.adopt(doc, h) == "":
            lanes.demote(doc)
    loose, placed, _rest = targets(doc, want)
    here = inside_of(doc)
    C = CO.header(d)
    box = CO.box_of(C, here)
    did = CO.new_id(C, "D")
    kids = {i: box.pop(i) for i in placed}
    if here:
        home = C["defs"][CO.find(C, here)[0]["def"]]
        home["lanes"] = [l for l in home["lanes"] if l not in loose]
    label = CO.clean_name(name) if str(name or "").strip() else CO.fresh_name(C, "Component" if kind == "component" else "Group")
    if any(df["name"].casefold() == label.casefold() for df in C["defs"].values()):
        label = CO.fresh_name(C, label)
    C["defs"][did] = {"id": did, "name": label, "kind": kind, "lanes": loose, "kids": kids}
    iid = CO.new_id(C, "I")
    box[iid] = {"id": iid, "def": did, "matrix": list(CO.UNIT), "name": ""}
    keep_handles(doc, C)
    return {"definition": did, "instance": "/".join(here + [iid]), "name": label}


def place(doc, definition, at=None, matrix=None, degrees=0.0) -> dict:
    d = doc.drawing
    C = CO.header(d)
    df = C["defs"].get(str(definition)) or next((x for x in C["defs"].values() if x["name"].casefold() == str(definition).casefold()), None)
    if df is None:
        raise PartError("There is no component %s." % definition)
    here = inside_of(doc)
    box = CO.box_of(C, here)
    if here and CO.reaches(C, df["id"], CO.find(C, here)[0]["def"]):
        raise PartError("A component cannot hold itself.")
    if len(box) >= CO.MAX_PLACED:
        raise PartError("A model holds at most %d placed components." % CO.MAX_PLACED)
    if matrix is not None:
        rows = CO.square(CO.rigid(matrix))
    else:
        low = base_point(doc, df["id"])
        rows = CO.motion([a - b for a, b in zip([float(v) for v in at or low], low)], None)
        if degrees:
            rows = CO.motion(None, {"origin": at or low, "axis": [0, 0, 1], "degrees": degrees}) @ rows
    m = CO.find(C, here)[1]
    iid = CO.new_id(C, "I")
    box[iid] = {"id": iid, "def": df["id"], "matrix": CO.flat(np.linalg.inv(m) @ rows), "name": ""}
    CO.save(d, C)
    rebuild.rebuild(doc)
    t = store.tree(d)
    stem = "/".join(here + [iid])
    return {"instance": stem, "definition": df["id"], "handles": [h for p, h in (t.get("lanes") or {}).items() if p.startswith(stem + ":") or p.startswith(stem + "/")]}


def base_point(doc, def_id) -> list:
    d = doc.drawing
    C = {**CO.header(d), "placed": {"x": {"id": "x", "def": def_id, "matrix": list(CO.UNIT), "name": ""}}}
    rebuild.ensure_built(doc)
    cache = rebuild.cache_of(doc)
    recs = store.records(d)
    tips = {}
    for f in store.tree(d)["order"]:
        e = cache.entries.get(f)
        if f in recs and e is not None and e.wid:
            tips[store.lane_of(recs[f])] = e
    s = U.mm_per_unit(d)
    low = [math.inf] * 3
    high = [-math.inf] * 3
    for p, l, rows in CO.leaves(C, [k for k in tips if k]):
        if not p.startswith("x"):
            continue
        b = tips[l].summary.get("bbox")
        if not b:
            continue
        m = CO.square(rows)
        for i in range(8):
            q = move_point(m, [b[0 if i & 1 else 3] / s, b[1 if i & 2 else 4] / s, b[2 if i & 4 else 5] / s])
            low = [min(a, v) for a, v in zip(low, q)]
            high = [max(a, v) for a, v in zip(high, q)]
    if not math.isfinite(low[0]):
        return [0.0, 0.0, 0.0]
    return [(low[0] + high[0]) / 2.0, (low[1] + high[1]) / 2.0, low[2]]


def instance_ids(doc, instance) -> list:
    ids = [i for i in str(instance or "").split("/") if i]
    if not ids:
        raise PartError("Choose a group or a component.")
    CO.find(CO.header(doc.drawing), ids)
    return ids


def set_place(doc, instance, matrix) -> dict:
    d = doc.drawing
    ids = instance_ids(doc, instance)
    C = CO.header(d)
    m = CO.find(C, ids[:-1])[1]
    CO.box_of(C, ids[:-1])[ids[-1]]["matrix"] = CO.flat(np.linalg.inv(m) @ CO.square(CO.rigid(matrix)))
    CO.save(d, C)
    rebuild.rebuild(doc)
    return {"instance": "/".join(ids)}


def enter(doc, instance) -> dict:
    if not instance:
        doc.inside = ""
        return {"inside": "", "handles": []}
    ids = instance_ids(doc, instance)
    doc.inside = "/".join(ids)
    stem = doc.inside
    held = store.tree(doc.drawing).get("lanes") or {}
    return {"inside": stem, "handles": [h for p, h in held.items() if p.startswith(stem + ":") or p.startswith(stem + "/")]}


def make_unique(doc, instance) -> dict:
    d = doc.drawing
    ids = instance_ids(doc, instance)
    C = CO.header(d)
    rec = CO.find(C, ids)[0]
    if CO.uses(C, rec["def"]) < 2:
        raise PartError("This is the only copy, so it is unique already.")
    old = C["defs"][rec["def"]]
    copies = clone_lanes(doc, old["lanes"])
    C = CO.header(d)
    did = CO.new_id(C, "D")
    kids = {}
    for k in old["kids"].values():
        n = CO.new_id(C, "I")
        kids[n] = {**copy.deepcopy(k), "id": n}
    C["defs"][did] = {"id": did, "name": CO.fresh_name(C, old["name"]), "kind": old["kind"], "lanes": [copies[l] for l in old["lanes"]], "kids": kids, **({"opening": copy.deepcopy(old["opening"])} if old.get("opening") else {})}
    CO.box_of(C, ids[:-1])[ids[-1]]["def"] = did
    t = store.tree(d)
    held, stem = dict(t.get("lanes") or {}), "/".join(ids)
    worn = {}
    for p, h in list(held.items()):
        at, lane = CO.split_path(p)
        if at == ids and lane in copies:
            held["%s:%s" % (stem, copies[lane])] = held.pop(p)
            e = d.get(h)
            if e is not None and (e.paint or e.skin):
                worn[h] = list(e.face_ids), copy.deepcopy(e.paint or {}), copy.deepcopy(e.skin or {})
    t["lanes"] = held
    looks = dict(t.get("looks") or {})
    for a, b in copies.items():
        h = held.get("%s:%s" % (stem, b))
        if h and d.get(h) is not None:
            looks[b] = lanes.look_of(d.get(h))
    t["looks"] = looks
    store.save_tree(d, t)
    CO.save(d, C)
    rebuild.rebuild(doc)
    for h, (before, paint, skin) in worn.items():
        e = d.get(h)
        if e is not None and len(e.face_ids) == len(before):
            now = {str(a): str(b) for a, b in zip(before, e.face_ids)}
            e = d.modify(h)
            e.paint = {now.get(k, k): v for k, v in paint.items()}
            e.skin = {now.get(k, k): v for k, v in skin.items()}
    return {"definition": did, "instance": stem, "name": C["defs"][did]["name"]}


def clone_lanes(doc, wanted) -> dict:
    d = doc.drawing
    t = store.tree(d)
    recs = store.records(d)
    todo = [f for f in t["order"] if f in recs and store.lane_of(recs[f]) in wanted]
    for f in list(todo):
        for _slot, ref in rebuild.flat_refs(recs[f]):
            if ref.get("kind") == "body" and ref.get("id") not in wanted:
                raise PartError("%s uses a body outside this component; make its shape one body first." % recs[f]["label"])
            o = recs.get(ref.get("id") or "")
            if o is not None and o["id"] not in todo and o["type"] == "sketch":
                todo.append(o["id"])
    todo = [f for f in t["order"] if f in todo]
    fids = {f: store.new_id(t) for f in todo}
    hands = {}
    for f in todo:
        if recs[f]["type"] == "sketch":
            hands.update(clone_sketch(d, recs[f], fids[f]))
    labels = {r["label"].casefold() for r in recs.values()}
    for f in todo:
        rec = swap_ids(copy.deepcopy(recs[f]), fids, hands)
        rec["id"] = rec["name"] = fids[f]
        stem, n = recs[f]["label"], 2
        while ("%s.%d" % (stem, n)).casefold() in labels:
            n += 1
        rec["label"] = "%s.%d" % (stem, n)
        labels.add(rec["label"].casefold())
        lane = store.lane_of(recs[f])
        if lane:
            rec["lane"] = fids.get(lane, lane)
        if recs[f]["type"] == "sketch":
            rec["params"]["sketch"] = hands["name:" + f]
            if rec.get("segs"):
                rec["segs"] = {str(hands.get(int(k), k)): v for k, v in rec["segs"].items()}
        rec["state"] = store.blank_state()
        store.put(d, rec)
        t["order"].append(fids[f])
    store.save_tree(d, t)
    return {l: fids[l] for l in wanted}


def swap_ids(v, fids, hands):
    import re

    def text(s):
        s = re.sub(r"F\d+(?=:)", lambda m: fids.get(m.group(0), m.group(0)), s)
        return re.sub(r"(?<=[:;])h(\d+)", lambda m: "h%d" % hands.get(int(m.group(1)), int(m.group(1))), s)

    if isinstance(v, dict):
        out = {k: swap_ids(x, fids, hands) for k, x in v.items()}
        if v.get("kind") in ("feature", "sketch", "body") and v.get("id") in fids:
            out["id"] = fids[v["id"]]
        if v.get("ctx") in fids:
            out["ctx"] = fids[v["ctx"]]
        if "pid" in out and "key" in out:
            out["pid"] = None
        return out
    if isinstance(v, list):
        return [swap_ids(x, fids, hands) for x in v]
    if isinstance(v, str) and ":" in v:
        return text(v)
    return v


def clone_sketch(d, rec, new_fid) -> dict:
    sk = S.get_sketch(d, rec["params"].get("sketch") or "")
    if sk is None:
        raise PartError("The sketch of %s is missing." % rec["label"])
    n = 1
    while S.get_sketch(d, "Sketch%d%s" % (n, d.name_tag)) is not None:
        n += 1
    name = "Sketch%d%s" % (n, d.name_tag)
    space = tree.sketch_space(name)
    K.create(d, name, copy.deepcopy(sk["plane"]), ())
    d.ensure_space(space)
    hands = {"name:" + rec["id"]: name}
    made = []
    for h in S.members(d, sk):
        e = d.get(h)
        if e is None:
            continue
        c = e.copy_as_new()
        hands[int(h)] = d.add_entity(c, space)
        made.append(hands[int(h)])
    out = copy.deepcopy(S.get_sketch(d, name))
    out.update(space=space, entities=made, construction=[hands[int(h)] for h in sk.get("construction", []) if int(h) in hands])
    S.put_sketch(d, out)
    for r in S.constraints(d):
        if r.get("sketch") != sk["name"] or r.get("dangling"):
            continue
        q = copy.deepcopy(r)
        q["id"] = S.next_id(d)
        q["sketch"] = name
        if not all(int(x[0]) in hands for x in q["refs"]):
            continue
        q["refs"] = [[hands[int(x[0])], *x[1:]] for x in q["refs"]]
        if q.get("label"):
            q["label"] = S.next_label(d, q["kind"])
        S.put_con(d, q)
    return hands


def explode(doc, instance) -> dict:
    d = doc.drawing
    ids = instance_ids(doc, instance)
    if inside_of(doc)[: len(ids)] == ids:
        doc.inside = "/".join(ids[:-1])
    C = CO.header(d)
    rec = CO.find(C, ids)[0]
    df = C["defs"][rec["def"]]
    if CO.uses(C, rec["def"]) > 1:
        make_unique(doc, instance)
        C = CO.header(d)
        rec = CO.find(C, ids)[0]
        df = C["defs"][rec["def"]]
    m = CO.square(rec["matrix"])
    box = CO.box_of(C, ids[:-1])
    del box[ids[-1]]
    for k in df["kids"].values():
        k["matrix"] = CO.flat(m @ CO.square(k["matrix"]))
        box[k["id"]] = k
    if len(ids) > 1:
        C["defs"][CO.find(C, ids[:-1])[0]["def"]]["lanes"] += df["lanes"]
    del C["defs"][rec["def"]]
    t = store.tree(d)
    head = "/".join(ids[:-1])
    held = {}
    for p, h in (t.get("lanes") or {}).items():
        at, lane = CO.split_path(p)
        if at[: len(ids)] == ids:
            rest = ids[:-1] + at[len(ids):]
            p = "%s:%s" % ("/".join(rest), lane) if rest else lane
        held[p] = h
    t["lanes"] = held
    store.save_tree(d, t)
    CO.save(d, C)
    if not CO.is_unit(CO.flat(m)):
        for lane in df["lanes"]:
            for part in as_steps(m):
                tree.add_feature(doc, "move_body", part, {}, None, lanes.tail(d), False, lane)
    else:
        rebuild.rebuild(doc)
    return {"inside": head, "lanes": len(df["lanes"])}


def as_steps(m) -> list:
    r = m[:3, :3]
    out = {}
    t = [float(v) for v in m[:3, 3]]
    c = max(-1.0, min(1.0, (float(np.trace(r)) - 1.0) / 2.0))
    ang = math.degrees(math.acos(c))
    if ang > 1e-9:
        axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]], float)
        if np.linalg.norm(axis) < 1e-9:
            w, v = np.linalg.eigh(r)
            axis = v[:, int(np.argmax(w))]
        out["rotate"] = {"origin": [0.0, 0.0, 0.0], "axis": [float(v) for v in axis / np.linalg.norm(axis)], "degrees": ang}
    if any(abs(v) > 1e-12 for v in t):
        out["translate"] = t
    return [out] if out else []


def rename(doc, what, name) -> dict:
    d = doc.drawing
    label = CO.clean_name(name)
    if isinstance(what, int) or str(what).isdigit():
        e = d.get(int(what))
        if e is None or e.kind != "solidbody":
            raise PartError("There is no such body.")
        path = lanes.path_of(d, e.handle)
        lane = CO.split_path(path)[1] if path else ""
        held = store.tree(d).get("lanes") or {}
        for h in [h for p, h in held.items() if lane and p.rpartition(":")[2] == lane] or [e.handle]:
            d.modify(h).name = label
        return {"name": label}
    C = CO.header(d)
    key = str(what)
    if key in C["defs"]:
        if any(df["name"].casefold() == label.casefold() for k, df in C["defs"].items() if k != key):
            raise PartError("Another component has that name.")
        C["defs"][key]["name"] = label
    else:
        ids = instance_ids(doc, key)
        CO.box_of(C, ids[:-1])[ids[-1]]["name"] = label
    CO.save(d, C)
    return {"name": label}


def alike(d, handle) -> list:
    """A body and every placed copy of it."""
    e = d.get(int(handle))
    if e is None or e.kind not in ("solidbody", "meshbody"):
        raise PartError("Choose a body.")
    path = lanes.path_of(d, e.handle)
    lane = CO.split_path(path)[1] if path else ""
    held = store.tree(d).get("lanes") or {}
    return [h for p, h in held.items() if lane and p.rpartition(":")[2] == lane] or [e.handle]


def paint(doc, handle, faces, rgb) -> dict:
    d = doc.drawing
    colour = None
    if rgb is not None:
        colour = [max(0.0, min(1.0, float(v))) for v in rgb]
        if len(colour) != 3:
            raise PartError("A colour has red, green and blue.")
    every = alike(d, handle)
    for h in every:
        b = d.modify(h)
        if not faces or b.kind == "meshbody":
            b.rgb = colour or []
            b.skin = {}
            if b.kind == "solidbody":
                b.paint = {}
            continue
        now = {k: v for k, v in (b.paint or {}).items()}
        skin = {k: v for k, v in (b.skin or {}).items()}
        for p in faces:
            if int(p) not in b.face_ids:
                raise PartError("That face is not there any more.")
            skin.pop(str(int(p)), None)
            if colour is None:
                now.pop(str(int(p)), None)
            else:
                now[str(int(p))] = colour
        b.paint = {k: v for k, v in now.items() if int(k) in b.face_ids}
        b.skin = {k: v for k, v in skin.items() if not k.isdigit() or int(k) in b.face_ids}
    return {"bodies": len(every), "faces": len(faces or [])}


def put_look(doc, handle, faces, want) -> dict:
    """Material and picture for faces of a body, or for all of it; `want` holds only what changes."""
    d = doc.drawing
    every = alike(d, handle)
    first = d.get(every[0] if d.get(int(handle)) is None else int(handle))
    whole = not faces or first.kind == "meshbody"
    pids = [] if whole else [int(p) for p in faces]
    if any(p not in first.face_ids for p in pids):
        raise PartError("That face is not there any more.")
    size = want.get("size")
    looks = {}
    for key in map(str, pids or [LK.WHOLE]):
        old = (first.skin or {}).get(key) or (first.skin or {}).get(LK.WHOLE) or next(iter((first.skin or {}).get("runs") or []), {})
        look = {k: dict(old[k]) for k in ("material", "picture") if k in old and not ("material" in want or "picture" in want or "look" in want)}
        if "look" in want:
            look = copy.deepcopy(want["look"])
        if want.get("material"):
            look["material"] = dict(want["material"])
        if want.get("picture"):
            look["picture"] = dict(want["picture"])
            if look.get("material"):
                look["material"]["base_color"] = "#ffffff"
        p = look.get("picture")
        if any(k in want for k in ("size", "turn", "offset")) and not p:
            raise PartError("Put a picture on the face first.")
        if p:
            if size is None and not p.get("size"):
                back = LK.poses(d).get(first.handle)
                w, h = LK.reach(d, first, pids[:1], back)
                size = [w, w * p["px"][1] / p["px"][0]] if w > 1e-9 else [1.0, p["px"][1] / p["px"][0]]
            elif size is not None and (not isinstance(size, (list, tuple)) or len(size) < 2 or not size[1]):
                w = float(size[0] if isinstance(size, (list, tuple)) else size)
                size = [w, w * p["px"][1] / p["px"][0]]
            for k, v in (("size", size), ("turn", want.get("turn")), ("offset", want.get("offset"))):
                if v is not None:
                    p[k] = v
                    p.pop("uv", None)
        try:
            looks[key] = LK.clean(look)
        except LK.LookError as err:
            raise PartError(str(err))
        if looks[key].get("picture") and LK.read(d, looks[key]["picture"]["pic"]) is None:
            raise PartError("That picture is not in the document.")
    for h in every:
        b = d.modify(h)
        if whole:
            b.skin = copy.deepcopy(looks)
            if b.kind == "solidbody":
                b.paint = {}
            continue
        b.skin = {**{k: v for k, v in (b.skin or {}).items() if not k.isdigit() or int(k) in b.face_ids}, **copy.deepcopy(looks)}
        b.paint = {k: v for k, v in (b.paint or {}).items() if k not in looks and int(k) in b.face_ids}
    return {"bodies": len(every), "faces": len(pids), "look": looks[next(iter(looks))]}


def look_at(doc, handle, face) -> dict:
    """What a face looks like, in the words paintface takes."""
    e = doc.drawing.get(int(handle))
    if e is None or e.kind not in ("solidbody", "meshbody"):
        raise PartError("Choose a body.")
    key = str(int(face)) if face is not None else LK.WHOLE
    skin, own = e.skin or {}, (getattr(e, "paint", None) or {}).get(key)
    got = skin.get(key) or (None if own else skin.get(LK.WHOLE) or next(iter(skin.get("runs") or []), None))
    if got:
        return {"look": {k: got[k] for k in ("material", "picture") if k in got}}
    rgb = own or (list(e.rgb) if len(e.rgb or []) == 3 else None)
    return {"colour": "#%02x%02x%02x" % tuple(round(max(0.0, min(1.0, v)) * 255) for v in rgb) if rgb else "none"}


def outline(doc) -> dict:
    d = doc.drawing
    t = store.tree(d)
    C = CO.header(d)
    held = t.get("lanes") or {}
    hidden = d.session_hidden

    def body(h, path):
        e = d.get(h)
        return None if e is None else {"kind": "body", "id": str(h), "handle": h, "path": path, "name": e.name or "Body", "hidden": h in hidden, "solid": bool((e.summary or {}).get("solids")), "paint": e.paint or {}}

    def node(rec, ids, depth):
        df = C["defs"].get(rec["def"])
        if df is None or depth > CO.DEEP:
            return None
        stem = "/".join(ids)
        kids = [node(k, ids + [k["id"]], depth + 1) for k in df["kids"].values()]
        kids += [body(held["%s:%s" % (stem, l)], "%s:%s" % (stem, l)) for l in df["lanes"] if "%s:%s" % (stem, l) in held]
        kids = [k for k in kids if k]
        return {"kind": df["kind"], "id": stem, "definition": df["id"], "name": rec.get("name") or df["name"], "uses": CO.uses(C, df["id"]), "matrix": CO.flat(CO.find(C, ids)[1]), "kids": kids, "hidden": bool(kids) and all(k["hidden"] for k in kids)}

    top = [node(p, [p["id"]], 0) for p in C["placed"].values()]
    inside = CO.owned(C)
    shown = set(held.values())
    if t.get("body"):
        top.append(body(t["body"], ""))
    top += [body(h, p) for p, h in held.items() if p not in inside and ":" not in p]
    for e in d.ordered_entities():
        if e.kind == "solidbody" and e.handle not in shown and e.handle != t.get("body"):
            top.append(body(e.handle, None))
    paints = {str(e.handle): e.paint for e in d.ents.values() if e.kind == "solidbody" and getattr(e, "paint", None)}
    return {"inside": "/".join(inside_of(doc)), "items": [x for x in top if x], "paint": paints, "looks": {str(h): r for h, r in (AD.dressed(doc) if doc.kind == "assembly" else LK.dressed(d)).items()},
            "library": [{"id": df["id"], "name": df["name"], "kind": df["kind"], "uses": CO.uses(C, df["id"]), "bodies": len(df["lanes"]), "opening": (df.get("opening") or {}).get("size")} for df in C["defs"].values()]}


def section(doc, plane, handles=None) -> dict:
    d = doc.drawing
    s = work.mm(d)
    n = unit(plane.get("normal") or [0, 0, 1])
    o = [float(v) for v in plane.get("origin") or [0, 0, 0]]
    rows, total = [], 0.0
    first = np.zeros(3)
    for e in d.ordered_entities():
        if e.kind != "solidbody" or not d.visible(e) or not (e.summary or {}).get("solids") or (handles and e.handle not in handles):
            continue
        wid = work.worker_id(d, e)
        try:
            got = work.kcall("split", {"body": wid, "planes": [{"origin": [v * s for v in o], "normal": n}], "tools": [], "fuzzy": 1e-6}, work.LONG)
        except SolidError as err:
            if "does not pass" in str(err):
                continue
            raise PartError(str(err))
        area = 0.0
        mid = np.zeros(3)
        for p in got["pieces"]:
            old = {v for row in (p.get("faces") or {}).values() for v in row.get("to") or []}
            sigs = work.kcall("feat_signatures", {"id": p["id"], "faces": "all"}, work.SHORT)["faces"]
            for i, sg in sigs.items():
                if int(i) in old or sg.get("k") != 0 or sum(a * b for a, b in zip(sg["n"], n)) < 1 - FLAT:
                    continue
                if abs(sum((sg["c"][k] - o[k] * s) * n[k] for k in range(3))) < 1e-4:
                    area += sg["a"]
                    mid += np.asarray(sg["c"]) * sg["a"]
        work.kcall("shape_free", {"ids": [p["id"] for p in got["pieces"]]}, work.SHORT)
        if area > 0:
            rows.append({"handle": e.handle, "name": e.name, "area": area / s / s, "centroid": [float(v) / area / s for v in mid]})
            total += area / s / s
            first += mid / s / s / s
    return {"area": total, "centroid": [float(v) / total for v in first] if total else None, "bodies": rows, "plane": {"origin": o, "normal": n}}
