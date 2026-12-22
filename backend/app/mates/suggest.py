import numpy as np

from app.mates import eqs, flex, ops, pick
from app.mates import store as S
from app.mates.eqs import AX, PL, PT

ROUND_GAP = 0.25


def seat_plane(doc, ref):
    if ref.get("edge") is None:
        return None
    from app.assembly import parts
    from app.solid import work

    inst = pick.instance_of(doc, str(ref["comp"]))
    lp = inst.part
    body = next((b for b in lp.bodies if ref.get("body") in (None, b.handle)), None)
    if body is None:
        return None
    wid = parts.shapes(lp, body)
    pair = work.kcall("feat_topology", {"id": wid}, work.SHORT)["adjacency"][int(ref["edge"])]
    for f in pair:
        g = work.kcall("geometry", {"id": wid, "face": int(f)}, work.SHORT)
        if g.get("kind") == "plane":
            return dict(ref, edge=None, face=int(f))
    return None


def clean(ref):
    return {k: v for k, v in ref.items() if v is not None}


def options(doc, a: dict, b: dict) -> list:
    ga, gb = pick.resolve(doc, a), pick.resolve(doc, b)
    ka, kb = ga["kind"], gb["kind"]
    out = []

    def put(kind, label, refs=None, value=None, opt=None, also=()):
        out.append({"kind": kind, "label": label, "refs": refs or [clean(a), clean(b)], "value": value, "opt": opt or {}, "also": list(also)})

    round_a, round_b = ka == AX and ga.get("r"), kb == AX and gb.get("r")
    if ka == PL and kb == PL:
        put("coincident", "Faces together", opt={"align": "anti"})
        put("coincident", "Faces flush", opt={"align": "aligned"})
        put("distance", "Distance", value=0.0, opt={"align": "anti"})
        put("parallel", "Parallel")
        put("perpendicular", "Perpendicular")
        put("angle", "Angle", value=90.0)
    elif round_a and round_b:
        seats = (seat_plane(doc, a), seat_plane(doc, b)) if a.get("edge") is not None and b.get("edge") is not None else (None, None)
        if all(seats):
            put("concentric", "Insert: same axis, faces together", also=[{"kind": "coincident", "refs": [clean(seats[0]), clean(seats[1])], "opt": {"align": "anti"}}])
        put("concentric", "Same axis")
        ra, rb = float(ga["r"]), float(gb["r"])
        if abs(ra - rb) > ROUND_GAP * max(ra, rb):
            put("tangent", "Touching")
        put("parallel", "Parallel")
        put("distance", "Axis distance", value=round(ra + rb, 6))
    elif PL in (ka, kb) and AX in (ka, kb):
        r = ga.get("r") if ka == AX else gb.get("r")
        if r:
            put("tangent", "Touching")
            put("distance", "Axis to face distance", value=round(float(r), 6))
        put("coincident", "Axis in the face")
        put("perpendicular", "Axis square to the face")
        put("parallel", "Axis parallel to the face")
    elif ka == AX and kb == AX:
        put("coincident", "Edges in line")
        put("parallel", "Parallel")
        put("perpendicular", "Perpendicular")
    else:
        put("coincident", "Together" if ka == kb == PT else "Point on it")
        put("distance", "Distance", value=10.0)
    return out


def flipped(opt: dict) -> dict:
    out = dict(opt)
    if out.get("align") in ("anti", "aligned"):
        out["align"] = "aligned" if out["align"] == "anti" else "anti"
    return out


def place(doc, option: dict, commit: bool, label="") -> dict:
    d = doc.drawing
    todo = [option] + list(option.get("also") or [])
    if commit:
        made, moved = [], set()
        for one in todo:
            got = ops.add_mate(doc, one["kind"], one["refs"], one.get("value"), one.get("opt"), label)
            made.append(got["mate"]["id"])
            moved.update(got["moved"])
        model = ops.Model(d)
        return {"mates": made, "moved": sorted(moved), "poses": ops.poses_of(model, moved), "status": got["status"]}
    model = ops.Model(d)
    start = model.net.snapshot()
    for i, one in enumerate(todo):
        geoms = ops.resolve_refs(doc, one["kind"], one["refs"])
        for g in geoms:
            if g.get("comp") is not None and g["comp"] not in model.ids:
                raise S.MateRefused("Component %s is suppressed; unsuppress it first." % g["comp"])
        rec = ops.new_record(d, one["kind"], [dict(r) for r in one["refs"]], geoms, one.get("value"), one.get("opt"), "", 10**9 + i)
        m = ops.to_mate(rec)
        model.net.mates.append(m)
        try:
            model.net.prepare(m)
            saved = ops.weights_for(model, m)
            rep = ops.solve_all(model, "preview", m)
        except eqs.MateError as err:
            raise S.MateRefused(str(err))
        ops.restore_weights(model, saved)
        if not rep.ok:
            raise S.MateRefused("The mates that are there already do not allow this.")
    moved = [c for c in model.changed(start)]
    return {"moved": moved, "poses": ops.poses_of(model, moved)}


def suggest(doc, a: dict, b: dict, choice: int = 0, flip: bool = False, value=None, commit: bool = False, options_only: bool = False) -> dict:
    d = doc.drawing
    if flex.home(d, str(a.get("comp"))) == flex.home(d, str(b.get("comp"))):
        raise S.MateRefused("Both picks move together; pick a face on another component.")
    try:
        found = options(doc, a, b)
    except pick.PickError as err:
        raise S.MateRefused(str(err))
    out = {"options": [{"kind": o["kind"], "label": o["label"], "value": o["value"]} for o in found]}
    if options_only:
        return out
    order = [choice] if choice else list(range(len(found)))
    last = None
    for i in order:
        if not 0 <= i < len(found):
            raise S.MateRefused("There is no such choice.")
        one = dict(found[i])
        if flip:
            one["opt"] = flipped(one["opt"])
            one["also"] = [dict(x, opt=flipped(x["opt"])) for x in one["also"]]
        if value is not None and one["value"] is not None:
            one["value"] = float(value)
        if one["kind"] == "distance" and one["value"] == 0.0 and value is None:
            one["value"] = gap(doc, one["refs"])
        try:
            got = place(doc, one, commit)
        except S.MateRefused as err:
            last = err
            continue
        return {**out, **got, "choice": i, "kind": one["kind"], "value": one["value"]}
    raise last or S.MateRefused("Nothing fits these two faces.")


def gap(doc, refs) -> float:
    model = ops.Model(doc.drawing)
    w = []
    for r in refs:
        side = pick.side_of(pick.resolve(doc, r))
        w.append(eqs.world(side, model.net.pose(side.comp)))
    return round(abs(float((np.asarray(w[1]["p"]) - w[0]["p"]) @ w[0]["d"])), 6)
