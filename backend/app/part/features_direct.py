import math

from app.part.registry import FeatureType, Param, PartError, RefLost, RefSlot, register
from app.solid import work
from app.solid.work import SolidError

PLANE_KIND = 0
CYLINDER_KIND = 1
CONE_KIND = 2
SQUARE = 1e-6
TINY = 1e-7


def kcall(method, params, timeout=work.LONG):
    return work.kcall(method, params, timeout)


def free(*ids) -> None:
    gone = [i for i in ids if i]
    if gone:
        try:
            kcall("shape_free", {"ids": gone}, work.SHORT)
        except SolidError:
            pass


def sub(a, b):
    return [a[i] - b[i] for i in range(3)]


def dot(a, b):
    return sum(a[i] * b[i] for i in range(3))


def cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def unit(a):
    n = math.sqrt(dot(a, a)) or 1.0
    return [v / n for v in a]


def along(p, n, d):
    return [p[i] + n[i] * d for i in range(3)]


def refused(res):
    if res.get("ok") is False:
        raise PartError(res.get("message") or "The kernel could not build this change.")
    return res


def compose(first: dict, second: dict) -> dict:
    out = {}
    for tag in ("faces", "edges"):
        rows = {}
        after = second.get(tag) or {}
        for old, row in (first.get(tag) or {}).items():
            to = []
            for mid in row.get("to") or []:
                got = after.get(str(mid))
                for new in (got.get("to") or []) if got else []:
                    if new not in to:
                        to.append(new)
            rows[old] = {"to": to, "deleted": not to}
        out[tag] = rows
    return out


def rows_of(res: dict, wid) -> dict:
    for inp in (res.get("history") or {}).get("inputs") or []:
        if inp.get("id") == wid:
            return inp
    return {"faces": {}, "edges": {}}


def slab(step, faces, d):
    side, op = ("first", "add") if d > 0 else ("second", "cut")
    try:
        return refused(kcall("feat_thicken", {"id": step.base, "faces": faces, "sheets": [], "thickness": abs(d), "side": side, "op": op}))
    except (PartError, SolidError) as err:
        if d < 0 and "no solid" in str(err):
            raise PartError("Pushing that far would remove the whole body.")
        if "adds no material" in str(err):
            raise PartError("There is already material there, so the pull adds nothing.")
        raise PartError(str(err))


def check_faces(step, slot="faces"):
    idx = step.faces(slot)
    if not idx:
        raise RefLost("Choose the faces.", slot)
    sigs = step.signatures("faces")
    return idx, [sigs.get(str(i)) or {} for i in idx]


def push_plan(step):
    idx, sigs = check_faces(step)
    d = step.length("distance") or 0.0
    if abs(d) < TINY:
        return {"passthrough": True}
    kinds = {s.get("k") for s in sigs}
    if not kinds <= {PLANE_KIND, CYLINDER_KIND}:
        raise PartError("Push and pull works on flat and cylindrical faces.")
    if CYLINDER_KIND in kinds and len(kinds) > 1:
        raise PartError("Push flat faces and cylindrical faces in separate steps.")
    if PLANE_KIND in kinds and any(dot(s["n"], sigs[0]["n"]) < 0.999999 for s in sigs):
        raise PartError("Faces pushed together must look the same way.")
    if CYLINDER_KIND not in kinds and step.p("mode") == "follow":
        return {"run": lambda st: follow(st, idx, sigs, d)}
    return {"run": lambda st: slab(st, idx, d)}


def neighbours(step, face):
    out = []
    for e, faces in enumerate(step.prev.adjacency or []):
        if face in faces:
            out.append((e, next((f for f in faces if f != face), None)))
    return out


def follow(step, idx, sigs, d):
    if len(idx) != 1:
        raise PartError("Move one flat face at a time, or use Push Pull for several.")
    face, sig = idx[0], sigs[0]
    n = unit(sig["n"])
    all_sigs = step.signatures("faces")
    near = [all_sigs.get(str(f)) or {} for _e, f in neighbours(step, face) if f is not None]
    if all(s.get("k") in (PLANE_KIND, CYLINDER_KIND) and s.get("n") and (abs(dot(s["n"], n)) < SQUARE if s["k"] == PLANE_KIND else abs(dot(s["n"], n)) > 1 - SQUARE) for s in near):
        return slab(step, idx, d)
    return shrink(step, face, sig, n, d) if d < 0 else grow(step, face, n, d)


def shrink(step, face, sig, n, d):
    got = kcall("split", {"body": step.base, "planes": [{"origin": along(sig["c"], n, d), "normal": n}], "tools": [], "fuzzy": 1e-6})
    pieces = got["pieces"]
    keep = [p for p in pieces if not ((p.get("faces") or {}).get(str(face)) or {}).get("to")]
    if len(keep) == len(pieces) or not keep:
        free(*[p["id"] for p in pieces])
        raise PartError("The face cannot move that far.")
    if any(holds_more(step, face, p, sig["c"], n) for p in pieces if p not in keep):
        free(*[p["id"] for p in pieces])
        return carved(step, face, n, d)
    free(*[p["id"] for p in pieces if p not in keep])
    return moved_face(rejoined(step.base, keep), along(sig["c"], n, d), n)


def rejoined(base, keep):
    first = keep[0]
    if len(keep) == 1:
        return {"id": first["id"], "summary": first["summary"], "history": {"inputs": [{"id": base, "faces": first["faces"], "edges": first["edges"]}]}}
    ids = [p["id"] for p in keep]
    res = kcall("boolean", {"op": "fuse", "base": ids[0], "tools": ids[1:]})
    merged = {"faces": {}, "edges": {}}
    for p in keep:
        part = compose(p, rows_of(res, p["id"]))
        for tag in merged:
            for old, row in part[tag].items():
                have = merged[tag].setdefault(old, {"to": [], "deleted": True})
                have["to"] += [v for v in row["to"] if v not in have["to"]]
                have["deleted"] = not have["to"]
    free(*ids)
    return {"id": res["id"], "summary": res["summary"], "history": {"inputs": [{"id": base, **merged}]}}


def holds_more(step, face, piece, c, n):
    """Whether a piece about to be dropped holds more of the body than what lies under the pushed face."""
    sigs = step.signatures("faces")
    for i, row in (piece.get("faces") or {}).items():
        s = sigs.get(i) or {}
        if int(i) != face and row.get("to") and s.get("k") == PLANE_KIND and dot(s["n"], n) > 1 - SQUARE:
            return True
    try:
        got = kcall("split", {"body": piece["id"], "planes": [{"origin": c, "normal": n}], "tools": [], "fuzzy": 1e-6})
    except SolidError as err:
        return "does not pass through" not in str(err)
    free(*[p["id"] for p in got["pieces"]])
    return True


def carved(step, face, n, d):
    far = "The face cannot move that far without cutting into other parts of the body."
    ring = flat_ring(step, face, n, d)
    if ring is None:
        raise PartError(far)
    low = flat_loop([a for a, _b in ring], ring[0][0], n)
    high = flat_loop([b for _a, b in ring], ring[0][1], n)
    res = refused(kcall("feat_loft", {"id": step.base, "op": "cut", "sections": [low, high], "ruled": True, "smoothing": False, "check_compatibility": False}))
    free(res.pop("tool", None))
    now = kcall("feat_signatures", {"id": res["id"], "faces": "all"}, work.SHORT)["faces"]
    rows = rows_of(res, step.base)["faces"]
    own = {face} | {f for _e, f in neighbours(step, face)}
    for i, s in step.signatures("faces").items():
        left = sum(now[str(j)]["a"] for j in (rows.get(i) or {}).get("to") or [])
        if int(i) not in own and left < s["a"] * (1 - 1e-6):
            free(res["id"])
            raise PartError(far)
    return moved_face(res, ring[0][1], n)


def moved_face(res, at, n):
    sigs = kcall("feat_signatures", {"id": res["id"], "faces": "all"}, work.SHORT)["faces"]
    old = {v for inp in res["history"]["inputs"] for row in (inp.get("faces") or {}).values() for v in row.get("to") or []}
    roles = {}
    for i, s in sigs.items():
        if int(i) not in old and s.get("k") == PLANE_KIND and abs(dot(s["n"], n)) > 1 - SQUARE and abs(dot(sub(s["c"], at), n)) < 1e-4:
            roles[i] = "moved"
    res["created"] = {"faces": roles, "edges": {}}
    return res


def grow(step, face, n, d):
    ring = flat_ring(step, face, n, d)
    if ring is not None:
        return grown(step, ring, n)
    tip = round_tip(step, face, n, d)
    if tip is not None:
        return tip
    healed = None
    try:
        healed = refused(kcall("feat_delete_face", {"id": step.base, "faces": [face], "mode": "heal"}))
    except (PartError, SolidError):
        pass
    if healed is None:
        raise PartError("The neighbouring faces cannot be stretched to that place; use Push Pull, which adds straight material instead.")
    sig = step.signatures("faces")[str(face)]
    got = kcall("split", {"body": healed["id"], "planes": [{"origin": along(sig["c"], n, d), "normal": n}], "tools": [], "fuzzy": 1e-6})
    keep, mixed = [], False
    for p in got["pieces"]:
        old = 1.0 if dot(sub(middle(p["summary"]), along(sig["c"], n, d)), n) < 0 else share(p["id"], step.base)
        mixed = mixed or 1e-6 < old < 1 - 1e-6
        if old > 1e-6:
            keep.append(p)
    free(*[p["id"] for p in got["pieces"] if p not in keep])
    if mixed or not keep:
        free(*[p["id"] for p in keep], healed["id"])
        raise PartError("The face cannot move that far.")
    whole = rejoined(healed["id"], keep)
    rows = compose(rows_of(healed, step.base), rows_of(whole, healed["id"]))
    free(healed["id"])
    res = moved_face({"id": whole["id"], "summary": whole["summary"], "history": {"inputs": [{"id": step.base, **rows}]}}, along(sig["c"], n, d), n)
    if not res["created"]["faces"]:
        free(res["id"])
        raise PartError("The face cannot move that far.")
    return res


def share(wid, base) -> float:
    """How much of a piece was part of the body before, from 0 to 1."""
    try:
        both = kcall("boolean", {"op": "common", "base": wid, "tools": [base]})
    except SolidError as err:
        if "result is empty" in str(err):
            return 0.0
        raise PartError("The face cannot move that far.")
    part = kcall("body_props", {"id": both["id"], "eps": 1e-6}, work.SHORT).get("volume") or 0.0
    free(both["id"])
    return part / (kcall("body_props", {"id": wid, "eps": 1e-6}, work.SHORT).get("volume") or 1.0)


def round_tip(step, face, n, d):
    near = neighbours(step, face)
    if len(near) != 1 or near[0][1] is None or (step.signatures("faces").get(str(near[0][1])) or {}).get("k") != CONE_KIND:
        return None
    here = kcall("geometry", {"id": step.base, "edge": near[0][0]}, work.SHORT)
    if here.get("kind") != "circle":
        return None
    for e, _f in neighbours(step, near[0][1]):
        g = kcall("geometry", {"id": step.base, "edge": e}, work.SHORT)
        if e == near[0][0] or g.get("kind") != "circle":
            continue
        h = dot(sub(here["centre"], g["centre"]), n)
        if h < 1e-6 or abs(math.dist(here["centre"], g["centre"]) - h) > 1e-5:
            continue
        r = here["radius"] + (here["radius"] - g["radius"]) / h * d
        if r < -1e-9:
            raise PartError("The sides meet before that height.")
        lump = kcall("primitive", {"kind": "cone", "origin": here["centre"], "normal": n, "radius1": here["radius"], "radius2": max(r, 0.0), "height": d})
        try:
            res = kcall("boolean", {"op": "fuse", "base": step.base, "tools": [lump["id"]]})
        finally:
            free(lump["id"])
        res["history"]["inputs"] = [i for i in res["history"]["inputs"] if i["id"] == step.base]
        return moved_face(res, along(here["centre"], n, d), n)
    return None


def middle(summary):
    b = summary["bbox"]
    return [(b[i] + b[i + 3]) / 2.0 for i in range(3)]


def flat_ring(step, face, n, d):
    sigs = step.signatures("faces")
    rows = []
    for e, f in neighbours(step, face):
        s = sigs.get(str(f)) if f is not None else None
        g = kcall("geometry", {"id": step.base, "edge": e}, work.SHORT)
        if not s or s.get("k") != PLANE_KIND or g.get("kind") != "line":
            return None
        rows.append({"a": g["start"], "b": g["end"], "n": s["n"], "c": s["c"]})
    chain = [rows.pop(0)] if rows else []
    while rows:
        tail = chain[-1]["b"]
        k = next((i for i, r in enumerate(rows) if math.dist(r["a"], tail) < 1e-5 or math.dist(r["b"], tail) < 1e-5), None)
        if k is None:
            return None
        r = rows.pop(k)
        if math.dist(r["a"], tail) >= 1e-5:
            r = {**r, "a": r["b"], "b": r["a"]}
        chain.append(r)
    if len(chain) < 3 or math.dist(chain[-1]["b"], chain[0]["a"]) >= 1e-5:
        return None
    o = sigs[str(face)]["c"]
    out = []
    for i, r in enumerate(chain):
        p = chain[i - 1]
        hit = three_planes((p["n"], dot(p["n"], p["c"])), (r["n"], dot(r["n"], r["c"])), (n, dot(n, o) + d))
        if hit is None:
            return None
        out.append((r["a"], hit))
    for i in range(len(out)):
        a, b = out[i - 1], out[i]
        if dot(sub(b[0], a[0]), sub(b[1], a[1])) <= 0:
            return None
    return out


def three_planes(p, q, r):
    m = cross(q[0], r[0])
    den = dot(p[0], m)
    if abs(den) < 1e-9:
        return None
    a, b = cross(r[0], p[0]), cross(p[0], q[0])
    return [(p[1] * m[i] + q[1] * a[i] + r[1] * b[i]) / den for i in range(3)]


def flat_loop(points, origin, n):
    x = unit(sub(points[1], points[0]))
    y = cross(n, x)
    uv = [[dot(sub(p, origin), x), dot(sub(p, origin), y)] for p in points]
    segs = [{"t": "line", "a": uv[i], "b": uv[(i + 1) % len(uv)], "bulge": 0.0, "role": "s%d" % i} for i in range(len(uv))]
    return {"frame": {"origin": origin, "xdir": x, "normal": n}, "regions": [{"outer": {"closed": True, "segs": segs}, "holes": []}], "open": [], "points": [], "axis_lines": {}}


def grown(step, ring, n):
    low = flat_loop([a for a, _b in ring], ring[0][0], n)
    high = flat_loop([b for _a, b in ring], ring[0][1], n)
    res = refused(kcall("feat_loft", {"id": step.base, "op": "add", "sections": [low, high], "ruled": True, "smoothing": False, "check_compatibility": False}))
    return moved_face(res, ring[0][1], n)


def move_plan(step):
    idx, _sigs = check_faces(step)
    raw = step.p("translate") or [0, 0, 0]
    if not isinstance(raw, (list, tuple)) or len(raw) != 3:
        raise PartError("Move needs three numbers.")
    t = [float(v) * step.mm for v in raw]
    turn = step.p("rotate")
    if math.sqrt(dot(t, t)) < TINY and not turn:
        return {"passthrough": True}
    return {"run": lambda st: carry_faces(st, idx, t, turn)}


def carry_faces(step, idx, t, turn):
    base = step.base
    call = {"translate": t}
    if turn:
        call["rotate"] = {"origin": [float(v) * step.mm for v in (turn.get("origin") or [0, 0, 0])], "axis": [float(v) for v in turn.get("axis") or [0, 0, 1]], "degrees": float(turn.get("degrees") or 0.0)}
    try:
        healed = refused(kcall("feat_delete_face", {"id": base, "faces": idx, "mode": "heal"}))
    except (PartError, SolidError):
        if len(idx) == 1 and not turn:
            sig = step.signatures("faces")[str(idx[0])]
            if sig.get("k") == PLANE_KIND:
                d = dot(t, unit(sig["n"]))
                if abs(d) < TINY:
                    raise PartError("A flat face only moves out or in; sliding it along itself changes nothing.")
                return follow(step, idx, [sig], d)
        raise PartError("These faces cannot be moved on their own. Choose all faces of the hole, boss or pocket.")
    made = [healed["id"]]
    rows = rows_of(healed, base)
    cur = healed
    try:
        changed = False
        for op, a, b in (("fuse", base, healed["id"]), ("cut", healed["id"], base)):
            try:
                lump = kcall("boolean", {"op": "cut", "base": a, "tools": [b]})
            except SolidError:
                continue
            made.append(lump["id"])
            if not (lump["summary"] or {}).get("solids"):
                continue
            moved = kcall("transform", {**call, "id": lump["id"]})
            made.append(moved["id"])
            res = kcall("boolean", {"op": op, "base": cur["id"], "tools": [moved["id"]]})
            made.append(res["id"])
            rows = compose(rows, rows_of(res, cur["id"]))
            lift = rows_of(res, moved["id"])
            back = rows_of(lump, base)
            shift = rows_of(moved, lump["id"])
            own = compose(compose(back, shift), lift)
            for i in idx:
                got = (own["faces"].get(str(i)) or {}).get("to")
                if got:
                    rows["faces"][str(i)] = {"to": got, "deleted": False}
            cur = res
            changed = True
        if not changed:
            raise PartError("Nothing would move.")
        made.remove(cur["id"])
        if not (cur["summary"] or {}).get("solids") or not cur["summary"].get("valid"):
            made.append(cur["id"])
            raise PartError("The faces cannot move there.")
        return {"id": cur["id"], "summary": cur["summary"], "history": {"inputs": [{"id": base, **rows}]}, "created": {"faces": {}, "edges": {}}}
    except SolidError as err:
        raise PartError(str(err))
    finally:
        free(*made)


def base_plan(step):
    side = step.p("side")
    if side:
        e = step.rb.cache.entries.get(str(side.get("feature")))
        wid = next((x["wid"] for x in (e.extras if e is not None and not e.error else []) if x["piece"] == int(side.get("piece") or 0)), None)
        if wid is None:
            raise PartError("The body this one came from is gone.")
        call = {}
    else:
        blob = str(step.p("blob") or "")
        if not blob:
            raise PartError("The stored shape is missing.")
        try:
            wid = work.load_blob(step.d, blob)
        except KeyError as err:
            raise PartError(str(err.args[0]))
        call = {"translate": [float(v) * step.mm for v in step.p("offset") or [0, 0, 0]]}

    def run(_step):
        try:
            res = kcall("transform", {"translate": [0, 0, 0], **call, "id": wid})
        finally:
            if not side:
                free(wid)
        s = res["summary"]
        return {"id": res["id"], "summary": s, "created": {"faces": {str(i): "b%d" % i for i in range(int(s["faces"]))}, "edges": {str(i): "eb%d" % i for i in range(int(s["edges"]))}}}

    return {"run": run}


def join_plan(step):
    op = str(step.p("op") or "add")
    refs = step.refs("bodies")
    if not refs:
        raise RefLost("Choose the other bodies.", "bodies")
    ids, joined = [step.base], {}
    for r in refs:
        tip = step.rb.tips.get(r.get("id") or "")
        if tip is None or tip[0].wid is None:
            raise RefLost("One of the bodies is gone.", "bodies")
        ids.append(tip[0].wid)
        joined[tip[0].wid] = (tip[0].faces, tip[0].edges)
    step.joined = joined
    fuzzy = float(step.d.tolerances["absolute"]) * step.mm
    return {"method": "combine", "params": {"op": op, "bodies": ids, "fuzzy": fuzzy, "force": bool(step.p("force"))}}


def scale_plan(step):
    rows = step.p("matrix") or []
    if len(rows) != 12:
        raise PartError("Scale needs twelve numbers.")
    m = [float(v) * step.mm if i % 4 == 3 else float(v) for i, v in enumerate(rows)]
    f = m[0]
    even = f > 0 and all(abs(m[i] - (f if i in (0, 5, 10) else 0.0)) < 1e-9 for i in range(12) if i % 4 != 3)
    if even:
        o = [m[3] / (1.0 - f), m[7] / (1.0 - f), m[11] / (1.0 - f)] if abs(1.0 - f) > 1e-12 else [0.0, 0.0, 0.0]
        return {"method": "transform", "params": {"scale": f, "scale_origin": o}}
    return {"method": "an_affine", "params": {"matrix": m}}


def edge_segment(g):
    if g["kind"] == "line":
        return {"line": [g["start"], g["end"]]}
    if g["kind"] == "circle" and math.dist(g["start"], g["end"]) > 1e-6:
        return {"arc": [g["start"], g["mid"], g["end"]]}
    if g["kind"] == "circle":
        return {"circle": {"c": g["centre"], "r": g["radius"], "normal": g["axis"]}}
    return None


def path_of(step):
    segs = []
    if step.refs("edges"):
        for i in step.edges("edges"):
            g = kcall("geometry", {"id": step.base, "edge": i}, work.SHORT)
            seg = edge_segment(g)
            if seg is None:
                raise PartError("Sweep along straight and round edges; that edge is a free curve.")
            segs.append(seg)
    for s in step.p("path") or []:
        kind, pts = next(iter(s.items()))
        if kind not in ("line", "arc", "spline"):
            raise PartError("A path is made of lines, arcs and splines.")
        if kind == "spline":
            segs.append({"spline": {"points": [[float(v) * step.mm for v in p] for p in pts]}})
        else:
            segs.append({kind: [[float(v) * step.mm for v in p] for p in pts]})
    if not segs:
        raise RefLost("Choose the edges or draw the path.", "edges")
    return order_path(segs)


def ends(seg):
    if "circle" in seg:
        return None
    if "spline" in seg:
        pts = seg["spline"]["points"]
        return pts[0], pts[-1]
    pts = seg.get("line") or seg["arc"]
    return pts[0], pts[-1]


def turned(seg):
    if "spline" in seg:
        return {"spline": {"points": list(reversed(seg["spline"]["points"]))}}
    k = next(iter(seg))
    return {k: list(reversed(seg[k]))}


def order_path(segs):
    if any(ends(s) is None for s in segs):
        if len(segs) > 1:
            raise PartError("A full circle is a path of its own.")
        return segs
    todo = list(segs)
    chain = [todo.pop(0)]
    while todo:
        for i, s in enumerate(todo):
            a, b = ends(s)
            head, tail = ends(chain[0])[0], ends(chain[-1])[1]
            if math.dist(a, tail) < 1e-4:
                chain.append(todo.pop(i))
            elif math.dist(b, tail) < 1e-4:
                chain.append(turned(todo.pop(i)))
            elif math.dist(b, head) < 1e-4:
                chain.insert(0, todo.pop(i))
            elif math.dist(a, head) < 1e-4:
                chain.insert(0, turned(todo.pop(i)))
            else:
                continue
            break
        else:
            raise PartError("The edges of the path must touch each other.")
    return chain


def start_of(seg):
    if "circle" in seg:
        c = seg["circle"]
        n = unit(c["normal"])
        ref = [1.0, 0.0, 0.0] if abs(n[0]) < 0.9 else [0.0, 1.0, 0.0]
        x = unit(cross(n, ref))
        return along(c["c"], x, c["r"]), cross(n, x)
    if "spline" in seg:
        pts = seg["spline"]["points"]
        return pts[0], unit(sub(pts[1], pts[0]))
    if "line" in seg:
        a, b = seg["line"]
        return a, unit(sub(b, a))
    a, m, b = seg["arc"]
    ab, am = sub(b, a), sub(m, a)
    n = cross(am, ab)
    den = 2.0 * dot(n, n)
    if den < 1e-18:
        return a, unit(ab)
    u = cross(n, am)
    v = cross(ab, n)
    c = [a[i] + (u[i] * dot(ab, ab) + v[i] * dot(am, am)) / den for i in range(3)]
    return a, unit(cross(n, sub(a, c)))


def shape_profile(step, path):
    at, t = start_of(path[0])
    up = [0.0, 0.0, 1.0] if abs(t[2]) < 0.95 else [1.0, 0.0, 0.0]
    x = unit(cross(up, t))
    size = step.length("size") or 0.0
    if size <= 0:
        raise PartError("The size of the profile must be positive.")
    tall = step.length("height") or size
    frame = {"origin": at, "xdir": x, "normal": t}
    if (step.p("shape") or "round") == "round":
        segs = [{"t": "circle", "c": [0.0, 0.0], "r": size / 2.0, "role": "side"}]
    else:
        w, h = size / 2.0, tall / 2.0
        c = [[-w, -h], [w, -h], [w, h], [-w, h]]
        segs = [{"t": "line", "a": c[i], "b": c[(i + 1) % 4], "bulge": 0.0, "role": "s%d" % i} for i in range(4)]
    return {"frame": frame, "regions": [{"outer": {"closed": True, "segs": segs}, "holes": []}], "open": [], "points": [], "axis_lines": {}}


def edge_sweep_plan(step):
    path = path_of(step)
    profile = step.profile("sketch") if step.refs("sketch") else shape_profile(step, path)
    if step.refs("sketch") and len(profile.get("regions") or []) != 1:
        raise PartError("The profile must be one closed outline.")
    closed = "circle" in path[0] or math.dist(ends(path[0])[0], ends(path[-1])[1]) < 1e-4
    p = {"op": step.p("op") or "add", "profile": profile, "path": {"segments": path}, "mode": "corrected_frenet", "transition": "right" if len(path) > 1 else "transformed"}
    if closed and len(path) > 1:
        p["transition"] = "right"
    return {"method": "feat_sweep", "params": p}


register(FeatureType("push_pull", "Push Pull", group="direct", needs_body=True, plan=push_plan, params=[
    Param("distance", "length", 10.0, label="Distance"),
    Param("mode", "enum", "straight", choices=["straight", "follow"], label="Sides"),
], refs=[RefSlot("faces", "face", multi=True, label="Faces")], roles=("thicken:front", "thicken:side", "moved")))

register(FeatureType("move_face", "Move Face", group="direct", needs_body=True, plan=move_plan, params=[
    Param("translate", "vector", [0, 0, 0], label="Move by"),
    Param("rotate", "json", None, label="Rotate"),
], refs=[RefSlot("faces", "face", multi=True, label="Faces")], roles=("moved",)))

register(FeatureType("base_body", "Body", group="direct", needs_body=False, own_body=True, plan=base_plan, params=[
    Param("blob", "text", "", label="Stored shape"),
    Param("offset", "vector", None, label="Offset"),
    Param("side", "json", None, label="Made by"),
], roles=("b*",)))

register(FeatureType("join_bodies", "Join Bodies", group="direct", needs_body=True, plan=join_plan, params=[
    Param("op", "enum", "add", choices=["add", "subtract", "common"], label="Operation"),
    Param("keep_tools", "bool", False, label="Keep the other bodies"),
    Param("force", "bool", False, label="Force"),
], refs=[RefSlot("bodies", "body", multi=True, label="Other bodies")], roles=("~",)))

register(FeatureType("scale_body", "Scale Body", group="direct", needs_body=True, plan=scale_plan, params=[
    Param("matrix", "json", None, label="Scale"),
], roles=("~",)))

register(FeatureType("edge_sweep", "Sweep Along", group="direct", needs_body=False, plan=edge_sweep_plan, params=[
    Param("op", "enum", "add", choices=["add", "cut"], label="Operation"),
    Param("shape", "enum", "round", choices=["round", "square"], label="Profile"),
    Param("size", "length", 5.0, min=0.0, label="Size"),
    Param("height", "length", None, min=0.0, label="Height"),
    Param("path", "json", None, label="Path"),
], refs=[RefSlot("sketch", "sketch", required=False, label="Profile sketch"), RefSlot("edges", "edge", multi=True, required=False, label="Edges to follow")], roles=("side:*", "cap:start", "cap:end")))
