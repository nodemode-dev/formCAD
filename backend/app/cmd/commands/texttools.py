import math
import re

from app.cmd.commands import modify
from app.cmd.commands import text_common as tc
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc.entities import MText

PLACES = ["Left", "Center", "Middle", "Right", "TL", "TC", "TR", "ML", "MC", "MR", "BL", "BC", "BR"]
FLAT = {"Left": "BL", "Center": "BC", "Middle": "MC", "Right": "BR"}
CODES = {(v[0], v[1]): k for k, v in tc.JUSTIFY.items()}
HEIGHTS = re.compile(r"\\H([0-9.]+);")


def _texts(ctx, handles, kinds=("text", "mtext", "attdef")) -> list:
    return [e for e in ctx.editable(handles) if e.kind in kinds]


def _spot(ctx, e) -> tuple:
    g = tc.shape_of(ctx, e)[0]
    return g["insert"] if e.kind != "mtext" else g["box"][0]


def _escaped(text) -> str:
    return str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def _local(p, rot) -> tuple:
    c, s = math.cos(rot), math.sin(rot)
    return p[0] * c + p[1] * s, -p[0] * s + p[1] * c


def _place_of(e) -> str:
    return tc.ATTACH_NAMES.get(int(e.attachment), "TL") if e.kind == "mtext" else CODES.get((int(e.halign), int(e.valign)), "Left")


def justify(ctx, e, place) -> bool:
    if e.kind != "mtext" and _place_of(e) in ("Align", "Fit"):
        return False
    before = _spot(ctx, e)
    live = ctx.d.modify(e.handle)
    if e.kind == "mtext":
        live.attachment = tc.ATTACH[FLAT.get(place, place)]
        after = _spot(ctx, live)
        live.position = [live.position[0] + before[0] - after[0], live.position[1] + before[1] - after[1], live.position[2] if len(live.position) > 2 else 0.0]
        return True
    z = live.position[2] if len(live.position) > 2 else 0.0
    ha, va, _m = tc.JUSTIFY[place]
    live.halign, live.valign = ha, va
    if place == "Left":
        live.align_point = None
        live.position = [float(before[0]), float(before[1]), z]
        return True
    live.align_point = [float(before[0]), float(before[1]), z]
    after = _spot(ctx, live)
    live.align_point = [2 * before[0] - after[0], 2 * before[1] - after[1], z]
    live.position = [float(before[0]), float(before[1]), z]
    return True


def justify_all(ctx, handles, place) -> dict:
    rows = _texts(ctx, handles)
    if not rows:
        raise CommandError("Select at least one text object.")
    n = sum(justify(ctx, e, place) for e in rows)
    if n < len(rows):
        ctx.say("%d aligned or fitted text(s) were left as they are." % (len(rows) - n))
    ctx.say("%d text object(s) justified." % n)
    return {"changed": n}


def resize(ctx, e, height, place=None) -> bool:
    if not (height > 0 and math.isfinite(height)):
        raise CommandError("Height must be positive.")
    was = _place_of(e)
    if was == "Align":
        return False
    if place and was != "Fit":
        justify(ctx, e, place)
    live = ctx.d.modify(e.handle)
    k = height / live.height
    live.height = float(height)
    if e.kind == "mtext":
        live.width = float(live.width) * k
        live.contents = HEIGHTS.sub(lambda m: "\\H%.10g;" % (float(m.group(1)) * k), live.contents)
    elif was != "Fit":
        tc.settle_insertion(ctx, e.handle)
    if place and was != "Fit":
        justify(ctx, e, was)
    return True


def scale_all(ctx, handles, height=None, factor=None, place=None) -> dict:
    rows = _texts(ctx, handles)
    if not rows:
        raise CommandError("Select at least one text object.")
    n = sum(resize(ctx, e, float(height) if height is not None else e.height * float(factor), place) for e in rows)
    ctx.say("%d text object(s) resized." % n)
    return {"changed": n}


def join(ctx, handles, single=True) -> dict:
    rows = _texts(ctx, handles, ("text", "mtext"))
    if not any(e.kind == "text" for e in rows):
        raise CommandError("Select at least one single-line text.")
    made = []
    for part in ([rows] if single else [[e] for e in rows if e.kind == "text"]):
        made.append(_one_mtext(ctx, part))
    for e in rows if single else [e for e in rows if e.kind == "text"]:
        ctx.d.erase_entity(e.handle)
    ctx.say("%d text object(s) joined into %d multiline text(s)." % (len(rows), len(made)) if single else "%d text object(s) converted." % len(made))
    return {"created": made}


def _one_mtext(ctx, part) -> int:
    lead = next((e for e in part if e.kind == "text"), part[0])
    rot = float(lead.rotation)
    boxes = []
    for e in part:
        g = tc.shape_of(ctx, e)[0]
        corners = [_local(p, rot) for p in g["box"]]
        base = _local(g["insert"], rot)
        boxes.append((e, min(p[0] for p in corners), max(p[0] for p in corners), base[1] if e.kind == "text" else max(p[1] for p in corners) - e.height))
    boxes.sort(key=lambda b: (-b[3], b[1]))
    lines = []
    for b in boxes:
        if lines and abs(lines[-1][0][3] - b[3]) <= 0.25 * lead.height:
            lines[-1].append(b)
        else:
            lines.append([b])
    text = []
    for line in lines:
        words = []
        for e, _x0, _x1, _y in line:
            body = e.contents if e.kind == "mtext" else _escaped(e.text)
            size = "\\H%.10g;" % e.height if abs(e.height - lead.height) > 1e-9 * lead.height else ""
            words.append("{%s%s}" % (size, body) if size else body)
        text.append(" ".join(words))
    steps = sorted(lines[i][0][3] - lines[i + 1][0][3] for i in range(len(lines) - 1))
    pitch = steps[len(steps) // 2] / (tc.PITCH * lead.height) if steps else 1.0
    left = min(b[1] for b in boxes)
    right = max(b[2] for b in boxes)
    halves = {int(e.halign) for e in part if e.kind == "text"}
    col = {1: 1, 4: 1, 2: 2}.get(halves.pop(), 0) if len(halves) == 1 else 0
    x = (left, (left + right) / 2, right)[col]
    top = lines[0][0][3] + lead.height
    c, s = math.cos(rot), math.sin(rot)
    made = MText(position=[x * c - top * s, x * s + top * c, lead.position[2] if len(lead.position) > 2 else 0.0], height=lead.height, width=0.0, attachment=1 + col, rotation=rot, style=lead.style, contents="\\P".join(text), line_spacing=min(4.0, max(0.25, pitch)), line_spacing_style=2 if len(lines) > 1 else 1)
    for f in ("layer", "color", "linetype", "lineweight", "ltscale", "transparency", "plot_style"):
        setattr(made, f, getattr(lead, f))
    h = ctx.d.add_entity(made, ctx.doc.current_space)
    if col == 0:
        ink = min(_local(p, rot)[0] for p in tc.shape_of(ctx, made)[0]["box"])
        if abs(ink - x) > 1e-9:
            made.move_by([(x - ink) * c, (x - ink) * s, 0.0])
    return h


def number(ctx, handles, start=1, step=1, mode="Prefix", find="", order="Select") -> dict:
    rows = _texts(ctx, handles, ("text", "mtext"))
    if not rows:
        raise CommandError("Select at least one text object.")
    if order == "X":
        rows.sort(key=lambda e: (e.position[0], -e.position[1]))
    elif order == "Y":
        rows.sort(key=lambda e: (-e.position[1], e.position[0]))
    value = start
    n = 0
    for e in rows:
        mark = "%.10g" % value
        field = "contents" if e.kind == "mtext" else "text"
        old = getattr(e, field)
        if mode == "Prefix":
            new = "%s %s" % (mark, old)
        elif mode == "Suffix":
            new = "%s %s" % (old, mark)
        elif mode == "Overwrite":
            new = mark
        elif find and find in old:
            new = old.replace(find, mark, 1)
        else:
            continue
        setattr(ctx.d.modify(e.handle), field, tc.check_text(new, tc.MAX_CONTENTS if e.kind == "mtext" else tc.MAX_TEXT))
        value += step
        n += 1
    ctx.say("%d text object(s) numbered." % n)
    return {"changed": n, "next": value}


def _ask_texts(ctx):
    s = yield ctx.select("Select text objects")
    return list(s.value) if s.kind == "selection" else []


def _place_word(value) -> str:
    raw = str(value or "").strip()
    place = tc.JUSTIFY_WORDS.get(raw.lower(), raw.upper())
    if place not in PLACES:
        raise CommandError("Justification must be one of: %s." % ", ".join(PLACES))
    return place


@command("txt2mtxt", group="modify", label="Convert Text to Mtext", description="Join single-line texts into one multiline text, in reading order.", menu="Tools > Extra Tools > Convert Text to Mtext")
def txt2mtxt(ctx):
    rows = yield from _ask_texts(ctx)
    if rows:
        join(ctx, rows)


@executes("txt2mtxt")
def txt2mtxt_exec(ctx, args):
    return join(ctx, modify.targets(ctx, args), args.get("single", True) is not False)


@command("justifytext", group="modify", label="Justify Text", description="Change the justification of texts without moving them.", menu="Modify > Object > Text > Justify")
def justifytext(ctx):
    rows = yield from _ask_texts(ctx)
    if not rows:
        return
    k = yield ctx.keyword("Enter a justification", PLACES, default="Left")
    if k.kind == "keyword":
        justify_all(ctx, rows, k.value)


@executes("justifytext")
def justifytext_exec(ctx, args):
    return justify_all(ctx, modify.targets(ctx, args), _place_word(args.get("justify") or args.get("option")))


@command("scaletext", group="modify", label="Scale Text", description="Change the height of texts, each about its own point.", menu="Modify > Object > Text > Scale")
def scaletext(ctx):
    rows = yield from _ask_texts(ctx)
    texts = _texts(ctx, rows)
    if not texts:
        return
    k = yield ctx.keyword("Enter the point to scale from", ["Existing"] + PLACES, default="Existing")
    if k.kind != "keyword":
        return
    place = None if k.value == "Existing" else k.value
    n = yield ctx.distance("Specify new height or", ["Match object", "Scale factor"], default=texts[0].height, positive=True)
    if n.kind == "number":
        scale_all(ctx, rows, height=n.value, place=place)
    elif n.kind == "keyword" and n.value == "Scale factor":
        f = yield ctx.number("Specify scale factor", default=2.0, positive=True)
        if f.kind == "number":
            scale_all(ctx, rows, factor=f.value, place=place)
    elif n.kind == "keyword":
        s = yield ctx.select("Select a text with the wanted height", pick_one=True)
        like = ctx.d.get(s.value[0]) if s.kind == "selection" and s.value else None
        if like is None or not hasattr(like, "height"):
            ctx.say("That is not a text.")
            return
        scale_all(ctx, rows, height=like.height, place=place)


@executes("scaletext")
def scaletext_exec(ctx, args):
    place = _place_word(args["base"]) if args.get("base") else None
    if (args.get("height") is None) == (args.get("factor") is None):
        raise CommandError("Give height or factor.")
    return scale_all(ctx, modify.targets(ctx, args), args.get("height"), args.get("factor"), place)


@command("tcount", group="modify", label="Number Text", description="Add running numbers to texts as a prefix, a suffix, a replacement or in place of a word.", menu="Modify > Object > Text > Number")
def tcount(ctx):
    rows = yield from _ask_texts(ctx)
    if not rows:
        return
    order = yield ctx.keyword("Sort selected objects by", ["X", "Y", "Select order"], default="Select order")
    start = yield ctx.number("Specify starting number", default=1)
    if start.kind != "number":
        return
    step = yield ctx.number("Specify increment", default=1)
    if step.kind != "number":
        return
    mode = yield ctx.keyword("Placement of numbers in text", ["Overwrite", "Prefix", "Suffix", "Find and replace"], default="Prefix")
    if mode.kind != "keyword":
        return
    find = ""
    if mode.value == "Find and replace":
        t = yield ctx.text("Enter text to find")
        if t.kind != "text":
            return
        find = str(t.value)
    number(ctx, rows, start.value, step.value, mode.value, find, order.value if order.kind == "keyword" else "")


@executes("tcount")
def tcount_exec(ctx, args):
    mode = str(args.get("mode", "prefix")).capitalize()
    if mode not in ("Prefix", "Suffix", "Overwrite", "Find"):
        raise CommandError("mode must be prefix, suffix, overwrite or find.")
    return number(ctx, modify.targets(ctx, args), float(args.get("start", 1)), float(args.get("step", 1)), mode, str(args.get("find", "")), str(args.get("sort", "")).upper())
