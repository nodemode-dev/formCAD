"""Flat objects of other programs are stored in a plane of their own, given by a direction (group 210). This turns objects whose
plane faces down (0,0,-1) into FormCAD's world coordinates: a point (x, y, z) of such a plane is (-x, y, -z) in the world."""

import copy
import math

from app.dim import dimgrips
from app.doc import geom, patterns
from app.doc import tables as T
from app.doc.entities import Polyline3d

FLAT = 1e-9
UP = [0.0, 0.0, 1.0]
WORLD_POINTS = {
    "line": ("start", "end"), "point": ("position",), "ellipse": ("center", "major"), "ray": ("base", "direction"), "xline": ("base", "direction"),
    "mtext": ("position",), "spline": ("start_tangent", "end_tangent"),
}
WORLD_LISTS = {"polyline3d": ("points",), "spline": ("control_points", "fit_points"), "leader": ("points",), "wipeout": ("points",)}
HELD_TILTED = {"line", "point", "polyline3d", "spline", "ray", "xline", "leader", "mleader", "mtext", "wipeout", "viewport", "unknown"}
FITTED = (3, 5)
SIDES = {"bottom left": "bottom right", "bottom right": "bottom left", "top left": "top right", "top right": "top left"}


def facing(normal) -> int:
    """1 for a plane that faces up, -1 for one that faces down, 0 for a tilted one."""
    size = math.sqrt(sum(float(c) ** 2 for c in normal))
    if size < 1e-300 or not math.isfinite(size):
        return 1
    if abs(normal[0]) > FLAT * size or abs(normal[1]) > FLAT * size:
        return 0
    return 1 if normal[2] > 0 else -1


def faces_down(e) -> bool:
    return bool(e.dxf.hasattr("extrusion")) and facing(e.dxf.extrusion) < 0


def table_normal(e) -> list:
    """ezdxf does not name the direction of a table, so it is taken from its raw tags."""
    try:
        found = [t.value for t in e.xtags.get_subclass("AcDbBlockReference") if t.code == 210]
    except Exception:
        found = []
    return [float(c) for c in found[0]] if found else list(UP)


def world(p) -> list:
    return [0.0 - p[0], float(p[1]), 0.0 - p[2] if len(p) > 2 else 0.0]


def _points(ent) -> None:
    for name in WORLD_POINTS.get(ent.kind, ()):
        v = getattr(ent, name)
        if v is not None:
            setattr(ent, name, world(v))
    for name in WORLD_LISTS.get(ent.kind, ()):
        setattr(ent, name, [world(p) for p in getattr(ent, name)])


def _vertices(verts) -> None:
    for v in verts:
        v["p"] = [0.0 - v["p"][0], float(v["p"][1])]
        v["bulge"] = 0.0 - (v.get("bulge", 0.0) or 0.0)


def flip(d, ent, whole: bool = False, turn: float | None = None) -> None:
    """Turns an object that was read as stored, with its plane facing down, into world coordinates. `whole` is for the picture of a
    dimension, where every object is stored in the plane of the dimension. `turn` is the world direction of an MTEXT."""
    if whole:
        _points(ent)
    fn = _KINDS.get(ent.kind)
    if fn is not None:
        fn(d, ent)
    if ent.kind == "mtext":
        _mtext(ent, math.pi - ent.rotation if turn is None else turn)
    ent.thickness = 0.0 - ent.thickness
    ent.normal = list(UP)


def _point(d, e) -> None:
    e.angle = 0.0 - e.angle


def _circle(d, e) -> None:
    e.center = world(e.center)


def _arc(d, e) -> None:
    e.center = world(e.center)
    e.start_angle, e.end_angle = geom.norm_angle(math.pi - e.end_angle), geom.norm_angle(math.pi - e.start_angle)


def _ellipse(d, e) -> None:
    if abs(e.end_param - e.start_param) < geom.TAU - 1e-9:
        e.start_param, e.end_param = geom.norm_angle(-e.end_param), geom.norm_angle(-e.start_param)


def _polyline(d, e) -> None:
    _vertices(e.vertices)
    e.elevation = 0.0 - e.elevation


def _solid(d, e) -> None:
    e.corners = [world(p) for p in e.corners]


def _insert(d, e) -> None:
    e.position = world(e.position)
    e.rotation = 0.0 - e.rotation
    e.scale = [0.0 - e.scale[0], e.scale[1], 0.0 - e.scale[2]]
    if e.array:
        e.array = {**e.array, "col_spacing": 0.0 - float(e.array.get("col_spacing", 0.0) or 0.0)}
    e.extra.pop("box", None)


def _underlay(d, e) -> None:
    if e.source == "pdf":
        e.corners = [world(p) for p in e.corners]


def _mline(d, e) -> None:
    e.scale = 0.0 - e.scale
    for cap in (e.style_def.get("start_cap"), e.style_def.get("end_cap")):
        if cap:
            cap["angle"] = 180.0 - float(cap.get("angle", 90.0))


def _region(d, e) -> None:
    for loop in e.loops:
        _vertices(loop.get("vertices", []))


def _text(d, e) -> None:
    """Letters of a text whose plane faces down are seen from behind. A text style that runs backwards draws just that. Text fitted
    between two points has no such form, so it is kept readable in the same place."""
    e.position = world(e.position)
    if e.align_point is not None:
        e.align_point = world(e.align_point)
    e.rotation = 0.0 - e.rotation
    rec = d.tables["textstyles"].get(e.style) or {}
    if fitted(e):
        e.position, e.align_point = e.align_point, e.position
        e.style = style_like(d, e.style, False, bool(rec.get("upside_down")))
    else:
        e.style = style_like(d, e.style, not rec.get("backwards"), bool(rec.get("upside_down")))


def lettering(d, e, flags: int) -> None:
    """A text says by itself (group 71) that it runs backwards (2) or upside down (4). FormCAD keeps that in the text style."""
    if flags & 6:
        e.style = style_like(d, e.style, bool(flags & 2) and not fitted(e), bool(flags & 4))


def fitted(e) -> bool:
    return e.halign in FITTED and e.align_point is not None


def style_like(d, name: str, back: bool, upside: bool) -> str:
    """The name of a text style like `name` that runs backwards or upside down as asked; it is made when there is none."""
    styles = d.tables["textstyles"]
    rec = styles.get(name) or T.new_textstyle(name)
    if bool(rec.get("backwards")) == back and bool(rec.get("upside_down")) == upside:
        return name
    want = {**copy.deepcopy(rec), "backwards": back, "upside_down": upside}
    low = name.casefold()
    for other in styles.values():
        o = str(other["name"]).casefold()
        if (o.startswith(low + " ") or low.startswith(o + " ")) and {**other, "name": ""} == {**want, "name": ""}:
            return other["name"]
    base = name + (" backwards" if back else "") + (" upside down" if upside else "") + ("" if back or upside else " forwards")
    want["name"], n = base, 1
    while styles.get(want["name"]) is not None:
        n += 1
        want["name"] = "%s %d" % (base, n)
    styles.put(want)
    return want["name"]


def _mtext(e, turn: float) -> None:
    """Paragraph text cannot run backwards, so it stays readable and fills the same box: the side it is attached by changes over."""
    c, s = math.cos(turn), math.sin(turn)
    row, col = divmod(max(1, min(int(e.attachment or 1), 9)) - 1, 3)
    if c < -1e-9 or (abs(c) <= 1e-9 and s < 0):
        turn, col = turn + math.pi, 2 - col
    else:
        row = 2 - row
    e.attachment = row * 3 + col + 1
    e.rotation = math.remainder(turn, math.tau) + 0.0


def _dimension(d, e) -> None:
    from app.cmd.grips import Xf

    for name in ("def_point", "p13", "p14", "p15"):
        v = getattr(e, name)
        if v is not None:
            setattr(e, name, world(v))
    angles = {k: 0.0 - float(e.marks[k]) for k in ("text_angle",) if e.marks.get(k) is not None}
    rotation = 0.0 - e.rotation
    dimgrips.transform(e, Xf("mirror", [0.0, 0.0], math.pi / 2.0), world)
    e.marks.update(angles)
    e.rotation = rotation


def _hatch(d, e) -> None:
    from app.interchange.dxf_read import _same_pattern

    _region(d, e)
    e.elevation = 0.0 - e.elevation
    if e.gradient:
        g = float(e.gradient.get("angle", 0.0) or 0.0)
        e.gradient["angle"] = 0.0 - g if str(e.gradient.get("name", "")).upper().endswith("SPHERICAL") else math.pi - g
    e.origin = [0.0 - e.origin[0], float(e.origin[1])]
    if isinstance(e.origin_mode, str):
        e.origin_mode = SIDES.get(e.origin_mode, e.origin_mode)
    fams = None if e.solid or e.gradient or patterns.is_solid(e.pattern) else patterns.families_of(e)
    turn = 0.0 - e.pattern_angle
    e.pattern_angle = turn
    if fams is None:
        return
    fams = [_mirrored(f) for f in fams]
    own = patterns.lookup(e.pattern)[1]
    if own and not e.annotative:
        k = (e.pattern_scale or 1.0) * patterns.scale_unit(d.metric)
        for quarter in (0.0, 90.0, 180.0, 270.0):
            shift = _same_pattern([_plain(_turned(f, quarter)) for f in fams], [_plain(f) for f in own])
            if shift is not None and (e.origin_mode == "current" or math.hypot(*shift) < 1e-6):
                e.pattern_angle = turn + math.radians(quarter)
                x, y = _spun(shift, e.pattern_angle)
                e.origin = [round(e.origin[0] + x * k, 9) + 0.0, round(e.origin[1] + y * k, 9) + 0.0]
                e.pattern_lines = []
                return
    e.pattern_lines = fams


def _mirrored(f: dict) -> dict:
    ox, oy = (f.get("origin") or [0.0, 0.0])[:2]
    dx, dy = (f.get("offset") or [0.0, 0.0])[:2]
    return {**f, "angle": (180.0 - float(f.get("angle", 0.0))) % 360.0, "origin": [0.0 - ox, float(oy)], "offset": [float(dx), 0.0 - dy], "dashes": [float(v) for v in f.get("dashes") or []]}


def _turned(f: dict, quarter: float) -> dict:
    return {**f, "angle": f["angle"] - quarter, "origin": list(_spun(f["origin"], -math.radians(quarter)))}


def _plain(f: dict) -> dict:
    """The same lines, told in one way: a family runs to both sides, and a line without dashes in both directions."""
    angle, (dx, dy) = float(f.get("angle", 0.0)) % 360.0, (f.get("offset") or [0.0, 0.0])[:2]
    if not f.get("dashes"):
        angle, dx = angle % 180.0, 0.0
        if angle > 180.0 - 1e-6:
            angle = 0.0
    if dy < 0:
        dx, dy = -dx, -dy
    return {"angle": angle, "origin": list((f.get("origin") or [0.0, 0.0])[:2]), "offset": [dx, dy], "dashes": list(f.get("dashes") or [])}


def _spun(p, angle: float) -> tuple:
    c, s = math.cos(angle), math.sin(angle)
    return c * p[0] - s * p[1], s * p[0] + c * p[1]


def untilted(ent, normal):
    """A flat polyline of straight pieces in a tilted plane as a 3D polyline, else None."""
    from ezdxf.math import OCS

    if ent.kind != "lwpolyline" or ent.thickness or ent.const_width or any(v.get("bulge") or v.get("sw") or v.get("ew") for v in ent.vertices):
        return None
    ocs = OCS(normal)
    out = Polyline3d(points=[[float(c) for c in ocs.to_wcs((v["p"][0], v["p"][1], ent.elevation))] for v in ent.vertices], closed=ent.closed)
    for name in ("handle", "layer", "color", "linetype", "lineweight", "ltscale", "transparency", "visible", "plot_style", "xdata", "reactors", "annotation_scales"):
        setattr(out, name, getattr(ent, name))
    out.extra = {k: v for k, v in ent.extra.items() if k != "old_style"}
    return out


_KINDS = {
    "point": _point, "circle": _circle, "arc": _arc, "ellipse": _ellipse, "lwpolyline": _polyline, "solid": _solid, "insert": _insert, "underlay": _underlay,
    "mline": _mline, "region": _region, "text": _text, "attdef": _text, "dimension": _dimension, "hatch": _hatch,
}
