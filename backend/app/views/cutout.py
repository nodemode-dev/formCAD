import math

from app.services import kernel
from app.solid import work
from app.solid.work import SolidError
from app.views import model
from app.views.model import ViewError

KEY = "cutouts"
MAX = 12
NEAR = 1e-5


def of(view) -> list:
    return list((view.extra or {}).get(KEY) or [])


def clean(rows) -> list:
    out = []
    for r in rows or []:
        pts = [[float(p[0]), float(p[1])] for p in r.get("polygon") or []]
        if len(pts) < 3:
            raise ViewError("The outline of a broken-out section needs at least three points.")
        area = 0.5 * sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))
        if abs(area) < 1e-9:
            raise ViewError("The outline of a broken-out section encloses no area.")
        depth = float(r.get("depth") or 0.0)
        if not math.isfinite(depth) or depth <= 0.0:
            raise ViewError("Give how deep the broken-out section goes, measured from the front of the model.")
        out.append({"polygon": pts if area > 0 else pts[::-1], "depth": depth})
    if len(out) > MAX:
        raise ViewError("A view holds up to %d broken-out sections." % MAX)
    return out


def inward(matrix, point, *directions):
    if not matrix:
        return (point, *directions)
    rows = [matrix[0:4], matrix[4:8], matrix[8:12]]
    size = sum(rows[i][0] ** 2 for i in range(3))
    moved = [point[i] - rows[i][3] for i in range(3)]

    def back(v, k):
        return [sum(rows[i][j] * v[i] for i in range(3)) / k for j in range(3)]

    return (back(moved, size), *[back(v, math.sqrt(size)) for v in directions])


def front_of(res) -> float:
    b, n = res["model_bbox"], res["frame"]["n"]
    return sum(n[i] * (b[i + 3] if n[i] > 0 else b[i]) for i in range(3))


def mark(rec):
    t = rec.get("t")
    r = lambda v: round(float(v) / NEAR)
    if t == "line":
        return ("line",) + tuple(sorted(((r(rec["a"][0]), r(rec["a"][1])), (r(rec["b"][0]), r(rec["b"][1])))))
    if t in ("circle", "arc"):
        return (t, r(rec["c"][0]), r(rec["c"][1]), r(rec["r"])) + ((r(rec["a0"]), r(rec["a1"])) if t == "arc" else ())
    return None


def apply(params: dict, plain: dict, cutouts: list) -> dict:
    """The view again with a piece taken out of the front of the model inside each outline."""
    fr, origin = plain["frame"], plain["origin"]
    n, x, y = fr["n"], fr["x"], fr["y"]
    front, here = front_of(plain), model.dot(origin, n)
    made, items, kept = [], [], []
    try:
        for k, it in enumerate(params["items"]):
            tools = []
            for c in cutouts:
                floor = [origin[i] + n[i] * (front - c["depth"] - here) for i in range(3)]
                at, nl, xl = inward(it["matrix"], floor, n, x)
                loops = [{"vertices": [[u, v, 0.0] for u, v in c["polygon"]], "outer": True}]
                tool = work.kcall("primitive", {"kind": "extrude", "loops": loops, "plane": {"origin": at, "normal": nl, "xdir": xl}, "height": c["depth"] + 1.0})["id"]
                tools.append(tool)
                made.append(tool)
            got = work.kcall("boolean", {"op": "cut", "base": it["id"], "tools": tools}, work.LONG)
            made.append(got["id"])
            if (got.get("summary") or {}).get("faces"):
                items.append(dict(it, id=got["id"], key="%s cut" % it.get("key", k)))
                kept.append(k)
        if not items:
            raise ViewError("The broken-out section takes the whole model away; make it shallower.")
        res = work.kcall("view_build", {**params, "items": items, "origin": origin}, work.LONG)
        faces = []
        for c in cutouts:
            on = [origin[i] + n[i] * (front - c["depth"] - here) for i in range(3)]
            sec = {"kind": "full", "points": [on, [on[i] + x[i] for i in range(3)]], "pnormal": y, "keep": [-v for v in n]}
            cut = work.kcall("view_build", {**params, "section": sec, "clip": {"polygon": c["polygon"]}, "origin": origin if kernel.does("section-clip") else on, "attribute": False}, work.LONG)
            faces.extend(cut["faces"])
    except SolidError as err:
        raise ViewError("The broken-out section could not be made: %s" % err)
    finally:
        if made:
            try:
                work.kcall("shape_free", {"ids": made}, work.SHORT)
            except SolidError:
                pass
    known = {}
    for recs in plain["classes"].values():
        for rec in recs:
            m = mark(rec)
            if m is not None and rec.get("s"):
                known.setdefault(m, rec["s"])
    for recs in res["classes"].values():
        for rec in recs:
            s = known.get(mark(rec))
            if s is None and rec.get("s") and 0 <= rec["s"][0] < len(kept):
                s = [kept[rec["s"][0]], 0, 0]
            rec.pop("s", None)
            if s is not None:
                rec["s"] = list(s)
    res["faces"] = list(plain["faces"]) + faces
    res["model_bbox"], res["bounds"] = plain["model_bbox"], plain["bounds"]
    res["stats"]["round_trip_ms"] = 0.0
    return res


def put(doc, handle, rows) -> int:
    from app.views import build, ops

    d = doc.drawing
    v = ops.get(d, handle)
    rows = clean(rows)
    if rows and (v.broken or {}).get("breaks"):
        raise ViewError("A view with break lines cannot hold a broken-out section; take the breaks away first.")
    if rows and v.flat:
        raise ViewError("A flat pattern has no inside to show.")
    ent = d.modify(v.handle)
    extra = dict(ent.extra or {})
    extra.pop(KEY, None)
    if rows:
        extra[KEY] = rows
    ent.extra = extra
    build.rebuild(doc, v.handle)
    return v.handle
