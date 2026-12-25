from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.param import store as S
from app.part import features_core, hook, rebuild, registry, store, tree
from app.part.registry import PartError
from app.solid import holes
from app.solid.work import SolidError

PLANES = ("XY", "XZ", "YZ")
FAILURES =(PartError, S.ParamError, SolidError, ValueError, KeyError)


def run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except FAILURES as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))


def find_feature(doc, ident):
    d = doc.drawing
    recs = store.records(d)
    key = str(ident or "").strip()
    if key in recs:
        return key
    hit = [r["id"] for r in recs.values() if r["label"].casefold() == key.casefold()]
    if len(hit) == 1:
        return hit[0]
    if not key:
        raise CommandError("Name the feature by its id or its name.")
    have = [recs[f]["label"] for f in store.tree(d)["order"] if f in recs]
    if len(hit) > 1:
        raise CommandError("More than one feature is called %s; use its id: %s." % (key, ", ".join(hit)))
    raise CommandError("There is no feature %s. %s" % (key, "The features are %s." % ", ".join(have[-12:]) if have else "The part has no features yet."))


def known(args, *names):
    """Refuse a parameter the command does not know instead of building without it."""
    odd = [k for k in args if k not in names]
    if odd:
        raise CommandError("%s %s not known here, so nothing was changed. Use %s." % (", ".join(odd), "is" if len(odd) == 1 else "are", ", ".join(names)))


def sketch_ref(doc, ident):
    fid = find_feature(doc, ident)
    rec = store.get(doc.drawing, fid)
    if rec["type"] != "sketch":
        raise CommandError("%s is not a sketch." % rec["label"])
    return {"sketch": {"id": fid}}


def brief(out):
    state = out.get("state") or {}
    status = state.get("status", "")
    said = state.get("message", "") or (" ".join(state.get("warnings") or []) if status == "warning" else "") or {"stale": "waiting for a rebuild", "suppressed": "suppressed", "rolled": "below the rollback bar"}.get(status, "built")
    text = "%s %s: %s" % (out.get("label", out.get("id", "")), status, said)
    return {"id": out.get("id"), "label": out.get("label"), "type": out.get("type"), "message": text.strip(), "state": state}


ADDING = ("params", "refs", "label", "after", "suppressed")
SKETCHED = ("sketch",) + ADDING
LOOSE = SKETCHED + ("kind", "cut", "path", "sections", "type")
SHORT = {"depth": "depth1", "angle": "angle1"}
SKETCH_TAKES = ("plane", "name", "offset", "face", "origin", "xdir", "after", "entities", "source", "enter")
EDIT_TAKES = ("id", "feature", "label", "params", "refs", "suppressed")


def after_of(doc, args):
    return find_feature(doc, args["after"]) if args.get("after") else None


def add_from(ctx, args, type_name, refs=None, takes=None):
    ft = run(registry.get, type_name)
    own = [p.name for p in ft.params]
    slots = [s.name for s in ft.refs]
    args = dict(args)
    for short, name in SHORT.items():
        if short in args and short not in own and name in own and name not in args:
            args[name] = args.pop(short)
    takes = takes or LOOSE
    known(args, *takes, *(k for k in own + slots if k not in takes))
    params = dict(args.get("params") or {})
    for key in own:
        if key in args and key not in params:
            params[key] = args[key]
    known(params, *own)
    given = {k: args[k] for k in slots if k in args and k not in own}
    if given:
        refs = {**given, **(refs if refs is not None else args.get("refs") or {})}
    out = run(tree.add_feature, ctx.doc, type_name, params, refs if refs is not None else args.get("refs"), args.get("label"), after_of(ctx.doc, args), bool(args.get("suppressed", False)))
    ctx.say(brief(out)["message"])
    return brief(out)


def sketch_feature(ctx, args, type_name, strict=False):
    if type_name not in registry.TYPES and type_name in holes.KINDS:
        type_name = "hole"
    refs = dict(args.get("refs") or {})
    if "sketch" in args and "sketch" not in refs:
        refs.update(sketch_ref(ctx.doc, args["sketch"]))
    if "sketch" not in refs:
        names = [r["label"] for r in store.ordered(ctx.doc.drawing) if r["type"] == "sketch"]
        raise CommandError("Give the sketch to use%s." % (": %s" % ", ".join(names) if names else "; there is none yet, PARTSKETCH makes one"))
    return add_from(ctx, {k: v for k, v in args.items() if k not in refs}, type_name, refs, SKETCHED if strict else None)


@command("partsketch", group="solids", label="Part Sketch", description="Start a sketch feature on a plane and enter it.", menu="Draw > Modeling > Part Sketch")
def partsketch(ctx):
    name = yield ctx.word("Plane [XY/XZ/YZ]", ["XY", "XZ", "YZ"], "XY")
    plane = name.value if name.kind in ("keyword", "text") else "XY"
    out = run(tree.create_sketch, ctx.doc, None, str(plane).upper())
    run(tree.sketch_enter, ctx.doc, out["id"])
    ctx.say("Sketch %s started." % out["label"])


@executes("partsketch")
def partsketch_exec(ctx, args):
    known(args, *SKETCH_TAKES)
    plane, source = args.get("plane"), args.get("source")
    if isinstance(plane, dict) and source is None:
        plane, source = None, plane
    flat = str(plane or "XY").upper()
    if plane and flat not in PLANES and args.get("face") is None and source is None:
        flat, source = "XY", {"name": str(plane)}
    if source is not None and args.get("offset"):
        raise CommandError("A sketch on a reference plane lies in that plane; make a reference plane at the offset instead.")
    out = run(tree.create_sketch, ctx.doc, args.get("name"), flat, float(args.get("offset") or 0.0), args.get("face"), args.get("origin"), args.get("xdir"), after_of(ctx.doc, args), tuple(args.get("entities") or ()), source)
    enter = bool(args.get("enter", True))
    if enter:
        run(tree.sketch_enter, ctx.doc, out["id"])
    where = "face" if args.get("face") is not None else out["refs"]["plane"]["name"] if source is not None else flat
    return {"id": out["id"], "label": out["label"], "type": "sketch", "plane": where, "entered": enter, "message": "Sketch %s started." % out["label"], "state": out.get("state")}


@command("partsketchdone", group="solids", label="Finish Part Sketch", description="Leave the sketch and return to the model.", menu="Draw > Modeling > Finish Part Sketch")
def partsketchdone(ctx):
    run(tree.sketch_exit, ctx.doc)
    ctx.say("Sketch closed.")


@executes("partsketchdone")
def partsketchdone_exec(ctx, args):
    return run(tree.sketch_exit, ctx.doc) or {"message": "Sketch closed."}


def ask_sketch_depth(ctx, label):
    sk = yield ctx.text("Sketch name", None)
    if sk.kind != "text":
        return None, None
    dist = yield ctx.distance(label, positive=True)
    if dist.kind != "number":
        return None, None
    return sk.value, dist.value


@command("featextrude", group="solids", label="Extrude Feature", description="Add a blind extrude feature from a sketch.", menu="Draw > Modeling > Extrude Feature")
def featextrude(ctx):
    sk, depth = yield from ask_sketch_depth(ctx, "Depth")
    if sk is None:
        return
    sketch_feature(ctx, {"sketch": sk, "depth1": depth}, "extrude")


@executes("featextrude")
def featextrude_exec(ctx, args):
    return sketch_feature(ctx, args, "extrude", True)


@command("featcut", group="solids", label="Extruded Cut", description="Add a cut-extrude feature from a sketch.", menu="Draw > Modeling > Extruded Cut")
def featcut(ctx):
    sk, depth = yield from ask_sketch_depth(ctx, "Depth")
    if sk is None:
        return
    sketch_feature(ctx, {"sketch": sk, "depth1": depth}, "extrude_cut")


@executes("featcut")
def featcut_exec(ctx, args):
    return sketch_feature(ctx, args, "extrude_cut", True)


@command("featrevolve", group="solids", label="Revolve Feature", description="Add a revolve feature from a sketch and its axis.", menu="Draw > Modeling > Revolve Feature")
def featrevolve(ctx):
    sk = yield ctx.text("Sketch name", None)
    if sk.kind != "text":
        return
    sketch_feature(ctx, {"sketch": sk.value}, "revolve")


@executes("featrevolve")
def featrevolve_exec(ctx, args):
    return sketch_feature(ctx, args, "revolve", True)


@command("featrevolvecut", group="solids", label="Revolved Cut", description="Add a revolve-cut feature from a sketch and its axis.", menu="Draw > Modeling > Revolved Cut")
def featrevolvecut(ctx):
    sk = yield ctx.text("Sketch name", None)
    if sk.kind != "text":
        return
    sketch_feature(ctx, {"sketch": sk.value}, "revolve_cut")


@executes("featrevolvecut")
def featrevolvecut_exec(ctx, args):
    return sketch_feature(ctx, args, "revolve_cut", True)


@command("featadd", group="solids", label="Add Feature", description="Add a feature of any registered type by name.", menu="Draw > Modeling > Add Feature")
def featadd(ctx):
    kinds = [t["type"] for t in registry.listing()]
    k = yield ctx.word("Feature type", kinds, None)
    if k.kind not in ("keyword", "text"):
        return
    add_from(ctx, {}, str(k.value))


@executes("featadd")
def featadd_exec(ctx, args):
    name = str(args.get("type") or "")
    if not name:
        raise CommandError("Give the feature type.")
    if name not in registry.TYPES:
        raise CommandError("Unknown feature type %s. The types are %s." % (name, ", ".join(sorted(registry.TYPES))))
    return add_from(ctx, args, name, None, ("type",) + ADDING)


@command("features", aliases=("featurelist",), group="solids", label="Feature List", description="List the feature tree with each state.", menu="Tools > Inquiry > Feature List", undoable=False)
def features(ctx):
    out = run(tree.listing, ctx.doc)
    for f in out["features"]:
        ctx.say("%s  %s  %s  %s" % (f["id"], f["label"], f["type"], f["state"]["status"]))
    if not out["features"]:
        ctx.say("The part has no features.")


@executes("features")
def features_exec(ctx, args):
    return run(tree.listing, ctx.doc)


@command("featedit", group="solids", label="Edit Feature", description="Change one parameter of a feature.", menu="Modify > Edit Feature")
def featedit(ctx):
    fid = yield ctx.text("Feature id or name", None)
    if fid.kind != "text":
        return
    key = yield ctx.text("Parameter", None)
    if key.kind != "text":
        return
    val = yield ctx.number("Value")
    if val.kind != "number":
        return
    out = run(tree.edit_feature, ctx.doc, find_feature(ctx.doc, fid.value), None, {str(key.value): val.value})
    ctx.say(brief(out)["message"])


@executes("featedit")
def featedit_exec(ctx, args):
    fid = find_feature(ctx.doc, args.get("id", args.get("feature")))
    ft = registry.TYPES.get(store.get(ctx.doc.drawing, fid)["type"])
    own = [p.name for p in ft.params] if ft else []
    slots = [s.name for s in ft.refs] if ft else []
    known(args, *EDIT_TAKES, *(k for k in own + slots if k not in EDIT_TAKES))
    params = {**{k: args[k] for k in own if k in args and k not in EDIT_TAKES}, **(args.get("params") or {})}
    refs = {**{k: args[k] for k in slots if k in args and k not in EDIT_TAKES and k not in own}, **(args.get("refs") or {})}
    if not params and not refs and args.get("label") is None and args.get("suppressed") is None:
        raise CommandError("Say what to change: params, refs, label or suppressed. This feature has %s." % (", ".join(own) or "no parameters"))
    known(params, *own)
    out = run(tree.edit_feature, ctx.doc, fid, args.get("label"), params or None, refs or None, args.get("suppressed"))
    return brief(out)


@command("featdelete", group="solids", label="Delete Feature", description="Delete a feature that no other feature uses.", menu="Modify > Delete Feature")
def featdelete(ctx):
    fid = yield ctx.text("Feature id or name", None)
    if fid.kind != "text":
        return
    run(tree.delete_feature, ctx.doc, find_feature(ctx.doc, fid.value))
    ctx.say("Feature deleted.")


@executes("featdelete")
def featdelete_exec(ctx, args):
    known(args, "id", "feature", "cascade", "sketch")
    fid = find_feature(ctx.doc, args.get("id", args.get("feature")))
    names = {r["id"]: r["label"] for r in store.ordered(ctx.doc.drawing)}
    out = run(tree.delete_feature, ctx.doc, fid, bool(args.get("cascade", False)), bool(args.get("sketch", False)))
    return {"deleted": out["deleted"], "message": "Deleted %s." % ", ".join(names.get(g, g) for g in out["deleted"])}


def suppress_cmd(ctx, args, flag):
    out = run(tree.set_suppressed, ctx.doc, find_feature(ctx.doc, args.get("id", args.get("feature"))), flag)
    ctx.say(brief(out)["message"])
    return brief(out)


@command("featsuppress", group="solids", label="Suppress Feature", description="Hide a feature from the rebuild; later features that need it fail.", menu="Modify > Suppress Feature")
def featsuppress(ctx):
    fid = yield ctx.text("Feature id or name", None)
    if fid.kind == "text":
        suppress_cmd(ctx, {"id": fid.value}, True)


@executes("featsuppress")
def featsuppress_exec(ctx, args):
    return suppress_cmd(ctx, args, True)


@command("featunsuppress", group="solids", label="Unsuppress Feature", description="Bring a suppressed feature back into the rebuild.", menu="Modify > Unsuppress Feature")
def featunsuppress(ctx):
    fid = yield ctx.text("Feature id or name", None)
    if fid.kind == "text":
        suppress_cmd(ctx, {"id": fid.value}, False)


@executes("featunsuppress")
def featunsuppress_exec(ctx, args):
    return suppress_cmd(ctx, args, False)


@command("featrollback", group="solids", label="Rollback", description="Move the rollback bar to just after a feature; blank returns to the end.", menu="Modify > Rollback")
def featrollback(ctx):
    fid = yield ctx.text("Roll back to feature (blank for the end)", "")
    to = find_feature(ctx.doc, fid.value) if fid.kind == "text" and str(fid.value).strip() else None
    run(tree.set_rollback, ctx.doc, to)
    ctx.say("Rolled back to %s." % to if to else "Rollback bar at the end.")


@executes("featrollback")
def featrollback_exec(ctx, args):
    known(args, "to", "id")
    to = args.get("to", args.get("id"))
    fid = find_feature(ctx.doc, to) if to else None
    run(tree.set_rollback, ctx.doc, fid)
    return {"rollback": fid, "message": "Rolled back to %s." % store.get(ctx.doc.drawing, fid)["label"] if fid else "Rollback bar at the end."}


@command("featrebuild", aliases=("rebuildpart",), group="solids", label="Rebuild Part", description="Rebuild from the first changed feature.", menu="Modify > Rebuild Part")
def featrebuild(ctx):
    rep = run(rebuild.rebuild, ctx.doc, False, None)
    ctx.say("Rebuilt %d feature(s) in %.0f ms." % (len(rep["rebuilt"]), rep["ms"]))


@executes("featrebuild")
def featrebuild_exec(ctx, args):
    start = args.get("start")
    return run(rebuild.rebuild, ctx.doc, bool(args.get("force", False)), find_feature(ctx.doc, start) if start else None)


@command("featforcerebuild", group="solids", label="Force Rebuild", description="Rebuild every feature from the start and ignore cached results.", menu="Modify > Force Rebuild")
def featforcerebuild(ctx):
    rep = run(rebuild.rebuild, ctx.doc, True, None)
    ctx.say("Rebuilt %d feature(s) in %.0f ms." % (len(rep["rebuilt"]), rep["ms"]))


@executes("featforcerebuild")
def featforcerebuild_exec(ctx, args):
    return run(rebuild.rebuild, ctx.doc, True, None)


@command("partworkspace", group="solids", label="Workspace", description="Switch between the drafting and part workspaces.", menu="Tools > Workspace")
def partworkspace(ctx):
    w = yield ctx.keyword("Workspace [Drafting/Part]", ["Drafting", "Part"], "Part")
    ws = (w.value if w.kind == "keyword" else "Part").lower()
    run(tree.set_workspace, ctx.doc, ws)
    ctx.say("Workspace: %s." % ws)


@executes("partworkspace")
def partworkspace_exec(ctx, args):
    ws = str(args.get("workspace", "part")).lower()
    run(tree.set_workspace, ctx.doc, ws)
    return {"workspace": ws, "message": "Workspace: %s." % ws}


@command("partauto", group="solids", label="Auto Rebuild", description="Turn automatic rebuilding on or off.", menu="Tools > Auto Rebuild")
def partauto(ctx):
    w = yield ctx.keyword("Auto rebuild [On/Off]", ["On", "Off"], "On")
    run(tree.set_auto, ctx.doc, (w.value if w.kind == "keyword" else "On") == "On")
    ctx.say("Auto rebuild changed.")


@executes("partauto")
def partauto_exec(ctx, args):
    run(tree.set_auto, ctx.doc, bool(args.get("auto", True)))
    return {"message": "Auto rebuild changed."}
