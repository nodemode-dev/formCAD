import math

from app.dim import features, regen
from app.drawann import viewsrc

LINKABLE = {
    "linear": ("p13", "p14"),
    "aligned": ("p13", "p14"),
    "angular": ("p13", "p14", "p15", "p16"),
    "angular3": ("p13", "p14", "p15"),
    "arc": ("p13", "p14", "p15"),
    "radius": ("def_point", "p15"),
    "jogged": ("def_point", "p15"),
    "diameter": ("def_point", "p15"),
    "ordinate": ("p13",),
    "center": ("p15",),
}
FOLLOWERS = {
    "radius": ("def_point", "p15", "text_point"),
    "diameter": ("def_point", "p15", "text_point"),
    "jogged": ("def_point", "p15", "text_point"),
    "ordinate": ("p14", "text_point"),
    "center": ("def_point", "p15", "text_point"),
}
DEFAULT_FOLLOWERS = ("def_point", "text_point")
MARK_POINTS = ("jog_center", "jog_point", "jog", "sector_pt")
RADIAL = ("radius", "diameter", "jogged")


def linkable(dim):
    return LINKABLE.get(dim.dim_type, ())


def _pt(dim, name):
    v = getattr(dim, name)
    return (float(v[0]), float(v[1])) if v else None


def _round_links(d, dim, space, tol):
    a, b = _pt(dim, "def_point"), _pt(dim, "p15")
    if a is None or b is None:
        return {}
    whole = dim.dim_type == "diameter"
    c = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) if whole else a
    found = features.find_round(d, c, math.hypot(b[0] - c[0], b[1] - c[1]), space, tol)
    if found is None:
        return {}
    e, centre = found

    def rim(p):
        return features.segment_link(e, centre["i"], p) if "i" in centre else features.circle_link(e, p)

    return {"def_point": rim(a) if whole else centre, "p15": rim(b)}


def attach(d, dim, space=None, hints=None):
    links = dict(hints or {})
    tol = d.tolerances["absolute"] * 10.0
    if dim.dim_type in RADIAL and not links:
        links = _round_links(d, dim, space or dim.owner, tol)
    for name in linkable(dim):
        if name in links:
            continue
        p = _pt(dim, name)
        if p is None:
            continue
        link = features.find_link(d, p, space or dim.owner, tol)
        if link:
            links[name] = link
    dim.associativity = links
    return len(links)


def detach(dim):
    n = len(dim.associativity or {})
    dim.associativity = {}
    return n


def reassociate(d, dim):
    attach(d, dim)
    tol = d.tolerances["absolute"] * 10.0
    near = [e.handle for e in d.entities(dim.owner)]
    for name in linkable(dim):
        p = _pt(dim, name)
        link = _again(d, dim, near, p, tol) if p is not None and name not in dim.associativity else None
        if link:
            dim.associativity[name] = link
    return len(dim.associativity), len(linkable(dim))


def _same(p, q, tol):
    return abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol


def _shift_point(ent, name, dx, dy):
    cur = getattr(ent, name)
    if cur:
        setattr(ent, name, [cur[0] + dx, cur[1] + dy, cur[2] if len(cur) > 2 else 0.0])


def _recounted(doc, handle, now) -> bool:
    """True when the edit added or took away vertices, so that a vertex number names another corner than before."""
    tx = getattr(doc, "_tx", None)
    old = tx.before.get(("e", handle)) if tx is not None else None
    if old is None or now.kind != "lwpolyline":
        return False
    rows = _field(old, "vertices")
    return rows is not None and len(rows) != len(now.vertices)


def _field(old, name):
    return old.get(name) if isinstance(old, dict) else getattr(old, name, None)


def _before(doc, handle):
    tx = getattr(doc, "_tx", None)
    return tx.before.get(("e", handle)) if tx is not None else None


def _trimmed_end(doc, link, now):
    """The end of an open polyline that took the place of the end the link named."""
    rows = _field(_before(doc, link["h"]), "vertices")
    if link.get("t") != "vertex" or now.kind != "lwpolyline" or now.closed or not rows:
        return None
    i = {0: 0, len(rows) - 1: len(now.vertices) - 1}.get(link.get("i"))
    return None if i is None else dict(link, i=i)


def _ends(e):
    if e is None:
        return ()
    if e.kind == "line":
        return (e.start[:2], e.end[:2])
    return tuple(features.feature_point(e, {"t": t}) for t in ("start", "end")) if e.kind == "arc" else ()


def _rounded(d, link, cur, changed, fresh, tol):
    """Two lines that met here and are joined by a new arc or bevel now: the tie stays on their sharp corner."""
    e = d.ents.get(link["h"])
    if e.kind != "line":
        return None
    for h in changed:
        o = d.ents.get(h)
        if h == e.handle or h in fresh or o is None or o.kind != "line" or o.owner != e.owner:
            continue
        x = features.cross_point(e, o)
        if x is None or not _same(x, cur, tol):
            continue
        a, b = (min(_ends(q), key=lambda p: math.dist(p, cur)) for q in (e, o))
        for f in fresh:
            t = _ends(d.ents.get(f))
            if t and any(_same(t[k], a, tol) and _same(t[1 - k], b, tol) for k in (0, 1)):
                return {"h": e.handle, "t": "cross", "h2": h}
    return None


def _crossing(d, dim, handles, p, tol):
    """The two nearest lines among these whose sharp corner is at p."""
    rows = [e for e in (d.ents.get(h) for h in handles) if e is not None and e.kind == "line" and e.owner == dim.owner]
    rows = sorted(rows, key=lambda e: min(math.dist(q, p) for q in _ends(e)))[:24]
    for i, e in enumerate(rows):
        for o in rows[i + 1:]:
            x = features.cross_point(e, o)
            if x and _same(x, p, tol):
                return {"h": e.handle, "t": "cross", "h2": o.handle}
    return None


def _again(d, dim, handles, p, tol):
    """A link to the same place on what the edit left there, best kind of feature first."""
    best = None
    for h in handles:
        e = d.ents.get(h)
        if e is None or e.kind == "dimension" or e.owner != dim.owner or not d.visible(e) or viewsrc.is_view(e):
            continue
        for link in features.features_of(e):
            fp = features.feature_point(e, link)
            if fp is not None and _same(fp, p, tol):
                rank = features.RANK.get(link["t"], 3)
                if best is None or rank < best[0]:
                    best = (rank, dict(link, h=h))
        if best is None and dim.dim_type in RADIAL:
            link = features.rim_link(e, p, tol)
            if link:
                best = (4, link)
        if best is None:
            link = features.corner_link(e, p, tol)
            if link:
                best = (5, link)
    return best[1] if best else _crossing(d, dim, handles, p, tol)


def _carry(ent, old, new):
    """Text and jog of a radial dimension keep their place beside the arrow when the round shape changes size or turns."""
    (c0, p0), (c1, p1) = old, new
    r0, r1 = math.dist(c0, p0), math.dist(c1, p1)
    if r0 < 1e-12 or r1 < 1e-12:
        return
    a = math.atan2(p1[1] - c1[1], p1[0] - c1[0]) - math.atan2(p0[1] - c0[1], p0[0] - c0[0])
    cs, sn = math.cos(a), math.sin(a)

    def put(v):
        inside = math.dist(v[:2], c0) <= r0
        o0, o1, k = (c0, c1, r1 / r0) if inside else (p0, p1, 1.0)
        x, y = (v[0] - o0[0]) * k, (v[1] - o0[1]) * k
        return [o1[0] + cs * x - sn * y, o1[1] + sn * x + cs * y]

    if ent.text_point:
        ent.text_point = put(ent.text_point) + [0.0]
    ent.marks = {k: put(v) if k in ("jog_center", "jog_point") and v else v for k, v in ent.marks.items()}


def _axis(dim):
    a, b = _pt(dim, "def_point"), _pt(dim, "p15")
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) if dim.dim_type == "diameter" else a, b


def _on_piece(d, dim, fresh, p, tol):
    """An object cut in two: the tie goes with the new piece that holds this end."""
    for h in fresh:
        e = d.ents.get(h)
        if e is None or e.owner != dim.owner:
            continue
        for link in features.features_of(e):
            fp = features.feature_point(e, link) if features.RANK.get(link["t"], 3) == 0 else None
            if fp is not None and _same(fp, p, tol):
                return dict(link, h=h)
    return None


def follow(doc, changed):
    d = doc.drawing
    tol = d.tolerances["absolute"] * 10.0
    ctx = None
    count = loose = 0
    fresh = [h for h in changed if _before(doc, h) is None and h in d.ents and d.ents[h].kind != "dimension"]
    for dim in list(d.ents.values()):
        if dim.kind != "dimension":
            continue
        dim_changed = dim.handle in changed
        links = dim.associativity or {}
        linked = any(l.get("h") in changed or l.get("h2") in changed for l in links.values())
        if not dim_changed and not linked:
            continue
        if d.layer_locked(dim.layer):
            continue
        keep = {}
        moves = {}
        dropped = lost = False
        for name, link in links.items():
            obj = d.ents.get(link.get("h"))
            view = obj is not None and viewsrc.is_view(obj)
            if link.get("t") == "cross" and dim_changed and link.get("h2") not in changed and link.get("h") in fresh:
                pair = _crossing(d, dim, fresh, _pt(dim, name), tol)
                if pair:
                    keep[name] = pair
                dropped = True
                continue
            if link.get("t") == "cross":
                other = d.ents.get(link.get("h2"))
                fp = features.cross_point(obj, other) if obj is not None and other is not None else None
            else:
                fp = (viewsrc.point(d, link) if view else features.feature_point(obj, link)) if obj is not None else None
            cur = _pt(dim, name)
            touched = link.get("h") in changed or link.get("h2") in changed
            if cur is not None and not dim_changed and not view and (fp is None or _recounted(doc, link.get("h"), obj)):
                found = _again(d, dim, changed if fp is None else [link["h"], *fresh], cur, tol)
                end = _trimmed_end(doc, link, obj) if not found and obj is not None else None
                if end:
                    keep[name] = end
                    fp = features.feature_point(obj, end)
                    moves[name] = (fp[0] - cur[0], fp[1] - cur[1])
                elif found:
                    keep[name] = found
                else:
                    lost = True
                dropped = True
                continue
            if fp is None or cur is None:
                dropped = True
                continue
            if _same(cur, fp, tol):
                keep[name] = link
                continue
            if not dim_changed and fresh and not view and link.get("t") != "cross":
                found = _rounded(d, link, cur, changed, fresh, tol) or _on_piece(d, dim, fresh, cur, tol)
                if found:
                    keep[name] = found
                    dropped = True
                    continue
            if dim_changed and not touched:
                turned = None if viewsrc.is_view(obj) else features.turned_link(obj, link, cur)
                if turned:
                    keep[name] = turned
                dropped = True
                continue
            keep[name] = link
            moves[name] = (fp[0] - cur[0], fp[1] - cur[1])
        ent = d.modify(dim.handle)
        loose += lost
        if dropped:
            ent.associativity = keep
        if moves:
            vecs = list(moves.values())
            vx, vy = vecs[0]
            rigid = len(moves) == len(keep) and all(abs(v[0] - vx) <= tol and abs(v[1] - vy) <= tol for v in vecs)
            if rigid and not dim_changed:
                for name in FOLLOWERS.get(ent.dim_type, DEFAULT_FOLLOWERS):
                    if name not in keep:
                        _shift_point(ent, name, vx, vy)
                marks = dict(ent.marks)
                for key in MARK_POINTS:
                    v = marks.get(key)
                    if v:
                        marks[key] = [v[0] + vx, v[1] + vy]
                ent.marks = marks
            before = _axis(ent) if ent.dim_type in RADIAL and not rigid and not dim_changed else None
            for name, (dx, dy) in moves.items():
                _shift_point(ent, name, dx, dy)
            if before and before[0] and before[1]:
                _carry(ent, before, _axis(ent))
        if ent.dim_type == "center" and "p15" in keep and ent.marks.get("radius") is not None:
            obj = d.ents.get(keep["p15"].get("h"))
            found = features.round_of(obj, keep["p15"]) if obj is not None else None
            if found:
                ent.marks = {**ent.marks, "radius": found[1]}
        if ctx is None:
            ctx = regen.make_context(doc)
        regen.refresh(doc, ent, ctx, keep_block=False)
        count += 1
    runner = getattr(doc, "runner", None)
    if loose and runner is not None:
        runner.log("%d dimension(s) are no longer tied to what they measured and keep their size. Reassociate ties them again." % loose)
    return count
