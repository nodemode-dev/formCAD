from app.interchange.dwgcodec.dual import codes

SOFT_OWNER, HARD_OWNER, SOFT_PTR, HARD_PTR = 2, 3, 4, 5


def _count(c, r, name, kind, listname):
    r.setdefault(listname, [])
    return c.count(r, name, kind, listname)


def _entry(c, r):
    c.T(r, "name")
    c.B(r, "flag64")
    if c.ver < 2007:
        c.BS(r, "xrefindex")
    c.B(r, "xdep")


def _control(c, r, extra=()):
    n = _count(c, r, "num_entries", "BL", "entries")
    c.Hs(r, "entries", n, SOFT_OWNER)
    for name in extra:
        c.H(r, name, HARD_OWNER)


@codes("BLOCK_CONTROL")
def block_control(c, r):
    _control(c, r, ("model_space", "paper_space"))


@codes("LAYER_CONTROL", "STYLE_CONTROL", "VIEW_CONTROL", "UCS_CONTROL", "VPORT_CONTROL", "APPID_CONTROL", "VX_CONTROL")
def table_control(c, r):
    _control(c, r)


@codes("LTYPE_CONTROL")
def ltype_control(c, r):
    _control(c, r, ("bylayer", "byblock"))


@codes("DIMSTYLE_CONTROL")
def dimstyle_control(c, r):
    n = _count(c, r, "num_entries", "BL", "entries")
    if c.ver >= 2000:
        k = _count(c, r, "num_hard", "RC", "hard")
    c.Hs(r, "entries", n, SOFT_OWNER)
    if c.ver >= 2000:
        c.Hs(r, "hard", k, HARD_PTR)


def _insert_rcs(c, r):
    if c.reading:
        out = []
        while True:
            t = {}
            if not c.RC(t, "v"):
                break
            out.append(t["v"])
        r["insert_rcs"] = out
        return out
    out = r.get("insert_rcs")
    if out is None:
        out = r["insert_rcs"] = [1] * len(r.get("inserts", ()))
    for v in out:
        c.RC({"v": v}, "v")
    c.RC({"v": 0}, "v")
    return out


def _block_values(c, r, counted: bool) -> tuple:
    v = c.ver
    owned, rcs = 0, []
    if counted:
        owned = _count(c, r, "num_owned", "BL", "owned")
    c.P3BD(r, "base")
    c.T(r, "xref_path")
    if v >= 2000:
        rcs = _insert_rcs(c, r)
        c.T(r, "description")
        if not c.reading:
            r["preview_size"] = len(r.get("preview", b""))
        c.BL(r, "preview_size")
        c.RAW(r, "preview", r["preview_size"])
    if v >= 2007:
        c.BS(r, "insunits")
        c.B(r, "explodable")
        c.RC(r, "block_scaling")
    return owned, rcs


def _reference(c, r) -> tuple:
    """An external reference owns nothing and has no count of what it owns. FormCAD up to 0.86 wrote one; such a record ends in the
    wrong place and is read again with it."""
    at, words = c.m.pos, c.ss.pos if c.ss else 0
    first, exact = None, True
    for counted, exact in ((False, True), (True, True), (False, False)):
        c.m.pos = at
        if c.ss:
            c.ss.pos = words
        got = {}
        try:
            owned, rcs = _block_values(c, got, counted)
        except (IndexError, ValueError, OverflowError, UnicodeDecodeError) as err:
            first = first or err
            continue
        if c.m.pos == c.m.end or not exact:
            r.update({"owned": []}, **got)
            return owned, rcs
    raise ValueError("reference block cannot be read (%s)" % first)


@codes("BLOCK_HEADER")
def block_header(c, r):
    v = c.ver
    _entry(c, r)
    c.B(r, "anonymous")
    c.B(r, "hasattrs")
    c.B(r, "xref")
    c.B(r, "overlaid")
    if v >= 2000:
        c.B(r, "loaded")
    apart = bool(r["xref"] or r["overlaid"])
    if apart and c.reading and v >= 2004:
        owned, rcs = _reference(c, r)
    else:
        if apart:
            r["owned"] = []
        owned, rcs = _block_values(c, r, v >= 2004 and not apart)
    c.H(r, "xref_block", HARD_PTR)
    c.H(r, "block_entity", HARD_OWNER)
    if v < 2004:
        if not r["xref"] and not r["overlaid"]:
            c.H(r, "first_entity", SOFT_PTR)
            c.H(r, "last_entity", SOFT_PTR)
    else:
        c.Hs(r, "owned", owned, HARD_OWNER)
    c.H(r, "endblk_entity", HARD_OWNER)
    if v >= 2000:
        c.Hs(r, "inserts", len(rcs), SOFT_PTR)
        c.H(r, "layout", HARD_PTR)


@codes("LAYER")
def layer(c, r):
    v = c.ver
    _entry(c, r)
    if v < 2000:
        c.B(r, "frozen")
        c.B(r, "off")
        c.B(r, "frozen_new")
        c.B(r, "locked")
    else:
        c.BS(r, "values")
    c.CMC(r, "color")
    c.H(r, "xref_block", HARD_PTR)
    if v >= 2000:
        c.H(r, "plotstyle", HARD_PTR)
    if v >= 2007:
        c.H(r, "material", HARD_PTR)
    c.H(r, "ltype", HARD_PTR)
    if v >= 2013:
        c.H(r, "unknown_handle", HARD_PTR)


@codes("STYLE")
def style(c, r):
    _entry(c, r)
    c.B(r, "shapefile")
    c.B(r, "vertical")
    c.BD(r, "fixed_height")
    c.BD(r, "width_factor")
    c.BD(r, "oblique")
    c.RC(r, "generation")
    c.BD(r, "last_height")
    c.T(r, "font")
    c.T(r, "bigfont")
    c.H(r, "xref_block", HARD_PTR)


@codes("LTYPE")
def ltype(c, r):
    v = c.ver
    _entry(c, r)
    c.T(r, "description")
    c.BD(r, "pattern_length")
    c.RC(r, "alignment")
    n = _count(c, r, "num_dashes", "RC", "dashes")
    for i in range(n):
        d = c.item(r, "dashes", i)
        c.BD(d, "length")
        c.BS(d, "shape_code")
        c.RD(d, "x_offset")
        c.RD(d, "y_offset")
        c.BD(d, "scale")
        c.BD(d, "rotation")
        c.BS(d, "shape_flag")
    if v < 2007:
        if not c.reading:
            r["text_area"] = bytes(r.get("text_area", b""))[:256].ljust(256, b"\0")
        c.RAW(r, "text_area", 256)
    elif any(d["shape_flag"] & 2 for d in r.get("dashes", ())):
        if not c.reading:
            r["text_area"] = bytes(r.get("text_area", b""))[:512].ljust(512, b"\0")
        c.RAW(r, "text_area", 512)
    c.H(r, "xref_block", HARD_PTR)
    for i in range(n):
        c.H(r["dashes"][i], "shapefile", HARD_PTR)


def _view_mode(c, r):
    for k in ("vm_1", "vm_2", "vm_4", "vm_16_off"):
        c.B(r, k)


def _lighting(c, r):
    c.B(r, "use_default_lights")
    c.RC(r, "default_lighting_type")
    c.BD(r, "brightness")
    c.BD(r, "contrast")
    c.CMC(r, "ambient_color")


def _view_core(c, r):
    c.BD(r, "twist")
    c.BD(r, "lens_length")
    c.BD(r, "front_clip")
    c.BD(r, "back_clip")
    _view_mode(c, r)
    if c.ver >= 2000:
        c.RC(r, "render_mode")
    if c.ver >= 2007:
        _lighting(c, r)


def _render_handles(c, r):
    c.H(r, "background", SOFT_PTR)
    c.H(r, "visual_style", HARD_PTR)
    c.H(r, "sun", HARD_OWNER)


@codes("VIEW")
def view(c, r):
    v = c.ver
    _entry(c, r)
    c.BD(r, "height")
    c.BD(r, "width")
    c.P2RD(r, "center")
    c.P3BD(r, "target")
    c.P3BD(r, "direction")
    _view_core(c, r)
    c.B(r, "pspace")
    if v >= 2000:
        c.B(r, "associated_ucs")
        if r["associated_ucs"]:
            c.P3BD(r, "ucs_origin")
            c.P3BD(r, "ucs_x")
            c.P3BD(r, "ucs_y")
            c.BD(r, "ucs_elevation")
            c.BS(r, "ucs_ortho_view_type")
    if v >= 2007:
        c.B(r, "camera_plottable")
    c.H(r, "xref_block", HARD_PTR)
    if v >= 2007:
        _render_handles(c, r)
    if v >= 2000 and r["associated_ucs"]:
        c.H(r, "base_ucs", HARD_PTR)
        c.H(r, "named_ucs", HARD_PTR)
    if v >= 2007:
        c.H(r, "live_section", SOFT_PTR)


@codes("UCS")
def ucs(c, r):
    v = c.ver
    _entry(c, r)
    c.P3BD(r, "origin")
    c.P3BD(r, "x_dir")
    c.P3BD(r, "y_dir")
    if v >= 2000:
        c.BD(r, "elevation")
        c.BS(r, "ortho_view_type")
        c.BS(r, "ortho_type")
    c.H(r, "xref_block", HARD_PTR)
    if v >= 2000:
        c.H(r, "base_ucs", HARD_PTR)
        c.H(r, "named_ucs", HARD_PTR)


@codes("VPORT")
def vport(c, r):
    v = c.ver
    _entry(c, r)
    c.BD(r, "height")
    c.BD(r, "aspect")
    c.P2RD(r, "center")
    c.P3BD(r, "target")
    c.P3BD(r, "direction")
    _view_core(c, r)
    c.P2RD(r, "lower_left")
    c.P2RD(r, "upper_right")
    c.B(r, "ucsfollow")
    c.BS(r, "circle_zoom")
    c.B(r, "fast_zoom")
    c.B(r, "ucsicon_1")
    c.B(r, "ucsicon_2")
    c.B(r, "grid_on")
    c.P2RD(r, "grid_spacing")
    c.B(r, "snap_on")
    c.B(r, "snap_style")
    c.BS(r, "snap_isopair")
    c.BD(r, "snap_rotation")
    c.P2RD(r, "snap_base")
    c.P2RD(r, "snap_spacing")
    if v >= 2000:
        c.B(r, "unknown")
        c.B(r, "ucs_per_viewport")
        c.P3BD(r, "ucs_origin")
        c.P3BD(r, "ucs_x")
        c.P3BD(r, "ucs_y")
        c.BD(r, "ucs_elevation")
        c.BS(r, "ucs_ortho_type")
    if v >= 2007:
        c.BS(r, "grid_flags")
        c.BS(r, "grid_major")
    c.H(r, "xref_block", HARD_PTR)
    if v >= 2007:
        _render_handles(c, r)
    if v >= 2000:
        c.H(r, "named_ucs", HARD_PTR)
        c.H(r, "base_ucs", HARD_PTR)


@codes("APPID")
def appid(c, r):
    _entry(c, r)
    c.RC(r, "unknown")
    c.H(r, "xref_block", HARD_PTR)


@codes("VX")
def vx(c, r):
    _entry(c, r)
    c.B(r, "flag1")
    c.H(r, "xref_block", HARD_PTR)
    c.H(r, "viewport", SOFT_PTR)
    c.H(r, "prev_vx", HARD_PTR)


_R13_DIM = (("B", "dimtol"), ("B", "dimlim"), ("B", "dimtih"), ("B", "dimtoh"), ("B", "dimse1"), ("B", "dimse2"),
            ("B", "dimalt"), ("B", "dimtofl"), ("B", "dimsah"), ("B", "dimtix"), ("B", "dimsoxd"),
            ("RC", "dimaltd"), ("RC", "dimzin"), ("B", "dimsd1"), ("B", "dimsd2"), ("RC", "dimtolj"), ("RC", "dimjust"),
            ("RC", "dimfit"), ("B", "dimupt"), ("RC", "dimtzin"), ("RC", "dimaltz"), ("RC", "dimalttz"), ("RC", "dimtad"),
            ("BS", "dimunit"), ("BS", "dimaunit"), ("BS", "dimdec"), ("BS", "dimtdec"), ("BS", "dimaltu"), ("BS", "dimalttd"))
_BD1 = ("dimscale", "dimasz", "dimexo", "dimdli", "dimexe", "dimrnd", "dimdle", "dimtp", "dimtm")
_BD2 = ("dimtxt", "dimcen", "dimtsz", "dimaltf", "dimlfac", "dimtvp", "dimtfac", "dimgap")


def _all(c, r, kind, names):
    f = getattr(c, kind)
    for n in names:
        f(r, n)


def _dim_r13(c, r):
    for kind, n in _R13_DIM:
        getattr(c, kind)(r, n)
    _all(c, r, "BD", _BD1 + _BD2)
    _all(c, r, "T", ("dimpost", "dimapost", "dimblk", "dimblk1", "dimblk2"))
    _all(c, r, "BS", ("dimclrd", "dimclre", "dimclrt"))


def _dim_r2000(c, r):
    v = c.ver
    _all(c, r, "T", ("dimpost", "dimapost"))
    _all(c, r, "BD", _BD1)
    if v >= 2007:
        c.BD(r, "dimfxl")
        c.BD(r, "dimjogang")
        c.BS(r, "dimtfill")
        c.CMC(r, "dimtfillclr")
    _all(c, r, "B", ("dimtol", "dimlim", "dimtih", "dimtoh", "dimse1", "dimse2"))
    _all(c, r, "BS", ("dimtad", "dimzin", "dimazin"))
    if v >= 2007:
        c.BS(r, "dimarcsym")
    _all(c, r, "BD", _BD2 + ("dimaltrnd",))
    c.B(r, "dimalt")
    c.BS(r, "dimaltd")
    _all(c, r, "B", ("dimtofl", "dimsah", "dimtix", "dimsoxd"))
    _all(c, r, "CMC" if v >= 2004 else "BS", ("dimclrd", "dimclre", "dimclrt"))
    _all(c, r, "BS", ("dimadec", "dimdec", "dimtdec", "dimaltu", "dimalttd", "dimaunit", "dimfrac", "dimlunit",
                      "dimdsep", "dimtmove", "dimjust"))
    _all(c, r, "B", ("dimsd1", "dimsd2"))
    _all(c, r, "BS", ("dimtolj", "dimtzin", "dimaltz", "dimalttz"))
    c.B(r, "dimupt")
    c.BS(r, "dimfit")
    if v >= 2007:
        c.B(r, "dimfxlon")
    if v >= 2010:
        c.B(r, "dimtxtdirection")
        c.BD(r, "dimaltmzf")
        c.T(r, "dimaltmzs")
        c.BD(r, "dimmzf")
        c.T(r, "dimmzs")
    _all(c, r, "BS", ("dimlwd", "dimlwe"))


@codes("DIMSTYLE")
def dimstyle(c, r):
    v = c.ver
    _entry(c, r)
    if v < 2000:
        _dim_r13(c, r)
    else:
        _dim_r2000(c, r)
    c.B(r, "flag1")
    c.H(r, "xref_block", HARD_PTR)
    c.H(r, "dimtxsty", HARD_PTR)
    if v >= 2000:
        for n in ("dimldrblk", "dimblk_h", "dimblk1_h", "dimblk2_h"):
            c.H(r, n, HARD_PTR)
    if v >= 2007:
        for n in ("dimltype", "dimltex1", "dimltex2"):
            c.H(r, n, HARD_PTR)


def color(ver, aci=7, rgb=None, name=None, book=None):
    if ver < 2004:
        return {"index": aci}
    if rgb is not None:
        word = 0xC2000000 | (rgb & 0xFFFFFF)
    elif aci == 0:
        word = 0xC1000000
    elif aci == 256:
        word = 0xC0000000
    else:
        word = 0xC3000000 | (aci & 0xFF)
    out = {"index": 0, "rgb": word, "flag": (1 if name else 0) | (2 if book else 0)}
    if name:
        out["name"] = name
    if book:
        out["book"] = book
    return out


_ENTRY = {"name": "", "flag64": 1, "xrefindex": 0, "xdep": 0, "xref_block": 0}
_VIEWLIKE = {"target": (0.0, 0.0, 0.0), "direction": (0.0, 0.0, 1.0), "twist": 0.0, "lens_length": 50.0,
             "front_clip": 0.0, "back_clip": 0.0, "vm_1": 0, "vm_2": 0, "vm_4": 0, "vm_16_off": 1, "render_mode": 0,
             "use_default_lights": 1, "default_lighting_type": 1, "brightness": 0.0, "contrast": 0.0,
             "background": 0, "visual_style": 0, "sun": 0, "base_ucs": 0, "named_ucs": 0,
             "ucs_origin": (0.0, 0.0, 0.0), "ucs_x": (1.0, 0.0, 0.0), "ucs_y": (0.0, 1.0, 0.0), "ucs_elevation": 0.0}
_DEFAULTS = {
    "BLOCK_HEADER": {"anonymous": 0, "hasattrs": 0, "xref": 0, "overlaid": 0, "loaded": 0, "base": (0.0, 0.0, 0.0),
                     "xref_path": "", "description": "", "preview": b"", "insunits": 0, "explodable": 1,
                     "block_scaling": 0, "block_entity": 0, "first_entity": 0, "last_entity": 0, "owned": [],
                     "endblk_entity": 0, "inserts": [], "layout": 0},
    "LAYER": {"frozen": 0, "off": 0, "frozen_new": 0, "locked": 0, "values": 0x3F0, "plotstyle": 0, "material": 0,
              "ltype": 0, "unknown_handle": 0},
    "STYLE": {"vertical": 0, "shapefile": 0, "fixed_height": 0.0, "width_factor": 1.0, "oblique": 0.0, "generation": 0,
              "last_height": 0.2, "font": "txt", "bigfont": ""},
    "LTYPE": {"description": "", "pattern_length": 0.0, "alignment": 65, "dashes": [], "text_area": b""},
    "VIEW": dict(_VIEWLIKE, height=1.0, width=1.0, center=(0.0, 0.0), pspace=0, associated_ucs=0,
                 ucs_ortho_view_type=0, camera_plottable=0, live_section=0),
    "UCS": {"origin": (0.0, 0.0, 0.0), "x_dir": (1.0, 0.0, 0.0), "y_dir": (0.0, 1.0, 0.0), "elevation": 0.0,
            "ortho_view_type": 0, "ortho_type": 0, "base_ucs": 0, "named_ucs": 0},
    "VPORT": dict(_VIEWLIKE, height=10.0, aspect=10.0, center=(0.0, 0.0), lower_left=(0.0, 0.0),
                  upper_right=(1.0, 1.0), ucsfollow=0, circle_zoom=1000, fast_zoom=1, ucsicon_1=1, ucsicon_2=1,
                  grid_on=0, grid_spacing=(0.5, 0.5), snap_on=0, snap_style=0, snap_isopair=0, snap_rotation=0.0,
                  snap_base=(0.0, 0.0), snap_spacing=(0.5, 0.5), unknown=0, ucs_per_viewport=1, ucs_ortho_type=0,
                  grid_flags=3, grid_major=5),
    "APPID": {"unknown": 0},
    "VX": {"flag1": 1, "viewport": 0, "prev_vx": 0},
    "DIMSTYLE": {"dimtol": 0, "dimlim": 0, "dimtih": 1, "dimtoh": 1, "dimse1": 0, "dimse2": 0, "dimalt": 0,
                 "dimtofl": 0, "dimsah": 0, "dimtix": 0, "dimsoxd": 0, "dimaltd": 2, "dimzin": 0, "dimazin": 0,
                 "dimsd1": 0, "dimsd2": 0, "dimtolj": 1, "dimjust": 0, "dimfit": 3, "dimupt": 0, "dimtzin": 0,
                 "dimaltz": 0, "dimalttz": 0, "dimtad": 0, "dimunit": 2, "dimaunit": 0, "dimdec": 4, "dimtdec": 4,
                 "dimaltu": 2, "dimalttd": 2, "dimscale": 1.0, "dimasz": 0.18, "dimexo": 0.0625, "dimdli": 0.38,
                 "dimexe": 0.18, "dimrnd": 0.0, "dimdle": 0.0, "dimtp": 0.0, "dimtm": 0.0, "dimtxt": 0.18,
                 "dimcen": 0.09, "dimtsz": 0.0, "dimaltf": 25.4, "dimlfac": 1.0, "dimtvp": 0.0, "dimtfac": 1.0,
                 "dimgap": 0.09, "dimaltrnd": 0.0, "dimpost": "", "dimapost": "", "dimblk": "", "dimblk1": "",
                 "dimblk2": "", "dimfxl": 1.0, "dimjogang": 0.7853981633974483, "dimtfill": 0, "dimarcsym": 0,
                 "dimadec": 0, "dimfrac": 0, "dimlunit": 2, "dimdsep": 46, "dimtmove": 0, "dimfxlon": 0,
                 "dimtxtdirection": 0, "dimaltmzf": 100.0, "dimaltmzs": "", "dimmzf": 100.0, "dimmzs": "",
                 "dimlwd": -2, "dimlwe": -2, "flag1": 0, "dimtxsty": 0, "dimldrblk": 0, "dimblk_h": 0, "dimblk1_h": 0,
                 "dimblk2_h": 0, "dimltype": 0, "dimltex1": 0, "dimltex2": 0},
}
_COLORS = {"LAYER": (("color", 7),), "VIEW": (("ambient_color", None),), "VPORT": (("ambient_color", None),),
           "DIMSTYLE": (("dimclrd", 0), ("dimclre", 0), ("dimclrt", 0), ("dimtfillclr", 0))}
_CONTROL_EXTRA = {"BLOCK_CONTROL": ("model_space", "paper_space"), "LTYPE_CONTROL": ("bylayer", "byblock"),
                  "DIMSTYLE_CONTROL": ()}


def new_record(type_name, ver, **fields):
    if type_name.endswith("_CONTROL"):
        rec = {"entries": []}
        for k in _CONTROL_EXTRA.get(type_name, ()):
            rec[k] = 0
        if type_name == "DIMSTYLE_CONTROL":
            rec["hard"] = []
    else:
        rec = dict(_ENTRY)
        for k, v in _DEFAULTS[type_name].items():
            rec[k] = list(v) if isinstance(v, list) else v
        for k, aci in _COLORS.get(type_name, ()):
            if type_name == "DIMSTYLE" and ver < 2004:
                rec[k] = aci
            else:
                rec[k] = color(ver, aci) if aci is not None else color(ver, 0, rgb=0x333333)
    rec.update(fields)
    return rec
