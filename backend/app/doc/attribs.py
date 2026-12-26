import copy
import math
import re

from app.doc import blockdefs, blockxf, geom
from app.doc.entities import AttDef, Text
from app.text.model import compose

MAX_VALUE = 2048
MAX_TAG = 255
MODE_KEYS = ("invisible", "constant", "verify", "preset", "lock_position", "annotative", "multiline")


class AttribError(Exception):
    pass


def normalize_tag(tag) -> str:
    t = re.sub(r"\s+", "_", str(tag if tag is not None else "").strip()).upper()
    if not t:
        raise AttribError("Tag cannot be null.")
    if len(t) > MAX_TAG:
        raise AttribError("The tag is too long.")
    return t


def check_value(value) -> str:
    v = str(value if value is not None else "")
    if len(v) > MAX_VALUE:
        raise AttribError("The new value is too long.")
    return v


def mode_of(adef, key: str) -> bool:
    return bool((adef.modes or {}).get(key, False))


def definitions(d, block: str) -> list:
    return [e for e in blockdefs.children(d, block) if e.kind == "attdef"]


def definition(d, block: str, tag: str):
    key = str(tag).casefold()
    for e in definitions(d, block):
        if e.tag.casefold() == key:
            return e
    return None


def find(ins, tag: str):
    key = str(tag).casefold()
    for a in ins.attributes or []:
        if str(a.get("tag", "")).casefold() == key:
            return a
    return None


def new_instance(adef, value=None) -> dict:
    return {
        "tag": adef.tag,
        "value": check_value(adef.default if value is None else value),
        "lock_position": mode_of(adef, "lock_position"),
        "layer": None,
        "color": None,
        "linetype": None,
        "lineweight": None,
        "shift": None,
        "at": None,
        "vis": not mode_of(adef, "invisible"),
    }


def instances_for(d, block: str, values: dict | None = None) -> list:
    given = {str(k).casefold(): v for k, v in (values or {}).items()}
    out = []
    for adef in definitions(d, block):
        if mode_of(adef, "constant"):
            continue
        out.append(new_instance(adef, given.get(adef.tag.casefold())))
    return out


def asked(d, block: str) -> list:
    return [a for a in definitions(d, block) if not mode_of(a, "constant") and not mode_of(a, "preset")]


def sync_insert(d, ins, renames: dict | None = None) -> int:
    old = {str(a.get("tag", "")).casefold(): a for a in (ins.attributes or [])}
    fresh = []
    for adef in definitions(d, ins.block):
        if mode_of(adef, "constant"):
            continue
        key = adef.tag.casefold()
        prev = old.get(key)
        if prev is None and renames:
            prev = old.get(str(renames.get(key, "")).casefold())
        fresh.append(new_instance(adef, prev["value"] if prev is not None else None))
        if prev is not None and prev.get("off"):
            fresh[-1].update(off=True, vis=False)
    ins.attributes = fresh
    return len(fresh)


def sync_block(d, name: str, renames: dict | None = None) -> int:
    rec = blockdefs.lookup(d, name)
    if rec is None:
        raise AttribError('Block "%s" not found.' % name)
    n = 0
    for ref in blockdefs.references(d, rec["name"]):
        live = d.modify(ref.handle)
        sync_insert(d, live, renames)
        refresh_cache(d, live)
        n += 1
    return n


def is_hidden(adef, att=None) -> bool:
    if (att or {}).get("off"):
        return True
    own = (att or {}).get("hidden")
    return mode_of(adef, "invisible") if own is None else bool(own)


def is_shown(adef, attmode: int, att=None) -> bool:
    if attmode == 0 or (att or {}).get("off") or (att is None and not adef.visible):
        return False
    return attmode == 2 or not is_hidden(adef, att)


def _inverse_linear(m):
    det = m[0] * m[3] - m[1] * m[2]
    if abs(det) < 1e-300:
        return None
    return (m[3] / det, -m[1] / det, -m[2] / det, m[0] / det)


PLACE = ("height", "rotation", "width_factor", "oblique", "halign", "valign")


def as_stray(text) -> dict:
    """What an attribute without a definition in its block needs to be drawn from; `text` is in world coordinates."""
    return {"style": text.style, "position": list(text.position), "align_point": list(text.align_point) if text.align_point is not None else None, **{k: getattr(text, k) for k in PLACE}}


def stray(att):
    """A definition for an attribute that came with a file whose block does not define it."""
    row = (att or {}).get("stray")
    if not row:
        return None
    return AttDef(tag=str(att.get("tag", "")), modes={"lock_position": bool(att.get("lock_position"))}, **row)


def _local_text(adef, value, att) -> Text:
    """The text in the coordinates of the block: like its definition, or as the drawing it came from has it (`own`)."""
    own = (att or {}).get("own") or {}
    shift = (att or {}).get("shift") or [0.0, 0.0]
    t = Text(text=str(value), style=(att or {}).get("style") or adef.style, **{k: own.get(k, getattr(adef, k)) for k in PLACE})
    p, ap = own.get("position", adef.position), own.get("align_point", adef.align_point)
    t.position = [p[0] + shift[0], p[1] + shift[1], 0.0]
    t.align_point = [ap[0] + shift[0], ap[1] + shift[1], 0.0] if ap is not None else None
    return t


def reference_text(adef, value, m, att=None, d=None) -> Text:
    t = _local_text(adef, value, att)
    t = blockxf.text_through(t, m, d) or t
    t.layer = (att or {}).get("layer") or adef.layer
    col = (att or {}).get("color")
    t.color = adef.color if col is None else col
    lt = (att or {}).get("linetype")
    t.linetype = adef.linetype if lt is None else lt
    lw = (att or {}).get("lineweight")
    t.lineweight = adef.lineweight if lw is None else lw
    t.ltscale = adef.ltscale
    t.transparency = adef.transparency
    return t


def several(adef, att=None):
    """What is kept of the multiline text of an attribute; None for an attribute of one line."""
    if att is not None and att.get("mtext"):
        return att["mtext"]
    return (adef.extra.get("mtext") or {}) if mode_of(adef, "multiline") else None


def lines_of(t, kept) -> list:
    """The lines of an attribute, each as a text of its own. The first one lies where the attribute lies."""
    if kept is None:
        return [t]
    out = []
    step = t.height * 5.0 / 3.0 * float(kept.get("spacing") or 1.0)
    rows = t.text.split("\\P")
    held = (int(kept.get("attachment") or 1) - 1) // 3
    rise = (len(rows) - len(str(kept.get("value", t.text)).split("\\P"))) * held / 2.0
    for n, line in enumerate(rows):
        i = n - rise
        x = copy.deepcopy(t)
        x.text = line
        for p in (x.position, x.align_point):
            if p is not None:
                p[0] += i * step * math.sin(t.rotation)
                p[1] -= i * step * math.cos(t.rotation)
        out.append(x)
    return out


def _anchor(t):
    return t.align_point if t.align_point is not None and (t.halign or t.valign) else t.position


def _shift_to(adef, t):
    """How far the text lies from its definition when that is all that differs, else None."""
    fitted = adef.halign in (3, 5) and adef.align_point is not None
    if (t.halign, t.valign, t.align_point is None) != (int(adef.halign), int(adef.valign), not (adef.halign or adef.valign) or adef.align_point is None):
        return None
    if abs(t.height - adef.height) > 1e-6 * adef.height or abs(t.oblique - adef.oblique) > 1e-6:
        return None
    if not fitted and (abs(math.remainder(t.rotation - adef.rotation, math.tau)) > 1e-6 or abs(t.width_factor - adef.width_factor) > 1e-6):
        return None
    a, b = _anchor(adef), _anchor(t)
    if fitted and math.dist([t.position[i] - adef.position[i] for i in (0, 1)], [b[i] - a[i] for i in (0, 1)]) > 1e-6:
        return None
    return [b[0] - a[0], b[1] - a[1]]


def place_like(d, adef, m, att: dict, text, flags: int = 0, down: bool = False) -> None:
    """Gives the attribute the place a file has for it. `text` is the attribute as stored, `flags` its letters that run backwards (2)
    or upside down (4), and `down` says that its plane faces down. It covers the same box in letters that can be read."""
    styles = d.tables["textstyles"]
    drawn, rec = styles.get(adef.style) or {}, styles.get(text.style) or {}
    letters = [bool(flags & bit) if flags & 6 else bool(rec.get(k)) for bit, k in ((2, "backwards"), (4, "upside_down"))]
    kx, ky = (-1.0 if a != bool(drawn.get(k)) else 1.0 for a, k in zip(letters, ("backwards", "upside_down")))
    rot, at = text.rotation, _anchor(text)
    if text.halign in (3, 5) and text.align_point is not None:
        rot, at = geom.angle_of(text.position, text.align_point), [(p + q) / 2.0 for p, q in zip(text.position, text.align_point)]
    c, s = math.cos(rot), math.sin(rot)
    a, b, e = kx * c * c + ky * s * s, (kx - ky) * c * s, kx * s * s + ky * c * c
    look = (a, b, b, e, at[0] - a * at[0] - b * at[1], at[1] - b * at[0] - e * at[1])
    if down:
        look = compose((-1.0, 0.0, 0.0, 1.0, 0.0, 0.0), look)
    text.style = adef.style
    linear = _inverse_linear(m)
    text = blockxf.text_through(text, look, d) if text.height > 0 else None
    if text is None or linear is None:
        return
    mirrored = (kx * ky < 0) != down
    if mirrored and not blockxf.upright(text.rotation):
        blockxf.turn_over(text, d)
    back = (*linear, -(linear[0] * m[4] + linear[2] * m[5]), -(linear[1] * m[4] + linear[3] * m[5]))
    ways = [blockxf.text_through(copy.deepcopy(text), back, d)]
    if mirrored:
        ways.append(blockxf.text_through(blockxf.turn_over(copy.deepcopy(text), d), back, d))
    shifts = [_shift_to(adef, t) for t in ways]
    shift = next((x for x in shifts if x is not None), None)
    if shift is None:
        t = ways[0]
        att["own"] = {**{k: getattr(t, k) for k in PLACE}, "position": t.position[:2], "align_point": t.align_point[:2] if t.align_point is not None else None}
    elif math.hypot(*shift) > 1e-6:
        att["shift"] = shift


def constant_defs(d, block: str) -> list:
    return [a for a in definitions(d, block) if mode_of(a, "constant")]


def shown_texts(d, ins, attmode: int | None = None, m=None) -> list:
    rec = blockdefs.lookup(d, ins.block)
    if rec is None:
        return []
    if attmode is None:
        attmode = int(d.header.get("ATTMODE", 1))
    if m is None:
        m = blockxf.insert_matrices(ins, rec)[0]
    out = []
    defs = {a.tag.casefold(): a for a in definitions(d, rec["name"])}
    for att in ins.attributes or []:
        adef = defs.get(str(att.get("tag", "")).casefold()) or stray(att)
        if adef is None or not is_shown(adef, attmode, att):
            continue
        out += [(att, t) for t in lines_of(reference_text(adef, att.get("value", ""), m, att, d), several(adef, att))]
    for adef in constant_defs(d, rec["name"]):
        if is_shown(adef, attmode):
            out += [(None, t) for t in lines_of(reference_text(adef, adef.default, m, None, d), several(adef))]
    return out


def cache_rows(d, ins) -> list:
    rec = blockdefs.lookup(d, ins.block)
    if rec is None:
        return []
    m = blockxf.insert_matrices(ins, rec)[0]
    defs = {a.tag.casefold(): a for a in definitions(d, rec["name"])}
    rows = []
    for att in ins.attributes or []:
        adef = defs.get(str(att.get("tag", "")).casefold()) or stray(att)
        if adef is None:
            rows.append({"at": None, "vis": False, "lock_position": bool(att.get("lock_position", False))})
            continue
        t = reference_text(adef, att.get("value", ""), m, att, d)
        anchor = t.align_point if t.align_point is not None else t.position
        rows.append({"at": [float(anchor[0]), float(anchor[1])], "vis": not is_hidden(adef, att), "lock_position": bool(att.get("lock_position", False)) or mode_of(adef, "lock_position")})
    return rows


def cache_current(ins) -> list:
    return [{"at": a.get("at"), "vis": a.get("vis", True), "lock_position": bool(a.get("lock_position", False))} for a in (ins.attributes or [])]


def refresh_cache(d, ins) -> None:
    rows = cache_rows(d, ins)
    for att, row in zip(ins.attributes or [], rows):
        att.update(row)


def move_attribute(ins, tag: str, to) -> None:
    att = find(ins, tag)
    if att is None:
        raise AttribError('No attribute "%s".' % tag)
    if att.get("lock_position"):
        raise AttribError("The attribute position is locked.")
    if not att.get("at"):
        raise AttribError("The attribute has no placement yet.")
    sx = ins.scale[0] if ins.scale else 1.0
    sy = ins.scale[1] if ins.scale and len(ins.scale) > 1 else sx
    ca, sa = math.cos(ins.rotation), math.sin(ins.rotation)
    m = (ca * sx, sa * sx, -sa * sy, ca * sy, 0.0, 0.0)
    inv = _inverse_linear(m)
    if inv is None:
        raise AttribError("The block reference is degenerate.")
    dx, dy = to[0] - att["at"][0], to[1] - att["at"][1]
    lx = inv[0] * dx + inv[2] * dy
    ly = inv[1] * dx + inv[3] * dy
    old = att.get("shift") or [0.0, 0.0]
    att["shift"] = [old[0] + lx, old[1] + ly]
    att["at"] = [float(to[0]), float(to[1])]


def burst_texts(d, ins) -> list:
    out = []
    for _att, t in shown_texts(d, ins, 1):
        t.handle = 0
        t.owner = ins.owner
        out.append(t)
    return out


def adef_from_text_args(position, tag, prompt, default, height, rotation, style, modes, halign=0, valign=0, align_point=None) -> AttDef:
    m = {k: False for k in MODE_KEYS}
    for k, v in (modes or {}).items():
        if k in m:
            m[k] = bool(v)
    return AttDef(position=[position[0], position[1], 0.0], align_point=([align_point[0], align_point[1], 0.0] if align_point is not None else None), tag=normalize_tag(tag), prompt=str(prompt or ""), default=str(default if default is not None else ""), height=float(height), rotation=float(rotation), style=style, modes=m, halign=int(halign), valign=int(valign))


def display_text(adef) -> Text:
    t = Text(position=list(adef.position), align_point=(list(adef.align_point) if adef.align_point is not None else None), height=adef.height, text=adef.tag, rotation=adef.rotation, width_factor=adef.width_factor, oblique=adef.oblique, style=adef.style, halign=adef.halign, valign=adef.valign)
    t.layer, t.color, t.linetype, t.lineweight, t.ltscale, t.transparency = adef.layer, adef.color, adef.linetype, adef.lineweight, adef.ltscale, adef.transparency
    return t


def unique_tag(d, block: str, tag: str, skip=None) -> bool:
    key = tag.casefold()
    for a in definitions(d, block):
        if a is skip or (skip is not None and a.handle == skip.handle):
            continue
        if a.tag.casefold() == key:
            return False
    return True
