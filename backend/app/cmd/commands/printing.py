from app.additive import jobs, making, planning, service, store
from app.additive import settings as cfg
from app.cmd.commands.additive import ERRORS, ask_plate, plate_of
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.meshes.core import MeshError
from app.solid.work import SolidError

GROUP = "solids"
MENU = "Manufacture > Additive > "
THREAD_KINDS = {"Pair": "pair", "Screw": "hex_screw", "Socket": "socket_screw", "Nut": "nut", "Rod": "rod", "Hole": "hole"}


def run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except (*ERRORS, MeshError, SolidError) as err:
        raise CommandError(str(err))


def one(args: dict, key: str, what: str) -> int:
    value = args.get(key)
    try:
        return int(value)
    except (TypeError, ValueError):
        raise CommandError("Give %s, %s." % (key, what))


def pick(ctx, message):
    sel = yield ctx.select(message)
    if sel.kind != "selection":
        return None
    kinds = service.bodies.KINDS
    found = [int(h) for h in sel.value if ctx.d.get(int(h)) is not None and ctx.d.get(int(h)).kind in kinds]
    if not found:
        raise CommandError("Select a solid or a mesh.")
    return found[0]


@command("printcheck", aliases=("printview",), group=GROUP, label="Check for Printing", description="Measure what a build plate needs: overhang and support, thin walls, room on the bed, overlapping and open parts.", menu=MENU + "Check for Printing")
def check_cmd(ctx):
    pid = yield from ask_plate(ctx)
    return check_run(ctx, {"plate": pid})


@executes("printcheck")
def check_run(ctx, args):
    tid = run(plate_of, ctx, {"plate": args.get("plate")})
    try:
        wall = float(args.get("wall") or 0.0)
    except (TypeError, ValueError):
        raise CommandError("wall is the thinnest wall in millimetres.")
    rep = run(planning.look, ctx.doc, tid, wall, ctx.runner)
    rep["advice"] = planning.advice_lines(rep)
    ctx.say("PRINTCHECK: %d part%s on plate %s, %.0f mm2 needs support, about %.0f mm3 of support." % (len(rep["items"]), "" if len(rep["items"]) == 1 else "s", tid, rep["overhang_area_mm2"], rep["support_volume_mm3"]))
    for line in rep["advice"][:12]:
        ctx.say(line)
    if not rep["advice"]:
        ctx.say("Nothing stands in the way of printing this plate.")
    return rep


@command("printplace", aliases=("autoplace",), group=GROUP, label="Best Position for Printing", description="Turn every part of a build plate to the side that needs the least support and arrange them; parts that find no room go on a further plate.", menu=MENU + "Best Position")
def place_cmd(ctx):
    pid = yield from ask_plate(ctx)
    k = yield ctx.keyword("Aim for", ["Balanced", "Quality", "Speed", "Strength", "Metal"], "Balanced")
    if k.kind != "keyword":
        return
    return place_run(ctx, {"plate": pid, "preset": str(k.value).lower()})


@executes("printplace")
def place_run(ctx, args):
    tid = run(plate_of, ctx, {"plate": args.get("plate")})
    out = run(planning.autoplace, ctx.doc, ctx.d, tid, str(args.get("preset") or "balanced").lower(), ctx.runner)
    for b in out["bodies"][:12]:
        ctx.say("%s: %s, about %.0f mm3 of support, %.1f mm tall." % (b["name"], b["label"].lower(), b["support_volume_mm3"], b["height_mm"]))
    say_spread(ctx, "PRINTPLACE", out)
    return out


def say_spread(ctx, name, out):
    if len(out["plates"]) > 1:
        ctx.say("%s: one plate was full; the parts are on the plates %s." % (name, ", ".join(out["plates"])))
    if out["too_large"]:
        ctx.say("%s: %d part%s too large for the bed. Split with PRINTSPLIT." % (name, len(out["too_large"]), " is" if len(out["too_large"]) == 1 else "s are"))


@command("printfill", group=GROUP, label="Fill the Plate", description="Put every visible part that is on no plate yet on a build plate, and take off parts that are gone or hidden.", menu=MENU + "Fill the Plate")
def fill_cmd(ctx):
    pid = yield from ask_plate(ctx)
    return fill_run(ctx, {"plate": pid})


@executes("printfill")
def fill_run(ctx, args):
    out = run(planning.fill, ctx.doc, ctx.d, run(plate_of, ctx, {"plate": args.get("plate")}), ctx.runner)
    ctx.say("PRINTFILL: %d added, %d taken off." % (out["added"], out["removed"]))
    say_spread(ctx, "PRINTFILL", out)
    return out


@command("printcopies", group=GROUP, label="Copies to Print", description="Set how many copies of a part a build plate holds; what finds no room goes on a further plate.", menu=MENU + "Copies")
def copies_cmd(ctx):
    body = yield from pick(ctx, "Select the part")
    if body is None:
        return
    n = yield ctx.number("Number of copies", default=2, integer=True, minimum=1, maximum=jobs.LIMITS["items"][0])
    if n.kind != "number":
        return
    return copies_run(ctx, {"body": body, "count": int(n.value)})


@executes("printcopies")
def copies_run(ctx, args):
    body = one(args, "body", "the handle of the part")
    count = one(args, "count", "the number of copies")
    tid = run(plate_of, ctx, {"plate": args.get("plate")})
    out = run(planning.copies, ctx.doc, ctx.d, tid, body, count, ctx.runner)
    ctx.say("PRINTCOPIES: %d cop%s." % (count, "y" if count == 1 else "ies"))
    say_spread(ctx, "PRINTCOPIES", out)
    return out


@command("printsplit", aliases=("splitforbed",), group=GROUP, label="Split for the Bed", description="Cut a part that is larger than the printer's bed into pieces that fit, with holes and loose pins that line them up. The whole part is hidden, not deleted.", menu=MENU + "Split for the Bed")
def split_cmd(ctx):
    body = yield from pick(ctx, "Select the part to split")
    if body is None:
        return
    k = yield ctx.yesno("Add pins that line up the pieces", "Yes")
    if k.kind != "keyword":
        return
    return split_run(ctx, {"body": body, "pins": k.value == "Yes"})


@executes("printsplit")
def split_run(ctx, args):
    body = one(args, "body", "the handle of the part")
    h = store.header(ctx.d)
    plate = store.find(h, "plates", args.get("plate")) or next((p for p in h["plates"] if any(it["body"] == body for it in p["items"])), h["plates"][0] if h["plates"] else None)
    s = run(service.profile_of, h, plate)["settings"] if plate else cfg.defaults()
    bed = run(store.vec2, args.get("bed"), plate["bed"] if plate else s["bed"])
    try:
        tall = float(args.get("height") or s["max_height"])
        pin_d, pin_depth = float(args.get("pin_diameter") or 5.0), float(args.get("pin_depth") or 8.0)
    except (TypeError, ValueError):
        raise CommandError("height, pin_diameter and pin_depth are numbers in millimetres.")
    out = run(making.split, ctx, body, bed, tall, args.get("pins") is not False, pin_d, pin_depth, args.get("gap"), args.get("planes"))
    ctx.say("PRINTSPLIT: %d pieces and %d pins. The whole part is hidden." % (len(out["pieces"]), len(out["pins"])))
    if out["cuts_without_pins"]:
        ctx.say("No room for pins at the cut %s." % ", ".join(out["cuts_without_pins"]))
    return out


@command("printthread", aliases=("threadprint",), group=GROUP, label="Printed Thread", description="Make a screw, nut, threaded rod or threaded hole with a real thread and a gap between screw and nut, so that they turn after printing.", menu=MENU + "Printed Thread")
def thread_cmd(ctx):
    k = yield ctx.keyword("Make", list(THREAD_KINDS), "Pair")
    if k.kind != "keyword":
        return
    args = {"kind": THREAD_KINDS[k.value]}
    if args["kind"] == "hole":
        args["body"] = yield from pick(ctx, "Select the part that gets the hole")
        if args["body"] is None:
            return
    t = yield ctx.text("Size, such as M8 or M10x1", "M8")
    if t.kind != "text":
        return
    args["size"] = str(t.value).strip()
    if args["kind"] == "hole":
        p = yield ctx.point("Middle of the opening on the top of the part")
        if p.kind != "point":
            return
        args["at"] = list(p.value)
        n = yield ctx.text("Depth in millimetres (Enter goes through)", "")
        if n.kind == "text" and str(n.value or "").strip():
            args["length"] = str(n.value).strip()
    elif args["kind"] != "nut":
        n = yield ctx.number("Length in millimetres", default=20.0, positive=True)
        if n.kind != "number":
            return
        args["length"] = float(n.value)
    g = yield ctx.number("Gap on each side in millimetres", default=planning.play(ctx.d)["thread"], minimum=0.0, maximum=planning.MAX_PLAY)
    if g.kind != "number":
        return
    args["gap"] = float(g.value)
    return thread_run(ctx, args)


@executes("printthread")
def thread_run(ctx, args):
    out = run(making.thread, ctx, {k: args.get(k) for k in ("kind", "size", "diameter", "pitch", "length", "gap", "mate", "hand", "at", "axis", "body")})
    ctx.say("PRINTTHREAD: thread %g by %g mm with a gap of %g mm on each side%s." % (out["diameter_mm"], out["pitch_mm"], out["gap_mm"], ", half of it on this part" if out["gap_on_each_part_mm"] < out["gap_mm"] else ""))
    if out.get("replaced"):
        ctx.say("The solid is hidden; a mesh with the thread stands in its place.")
    return out


@command("printfit", aliases=("fitwithgap",), group=GROUP, label="Fit with a Gap", description="Cut the room for one part out of another, larger by the gap on every side, so that they go together after printing.", menu=MENU + "Fit with a Gap")
def fit_cmd(ctx):
    body = yield from pick(ctx, "Select the outer part, which is cut")
    if body is None:
        return
    tool = yield from pick(ctx, "Select the inner part, which stays")
    if tool is None:
        return
    g = yield ctx.number("Gap on each side in millimetres", default=planning.play(ctx.d)["parts"], minimum=0.0, maximum=planning.MAX_PLAY)
    if g.kind != "number":
        return
    return fit_run(ctx, {"body": body, "tool": tool, "gap": float(g.value)})


@executes("printfit")
def fit_run(ctx, args):
    out = run(making.fit, ctx, one(args, "body", "the outer part, which is cut"), one(args, "tool", "the inner part, which stays"), args.get("gap"))
    ctx.say("PRINTFIT: gap %g mm, measured %.3g mm; %.0f mm3 cut away." % (out["gap_mm"], out["measured_gap_mm"], out["removed_mm3"]))
    if out["pieces"] > 1:
        ctx.say("The outer part has %d separate pieces now." % out["pieces"])
    if out["replaced"]:
        ctx.say("The outer solid is hidden; a mesh with the cut stands in its place.")
    return out


@command("printgap", group=GROUP, label="Gap Between Parts", description="Measure the smallest gap between two bodies, or how much they overlap.", menu=MENU + "Gap Between Parts", undoable=False)
def gap_cmd(ctx):
    a = yield from pick(ctx, "Select the first part")
    if a is None:
        return
    b = yield from pick(ctx, "Select the second part")
    if b is None:
        return
    return gap_run(ctx, {"body": a, "other": b})


@executes("printgap")
def gap_run(ctx, args):
    out = run(making.between, ctx.doc, one(args, "body", "the first part"), one(args, "other", "the second part"))
    if out["overlap_mm3"] > 0:
        ctx.say("PRINTGAP: the parts overlap by %.4g mm3." % out["overlap_mm3"])
    elif out["further_than"]:
        ctx.say("PRINTGAP: the parts are more than %g mm apart." % out["further_than"])
    else:
        ctx.say("PRINTGAP: %.4g mm." % out["gap_mm"])
    return out


@command("printplay", group=GROUP, label="Printing Gaps", description="Set the gap on each side that this drawing uses between printed parts and between screw and nut.", menu=MENU + "Printing Gaps")
def play_cmd(ctx):
    now = planning.play(ctx.d)
    a = yield ctx.number("Gap on each side between parts in millimetres", default=now["parts"], minimum=0.0, maximum=planning.MAX_PLAY)
    if a.kind != "number":
        return
    b = yield ctx.number("Gap on each side between screw and nut in millimetres", default=now["thread"], minimum=0.0, maximum=planning.MAX_PLAY)
    if b.kind != "number":
        return
    return play_run(ctx, {"parts": float(a.value), "thread": float(b.value)})


@executes("printplay")
def play_run(ctx, args):
    out = run(planning.set_play, ctx.d, args.get("parts"), args.get("thread"))
    ctx.say("PRINTPLAY: %g mm between parts, %g mm between screw and nut, on each side." % (out["parts"], out["thread"]))
    return out


@command("sendtoslicer", group="additive", label="Send to Slicer", description="Write the build plate as a 3MF file and open it in the slicer of this computer.", menu=MENU + "Send to Slicer")
def send_cmd(ctx):
    pid = yield from ask_plate(ctx)
    return send_run(ctx, {"plate": pid})


@executes("sendtoslicer")
def send_run(ctx, args):
    if jobs.restricted(ctx.runner):
        raise CommandError("Only a person can start a program from here. Write the 3MF file with ADDITIVEEXPORT instead.")
    out = run(planning.send, ctx.doc, run(plate_of, ctx, {"plate": args.get("plate")}), ctx.runner)
    ctx.say("SENDTOSLICER: opened %s%s." % (out["path"], " in %s" % out["program"] if out["program"] else ""))
    for line in out["warnings"]:
        ctx.say(line)
    return out

