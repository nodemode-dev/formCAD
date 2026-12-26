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
    n = attach(d, dim)
    return n, len(linkable(dim))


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
    rows = old.get("vertices") if isinstance(old, dict) else getattr(old, "vertices", None)
    return rows is not None and len(rows) != len(now.vertices)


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
    return best[1] if best else None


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


def follow(doc, changed):
    d = doc.drawing
    tol = d.tolerances["absolute"] * 10.0
    ctx = None
    count = 0
    for dim in list(d.ents.values()):
        if dim.kind != "dimension":
            continue
        dim_changed = dim.handle in changed
        links = dim.associativity or {}
        linked = any(l.get("h") in changed for l in links.values())
        if not dim_changed and not linked:
            continue
        if d.layer_locked(dim.layer):
            continue
        keep = {}
        moves = {}
        dropped = False
        for name, link in links.items():
            obj = d.ents.get(link.get("h"))
            fp = (viewsrc.point(d, link) if viewsrc.is_view(obj) else features.feature_point(obj, link)) if obj is not None else None
            cur = _pt(dim, name)
            if cur is not None and not dim_changed and (obj is None or _recounted(doc, link.get("h"), obj)):
                found = _again(d, dim, changed if obj is None else (link["h"],), cur, tol)
                if found:
                    keep[name] = found
                dropped = True
                continue
            if fp is None or cur is None:
                dropped = True
                continue
            if _same(cur, fp, tol):
                keep[name] = link
                continue
            if dim_changed and link.get("h") not in changed:
                turned = None if viewsrc.is_view(obj) else features.turned_link(obj, link, cur)
                if turned:
                    keep[name] = turned
                dropped = True
                continue
            keep[name] = link
            moves[name] = (fp[0] - cur[0], fp[1] - cur[1])
        ent = d.modify(dim.handle)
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
    return count
