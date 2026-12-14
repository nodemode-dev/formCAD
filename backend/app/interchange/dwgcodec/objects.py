import struct

from app.interchange.dwgcodec.bits import TEXT_CODEC
from app.interchange.dwgcodec.dual import codes


def _mh(c, rec, name):
    if c.reading:
        rec[name] = c.read_handle(c.m)
    else:
        c.write_handle(rec[name], 0, stream=c.m)
    return rec[name]


def _count(c, r, name, kind, listname):
    if not c.reading:
        if listname in r or name not in r:
            r[name] = len(r.get(listname, ()))
    return getattr(c, kind)(r, name)


def _hlist(c, r, count_key, list_key, field="h", code=None):
    for i in range(r[count_key]):
        c.H(c.item(r, list_key, i), field, code)


def _tc(c, rec, name):
    v = max(c.ver, 2004)
    return c._rw(rec, name, lambda: c.m.cmc(v), lambda x: c.m.cmc(x, v))


@codes("DICTIONARY")
def dictionary(c, r, wdflt=False):
    n = _count(c,r, "n", "BL", "entries")
    if c.ver == 14 and not wdflt:
        r.setdefault("r14_unknown", 0)
        c.RC(r, "r14_unknown")
    if c.ver >= 2000 or wdflt:
        r.setdefault("cloning", 1)
        r.setdefault("hard_owner", 0)
        c.BS(r, "cloning")
        c.RC(r, "hard_owner")
    for i in range(n):
        c.T(c.item(r, "entries", i), "name")
    for i in range(n):
        c.H(c.item(r, "entries", i), "h", 2)


@codes("ACDBDICTIONARYWDFLT", "DICTIONARYWDFLT")
def dictionary_wdflt(c, r):
    dictionary(c, r, True)
    c.H(r, "default")


@codes("GROUP")
def group(c, r):
    c.T(r, "name")
    c.BS(r, "unnamed")
    c.BS(r, "selectable")
    _count(c,r, "n", "BL", "entities")
    _hlist(c, r, "n", "entities")


@codes("MLINESTYLE")
def mlinestyle(c, r):
    c.T(r, "name")
    c.T(r, "desc")
    c.BS(r, "flags")
    c.CMC(r, "fill_color")
    c.BD(r, "start_angle")
    c.BD(r, "end_angle")
    n = _count(c,r, "n", "RC", "lines")
    for i in range(n):
        e = c.item(r, "lines", i)
        c.BD(e, "offset")
        c.CMC(e, "color")
        if c.ver >= 2018:
            c.H(e, "ltype")
        else:
            c.BS(e, "ltindex")


@codes("DICTIONARYVAR")
def dictionaryvar(c, r):
    c.RC(r, "intval")
    c.T(r, "value")


@codes("IMAGEDEF")
def imagedef(c, r):
    c.BL(r, "class_version")
    c.P2RD(r, "size")
    c.T(r, "path")
    c.B(r, "loaded")
    c.RC(r, "res_units")
    c.P2RD(r, "pixel_size")


@codes("IMAGEDEF_REACTOR")
def imagedef_reactor(c, r):
    c.BL(r, "class_version")


@codes("RASTERVARIABLES")
def rastervariables(c, r):
    c.BL(r, "class_version")
    c.BS(r, "display_frame")
    c.BS(r, "display_quality")
    c.BS(r, "units")


@codes("WIPEOUTVARIABLES")
def wipeoutvariables(c, r):
    c.BS(r, "display_frame")


@codes("DBCOLOR")
def dbcolor(c, r):
    c.CMC(r, "color")


@codes("PDFDEFINITION", "DWFDEFINITION", "DGNDEFINITION")
def underlay_definition(c, r):
    c.T(r, "filename")
    c.T(r, "name")


@codes("PLACEHOLDER", "ACDBPLACEHOLDER")
def placeholder(c, r):
    return None


@codes("SCALE")
def scale(c, r):
    c.BS(r, "unknown")
    c.T(r, "name")
    c.BD(r, "paper_units")
    c.BD(r, "drawing_units")
    c.B(r, "unit_scale")


@codes("IDBUFFER")
def idbuffer(c, r):
    c.RC(r, "unknown")
    _count(c,r, "n", "BL", "ids")
    _hlist(c, r, "n", "ids")


@codes("LAYER_INDEX")
def layer_index(c, r):
    c.BL(r, "timestamp1")
    c.BL(r, "timestamp2")
    n = _count(c,r, "n", "BL", "entries")
    for i in range(n):
        e = c.item(r, "entries", i)
        c.BL(e, "index")
        c.T(e, "name")
    _hlist(c, r, "n", "entries")


@codes("SPATIAL_INDEX")
def spatial_index(c, r):
    c.BL(r, "timestamp1")
    c.BL(r, "timestamp2")
    c.REST(r, "data")


@codes("SORTENTSTABLE")
def sortentstable(c, r):
    n = _count(c,r, "n", "BL", "entries")
    for i in range(n):
        _mh(c, c.item(r, "entries", i), "sort")
    c.H(r, "block", 4)
    _hlist(c, r, "n", "entries", "ent", 4)


@codes("SPATIAL_FILTER")
def spatial_filter(c, r):
    n = _count(c,r, "n", "BS", "points")
    for i in range(n):
        c.P2RD(c.item(r, "points", i), "p")
    c.P3BD(r, "extrusion")
    c.P3BD(r, "origin")
    c.BS(r, "display_boundary")
    c.BS(r, "front_clip")
    if r["front_clip"]:
        c.BD(r, "front_dist")
    c.BS(r, "back_clip")
    if r["back_clip"]:
        c.BD(r, "back_dist")
    for i in range(12):
        c.BD(c.item(r, "inverse_block", i), "v")
    for i in range(12):
        c.BD(c.item(r, "clip_bound", i), "v")


@codes("FIELD")
def field(c, r):
    c.T(r, "evaluator")
    c.T(r, "code")
    _count(c,r, "nchildren", "BL", "children")
    _hlist(c, r, "nchildren", "children")
    _count(c,r, "nobjects", "BL", "objects")
    _hlist(c, r, "nobjects", "objects")
    if c.ver < 2007:
        c.T(r, "format")
    c.BL(r, "evaluation_option")
    c.BL(r, "filing_option")
    c.BL(r, "state")
    c.BL(r, "evaluation_status")
    c.BL(r, "error_code")
    c.T(r, "error_message")
    value(c, c.item(r, "value", 0))
    c.T(r, "value_string")
    c.BL(r, "value_string_length")
    n = _count(c,r, "nchild_values", "BL", "child_values")
    for i in range(n):
        e = c.item(r, "child_values", i)
        c.T(e, "key")
        value(c, c.item(e, "value", 0))


@codes("FIELDLIST")
def fieldlist(c, r):
    _count(c,r, "n", "BL", "fields")
    c.B(r, "unknown")
    _hlist(c, r, "n", "fields")


XR_STR = "str"
XR_KINDS = (
    ((0, 9), XR_STR), ((10, 39), "p3"), ((40, 59), "rd"), ((60, 79), "rs"), ((90, 99), "rl"), ((100, 109), XR_STR),
    ((110, 119), "p3"), ((120, 149), "rd"), ((160, 169), "rll"), ((170, 179), "rs"), ((210, 239), "p3"),
    ((270, 279), "rs"), ((280, 299), "rc"), ((300, 309), XR_STR), ((310, 319), "bin"), ((320, 369), "hdl"),
    ((370, 389), "rs"), ((390, 399), "hdl"), ((400, 409), "rs"), ((410, 419), XR_STR), ((420, 429), "rl"),
    ((430, 439), XR_STR), ((440, 459), "rl"), ((460, 469), "rd"), ((470, 479), XR_STR), ((480, 481), "hdl"),
    ((999, 1003), XR_STR), ((1004, 1004), "bin"), ((1005, 1009), XR_STR), ((1010, 1013), "p3"),
    ((1014, 1059), "rd"), ((1060, 1070), "rs"), ((1071, 1071), "rl"),
)
XR_FIXED = {"p3": ("<3d", 24), "rd": ("<d", 8), "rs": ("<h", 2), "rl": ("<i", 4), "rll": ("<q", 8), "rc": ("<B", 1), "hdl": ("<Q", 8)}


def xr_kind(code):
    for (a, b), k in XR_KINDS:
        if a <= code <= b:
            return k
    raise ValueError("xrecord group code %d" % code)


def xr_decode(data, ver):
    out = []
    p = 0
    while p < len(data):
        code = struct.unpack_from("<h", data, p)[0]
        p += 2
        k = xr_kind(code)
        it = {"code": code}
        if k == XR_STR:
            n = struct.unpack_from("<H", data, p)[0]
            p += 2
            if ver >= 2007:
                it["value"] = data[p:p + 2 * n].decode("utf-16-le", "surrogatepass")
                p += 2 * n
            else:
                it["cp"] = data[p]
                it["value"] = data[p + 1:p + 1 + n].decode(TEXT_CODEC, "surrogateescape")
                p += 1 + n
        elif k == "bin":
            n = data[p]
            it["value"] = bytes(data[p + 1:p + 1 + n])
            p += 1 + n
        else:
            fmt, size = XR_FIXED[k]
            v = struct.unpack_from(fmt, data, p)
            it["value"] = v if k == "p3" else v[0]
            p += size
        out.append(it)
    if p != len(data):
        raise ValueError("xrecord data overrun")
    return out


def xr_encode(items, ver):
    out = bytearray()
    for it in items:
        code = it["code"]
        k = xr_kind(code)
        out += struct.pack("<h", code)
        v = it["value"]
        if k == XR_STR:
            if ver >= 2007:
                raw = v.encode("utf-16-le", "surrogatepass")
                out += struct.pack("<H", len(raw) // 2) + raw
            else:
                raw = v.encode(TEXT_CODEC, "surrogateescape")
                out += struct.pack("<HB", len(raw), it.get("cp", 30)) + raw
        elif k == "bin":
            out += bytes((len(v),)) + bytes(v)
        elif k == "p3":
            out += struct.pack("<3d", *v)
        else:
            out += struct.pack(XR_FIXED[k][0], v)
    return bytes(out)


@codes("XRECORD")
def xrecord(c, r):
    if not c.reading and "items" in r:
        r["data"] = xr_encode(r["items"], c.ver)
    if not c.reading:
        r["nbytes"] = len(r.get("data", b""))
    c.BL(r, "nbytes")
    c.RAW(r, "data", r["nbytes"])
    if c.reading:
        try:
            r["items"] = xr_decode(r["data"], c.ver)
        except (ValueError, struct.error, UnicodeDecodeError):
            r.pop("items", None)
    if c.ver >= 2000:
        r.setdefault("cloning", 1)
        c.BS(r, "cloning")
    if c.reading:
        r["objids"] = []
        while c.hs.end - c.hs.pos >= 8:
            r["objids"].append(c.read_handle())
    else:
        for h in r.get("objids", ()):
            c.write_handle(h)


def plotsettings_body(c, r):
    c.T(r, "page_setup")
    c.T(r, "printer")
    c.BS(r, "plot_flags")
    c.BD(r, "margin_left")
    c.BD(r, "margin_bottom")
    c.BD(r, "margin_right")
    c.BD(r, "margin_top")
    c.BD(r, "paper_width")
    c.BD(r, "paper_height")
    c.T(r, "paper_size")
    c.P2BD(r, "plot_origin")
    c.BS(r, "paper_units")
    c.BS(r, "plot_rotation")
    c.BS(r, "plot_type")
    c.P2BD(r, "window_min")
    c.P2BD(r, "window_max")
    if c.ver <= 2000:
        c.T(r, "plot_view_name")
    c.BD(r, "real_world_units")
    c.BD(r, "drawing_units")
    c.T(r, "style_sheet")
    c.BS(r, "scale_type")
    c.BD(r, "scale_factor")
    c.P2BD(r, "paper_image_origin")
    if c.ver >= 2004:
        c.BS(r, "shade_plot_mode")
        c.BS(r, "shade_plot_res")
        c.BS(r, "shade_plot_dpi")


def plotsettings_handles(c, r):
    if c.ver >= 2004:
        c.H(r, "plot_view")
    if c.ver >= 2007:
        c.H(r, "visual_style", 4)


@codes("PLOTSETTINGS")
def plotsettings(c, r):
    plotsettings_body(c, r)
    plotsettings_handles(c, r)


@codes("LAYOUT")
def layout(c, r):
    plotsettings_body(c, r)
    c.T(r, "name")
    c.BL(r, "tab_order")
    c.BS(r, "flags")
    c.P3BD(r, "ucs_origin")
    c.P2RD(r, "limmin")
    c.P2RD(r, "limmax")
    c.P3BD(r, "insbase")
    c.P3BD(r, "ucs_x")
    c.P3BD(r, "ucs_y")
    c.BD(r, "elevation")
    c.BS(r, "ortho_type")
    c.P3BD(r, "extmin")
    c.P3BD(r, "extmax")
    if c.ver >= 2004:
        _count(c,r, "nviewports", "BL", "viewports")
    plotsettings_handles(c, r)
    c.H(r, "block", 4)
    c.H(r, "active_viewport", 4)
    c.H(r, "base_ucs")
    c.H(r, "named_ucs")
    if c.ver >= 2004:
        _hlist(c, r, "nviewports", "viewports", "h", 4)


@codes("MLEADERSTYLE")
def mleaderstyle(c, r):
    if c.ver >= 2010:
        c.BS(r, "version")
    new = c.ver >= 2010 or r.setdefault("new_format", True)
    c.BS(r, "content_type")
    c.BS(r, "multileader_order")
    c.BS(r, "leader_order")
    c.BL(r, "max_points")
    c.BD(r, "first_angle")
    c.BD(r, "second_angle")
    c.BS(r, "leader_type")
    c.CMC(r, "leader_color")
    c.H(r, "leader_ltype")
    c.BL(r, "leader_lweight")
    c.B(r, "landing_enabled")
    c.BD(r, "landing_gap")
    c.B(r, "dogleg_enabled")
    c.BD(r, "landing_distance")
    c.T(r, "description")
    c.H(r, "arrow_block")
    c.BD(r, "arrow_size")
    c.T(r, "text_default")
    c.H(r, "text_style")
    c.BS(r, "left_attachment")
    c.BS(r, "right_attachment")
    if new:
        c.BS(r, "text_angle_type")
    c.BS(r, "text_alignment")
    c.CMC(r, "text_color")
    c.BD(r, "text_height")
    c.B(r, "text_frame")
    if new:
        c.B(r, "text_align_left")
    c.BD(r, "align_space")
    c.H(r, "block")
    c.CMC(r, "block_color")
    c.P3BD(r, "block_scale")
    c.B(r, "block_scale_enabled")
    c.BD(r, "block_rotation")
    c.B(r, "block_rotation_enabled")
    c.BS(r, "block_connection")
    c.BD(r, "scale")
    c.B(r, "changed")
    c.B(r, "annotative")
    c.BD(r, "break_size")
    if c.ver >= 2010:
        c.BS(r, "attachment_direction")
        c.BS(r, "top_attachment")
        c.BS(r, "bottom_attachment")
    if c.ver >= 2013:
        c.B(r, "text_extended")


def content_format(c, r):
    c.BL(r, "override_flags")
    c.BL(r, "property_flags")
    c.BL(r, "value_data_type")
    c.BL(r, "value_unit_type")
    c.T(r, "value_format")
    c.BD(r, "rotation")
    c.BD(r, "block_scale")
    c.BL(r, "alignment")
    _tc(c, r, "content_color")
    c.H(r, "text_style")
    c.BD(r, "text_height")


MARGINS = ("margin_vertical", "margin_horizontal", "margin_bottom", "margin_right", "margin_hspacing", "margin_vspacing")


def cell_style(c, r):
    c.BL(r, "style_type")
    c.BS(r, "data_flags")
    if not r["data_flags"]:
        return
    c.BL(r, "override_flags")
    c.BL(r, "merge_flags")
    _tc(c, r, "background")
    c.BL(r, "content_layout")
    content_format(c, c.item(r, "content", 0))
    c.BS(r, "margin_flags")
    if r["margin_flags"] & 1:
        for k in MARGINS:
            c.BD(r, k)
    n = _count(c,r, "nborders", "BL", "borders")
    for i in range(n):
        e = c.item(r, "borders", i)
        c.BL(e, "edge")
        if e["edge"]:
            c.BL(e, "override_flags")
            c.BL(e, "border_type")
            _tc(c, e, "color")
            c.BL(e, "lineweight")
            c.H(e, "ltype")
            c.BL(e, "invisible")
            c.BD(e, "double_spacing")


def named_cell_style(c, r):
    cell_style(c, r)
    c.BL(r, "id")
    c.BL(r, "class")
    c.T(r, "name")


@codes("CELLSTYLEMAP")
def cellstylemap(c, r):
    n = _count(c,r, "n", "BL", "styles")
    for i in range(n):
        named_cell_style(c, c.item(r, "styles", i))


@codes("TABLESTYLE")
def tablestyle(c, r):
    if c.ver >= 2010:
        c.RC(r, "unknown_rc")
        c.T(r, "description")
        c.BL(r, "unknown1")
        c.BL(r, "unknown2")
        c.H(r, "unknown_h", 3)
        named_cell_style(c, c.item(r, "table_style", 0))
        n = _count(c,r, "n", "BL", "styles")
        for i in range(n):
            e = c.item(r, "styles", i)
            c.BL(e, "id0")
            named_cell_style(c, e)
        return
    c.T(r, "description")
    c.BS(r, "flow")
    c.BS(r, "flags")
    c.BD(r, "hmargin")
    c.BD(r, "vmargin")
    c.B(r, "suppress_title")
    c.B(r, "suppress_header")
    for i in range(3):
        e = c.item(r, "rows", i)
        c.H(e, "text_style")
        c.BD(e, "text_height")
        c.BS(e, "alignment")
        _tc(c, e, "text_color")
        _tc(c, e, "fill_color")
        c.B(e, "bg_enabled")
        for k in range(6):
            b = c.item(e, "borders", k)
            c.BS(b, "lineweight")
            c.B(b, "visible")
            _tc(c, b, "color")
        if c.ver >= 2007:
            c.BL(e, "data_type")
            c.BL(e, "unit_type")
            c.T(e, "format")


def content_geometry(c, r):
    c.P3BD(r, "top_left")
    c.P3BD(r, "center")
    c.BD(r, "content_width")
    c.BD(r, "content_height")
    c.BD(r, "width")
    c.BD(r, "height")
    c.BL(r, "flags")


@codes("TABLEGEOMETRY")
def tablegeometry(c, r):
    c.BL(r, "nrows")
    c.BL(r, "ncols")
    n = _count(c,r, "ncells", "BL", "cells")
    for i in range(n):
        e = c.item(r, "cells", i)
        c.BL(e, "flags")
        c.BD(e, "width")
        c.BD(e, "height")
        c.H(e, "unknown", 4)
        k = _count(c,e, "n", "BL", "contents")
        for j in range(k):
            content_geometry(c, c.item(e, "contents", j))


def value(c, r):
    if c.ver >= 2007:
        c.BL(r, "flags")
    c.BL(r, "data_type")
    if not (c.ver >= 2007 and r["flags"] & 1):
        t = r["data_type"]
        if t in (0, 1):
            c.BL(r, "value")
        elif t == 2:
            c.BD(r, "value")
        elif t == 4 and c.ver < 2007:
            c.T(r, "value")
        elif t in (4, 8, 16, 32, 128, 512):
            if not c.reading:
                r["size"] = len(r["value"])
            c.BL(r, "size")
            c.RAW(r, "value", r["size"])
        elif t == 64:
            c.H(r, "value", 4)
        else:
            raise ValueError("table value type %d" % t)
    if c.ver >= 2007:
        c.BL(r, "unit_type")
        c.T(r, "format")
        c.T(r, "text")


def custom_data(c, r):
    c.BL(r, "custom")
    n = _count(c,r, "ncustom", "BL", "custom_items")
    for i in range(n):
        e = c.item(r, "custom_items", i)
        c.T(e, "name")
        value(c, c.item(e, "value", 0))


def _cell(c, e):
    c.BL(e, "state")
    c.T(e, "tooltip")
    custom_data(c, e)
    c.BL(e, "has_link")
    if e["has_link"]:
        c.H(e, "link")
        c.BL(e, "link_rows")
        c.BL(e, "link_cols")
        c.BL(e, "link_unknown")
    n = _count(c,e, "ncontents", "BL", "contents")
    for j in range(n):
        t = c.item(e, "contents", j)
        c.BL(t, "type")
        if t["type"] == 1:
            value(c, c.item(t, "value", 0))
        elif t["type"] in (2, 4):
            c.H(t, "ref")
        k = _count(c,t, "nattrs", "BL", "attrs")
        for a in range(k):
            at = c.item(t, "attrs", a)
            c.H(at, "attdef", 4)
            c.T(at, "value")
            c.BL(at, "index")
        c.BS(t, "has_format")
        if t["has_format"]:
            content_format(c, c.item(t, "format", 0))
    cell_style(c, c.item(e, "style", 0))
    c.BL(e, "style_id")
    c.BL(e, "geom_flag")
    if e["geom_flag"]:
        c.BL(e, "geom_unknown")
        c.BD(e, "geom_w")
        c.BD(e, "geom_h")
        c.BL(e, "geom_data_flags")
        c.H(e, "geom_h_unknown", 4)
        if e["geom_data_flags"]:
            content_geometry(c, c.item(e, "geometry", 0))


def table_content_body(c, r):
    c.T(r, "name")
    c.T(r, "description")
    n = _count(c,r, "ncols", "BL", "cols")
    for i in range(n):
        e = c.item(r, "cols", i)
        c.T(e, "name")
        custom_data(c, e)
        cell_style(c, c.item(e, "style", 0))
        c.BL(e, "style_id")
        c.BD(e, "width")
    n = _count(c,r, "nrows", "BL", "rows")
    for i in range(n):
        row = c.item(r, "rows", i)
        k = _count(c,row, "ncells", "BL", "cells")
        for j in range(k):
            _cell(c, c.item(row, "cells", j))
        custom_data(c, row)
        cell_style(c, c.item(row, "style", 0))
        c.BL(row, "style_id")
        c.BD(row, "height")
    _count(c,r, "nfields", "BL", "fields")
    _hlist(c, r, "nfields", "fields", "h", 3)
    cell_style(c, c.item(r, "table_style_override", 0))
    n = _count(c,r, "nmerged", "BL", "merged")
    for i in range(n):
        e = c.item(r, "merged", i)
        c.BL(e, "top")
        c.BL(e, "left")
        c.BL(e, "bottom")
        c.BL(e, "right")


@codes("TABLECONTENT")
def tablecontent(c, r):
    table_content_body(c, r)
    c.H(r, "tablestyle")


def _mcolor(c, r):
    c.RC(r, "method")
    c.BD(r, "factor")
    if r["method"] == 1:
        c.BL(r, "rgb")


def _mmap(c, r):
    c.BD(r, "blend")
    c.RC(r, "projection")
    c.RC(r, "tiling")
    c.RC(r, "autotransform")
    for i in range(16):
        c.BD(c.item(r, "matrix", i), "v")
    c.RC(r, "source")
    if r["source"] == 1:
        c.T(r, "filename")


@codes("MATERIAL")
def material(c, r):
    c.T(r, "name")
    c.T(r, "description")
    _mcolor(c, c.item(r, "ambient", 0))
    _mcolor(c, c.item(r, "diffuse", 0))
    _mmap(c, c.item(r, "diffuse_map", 0))
    _mcolor(c, c.item(r, "specular", 0))
    _mmap(c, c.item(r, "specular_map", 0))
    c.BD(r, "gloss")
    _mmap(c, c.item(r, "reflection_map", 0))
    c.BD(r, "opacity")
    _mmap(c, c.item(r, "opacity_map", 0))
    _mmap(c, c.item(r, "bump_map", 0))
    c.BD(r, "refraction_index")
    _mmap(c, c.item(r, "refraction_map", 0))
    if c.ver >= 2007:
        c.BD(r, "color_bleed_scale")
        c.BD(r, "indirect_bump_scale")
        c.BD(r, "reflectance_scale")
        c.BL(r, "mode")
        c.BL(r, "channel_flags")
        c.BS(r, "illumination_model")


VS_OLD = (
    ("BS", "face_lighting_model"), ("BS", "face_lighting_quality"), ("BS", "face_color_mode"),
    ("BD", "face_opacity"), ("BD", "face_specular"), ("CMC", "face_mono_color"), ("BL", "face_modifiers"),
    ("BS", "edge_model"), ("BL", "edge_style"), ("CMC", "edge_intersection_color"), ("CMC", "edge_obscured_color"),
    ("BS", "edge_obscured_ltype"), ("BD", "edge_crease_angle"), ("BL", "edge_modifiers"), ("CMC", "edge_color"),
    ("BD", "edge_opacity"), ("BS", "edge_width"), ("BS", "edge_overhang"), ("BS", "edge_jitter"),
    ("CMC", "edge_silhouette_color"), ("BS", "edge_silhouette_width"), ("RC", "edge_halo_gap"), ("BS", "edge_isolines"),
    ("B", "edge_hide_precision"), ("BS", "display_settings"), ("BS", "edge_intersection_ltype"),
    ("BL", "display_brightness"), ("BL", "brightness"), ("BS", "shadow_type"),
)
VS_2010 = "BS BS BS BL BD BD CMC BS BL CMC CMC BS BS BD BL CMC BD BS BS BS CMC BS BS BS B BL BD BS"
VS_2013 = (
    "BL BL BL BL BD BD CMC BL BL CMC CMC BL BL BD BL CMC BD BL BL BL CMC BL BL BL B BL BD BL B B B B B B B B B BL BD BD BL "
    "CMC BL BL CMC B BL BL BL B BL CMC BD BL T B BD BD"
)


@codes("VISUALSTYLE")
def visualstyle(c, r):
    c.T(r, "description")
    c.BS(r, "style_type")
    if c.ver < 2010:
        for kind, name in VS_OLD:
            getattr(c, kind)(r, name)
        if c.ver >= 2007:
            c.B(r, "unknown_a")
            c.B(r, "unknown_b")
        c.B(r, "internal")
        return
    c.BS(r, "ext_version")
    c.B(r, "internal")
    for i, kind in enumerate((VS_2010 if c.ver < 2013 else VS_2013).split()):
        e = c.item(r, "props", i)
        getattr(c, kind)(e, "value")
        c.BS(e, "flag")


@codes("ACAD_EVALUATION_GRAPH")
def eval_graph(c, r):
    c.BL(r, "last_node")
    c.BL(r, "last_edge")
    n = _count(c, r, "nnodes", "BL", "nodes")
    for i in range(n):
        e = c.item(r, "nodes", i)
        c.BL(e, "index")
        c.BL(e, "flags")
        c.BL(e, "next")
        c.H(e, "expr", 3)
        for k in range(4):
            c.BL(c.item(e, "edges", k), "v")
    n = _count(c, r, "nedges", "BL", "edges")
    for i in range(n):
        e = c.item(r, "edges", i)
        for k in ("id", "flags", "count", "from", "to"):
            c.BL(e, k)
        for k in range(5):
            c.BL(c.item(e, "links", k), "v")


def ev_value(c, r):
    c.BS(r, "value_type")
    t = r["value_type"]
    if t == 0 or t == -9999:
        return
    if 1 <= t <= 9 or 300 <= t <= 309:
        c.T(r, "value")
    elif 10 <= t <= 39:
        c.P3BD(r, "value")
    elif 40 <= t <= 59 or 140 <= t <= 149:
        c.BD(r, "value")
    elif 60 <= t <= 79 or 170 <= t <= 179:
        c.BS(r, "value")
    elif 90 <= t <= 99:
        c.BL(r, "value")
    elif 290 <= t <= 299:
        c.B(r, "value")
    elif 330 <= t <= 369:
        c.H(r, "value")
    else:
        raise ValueError("eval value type %d" % t)


def eval_expr(c, r):
    c.BL(r, "parent")
    c.BL(r, "major")
    c.BL(r, "minor")
    ev_value(c, r)
    c.BL(r, "node_id")


@codes("BLOCKGRIPLOCATIONCOMPONENT")
def grip_location(c, r):
    eval_expr(c, r)
    c.BL(r, "grip_type")
    c.T(r, "grip_expr")


def block_element(c, r):
    eval_expr(c, r)
    c.T(r, "name")
    c.BL(r, "el_major")
    c.BL(r, "el_minor")
    c.BL(r, "eval_flag")


def block_grip(c, r):
    block_element(c, r)
    c.BL(r, "bbox_x")
    c.BL(r, "bbox_y")
    c.P3BD(r, "location")
    c.B(r, "insert_cycling")
    c.BL(r, "insert_weight")


@codes("BLOCKLINEARGRIP")
def linear_grip(c, r):
    block_grip(c, r)
    c.P3BD(r, "orientation")


@codes("BLOCKVISIBILITYGRIP")
def visibility_grip(c, r):
    block_grip(c, r)


def block_parameter(c, r):
    block_element(c, r)
    c.B(r, "show_properties")
    c.B(r, "chain_actions")


def prop_info(c, r):
    n = _count(c, r, "n", "BL", "conns")
    for i in range(n):
        e = c.item(r, "conns", i)
        c.BL(e, "code")
        c.T(e, "name")


def block_2pt_parameter(c, r):
    block_parameter(c, r)
    c.P3BD(r, "def_point1")
    c.P3BD(r, "def_point2")
    for i in range(4):
        prop_info(c, c.item(r, "prop_infos", i))
    for i in range(4):
        c.BL(c.item(r, "prop_ids", i), "v")
    c.BS(r, "parameter_base_location")


@codes("BLOCKLINEARPARAMETER")
def linear_parameter(c, r):
    block_2pt_parameter(c, r)
    c.T(r, "label")
    c.T(r, "description")
    c.BD(r, "offset")
    c.BL(r, "value_flags")
    c.BD(r, "minimum")
    c.BD(r, "maximum")
    c.BD(r, "increment")
    n = _count(c, r, "nvalues", "BS", "values")
    for i in range(n):
        c.BD(c.item(r, "values", i), "v")


def block_1pt_parameter(c, r):
    block_parameter(c, r)
    c.P3BD(r, "def_point")
    for i in range(2):
        prop_info(c, c.item(r, "prop_infos", i))
    c.BL(r, "prop_id")


@codes("BLOCKVISIBILITYPARAMETER")
def visibility_parameter(c, r):
    block_1pt_parameter(c, r)
    c.B(r, "is_initialized")
    c.T(r, "label")
    c.T(r, "description")
    c.B(r, "unknown_b")
    _count(c, r, "nents", "BL", "ents")
    _hlist(c, r, "nents", "ents", "h", 4)
    n = _count(c, r, "nstates", "BL", "states")
    for i in range(n):
        s = c.item(r, "states", i)
        c.T(s, "name")
        _count(c, s, "n1", "BL", "ents")
        _hlist(c, s, "n1", "ents", "h", 4)
        _count(c, s, "n2", "BL", "params")
        _hlist(c, s, "n2", "params", "h", 4)


def block_action(c, r):
    block_element(c, r)
    c.P3BD(r, "display_location")
    _count(c, r, "nents", "BL", "ents")
    _hlist(c, r, "nents", "ents", "h", 4)
    n = _count(c, r, "ndeps", "BL", "deps")
    for i in range(n):
        c.BL(c.item(r, "deps", i), "v")


def _conn(c, r, name):
    e = c.item(r, name, 0)
    c.BL(e, "code")
    c.T(e, "name")


def block_action_basept(c, r):
    block_action(c, r)
    c.P3BD(r, "base_point")
    _conn(c, r, "conn_x")
    _conn(c, r, "conn_y")
    c.B(r, "dependent")
    c.P3BD(r, "base_offset")


@codes("BLOCKSCALEACTION")
def scale_action(c, r):
    block_action_basept(c, r)
    _conn(c, r, "conn_scale")
    _conn(c, r, "conn_xscale")
    _conn(c, r, "conn_yscale")
    c.RC(r, "scale_type")


@codes("ACDB_DYNAMICBLOCKPURGEPREVENTER_VERSION", "ACDB_BLOCKREPRESENTATION_DATA")
def block_version_ref(c, r):
    c.BS(r, "version")
    c.H(r, "block", 5)


def _bl_rest(c, r, name, keep_bits=0):
    if c.reading:
        r[name] = []
        while c.m.end - c.m.pos > keep_bits:
            r[name].append(c.m.bl())
    else:
        for v in r[name]:
            c.m.bl(v)


@codes("ACDBPERSSUBENTMANAGER")
def pers_subent_manager(c, r):
    _bl_rest(c, r, "values")


@codes("ACDBASSOCPERSSUBENTMANAGER")
def assoc_pers_subent_manager(c, r):
    _bl_rest(c, r, "values", 1)
    c.B(r, "flag")


OSNAP_INTERSECT = (6, 11)


def osnap_ref(c, r):
    c.T(r, "class_name")
    c.RC(r, "osnap_type")
    _count(c, r, "nobjects", "BL", "objects")
    _hlist(c, r, "nobjects", "objects", "h", 4)
    c.BL(r, "subent_type")
    c.BL(r, "gs_marker")
    _count(c, r, "nxref", "BS", "xrefs")
    _hlist(c, r, "nxref", "xrefs", "h", 4)
    c.BD(r, "geom_param")
    c.P3BD(r, "point")
    if r["osnap_type"] in OSNAP_INTERSECT:
        _count(c, r, "nint", "BL", "int_objects")
        _hlist(c, r, "nint", "int_objects", "h", 4)
        c.BL(r, "int_subent_type")
        c.BL(r, "int_gs_marker")
        _count(c, r, "nint_xref", "BS", "int_xrefs")
        _hlist(c, r, "nint_xref", "int_xrefs", "h", 4)
    c.B(r, "has_last")
    if r["has_last"]:
        osnap_ref(c, c.item(r, "last", 0))


@codes("DIMASSOC")
def dimassoc(c, r):
    c.H(r, "dimension", 4)
    c.BL(r, "assoc_flags")
    c.B(r, "trans_space")
    c.RC(r, "rotated_type")
    k = 0
    for bit in range(4):
        if r["assoc_flags"] & (1 << bit):
            osnap_ref(c, c.item(r, "refs", k))
            k += 1


def object_context(c, r):
    c.BS(r, "version")
    c.B(r, "default_flag")


@codes("ACDB_TEXTOBJECTCONTEXTDATA_CLASS")
def text_context(c, r):
    object_context(c, r)
    c.H(r, "scale")
    c.BS(r, "horizontal_mode")
    c.BD(r, "rotation")
    c.P2RD(r, "insertion")
    c.P2RD(r, "alignment")


@codes("ACSH_HISTORY_CLASS")
def acsh_history(c, r):
    c.BL(r, "major")
    c.BL(r, "minor")
    c.H(r, "owner_graph", 3)
    c.BL(r, "unknown")
    c.B(r, "show_history")
    c.B(r, "record_history")


def sh_history_node(c, r):
    eval_expr(c, r)
    c.BL(r, "sh_major")
    c.BL(r, "sh_minor")
    for i in range(16):
        c.BD(c.item(r, "matrix", i), "v")
    c.CMC(r, "color")
    c.BL(r, "step_id")
    c.H(r, "material", 5)


@codes("ACSH_BOX_CLASS")
def acsh_box(c, r):
    sh_history_node(c, r)
    c.BL(r, "prim_major")
    c.BL(r, "prim_minor")
    c.BD(r, "length")
    c.BD(r, "width")
    c.BD(r, "height")


def _bitblob(c, r, size_key, data_key, kind=0):
    if kind in ACIS_KINDS:
        if c.reading:
            from app.interchange.dwgcodec.ents_other import _acis_data

            start = c.m.pos
            if c.m.b():
                raise ValueError("empty ACIS profile")
            _acis_data(c, {})
            n = c.m.pos - start
            c.m.pos = start
            r[size_key] = n
        c.RAWBITS(r, data_key, r[data_key][0] if not c.reading else r[size_key])
        return
    if not c.reading:
        r[size_key] = r[data_key][0]
    n = c.BL(r, size_key)
    c.RAWBITS(r, data_key, n)


ACIS_KINDS = (15, 16, 37, 38, 39)
SWEEP_BD = ("draft_angle", "draft_start_distance", "draft_end_distance", "twist_angle", "scale_factor", "align_angle")
SWEEP_FLAGS = ("align_start", "bank", "base_point_set", "sweep_transform_computed", "path_transform_computed")


def sh_sweep_base(c, r):
    c.BL(r, "sweep_major")
    c.BL(r, "sweep_minor")
    c.P3BD(r, "sweep_vector")
    for k in SWEEP_BD:
        c.BD(r, k)
    c.B(r, "solid")
    c.BS(r, "sweep_alignment")
    c.BS(r, "unknown_71")
    for k in SWEEP_FLAGS[:3]:
        c.B(r, k)
    c.P3BD(r, "reference_vector")
    for k in SWEEP_FLAGS[3:]:
        c.B(r, k)
    for i in range(16):
        c.BD(c.item(r, "sweep_matrix", i), "v")
    for i in range(16):
        c.BD(c.item(r, "path_matrix", i), "v")
    kind = c.BL(r, "profile_type")
    _bitblob(c, r, "profile_bits", "profile_data", kind)
    kind = c.BL(r, "path_type")
    if kind:
        _bitblob(c, r, "path_bits", "path_data", kind)


@codes("ACSH_EXTRUSION_CLASS")
def acsh_extrusion(c, r):
    sh_history_node(c, r)
    sh_sweep_base(c, r)


def _run(c, r, spec):
    for kind, name in spec:
        getattr(c, kind)(r, name)


def sh_prim(c, r):
    sh_history_node(c, r)
    c.BL(r, "prim_major")
    c.BL(r, "prim_minor")


@codes("ACSH_SWEEP_CLASS")
def acsh_sweep(c, r):
    sh_history_node(c, r)
    sh_sweep_base(c, r)


@codes("ACSH_BOOLEAN_CLASS")
def acsh_boolean(c, r):
    sh_prim(c, r)
    _run(c, r, (("RC", "operation"), ("BL", "operand1"), ("BL", "operand2")))


@codes("ACSH_CYLINDER_CLASS", "ACSH_CONE_CLASS")
def acsh_cylinder(c, r):
    sh_prim(c, r)
    _run(c, r, (("BD", "height"), ("BD", "major_radius"), ("BD", "minor_radius"), ("BD", "x_radius")))


@codes("ACSH_WEDGE_CLASS")
def acsh_wedge(c, r):
    sh_prim(c, r)
    _run(c, r, (("BD", "length"), ("BD", "width"), ("BD", "height")))


@codes("ACSH_SPHERE_CLASS")
def acsh_sphere(c, r):
    sh_prim(c, r)
    c.BD(r, "radius")


@codes("ACSH_SUBENT_MATERIAL_CLASS")
def acsh_subent_material(c, r):
    sh_prim(c, r)
    c.BL(r, "operand")
    c.BL(r, "subent")
    c.H(r, "subent_material", 4)


@codes("ACSH_FILLET_CLASS")
def acsh_fillet(c, r):
    sh_prim(c, r)
    c.BL(r, "method")
    for key, kind in (("edges", "BL"), ("radii", "BD"), ("start_setbacks", "BD"), ("end_setbacks", "BD")):
        n = c.count(r, "n" + key, "BL", key)
        for i in range(n):
            getattr(c, kind)(c.item(r, key, i), "v")


@codes("ACSH_REVOLVE_CLASS")
def acsh_revolve(c, r):
    sh_prim(c, r)
    _run(c, r, (("P3BD", "axis_point"), ("P3BD", "axis_dir"), ("BD", "revolve_angle"), ("BD", "start_angle"), ("BD", "draft_angle"),
                ("BD", "draft_start_distance"), ("BD", "draft_end_distance"), ("BD", "twist_angle"), ("B", "solid"), ("B", "close_to_axis")))
    kind = c.BL(r, "profile_type")
    _bitblob(c, r, "profile_bits", "profile_data", kind)


@codes("ACSH_LOFT_CLASS")
def acsh_loft(c, r):
    sh_history_node(c, r)
    for key in ("sections", "guides"):
        n = c.count(r, "n" + key, "BL", key)
        for i in range(n):
            it = c.item(r, key, i)
            kind = c.BL(it, "type")
            _bitblob(c, it, "bits", "data", kind)
    kind = c.BL(r, "path_type")
    if kind:
        _bitblob(c, r, "path_bits", "path_data", kind)
    _run(c, r, (("BD", "start_draft_angle"), ("BD", "end_draft_angle"), ("BD", "start_draft_magnitude"), ("BD", "end_draft_magnitude"),
                ("B", "arc_length"), ("B", "no_twist"), ("B", "align_direction"), ("B", "simple_surfaces"), ("B", "closed_surfaces"),
                ("B", "solid"), ("B", "ruled"), ("B", "virtual_guide"), ("BS", "normal_type")))


@codes("SKYLIGHT_BACKGROUND")
def skylight_background(c, r):
    c.BS(r, "class_version")
    c.H(r, "sun", 5)


@codes("SUN")
def sun(c, r):
    _run(c, r, (("BL", "class_version"), ("B", "status"), ("CMC", "sun_color"), ("BD", "intensity"), ("B", "shadows"), ("BL", "julian_day"),
                ("BL", "msecs"), ("B", "dst"), ("BL", "shadow_type"), ("BS", "shadow_map_size"), ("RC", "shadow_softness")))


MR_FIELDS = (("BL", "mr_version"), ("BL", "sampling_min"), ("BL", "sampling_max"), ("BS", "filter_type"), ("BD", "filter_width"),
             ("BD", "filter_height"), ("BD", "contrast_r"), ("BD", "contrast_g"), ("BD", "contrast_b"), ("BD", "contrast_a"), ("BS", "shadow_mode"),
             ("B", "shadow_maps"), ("B", "ray_tracing"), ("BL", "trace_reflections"), ("BL", "trace_refractions"), ("BL", "trace_max"), ("B", "gi"),
             ("BL", "gi_samples"), ("B", "gi_radius_on"), ("BD", "gi_radius"), ("BL", "photons_per_light"), ("BL", "photon_reflections"),
             ("BL", "photon_refractions"), ("BL", "photon_max"), ("B", "final_gather"), ("BL", "fg_rays"), ("B", "fg_min_on"), ("B", "fg_max_on"),
             ("B", "fg_pixels"), ("BD", "fg_min"), ("BD", "fg_max"), ("BD", "luminance_scale"), ("BS", "diag_mode"), ("BS", "diag_grid_mode"),
             ("BD", "diag_grid_size"), ("BS", "diag_photon_mode"), ("BS", "diag_bsp_mode"), ("B", "export_mi"), ("T", "mi_file"), ("BL", "tile_size"),
             ("BS", "tile_order"), ("BL", "memory_limit"), ("B", "diag_samples"), ("BD", "energy_multiplier"))


@codes("MENTALRAYRENDERSETTINGS")
def mental_ray_settings(c, r):
    _run(c, r, (("BL", "class_version"), ("T", "name"), ("B", "materials"), ("B", "texture_sampling"), ("B", "backfaces"), ("B", "shadows"),
                ("T", "preview_file"), ("T", "description"), ("BL", "display_index")))
    _run(c, r, MR_FIELDS)


@codes("RENDERGLOBAL")
def render_global(c, r):
    _run(c, r, (("BL", "class_version"), ("BL", "procedure"), ("BL", "destination"), ("B", "save_enabled"), ("T", "save_file"), ("BL", "width"),
                ("BL", "height"), ("B", "presets_first"), ("B", "high_info")))


@codes("RENDERENTRY")
def render_entry(c, r):
    c.BL(r, "class_version")
    _run(c, r, (("T", "image_file"), ("T", "preset"), ("T", "view"), ("BL", "width"), ("BL", "height")))
    for side in ("start", "end"):
        for part in ("year", "month", "day", "hour", "minute", "second", "msec"):
            c.BS(r, "%s_%s" % (side, part))
    _run(c, r, (("BD", "render_time"), ("BL", "memory"), ("BL", "materials"), ("BL", "lights"), ("BL", "triangles"), ("BL", "display_index")))


@codes("DATATABLE")
def datatable(c, r):
    c.BS(r, "flags")
    nc = _count(c, r, "ncols", "BL", "cols")
    if not c.reading and "nrows" not in r:
        r["nrows"] = len(r["cols"][0]["cells"]) if nc else 0
    nr = c.BL(r, "nrows")
    c.T(r, "name")
    for i in range(nc):
        col = c.item(r, "cols", i)
        t = c.BL(col, "type")
        c.T(col, "name")
        for j in range(nr):
            e = c.item(col, "cells", j)
            if t == 1:
                c.BL(e, "value")
            elif t == 2:
                c.BD(e, "value")
            elif t == 6:
                c.H(e, "value", 3)
            else:
                raise ValueError("data table column type %d" % t)


def modeldoc_view_style(c, r):
    c.BS(r, "mdoc_version")
    c.T(r, "description")
    c.B(r, "modified_for_recompute")
    if c.ver >= 2018:
        c.T(r, "display_name")
        c.BL(r, "mdoc_flags")


def _view_line(c, r, prefix):
    c.H(r, prefix + "_ltype", 5)
    c.BL(r, prefix + "_lweight")
    c.CMC(r, prefix + "_color")


def _view_label(c, r):
    c.H(r, "label_style", 5)
    c.CMC(r, "label_color")
    c.BD(r, "label_height")
    c.BL(r, "label_attachment")
    c.BD(r, "label_offset")
    c.BL(r, "label_alignment")
    c.T(r, "label_pattern")


def _view_identifier(c, r):
    c.BS(r, "class_version")
    c.BL(r, "flags")
    c.H(r, "id_style", 5)
    c.CMC(r, "id_color")
    c.BD(r, "id_height")


@codes("ACDBDETAILVIEWSTYLE")
def detail_view_style(c, r):
    modeldoc_view_style(c, r)
    _view_identifier(c, r)
    c.H(r, "arrow_block", 5)
    c.T(r, "id_exclude_chars")
    c.BD(r, "id_offset")
    c.RC(r, "id_placement")
    c.CMC(r, "arrow_color")
    c.BD(r, "arrow_size")
    _view_line(c, r, "boundary")
    _view_label(c, r)
    _view_line(c, r, "connection")
    _view_line(c, r, "border")
    c.RC(r, "model_edge")


@codes("ACDBSECTIONVIEWSTYLE")
def section_view_style(c, r):
    modeldoc_view_style(c, r)
    _view_identifier(c, r)
    c.H(r, "arrow_start_block", 5)
    c.H(r, "arrow_end_block", 5)
    c.CMC(r, "arrow_color")
    c.BD(r, "arrow_size")
    c.T(r, "id_exclude_chars")
    c.BD(r, "id_offset")
    _view_line(c, r, "plane")
    _view_line(c, r, "bend")
    c.BD(r, "bend_length")
    c.BD(r, "end_length")
    _view_label(c, r)
    c.CMC(r, "hatch_color")
    c.CMC(r, "hatch_bg_color")
    c.T(r, "hatch_pattern")
    c.BD(r, "hatch_scale")
    c.BL(r, "hatch_transparency")
    c.B(r, "unknown_290a")
    c.B(r, "unknown_290b")
    c.BL(r, "id_position")
    c.BD(r, "arrow_extension")
    c.BL(r, "arrow_position")
    c.BD(r, "end_overshoot")
    n = _count(c, r, "nhatch_angles", "BL", "hatch_angles")
    for i in range(n):
        c.BD(c.item(r, "hatch_angles", i), "v")


def _owned_list(c, r, count_key, list_key):
    n = _count(c, r, count_key, "BL", list_key)
    for i in range(n):
        it = c.item(r, list_key, i)
        own = c.B(it, "owned")
        c.H(it, "h", 3 if own else 4)


def assoc_dependency(c, r):
    c.BL(r, "dep_version")
    c.BL(r, "status")
    for k in ("read_dep", "write_dep", "attached", "delegating"):
        c.B(r, k)
    c.BL(r, "order")
    c.H(r, "dep_on", 4)
    if c.B(r, "has_path"):
        c.RC(r, "path_version")
        c.H(r, "path_leaf", 4)
        _count(c, r, "npath", "BL", "path")
        _hlist(c, r, "npath", "path", "h", 4)
        c.RC(r, "path_flag")
    c.H(r, "read_dep_h", 4)
    c.H(r, "node", 4)
    c.H(r, "dep_body", 3)
    c.BL(r, "dep_body_id")


@codes("ACDBASSOCDEPENDENCY")
def assoc_dependency_obj(c, r):
    assoc_dependency(c, r)


@codes("ACDBASSOCVALUEDEPENDENCY")
def assoc_value_dependency(c, r):
    assoc_dependency(c, r)
    c.BL(r, "value_version")
    c.T(r, "value_name")
    ev_value(c, r)


SUBENT_EDGE = "AcDbAssocEdgePersSubentId"
SUBENT_PLAIN = ("", "AcDbAssocSingleEdgePersSubentId")


@codes("ACDBASSOCGEOMDEPENDENCY")
def assoc_geom_dependency(c, r):
    assoc_dependency(c, r)
    c.BL(r, "geom_version")
    c.B(r, "enabled")
    cls = c.T(r, "subent_class")
    c.B(r, "compound")
    if cls == SUBENT_EDGE:
        c.B(r, "edge_flag")
        c.BL(r, "vertex1")
        c.BL(r, "vertex2")
        c.B(r, "edge_flag2")
    elif cls not in SUBENT_PLAIN:
        raise ValueError("persistent subentity id %s" % cls)


def assoc_action(c, r):
    c.BL(r, "action_version")
    c.BL(r, "geometry_status")
    c.H(r, "owning_network", 4)
    c.H(r, "action_body", 3)
    c.BL(r, "action_index")
    c.BL(r, "max_dep_index")
    _owned_list(c, r, "ndeps", "deps")


@codes("ACDBASSOCNETWORK")
def assoc_network(c, r):
    assoc_action(c, r)
    c.BL(r, "network_version")
    c.BL(r, "network_action_index")
    _owned_list(c, r, "nactions", "actions")
    c.BL(r, "nowned")


@codes("ACDBASSOCVARIABLE")
def assoc_variable(c, r):
    assoc_action(c, r)
    c.BL(r, "var_version")
    for k in ("var_name", "expression", "evaluator", "description"):
        c.T(r, k)
    ev_value(c, r)
    if c.B(r, "has_cached"):
        ev_value(c, c.item(r, "cached", 0))
    c.B(r, "unknown_b")
    n = _count(c, r, "nvar_deps", "BL", "var_deps")
    for i in range(n):
        it = c.item(r, "var_deps", i)
        c.BL(it, "flags")
        c.H(it, "h", 3)


@codes("ASSOCDIMDEPENDENCYBODY", "BLOCKPARAMDEPENDENCYBODY")
def dependency_body(c, r):
    c.BL(r, "body_version")
    c.BL(r, "dim_version")
    c.T(r, "body_name")
    c.BL(r, "class_version")


def _bl_list(c, r, count_key, list_key):
    n = _count(c, r, count_key, "BL", list_key)
    for i in range(n):
        c.BL(c.item(r, list_key, i), "v")


def cg_geometry(c, r):
    c.H(r, "geom_dep", 4)
    c.BL(r, "rigid_set")


def cg_implicit_point(c, r):
    cg_geometry(c, r)
    c.RC(r, "point_type")
    c.BL(r, "point_index")
    c.BL(r, "curve")


def cg_line(c, r):
    cg_geometry(c, r)
    c.P3BD(r, "point")
    c.P3BD(r, "direction")


def cg_bounded_line(c, r):
    cg_line(c, r)
    c.B(r, "ray")
    c.P3BD(r, "start")
    c.P3BD(r, "end")


def cg_circle(c, r):
    cg_geometry(c, r)
    c.P3BD(r, "center")
    c.P3BD(r, "normal")
    c.P3BD(r, "ref_axis")
    c.BD(r, "radius")
    c.BD(r, "start_angle")
    c.BD(r, "end_angle")


def cg_arc(c, r):
    cg_circle(c, r)
    c.P3BD(r, "start")
    c.P3BD(r, "end")


def cg_rigid_set(c, r):
    cg_geometry(c, r)
    c.B(r, "rigid_flag")
    for i in range(16):
        c.BD(c.item(r, "transform", i), "v")
    _bl_list(c, r, "nmembers", "members")


def cg_constraint(c, r):
    c.BL(r, "owner_constraint")
    c.B(r, "constraint_flag")


def cg_datum_constraint(c, r):
    cg_constraint(c, r)
    c.BL(r, "datum_line")


def cg_explicit(c, r):
    cg_constraint(c, r)
    c.H(r, "value_dep", 5)
    c.H(r, "dim_dep", 5)


def cg_distance(c, r):
    cg_explicit(c, r)
    if c.RC(r, "direction_type") != 1:
        raise ValueError("distance direction type %d" % r["direction_type"])
    c.P3BD(r, "direction")


def cg_radius_diameter(c, r):
    cg_explicit(c, r)
    c.RC(r, "radius_type")


CG_NODES = {
    "AcConstrainedImplicitPoint": cg_implicit_point,
    "AcConstrainedBoundedLine": cg_bounded_line,
    "AcConstrainedDatumLine": cg_line,
    "AcConstrainedCircle": cg_circle,
    "AcConstrainedArc": cg_arc,
    "AcConstrainedRigidSet": cg_rigid_set,
    "AcHorizontalConstraint": cg_datum_constraint,
    "AcVerticalConstraint": cg_datum_constraint,
    "AcDistanceConstraint": cg_distance,
    "AcRadiusDiameterConstraint": cg_radius_diameter,
}
for _n in ("Parallel", "Perpendicular", "Colinear", "Tangent", "Concentric", "EqualLength", "EqualRadius", "Fixed",
           "MidPoint", "CenterPoint", "PointCurve", "PointCoincidence"):
    CG_NODES["Ac%sConstraint" % _n] = cg_constraint


@codes("ACDBASSOC2DCONSTRAINTGROUP")
def assoc_2d_constraint_group(c, r):
    assoc_action(c, r)
    c.BL(r, "group_version")
    c.B(r, "group_flag")
    c.P3BD(r, "origin")
    c.P3BD(r, "x_axis")
    c.P3BD(r, "y_axis")
    c.H(r, "group_handle", 3)
    _count(c, r, "ngroup_deps", "BL", "group_deps")
    _hlist(c, r, "ngroup_deps", "group_deps", "h", 3)
    c.BL(r, "next_node_id")
    n = _count(c, r, "nnodes", "BL", "nodes")
    for i in range(n):
        e = c.item(r, "nodes", i)
        cls = c.T(e, "cls")
        fn = CG_NODES.get(cls)
        if fn is None:
            raise ValueError("constraint node class %s" % cls)
        c.BL(e, "id")
        _bl_list(c, e, "nconn", "conn")
        fn(c, e)


@codes("BLOCKALIGNMENTGRIP")
def alignment_grip(c, r):
    block_grip(c, r)
    c.P3BD(r, "orientation")


@codes("BLOCKFLIPGRIP")
def flip_grip(c, r):
    block_grip(c, r)
    c.BL(r, "combined_state")
    c.P3BD(r, "orientation")


@codes("BLOCKXYGRIP", "BLOCKLOOKUPGRIP", "BLOCKPOINTGRIP")
def plain_grip(c, r):
    block_grip(c, r)


@codes("BLOCKALIGNMENTPARAMETER")
def alignment_parameter(c, r):
    block_2pt_parameter(c, r)
    c.B(r, "align_perpendicular")


@codes("BLOCKBASEPOINTPARAMETER")
def basepoint_parameter(c, r):
    block_1pt_parameter(c, r)
    c.P3BD(r, "point")
    c.P3BD(r, "base_point")


@codes("BLOCKPOINTPARAMETER")
def point_parameter(c, r):
    block_1pt_parameter(c, r)
    c.T(r, "position_name")
    c.T(r, "position_desc")
    c.P3BD(r, "label_point")


@codes("BLOCKFLIPPARAMETER")
def flip_parameter(c, r):
    block_2pt_parameter(c, r)
    for k in ("flip_label", "flip_desc", "base_state_label", "flipped_state_label"):
        c.T(r, k)
    c.P3BD(r, "label_point")
    _conn(c, r, "conn_flip")


def value_set(c, r):
    c.BL(r, "flags")
    c.BD(r, "minimum")
    c.BD(r, "maximum")
    c.BD(r, "increment")
    n = _count(c, r, "nvalues", "BS", "values")
    for i in range(n):
        c.BD(c.item(r, "values", i), "v")


@codes("BLOCKXYPARAMETER")
def xy_parameter(c, r):
    block_2pt_parameter(c, r)
    for k in ("y_label", "x_label", "y_desc", "x_desc"):
        c.T(r, k)
    c.BD(r, "x_value")
    c.BD(r, "y_value")
    value_set(c, c.item(r, "x_set", 0))
    value_set(c, c.item(r, "y_set", 0))


@codes("BLOCKHORIZONTALCONSTRAINTPARAMETER", "BLOCKVERTICALCONSTRAINTPARAMETER", "BLOCKLINEARCONSTRAINTPARAMETER",
       "BLOCKALIGNEDCONSTRAINTPARAMETER", "BLOCKANGULARCONSTRAINTPARAMETER", "BLOCKDIAMETRICCONSTRAINTPARAMETER", "BLOCKRADIALCONSTRAINTPARAMETER")
def constraint_parameter(c, r):
    block_2pt_parameter(c, r)
    c.H(r, "dependency", 4)
    c.T(r, "expr_name")
    c.T(r, "expr_desc")
    c.BD(r, "value")
    value_set(c, c.item(r, "value_set", 0))


@codes("BLOCKLOOKUPPARAMETER")
def lookup_parameter(c, r):
    block_1pt_parameter(c, r)
    c.T(r, "lookup_name")
    c.T(r, "lookup_desc")
    c.BL(r, "lookup_action")


@codes("BLOCKLOOKUPACTION")
def lookup_action(c, r):
    block_action(c, r)
    rows = c.BL(r, "nrows")
    cols = c.BL(r, "ncols")
    for i in range(rows * cols):
        c.T(c.item(r, "cells", i), "v")
    for i in range(cols):
        e = c.item(r, "columns", i)
        c.BL(e, "param")
        c.BL(e, "value_type")
        c.BL(e, "unmatched_type")
        c.B(e, "flag1")
        c.B(e, "flag2")
        c.T(e, "unmatched")
        c.T(e, "conn_name")
    c.B(r, "lookup_flag")


@codes("BLOCKFLIPACTION")
def flip_action(c, r):
    block_action(c, r)
    for k in ("conn_flip", "conn_updated_flip", "conn_updated_base", "conn_updated_end"):
        _conn(c, r, k)


def _xy_tail(c, r):
    c.BD(r, "distance_multiplier")
    c.BD(r, "angle_offset")
    c.RC(r, "xy_type")


@codes("BLOCKMOVEACTION")
def move_action(c, r):
    block_action(c, r)
    _conn(c, r, "conn_x")
    _conn(c, r, "conn_y")
    _xy_tail(c, r)


def _indexed(c, r, key, field, kind, code=None):
    n = _count(c, r, "n" + key, "BL", key)
    for i in range(n):
        it = c.item(r, key, i)
        if kind == "H":
            c.H(it, field, code)
        else:
            c.BL(it, field)
        m = _count(c, it, "nidx", "BS", "idx")
        for j in range(m):
            c.BL(c.item(it, "idx", j), "v")


@codes("BLOCKSTRETCHACTION")
def stretch_action(c, r):
    block_action(c, r)
    _conn(c, r, "conn_x")
    _conn(c, r, "conn_y")
    n = _count(c, r, "npts", "BL", "pts")
    for i in range(n):
        c.P2RD(c.item(r, "pts", i), "v")
    _indexed(c, r, "hdls", "h", "H", 4)
    _indexed(c, r, "codes", "code", "BL")
    _xy_tail(c, r)


@codes("ACDB_DYNAMICBLOCKPROXYNODE")
def dynamic_block_proxy_node(c, r):
    eval_expr(c, r)
