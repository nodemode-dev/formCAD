import json
import math

import numpy as np

from app.doc import commit_hooks
from app.param import units as U
from app.part import components as CO
from app.part import direct, lanes, regions, store, tree
from app.part.features_direct import compose, free, kcall, refused, rows_of
from app.part.registry import FeatureType, Param, PartError, register
from app.solid import work
from app.solid.work import SolidError

PRIORITY = 82
KIND = "opening_cut"
NEAR = 1e-3
HAIR = 1e-3
MOST = 2000


def openers(C) -> list:
    return [df for df in C["defs"].values() if df.get("opening")]


def stands(C, box=None, m=None, path=(), depth=0):
    """Every placed copy with its way in and its position."""
    for rec in (C["placed"] if box is None else box).values():
        df = C["defs"].get(rec["def"])
        if df is None or depth > CO.DEEP:
            continue
        here = (np.eye(4) if m is None else m) @ CO.square(rec["matrix"])
        yield df, "/".join(path + (rec["id"],)), here
        yield from stands(C, df["kids"], here, path + (rec["id"],), depth + 1)


def flat_faces(doc, lane) -> list:
    e = direct.tip_of(doc, lane)
    got = work.kcall("feat_signatures", {"id": e.wid, "faces": "all"}, work.SHORT)["faces"]
    return [(e.faces[int(i)], s) for i, s in got.items() if s.get("k") == 0 and s.get("n")]


def corners(doc, df) -> np.ndarray:
    pts = [v["p"] for lane in df["lanes"] for v in work.kcall("feat_signatures", {"id": direct.tip_of(doc, lane).wid, "vertices": "all"}, work.SHORT)["vertices"].values()]
    if not pts:
        for lane in df["lanes"]:
            b = direct.tip_of(doc, lane).summary["bbox"]
            pts += [[b[0 if i & 1 else 3], b[1 if i & 2 else 4], b[2 if i & 4 else 5]] for i in range(8)]
    return np.asarray(pts, float) / work.mm(doc.drawing)


def upward(n) -> list:
    """The direction on a surface that points up; on level ground it is y."""
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.99 else np.array([0.0, 1.0, 0.0])
    v = ref - np.asarray(n) * float(ref @ np.asarray(n))
    return [float(c) for c in v / np.linalg.norm(v)]


def hosts(doc, C, skip) -> list:
    """Bodies that can be cut: one place each, and not a part of a component that cuts openings itself."""
    inside = {l: df for df in C["defs"].values() for l in df["lanes"]}
    out = []
    for lane in tree.context_tips(doc, None):
        df = inside.get(lane)
        if lane in skip or (df is not None and (df.get("opening") or sum(1 for d, _p, _m in stands(C) if d["id"] == df["id"]) != 1)):
            continue
        out.append((lane, direct.shown_matrix(doc, lane) if df is not None else np.eye(4)))
    return out


def entry_below(doc, lane):
    """The body as it is without the openings cut by components."""
    t = store.tree(doc.drawing)
    recs = store.records(doc.drawing)
    cut = next((f for f in t["order"] if f in recs and recs[f]["type"] == KIND and store.lane_of(recs[f]) == lane), None)
    if cut is None:
        got = tree.context_tips(doc, None).get(lane)
        return (None, got[1]) if got else (None, None)
    at = t["order"].index(cut)
    got = tree.context_tips(doc, t["order"][at - 1]).get(lane) if at else None
    return cut, got[1] if got else None


def touching(doc, C, df, m, rows) -> list | None:
    """The normal of the surface a copy stands on, in the component's own directions, with a point of it."""
    s = work.mm(doc.drawing)
    best = None
    for lane in df["lanes"]:
        for _key, f in flat_faces(doc, lane):
            c, n = direct.move_point(m, [v / s for v in f["c"]]), direct.turn_vector(m, f["n"])
            for host, hm in rows:
                depth = through(doc, entry_below(doc, host)[1], hm, c, [-v for v in n], s)
                if depth is not None and (best is None or f["a"] > best[0]):
                    best = (f["a"], {"normal": [-float(v) for v in f["n"]], "origin": [v / s for v in f["c"]]})
    return best[1] if best else None


def through(doc, e, hm, p, n, s):
    """How thick a body is behind the point p on its surface with the outward normal n, or nothing when p is not on it."""
    if e is None or e.wid is None:
        return None
    back = np.linalg.inv(hm)
    o, way = direct.move_point(back, p), direct.turn_vector(back, [-v for v in n])
    b = (e.summary or {}).get("bbox")
    if b and any(not b[k] - NEAR * 10 <= o[k] * s <= b[k + 3] + NEAR * 10 for k in range(3)):
        return None
    hits = [h["t"] / s for h in work.kcall("feat_rays", {"id": e.wid, "origin": [v * s for v in o], "dir": way}, work.SHORT)["hits"]]
    near = NEAR / s * 10
    if not any(abs(t) <= near for t in hits):
        return None
    ahead = [t for t in hits if t > near]
    behind = [t for t in hits if t < -near]
    return ahead[0] if len(ahead) % 2 == 1 and len(behind) % 2 == 0 else None


def shape_of(doc, df) -> dict:
    """The outline a component cuts: the outlines of its faces on the surface it stands on, else the rectangle around it."""
    op = df["opening"]
    n, o = np.asarray(op["normal"], float), op["origin"]
    s = work.mm(doc.drawing)
    x = [float(v) for v in np.cross(upward(n), n)]
    fr = {"origin": list(o), "x": x, "normal": [float(v) for v in n]}
    loops = []
    for lane in df["lanes"]:
        for key, f in flat_faces(doc, lane):
            if float(np.dot(f["n"], n)) > -1 + 1e-6 or abs(float(np.dot([f["c"][k] / s - o[k] for k in range(3)], n))) > NEAR / s:
                continue
            rows = regions.find([], direct.outline_of(doc, lane, key, fr, s))
            if rows:
                loops.append([{"p": [float(v) for v in q["p"]], "bulge": float(q.get("bulge") or 0.0)} for q in max(rows, key=lambda r: r["area"])["loop"]])
    if not loops:
        uv = np.asarray([regions.uv_of(p, fr) for p in corners(doc, df)])
        (a, b), (c, d) = uv.min(axis=0), uv.max(axis=0)
        loops = [[{"p": [float(u), float(v)], "bulge": 0.0} for u, v in ((a, b), (c, b), (c, d), (a, d))]]
    return {"frame": fr, "loops": loops}


def wanted(doc, C) -> dict:
    """The openings every body needs now: lane -> cuts in the body's own coordinates."""
    s = work.mm(doc.drawing)
    out = {}
    rows = hosts(doc, C, set())
    below = {lane: entry_below(doc, lane)[1] for lane, _m in rows}
    shapes = {}
    for df, path, m in stands(C):
        if not df.get("opening") or not df["lanes"]:
            continue
        shape = shapes.get(df["id"]) or shapes.setdefault(df["id"], shape_of(doc, df))
        fr = shape["frame"]
        n = direct.turn_vector(m, fr["normal"])
        for k, loop in enumerate(shape["loops"]):
            ring = [q["p"] for q in loop]
            mid = regions.inner_point({"ring": ring, "hole_rings": []})
            p = direct.move_point(m, regions.world_of(mid, fr))
            for lane, hm in rows:
                depth = through(doc, below[lane], hm, p, n, s)
                if depth is None:
                    continue
                back = np.linalg.inv(hm)
                out.setdefault(lane, []).append({"by": "%s.%d" % (path, k), "origin": tidy(direct.move_point(back, direct.move_point(m, fr["origin"]))), "x": tidy(direct.turn_vector(back @ m, fr["x"])),
                                                 "normal": tidy(direct.turn_vector(back @ m, fr["normal"])), "depth": round(depth, 9), "loop": loop})
                break
    return out


def tidy(v) -> list:
    return [round(float(c), 9) + 0.0 for c in v]


def sync(doc) -> bool:
    """Bring the openings in line with the components that cut them."""
    d = doc.drawing
    if not store.has_part(d):
        return False
    C = CO.header(d)
    t = store.tree(d)
    recs = store.records(d)
    have = {store.lane_of(recs[f]): f for f in t["order"] if f in recs and recs[f]["type"] == KIND}
    if not openers(C) and not have or not t["auto"] or t.get("rollback") in t["order"]:
        return False
    want = wanted(doc, C) if openers(C) else {}
    changed = False
    for lane, fid in have.items():
        cuts = want.pop(lane, None)
        if not cuts:
            tree.delete_feature(doc, fid, True) if not tree.descendants(d, fid) else tree.edit_feature(doc, fid, None, {"cuts": []})
        elif json.dumps(cuts, sort_keys=True) != json.dumps(recs[fid]["params"].get("cuts"), sort_keys=True):
            tree.edit_feature(doc, fid, None, {"cuts": cuts})
        else:
            continue
        changed = True
    for lane, cuts in want.items():
        tree.add_feature(doc, KIND, {"cuts": cuts}, {}, None, lanes.tail(d), False, lane)
        changed = True
    return changed


def follow(doc, tx) -> None:
    keys = list(tx.before)
    if any(k[0] == "t" and k[1] == store.TABLE for k in keys) or any(k[0] == "h" for k in keys):
        sync(doc)


def mark(doc, definition, on=True, normal=None) -> dict:
    d = doc.drawing
    C = CO.header(d)
    df = C["defs"].get(str(definition))
    if df is None or df["kind"] != "component":
        raise PartError("Choose a component. A window or a door is made one first.")
    if not on:
        df.pop("opening", None)
    else:
        if not df["lanes"]:
            raise PartError("This component holds only other components, so it has no outline to cut.")
        place = next((m for x, _p, m in stands(C) if x["id"] == df["id"]), np.eye(4))
        got = None
        if normal is not None:
            n = np.asarray(direct.unit(normal), float)
            low = min(corners(doc, df), key=lambda p: float(p @ n))
            got = {"normal": [float(v) for v in n], "origin": [float(v) for v in low]}
        got = got or touching(doc, C, df, place, hosts(doc, C, set(df["lanes"])))
        if got is None:
            low = min(corners(doc, df), key=lambda p: float(p[2]))
            got = {"normal": [0.0, 0.0, 1.0], "origin": [float(v) for v in low]}
        df["opening"] = got
        uv = np.asarray([regions.uv_of(p, {"origin": got["origin"], "x": np.cross(upward(got["normal"]), got["normal"]).tolist(), "normal": got["normal"]}) for p in corners(doc, df)])
        got["size"] = [float(v) for v in uv.max(axis=0) - uv.min(axis=0)]
    CO.save(d, C)
    sync(doc)
    return {"definition": df["id"], "name": df["name"], "opening": bool(on)}


def on_surface(doc, df, at, normal, degrees=0.0) -> np.ndarray:
    """The position of a new copy that stands on a surface: the foot of the component on the point, its upper side up."""
    op = df["opening"]
    n0, n1 = np.asarray(op["normal"], float), np.asarray(direct.unit(normal), float)
    a, b = (np.column_stack([np.cross(upward(n), n), upward(n), n]) for n in (n0, n1))
    turn = math.radians(float(degrees or 0.0))
    spin = np.array([[math.cos(turn), -math.sin(turn), 0], [math.sin(turn), math.cos(turn), 0], [0, 0, 1]])
    r = b @ spin @ a.T
    uv = np.asarray([[float(np.dot(p - np.asarray(op["origin"]), a[:, k])) for k in (0, 1)] for p in corners(doc, df)])
    foot = np.asarray(op["origin"]) + a[:, 0] * float(uv[:, 0].min() + uv[:, 0].max()) / 2.0 + a[:, 1] * float(uv[:, 1].min())
    m = np.eye(4)
    m[:3, :3] = r
    m[:3, 3] = np.asarray(at, float) - r @ foot
    return m


def place(doc, definition, at, normal=None, degrees=0.0) -> dict:
    C = CO.header(doc.drawing)
    key = str(definition)
    df = C["defs"].get(key) or next((x for x in C["defs"].values() if x["name"].casefold() == key.casefold()), None)
    if df is None or not df.get("opening") or normal is None or at is None:
        return direct.place(doc, definition, at, None, degrees)
    return direct.place(doc, df["id"], None, CO.flat(on_surface(doc, df, at, normal, degrees)))


def cut_plan(step):
    cuts = step.p("cuts") or []
    if not cuts:
        return {"passthrough": True}
    if len(cuts) > MOST:
        raise PartError("One body takes at most %d openings." % MOST)
    return {"run": lambda st: cut_all(st, cuts)}


def cut_all(step, cuts):
    s = step.mm
    cur, rows, created = {"id": step.base}, None, {"faces": {}, "edges": {}}
    made = []
    try:
        for group in together(cuts):
            c = group[0]
            fr = {"origin": [v * s for v in c["origin"]], "xdir": c["x"], "normal": c["normal"]}
            regs = []
            for g in group:
                shift = regions.uv_of(g["origin"], {"origin": c["origin"], "x": c["x"], "normal": c["normal"]})
                pts = [[(q["p"][k] + shift[k]) * s for k in (0, 1)] for q in g["loop"]]
                regs.append({"outer": {"closed": True, "segs": [{"t": "arc" if q["bulge"] else "line", "a": pts[i], "b": pts[(i + 1) % len(pts)], "bulge": q["bulge"], "role": "%s.%d" % (g["by"], i)} for i, q in enumerate(g["loop"])]}, "holes": []})
            prof = {"frame": fr, "regions": regs, "open": [], "points": [], "axis_lines": {}}
            res = refused(kcall("feat_extrude", {"id": cur["id"], "op": "cut", "profile": prof, "flip": True, "start_offset": 0.0, "end1": {"type": "blind", "depth": c["depth"] * s + HAIR}, "draft1": 0.0, "draft2": 0.0}))
            free(res.pop("tool", None))
            made.append(res["id"])
            got = rows_of(res, cur["id"])
            rows = compose(rows, got) if rows else got
            cur = res
        made.remove(cur["id"])
        created = cur.get("created") or created
        return {"id": cur["id"], "summary": cur["summary"], "history": {"inputs": [{"id": step.base, **rows}]}, "created": created}
    except SolidError as err:
        raise PartError(str(err))
    finally:
        free(*made)


def together(cuts) -> list:
    """Openings in one surface and of one depth are cut at once."""
    out = {}
    for c in cuts:
        off = round(sum(a * b for a, b in zip(c["origin"], c["normal"])), 6)
        out.setdefault((tuple(round(v, 7) for v in c["normal"] + c["x"]), off, round(c["depth"], 6)), []).append(c)
    return list(out.values())


register(FeatureType(KIND, "Opening", group="direct", needs_body=True, plan=cut_plan, params=[Param("cuts", "json", None, label="Openings")], roles=("side:*",)))
commit_hooks.register(PRIORITY, follow)
