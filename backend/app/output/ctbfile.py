"""Plot style tables of other programs (.ctb and .stb), read from the folder of the drawing or from FormCAD's own folder of plot styles."""
import io
import os
import struct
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
    out["linetype"] = P.LINETYPES[s.linetype][0] if 0 <= s.linetype < len(P.LINETYPES) else None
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


def _number(names: dict, word: str, other: int) -> int:
    return next((n for n, w in names.items() if w == word), other)


def packed(table: dict, ext: str) -> bytes:
    """The table as the bytes of a .ctb or .stb file."""
    color = ext == ".ctb"
    if color != (table["kind"] == "color"):
        raise P.StyleError("A table that goes by colour is written as .ctb, a table with named styles as .stb.")
    out = acadctb.new_ctb() if color else acadctb.new_stb()
    out.description = one_line(table.get("description", ""))
    for i, name in enumerate(table["order"]):
        st = table["styles"][name.casefold()]
        normal = not color and name.casefold() == "normal"
        s = out[i + 1] if color else out["Normal"] if normal else out.new_style(one_line(name))
        s.description = one_line(st["description"])
        if st["color"] is not None:
            s.color = tuple(st["color"])
        s.grayscale = st["grayscale"]
        s.screen = st["screening"]
        names = [n.casefold() for n, _p in P.LINETYPES]
        lt = str(st["linetype"] or "").casefold()
        s.linetype = names.index(lt) if lt in names else acadctb.OBJECT_LINETYPE
        if st["lineweight"] is not None:
            s.lineweight = min(range(1, len(out.lineweights)), key=lambda k: abs(out.lineweights[k] - max(st["lineweight"], 0.01)))
            if abs(out.lineweights[s.lineweight] - max(st["lineweight"], 0.01)) > 0.004:
                out.lineweights.append(round(st["lineweight"], 2))
                s.lineweight = len(out.lineweights) - 1
        s.end_style = _number(CAPS, st["cap"], acadctb.END_STYLE_OBJECT)
        s.join_style = _number(JOINS, st["join"], acadctb.JOIN_STYLE_OBJECT)
        s.fill_style = _number(FILLS, st["fill"], acadctb.FILL_STYLE_OBJECT)
    text = io.StringIO()
    out.write_content(text)
    try:
        body = text.getvalue().encode("cp1252")
    except UnicodeEncodeError:
        body = text.getvalue().encode("utf-8")
    body += b"\0"
    small = zlib.compress(body)
    return b"PIAFILEVERSION_2.0,%s,compress\r\npmzlibcodec" % (b"CTBVER1" if color else b"STBVER1") + struct.pack("<III", zlib.adler32(small), len(body), len(small)) + small


def one_line(text) -> str:
    return " ".join(str(text).split())


def lost(table: dict) -> list:
    """The linetypes of the table that a .ctb or .stb file has no number for."""
    known = {n.casefold() for n, _p in P.LINETYPES}
    return sorted({s["linetype"] for s in table["styles"].values() if s["linetype"] and s["linetype"].casefold() not in known})


def listing(drawing: str) -> dict:
    """The tables of other programs beside the drawing and in the folder of plot styles, by their names in small letters."""
    out = {}
    for folder in (os.path.dirname(drawing) if drawing else "", P.folder()):
        try:
            names = sorted(os.listdir(folder)) if folder else []
        except OSError:
            continue
        for fn in names:
            if os.path.splitext(fn)[1].lower() in P.FOREIGN_EXT and fn.casefold() not in out and len(out) < 200:
                table = beside(drawing, fn)
                if table is not None:
                    out[fn.casefold()] = table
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
                if len(_known) > 200:
                    _known.clear()
                _known[key] = read(path)
            return _known[key]
        except Exception:
            continue
    return None
