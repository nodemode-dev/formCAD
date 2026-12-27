import os

from app.cmd import barred
from app.cmd.commands.part import add_from, brief, find_feature, sketch_feature
from app.cmd.commands.surfaces import ask_style
from app.cmd.context import CommandError, CommandUndone
from app.cmd.registry import command, executes
from app.param import store as S
from app.part import carry, direct, openings, outlines, store, tree
from app.part.registry import PartError
from app.render import looks
from app.solid.work import SolidError

GROUP = "solids"
FAILURES = (PartError, S.ParamError, SolidError, ValueError, KeyError)


def run(fn, *a, **k):
    try:
        return fn(*a, **k)
    except FAILURES as err:
        raise CommandUndone(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))


def tell(ctx, out):
    ctx.say(brief(out)["message"] if "label" in out and "state" in out else out.get("message") or "Done.")
    return {k: v for k, v in out.items() if k != "report"}


def many(v) -> list:
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def picked(ctx, args, kind) -> tuple:
    body = args.get("body", args.get("handle"))
    pids = many(args.get(kind + "s", args.get(kind)))
    if body is None:
        sub = [r for r in ctx.doc.subselection.get(kind + "s") or [] if r.get("body") is not None]
        if sub:
            body = sub[0]["body"]
            pids = [r[kind] for r in sub if r["body"] == body]
    if body is None:
        for h in many(args.get("handles")) or ctx.runner.current_selection():
            e = ctx.d.get(int(h))
            if e is not None and e.kind == "solidbody":
                body = e.handle
                break
    if body is None:
        raise CommandError("Select %s in the 3D view first, or give body and %ss." % ("a face" if kind == "face" else "an edge", kind))
    if not pids:
        raise CommandError("Select %s in the 3D view first." % ("a face" if kind == "face" else "an edge"))
    return int(body), [int(p) for p in pids]


def bodies(ctx, args, kinds=("solidbody",)) -> list:
    got = [int(h) for h in many(args.get("handles", args.get("bodies")))]
    if not got:
        got = list(ctx.runner.current_selection())
        for r in (ctx.doc.subselection.get("faces") or []) + (ctx.doc.subselection.get("edges") or []):
            if r.get("body") is not None and int(r["body"]) not in got:
                got.append(int(r["body"]))
    got = [h for h in got if ctx.d.get(h) is not None and ctx.d.get(h).kind in kinds]
    if not got:
        raise CommandError("Select the bodies first.")
    return got


def ask_bodies(ctx, msg):
    now = [h for h in ctx.runner.current_selection() if ctx.d.get(h) is not None and ctx.d.get(h).kind == "solidbody"]
    if now:
        return now
    r = yield ctx.select(msg)
    return [int(h) for h in r.value] if r.kind == "selection" else []


def ask_number(ctx, msg, default=None):
    r = yield ctx.number(msg, default=default)
    if r.kind == "number":
        return float(r.value)
    return float(default) if default is not None and r.kind in ("enter", "none") else None


@command("pushpull", aliases=("pp", "presspull"), group=GROUP, label="Push Pull", description="Move a flat face straight out or in, or change the radius of a cylindrical face, as one feature that can be edited later. Works on imported solids.", menu="Modify > Push Pull")
def pushpull(ctx):
    body, faces = picked(ctx, {}, "face")
    d = yield from ask_number(ctx, "Distance (negative pushes in)")
    if d is not None:
        pushpull_exec(ctx, {"body": body, "faces": faces, "distance": d})


@executes("pushpull")
def pushpull_exec(ctx, args):
    body, faces = picked(ctx, args, "face")
    if args.get("radius") is not None:
        return tell(ctx, run(direct.set_radius, ctx.doc, body, faces[0], args["radius"]))
    mode = str(args.get("result") or "same").lower()
    if mode in ("new", "add", "cut"):
        out = run(direct.pull, ctx.doc, args.get("at"), args.get("distance", 0), None, {"body": body, "face": faces[0]}, mode)
        return tell(ctx, out)
    return tell(ctx, run(direct.push, ctx.doc, body, faces, args.get("distance", 0), "follow" if args.get("follow") else "straight", args.get("merge", True)))


@command("offsetface", group=GROUP, label="Offset Face", description="Move a face out or in by a distance while the faces beside it stretch or shrink to meet it.", menu="Modify > Offset Face")
def offsetface(ctx):
    body, faces = picked(ctx, {}, "face")
    d = yield from ask_number(ctx, "Offset distance (negative moves in)")
    if d is not None:
        offsetface_exec(ctx, {"body": body, "faces": faces, "distance": d})


@executes("offsetface")
def offsetface_exec(ctx, args):
    body, faces = picked(ctx, args, "face")
    return tell(ctx, run(direct.push, ctx.doc, body, faces, args.get("distance", 0), "follow", args.get("merge", True)))


@command("moveface", group=GROUP, label="Move Face", description="Move faces by a distance in x, y and z: a hole, a boss or a pocket goes with them, a single flat face moves out or in.", menu="Modify > Move Face")
def moveface(ctx):
    body, faces = picked(ctx, {}, "face")
    a = yield ctx.point("Specify base point")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify second point", base=a.value)
    if b.kind != "point":
        return
    p, q = [list(map(float, v)) + [0.0] * (3 - len(v)) for v in (a.value, b.value)]
    moveface_exec(ctx, {"body": body, "faces": faces, "translate": [q[i] - p[i] for i in range(3)]})


@executes("moveface")
def moveface_exec(ctx, args):
    body, faces = picked(ctx, args, "face")
    return tell(ctx, run(direct.move_faces, ctx.doc, body, faces, args.get("translate"), args.get("rotate")))


@command("deleteface", group=GROUP, label="Delete Face", description="Remove faces and close the gap by stretching their neighbours.", menu="Modify > Delete Face")
def deleteface(ctx):
    deleteface_exec(ctx, {})
    yield from ()


@executes("deleteface")
def deleteface_exec(ctx, args):
    body, faces = picked(ctx, args, "face")
    return tell(ctx, run(direct.delete_faces, ctx.doc, body, faces, str(args.get("mode") or "heal")))


@command("roundedge", group=GROUP, label="Round Edge", description="Round or chamfer edges of any solid, as a feature.", menu="Modify > Round Edge")
def roundedge(ctx):
    body, edges = picked(ctx, {}, "edge")
    kind = yield from ask_style(ctx, "Round or chamfer", ["Round", "Chamfer"], "Round")
    if kind is None:
        return
    s = yield from ask_number(ctx, "Radius" if kind == "Round" else "Distance")
    if s is not None:
        roundedge_exec(ctx, {"body": body, "edges": edges, "size": s, "kind": "fillet" if kind == "Round" else "chamfer"})


@executes("roundedge")
def roundedge_exec(ctx, args):
    body, edges = picked(ctx, args, "edge")
    kind = str(args.get("kind") or "fillet").lower()
    return tell(ctx, run(direct.round_edges, ctx.doc, body, edges, args.get("size", args.get("radius", args.get("distance", 0))), "chamfer" if kind == "chamfer" else "fillet"))


def dressed(name, kind, label, words, menu, ask):
    @command(name, group=GROUP, label=label, description=words, menu=menu)
    def typed(ctx):
        body, faces = picked(ctx, {}, "face")
        v = yield from ask_number(ctx, ask)
        if v is not None:
            done(ctx, {"body": body, "faces": faces, "value": v})

    @executes(name)
    def done(ctx, args):
        body, faces = picked(ctx, args, "face")
        key = "thickness" if kind == "shell" else "angle"
        params = dict(args.get("params") or {})
        params.setdefault(key, args.get("value", args.get(key)))
        if kind == "draft" and "neutral" not in params:
            params["neutral"] = {"origin": args.get("origin") or [0, 0, 0], "normal": args.get("pull") or [0, 0, 1]}
        return tell(ctx, run(direct.dress, ctx.doc, body, kind, params, {"faces": [{"pid": f} for f in faces]}))

    return typed, done


shell_cmd, shell_exec = dressed("shell", "shell", "Shell", "Hollow a body to a wall thickness; the selected faces become the openings.", "Modify > Shell", "Wall thickness")
draft_cmd, draft_exec = dressed("draft", "draft", "Draft", "Tilt the selected faces by an angle about a plane, so a part leaves its mold.", "Modify > Draft", "Draft angle in degrees")


def from_sketch(name, kind, label, words, menu, ask=None, key=None):
    @command(name, group=GROUP, label=label, description=words, menu=menu)
    def typed(ctx):
        sk = yield ctx.text("Sketch name")
        if sk.kind != "text":
            return
        args = {"sketch": sk.value}
        if ask:
            v = yield from ask_number(ctx, ask)
            if v is None:
                return
            args["params"] = {key: v}
        done(ctx, args)

    @executes(name)
    def done(ctx, args):
        return sketch_feature(ctx, args, str(args.get("kind") or kind) + ("_cut" if args.get("cut") and kind == "revolve" else ""))

    return typed, done


revolve_cmd, revolve_exec = from_sketch("revolve", "revolve", "Revolve", "Turn a sketch about its axis into a solid feature.", "Draw > Modeling > Revolve")
rib_cmd, rib_exec = from_sketch("rib", "rib", "Rib", "Thicken an open sketch line into a rib that meets the body.", "Draw > Modeling > Rib", "Rib thickness", "thickness")
hole_cmd, hole_exec = from_sketch("hole", "hole", "Hole", "Drill holes at the points of a sketch.", "Draw > Modeling > Hole", "Hole diameter", "diameter")


@command("sweep", group=GROUP, label="Sweep", description="Carry a profile sketch along a path sketch.", menu="Draw > Modeling > Sweep")
def sweep_cmd(ctx):
    a = yield ctx.text("Profile sketch name")
    if a.kind != "text":
        return
    b = yield ctx.text("Path sketch name")
    if b.kind == "text":
        sweep_exec(ctx, {"sketch": a.value, "path": b.value})


@executes("sweep")
def sweep_exec(ctx, args):
    refs = dict(args.get("refs") or {})
    for slot, key in (("sketch", "sketch"), ("path", "path")):
        if args.get(key) and slot not in refs:
            refs[slot] = {"id": find_feature(ctx.doc, args[key])}
    return add_from(ctx, args, "sweep_cut" if args.get("cut") else "sweep", refs)


@command("loft", group=GROUP, label="Loft", description="Blend two or more sketches into one solid.", menu="Draw > Modeling > Loft")
def loft_cmd(ctx):
    names = []
    while True:
        r = yield ctx.text("Section sketch %d (Enter to finish)" % (len(names) + 1), "")
        if r.kind != "text" or not str(r.value).strip():
            break
        names.append(r.value)
    if len(names) > 1:
        loft_exec(ctx, {"sections": names})


@executes("loft")
def loft_exec(ctx, args):
    refs = dict(args.get("refs") or {})
    if args.get("sections"):
        refs["sections"] = [{"id": find_feature(ctx.doc, s)} for s in args["sections"]]
    return add_from(ctx, args, "loft_cut" if args.get("cut") else "loft", refs)


def boolean(name, op, label, words):
    @command(name, group=GROUP, label=label, description=words, menu="Modify > Solid Editing > %s" % label)
    def typed(ctx):
        first = yield from ask_bodies(ctx, "Select the bodies")
        if len(first) == 1:
            r = yield ctx.select("Select the other bodies")
            first += [int(h) for h in r.value if int(h) not in first] if r.kind == "selection" else []
        if len(first) > 1:
            done(ctx, {"handles": first})

    @executes(name)
    def done(ctx, args):
        return tell(ctx, run(direct.join, ctx.doc, bodies(ctx, args), op, bool(args.get("keep")), bool(args.get("force"))))

    return typed, done


solidunion_cmd, solidunion_exec = boolean("solidunion", "add", "Unite Bodies", "Join bodies into one, recorded in the feature tree.")
solidsubtract_cmd, solidsubtract_exec = boolean("solidsubtract", "subtract", "Subtract Bodies", "Cut the other bodies out of the first one, recorded in the feature tree.")
solidintersect_cmd, solidintersect_exec = boolean("solidintersect", "common", "Intersect Bodies", "Keep only what the bodies share, recorded in the feature tree.")


def copies(ctx, args, motion, count):
    from app.bodies import multibody

    try:
        out = multibody.copy_bodies(ctx.d, bodies(ctx, args), motion, count)
    except multibody.BodyError as err:
        raise CommandError(str(err))
    ctx.say(out["message"])
    return out


@command("patternrect", group=GROUP, label="Pattern in a Row", description="Copy bodies, groups or components in a row, or in rows and columns.", menu="Modify > Pattern in a Row")
def patternrect(ctx):
    got = yield from ask_bodies(ctx, "Select the bodies")
    if not got:
        return
    n = yield ctx.number("How many in all", default=3, integer=True, minimum=2, maximum=500)
    count = int(n.value) if n.kind == "number" else 3
    a = yield ctx.point("Base point")
    if a.kind != "point":
        return
    b = yield ctx.point("Place of the next one", base=a.value)
    if b.kind == "point":
        p, q = [list(map(float, v)) + [0.0] * (3 - len(v)) for v in (a.value, b.value)]
        patternrect_exec(ctx, {"handles": got, "count": count, "step": [q[i] - p[i] for i in range(3)]})


@executes("patternrect")
def patternrect_exec(ctx, args):
    count = int(args.get("count") or 2)
    step = args.get("step") or [float(args.get("spacing") or 0), 0, 0]
    got = bodies(ctx, args)
    made = []
    if count > 1:
        made += copies(ctx, {"handles": got}, {"translate": step}, count - 1)["handles"]
    if int(args.get("rows") or 1) > 1:
        made += copies(ctx, {"handles": got + made}, {"translate": args.get("row_step") or [0, float(args.get("row_spacing") or 0), 0]}, int(args["rows"]) - 1)["handles"]
    return {"handles": made, "message": "%d bodies made." % len(made)}


@command("patterncirc", group=GROUP, label="Pattern in a Circle", description="Copy bodies, groups or components around an axis.", menu="Modify > Pattern in a Circle")
def patterncirc(ctx):
    got = yield from ask_bodies(ctx, "Select the bodies")
    if not got:
        return
    c = yield ctx.point("Centre of the circle")
    if c.kind != "point":
        return
    n = yield ctx.number("How many in all", default=6, integer=True, minimum=2, maximum=500)
    if n.kind in ("number", "enter", "none"):
        patterncirc_exec(ctx, {"handles": got, "center": c.value, "count": int(n.value) if n.kind == "number" else 6})


@executes("patterncirc")
def patterncirc_exec(ctx, args):
    count = int(args.get("count") or 2)
    if count < 2:
        raise CommandError("A pattern has at least two.")
    total = float(args.get("angle") or 360.0)
    c = [float(v) for v in args.get("center") or [0, 0, 0]] + [0.0, 0.0, 0.0]
    step = float(args.get("step") or 0.0) or (total / count if abs(total) >= 360.0 else total / (count - 1))
    return copies(ctx, args, {"rotate": {"origin": c[:3], "axis": args.get("axis") or [0, 0, 1], "degrees": step}}, count - 1)


@command("mirrorbody", group=GROUP, label="Mirror Body", description="Mirror a body across a plane; the copy joins it or stands apart in the same feature.", menu="Modify > Mirror Body")
def mirrorbody(ctx):
    got = yield from ask_bodies(ctx, "Select the body")
    if not got:
        return
    p = yield ctx.keyword("Mirror plane", ["XY", "XZ", "YZ"], default="YZ")
    key = p.value if p.kind == "keyword" else "YZ"
    a = yield ctx.point("A point on the plane")
    if a.kind == "point":
        mirrorbody_exec(ctx, {"handles": got[:1], "plane": key, "origin": a.value})


@executes("mirrorbody")
def mirrorbody_exec(ctx, args):
    plane = args.get("plane") or "YZ"
    if isinstance(plane, str):
        n = {"XY": [0, 0, 1], "XZ": [0, 1, 0], "YZ": [1, 0, 0]}.get(plane.upper())
        if n is None:
            raise CommandError("The mirror plane is XY, XZ or YZ, or a plane with an origin and a normal.")
        o = [float(v) for v in args.get("origin") or [0, 0, 0]] + [0.0]
        plane = {"origin": o[:3], "normal": n}
    out = [tell(ctx, run(direct.mirror, ctx.doc, h, plane, True, bool(args.get("merge")))) for h in bodies(ctx, args)]
    return out[0] if len(out) == 1 else {"features": out}


@command("sweepalong", group=GROUP, label="Sweep Along Edges", description="Carry a round, square or drawn profile along edges of a body or along a path, added, cut away or as a new body.", menu="Draw > Modeling > Sweep Along Edges")
def sweepalong(ctx):
    body, edges = picked(ctx, {}, "edge")
    s = yield from ask_number(ctx, "Size of the round profile")
    if s is None:
        return
    op = yield from ask_style(ctx, "Result", ["Add", "Cut", "New"], "Add")
    if op is not None:
        sweepalong_exec(ctx, {"body": body, "edges": edges, "size": s, "op": op.lower()})


@executes("sweepalong")
def sweepalong_exec(ctx, args):
    body, edges = (None, []) if args.get("path") and args.get("body") is None else picked(ctx, args, "edge")
    return tell(ctx, run(direct.sweep, ctx.doc, body, edges, args.get("sketch"), args.get("at"), str(args.get("shape") or "round"), args.get("size", 5.0), args.get("height"), str(args.get("op") or "add"), args.get("path")))


@command("facedraw", group=GROUP, label="Draw on Face", description="Draw lines, arcs, circles and outlines on a flat face or on a plane; closed areas can be pulled.", menu="Draw > Modeling > Draw on Face")
def facedraw(ctx):
    a = yield ctx.point("First corner of the rectangle")
    if a.kind != "point":
        return
    b = yield ctx.point("Other corner", base=a.value, rect=True)
    if b.kind != "point":
        return
    p, q = a.value, b.value
    z = float(p[2]) if len(p) > 2 else 0.0
    facedraw_exec(ctx, {"plane": {"origin": [0, 0, z], "normal": [0, 0, 1], "x": [1, 0, 0]}, "shapes": [{"type": "poly", "points": [[p[0], p[1], z], [q[0], p[1], z], [q[0], q[1], z], [p[0], q[1], z]]}]})


def surface_of(args) -> dict:
    if args.get("face") is not None:
        if args.get("body") is None:
            raise CommandError("Say which body the face belongs to.")
        return {"body": int(args["body"]), "face": int(args["face"])}
    plane = args.get("plane") or "XY"
    if isinstance(plane, str):
        named = {"XY": ([0, 0, 1], [1, 0, 0]), "XZ": ([0, -1, 0], [1, 0, 0]), "YZ": ([1, 0, 0], [0, 1, 0])}.get(plane.strip().upper())
        if named is None:
            raise CommandError("The plane is XY, XZ or YZ, or a plane with an origin, a normal and an x direction.")
        o = [float(v) for v in args.get("origin") or [0, 0, 0]] + [0.0]
        return {"origin": o[:3], "normal": named[0], "x": named[1]}
    if not isinstance(plane, dict):
        raise CommandError("The plane is XY, XZ or YZ, or a plane with an origin, a normal and an x direction.")
    return dict(plane)


@executes("facedraw")
def facedraw_exec(ctx, args):
    target = surface_of(args)
    pull = args.get("pull")
    out = run(direct.draw, ctx.doc, target, many(args.get("shapes")), bool(pull))
    if pull:
        shape = many(args.get("shapes"))[-1]
        at = args.get("at") or centre_of(shape)
        made = run(direct.pull, ctx.doc, at, pull, out["id"], None, str(args.get("result") or "auto"))
        return tell(ctx, made)
    ctx.say("Drawn in %s." % out["id"])
    return out


def centre_of(s):
    if s.get("type") == "circle":
        return s["c"]
    pts = s.get("points")
    if not pts:
        raise CommandError("Give a point inside the area to pull.")
    return [sum(float(p[i]) for p in pts) / len(pts) for i in range(3)]


@command("facestroke", group=GROUP, label="Freehand on Face", description="Clean a rough hand-drawn stroke into lines, arcs or a circle and draw it on a face or a plane.", menu="Draw > Modeling > Freehand on Face")
def facestroke(ctx):
    pts = []
    while True:
        r = yield ctx.point("Next point of the stroke (Enter to finish)", base=pts[-1] if pts else None)
        if r.kind != "point":
            break
        pts.append([float(v) for v in r.value] + [0.0] * (3 - len(r.value)))
    if len(pts) > 1:
        facestroke_exec(ctx, {"plane": {"origin": [0, 0, pts[0][2]], "normal": [0, 0, 1], "x": [1, 0, 0]}, "points": pts})


@executes("facestroke")
def facestroke_exec(ctx, args):
    target = surface_of(args)
    out = run(direct.stroke, ctx.doc, target, many(args.get("points")), args.get("tolerance") or 0.0)
    ctx.say("%d shapes drawn in %s." % (len(out["shapes"]), out["id"]))
    return out


@command("facepull", group=GROUP, label="Pull Area", description="Pull a closed area drawn on a face or a plane into a solid, or push it in as a cut.", menu="Draw > Modeling > Pull Area")
def facepull(ctx):
    rows = run(direct.drawings, ctx.doc)
    areas = [(d, r) for d in rows for r in d["regions"]]
    if not areas:
        raise CommandError("Draw a closed outline first.")
    v = yield from ask_number(ctx, "Distance (negative pushes in)")
    if v is not None:
        facepull_exec(ctx, {"sketch": areas[-1][0]["id"], "at": areas[-1][1]["at"], "distance": v})


@executes("facepull")
def facepull_exec(ctx, args):
    return tell(ctx, run(direct.pull, ctx.doc, args.get("at"), args.get("distance", 0), args.get("sketch"), args.get("target"), str(args.get("result") or "auto")))


@command("faceoffset", group=GROUP, label="Offset Outline", description="Draw the outline of a flat face or a drawn area again, further in (negative) or further out, ready to be pulled.", menu="Draw > Modeling > Offset Outline")
def faceoffset(ctx):
    body, faces = picked(ctx, {}, "face")
    d = yield from ask_number(ctx, "Offset distance (negative moves in)")
    if d is not None:
        faceoffset_exec(ctx, {"body": body, "face": faces[0], "distance": d})


@executes("faceoffset")
def faceoffset_exec(ctx, args):
    if args.get("sketch"):
        return tell(ctx, run(outlines.offset, ctx.doc, args.get("distance", 0), sketch=args["sketch"], at=args.get("at")))
    body, faces = picked(ctx, args, "face")
    return tell(ctx, run(outlines.offset, ctx.doc, args.get("distance", 0), body=body, face=faces[0], at=args.get("at")))


@command("faceerase", group=GROUP, label="Erase Drawn Lines", description="Erase lines drawn on a face or a plane that no feature uses yet.", menu="")
def faceerase(ctx):
    raise CommandError("Choose the lines in the 3D view and press Delete.")
    yield


@executes("faceerase")
def faceerase_exec(ctx, args):
    return tell(ctx, run(direct.undraw, ctx.doc, many(args.get("handles"))))


@command("bodydelete", group=GROUP, label="Delete Bodies", description="Delete bodies with the features that made them.", menu="Modify > Delete Bodies")
def bodydelete(ctx):
    got = yield from ask_bodies(ctx, "Select the bodies to delete")
    if got:
        bodydelete_exec(ctx, {"handles": got})


@executes("bodydelete")
def bodydelete_exec(ctx, args):
    out = run(direct.delete_bodies, ctx.doc, bodies(ctx, args))
    ctx.say("%d bodies deleted." % out["deleted"])
    return out


@command("bodyrename", group=GROUP, label="Rename Body", description="Name a body, a group or a component.", menu="Modify > Rename Body")
def bodyrename(ctx):
    got = yield from ask_bodies(ctx, "Select the body")
    n = yield ctx.text("New name")
    if got and n.kind == "text":
        bodyrename_exec(ctx, {"item": got[0], "name": n.value})


@executes("bodyrename")
def bodyrename_exec(ctx, args):
    return run(direct.rename, ctx.doc, args.get("item"), args.get("name"))


def colour_of(v):
    if v in (None, "", "none"):
        return None
    if isinstance(v, str) and v.startswith("#") and len(v) == 7:
        return [int(v[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return [float(c) for c in v]
    raise CommandError("Give a colour as #rrggbb or three numbers from 0 to 1.")


@command("paintface", group=GROUP, label="Paint Face", description="Give the selected faces, or a whole body, a colour, a material of the render library, or a picture file with its size, turn and offset.", menu="Modify > Paint Face")
def paintface(ctx):
    c = yield ctx.text("Colour (#rrggbb), material, picture file, or none to clear")
    if c.kind != "text":
        return
    word = str(c.value or "").strip()
    if word.startswith("#") or word.lower() in ("", "none"):
        paintface_exec(ctx, {"colour": word.lower()})
    elif os.path.splitext(word)[1].lower() in PICTURES:
        paintface_exec(ctx, {"path": word})
    else:
        paintface_exec(ctx, {"material": word})


PICTURES = (".png", ".jpg", ".jpeg", ".webp")


def picture_from(ctx, path) -> dict:
    full = os.path.expanduser(str(path))
    why = barred.path_refusal(full, ctx.runner)
    if why:
        raise CommandError(why)
    if not os.path.isfile(full):
        raise CommandError("No picture at %s." % path)
    if os.path.getsize(full) > looks.MAX_PICTURE:
        raise CommandError("A picture on a face is at most %d MB." % (looks.MAX_PICTURE >> 20))
    with open(full, "rb") as fh:
        return looks.put_picture(ctx.d, fh.read(), os.path.basename(full))


@executes("paintface")
def paintface_exec(ctx, args):
    if args.get("pick"):
        body, faces = picked(ctx, args, "face")
        return run(direct.look_at, ctx.doc, body, faces[0])
    want = {k: args[k] for k in ("size", "turn", "offset") if args.get(k) is not None}
    if isinstance(args.get("look"), dict):
        want["look"] = args["look"]
    if args.get("material"):
        want["material"] = run(looks.material, args["material"])
    if args.get("path"):
        want["picture"] = run(picture_from, ctx, args["path"])
    if not want:
        rgb = colour_of(args.get("colour", args.get("color")))
        put = lambda h, faces: run(direct.paint, ctx.doc, h, faces, rgb)
    else:
        put = lambda h, faces: run(direct.put_look, ctx.doc, h, faces, want)
    if args.get("whole"):
        out = [put(h, []) for h in bodies(ctx, args, ("solidbody", "meshbody"))]
        return {**out[-1], "bodies": len(out)}
    body, faces = picked(ctx, args, "face")
    return put(body, faces)


@command("component", aliases=("makecomponent",), group=GROUP, label="Make Component", description="Turn bodies into a component; every placed copy follows when one is edited.", menu="Modify > Components > Make Component")
def component(ctx):
    got = yield from ask_bodies(ctx, "Select the bodies")
    if not got:
        return
    n = yield ctx.text("Name of the component", "Component")
    component_exec(ctx, {"handles": got, "name": n.value if n.kind == "text" else ""})


@executes("component")
def component_exec(ctx, args):
    out = run(direct.make_component, ctx.doc, bodies(ctx, args), str(args.get("name") or ""), str(args.get("kind") or "component"))
    ctx.say("%s made." % out["name"])
    return out


@command("bodygroup", group=GROUP, label="Group Bodies", description="Put bodies in a group that moves as one and is edited in place.", menu="Modify > Components > Group Bodies")
def bodygroup(ctx):
    got = yield from ask_bodies(ctx, "Select the bodies")
    if got:
        component_exec(ctx, {"handles": got, "kind": "group"})


@executes("bodygroup")
def bodygroup_exec(ctx, args):
    return component_exec(ctx, {**args, "kind": "group"})


@command("compplace", group=GROUP, label="Place Component", description="Place another copy of a component at a point.", menu="Modify > Components > Place Component")
def compplace(ctx):
    n = yield ctx.text("Component name")
    if n.kind != "text":
        return
    p = yield ctx.point("Where to put it")
    if p.kind == "point":
        compplace_exec(ctx, {"component": n.value, "at": [float(v) for v in p.value] + [0.0] * (3 - len(p.value))})


@executes("compplace")
def compplace_exec(ctx, args):
    if args.get("normal") is not None and args.get("matrix") is None:
        return run(openings.place, ctx.doc, args.get("component"), args.get("at"), args["normal"], float(args.get("degrees") or 0.0))
    return run(direct.place, ctx.doc, args.get("component"), args.get("at"), args.get("matrix"), float(args.get("degrees") or 0.0))


def instance_of(ctx, args) -> str:
    if args.get("instance"):
        return str(args["instance"])
    held = {h: p for p, h in (store.tree(ctx.d).get("lanes") or {}).items()}
    here = "/".join(direct.inside_of(ctx.doc))
    for h in bodies(ctx, args):
        p = held.get(h) or ""
        if ":" in p:
            ids = p.rpartition(":")[0].split("/")
            n = len(here.split("/")) if here else 0
            if "/".join(ids[:n]) == here and len(ids) > n:
                return "/".join(ids[: n + 1])
    raise CommandError("Select a group or a component.")


@command("compunique", group=GROUP, label="Make Unique", description="Give one copy of a component its own shape, so changes no longer reach the others.", menu="Modify > Components > Make Unique")
def compunique(ctx):
    compunique_exec(ctx, {})
    yield from ()


@executes("compunique")
def compunique_exec(ctx, args):
    out = run(direct.make_unique, ctx.doc, instance_of(ctx, args))
    ctx.say("%s stands on its own now." % out["name"])
    return out


@command("compexplode", group=GROUP, label="Ungroup Bodies", description="Take a group or one copy of a component apart into loose bodies.", menu="Modify > Components > Ungroup Bodies")
def compexplode(ctx):
    compexplode_exec(ctx, {})
    yield from ()


@executes("compexplode")
def compexplode_exec(ctx, args):
    return run(direct.explode, ctx.doc, instance_of(ctx, args))


@command("compedit", group=GROUP, label="Edit in Place", description="Open a group or component where it stands; new shapes join it until you close it.", menu="Modify > Components > Edit in Place", undoable=False)
def compedit(ctx):
    compedit_exec(ctx, {})
    yield from ()


@executes("compedit")
def compedit_exec(ctx, args):
    return run(direct.enter, ctx.doc, instance_of(ctx, args))


@command("compclose", group=GROUP, label="Close Group", description="Leave the group or component being edited.", menu="Modify > Components > Close Group", undoable=False)
def compclose(ctx):
    compclose_exec(ctx, {})
    yield from ()


@executes("compclose")
def compclose_exec(ctx, args):
    ids = direct.inside_of(ctx.doc)
    return run(direct.enter, ctx.doc, "/".join(ids[:-1]) if ids and not args.get("all") else "")


@command("compset", group=GROUP, label="Set Component Position", description="Give a placed component its position and direction as twelve numbers.", menu="")
def compset(ctx):
    raise CommandError("Move the component with the gumball, or give instance and matrix.")
    yield


@executes("compset")
def compset_exec(ctx, args):
    return run(direct.set_place, ctx.doc, args.get("instance"), args.get("matrix"))


@command("outliner", group=GROUP, label="Outliner", description="List bodies, groups and components as a tree.", menu="Tools > Inquiry > Outliner", undoable=False)
def outliner(ctx):
    def walk(rows, depth):
        for r in rows:
            ctx.say("%s%s  %s" % ("  " * depth, r["name"], r["kind"]))
            walk(r.get("kids") or [], depth + 1)

    walk(run(direct.outline, ctx.doc)["items"], 0)
    yield from ()


@executes("outliner")
def outliner_exec(ctx, args):
    return run(direct.outline, ctx.doc)


@command("sectionanalysis", group=GROUP, label="Section Analysis", description="Cut the bodies with a plane and report the area and centre of each cut.", menu="Tools > Inquiry > Section Analysis", undoable=False)
def sectionanalysis(ctx):
    p = yield ctx.keyword("Plane", ["XY", "XZ", "YZ"], default="XY")
    key = p.value if p.kind == "keyword" else "XY"
    v = yield from ask_number(ctx, "Distance of the plane from the origin", 0.0)
    if v is not None:
        sectionanalysis_exec(ctx, {"plane": key, "offset": v})


@executes("sectionanalysis")
def sectionanalysis_exec(ctx, args):
    plane = args.get("plane") or "XY"
    if isinstance(plane, str):
        n = {"XY": [0, 0, 1], "XZ": [0, 1, 0], "YZ": [1, 0, 0]}.get(plane.upper())
        if n is None:
            raise CommandError("The plane is XY, XZ or YZ, or a plane with an origin and a normal.")
        plane = {"origin": [float(args.get("offset") or 0.0) * v for v in n], "normal": n}
    out = run(direct.section, ctx.doc, plane, [int(h) for h in many(args.get("handles"))] or None)
    ctx.say("Section area %s in %d bodies." % (ctx.fd(out["area"]), len(out["bodies"])))
    for b in out["bodies"]:
        ctx.say("  %s: %s, centre %s" % (b["name"], ctx.fd(b["area"]), ", ".join(ctx.fd(v) for v in b["centroid"])))
    return out


@command("sketchplane", group=GROUP, label="Sketch on Plane", description="Start a sketch on the selected face, a world plane or a named reference plane.", menu="Draw > Modeling > Sketch on Plane")
def sketchplane(ctx):
    if ctx.doc.subselection.get("faces"):
        sketchplane_exec(ctx, {})
        return
    r = yield ctx.text("Plane (XY, XZ, YZ or a reference plane)", "XY")
    sketchplane_exec(ctx, {"plane": r.value if r.kind == "text" else "XY"})


@executes("sketchplane")
def sketchplane_exec(ctx, args):
    plane = args.get("plane")
    face = args.get("face")
    if plane is None and face is None:
        got = picked(ctx, args, "face") if ctx.doc.subselection.get("faces") else None
        if got:
            run(direct.spot, ctx.doc, got[0])
            face = {"pid": got[1][0]}
    if face is not None:
        out = run(tree.create_sketch, ctx.doc, args.get("name"), "XY", 0.0, {"pid": int(face)} if isinstance(face, int) else face)
    else:
        key = str(plane or "XY")
        if key.upper() in ("XY", "XZ", "YZ"):
            out = run(tree.create_sketch, ctx.doc, args.get("name"), key.upper(), float(args.get("offset") or 0.0))
        else:
            out = run(tree.create_sketch, ctx.doc, args.get("name"), "XY", 0.0, None, None, None, None, (), {"kind": "refgeo", "name": key})
    if args.get("enter", True):
        run(tree.sketch_enter, ctx.doc, out["id"])
    ctx.say("Sketch %s started." % out["label"])
    return {"id": out["id"], "message": "Sketch %s started." % out["label"]}


@command("sketchfinish", group=GROUP, label="Finish Sketch", description="Leave the sketch, keep what was drawn and rebuild the part.", menu="Draw > Modeling > Finish Sketch")
def sketchfinish(ctx):
    sketchfinish_exec(ctx, {})
    ctx.say("Sketch closed.")
    yield from ()


@executes("sketchfinish")
def sketchfinish_exec(ctx, args):
    out = run(tree.sketch_exit, ctx.doc)
    run(tree.after_edit, ctx.doc)
    return out


@command("sketchproject", group=GROUP, label="Project Geometry", description="Bring edges and outlines of faces into the open sketch, projected onto its plane.", menu="Draw > Modeling > Project Geometry")
def sketchproject(ctx):
    sketchproject_exec(ctx, {})
    yield from ()


@executes("sketchproject")
def sketchproject_exec(ctx, args):
    sub = ctx.doc.subselection
    edges = args["edges"] if "edges" in args else [r for r in sub.get("edges") or [] if r.get("body") is not None]
    faces = args["faces"] if "faces" in args else [r for r in sub.get("faces") or [] if r.get("body") is not None]
    if not edges and not faces:
        raise CommandError("Select the edges or faces to project in the 3D view first.")
    out = run(carry.project, ctx.doc, edges, faces, str(args.get("sketch") or ""))
    ctx.say("%d objects projected into %s." % (len(out["handles"]), out["label"]))
    return out


@command("sketchintersect", group=GROUP, label="Intersection Curve", description="Draw where the bodies cross the plane of the open sketch.", menu="Draw > Modeling > Intersection Curve")
def sketchintersect(ctx):
    sketchintersect_exec(ctx, {})
    yield from ()


@executes("sketchintersect")
def sketchintersect_exec(ctx, args):
    out = run(carry.intersect, ctx.doc, [int(h) for h in many(args.get("handles"))] or None, str(args.get("sketch") or ""))
    ctx.say("%d objects drawn in %s." % (len(out["handles"]), out["label"]))
    return out


@command("sketchconstruction", group=GROUP, label="Construction Geometry", description="Turn sketch lines into construction geometry, or back.", menu="Draw > Modeling > Construction Geometry")
def sketchconstruction(ctx):
    now = ctx.runner.current_selection()
    if not now:
        r = yield ctx.select("Select the sketch lines")
        now = [int(h) for h in r.value] if r.kind == "selection" else []
    if now:
        out = sketchconstruction_exec(ctx, {"handles": now})
        ctx.say("%d construction, %d normal." % (out["construction"], out["normal"]))


@executes("sketchconstruction")
def sketchconstruction_exec(ctx, args):
    return run(carry.construction, ctx.doc, [int(h) for h in many(args.get("handles"))] or ctx.runner.current_selection(), args.get("flag"), str(args.get("sketch") or ""))
