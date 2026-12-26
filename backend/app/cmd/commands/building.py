from app.building import massing, params, placing, rooms
from app.building import model as M
from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


def _h(ctx) -> dict:
    from app.bim import store as bstore

    if not bstore.is_bim(ctx.d):
        bstore.ensure(ctx.d)
    return M.ensure(ctx.d)


def _run(ctx, fn):
    h = _h(ctx)
    try:
        out = fn(h)
        said = M.save(ctx.d, h)
    except (M.BuildingError, KeyError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    for line in said:
        ctx.say(line)
    return out


def _active(ctx, h: dict) -> str:
    sid = str(ctx.d.header.get("BSTOREY") or "")
    return sid if any(s["id"] == sid for s in h["storeys"]) else h["storeys"][0]["id"]


def _xy(p) -> list:
    return [float(p[0]), float(p[1])]


def _points(ctx, first_msg: str, next_msg: str, closed: bool):
    first = yield ctx.point(first_msg)
    if first.kind != "point":
        return None
    pts = [_xy(first.value)]
    while True:
        r = yield ctx.point(next_msg, ["Undo"] + (["Close"] if closed and len(pts) >= 3 else []), base=first.value)
        if r.kind == "enter" or (r.kind == "keyword" and r.value == "Close"):
            return pts
        if r.kind == "keyword" and r.value == "Undo":
            if len(pts) > 1:
                pts.pop()
            continue
        if r.kind != "point":
            return None
        pts.append(_xy(r.value))


def _add(ctx, raw: dict) -> dict:
    def go(h):
        raw.setdefault("storey", _active(ctx, h))
        params.check(raw.get("kind"), raw)
        return M.add(h, placing.resolve(h, raw))

    e = _run(ctx, go)
    ctx.say("%s %s added on %s." % (e["kind"].capitalize(), e["id"], e["storey"]))
    if e["kind"] == "stair":
        from app.building import stairrules

        for line in stairrules.steps(_h(ctx), e):
            ctx.say(line)
    return e


@command("bstorey", group=GROUP, label="Building Storey", description="Add a storey to the building, or make one the storey new elements go on.", menu="BIM > Storey")
def bstorey(ctx):
    h = _h(ctx)
    names = ", ".join("%s %s at %g" % (s["id"], s["name"], s["elevation"]) for s in h["storeys"])
    ctx.say("Storeys: %s." % names)
    r = yield ctx.keyword("Storey option", ["Add", "Set"], "Add")
    if r.kind == "keyword" and r.value == "Set":
        t = yield ctx.text("Enter the storey id to place new elements on")
        if t.kind == "text":
            M.storey(h, t.value.strip())
            ctx.d.set_header("BSTOREY", t.value.strip())
            ctx.say("New elements go on %s." % t.value.strip())
        return
    name = yield ctx.text("Enter the storey name")
    if name.kind != "text":
        return
    height = yield ctx.distance("Specify the storey height", default=3000.0, positive=True)
    hv = float(height.value) if height.kind in ("distance", "number") else 3000.0
    s = _run(ctx, lambda hh: M.add_storey(hh, name.value, None, hv))
    ctx.say("Storey %s at %g mm." % (s["id"], s["elevation"]))


@executes("bstorey")
def bstorey_exec(ctx, args):
    if args.get("set"):
        h = _h(ctx)
        M.storey(h, str(args["set"]))
        ctx.d.set_header("BSTOREY", str(args["set"]))
        return {"active": str(args["set"])}
    return _run(ctx, lambda h: M.add_storey(h, str(args.get("name") or ""), args.get("elevation"), args.get("height", 3000.0)))


@command("bgrid", group=GROUP, label="Building Grid Line", description="Add a structural grid line along x or y.", menu="BIM > Grid Line")
def bgrid(ctx):
    axis = yield ctx.keyword("Grid line runs along", ["X", "Y"], "X")
    if axis.kind != "keyword":
        return
    name = yield ctx.text("Enter the grid label")
    off = yield ctx.distance("Specify the offset of the line", default=0.0)
    if off.kind not in ("distance", "number"):
        return
    g = _run(ctx, lambda h: M.add_grid(h, name.value if name.kind == "text" else "", axis.value.lower(), float(off.value)))
    ctx.say("Grid line %s at %g." % (g["name"], g["offset"]))


@executes("bgrid")
def bgrid_exec(ctx, args):
    return _run(ctx, lambda h: M.add_grid(h, str(args.get("name") or ""), str(args.get("axis") or "x"), args.get("offset", 0.0), args.get("start"), args.get("end")))


@command("bwall", group=GROUP, label="Building Wall", description="Draw walls through points on the active storey; each segment is one wall.", menu="BIM > Wall")
def bwall(ctx):
    t = yield ctx.distance("Specify the wall thickness", default=200.0, positive=True)
    thick = float(t.value) if t.kind in ("distance", "number") else 200.0
    ext = yield ctx.yesno("Are these external walls", "Yes")
    external = ext.kind == "keyword" and ext.value == "Yes"
    pts = yield from _points(ctx, "Specify the start of the wall", "Specify the next point", True)
    if not pts or len(pts) < 2:
        return
    closed = len(pts) >= 3
    segs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if closed else [])
    for a, b in segs:
        _add(ctx, {"kind": "wall", "start": a, "end": b, "thickness": thick, "external": external})


@executes("bwall")
def bwall_exec(ctx, args):
    return _add(ctx, dict(args, kind="wall"))


@command("bslab", group=GROUP, label="Building Slab", description="Draw a floor slab by its outline on the active storey.", menu="BIM > Slab")
def bslab(ctx):
    pts = yield from _points(ctx, "Specify the first corner of the slab", "Specify the next corner", True)
    if pts and len(pts) >= 3:
        _add(ctx, {"kind": "slab", "outline": pts})


@executes("bslab")
def bslab_exec(ctx, args):
    return _add(ctx, dict(args, kind="slab"))


@command("broof", group=GROUP, label="Building Roof", description="Draw a roof by its outline: flat, single slope or hipped.", menu="BIM > Roof")
def broof(ctx):
    k = yield ctx.keyword("Roof shape", ["Flat", "Single", "Hip"], "Hip")
    shape = k.value.lower() if k.kind == "keyword" else "hip"
    slope = 0.0
    if shape != "flat":
        s = yield ctx.number("Enter the roof slope in degrees", default=30.0, positive=True)
        slope = float(s.value) if s.kind == "number" else 30.0
    pts = yield from _points(ctx, "Specify the first corner of the roof", "Specify the next corner", True)
    if pts and len(pts) >= 3:
        _add(ctx, {"kind": "roof", "roof": shape, "slope": slope, "outline": pts})


@executes("broof")
def broof_exec(ctx, args):
    return _add(ctx, dict(args, kind="roof"))


@command("bcolumn", group=GROUP, label="Building Column", description="Place columns at points or grid intersections on the active storey.", menu="BIM > Column")
def bcolumn(ctx):
    while True:
        p = yield ctx.point("Specify the column position")
        if p.kind != "point":
            return
        _add(ctx, {"kind": "column", "at": _xy(p.value)})


@executes("bcolumn")
def bcolumn_exec(ctx, args):
    a = dict(args, kind="column")
    if a.get("grid"):
        x, y = a.pop("grid")
        a["at"] = M.grid_point(_h(ctx), str(x), str(y))
    return _add(ctx, a)


@command("bbeam", group=GROUP, label="Building Beam", description="Place a beam between two points; its top sits at the given height above the storey.", menu="BIM > Beam")
def bbeam(ctx):
    a = yield ctx.point("Specify the start of the beam")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify the end of the beam", base=a.value)
    if b.kind == "point":
        _add(ctx, {"kind": "beam", "start": _xy(a.value), "end": _xy(b.value)})


@executes("bbeam")
def bbeam_exec(ctx, args):
    return _add(ctx, dict(args, kind="beam"))


@command("bstair", group=GROUP, label="Building Stair", description="Place a straight, quarter-turn, half-turn or spiral stair from a start point along a direction.", menu="BIM > Stair")
def bstair(ctx):
    a = yield ctx.point("Specify the foot of the stair")
    if a.kind != "point":
        return
    d = yield ctx.angle("Specify the direction of the stair", base=a.value, default=0.0)
    import math

    ang = math.degrees(float(d.value)) if d.kind in ("angle", "number") else 0.0
    s = yield ctx.keyword("Stair shape [Straight/L/U/Spiral]", ["Straight", "L", "U", "Spiral"], "Straight")
    shape = str(s.value).lower() if s.kind == "keyword" else "straight"
    raw = {"kind": "stair", "start": _xy(a.value), "direction": ang, "shape": shape}
    if shape != "straight":
        t = yield ctx.keyword("Turn [Left/Right]", ["Left", "Right"], "Left")
        raw["turn"] = str(t.value).lower() if t.kind == "keyword" else "left"
    _add(ctx, raw)


@executes("bstair")
def bstair_exec(ctx, args):
    return _add(ctx, dict(args, kind="stair"))


@command("brailing", group=GROUP, label="Building Railing", description="Draw a railing along points.", menu="BIM > Railing")
def brailing(ctx):
    pts = yield from _points(ctx, "Specify the start of the railing", "Specify the next point", False)
    if pts and len(pts) >= 2:
        _add(ctx, {"kind": "railing", "path": pts})


@executes("brailing")
def brailing_exec(ctx, args):
    return _add(ctx, dict(args, kind="railing"))


@command("bcurtain", group=GROUP, label="Building Curtain Wall", description="Draw a curtain wall between two points with a grid of mullions and panels.", menu="BIM > Curtain Wall")
def bcurtain(ctx):
    a = yield ctx.point("Specify the start of the curtain wall")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify the end of the curtain wall", base=a.value)
    if b.kind == "point":
        _add(ctx, {"kind": "curtain", "start": _xy(a.value), "end": _xy(b.value)})


@executes("bcurtain")
def bcurtain_exec(ctx, args):
    return _add(ctx, dict(args, kind="curtain"))


def _hosted(kind: str):
    def interactive(ctx):
        t = yield ctx.text("Enter the id of the wall that holds the %s" % kind)
        if t.kind != "text":
            return
        d = yield ctx.distance("Specify the distance of its centre from the wall start", positive=True)
        raw = {"kind": kind, "host": t.value.strip()}
        if d.kind in ("distance", "number"):
            raw["at"] = float(d.value)
        _add(ctx, raw)

    return interactive


command("bdoor", group=GROUP, label="Building Door", description="Place a door in a wall; it cuts its opening.", menu="BIM > Door")(_hosted("door"))
command("bwindow", group=GROUP, label="Building Window", description="Place a window in a wall at a sill height; it cuts its opening.", menu="BIM > Window")(_hosted("window"))


@executes("bdoor")
def bdoor_exec(ctx, args):
    return _add(ctx, dict(args, kind="door"))


@executes("bwindow")
def bwindow_exec(ctx, args):
    return _add(ctx, dict(args, kind="window"))


@command("bspaces", group=GROUP, label="Building Spaces From Walls", description="Find the rooms enclosed by walls on the active storey and add a space for each.", menu="BIM > Spaces From Walls")
def bspaces(ctx):
    made = _run(ctx, lambda h: rooms.make_spaces(h, _active(ctx, h)))
    ctx.say("%d spaces added: %s." % (len(made), ", ".join(e["name"] for e in made) or "none"))


@executes("bspaces")
def bspaces_exec(ctx, args):
    made = _run(ctx, lambda h: rooms.make_spaces(h, str(args.get("storey") or _active(ctx, h)), str(args.get("prefix") or "")))
    return {"spaces": [{"id": e["id"], "name": e["name"], **rooms.measure(_h(ctx), e)} for e in made]}


@command("bspace", group=GROUP, label="Building Space", description="Draw a named space by its outline.", menu="BIM > Space")
def bspace(ctx):
    name = yield ctx.text("Enter the space name")
    if name.kind != "text" or not name.value.strip():
        return
    pts = yield from _points(ctx, "Specify the first corner of the space", "Specify the next corner", True)
    if pts and len(pts) >= 3:
        _add(ctx, {"kind": "space", "name": name.value.strip(), "outline": pts})


@executes("bspace")
def bspace_exec(ctx, args):
    return _add(ctx, dict(args, kind="space"))


@command("bmass", group=GROUP, label="Building Mass From Programme", description="Make a massing block sized from a room programme of names and areas.", menu="BIM > Mass From Programme", repeatable=False)
def bmass(ctx):
    t = yield ctx.text("Enter rooms as name=area pairs separated by semicolons (square metres)")
    if t.kind != "text":
        return
    prog = []
    for part in t.value.split(";"):
        if "=" in part:
            n, a = part.split("=", 1)
            prog.append({"name": n.strip(), "area": float(a)})
    s = yield ctx.number("Enter the number of storeys", default=3, integer=True, positive=True)
    p = yield ctx.point("Specify the corner of the mass")
    e = _run(ctx, lambda h: massing.from_programme(h, prog, int(s.value) if s.kind in ("int", "number") else 3, _xy(p.value) if p.kind == "point" else (0, 0), storey=_active(ctx, h)))
    ctx.say("Mass %s added." % e["id"])


@executes("bmass")
def bmass_exec(ctx, args):
    return _run(ctx, lambda h: massing.from_programme(h, args.get("programme") or [], args.get("storeys", 3), args.get("at") or (0, 0), args.get("ratio", 1.5), str(args.get("storey") or "")))


@command("bmassbuild", group=GROUP, label="Building From Mass", description="Turn a mass into storeys, external walls, slabs and a roof.", menu="BIM > Building From Mass")
def bmassbuild(ctx):
    t = yield ctx.text("Enter the id of the mass")
    if t.kind == "text":
        made = _run(ctx, lambda h: massing.to_building(h, t.value.strip()))
        ctx.say("%d walls, %d slabs and a roof made." % (len(made["walls"]), len(made["slabs"])))


@executes("bmassbuild")
def bmassbuild_exec(ctx, args):
    return _run(ctx, lambda h: massing.to_building(h, str(args.get("mass") or ""), args.get("wall_thickness", 300.0), args.get("slab_thickness", 250.0), str(args.get("roof") or "flat")))


@command("boption", group=GROUP, label="Building Design Option", description="Make one design option of a set the one shown and exported.", menu="BIM > Design Option")
def boption(ctx):
    h = _h(ctx)
    ctx.say("Option sets: %s." % "; ".join("%s: %s (active %s)" % (k, ", ".join(v), h["options"]["active"].get(k)) for k, v in h["options"]["sets"].items()) or "none")
    s = yield ctx.text("Enter the option set")
    n = yield ctx.text("Enter the option to show")
    if s.kind == "text" and n.kind == "text":
        _run(ctx, lambda hh: M.set_option(hh, s.value.strip(), n.value.strip()))


@executes("boption")
def boption_exec(ctx, args):
    return _run(ctx, lambda h: M.set_option(h, str(args.get("set") or ""), str(args.get("name") or "")))


@command("bobject", group=GROUP, label="Building Object", description="Place a parametric object from the library (a node graph) at a point.", menu="BIM > Object")
def bobject(ctx):
    t = yield ctx.word("Enter the object name", ["table", "cabinet", "bed"])
    if t.kind not in ("text", "keyword"):
        return
    while True:
        p = yield ctx.point("Specify the position of the object")
        if p.kind != "point":
            return
        _add(ctx, {"kind": "object", "definition": t.value.strip().lower(), "at": _xy(p.value)})


@executes("bobject")
def bobject_exec(ctx, args):
    return _add(ctx, dict(args, kind="object"))


@command("bstatus", group=GROUP, label="Building Renovation Status", description="Set the renovation status of elements: new, existing, demolish or temporary.", menu="BIM > Renovation Status")
def bstatus(ctx):
    t = yield ctx.text("Enter element ids separated by spaces")
    k = yield ctx.keyword("Status", ["New", "Existing", "Demolish", "Temporary"], "Existing")
    if t.kind == "text" and k.kind == "keyword":
        for eid in t.value.split():
            _run(ctx, lambda h, eid=eid: M.edit(h, eid, {"status": k.value.lower()}))


@executes("bstatus")
def bstatus_exec(ctx, args):
    return [_run(ctx, lambda h, eid=eid: M.edit(h, eid, {"status": str(args.get("status") or "new")}))["id"] for eid in args.get("ids") or []]


@command("bclassify", group=GROUP, label="Building Classification", description="Give elements a classification code, such as a Uniclass or OmniClass reference.", menu="BIM > Classification")
def bclassify(ctx):
    t = yield ctx.text("Enter element ids separated by spaces")
    c = yield ctx.text("Enter the classification code")
    s = yield ctx.word("Enter the classification system", ["Uniclass", "OmniClass"], "Uniclass")
    if t.kind == "text" and c.kind == "text":
        system = "OmniClass" if s.kind in ("text", "keyword") and s.value.lower().startswith("omni") else "Uniclass 2015"
        for eid in t.value.split():
            _run(ctx, lambda h, eid=eid: M.edit(h, eid, {"classification": {"system": system, "code": c.value.strip(), "title": ""}}))


@executes("bclassify")
def bclassify_exec(ctx, args):
    cls = {"system": args.get("system") or "Uniclass 2015", "code": args.get("code"), "title": args.get("title") or ""}
    return [_run(ctx, lambda h, eid=eid: M.edit(h, eid, {"classification": cls}))["id"] for eid in args.get("ids") or []]


@command("bexport", group=GROUP, label="Export Building IFC", description="Write the building as an IFC file through the BIM worker.", menu="BIM > Export IFC", undoable=False)
def bexport(ctx):
    t = yield ctx.text("Enter the IFC file to write")
    if t.kind != "text":
        return
    out = bexport_exec(ctx, {"path": t.value.strip()})
    ctx.say("Wrote %s: %d elements, %d openings, %s." % (out["path"], out["elements"], out["openings"], out["mvd"]))
    for line in [out.get("note"), *(out.get("notes") or [])]:
        if line:
            ctx.say(line)


@executes("bexport")
def bexport_exec(ctx, args):
    from app.building import export, identity
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked
    from app.services import bim

    try:
        target = checked(str(args.get("path") or ""), (".ifc", ".ifczip"), ".ifc")
    except OutputRefused as err:
        raise CommandError(str(err))
    why = barred.path_refusal(target, ctx.runner)
    if why:
        raise CommandError(why)
    h = _h(ctx)
    try:
        return export.write(export.payload(h, target, str(args.get("schema") or "IFC4"), str(args.get("mvd") or "reference"), str(args.get("mapping") or ""), key=identity.of(ctx.d)))
    except (bim.BimError, KeyError, M.BuildingError) as err:
        raise CommandError(str(err))
