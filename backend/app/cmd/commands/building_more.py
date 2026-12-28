from app.building import model as M
from app.building import params, phases, ramps, roomtypes, worksets
from app.cmd.commands.building import GROUP, _active, _add, _h, _run, _xy
from app.cmd.registry import command, executes


def _ids(text: str) -> list:
    return text.replace(",", " ").split()


def _told(ctx, e: dict) -> dict:
    got = ramps.report(_h(ctx), e)
    ctx.say("%d flights of %d mm with %d landings, slope %s." % (got["flights"], round(got["flight_length"]), got["landings"], got["slope"]))
    for line in got["problems"]:
        ctx.say("Ramp %s: %s." % (e["id"], line))
    return e


@command("bramp", group=GROUP, label="Building Ramp", description="Place a ramp from its foot along a direction; landings are put in where a flight would rise too far.", menu="BIM > Ramp")
def bramp(ctx):
    a = yield ctx.point("Specify the foot of the ramp")
    if a.kind != "point":
        return
    b = yield ctx.point("Specify the way it goes up", base=a.value)
    if b.kind != "point":
        return
    s = yield ctx.keyword("Ramp shape [Straight/L/U/Zigzag]", ["Straight", "L", "U", "Zigzag"], "Straight")
    r = yield ctx.distance("Specify the height it climbs", default=float(M.storey(_h(ctx), _active(ctx, _h(ctx)))["height"]), positive=True)
    p = yield ctx.number("Enter the slope as run for each unit of rise", default=12.0, positive=True)
    w = yield ctx.distance("Specify the width", default=1200.0, positive=True)
    import math

    raw = {"kind": "ramp", "start": _xy(a.value), "direction": math.degrees(math.atan2(b.value[1] - a.value[1], b.value[0] - a.value[0])), "shape": str(s.value).lower() if s.kind == "keyword" else "straight"}
    for k, got in (("rise", r), ("width", w)):
        if got.kind in ("distance", "number"):
            raw[k] = float(got.value)
    if p.kind == "number":
        raw["slope"] = 100.0 / float(p.value)
    _told(ctx, _add(ctx, raw))


@executes("bramp")
def bramp_exec(ctx, args):
    return _told(ctx, _add(ctx, dict(args, kind="ramp")))


@command("bseparator", group=GROUP, label="Building Room Separator", description="Draw a line that divides a room where no wall stands.", menu="BIM > Room Separator")
def bseparator(ctx):
    a = yield ctx.point("Specify the start of the separator")
    while a.kind == "point":
        b = yield ctx.point("Specify the next point", base=a.value)
        if b.kind != "point":
            return
        _add(ctx, {"kind": "separator", "start": _xy(a.value), "end": _xy(b.value)})
        a = b


@executes("bseparator")
def bseparator_exec(ctx, args):
    return _add(ctx, dict(args, kind="separator"))


def _phase_of(h: dict, text) -> str:
    text = str(text or "").strip()
    return next((x["id"] for x in phases.of(h)["list"] if text.lower() in (x["id"].lower(), x["name"].lower())), text)


@command("bphase", group=GROUP, label="Building Phases", description="Add a phase, work in one, choose what of it is shown, or set when elements are built and demolished.", menu="BIM > Phases")
def bphase(ctx):
    got = phases.summary(_h(ctx))
    ctx.say("Phases: %s. Shown: %s." % ("; ".join("%s %s%s" % (x["id"], x["name"], " (now)" if x["id"] == got["now"] else "") for x in got["list"]), got["filter"]))
    r = yield ctx.keyword("Phase option", ["Now", "Add", "Show", "Built", "Demolished"], "Now")
    if r.kind != "keyword":
        return
    if r.value == "Show":
        k = yield ctx.keyword("Show", ["All", "Complete", "Before", "Changes"], "All")
        if k.kind == "keyword":
            _run(ctx, lambda h: phases.show(h, "", k.value.lower()))
        return
    ids = None
    if r.value in ("Built", "Demolished"):
        t = yield ctx.text("Enter element ids separated by spaces")
        if t.kind != "text":
            return
        ids = _ids(t.value)
    n = yield ctx.text("Enter the name of the new phase" if r.value == "Add" else "Enter the phase")
    if n.kind != "text":
        return
    name = n.value.strip()
    if r.value == "Add":
        _run(ctx, lambda h: phases.add(h, name))
    elif r.value == "Now":
        _run(ctx, lambda h: phases.show(h, _phase_of(h, name)))
    else:
        done = _run(ctx, lambda h: phases.give(h, ids, **{"phase" if r.value == "Built" else "demolished": _phase_of(h, name)}))
        ctx.say("%d elements changed." % len(done))


@executes("bphase")
def bphase_exec(ctx, args):
    def go(h):
        params.names(args, ("add", "after", "now", "filter", "ids", "phase", "demolished", "remove"), "bphase")
        if args.get("add"):
            phases.add(h, args["add"], _phase_of(h, args.get("after")))
        if args.get("remove"):
            phases.remove(h, _phase_of(h, args["remove"]))
        if args.get("ids"):
            phases.give(h, list(args["ids"]), _phase_of(h, args["phase"]) if args.get("phase") else None, _phase_of(h, args["demolished"]) if args.get("demolished") is not None else None)
        if args.get("now") or args.get("filter"):
            phases.show(h, _phase_of(h, args.get("now")), str(args.get("filter") or ""))
        return phases.summary(h)

    return _run(ctx, go) if args else phases.summary(_h(ctx))


@command("bworkset", group=GROUP, label="Building Worksets", description="Name a part of the building, put elements in it, hide it in the 3D view or close it to changes.", menu="BIM > Worksets")
def bworkset(ctx):
    got = worksets.summary(_h(ctx))
    ctx.say("Worksets: %s." % "; ".join("%s, %d elements%s%s" % (w["name"], w["elements"], "" if w["visible"] else ", hidden", ", closed" if w["locked"] else "") for w in got["list"]))
    r = yield ctx.keyword("Workset option", ["Add", "Give", "Use", "Hide", "Show", "Close", "Open"], "Add")
    if r.kind != "keyword":
        return
    n = yield ctx.text("Enter the name of the workset")
    if n.kind != "text":
        return
    name = n.value.strip()
    if r.value == "Give":
        t = yield ctx.text("Enter element ids separated by spaces")
        if t.kind == "text":
            _run(ctx, lambda h: worksets.give(h, _ids(t.value), name))
    elif r.value == "Add":
        _run(ctx, lambda h: worksets.add(h, name))
    else:
        v = {"Use": {"active": True}, "Hide": {"visible": False}, "Show": {"visible": True}, "Close": {"locked": True}, "Open": {"locked": False}}[r.value]
        _run(ctx, lambda h: worksets.edit(h, name, v))


@executes("bworkset")
def bworkset_exec(ctx, args):
    def go(h):
        params.names(args, ("add", "workset", "ids", "name", "visible", "locked", "active", "remove"), "bworkset")
        if args.get("add"):
            worksets.add(h, args["add"])
        if args.get("remove"):
            worksets.remove(h, str(args["remove"]))
        w = str(args.get("workset") or args.get("add") or "")
        if args.get("ids"):
            worksets.give(h, list(args["ids"]), w)
        v = {k: args[k] for k in ("name", "visible", "locked", "active") if k in args}
        if v:
            worksets.edit(h, w, v)
        return worksets.summary(h)

    return _run(ctx, go) if args else worksets.summary(_h(ctx))


@command("broomtype", group=GROUP, label="Building Room Types", description="Make a type of room that gives its rooms a floor, a ceiling and finishes and keeps them, or give it to rooms.", menu="BIM > Room Types")
def broomtype(ctx):
    got = roomtypes.summary(_h(ctx))
    ctx.say("Room types: %s." % ("; ".join("%s, %d rooms" % (t["name"], t["rooms"]) for t in got) or "none"))
    r = yield ctx.keyword("Room type option", ["Add", "Give", "Remove"], "Add")
    if r.kind != "keyword":
        return
    n = yield ctx.text("Enter the name of the room type")
    if n.kind != "text":
        return
    name = n.value.strip()
    if r.value == "Give":
        t = yield ctx.text("Enter room ids separated by spaces")
        if t.kind == "text":
            _run(ctx, lambda h: roomtypes.give(h, _ids(t.value), name))
        return
    if r.value == "Remove":
        _run(ctx, lambda h: roomtypes.remove(h, name))
        return
    f = yield ctx.distance("Specify the floor thickness, 0 for none", default=20.0)
    m = yield ctx.text("Enter the floor material")
    c = yield ctx.distance("Specify the ceiling height, 0 for none", default=2500.0)
    raw = {"name": name}
    if f.kind in ("distance", "number") and float(f.value) > 0:
        raw["floor"] = {"thickness": float(f.value), **({"material": m.value.strip()} if m.kind == "text" and m.value.strip() else {})}
    if c.kind in ("distance", "number") and float(c.value) > 0:
        raw["ceiling"] = {"height": float(c.value)}
    _run(ctx, lambda h: roomtypes.add(h, raw))


@executes("broomtype")
def broomtype_exec(ctx, args):
    def go(h):
        own = ("name", "floor", "ceiling", "finishes", *roomtypes.TEXTS)
        params.names(args, ("room_type", "rooms", "remove", *own), "broomtype")
        raw = {k: args[k] for k in own if k in args}
        tid = str(args.get("room_type") or "")
        if args.get("remove"):
            return roomtypes.remove(h, str(args["remove"]))
        if raw:
            tid = (roomtypes.edit(h, tid, raw) if tid else roomtypes.add(h, raw))["id"]
        if args.get("rooms"):
            roomtypes.give(h, list(args["rooms"]), tid)
        return roomtypes.summary(h)

    return _run(ctx, go) if args else roomtypes.summary(_h(ctx))
