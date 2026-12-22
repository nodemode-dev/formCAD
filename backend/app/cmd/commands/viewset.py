from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.concept import photomatch as PM
from app.concept import store as CS

GROUP = "view"


def change(ctx, fn):
    try:
        C = CS.header(ctx.d)
        out = fn(C)
    except (ValueError, KeyError) as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    CS.save(ctx.d, C)
    return out


def drop(rows, ident, what):
    n = len(rows)
    rows[:] = [r for r in rows if r["id"] != ident]
    if len(rows) == n:
        raise ValueError("There is no %s %s." % (what, ident))
    return {"removed": ident}


@command("viewscene", group=GROUP, label="Scenes", description="Keep views of the model as named scenes with their camera, sun and section box, and step through them.", menu="View > Scenes")
def viewscene(ctx):
    for s in CS.header(ctx.d)["scenes"]:
        ctx.say("%s  %s" % (s["id"], s["name"]))
    yield from ()


@executes("viewscene")
def viewscene_exec(ctx, args):
    act = str(args.get("action") or "list").lower()
    if act == "list":
        return {"scenes": CS.header(ctx.d)["scenes"]}
    if act == "add":
        return change(ctx, lambda C: CS.add_scene(C, args))
    if act == "remove":
        return change(ctx, lambda C: drop(C["scenes"], args.get("id"), "scene"))
    if act == "rename":
        def named(C):
            s = next((x for x in C["scenes"] if x["id"] == args.get("id")), None)
            if s is None or not str(args.get("name") or "").strip():
                raise ValueError("Give a scene and a name.")
            s["name"] = str(args["name"]).strip()[:60]
            return s

        return change(ctx, named)
    raise CommandError("Scenes are listed, added, renamed or removed.")


@command("sunlight", group=GROUP, label="Sun and Shadows", description="Place the sun by latitude, longitude, date and time, and turn the shadows on or off.", menu="View > Sun and Shadows")
def sunlight(ctx):
    r = yield ctx.keyword("Shadows", ["On", "Off"], default="On")
    sunlight_exec(ctx, {"shadows": (r.value if r.kind == "keyword" else "On") == "On"})


@executes("sunlight")
def sunlight_exec(ctx, args):
    def run(C):
        CS.set_sun(C, args)
        return CS.light(C)

    return change(ctx, run) if args else CS.light(CS.header(ctx.d))


@command("guideline3d", group=GROUP, label="Tape and Guides", description="Measure between two points in 3D and leave a guide line there to snap to.", menu="Tools > Inquiry > Tape and Guides")
def guideline3d(ctx):
    a = yield ctx.point("First point")
    if a.kind != "point":
        return
    b = yield ctx.point("Second point", base=a.value)
    if b.kind == "point":
        out = guideline3d_exec(ctx, {"from": list(a.value), "to": list(b.value)})
        ctx.say("Distance %s." % ctx.fd(out["length"]))


@executes("guideline3d")
def guideline3d_exec(ctx, args):
    if args.get("clear"):
        def wipe(C):
            n = len(C["guides"])
            C["guides"] = []
            return {"removed": n}

        return change(ctx, wipe)
    if args.get("remove"):
        return change(ctx, lambda C: drop(C["guides"], args["remove"], "guide"))
    return change(ctx, lambda C: CS.add_guide(C, args))


@command("photomatch", group=GROUP, label="Match a Photo", description="Lay the model over a site photo: two lines along x, two along y, the origin and one known length place the camera where the photo was taken.", menu="View > Match a Photo")
def photomatch(ctx):
    r = yield ctx.text("Photo file (PNG or JPEG)")
    if r.kind == "text":
        photomatch_exec(ctx, {"path": r.value})


@executes("photomatch")
def photomatch_exec(ctx, args):
    if args.get("remove"):
        return change(ctx, lambda C: drop(C["photos"], args["remove"], "photo"))
    if not args:
        return {"photos": CS.header(ctx.d)["photos"]}
    return change(ctx, lambda C: PM.put(C, args))


@command("sectionbox", group=GROUP, label="Section Box", description="Show only what lies inside a box, keep several boxes and switch between them.", menu="View > Section Box")
def sectionbox(ctx):
    a = yield ctx.point("Low corner")
    if a.kind != "point":
        return
    b = yield ctx.point("High corner", base=a.value)
    if b.kind == "point":
        sectionbox_exec(ctx, {"min": list(a.value), "max": list(b.value)})


@executes("sectionbox")
def sectionbox_exec(ctx, args):
    if args.get("remove"):
        return change(ctx, lambda C: drop(C["boxes"], args["remove"], "section box"))
    if "show" in args:
        return change(ctx, lambda C: CS.show_box(C, str(args.get("show") or "")) or {"shown": args.get("show") or ""})
    return change(ctx, lambda C: CS.set_box(C, args))
