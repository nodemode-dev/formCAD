import re

from app.cmd import constraint_flow as F
from app.cmd.context import CommandError
from app.cmd.commands.constraints_geom import pick
from app.cmd.prompts import Prompt
from app.cmd.registry import command, executes
from app.param import adapt, intent, marks, ops
from app.param import sketch as K
from app.param import store as S
from app.param import units as U
from app.solve.errors import SolverFault

TYPES = ("Linear", "ALigned", "Horizontal", "Vertical", "Angular", "Radius", "Diameter")
KIND_OF = {"linear": "linear", "aligned": "distance", "horizontal": "hdistance", "vertical": "vdistance", "angular": "angle", "radius": "radius", "diameter": "diameter"}
SHORT = {"linear": "dclinear", "aligned": "dcaligned", "horizontal": "dchorizontal", "vertical": "dcvertical", "angular": "dcangular", "radius": "dcradius", "diameter": "dcdiameter"}


def end_points(d, refs):
    pts = []
    for h, part in refs:
        ent = d.get(h)
        if ent is None:
            return None
        if part in ("whole",) or part.startswith("s"):
            if ent.kind == "line":
                pts.extend([marks.point_of(ent, "start"), marks.point_of(ent, "end")])
            elif ent.kind == "lwpolyline" and part.startswith("s") and part[1:].isdigit():
                i = int(part[1:])
                n = len(ent.vertices)
                pts.extend([ent.vertices[i]["p"][:2], ent.vertices[(i + 1) % n]["p"][:2]])
            else:
                return None
        else:
            pts.append(marks.point_of(ent, part))
    return pts


def resolve_kind(d, word, refs):
    kind = KIND_OF[word]
    if kind != "linear":
        return kind
    pts = end_points(d, refs)
    if not pts or len(pts) < 2:
        raise CommandError("Linear needs two points or a line.")
    return "hdistance" if abs(pts[-1][0] - pts[0][0]) >= abs(pts[-1][1] - pts[0][1]) else "vdistance"


def expand_object(ctx, ref):
    ent = ctx.d.get(ref[0])
    part = ref[1]
    if ent.kind == "arc" and part == "whole":
        return [[ref[0], "start"], [ref[0], "end"]]
    if ent.kind == "line" or (ent.kind == "lwpolyline" and part.startswith("s")):
        return [ref]
    if part == "whole":
        raise CommandError("*Invalid selection*")
    return [ref]


def gather(ctx, word):
    if word in ("linear", "aligned", "horizontal", "vertical"):
        w, a = yield from pick(ctx, "Select object", "object", ["Points"])
        if w == "Points":
            _, a = yield from pick(ctx, "Specify first constraint point", "point")
            if a is None:
                return None
            _, b = yield from pick(ctx, "Specify second constraint point", "either" if word == "aligned" else "point")
            return None if b is None else [a, b]
        return None if a is None else expand_object(ctx, a)
    if word == "angular":
        _, a = yield from pick(ctx, "Select first line or arc", "object")
        if a is None:
            return None
        if ctx.d.get(a[0]).kind == "arc":
            return [[a[0], "whole"]]
        _, b = yield from pick(ctx, "Select second line", "object")
        return None if b is None else [a, b]
    _, a = yield from pick(ctx, "Select arc or circle", "object")
    return None if a is None else [[a[0], "whole"]]


def measured(ctx, kind, refs):
    net = adapt.load(ctx.d, seeds=[h for h, _ in refs])
    try:
        return net.sk.measure(kind, net.refs(refs))
    except (SolverFault, S.ParamError) as err:
        raise CommandError(str(err))


def split_entry(text):
    named = re.match(r"^\s*(\w*)\s*=(?!=)(.*)$", text)
    if named:
        return named.group(1) or None, named.group(2).strip()
    return None, text.strip()


def finish(ctx, kind, refs, text=None, driving=True, name=None, sketch=None, value=None, force=False, strict=False):
    label, expr = split_entry(text) if text else (None, "")
    more = {"label": name or label, "sketch": sketch}
    try:
        K.adopt(ctx.d)
        res = ops.add_constraint(ctx.d, kind, refs, expr=expr or None, value=value, driving=driving, force=force, **more)
    except ops.Refused as err:
        why = err.explanation or {}
        if not driving or not why or strict and why["kind"] == "conflict":
            F.fail(ctx, err)
        res = ops.add_constraint(ctx.d, kind, refs, driving=False, **more)
        res["driven_because"] = [c["text"] for c in why["constraints"] if not c.get("new")]
        ctx.say("%s was added as a driven dimension: it shows the size but does not set it, because the size already follows from %s." % (res["label"], ", ".join(res["driven_because"][:4]) or "the other relations"))
    except (S.ParamError, ValueError) as err:
        F.fail(ctx, err)
    shown = res.get("expr") or U.format_value(res.get("value") or 0.0)
    ctx.say("%s = %s" % (res["label"], shown))
    return res


def make(word):
    def run(ctx):
        refs = yield from gather(ctx, word)
        if refs is None:
            return
        yield from ask_size(ctx, resolve_kind(ctx.d, word, refs), refs)

    return run


def ask_size(ctx, kind, refs, turns=False):
    ask = "Enter dimension value or name=expression (Reference for a driven dimension%s)" % (", Horizontal, Vertical or Aligned to turn it" if turns else "")
    while True:
        meas = measured(ctx, kind, refs)
        shown = U.format_value(meas, 4)
        r = yield Prompt(ask, ("text",), [], shown, shown, free_text=True)
        if r.kind not in ("text", "number"):
            return
        text = str(r.value)
        word = text.strip().lower()
        turned = {"h": "hdistance", "horizontal": "hdistance", "v": "vdistance", "vertical": "vdistance", "a": "distance", "aligned": "distance"}.get(word) if turns else None
        if turned:
            kind = turned
            continue
        if word in ("r", "reference"):
            finish(ctx, kind, refs, driving=False)
        elif r.from_default:
            finish(ctx, kind, refs, value=float(U.format_value(meas)))
        elif not resized(ctx, kind, refs, text):
            finish(ctx, kind, refs, text=text)
        return


def resized(ctx, kind, refs, text) -> bool:
    """A new size for something that already has a dimension changes that dimension."""
    kinds = ("radius", "diameter") if kind in ("radius", "diameter") else (kind,)
    want = sorted((int(h), str(p)) for h, p in refs)
    have = next((r for r in S.dim_records(ctx.d) if r["kind"] in kinds and r.get("driving", True) and not r.get("dangling") and sorted((int(h), str(p)) for h, p in r["refs"]) == want), None)
    label, expr = split_entry(text)
    if have is None or label or not expr:
        return False
    if have["kind"] != kind:
        expr = ("%s / 2" if kind == "diameter" else "%s * 2") % ("(%s)" % expr if not expr.replace(".", "", 1).isdigit() else expr)
    res = F.guard_call(ctx, ops.set_dimension, have["label"], expr)
    ctx.say("%s = %s" % (res["name"], U.format_value(res["value"])))
    return True


def side_of(d, ref):
    ent = d.get(ref[0])
    return next((p for p in intent.pieces(ent) if p.part == ref[1]), None)


def smart(d, a, b=None):
    """What a size between the picked things is: (kind, references, whether it can be turned)."""
    alone = b is None or a[0] == b[0] and d.get(a[0]).kind != "lwpolyline"
    if d.get(a[0]).kind in ("line", "arc") and (a[1] == "mid" or alone):
        a = [a[0], "whole"]
    if b and d.get(b[0]).kind in ("line", "arc") and b[1] == "mid":
        b = [b[0], "whole"]
    p, q = side_of(d, a), side_of(d, b) if b else None
    if alone or a == b:
        if p is None:
            raise CommandError("Pick a second object to measure a point to.")
        return {"line": "distance", "arc": "radius", "circle": "diameter"}[p.kind], [a], False
    ends = []
    for ref, side in ((a, p), (b, q)):
        if side is not None and side.kind != "line":
            ref = [ref[0], "center" if ref[1] == "whole" else "c" + ref[1][1:]]
        ends.append((ref, side if side is not None and side.kind == "line" else None))
    (ra, la), (rb, lb) = ends
    if la is not None and lb is not None:
        u, v = intent.unit(la.a, la.b), intent.unit(lb.a, lb.b)
        if abs(u[0] * v[1] - u[1] * v[0]) > 1e-9:
            return "angle", [ra, rb], False
        return "distance", [ra, [rb[0], lb.ends[0]]], False
    return "distance", [ra, rb], la is None and lb is None


@command("sketchdim", aliases=("smartdim",), group="constraints", label="Sketch dimension", description="Pick a line, arc, circle or two things and give the size: it drives the geometry.", menu="Parametric > Sketch Dimension")
def sketchdim(ctx):
    _, a = yield from pick(ctx, "Select a line, arc, circle or point", "either")
    if a is None:
        return
    _, b = yield from pick(ctx, "Select a second object, or press Enter to size the first", "either")
    kind, refs, turns = smart(ctx.d, a, b)
    yield from ask_size(ctx, kind, refs, turns)


@executes("sketchdim")
def sketchdim_exec(ctx, args):
    refs = F.refs_from_args(args)
    if not refs or len(refs) > 2:
        raise CommandError("Name one or two objects to dimension in refs.")
    kind, refs, _turns = smart(ctx.d, *refs)
    text, value = args.get("expr"), args.get("value")
    return finish(ctx, kind, refs, text=str(text) if text not in (None, "") else None, driving=bool(args.get("driving", True)), name=args.get("name"), sketch=args.get("sketch"), value=value, strict=True)


def make_exec(word):
    def exe(ctx, args):
        refs = F.refs_from_args(args)
        if not refs:
            raise CommandError("Name the objects to dimension in refs.")
        w = str(args.get("type") or word).lower()
        if w not in KIND_OF:
            raise CommandError("Unknown dimension type.")
        kind = resolve_kind(ctx.d, w, refs)
        text = args.get("expr")
        value = args.get("value")
        return finish(ctx, kind, refs, text=str(text) if text not in (None, "") else None, driving=bool(args.get("driving", True)), name=args.get("name"), sketch=args.get("sketch"), value=value, force=bool(args.get("force")), strict=True)

    return exe


for _w, _n in SHORT.items():
    command(_n, group="constraints", label="%s dimension constraint" % _w.title(), description="Add a %s dimension that drives the geometry." % _w, menu="Parametric > Dimensional > %s" % _w.title())(make(_w))
    executes(_n)(make_exec(_w))


@command("dimconstraint", aliases=("dcon",), group="constraints", label="Dimensional constraint", description="Add a dimension that drives the geometry.", menu="Parametric > Dimensional Constraints")
def dimconstraint(ctx):
    r = yield ctx.keyword("Select a dimension constraint type", list(TYPES), default="ALigned")
    if r.kind not in ("keyword", "text"):
        return
    word = str(r.value).lower()
    if word not in KIND_OF:
        raise CommandError("Unknown dimension type.")
    yield from make(word)(ctx)


@executes("dimconstraint")
def dimconstraint_exec(ctx, args):
    return make_exec(str(args.get("type") or "aligned").lower())(ctx, args)
