from app.cmd.commands.direct import GROUP, ask_bodies, instance_of, many, picked, run, tell
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.part import components, edgemove, openings


def three(v, what) -> list:
    if not isinstance(v, (list, tuple)) or len(v) not in (2, 3):
        raise CommandError("Give %s as three numbers." % what)
    try:
        return [float(c) for c in v] + [0.0] * (3 - len(v))
    except (TypeError, ValueError):
        raise CommandError("Give %s as three numbers." % what)


@command("moveedge", group=GROUP, label="Move Edge", description="Move an edge, a corner or a line drawn across a face of a solid; the faces beside it tilt and fold. With a flat face and middle long or short it raises a ridge, so a flat roof becomes a gable in one step.", menu="Modify > Move Edge")
def moveedge(ctx):
    sub = ctx.doc.subselection
    if sub.get("faces") and not sub.get("edges"):
        body, faces = picked(ctx, {}, "face")
        k = yield ctx.keyword("Ridge along the", ["Long", "Short"], default="Long")
        v = yield ctx.number("Height of the ridge")
        if v.kind == "number":
            moveedge_exec(ctx, {"body": body, "face": faces[0], "middle": str(k.value).lower() if k.kind == "keyword" else "long", "distance": float(v.value)})
        return
    body, edges = picked(ctx, {}, "edge")
    a = yield ctx.point("Specify base point")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify second point", base=a.value)
    if b.kind == "point":
        p, q = three(list(a.value), "the point"), three(list(b.value), "the point")
        moveedge_exec(ctx, {"body": body, "edges": edges, "vector": [q[i] - p[i] for i in range(3)]})


@executes("moveedge")
def moveedge_exec(ctx, args):
    known = {"body", "handle", "edges", "edge", "corners", "corner", "line", "face", "middle", "vector", "distance", "sketch", "drawn"}
    odd = sorted(set(args) - known)
    if odd:
        raise CommandError("moveedge does not know %s. It takes %s." % (", ".join(odd), ", ".join(sorted(known - {"handle", "edge", "corner"}))))
    corners = args.get("corners") or ([args["corner"]] if args.get("corner") is not None else [])
    line = args.get("line")
    edges = [int(e) for e in many(args.get("edges", args.get("edge")))]
    body = args.get("body", args.get("handle"))
    face = args.get("face")
    if not (corners or line or args.get("middle") or edges):
        body, edges = picked(ctx, {}, "edge")
    if args.get("middle") and face is None:
        body, faces = picked(ctx, args, "face")
        face = faces[0]
    if line is not None and (not isinstance(line, (list, tuple)) or len(line) != 2):
        raise CommandError("Give the line as two points.")
    return tell(ctx, run(edgemove.move, ctx.doc, None if body is None else int(body), edges, [three(p, "a corner") for p in corners], [three(p, "a point of the line") for p in line] if line else None,
                         None if face is None else int(face), str(args["middle"]).lower() if args.get("middle") else None, three(args["vector"], "the way") if args.get("vector") is not None else None,
                         args.get("distance"), args.get("sketch"), args.get("drawn")))


@command("compopening", group=GROUP, label="Component Cuts an Opening", description="Let a component, such as a window or a door, cut its own opening into the solid it stands on. The opening goes with every copy that is moved, placed, changed or deleted.", menu="Modify > Components > Cut an Opening")
def compopening(ctx):
    got = yield from ask_bodies(ctx, "Select the component")
    if not got:
        return
    r = yield ctx.keyword("Cuts its own opening", ["Yes", "No"], default="Yes")
    out = compopening_exec(ctx, {"handles": got, "on": r.kind != "keyword" or r.value == "Yes"})
    ctx.say("%s %s." % (out["name"], "cuts its own opening now" if out["opening"] else "no longer cuts an opening"))


@executes("compopening")
def compopening_exec(ctx, args):
    odd = sorted(set(args) - {"component", "handles", "bodies", "instance", "on", "normal"})
    if odd:
        raise CommandError("compopening does not know %s. It takes component or handles, on and normal." % ", ".join(odd))
    C = components.header(ctx.d)
    name = args.get("component")
    if name is not None:
        key = next((k for k, df in C["defs"].items() if k == str(name) or df["name"].casefold() == str(name).casefold()), None)
        if key is None:
            raise CommandError("There is no component %s." % name)
    else:
        key = run(components.find, C, instance_of(ctx, args).split("/"))[0]["def"]
    return run(openings.mark, ctx.doc, key, args.get("on", True) is not False, three(args["normal"], "the direction out of the wall") if args.get("normal") is not None else None)
