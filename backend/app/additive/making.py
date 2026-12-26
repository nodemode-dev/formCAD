"""Bodies made for printing: threads with a gap, a part cut free of another, pieces that fit the bed, the gap between two bodies."""

import copy
import re

import manifold3d as mf
import numpy as np

from app.additive import planning, service, slicing, splitting, store, threads
from app.additive.jobs import QUIET, AdditiveError
from app.interchange.errors import InterchangeError, Report
from app.meshes import closed, exchange
from app.meshes import store as mesh_store
from app.meshes.core import Mesh, MeshError
from app.meshes.section import frame
from app.solid import work
from app.toolbox import gens

GROW_TRIANGLES = 6000
FAR = 100.0
FINE_THREAD = re.compile(r"^\s*M?\s*(\d+(?:\.\d+)?)\s*[xX]\s*(\d+(?:\.\d+)?)\s*$", re.IGNORECASE)


def solid_of(doc, handle):
    """The body as a closed solid in world millimetres."""
    d = doc.drawing
    e = d.get(int(handle)) if str(handle).lstrip("-").isdigit() else None
    if e is None or e.kind not in service.bodies.KINDS:
        raise AdditiveError("There is no solid or mesh body with the handle %s." % handle)
    name = e.name or "The body"
    if e.kind == "subdbody":
        b = service.bodies.fetch(doc, [e.handle], 1_000_000)[0]
        v, t = b.v, b.t
    else:
        try:
            m = exchange.gather(d, [copy.copy(e)], {"linear": service.FINE_LINEAR, "angular": service.FINE_ANGULAR}, Report())[0]["mesh"]
        except InterchangeError as err:
            raise AdditiveError(str(err))
        v, t = m.v, m.t
    v, t = slicing.weld(v, t)
    out = closed.solid(v, t)
    if out is None or out.volume() <= 0:
        raise AdditiveError("%s is not a closed body. Repair the mesh first." % name)
    return e, out


def put(ctx, solid, name: str, source: dict, like=None):
    d = ctx.d
    m = threads.mesh_of(solid, name.lower())
    body = mesh_store.new_body(d, m, name, source, work.mm(d), False, list(like.rgb or []) if like is not None else None)
    ctx.add(body)
    if like is not None:
        body.layer = like.layer
    return body


def change(ctx, e, solid, name: str, source: dict) -> dict:
    """A mesh takes the new form. A solid stays as it is, hidden, and a mesh takes its place, because a solid cannot hold triangles."""
    d = ctx.d
    if ctx.locked(e):
        raise AdditiveError("%s is on a locked layer." % (e.name or "The body"))
    if e.kind == "meshbody":
        m = threads.mesh_of(solid, name.lower())
        body = d.modify(e.handle)
        off = np.asarray(body.offset or [0.0, 0.0, 0.0], dtype=np.float64) * work.mm(d)
        try:
            mesh_store.fill_body(d, body, Mesh(m.v - off, m.t), {**(body.source or {}), **source}, work.mm(d))
        except MeshError as err:
            raise AdditiveError(str(err))
        body.skin = {}
        return {"handle": body.handle, "replaced": None}
    body = put(ctx, solid, "%s for printing" % (e.name or name), {**source, "from": e.handle}, e)
    d.modify(e.handle).visible = False
    for p in store.header(d)["plates"]:
        if any(it["body"] == e.handle for it in p["items"]):
            store.edit_plate(d, p["id"], {"items": [{**it, "body": body.handle} if it["body"] == e.handle else it for it in p["items"]]})
    return {"handle": body.handle, "replaced": e.handle}


def turned(solid, at_mm, axis):
    try:
        x, y, n = frame(axis)
    except MeshError:
        raise AdditiveError("The axis needs a direction.")
    if n[2] > 1.0 - 1e-12:
        x, y = np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    return solid.transform(np.column_stack([x, y, n, np.asarray(at_mm, dtype=np.float64)]))


def vector(value, what: str, default):
    if value in (None, ""):
        return np.array(default, dtype=np.float64)
    try:
        v = np.array([float(x) for x in value], dtype=np.float64)
    except (TypeError, ValueError):
        raise AdditiveError("%s is three numbers." % what)
    if len(v) == 2:
        v = np.append(v, 0.0)
    if len(v) != 3 or not np.isfinite(v).all():
        raise AdditiveError("%s is three numbers." % what)
    return v


def number(value, what: str):
    if value in (None, ""):
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        raise AdditiveError("%s is a number." % what)
    if not np.isfinite(x):
        raise AdditiveError("%s is a number." % what)
    return x


def sizes_for(kind: str, size: str, d, pitch, length: float) -> dict:
    """Head and nut sizes from the toolbox table; for a typed diameter its general proportions."""
    fine = FINE_THREAD.match(size)
    if fine:
        size, d, pitch = "", float(fine.group(1)), float(fine.group(2))
    raw = {"length": length} if kind != "hex_nut" else {}
    if size:
        raw["size"] = size
    if d is not None:
        raw["d"] = d
    if pitch is not None:
        raw["pitch"] = pitch
    try:
        out = gens.clean(kind, raw)
    except gens.GenError as err:
        raise AdditiveError(str(err))
    if not out.get("pitch"):
        raise AdditiveError("Give the pitch of the thread, or a size such as M8.")
    return out


def thread(ctx, args: dict) -> dict:
    d = ctx.d
    mm = work.mm(d)
    kind = str(args.get("kind") or "pair").lower().replace(" ", "_")
    if kind not in threads.KINDS + ("hole",):
        raise AdditiveError("The kind is rod, hex_screw, socket_screw, nut, pair or hole.")
    size = str(args.get("size") or "").strip()
    dia, pitch = number(args.get("diameter"), "The diameter"), number(args.get("pitch"), "The pitch")
    if not size and dia is None:
        raise AdditiveError("Give a size such as M8, or a diameter and a pitch.")
    hand = str(args.get("hand") or "right").lower()
    mate = str(args.get("mate") or "printed").lower()
    if mate not in ("printed", "metal"):
        raise AdditiveError("The other part is printed or metal.")
    gap = number(args.get("gap"), "The gap")
    gap = planning.play(d)["thread"] if gap is None else gap
    # Two printed parts share the gap; against a metal part the printed one gives all of it.
    own = gap / 2.0 if mate == "printed" or kind == "pair" else gap
    at = vector(args.get("at"), "The place", (0, 0, 0)) * mm
    axis = vector(args.get("axis"), "The axis", (0, 0, 1))
    length = number(args.get("length"), "The length")
    if kind == "hole":
        return thread_hole(ctx, args, sizes_for("hex_nut", size, dia, pitch, 20.0), own, gap, at, axis, length, hand)
    length = 20.0 if length is None else length
    made, notes = [], []
    screw = "hex_screw" if kind == "pair" else kind
    sz = sizes_for("hex_nut" if kind in ("rod", "nut") else screw, size, dia, pitch, length)
    label = size.upper() if size else "%g x %g" % (sz["d"], sz["pitch"])
    todo = [(screw, sz, at)]
    if kind == "pair":
        nut = sizes_for("hex_nut", size, dia, pitch, length)
        nut["pitch"] = sz["pitch"]
        x, _y, _n = frame(axis) if abs(axis[0]) + abs(axis[1]) > 1e-9 else (np.array([1.0, 0.0, 0.0]), None, None)
        todo.append(("nut", nut, at + x * (sz["across_flats"] + nut["across_flats"])))
    names = {"rod": "Threaded rod", "hex_screw": "Screw", "socket_screw": "Screw", "nut": "Nut"}
    for k, s, where in todo:
        solid = threads.make(k, s["d"], s["pitch"], length, own, s, hand)
        low = solid.bounding_box()[2]
        body = put(ctx, turned(solid.translate((0.0, 0.0, -low)), where, axis), "%s %s" % (names[k], label), {"op": "thread", "kind": k, "size": size, "d": s["d"], "pitch": s["pitch"], "length": length, "gap": gap, "mate": mate, "hand": hand})
        made.append(body.handle)
    return {"handles": made, "size": label, "diameter_mm": sz["d"], "pitch_mm": sz["pitch"], "gap_mm": gap, "gap_on_each_part_mm": own, "notes": notes}


def thread_hole(ctx, args: dict, sz: dict, own: float, gap: float, at, axis, depth, hand: str) -> dict:
    target = args.get("body")
    if target in (None, ""):
        raise AdditiveError("Give body, the part that gets the threaded hole.")
    e, base = solid_of(ctx.doc, target)
    n = axis / max(float(np.linalg.norm(axis)), 1e-30)
    b = np.array(base.bounding_box())
    corners = np.array([[b[x], b[y], b[z]] for x in (0, 3) for y in (1, 4) for z in (2, 5)])
    through = depth is None
    if through:
        depth = float(((at - corners) @ n).max())
        if depth <= 1e-6:
            raise AdditiveError("The hole starts outside the part. Its axis points out of the part, from the bottom of the hole to the opening.")
    threads.check(sz["d"], sz["pitch"], depth, own, hand)
    tool = turned(threads.hole(sz["d"], sz["pitch"], depth, own, hand, through), at, axis)
    out = base - tool
    if out.is_empty() or out.volume() >= base.volume() - 1e-6:
        raise AdditiveError("The hole does not meet the part, so nothing was cut. Check the place and the axis.")
    if len(out.decompose()) > len(base.decompose()):
        raise AdditiveError("The hole would cut the part in two. Use a smaller size or another place.")
    got = change(ctx, e, out, "Part", {"op": "threadhole", "d": sz["d"], "pitch": sz["pitch"], "gap": gap, "hand": hand})
    return {**got, "handles": [got["handle"]], "diameter_mm": sz["d"], "pitch_mm": sz["pitch"], "depth_mm": round(depth, 4), "gap_mm": gap, "gap_on_each_part_mm": own, "removed_mm3": round(base.volume() - out.volume(), 3)}


def grown(solid, gap: float):
    if gap <= 1e-9:
        return solid
    if solid.num_tri() > GROW_TRIANGLES // 2:
        solid = solid.simplify(gap / 20.0)
    if solid.num_tri() > GROW_TRIANGLES:
        raise AdditiveError("The inner part has %d triangles; a gap can be made around at most %d. Reduce its mesh first." % (solid.num_tri(), GROW_TRIANGLES))
    out = solid.minkowski_sum(mf.Manifold.sphere(gap, 32 if solid.num_tri() <= 300 else 16))
    if out.status() != mf.Error.NoError or out.is_empty():
        raise AdditiveError("The gap around the inner part could not be made.")
    return out


def fit(ctx, body, tool, gap=None) -> dict:
    """Cut the room for one part out of another, larger by the gap on every side."""
    if str(body) == str(tool):
        raise AdditiveError("Give two different parts.")
    gap = number(gap, "The gap")
    gap = planning.play(ctx.d)["parts"] if gap is None else gap
    if not 0.0 <= gap <= planning.MAX_PLAY:
        raise AdditiveError("The gap on each side is between 0 and %g mm." % planning.MAX_PLAY)
    e, base = solid_of(ctx.doc, body)
    _e2, inner = solid_of(ctx.doc, tool)
    out = base - grown(inner, gap)
    if out.is_empty():
        raise AdditiveError("Nothing of the outer part would be left.")
    if out.volume() >= base.volume() - 1e-6:
        raise AdditiveError("The parts are already further apart than the gap, so nothing was cut.")
    pieces = len(out.decompose())
    got = change(ctx, e, out, "Part", {"op": "fit", "tool": int(tool), "gap": gap})
    return {**got, "gap_mm": gap, "measured_gap_mm": round(float(out.min_gap(inner, max(gap * 4.0, 1.0))), 4), "removed_mm3": round(base.volume() - out.volume(), 3), "pieces": pieces}


def between(doc, a, b) -> dict:
    if str(a) == str(b):
        raise AdditiveError("Give two different parts.")
    ea, sa = solid_of(doc, a)
    eb, sb = solid_of(doc, b)
    shared = (sa ^ sb).volume()
    got = 0.0 if shared > 1e-6 else float(sa.min_gap(sb, FAR))
    return {"parts": [ea.name, eb.name], "gap_mm": round(got, 4), "overlap_mm3": round(shared, 4), "further_than": FAR if got >= FAR - 1e-9 else None}


def split(ctx, body, bed, max_height: float, pins: bool = True, pin_d: float = 5.0, pin_depth: float = 8.0, gap=None, planes=None, act=QUIET) -> dict:
    d = ctx.d
    e, solid = solid_of(ctx.doc, body)
    if ctx.locked(e):
        raise AdditiveError("%s is on a locked layer." % (e.name or "The body"))
    gap = number(gap, "The gap")
    gap = planning.play(d)["parts"] if gap is None else gap
    b = solid.bounding_box()
    lo, hi = np.array(b[:3]), np.array(b[3:])
    if planes:
        cuts = []
        for row in planes:
            try:
                axis, at = splitting.AXES.index(str(row[0]).lower()), float(row[1]) * work.mm(d)
            except (TypeError, ValueError, IndexError, KeyError):
                raise AdditiveError('A cut reads like ["x", 120].')
            if not lo[axis] + 1e-6 < at < hi[axis] - 1e-6:
                raise AdditiveError("The cut at %s %g misses the part." % (row[0], float(row[1])))
            cuts.append((axis, at))
    else:
        cuts = splitting.planes_for(lo, hi, splitting.spans(hi - lo, bed, max_height))
    out = splitting.split(solid, cuts, pins, pin_d, pin_depth, gap, act)
    name = e.name or "Part"
    source = {"op": "split", "from": e.handle}
    handles = [put(ctx, p, "%s %d" % (name, k + 1), source, e).handle for k, p in enumerate(out["pieces"])]
    pin_handles = []
    if out["pin"] is not None:
        wide = float(pin_d) * 2.0
        for k in range(out["pins"]):
            where = (float(lo[0]) + pin_d / 2 + wide * k, float(lo[1]) - wide, float(lo[2]))
            pin_handles.append(put(ctx, out["pin"].translate(where), "%s pin %d" % (name, k + 1), {"op": "pin", "d": pin_d}, e).handle)
    d.modify(e.handle).visible = False
    plates = planning.replace_on_plates(ctx.doc, d, e.handle, handles + pin_handles, ctx.runner)
    sizes = [[round(float(q.bounding_box()[k + 3] - q.bounding_box()[k]), 3) for k in range(3)] for q in out["pieces"]]
    return {"pieces": handles, "pins": pin_handles, "hidden": e.handle, "cuts": [[splitting.AXES[k], round(a / work.mm(d), 6)] for k, a in cuts], "cuts_without_pins": out["bare"] if pins else [], "sizes_mm": sizes, "gap_mm": gap, "plates": plates}
