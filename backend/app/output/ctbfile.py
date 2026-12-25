"""Plot style tables of other programs (.ctb and .stb), read from the folder of the drawing or from FormCAD's own folder of plot styles."""
import os
import zlib

from ezdxf.addons import acadctb

from app.core import reach
from app.output import plotstyle as P

FILLS = {64: "solid", 65: "checkerboard", 66: "crosshatch", 67: "diamonds", 68: "horizontal", 69: "slant_left", 70: "slant_right", 71: "dots", 72: "vertical"}
CAPS = {0: "butt", 1: "square", 2: "round", 3: "diamond"}
JOINS = {0: "miter", 1: "bevel", 2: "round", 3: "diamond"}
HEAD = 60
_known: dict = {}


def _style(name: str, s, width) -> dict:
    out = P.blank_style(name, str(s.description or "")[:P.MAX_NAME])
    if not s.has_object_color():
        out["color"] = list(s.color)
    out["grayscale"] = bool(s.grayscale)
    out["screening"] = int(s.screen)
    out["lineweight"] = width if s.lineweight else None
    out["cap"], out["join"], out["fill"] = CAPS.get(s.end_style, "object"), JOINS.get(s.join_style, "object"), FILLS.get(s.fill_style, "object")
    return P.clean_style(out, name)


def read(path: str) -> dict:
    with open(path, "rb") as fh:
        body = zlib.decompressobj().decompress(fh.read(P.MAX_FILE)[HEAD:], P.MAX_FILE).rstrip(b"\0")
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError:
        text = body.decode("latin-1")
    table = acadctb.new_ctb() if path.casefold().endswith(".ctb") else acadctb.new_stb()
    table.parse(text)
    name = os.path.basename(path)
    if isinstance(table, acadctb.ColorDependentPlotStyles):
        out = P.new_table("color", name, str(table.description or ""))
        for aci in range(1, 256):
            nm = "Color_%d" % aci
            out["styles"][nm.casefold()] = _style(nm, table[aci], table.get_lineweight(aci))
    else:
        out = P.new_table("named", name, str(table.description or ""))
        for nm, s in list(table.items())[:P.MAX_NAMED]:
            if nm.casefold() not in out["styles"]:
                out["order"].append(nm)
            out["styles"][nm.casefold()] = _style(nm, s, table.get_lineweight(nm))
    out["file"] = path
    return out


def beside(drawing: str, name):
    """The table called `name` next to the drawing or in the folder of plot styles, whatever the case of its letters."""
    want = os.path.basename(str(name or "").strip().replace("\\", "/")).casefold()
    if os.path.splitext(want)[1] not in P.FOREIGN_EXT:
        return None
    for folder in (os.path.dirname(drawing) if drawing else "", P.folder()):
        try:
            hit = next((f for f in sorted(os.listdir(folder)) if f.casefold() == want), None) if folder else None
            if hit is None:
                continue
            path = os.path.join(folder, hit)
            if reach.linked(path, drawing):
                continue
            st = os.stat(path)
            key = (path, st.st_mtime_ns, st.st_size)
            if key not in _known:
                if st.st_size > P.MAX_FILE:
                    continue
                if len(_known) > 16:
                    _known.clear()
                _known[key] = read(path)
            return _known[key]
        except Exception:
            continue
    return None
