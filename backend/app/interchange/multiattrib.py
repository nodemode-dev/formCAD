"""Attributes of several lines hold a multiline text of their own. FormCAD keeps their value with \\P between the lines, as such text is written
in a file, and what the letters looked like next to it, so an unedited value goes back as it came."""

import math

from ezdxf.entities import MText

from app.doc.entities import Text
from app.interchange import dxfcommon as C

STEP = 5.0 / 3.0


def read(e, style: str):
    """The value, what is kept beside it, and the place of the first line; None for an attribute of one line."""
    if not getattr(e, "has_embedded_mtext_entity", False) or (e.dxf.hasattr("extrusion") and e.dxf.extrusion[2] < 0):
        return None
    m = e.virtual_mtext_entity()
    lines = m.plain_text(split=True) or [""]
    x = m.dxf
    height = float(x.get("char_height", 0.0) or e.dxf.get("height", 2.5) or 2.5)
    attach = int(x.get("attachment_point", 1) or 1)
    spacing = float(x.get("line_spacing_factor", 1.0) or 1.0)
    rot = math.radians(float(m.get_rotation()))
    drop = (len(lines) - 1) * height * STEP * spacing
    row = (attach - 1) // 3
    up = -height if row == 0 else (drop - height) / 2.0 if row == 1 else drop
    at = [float(x.insert[0]) - up * math.sin(rot), float(x.insert[1]) + up * math.cos(rot), 0.0]
    value = "\\P".join(C.unesc_line(s) for s in lines)
    kept = {"value": value, "contents": m.text, "attachment": attach, "width": float(x.get("width", 0.0) or 0.0), "spacing": spacing}
    halign = (attach - 1) % 3
    text = Text(position=at, align_point=list(at) if halign else None, height=height, text=value, rotation=rot, style=style, halign=halign, width_factor=float(e.dxf.get("width", 1.0) or 1.0))
    return value, kept, text


def write(ent, text, kept) -> None:
    """Gives `ent`, already placed like the first line `text`, its several lines."""
    kept = kept or {}
    value = str(text.text)
    lines = value.split("\\P")
    contents = kept["contents"] if kept.get("value") == value else "\\P".join(C.esc_multi(s) for s in lines)
    column = {1: 1, 2: 2, 4: 1}.get(int(text.halign), 0)
    attach = int(kept.get("attachment") or 1)
    row = (attach - 1) // 3
    drop = (len(str(kept.get("value", value)).split("\\P")) - 1) * text.height * STEP * float(kept.get("spacing") or 1.0)
    up = text.height if row == 0 else (text.height - drop) / 2.0 if row == 1 else -drop
    p = text.align_point if text.align_point is not None and text.halign else text.position
    s, c = math.sin(text.rotation), math.cos(text.rotation)
    m = MText.new(dxfattribs={"insert": (p[0] - up * s, p[1] + up * c, 0.0), "char_height": float(text.height), "width": float(kept.get("width") or 0.0),
                              "attachment_point": 3 * row + 1 + column, "text_direction": (c, s, 0.0),
                              "style": text.style, "line_spacing_factor": float(kept.get("spacing") or 1.0)}, doc=ent.doc)
    m.text = contents
    place = {k: ent.dxf.get(k) for k in ("insert", "align_point", "halign", "valign", "height", "rotation") if ent.dxf.hasattr(k)}
    ent.set_mtext(m, graphic_properties=False)
    for k in ("align_point", "halign", "valign"):
        ent.dxf.discard(k)
    ent.dxf.update(place)
    ent.dxf.text = C.esc_line(" ".join(lines))
