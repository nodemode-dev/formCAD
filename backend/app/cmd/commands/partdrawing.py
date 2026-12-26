import math

from app.cmd.commands import drawann as base
from app.cmd.commands import drawdetail
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import layouts
from app.drawann import autodims, drawview, holetable, partsheet, settings, titleblock, viewsrc
from app.drawann.partsheet import SheetError
from app.solid.work import SolidError
from app.views import ops as view_ops
from app.views.model import ViewError

TAKES = ("paper", "scale", "projection", "name", "dimensions", "title", "values")
TEXT = 3.0
FAULTS = (SheetError, SolidError, ViewError, layouts.LayoutError, settings.SettingsError, titleblock.TitleError)


def look(d) -> dict:
    """Dimension sizes in millimetres of paper, whatever the style of the drawing says."""
    inch = drawview.shown_mm(d) == 25.4
    return {"DIMSCALE": 1.0, "DIMTXT": TEXT, "DIMASZ": 2.5, "DIMEXO": 0.8, "DIMEXE": 1.5, "DIMGAP": 0.8, "DIMDEC": 3 if inch else 2, "DIMZIN": 0 if inch else 8, "DIMLUNIT": 2}


def scale_of(d, view) -> float:
    return viewsrc.provider_for(view).scale(d, view)


def start_of(ctx, view, rounds) -> dict:
    """Straight parts are measured from their lower left corner, round ones from their middle."""
    box = viewsrc.outline(ctx.d, view)
    if rounds and not any(partsheet.straight_at(ctx.d, view, a, box[a + s]) for a in (0, 1) for s in (0, 2)):
        ed = rounds[0]
        return {"p": [float(ed["c"][0]), float(ed["c"][1])], "link": {"e": ed["id"], "t": "center"}}
    return autodims.corner(ctx.doc, view)


def points(ctx, view, sunk) -> list:
    """Corners, hole centres and slot ends a view shows; the edges behind, when sunk is given, less those of holes."""
    d = ctx.d
    if sunk is None:
        slots = [ed for group in partsheet.arcs(d, view) for ed in group if partsheet.sweep(ed) > partsheet.SLOT]
        return autodims.features(ctx.doc, view, "all") + [{"p": [float(ed["c"][0]), float(ed["c"][1])], "link": {"e": ed["id"], "t": "center"}} for ed in slots]
    k = scale_of(d, view)
    out = []
    edges = viewsrc.edges(d, view)
    soft = {spot(p) for ed in edges if ed["type"] == "line" and str(ed.get("cls")).startswith("smooth") for p in ed["p"]}
    for ed in edges:
        if ed["type"] == "line" and ed.get("cls") == "sharp_h" and not any(all(partsheet.within(sunk, known_key(view, a, p, k)) for p in ed["p"]) for a in (0, 1)):
            out += [{"p": [float(p[0]), float(p[1])], "link": {"e": ed["id"], "t": t}} for p, t in zip(ed["p"], ("start", "end")) if spot(p) not in soft]
    return out


def spot(p) -> tuple:
    return round(float(p[0]), 3), round(float(p[1]), 3)


def known_key(view, axis, p, k):
    return partsheet.Known().key(view, axis, p, k)


def cover(ctx, view, known, rounds, holes) -> None:
    """The sides of round faces are named by their diameter, so they need no place of their own."""
    k = scale_of(ctx.d, view)
    for axis in (0, 1):
        for ed in rounds:
            for at in (float(ed["c"][axis]) - float(ed["r"]), float(ed["c"][axis]) + float(ed["r"])):
                if not partsheet.straight_at(ctx.d, view, axis, at):
                    known.places.add(known.key(view, axis, [at, at], k))
        for h in holes:
            r = max([s["d"] for s in h["steps"]] + [c["d"] for c in h.get("sinks") or []]) / 2.0 * k
            known.sunk.append(sorted(known.key(view, axis, [at, at], k) for at in (h["center"][axis] - r, h["center"][axis] + r)))


def ordinates(ctx, view, known, rounds, sunk=None) -> list:
    d, th = ctx.d, TEXT
    k = scale_of(d, view)
    datum = start_of(ctx, view, rounds)
    pts = points(ctx, view, sunk)
    box = viewsrc.outline(d, view)
    made = []
    for axis in (0, 1):
        row = [q for q in autodims.steps(pts, axis, datum) if not partsheet.near(known.places, known.key(view, axis, q["p"], k))]
        if not row:
            continue
        known.places.update(known.key(view, axis, q["p"], k) for q in row + [datum])
        had = known.rows.get((view.handle, axis))
        row = row if had else row + [datum]
        everyone = sorted(row + (had or []), key=lambda q: q["p"][axis])
        known.rows[(view.handle, axis)] = everyone
        for q, s in zip(everyone, autodims.spread([q["p"][axis] for q in everyone], 1.7 * th)):
            loc = [s, box[1] - 4.0 * th] if axis == 0 else [box[0] - 4.0 * th, s]
            if q in (had or []):
                e = d.modify(q["dim"])
                e.p14 = [loc[0], loc[1], 0.0]
                e.marks = {**e.marks, "text_off": s - q["p"][axis]}
                again(ctx, e)
                continue
            out = base.viewdim_exec(ctx, {"view": view.handle, "kind": "ordinate", "axis": "xy"[axis], "a": drawdetail.as_end(datum), "b": drawdetail.as_end(q), "location": loc, "marks": {autodims.SET: "ordinate", autodims.VIEW: view.handle, "text_off": s - q["p"][axis]}, "overrides": look(d)})
            q["dim"] = out["created"]
            made.append(out["created"])
    return made


def again(ctx, e) -> None:
    from app.dim import regen

    regen.refresh(ctx.doc, e, regen.make_context(ctx.doc), keep_block=False)


def behind(ctx, view, known) -> list:
    """Diameters that no view shows from the end: written across the shaft, in the middle of its length."""
    d = ctx.d
    k = scale_of(d, view)
    made = []
    lines = [ed for ed in viewsrc.edges(d, view) if ed["type"] == "line" and ed.get("style") == "silhouette"]
    for i, one in enumerate(lines):
        for two in lines[i + 1:]:
            for axis in (0, 1):
                a, b = one["p"][0][axis], two["p"][0][axis]
                flat = all(abs(ed["p"][0][axis] - ed["p"][1][axis]) < 1e-6 for ed in (one, two))
                level = all(abs(sorted(p[1 - axis] for p in one["p"])[j] - sorted(p[1 - axis] for p in two["p"])[j]) < 1e-4 for j in (0, 1))
                if not flat or not level or one.get("face") != two.get("face") or abs(a - b) < 1e-6:
                    continue
                key = ("d", round(abs(a - b) / 2.0 / k, 3))
                if key in known.round:
                    continue
                known.round.add(key)
                mid = (one["p"][0][1 - axis] + 2.0 * one["p"][1][1 - axis]) / 3.0
                loc = [mid, (a + b) / 2.0] if axis == 1 else [(a + b) / 2.0, mid]
                made.append(base.viewdim_exec(ctx, {"view": view.handle, "kind": "linear", "orientation": "hv"[axis], "a": {"e": one["id"], "t": "mid"}, "b": {"e": two["id"], "t": "mid"}, "location": loc, "text": "\u2300<>", "overrides": look(d)})["created"])
    return made


def sizes(ctx, view, known, rounds) -> list:
    """Diameters of the outer round faces and radii of the rounded corners, each size once."""
    d, th = ctx.d, TEXT
    k = scale_of(d, view)
    made = []
    for n, ed in enumerate(e for e in rounds if e.get("style") != "hidden"):
        key = ("d", round(float(ed["r"]) / k, 3))
        if key in known.round:
            continue
        known.round.add(key)
        a = math.radians(135.0 + 18.0 * n)
        reach = float(ed["r"]) + (3.0 + 2.0 * n) * th
        made.append(base.viewdim_exec(ctx, {"view": view.handle, "kind": "diameter", "edge": ed["id"], "location": [ed["c"][0] + reach * math.cos(a) - 1.8 * th, ed["c"][1] + reach * math.sin(a)], "overrides": look(d)})["created"])
    for group in partsheet.arcs(d, view):
        key = ("r", round(float(group[0]["r"]) / k, 3))
        if key in known.round or key[1] < 1e-6:
            continue
        known.round.add(key)
        ed = max(group, key=lambda e: (round(viewsrc.edge_point(e, {"t": "mid"})[1] + viewsrc.edge_point(e, {"t": "mid"})[0], 3), e["id"]))
        mid = viewsrc.edge_point(ed, {"t": "mid"})
        way = [(mid[i] - ed["c"][i]) / float(ed["r"]) for i in range(2)]
        side = 1.0 if way[0] >= 0 else -1.0
        loc = [mid[0] + way[0] * 1.5 * th + side * 2.6 * th, mid[1] + way[1] * 2.8 * th]
        args = {"view": view.handle, "kind": "radius", "edge": ed["id"], "location": loc, "overrides": look(d)}
        if len(group) > 1:
            args["text"] = "%dx <>" % len(group)
        made.append(base.viewdim_exec(ctx, args)["created"])
    return made


def annotate(ctx, views) -> dict:
    d = ctx.d
    known = partsheet.Known()
    out = {"centers": [], "callouts": [], "dimensions": []}
    rows = []
    for name in ("top", "front", "side"):
        view = d.ents[views[name]]
        got = drawdetail.drawdetail_exec(ctx, {"view": view.handle, "dimensions": False, "overrides": look(d)})
        out["centers"] += got["centers"]
        out["callouts"] += got["callouts"]
        try:
            holes = holetable.find(ctx.doc, view)
        except (holetable.HoleTableError, viewsrc.ViewError):
            holes = []
        shown = sum(1 for ed in viewsrc.edges(d, view) if ed["type"] == "circle" and ed.get("style") in autodims.SEEN)
        rows.append((-shown, len(rows), view, partsheet.circles(d, view, holes), holes))
    rows.sort(key=lambda r: r[:2])
    for _n, _i, view, rounds, holes in rows:
        cover(ctx, view, known, rounds, holes)
    for _n, _i, view, rounds, _holes in rows:
        out["dimensions"] += sizes(ctx, view, known, rounds)
    for _n, _i, view, _rounds, _holes in rows:
        out["dimensions"] += behind(ctx, view, known)
    for sunk in (None, known.sunk):
        for _n, _i, view, rounds, _holes in rows:
            out["dimensions"] += ordinates(ctx, view, known, rounds, sunk)
    return out


def part_name(doc) -> str:
    name = str(getattr(doc, "name", "") or "")
    return name[:-6] if name.lower().endswith(".fcad") else name


def draw(ctx, args) -> dict:
    odd = [k for k in args if k not in TAKES]
    if odd:
        raise CommandError("%s %s not known here, so nothing was changed. Use %s." % (", ".join(odd), "is" if len(odd) == 1 else "are", ", ".join(TAKES)))
    doc, d = ctx.doc, ctx.d
    partsheet.size_of(d)
    metric = drawview.shown_mm(d) == 1.0
    projection = str(args.get("projection") or ("first" if metric else "third")).lower()
    scale = view_ops.parse_scale(args["scale"], 1.0)[0] if args.get("scale") not in (None, "", "auto") else None
    base_setup = {**layouts.default_setup(metric), "paper_mm": True, "margins": [0.0, 0.0, 0.0, 0.0]}
    setup = layouts.apply_changes(d, base_setup, {"paper": str(args.get("paper") or ("A3" if metric else "ANSI B")), "landscape": True, "plot_area": "layout", "scale": "1:1"})
    layout = layouts.create(d, partsheet.sheet_name(d, str(args.get("name") or "").strip()), setup)["name"]
    layouts.switch(doc, layout)
    ps = layouts.page_setup(d, layout)
    partsheet.frame(d, layout, ps)
    views = partsheet.make_views(doc, layout, projection)
    k = partsheet.lay_out(doc, layout, views, scale)
    out = annotate(ctx, views) if args.get("dimensions", True) else {"centers": [], "callouts": [], "dimensions": []}
    if args.get("title", True):
        out["title"] = base.titleblock_exec(ctx, {"layout": layout, "point": partsheet.title_at(d, layout), "scale": layouts.scale_text_of(k), "values": {"TITLE": titleblock.props(d)["title"] or part_name(doc), **(args.get("values") or {})}})["handle"]
    out.update(layout=layout, views=views, scale=layouts.scale_text_of(k), paper=ps["paper"], projection=projection)
    out["message"] = "%s: %d views at %s with %d dimensions and %d hole notes." % (layout, len(views), out["scale"], len(out["dimensions"]), len(out["callouts"]))
    if "iso" not in views:
        out["message"] += " There was no room for the pictorial view."
    return out


def guarded(ctx, args) -> dict:
    try:
        return draw(ctx, args)
    except FAULTS as err:
        raise CommandError(str(err))


@command("partdrawing", aliases=("makedrawing", "pdraw"), group="layout", label="Drawing from Part", description="Make a finished sheet of the part in one step: front, plan and side view and a pictorial view at a fitting scale, with centre marks, all sizes, hole notes and a title block.", menu="Draw > Drawing View > Drawing from Part")
def partdrawing(ctx):
    ctx.say(guarded(ctx, {})["message"])
    yield from ()


@executes("partdrawing")
def partdrawing_exec(ctx, args):
    out = guarded(ctx, dict(args or {}))
    ctx.say(out["message"])
    return out
