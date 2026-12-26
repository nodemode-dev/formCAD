import fnmatch
import math

from app.cmd import ucs
from app.cmd.context import CommandError
from app.cmd.draw_support import pick_entity, pick_point
from app.cmd.registry import command, executes
from app.doc import geom
from app.doc import rename as R

MENU = "Tools > Coordinate System > "
OPTIONS = ["Origin", "Face", "NAmed", "OBject","Previous", "View", "World", "X", "Y", "Z", "ZAxis", "Save", "Restore", "Delete", "?"]
TILTED = "The drawing plane is always level here, so a coordinate system turns about Z only. To draw on a sloping face, pick the face with SKETCHPLANE."
KEEP = 10


def _past(ctx) -> list:
    return ctx.mem.setdefault("ucs_past_" + (ucs.prefix(ctx.doc) or "M"), [])


def _set(ctx, plane, name="", keep=True) -> dict:
    if keep:
        past = _past(ctx)
        info = ucs.info(ctx.doc)
        past.append((ucs.current(ctx.doc), info["name"]))
        del past[:-KEEP]
    ucs.put(ctx.doc, plane, name)
    got = ucs.info(ctx.doc)
    if got["world"]:
        ctx.say("Current UCS name: *WORLD*")
    else:
        ctx.say("Origin %s,%s, X axis at %s." % (ctx.fd(plane.x), ctx.fd(plane.y), ctx.fsweep(plane.angle % math.tau)))
    return got


def _name(ctx) -> str:
    info = ucs.info(ctx.doc)
    return "*WORLD*" if info["world"] else info["name"] or "*NO NAME*"


def _good_name(name) -> str:
    n = str(name or "").strip()
    if not R.valid_name(n) or n.startswith("*"):
        raise CommandError('"%s" is not a valid name for a coordinate system.' % n)
    return n


def save(ctx, name) -> dict:
    n = _good_name(name)
    p = ucs.current(ctx.doc)
    x, y = p.axes()
    old = ctx.d.tables["ucs"].get(n)
    rec = {"name": old["name"] if old else n, "origin": [p.x, p.y, p.z], "x_axis": x, "y_axis": y}
    ctx.d.table_set("ucs", rec)
    ctx.d.set_header(ucs.prefix(ctx.doc) + "UCSNAME", rec["name"])
    ctx.say('Coordinate system "%s" %s.' % (rec["name"], "replaced" if old else "saved"))
    return {"name": rec["name"], "replaced": old is not None}


def restore(ctx, name) -> dict:
    n = str(name or "").strip()
    if n.lower() in ("world", "*world*"):
        return _set(ctx, ucs.WORLD)
    rec = ctx.d.tables["ucs"].get(n)
    if rec is None:
        raise CommandError('Cannot find the coordinate system "%s".' % n)
    plane = ucs.of(rec.get("origin", [0, 0, 0]), rec.get("x_axis", [1, 0, 0]), rec.get("y_axis", [0, 1, 0]))
    if plane is None:
        raise CommandError('"%s" is tilted. %s' % (rec["name"], TILTED))
    return _set(ctx, plane, rec["name"])


def delete(ctx, names) -> dict:
    pats = [p.strip().casefold() for p in (names if isinstance(names, list) else str(names).split(",")) if str(p).strip()]
    gone = [r["name"] for r in ctx.d.tables["ucs"].values() if any(fnmatch.fnmatchcase(r["name"].casefold(), p) for p in pats)]
    if not gone:
        raise CommandError("No matching coordinate systems found.")
    for n in gone:
        ctx.d.table_remove("ucs", n)
        if ucs.info(ctx.doc)["name"].casefold() == n.casefold():
            ctx.d.set_header(ucs.prefix(ctx.doc) + "UCSNAME", "")
    ctx.say("Deleted: %s" % ", ".join(gone))
    return {"deleted": gone}


def listing(ctx, spec="*") -> list:
    pats = [p.strip().casefold() for p in str(spec or "*").split(",") if p.strip()] or ["*"]
    ctx.say("Current UCS name: %s" % _name(ctx))
    rows = []
    for r in sorted(ctx.d.tables["ucs"].values(), key=lambda r: r["name"].casefold()):
        if not any(fnmatch.fnmatchcase(r["name"].casefold(), p) for p in pats):
            continue
        plane = ucs.of(r.get("origin", [0, 0, 0]), r.get("x_axis", [1, 0, 0]), r.get("y_axis", [0, 1, 0]))
        row = {"name": r["name"], "origin": list(r.get("origin", [0, 0, 0])), "angle": math.degrees(plane.angle) if plane else None}
        rows.append(row)
        ctx.say("%s  Origin = %s,%s  %s" % (r["name"], ctx.fd(row["origin"][0]), ctx.fd(row["origin"][1]), "X axis at %s" % ctx.fsweep(plane.angle % math.tau) if plane else "tilted"))
    return rows


def previous(ctx) -> dict:
    past = _past(ctx)
    if not past:
        raise CommandError("No previous coordinate system.")
    plane, name = past.pop()
    return _set(ctx, plane, name, False)


def of_object(ctx, e, pt=None):
    old = ucs.current(ctx.doc)
    if e.kind == "line":
        a, b = e.start, e.end
        if pt and geom.dist(pt, b) < geom.dist(pt, a):
            a, b = b, a
        return ucs.Plane(a[0], a[1], old.z, geom.angle_of(a, b))
    if e.kind in ("arc", "circle"):
        near = pt
        if e.kind == "arc":
            ends = [geom.polar(e.center, e.radius, a) for a in (e.start_angle, e.end_angle)]
            near = min(ends, key=lambda q: geom.dist(q, pt)) if pt else ends[0]
        ang = geom.angle_of(e.center, near) if near and geom.dist(e.center, near) > 1e-12 else old.angle
        return ucs.Plane(e.center[0], e.center[1], old.z, ang)
    if e.kind == "lwpolyline" and len(e.vertices) > 1:
        a, b = e.vertices[0]["p"], e.vertices[1]["p"]
        return ucs.Plane(a[0], a[1], old.z, geom.angle_of(a, b))
    if e.kind in ("text", "mtext", "insert"):
        return ucs.Plane(e.position[0], e.position[1], old.z, float(e.rotation))
    if e.kind == "point":
        return ucs.Plane(e.position[0], e.position[1], old.z, old.angle)
    raise CommandError("A line, arc, circle, polyline, text, block or point can set the coordinate system.")


def _turn(ctx, rad) -> ucs.Plane:
    p = ucs.current(ctx.doc)
    return ucs.Plane(p.x, p.y, p.z, math.remainder(p.angle + rad, math.tau))


@command("ucs", group="view", label="Coordinate System", description="Set the origin and direction in which typed points and angles are read, and save it by name.", menu=MENU + "New")
def ucs_cmd(ctx):
    ctx.say("Current UCS name: %s" % _name(ctx))
    r = yield ctx.point("Specify origin of UCS", OPTIONS, default="World", default_text="World")
    if r.kind == "enter" or (r.kind == "keyword" and r.value == "World"):
        _set(ctx, ucs.WORLD)
        return
    old = ucs.current(ctx.doc)
    if r.kind == "point":
        o = r.value
        z = old.z + (o[2] if len(o) > 2 else 0.0)
        x = yield ctx.point("Specify point on X-axis", base=o, default_text="accept")
        if x.kind != "point":
            _set(ctx, ucs.Plane(o[0], o[1], z, old.angle))
            return
        if geom.dist(o, x.value) < 1e-12:
            raise CommandError("The point must differ from the origin.")
        ang = geom.angle_of(o, x.value)
        y = yield ctx.point("Specify point on the XY plane", base=o, default_text="accept")
        if y.kind == "point" and ucs.Plane(o[0], o[1], 0.0, ang).from_world(y.value)[1] < -1e-12:
            raise CommandError("The Y side lies to the left of the X axis. " + TILTED)
        _set(ctx, ucs.Plane(o[0], o[1], z, ang))
        return
    if r.kind != "keyword":
        return
    k = r.value
    if k == "Origin":
        o = yield ctx.point("Specify new origin point")
        if o.kind == "point":
            _set(ctx, ucs.Plane(o.value[0], o.value[1], old.z + (o.value[2] if len(o.value) > 2 else 0.0), old.angle))
    elif k == "Previous":
        previous(ctx)
    elif k == "View":
        _set(ctx, ucs.Plane(old.x, old.y, old.z, 0.0))
    elif k == "Z":
        a = yield ctx.angle("Specify rotation angle about Z axis", default=math.pi / 2.0, absolute=False)
        if a.kind == "number":
            _set(ctx, _turn(ctx, a.value))
    elif k == "OBject":
        s = yield ctx.entity("Select object to align UCS")
        e = pick_entity(ctx, s.value) if s.kind == "entity" else None
        if e is not None:
            _set(ctx, of_object(ctx, e, pick_point(s.value)))
    elif k in ("X", "Y", "ZAxis", "Face"):
        raise CommandError(TILTED)
    else:
        if k == "NAmed":
            n = yield ctx.keyword("Enter an option", ["Restore", "Save", "Delete", "?"])
            if n.kind != "keyword":
                return
            k = n.value
        if k == "?":
            t = yield ctx.text("Enter UCS name(s) to list", "*")
            listing(ctx, t.value if t.kind == "text" else "*")
            return
        t = yield ctx.text({"Restore": "Enter name of UCS to restore", "Save": "Enter name to save current UCS", "Delete": "Enter UCS name(s) to delete"}[k])
        if t.kind == "text":
            {"Restore": restore, "Save": save, "Delete": delete}[k](ctx, t.value)


@executes("ucs")
def ucs_exec(ctx, args):
    act = str(args.get("action", "")).lower()
    if act in ("save", "restore", "delete"):
        return {"save": save, "restore": restore, "delete": delete}[act](ctx, args.get("name") or args.get("names") or "")
    if act == "previous":
        return previous(ctx)
    if act == "list":
        return {"current": ucs.info(ctx.doc), "named": listing(ctx)}
    if act == "world":
        return _set(ctx, ucs.WORLD)
    if act == "object" or args.get("handle") is not None:
        e = ctx.d.get(int(args.get("handle") or 0))
        if e is None:
            raise CommandError("Give the handle of an object.")
        return _set(ctx, of_object(ctx, e, args.get("point")))
    if "origin" in args or "angle" in args or "x_point" in args:
        old = ucs.current(ctx.doc)
        o = geom.as_pt(args["origin"]) if args.get("origin") is not None else [old.x, old.y, old.z]
        ang = math.radians(float(args["angle"])) if "angle" in args else old.angle
        if args.get("x_point") is not None:
            ang = geom.angle_of(o, geom.as_pt(args["x_point"]))
        ctx.ensure_finite(ang)
        return _set(ctx, ucs.Plane(o[0], o[1], o[2], math.remainder(ang, math.tau)))
    if act:
        raise CommandError("Unknown UCS action %s. Use save, restore, delete, previous, list, world or object, or give origin, angle or x_point." % act)
    return ucs.info(ctx.doc)


@command("ucsman", aliases=("+ucsman", "uc", "dducs"), group="view", label="Named Coordinate Systems", description="List the named coordinate systems and restore one.", menu=MENU + "Named")
def ucsman_cmd(ctx):
    rows = listing(ctx)
    r = yield ctx.word("Enter name of UCS to restore", ["World"], None)
    if r.kind == "keyword":
        _set(ctx, ucs.WORLD)
    elif r.kind == "text":
        restore(ctx, r.value)
    elif not rows:
        ctx.say("Save the current one with UCS, Save.")


@executes("ucsman")
def ucsman_exec(ctx, args):
    if args.get("name"):
        return restore(ctx, args["name"])
    return {"current": ucs.info(ctx.doc), "named": listing(ctx)}


def _plan(ctx) -> dict:
    from app.cmd.commands.settings import _zoom_extents

    _zoom_extents(ctx)
    if abs(ucs.current(ctx.doc).angle) > 1e-12:
        ctx.say("The window shows the whole drawing. The picture itself is not turned; the axes, the grid and Ortho follow the coordinate system.")
    return {"view": dict(ctx.doc.view)}


@command("plan", group="view", label="Plan View", description="Show the whole drawing seen from above, in the current, the world or a named coordinate system.", menu="View > Plan View", undoable=True)
def plan_cmd(ctx):
    r = yield ctx.keyword("Enter an option", ["Current ucs", "Ucs", "World"], "Current ucs")
    if r.kind == "keyword" and r.value == "Ucs":
        n = yield ctx.text("Enter name of UCS")
        if n.kind != "text":
            return
        restore(ctx, n.value)
    elif r.kind == "keyword" and r.value == "World":
        _set(ctx, ucs.WORLD)
    _plan(ctx)


@executes("plan")
def plan_exec(ctx, args):
    if args.get("name"):
        restore(ctx, args["name"])
    elif args.get("world"):
        _set(ctx, ucs.WORLD)
    return _plan(ctx)
