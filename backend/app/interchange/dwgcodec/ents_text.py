import struct

from app.interchange.dwgcodec.dual import codes


def _same(a, b) -> bool:
    return struct.pack("<d", float(a)) == struct.pack("<d", float(b))


Z3 = (0.0, 0.0, 1.0)
O3 = (0.0, 0.0, 0.0)
NULL = {"code": 5, "ref": 0}

TEXT_DEF = {"elevation": 0.0, "insert": (0.0, 0.0), "extrusion": Z3, "thickness": 0.0, "oblique": 0.0, "rotation": 0.0, "height": 1.0, "width": 1.0,
            "text": "", "generation": 0, "halign": 0, "valign": 0}
MTEXT_DEF = {"insert": O3, "extrusion": Z3, "xdir": (1.0, 0.0, 0.0), "rect_width": 0.0, "rect_height": 0.0, "height": 1.0, "attach": 1, "direction": 1,
             "ext_height": 0.0, "ext_width": 0.0, "text": "", "ls_style": 1, "ls_factor": 1.0, "unknown_bit": 0, "bg_flags": 0, "bg_scale": 1.5,
             "bg_color": {"index": 256, "rgb": 0xC0000000, "flag": 0}, "bg_transparency": 0, "not_annotative": 0}
ATTR_DEF = {"version": 0, "attr_type": 1, "annot_size": 0, "tag": "", "field_length": 0, "flags": 0, "lock_position": 0, "def_version": 0, "prompt": ""}
INSERT_DEF = {"insert": O3, "scale": (1.0, 1.0, 1.0), "rotation": 0.0, "extrusion": Z3, "has_attribs": 0, "cols": 1, "rows": 1, "col_spacing": 0.0,
              "row_spacing": 0.0}
DIM_DEF = {"dim_version": 0, "extrusion": Z3, "text_mid": (0.0, 0.0), "elevation": 0.0, "flags1": 0, "user_text": "", "text_rotation": 0.0,
           "horiz_dir": 0.0, "ins_scale": (1.0, 1.0, 1.0), "ins_rotation": 0.0, "attach": 5, "ls_style": 1, "ls_factor": 1.0, "measurement": 0.0,
           "unknown73": 0, "flip_arrow1": 0, "flip_arrow2": 0, "pt12": (0.0, 0.0), "pt10": O3, "pt13": O3, "pt14": O3, "pt15": O3, "pt16": (0.0, 0.0),
           "pt17": O3, "flags2": 0, "ext_rotation": 0.0, "dim_rotation": 0.0, "leader_len": 0.0, "is_partial": 0, "start_angle": 0.0, "end_angle": 0.0,
           "has_leader": 0, "unknown40": 0.0}
LEADER_DEF = {"unknown_bit": 0, "annot_type": 3, "path_type": 0, "origin": O3, "extrusion": Z3, "xdir": (1.0, 0.0, 0.0), "offset_block": O3,
              "endpt_proj": O3, "dimgap": 0.0, "box_height": 0.0, "box_width": 0.0, "hook_xdir": 0, "arrow_on": 1, "arrow_type": 0, "dimasz": 0.0,
              "unknown_b1": 0, "unknown_b2": 0, "unknown_s1": 0, "byblock_color": 0, "unknown_b3": 0, "unknown_b4": 0, "annotation": NULL}
TOL_DEF = {"unknown_short": 0, "height": 0.0, "dimgap": 0.0, "insert": O3, "xdir": (1.0, 0.0, 0.0), "extrusion": Z3, "text": ""}
MLINE_DEF = {"scale": 1.0, "just": 0, "base": O3, "extrusion": Z3, "open_closed": 1}


def _fill(c, r, defaults):
    if not c.reading:
        for k, v in defaults.items():
            r.setdefault(k, v)


def _opt(c, r, name, present, default, fn, *extra):
    if present:
        return fn(r, name, *extra)
    if c.reading:
        r[name] = default
    return r.get(name, default)


def _vals(c, r, cname, lname, kind, field):
    n = c.count(r, cname, kind, lname)
    if c.reading:
        out = []
        for _ in range(n):
            d = {}
            field(d, "v")
            out.append(d["v"])
        r[lname] = out
    else:
        for v in r[lname]:
            field({"v": v}, "v")
    return n


def _text_flags(r) -> int:
    ins = tuple(r.get("insert", (0.0, 0.0)))
    f = 0
    if _same(r.get("elevation", 0.0), 0.0):
        f |= 1
    if tuple(r.get("align", ins)) == ins and not (r.get("halign") or r.get("valign")):
        f |= 2
    if _same(r.get("oblique", 0.0), 0.0):
        f |= 4
    if _same(r.get("rotation", 0.0), 0.0):
        f |= 8
    if _same(r.get("width", 1.0), 1.0):
        f |= 0x10
    if not r.get("generation", 0):
        f |= 0x20
    if not r.get("halign", 0):
        f |= 0x40
    if not r.get("valign", 0):
        f |= 0x80
    return f


def _text_body(c, r):
    _fill(c, r, TEXT_DEF)
    if not c.reading:
        r.setdefault("align", tuple(r["insert"]))
    if c.ver < 2000:
        c.BD(r, "elevation")
        c.P2RD(r, "insert")
        c.P2RD(r, "align")
        c.P3BD(r, "extrusion")
        c.BD(r, "thickness")
        c.BD(r, "oblique")
        c.BD(r, "rotation")
        c.BD(r, "height")
        c.BD(r, "width")
        c.T(r, "text")
        c.BS(r, "generation")
        c.BS(r, "halign")
        c.BS(r, "valign")
        return
    if not c.reading and "dataflags" not in r:
        r["dataflags"] = _text_flags(r)
    f = c.RC(r, "dataflags")
    _opt(c, r, "elevation", not f & 1, 0.0, c.RD)
    ins = c.P2RD(r, "insert")
    _opt(c, r, "align", not f & 2, tuple(ins), c.P2DD, tuple(ins))
    c.BE(r, "extrusion")
    c.BT(r, "thickness")
    _opt(c, r, "oblique", not f & 4, 0.0, c.RD)
    _opt(c, r, "rotation", not f & 8, 0.0, c.RD)
    c.RD(r, "height")
    _opt(c, r, "width", not f & 0x10, 1.0, c.RD)
    c.T(r, "text")
    _opt(c, r, "generation", not f & 0x20, 0, c.BS)
    _opt(c, r, "halign", not f & 0x40, 0, c.BS)
    _opt(c, r, "valign", not f & 0x80, 0, c.BS)


@codes("TEXT")
def text(c, r):
    _text_body(c, r)
    c.H(r, "style", 5)


def _mtext_body(c, r):
    _fill(c, r, MTEXT_DEF)
    c.P3BD(r, "insert")
    c.P3BD(r, "extrusion")
    c.P3BD(r, "xdir")
    c.BD(r, "rect_width")
    if c.ver >= 2007:
        c.BD(r, "rect_height")
    c.BD(r, "height")
    c.BS(r, "attach")
    c.BS(r, "direction")
    c.BD(r, "ext_height")
    c.BD(r, "ext_width")
    c.T(r, "text")
    c.H(r, "style", 5)
    if c.ver >= 2000:
        c.BS(r, "ls_style")
        c.BD(r, "ls_factor")
        c.B(r, "unknown_bit")
    if c.ver >= 2004:
        bg = c.BL(r, "bg_flags")
        if bg & 1 or c.ver >= 2018 and bg & 0x10:
            c.BD(r, "bg_scale")
            c.CMC(r, "bg_color")
            c.BL(r, "bg_transparency")
    if c.ver >= 2018 and c.B(r, "not_annotative"):
        c.BS(r, "ann_version")
        c.B(r, "ann_default")
        c.H(r, "ann_appid", 5)
        c.BL(r, "ann_attach")
        c.P3BD(r, "ann_xdir")
        c.P3BD(r, "ann_insert")
        c.BD(r, "ann_rect_width")
        c.BD(r, "ann_rect_height")
        c.BD(r, "ann_ext_width")
        c.BD(r, "ann_ext_height")
        ct = c.BS(r, "col_type")
        if ct:
            n = c.count(r, "col_count", "BL", "col_heights")
            c.BD(r, "col_width")
            c.BD(r, "col_gutter")
            auto = c.B(r, "col_auto")
            c.B(r, "col_flow_reversed")
            if not auto and ct == 2:
                if c.reading:
                    r["col_heights"] = [c.m.bd() for _ in range(n)]
                else:
                    for v in r["col_heights"]:
                        c.m.bd(v)


@codes("MTEXT")
def mtext(c, r):
    _mtext_body(c, r)


def _embedded_entity(c, r):
    if not c.reading:
        r.setdefault("entmode", 0)
        r.setdefault("reactor_handles", [])
        r.setdefault("xdic_missing", 0 if r.get("xdic") else 1)
    mode = c.BB(r, "entmode")
    nreact = c.count(r, "nreactors", "BL", "reactor_handles")
    xmiss = c.B(r, "xdic_missing")
    c.B(r, "has_ds")
    c.ENC(r, "color")
    c.BD(r, "ltype_scale")
    ltf = c.BB(r, "ltype_flags")
    psf = c.BB(r, "plotstyle_flags")
    matf = c.BB(r, "material_flags")
    c.RC(r, "shadow")
    vs = [c.B(r, "full_vs"), c.B(r, "face_vs"), c.B(r, "edge_vs")]
    c.BS(r, "invisible")
    c.RC(r, "lineweight")
    return mode, nreact, xmiss, ltf, psf, matf, vs


def _embedded_handles(c, r, info):
    mode, nreact, xmiss, ltf, psf, matf, vs = info
    if mode == 0:
        c.H(r, "owner", 4)
    c.Hs(r, "reactor_handles", nreact, 4)
    if not xmiss:
        c.H(r, "xdic", 3)
    c.H(r, "layer")
    if ltf == 3:
        c.H(r, "ltype")
    if matf == 3:
        c.H(r, "material")
    if psf == 3:
        c.H(r, "plotstyle")
    for k, on in zip(("full_vs_h", "face_vs_h", "edge_vs_h"), vs):
        if on:
            c.H(r, k)


def _attrib_tail(c, r):
    _fill(c, r, ATTR_DEF)
    if c.ver >= 2010:
        c.RC(r, "version")
    multi = c.ver >= 2018 and c.RC(r, "attr_type") in (2, 4)
    if multi:
        m = c.item(r, "mtext", 0)
        info = _embedded_entity(c, m)
        _embedded_handles(c, m, info)
        _mtext_body(c, m)
        n = c.BS(r, "annot_size")
        if n > 0:
            c.RAW(r, "annot_data", n)
            c.H(r, "annot_appid", 5)
            c.BS(r, "annot_unknown")
    c.T(r, "tag")
    c.BS(r, "field_length")
    c.RC(r, "flags")
    if c.ver >= 2007:
        c.B(r, "lock_position")


@codes("ATTRIB")
def attrib(c, r):
    _text_body(c, r)
    c.H(r, "style", 5)
    _attrib_tail(c, r)


@codes("ATTDEF")
def attdef(c, r):
    _text_body(c, r)
    c.H(r, "style", 5)
    _attrib_tail(c, r)
    if c.ver >= 2010:
        c.RC(r, "def_version")
    c.T(r, "prompt")


@codes("BLOCK")
def block(c, r):
    c.T(r, "name")


@codes("ENDBLK")
def endblk(c, r):
    return None


def _scale_flags(r) -> int:
    sx, sy, sz = r.get("scale", (1.0, 1.0, 1.0))
    if _same(sx, 1.0) and _same(sy, 1.0) and _same(sz, 1.0):
        return 3
    if _same(sx, 1.0):
        return 1
    if _same(sy, sx) and _same(sz, sx):
        return 2
    return 0


def _insert_body(c, r, minsert):
    _fill(c, r, INSERT_DEF)
    c.P3BD(r, "insert")
    if c.ver < 2000:
        c.P3BD(r, "scale")
    else:
        if not c.reading and "scale_flags" not in r:
            r["scale_flags"] = _scale_flags(r)
        f = c.BB(r, "scale_flags")
        s = {} if c.reading else dict(zip("xyz", r["scale"]))
        if f == 3:
            s = {"x": 1.0, "y": 1.0, "z": 1.0}
        elif f == 1:
            s["x"] = 1.0
            c.DD(s, "y", 1.0)
            c.DD(s, "z", 1.0)
        elif f == 2:
            c.RD(s, "x")
            s["y"] = s["z"] = s["x"]
        else:
            c.RD(s, "x")
            c.DD(s, "y", s["x"])
            c.DD(s, "z", s["x"])
        if c.reading:
            r["scale"] = (s["x"], s["y"], s["z"])
    c.BD(r, "rotation")
    c.P3BD(r, "extrusion")
    has = c.B(r, "has_attribs")
    n = 0
    if c.ver >= 2004 and has:
        n = c.count(r, "owned_count", "BL", "attribs")
    if minsert:
        c.BS(r, "cols")
        c.BS(r, "rows")
        c.BD(r, "col_spacing")
        c.BD(r, "row_spacing")
    c.H(r, "block", 5)
    if has:
        if c.ver < 2004:
            c.H(r, "first_attrib", 4)
            c.H(r, "last_attrib", 4)
        else:
            c.Hs(r, "attribs", n, 3)
        c.H(r, "seqend", 3)


@codes("INSERT")
def insert(c, r):
    _insert_body(c, r, False)


@codes("MINSERT")
def minsert(c, r):
    _insert_body(c, r, True)


def _dim_common(c, r):
    _fill(c, r, DIM_DEF)
    if c.ver >= 2010:
        c.RC(r, "dim_version")
    c.P3BD(r, "extrusion")
    c.P2RD(r, "text_mid")
    c.BD(r, "elevation")
    c.RC(r, "flags1")
    c.T(r, "user_text")
    c.BD(r, "text_rotation")
    c.BD(r, "horiz_dir")
    c.P3BD(r, "ins_scale")
    c.BD(r, "ins_rotation")
    if c.ver >= 2000:
        c.BS(r, "attach")
        c.BS(r, "ls_style")
        c.BD(r, "ls_factor")
        c.BD(r, "measurement")
    if c.ver >= 2007:
        c.B(r, "unknown73")
        c.B(r, "flip_arrow1")
        c.B(r, "flip_arrow2")
    c.P2RD(r, "pt12")


def _dim_handles(c, r):
    c.H(r, "dimstyle", 5)
    c.H(r, "block", 5)


@codes("DIMENSION_ORDINATE")
def dim_ordinate(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt10")
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.RC(r, "flags2")
    _dim_handles(c, r)


@codes("DIMENSION_LINEAR")
def dim_linear(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt10")
    c.BD(r, "ext_rotation")
    c.BD(r, "dim_rotation")
    _dim_handles(c, r)


@codes("DIMENSION_ALIGNED")
def dim_aligned(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt10")
    c.BD(r, "ext_rotation")
    _dim_handles(c, r)


@codes("DIMENSION_ANG3PT")
def dim_ang3pt(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt10")
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt15")
    _dim_handles(c, r)


@codes("DIMENSION_ANG2LN")
def dim_ang2ln(c, r):
    _dim_common(c, r)
    c.P2RD(r, "pt16")
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt15")
    c.P3BD(r, "pt10")
    _dim_handles(c, r)


@codes("DIMENSION_RADIUS")
def dim_radius(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt10")
    c.P3BD(r, "pt15")
    c.BD(r, "leader_len")
    _dim_handles(c, r)


@codes("DIMENSION_DIAMETER")
def dim_diameter(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt15")
    c.P3BD(r, "pt10")
    c.BD(r, "leader_len")
    _dim_handles(c, r)


@codes("ARC_DIMENSION")
def arc_dimension(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt10")
    c.P3BD(r, "pt13")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt15")
    c.B(r, "is_partial")
    c.BD(r, "start_angle")
    c.BD(r, "end_angle")
    c.B(r, "has_leader")
    c.P3BD(r, "pt16")
    c.P3BD(r, "pt17")
    _dim_handles(c, r)


@codes("LARGE_RADIAL_DIMENSION")
def large_radial_dimension(c, r):
    _dim_common(c, r)
    c.P3BD(r, "pt10")
    c.P3BD(r, "pt13")
    c.BD(r, "unknown40")
    c.P3BD(r, "pt14")
    c.P3BD(r, "pt15")
    _dim_handles(c, r)


@codes("LEADER")
def leader(c, r):
    _fill(c, r, LEADER_DEF)
    c.B(r, "unknown_bit")
    c.BS(r, "annot_type")
    c.BS(r, "path_type")
    _vals(c, r, "npts", "points", "BL", c.P3BD)
    c.P3BD(r, "origin")
    c.P3BD(r, "extrusion")
    c.P3BD(r, "xdir")
    c.P3BD(r, "offset_block")
    if c.ver >= 14:
        c.P3BD(r, "endpt_proj")
    if c.ver < 2000:
        c.BD(r, "dimgap")
    if c.ver < 2010:
        c.BD(r, "box_height")
        c.BD(r, "box_width")
    c.B(r, "hook_xdir")
    c.B(r, "arrow_on")
    if c.ver < 2000:
        c.BS(r, "arrow_type")
        c.BD(r, "dimasz")
        c.B(r, "unknown_b1")
        c.B(r, "unknown_b2")
        c.BS(r, "unknown_s1")
        c.BS(r, "byblock_color")
        c.B(r, "unknown_b3")
        c.B(r, "unknown_b4")
    else:
        c.BS(r, "unknown_s1")
        c.B(r, "unknown_b3")
        c.B(r, "unknown_b4")
    c.H(r, "annotation", 5)
    c.H(r, "dimstyle", 5)


@codes("TOLERANCE")
def tolerance(c, r):
    _fill(c, r, TOL_DEF)
    if c.ver < 2000:
        c.BS(r, "unknown_short")
        c.BD(r, "height")
        c.BD(r, "dimgap")
    c.P3BD(r, "insert")
    c.P3BD(r, "xdir")
    c.P3BD(r, "extrusion")
    c.T(r, "text")
    c.H(r, "dimstyle", 5)


def _mline_line(c, ln):
    _vals(c, ln, "nseg", "seg", "BS", c.BD)
    _vals(c, ln, "nfill", "fill", "BS", c.BD)


@codes("MLINE")
def mline(c, r):
    _fill(c, r, MLINE_DEF)
    if not c.reading and "nlines" not in r:
        r["nlines"] = len(r["verts"][0]["lines"]) if r.get("verts") else 0
    c.BD(r, "scale")
    c.RC(r, "just")
    c.P3BD(r, "base")
    c.P3BD(r, "extrusion")
    c.BS(r, "open_closed")
    nl = c.RC(r, "nlines")
    nv = c.count(r, "nverts", "BS", "verts")
    for i in range(nv):
        v = c.item(r, "verts", i)
        c.P3BD(v, "point")
        c.P3BD(v, "dir")
        c.P3BD(v, "miter")
        for j in range(nl):
            _mline_line(c, c.item(v, "lines", j))
    c.H(r, "mlinestyle", 5)
