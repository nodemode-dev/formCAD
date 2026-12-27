import math

from app.part import reshape
from app.part.features_direct import free, kcall
from app.part.registry import FeatureType, Param, PartError, RefSlot, register
from app.solid import work
from app.solid.work import SolidError

TOL = {"tol": 1e-5, "angtol": 1e-3}


def ends_of(s):
    half = [v * s["l"] / 2.0 for v in s["n"]]
    return [s["c"][k] - half[k] for k in range(3)], [s["c"][k] + half[k] for k in range(3)]


def along(s, t):
    a, b = ends_of(s)
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def reshape_plan(step):
    d = step.length("distance") or 0.0
    way = [float(v) for v in step.p("direction") or [0, 0, 1]]
    size = math.sqrt(sum(v * v for v in way))
    if size < 1e-12:
        raise PartError("The direction has no length.")
    move = [v / size * d for v in way]
    return {"run": lambda st: run(st, move)}


def moved_corners(step, solid, edges):
    """The corners that move, after the fold line, if there is one, is drawn into the body."""
    out = set()
    if step.refs("ends"):
        got = step.edges("ends")
        first = {}
        for i, at in zip(got, step.spread["ends"]):
            first.setdefault(at, i)
        t = step.p("at") or [0.5, 0.5]
        if len(first) != 2 or len(t) != 2:
            raise PartError("A fold line runs from one edge to another.")
        src = step.face("face") if step.refs("face") else None
        out |= set(solid.crease(*(along(edges[str(first[k])], float(t[k])) for k in (0, 1)), src))
    for i in step.edges("edges") if step.refs("edges") else []:
        s = edges[str(i)]
        if s.get("k") != 0 or not s.get("n"):
            raise PartError("Only straight edges can be moved.")
        out |= {solid.corner(p) for p in ends_of(s)}
    if step.refs("corners"):
        idx = step.vertices("corners")
        pts = kcall("feat_signatures", {"id": step.base, "vertices": idx}, work.SHORT)["vertices"]
        out |= {solid.corner(r["p"]) for r in pts.values()}
    if not out or None in out:
        raise PartError("Choose the edge or corner to move.")
    return out


def run(step, move):
    edges = step.signatures("edges")
    solid = reshape.read(edges, step.prev.adjacency or [], step.signatures("faces"))
    lines = {i: tuple(solid.corner(p) for p in ends_of(s)) for i, s in edges.items()}
    count = len(solid.points)
    corners = moved_corners(step, solid, edges)
    if any(abs(v) > 1e-7 for v in move):
        solid.lift({i: [solid.points[i][k] + move[k] for k in range(3)] for i in corners})
    made = []
    try:
        for f in solid.faces:
            made.append(kcall("surf_planar", {**TOL, "curves": [{"kind": "path", "segments": [{"line": [solid.points[loop[i - 1]], solid.points[loop[i]]]} for i in range(len(loop))]} for loop in f.loops]}, work.SHORT)["id"])
        res = kcall("surf_join", {**TOL, "ids": made, "solid": True})
    except SolidError as err:
        raise PartError("The new shape could not be closed: %s" % err)
    finally:
        free(*made)
    s = res["summary"]
    got = kcall("body_props", {"id": res["id"], "eps": 1e-6}, work.SHORT).get("volume") or 0.0
    want = solid.volume()
    if not s.get("solids") or not s.get("valid") or abs(got - want) > 1e-6 * abs(want):
        free(res["id"])
        raise PartError(reshape.FAR)
    rows, fresh = edge_rows(res, solid, lines, count, corners)
    return {"id": res["id"], "summary": s, "history": {"inputs": [{"id": step.base, "faces": face_rows(res, solid, made), "edges": rows}]}, "created": {"faces": {}, "edges": fresh}}


def face_rows(res, solid, made) -> dict:
    rows = {r["id"]: r for r in (res.get("history") or {}).get("inputs") or []}
    out = {}
    for f, wid in zip(solid.faces, made):
        to = [v for row in ((rows.get(wid) or {}).get("faces") or {}).values() for v in row.get("to") or []]
        have = out.setdefault(str(f.src), {"to": [], "deleted": True})
        have["to"] += [v for v in to if v not in have["to"]]
        have["deleted"] = not have["to"]
    return out


def edge_rows(res, solid, lines, count, corners) -> tuple:
    now = kcall("feat_signatures", {"id": res["id"], "edges": "all"}, work.SHORT)["edges"]
    spots = [(int(i), s["c"], s["l"]) for i, s in now.items()]
    near = reshape.SPOT * max(1.0, solid.size) * 10

    def find(a, b):
        p, q = solid.points[a], solid.points[b]
        mid, size = [(x + y) / 2.0 for x, y in zip(p, q)], math.dist(p, q)
        return next((i for i, c, n in spots if math.dist(c, mid) <= near and abs(n - size) <= near), None)

    sides = {frozenset((loop[i - 1], loop[i])) for f in solid.faces for loop in f.loops for i in range(len(loop))}
    out = {}
    for i, (a, b) in lines.items():
        chain = [(a, b)]
        if frozenset((a, b)) not in sides:
            chain = [(a, m) for m in range(count, len(solid.points)) if frozenset((a, m)) in sides and frozenset((m, b)) in sides]
            chain = [chain[0], (chain[0][1], b)] if chain else []
        to = [v for v in (find(*c) for c in chain) if v is not None]
        out[i] = {"to": to, "deleted": not to}
    old = {v for row in out.values() for v in row["to"]}
    went = [find(*side) for side in sides if side <= corners]
    return out, {str(i): "moved" for i in went if i is not None and i not in old}


register(FeatureType("reshape", "Move Edge", group="direct", needs_body=True, plan=reshape_plan, params=[
    Param("distance", "length", 0.0, label="Distance"),
    Param("direction", "vector", [0, 0, 1], label="Direction"),
    Param("at", "json", None, label="Place on the edges"),
], refs=[RefSlot("edges", "edge", multi=True, required=False, label="Edges"), RefSlot("corners", "vertex", multi=True, required=False, label="Corners"),
         RefSlot("ends", "edge", multi=True, required=False, label="Fold between"), RefSlot("face", "face", required=False, label="Folded face")], roles=("~",)))
