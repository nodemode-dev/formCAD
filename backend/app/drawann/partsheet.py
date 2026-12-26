import math

from app.doc import layouts
from app.doc.entities import LwPolyline
from app.drawann import autodims, drawview, holetable, settings, viewsrc
from app.solid import work
from app.views import model
from app.views import ops as view_ops

SCALES = (50.0, 20.0, 10.0, 5.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002, 0.001)
BORDER = 10.0
SIDE = 30.0
UNDER = 28.0
OVER = 14.0
TITLE = (180.0, 40.0)
ISO = (math.sqrt(0.5), math.sqrt(1.0 / 6.0), math.sqrt(2.0 / 3.0))
SLOT = 3.0
PICTORIAL = (50.0, 20.0, 10.0, 5.0, 4.0, 3.0, 2.0, 1.5, 1.0, 0.75, 0.5, 0.4, 0.3, 0.25, 0.2, 0.15, 0.1, 0.075, 0.05, 0.04, 0.025, 0.02, 0.01, 0.005, 0.002, 0.001)


class SheetError(ValueError):
    pass


def solids(d) -> list:
    return [e for e in d.ents.values() if e.kind == "solidbody" and d.visible(e) and (e.summary or {}).get("bbox")]


def size_of(d) -> list:
    s = work.mm(d)
    lo, hi = [1e18] * 3, [-1e18] * 3
    for e in solids(d):
        box, off = e.summary["bbox"], list(e.offset or [0.0, 0.0, 0.0])
        for i in range(3):
            lo[i], hi[i] = min(lo[i], box[i] + off[i] * s), max(hi[i], box[i + 3] + off[i] * s)
    if hi[0] < lo[0]:
        raise SheetError("There is no solid part to draw yet. Model a part first.")
    return [max(hi[i] - lo[i], 1e-6) for i in range(3)]


def needs(size, k, side_text, plan_text) -> tuple:
    """Room for front, plan and side view with their dimensions, in millimetres of paper."""
    w, deep, h = (k * v for v in size)
    wide = SIDE + w + max(SIDE + side_text, SIDE) + deep + 8.0
    return max(wide, SIDE + w + plan_text), UNDER + h + UNDER + deep + OVER


def room(ps) -> tuple:
    w, h = layouts.sheet_size(ps)
    return w - 2.0 * BORDER, h - 2.0 * BORDER - TITLE[1]


def best_scale(size, ps, side_text, plan_text) -> float:
    have = room(ps)
    for k in SCALES:
        need = needs(size, k, side_text, plan_text)
        if need[0] <= have[0] and need[1] <= have[1]:
            return k
    raise SheetError("The part does not fit on this paper even at 1:1000.")


def iso_size(size) -> tuple:
    dx, dy, dz = size
    return (dx + dy) * ISO[0], (dx + dy) * ISO[1] + dz * ISO[2]


def seat(d, handle, centre) -> None:
    v = d.modify(handle)
    view_ops.set_centre(v, centre)


def place(doc, views, size, ps, k, first, side_text, plan_text) -> None:
    """Front and side view in one row, the plan above them (third angle) or below (first angle), the pictorial view in the free corner."""
    d = doc.drawing
    sheet_w, sheet_h = layouts.sheet_size(ps)
    w, deep, h = (k * v for v in size)
    have, need = room(ps), needs(size, k, side_text, plan_text)
    x0 = BORDER + SIDE + min((have[0] - need[0]) / 3.0, 40.0)
    base = BORDER + TITLE[1] + UNDER + (have[1] - need[1]) / 2.0
    low, high = (deep, h) if first else (h, deep)
    row = {"low": base + low / 2.0, "high": base + low + UNDER + high / 2.0}
    cx = x0 + w / 2.0
    sx = x0 + w + SIDE + side_text + deep / 2.0
    main, plan = ("high", "low") if first else ("low", "high")
    seat(d, views["front"], [cx, row[main]])
    seat(d, views["top"], [cx, row[plan]])
    seat(d, views["side"], [sx, row[main]])
    if "iso" not in views:
        return
    left = x0 + w + plan_text + 6.0
    right = sheet_w - BORDER - 6.0
    if first:
        bottom, top = BORDER + TITLE[1] + 6.0, base + low + 4.0
    else:
        bottom, top = base + low + 8.0, sheet_h - BORDER - 6.0
    iw, ih = iso_size(size)
    fits = [q for q in PICTORIAL if q <= k and iw * q <= right - left and ih * q <= top - bottom]
    if not fits:
        view_ops.delete(doc, views.pop("iso"), True)
        return
    view_ops.edit(doc, views["iso"], {"scale": fits[0]})
    seat(d, views["iso"], [(left + right) / 2.0, (bottom + top) / 2.0])


def text_room(doc, view, th) -> float:
    try:
        plans = autodims.callouts(doc, view)
    except (holetable.HoleTableError, viewsrc.ViewError):
        return 0.0
    return max([6.0 * th + 2.2 * len(p["text"]) + 8.0 for p in plans], default=0.0)


class Known:
    """The places along the model axes and the round sizes that the sheet already names."""

    def __init__(self):
        self.places = set()
        self.round = set()
        self.sunk = []
        self.rows = {}

    def key(self, view, axis, q, k):
        way = drawview.frame(view)[axis]
        main = max(range(3), key=lambda i: abs(way[i]))
        local = (q[axis] - float(view.position[axis])) / k
        at = sum(o * w for o, w in zip(drawview.origin(view), way)) + local
        return (main, round(at * (1.0 if way[main] > 0 else -1.0), 3)) if abs(abs(way[main]) - 1.0) < 1e-6 else (tuple(round(c, 6) for c in way), round(at, 3))


def near(places, key) -> bool:
    """Whether a place is already named, within a hundredth of a millimetre."""
    return key in places or any((key[0], round(key[1] + step, 3)) in places for step in (-0.002, -0.001, 0.001, 0.002))


def within(spans, key) -> bool:
    return any(lo[0] == key[0] and lo[1] - 0.002 <= key[1] <= hi[1] + 0.002 for lo, hi in spans)


def of_hole(d, view, ed, holes) -> bool:
    k = viewsrc.provider_for(view).scale(d, view)
    wide = [(h["center"], max([s["d"] for s in h["steps"]] + [c["d"] for c in h.get("sinks") or []]) / 2.0 * k) for h in holes]
    return any(math.hypot(c[0] - ed["c"][0], c[1] - ed["c"][1]) <= 1e-3 * max(1.0, r) and float(ed["r"]) <= r * 1.0001 for c, r in wide)


def circles(d, view, holes) -> list:
    """The outer round edges a view shows as full circles, largest first and seen ones before hidden ones, one for each size."""
    out = {}
    rows = [ed for ed in viewsrc.edges(d, view) if ed["type"] == "circle" and not of_hole(d, view, ed, holes)]
    for ed in sorted(rows, key=lambda e: e.get("style") == "hidden"):
        out.setdefault(round(float(ed["r"]), 5), ed)
    return [out[r] for r in sorted(out, reverse=True)]


def arcs(d, view) -> list:
    out = {}
    for ed in viewsrc.edges(d, view):
        if ed["type"] == "arc" and ed.get("style") in autodims.SEEN:
            out.setdefault(round(float(ed["r"]), 4), []).append(ed)
    return [out[r] for r in sorted(out)]


def sweep(ed) -> float:
    return (float(ed["a1"]) - float(ed["a0"])) % (2.0 * math.pi)


def straight_at(d, view, axis, value) -> bool:
    return any(ed["type"] == "line" and ed.get("style") in ("visible", "sharp") and all(abs(p[axis] - value) <= 1e-4 for p in ed["p"]) for ed in viewsrc.edges(d, view))


def frame(d, layout, ps) -> None:
    w, h = layouts.sheet_size(ps)
    d.add_entity(LwPolyline.from_points([(BORDER, BORDER), (w - BORDER, BORDER), (w - BORDER, h - BORDER), (BORDER, h - BORDER)], closed=True), "layout:" + layout)


def sheet_name(d, name: str) -> str:
    if name:
        return name
    n = 1
    have = {x.casefold() for x in layouts.names(d)}
    while ("part drawing%s" % (" %d" % n if n > 1 else "")).casefold() in have:
        n += 1
    return "Part drawing" + (" %d" % n if n > 1 else "")


def make_views(doc, layout, projection) -> dict:
    d = doc.drawing
    model.set_projection(d, layout, projection)
    side, plan = ("left", "top") if projection == "first" else ("right", "top")
    views = {"front": view_ops.create_base(doc, {"layout": layout, "direction": "front", "scale": 1.0, "mode": "exact"})}
    views["top"] = view_ops.create_projected(doc, {"parent": views["front"], "rel": plan})
    views["side"] = view_ops.create_projected(doc, {"parent": views["front"], "rel": side})
    views["iso"] = view_ops.create_base(doc, {"layout": layout, "direction": "iso", "scale": 1.0, "show": {"hidden": False}})
    return views


def lay_out(doc, layout, views, scale) -> float:
    d = doc.drawing
    ps = layouts.page_setup(d, layout)
    size = size_of(d)
    th = float(settings.get(d)["text_height"])
    side_text, plan_text = (text_room(doc, d.ents[views[v]], th) for v in ("front", "top"))
    k = scale or best_scale(size, ps, side_text, plan_text)
    for name in ("front", "top", "side"):
        view_ops.edit(doc, views[name], {"scale": k})
    place(doc, views, size, ps, k, model.projection_of(d, layout) == "first", side_text, plan_text)
    return k


def title_at(d, layout) -> list:
    w, _h = layouts.sheet_size(layouts.page_setup(d, layout))
    return [w - BORDER - TITLE[0], BORDER]

