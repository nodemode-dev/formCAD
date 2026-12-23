import math

from app.drawann import drawview, holetable, viewops, viewsrc

CALLOUT = "hole_callout"
SET = "dim_set"
VIEW = "dim_view"
AUTO = "auto_center"
SEEN = ("visible", "silhouette", "sharp")


def tail(hole) -> str:
    return str((hole.get("circle") or {}).get("id") or "")


def callout_text(size: str, count: int) -> str:
    return ("%dx " % count if count > 1 else "") + size


def callouts(doc, view) -> list:
    """One callout for each size of hole: the text and the circle it is hung on."""
    d = doc.drawing
    unit = drawview.unit_mm(d, view)
    groups = {}
    for hole in holetable.find(doc, view):
        if hole.get("circle"):
            groups.setdefault(holetable.size_text(hole, unit), []).append(hole)
    box = viewops.view_box(d, view)
    if box is None:
        return []
    out = []
    for size, holes in sorted(groups.items(), key=lambda kv: (kv[1][0]["steps"][0]["d"], kv[0])):
        best = min(holes, key=lambda h: (round(box[2] - h["center"][0] + box[3] - h["center"][1], 6), h["center"][0]))
        out.append({"text": callout_text(size, len(holes)), "circle": best["circle"], "center": best["center"], "edges": [tail(h) for h in holes]})
    return out


def places(box, plans, gap, step) -> list:
    """Text places in a column to the right of the view, in the order of the holes from top to bottom."""
    order = sorted(range(len(plans)), key=lambda i: -plans[i]["center"][1])
    top = max(box[3], (box[1] + box[3]) / 2.0 + step * (len(plans) - 1) / 2.0)
    out = [None] * len(plans)
    for row, i in enumerate(order):
        out[i] = [box[2] + gap, top - step * row]
    return out


def features(doc, view, what: str) -> list:
    """Points worth a dimension: hole centres, and the corners of the outline."""
    d = doc.drawing
    out = []
    if what in ("holes", "all"):
        for ed in viewsrc.edges(d, view):
            if ed["type"] == "circle" and ed.get("style") in SEEN:
                out.append({"p": [float(ed["c"][0]), float(ed["c"][1])], "link": {"e": ed["id"], "t": "center"}})
    if what in ("corners", "all"):
        for ed in viewsrc.edges(d, view):
            if ed["type"] == "line" and ed.get("style") in SEEN:
                for k, t in ((0, "start"), (1, "end")):
                    out.append({"p": [float(ed["p"][k][0]), float(ed["p"][k][1])], "link": {"e": ed["id"], "t": t}})
    return out


def corner(doc, view) -> dict:
    d = doc.drawing
    box = viewops.view_box(d, view)
    pts = features(doc, view, "corners")
    if not pts:
        return {"p": [box[0], box[1]], "link": None}
    best = min(pts, key=lambda q: (math.hypot(q["p"][0] - box[0], q["p"][1] - box[1]), q["link"]["e"]))
    return best


def steps(points, axis: int, datum) -> list:
    """The points sorted along one axis, one for each distance from the datum."""
    out = []
    for q in sorted(points, key=lambda q: (q["p"][axis], q["p"][1 - axis], q["link"]["e"])):
        if abs(q["p"][axis] - datum["p"][axis]) <= 1e-6:
            continue
        if not out or abs(q["p"][axis] - out[-1]["p"][axis]) > 1e-6:
            out.append(q)
    return out


def spread(values, gap) -> list:
    """Places for texts that keep a gap and stay as near as they can to where they belong."""
    out = []
    for v in values:
        out.append(max(v, out[-1] + gap) if out else v)
    shift = sum(o - v for o, v in zip(out, values)) / max(len(out), 1)
    return [o - shift for o in out]


def round_faces(wid) -> list:
    """The full cylinders of a body: middle of the axis, direction, length and radius."""
    from app.solid import work

    sigs = work.kcall("feat_signatures", {"id": wid, "faces": "all"}, work.SHORT).get("faces") or {}
    out = []
    for i, s in sigs.items():
        if s.get("k") != holetable.CYLINDER or not s.get("r") or not s.get("n"):
            continue
        g = work.kcall("geometry", {"id": wid, "face": int(i)}, work.SHORT)
        away = [s["c"][j] - g["axis_origin"][j] for j in range(3)]
        along = sum(away[j] * s["n"][j] for j in range(3))
        if math.sqrt(max(sum(c * c for c in away) - along * along, 0.0)) > 1e-5 * max(1.0, s["r"]):
            continue
        out.append((s["c"], s["n"], float(s["a"]) / (2.0 * math.pi * float(s["r"])), float(s["r"])))
    return out


def axes(doc, view):
    """Centre lines of the round faces seen from the side; None where the view shows only a part of the model."""
    from app.solid.work import SolidError
    from app.views import sources

    d = doc.drawing
    if view.kind != "drawview" or view.flat or (view.detail or {}).get("radius") or (view.crop or {}).get("polygon") or (view.broken or {}).get("breaks"):
        return None
    try:
        items = sources.resolve(doc, view.source, True)
        known = {}
        found = []
        n = [float(c) for c in view.vnormal]
        sec = view.section or {}
        hidden = (view.show or {}).get("hidden", True)
        sils = [e["p"] for e in viewsrc.edges(d, view) if e["type"] == "line" and e.get("style") == "silhouette"]
        k = drawview.DrawViewProvider().scale(d, view)
        for it in items:
            if it.wid not in known:
                known[it.wid] = round_faces(it.wid)
            m = holetable._matrix(it.matrix)
            for c, axis, length, r in known[it.wid]:
                way = holetable._unit(holetable._apply(m, axis, 0.0))
                if abs(sum(way[i] * n[i] for i in range(3))) > 1e-6:
                    continue
                mid = holetable._apply(m, c)
                cut = False
                if sec.get("points"):
                    off = sum((mid[i] - float(sec["points"][0][i])) * float(sec["keep"][i]) for i in range(3))
                    if off < -1e-6:
                        continue
                    cut = off <= r
                ends = [drawview.to_paper(d, view, drawview.local_of(view, [mid[i] + s * way[i] * length / 2.0 for i in range(3)])) for s in (-1.0, 1.0)]
                if hidden or cut or beside(ends, r * k, sils):
                    found.append(ends)
    except (SolidError, sources.ViewError):
        return None
    return joined(found)


def beside(ends, r, lines) -> bool:
    (ax, ay), (bx, by) = ends
    size = math.hypot(bx - ax, by - ay) or 1.0
    ux, uy = (bx - ax) / size, (by - ay) / size
    return any(all(abs(abs((p[0] - ax) * -uy + (p[1] - ay) * ux) - r) <= 1e-4 * max(1.0, r) for p in line) for line in lines)


def joined(found) -> list:
    rows = {}
    for (ax, ay), (bx, by) in found:
        size = math.hypot(bx - ax, by - ay)
        if size < 1e-9:
            continue
        ux, uy = (bx - ax) / size, (by - ay) / size
        if ux < -1e-9 or abs(ux) <= 1e-9 and uy < 0:
            ux, uy = -ux, -uy
        key = (round(ux, 5) + 0.0, round(uy, 5) + 0.0, round(ax * -uy + ay * ux, 4) + 0.0)
        rows.setdefault(key, []).append(sorted((ax * ux + ay * uy, bx * ux + by * uy)))
    out = []
    for (ux, uy, off), spans in sorted(rows.items()):
        spans.sort()
        merged = [list(spans[0])]
        for lo, hi in spans[1:]:
            if lo <= merged[-1][1] + 1e-6:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        out.extend({"a": (ux * lo - uy * off, uy * lo + ux * off), "b": (ux * hi - uy * off, uy * hi + ux * off)} for lo, hi in merged)
    return out


def follow_centers(doc, rebuilt) -> None:
    from app.drawann import settings

    d = doc.drawing
    held = {}
    for e in d.ents.values():
        if e.kind == "centermark" and e.view in rebuilt and (e.extra or {}).get(AUTO) and not d.layer_locked(e.layer):
            held.setdefault(e.view, []).append(e)
    for handle, old in held.items():
        fresh = viewops.centermarks(d, d.ents[handle], settings.get(d), bool(old[0].extra[AUTO].get("arcs")), axes(doc, d.ents[handle]))
        for e, f in zip(old, fresh):
            m = d.modify(e.handle)
            for name in ("center", "radius", "mode", "a", "b", "link", "a_link", "b_link", "edge"):
                setattr(m, name, getattr(f, name))
        for e in old[len(fresh):]:
            d.erase_entity(e.handle)
        for f in fresh[len(old):]:
            f.layer, f.color, f.extra = old[0].layer, old[0].color, dict(old[0].extra)
            d.add_entity(f, old[0].owner)


def follow(doc, rebuilt) -> None:
    """Callouts take the new size and number of holes; ordinate texts stay in line with their points."""
    d = doc.drawing
    follow_centers(doc, rebuilt)
    fresh = {}
    ctx = None
    for e in list(d.ents.values()):
        if e.kind != "dimension" or not isinstance(e.marks, dict):
            continue
        view = e.marks.get(VIEW)
        if view not in rebuilt or d.layer_locked(e.layer):
            continue
        ent = None
        if e.marks.get(CALLOUT):
            if view not in fresh:
                try:
                    fresh[view] = callouts(doc, d.ents[view])
                except (holetable.HoleTableError, viewsrc.ViewError):
                    fresh[view] = []
            edge = (e.associativity.get("p15") or {}).get("e")
            plan = next((p for p in fresh[view] if edge in p["edges"]), None)
            if plan is not None and plan["text"] != e.text_override:
                ent = d.modify(e.handle)
                ent.text_override = plan["text"]
        elif e.dim_type == "ordinate" and e.marks.get(SET):
            k = 0 if e.marks.get("ordinate", "x") == "x" else 1
            was = e.marks.get("text_off")
            if was is not None and abs(e.p14[k] - e.p13[k] - was) > 1e-9:
                ent = d.modify(e.handle)
                ent.p14 = [e.p13[0] + was if k == 0 else e.p14[0], e.p13[1] + was if k == 1 else e.p14[1], 0.0]
        if ent is not None:
            from app.dim import regen

            ctx = ctx or regen.make_context(doc)
            regen.refresh(doc, ent, ctx, keep_block=False)
