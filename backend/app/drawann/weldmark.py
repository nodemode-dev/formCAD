import math

from app.doc.kinds.drawann import WeldMark
from app.drawann import ops

TYPES = ("fillet", "square", "v", "bevel", "u", "j", "plug", "spot", "seam")
CONTOURS = ("", "flush", "convex", "concave")
SIDE_KEYS = ("type", "size", "length", "pitch", "contour", "angle")


def symbol(kind, x, s, h):
    """The mark of one weld on the reference line at x; s is -1 below the line and 1 above it."""
    if kind == "fillet":
        return [("p", [(x - 0.5 * h, 0.0), (x - 0.5 * h, s * h), (x + 0.5 * h, 0.0)], False)]
    if kind == "square":
        return [("l", x - 0.2 * h, 0.0, x - 0.2 * h, s * h), ("l", x + 0.2 * h, 0.0, x + 0.2 * h, s * h)]
    if kind == "v":
        return [("p", [(x - 0.55 * h, s * h), (x, 0.0), (x + 0.55 * h, s * h)], False)]
    if kind == "bevel":
        return [("l", x - 0.25 * h, 0.0, x - 0.25 * h, s * h), ("l", x - 0.25 * h, 0.0, x + 0.55 * h, s * h)]
    if kind == "u":
        a0, a1 = (math.pi, 2.0 * math.pi) if s > 0 else (0.0, math.pi)
        return [("l", x, 0.0, x, s * 0.4 * h), ("a", x, s * 0.9 * h, 0.5 * h, a0, a1)]
    if kind == "j":
        a0, a1 = (1.5 * math.pi, 2.0 * math.pi) if s > 0 else (0.0, 0.5 * math.pi)
        return [("l", x - 0.25 * h, 0.0, x - 0.25 * h, s * h), ("a", x - 0.25 * h, s * 0.9 * h, 0.5 * h, a0, a1)]
    if kind == "plug":
        return [("p", [(x - 0.6 * h, 0.0), (x - 0.6 * h, s * 0.6 * h), (x + 0.6 * h, s * 0.6 * h), (x + 0.6 * h, 0.0)], False)]
    if kind == "spot":
        return [("c", x, s * 0.5 * h, 0.5 * h)]
    return [("c", x, s * 0.5 * h, 0.5 * h), ("l", x - 0.75 * h, s * 0.35 * h, x + 0.75 * h, s * 0.35 * h), ("l", x - 0.75 * h, s * 0.65 * h, x + 0.75 * h, s * 0.65 * h)]


def contour(kind, x, s, h):
    if kind == "flush":
        return [("l", x - 0.5 * h, s * 1.25 * h, x + 0.5 * h, s * 1.25 * h)]
    if not kind:
        return []
    r, half = 0.65 * h, math.asin(0.5 / 0.65)
    up = (kind == "convex") == (s > 0)
    mid = math.pi / 2.0 if up else 1.5 * math.pi
    cy = s * 1.3 * h + (-r if up else r) * 0.8
    return [("a", x, cy, r, mid - half, mid + half)]


def length_text(side) -> str:
    n, p = str(side.get("length") or ""), str(side.get("pitch") or "")
    return n + ("-" + p if n and p else "")


def draw(e, st):
    from app.drawann.build import arrow_head, tw

    h = float(e.height) or st["text_height"]
    pos = (float(e.position[0]), float(e.position[1]))
    tip = (float(e.tip[0]), float(e.tip[1])) if e.tip else None
    left = max([tw(sd.get("size") or "", h) for sd in (e.arrow_side, e.other_side)] + [0.0])
    right = max([tw(length_text(sd), h) for sd in (e.arrow_side, e.other_side)] + [0.0])
    lead = 0.8 * h
    span = lead + left + 1.9 * h + right + lead
    way = -1.0 if tip is not None and tip[0] > pos[0] else 1.0
    x0 = pos[0] if way > 0 else pos[0] - span
    mark = x0 + lead + left + 0.95 * h
    local = [("l", 0.0, 0.0, span, 0.0)]
    if e.dashed:
        y = -0.35 * h if e.arrow_side else 0.35 * h
        n = max(int(span / (1.2 * h)), 1)
        local += [("l", span * k / n, y, span * (k + 0.6) / n, y) for k in range(n)]
    prims = [("l", x0 + p[1], pos[1] + p[2], x0 + p[3], pos[1] + p[4]) for p in local]

    def at(p):
        if p[0] == "l":
            return ("l", p[1], pos[1] + p[2], p[3], pos[1] + p[4])
        if p[0] == "p":
            return ("p", [(x, pos[1] + y) for x, y in p[1]], p[2])
        return (p[0], p[1], pos[1] + p[2], *p[3:])

    for side, s in ((e.arrow_side, -1.0), (e.other_side, 1.0)):
        kind = side.get("type")
        if not kind:
            continue
        prims += [at(p) for p in symbol(kind, mark, s, h) + contour(side.get("contour") or "", mark, s, h)]
        if side.get("size"):
            prims.append(("t", mark - 0.85 * h, pos[1] + s * 0.75 * h, h, str(side["size"]), "r", 0.0))
        if length_text(side):
            prims.append(("t", mark + 0.95 * h, pos[1] + s * 0.75 * h, h, length_text(side), "l", 0.0))
        if side.get("angle"):
            prims.append(("t", mark, pos[1] + s * 2.0 * h, 0.7 * h, str(side["angle"]), "c", 0.0))
    if e.all_around:
        prims.append(("c", pos[0], pos[1], 0.4 * h))
    if e.field_weld:
        top = pos[1] + 2.4 * h
        prims += [("l", pos[0], pos[1], pos[0], top), ("f", [(pos[0], top), (pos[0], top - 0.8 * h), (pos[0] + 1.1 * h, top - 0.4 * h)])]
    if e.tail:
        end = pos[0] + way * span
        prims += [("l", end, pos[1], end + way * 0.7 * h, pos[1] + 0.7 * h), ("l", end, pos[1], end + way * 0.7 * h, pos[1] - 0.7 * h), ("t", end + way * 0.9 * h, pos[1], h, str(e.tail), "l" if way > 0 else "r", 0.0)]
    if tip is not None:
        prims += [("l", pos[0], pos[1], tip[0], tip[1]), arrow_head(tip, pos, st["arrow_size"])]
    return prims, {"span": span}


def side_of(raw, name) -> dict:
    if raw in (None, "", {}):
        return {}
    if isinstance(raw, str):
        raw = {"type": raw}
    if not isinstance(raw, dict) or any(k not in SIDE_KEYS for k in raw):
        raise ops.AnnError("The %s takes %s." % (name, ", ".join(SIDE_KEYS)))
    out = {k: str(v).strip()[:16] for k, v in raw.items() if v not in (None, "")}
    out["type"] = out.get("type", "fillet").lower()
    if out["type"] not in TYPES:
        raise ops.AnnError("The weld is one of %s." % ", ".join(TYPES))
    if out.get("contour", "").lower() not in CONTOURS:
        raise ops.AnnError("The contour is flush, convex or concave.")
    return out


def apply(d, e, args) -> None:
    for key, name in (("arrow_side", "arrow side"), ("other_side", "other side")):
        if key in args:
            setattr(e, key, side_of(args[key], name))
    for key in ("all_around", "field_weld", "dashed"):
        if key in args:
            setattr(e, key, bool(args[key]))
    if "tail" in args:
        e.tail = str(args["tail"] or "").strip()[:40]
    if args.get("height") is not None:
        e.height = ops.num(args["height"], "The text height", 0.0, 1000.0)
    if args.get("point") is not None:
        e.position = ops.pt(args["point"])
    if args.get("tip") is not None or args.get("tip_link") is not None:
        e.tip, e.tip_link = ops.tip_of(d, args)
    if not e.arrow_side and not e.other_side:
        raise ops.AnnError("Give the weld on the arrow side, on the other side, or on both.")


def new(d, args) -> WeldMark:
    e = WeldMark(position=ops.pt(args.get("point", args.get("position", [0.0, 0.0]))))
    if "arrow_side" not in args and "other_side" not in args:
        args = dict(args, arrow_side={"type": args.get("type", "fillet"), "size": args.get("size", "")})
    apply(d, e, args)
    return e
