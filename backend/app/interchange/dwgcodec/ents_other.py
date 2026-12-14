from app.interchange.dwgcodec.dual import codes

ACIS_ENDS = (b"End\x0e\x02of\x0e\x04ACIS\x0d\x04data", b"End\x0e\x02of\x0e\x03ASM\x0d\x04data")
SAT_ENDS = (b"End-of-ACIS-data", b"End-of-ASM-data")


HARD_OWNER, SOFT_POINTER, HARD_POINTER = 3, 4, 5


def _each(c, r, cname, lname, kind):
    if not c.reading and lname not in r:
        r[lname] = []
    n = c.count(r, cname, kind, lname)
    if c.reading:
        r[lname] = []
    for i in range(n):
        yield c.item(r, lname, i)


def _vals(c, r, n, lname, fn):
    if c.reading:
        out = []
        for _ in range(n):
            d = {}
            fn(d, "v")
            out.append(d["v"])
        r[lname] = out
        return out
    for v in r[lname]:
        fn({"v": v}, "v")
    return r[lname]


def _srest(c, r, name):
    if c.ss is None:
        return None
    if c.reading:
        r[name] = c.ss.rawbits(c.ss.end - c.ss.pos)
    else:
        c.ss.rawbits(*r[name])
    return r[name]


@codes("VIEWPORT")
def viewport(c, r):
    c.P3BD(r, "center")
    c.BD(r, "width")
    c.BD(r, "height")
    if c.ver < 2000:
        c.H(r, "vp_header", HARD_POINTER)
        return
    c.P3BD(r, "target")
    c.P3BD(r, "direction")
    c.BD(r, "twist")
    c.BD(r, "view_height")
    c.BD(r, "lens")
    c.BD(r, "front_clip")
    c.BD(r, "back_clip")
    c.BD(r, "snap_angle")
    c.P2RD(r, "view_center")
    c.P2RD(r, "snap_base")
    c.P2RD(r, "snap_spacing")
    c.P2RD(r, "grid_spacing")
    c.BS(r, "circle_zoom")
    if c.ver >= 2007:
        c.BS(r, "grid_major")
    n = c.count(r, "nfrozen", "BL", "frozen")
    c.BL(r, "status")
    c.T(r, "stylesheet")
    c.RC(r, "render_mode")
    c.B(r, "ucs_at_origin")
    c.B(r, "ucs_per_viewport")
    c.P3BD(r, "ucs_origin")
    c.P3BD(r, "ucs_x")
    c.P3BD(r, "ucs_y")
    c.BD(r, "ucs_elevation")
    c.BS(r, "ucs_ortho")
    if c.ver >= 2004:
        c.BS(r, "shadeplot_mode")
    if c.ver >= 2007:
        c.B(r, "default_lights")
        c.RC(r, "lighting_type")
        c.BD(r, "brightness")
        c.BD(r, "contrast")
        c.CMC(r, "ambient")
    c.Hs(r, "frozen", n, HARD_POINTER if c.ver <= 2000 else SOFT_POINTER)
    c.H(r, "clip", HARD_POINTER)
    if c.ver == 2000:
        c.H(r, "vp_header", HARD_POINTER)
    c.H(r, "named_ucs", HARD_POINTER)
    c.H(r, "base_ucs", HARD_POINTER)
    if c.ver >= 2007:
        c.H(r, "background", SOFT_POINTER)
        c.H(r, "visual_style", HARD_POINTER)
        c.H(r, "shadeplot", SOFT_POINTER)
        c.H(r, "sun", HARD_OWNER)


def _hatch_edge(c, e):
    k = c.RC(e, "kind")
    if k == 1:
        c.P2RD(e, "start")
        c.P2RD(e, "end")
    elif k == 2:
        c.P2RD(e, "center")
        c.BD(e, "radius")
        c.BD(e, "start_angle")
        c.BD(e, "end_angle")
        c.B(e, "ccw")
    elif k == 3:
        c.P2RD(e, "center")
        c.P2RD(e, "major")
        c.BD(e, "ratio")
        c.BD(e, "start_angle")
        c.BD(e, "end_angle")
        c.B(e, "ccw")
    elif k == 4:
        c.BL(e, "degree")
        rat = c.B(e, "rational")
        c.B(e, "periodic")
        nk = c.count(e, "nknots", "BL", "knots")
        nc = c.count(e, "nctrl", "BL", "control")
        _vals(c, e, nk, "knots", c.BD)
        for i in range(nc):
            p = c.item(e, "control", i)
            c.P2RD(p, "point")
            if rat:
                c.BD(p, "weight")
        if c.ver >= 2010:
            nf = c.count(e, "nfit", "BL", "fit")
            _vals(c, e, nf, "fit", c.P2RD)
            c.P2RD(e, "start_tangent")
            c.P2RD(e, "end_tangent")
    else:
        raise ValueError("hatch edge type %d" % k)


@codes("HATCH")
def hatch(c, r):
    if c.ver >= 2004:
        c.BL(r, "gradient")
        c.BL(r, "reserved")
        c.BD(r, "gradient_angle")
        c.BD(r, "gradient_shift")
        c.BL(r, "gradient_single")
        c.BD(r, "gradient_tint")
        for g in _each(c, r, "ngradient_colors", "gradient_colors", "BL"):
            c.BD(g, "value")
            c.BS(g, "unknown")
            c.BL(g, "rgb")
            c.RC(g, "ignored")
        c.T(r, "gradient_name")
    c.BD(r, "elevation")
    c.P3BD(r, "extrusion")
    c.T(r, "name")
    solid = c.B(r, "solid")
    c.B(r, "associative")
    pixel = False
    for p in _each(c, r, "npaths", "paths", "BL"):
        flag = c.BL(p, "flag")
        pixel = pixel or bool(flag & 4)
        if not flag & 2:
            for e in _each(c, p, "nedges", "edges", "BL"):
                _hatch_edge(c, e)
        else:
            bul = c.B(p, "has_bulges")
            c.B(p, "closed")
            for v in _each(c, p, "nverts", "verts", "BL"):
                c.P2RD(v, "point")
                if bul:
                    c.BD(v, "bulge")
        if not c.reading:
            p.setdefault("boundary", [])
        nb = c.count(p, "nboundary", "BL", "boundary")
        c.Hs(p, "boundary", nb, SOFT_POINTER)
    c.BS(r, "style")
    c.BS(r, "pattern_type")
    if not solid:
        c.BD(r, "angle")
        c.BD(r, "scale")
        c.B(r, "double")
        for ln in _each(c, r, "nlines", "lines", "BS"):
            c.BD(ln, "angle")
            c.P2BD(ln, "base")
            c.P2BD(ln, "offset")
            nd = c.count(ln, "ndashes", "BS", "dashes")
            _vals(c, ln, nd, "dashes", c.BD)
    if pixel:
        c.BD(r, "pixel_size")
    ns = c.count(r, "nseeds", "BL", "seeds")
    _vals(c, r, ns, "seeds", c.P2RD)


@codes("IMAGE", "WIPEOUT")
def image(c, r):
    c.BL(r, "class_version")
    c.P3BD(r, "insert")
    c.P3BD(r, "u")
    c.P3BD(r, "v")
    c.P2RD(r, "size")
    c.BS(r, "display")
    c.B(r, "clipping")
    c.RC(r, "brightness")
    c.RC(r, "contrast")
    c.RC(r, "fade")
    if c.ver >= 2010:
        c.B(r, "clip_inside")
    kind = c.BS(r, "clip_type")
    if kind == 1:
        _vals(c, r, 2, "boundary", c.P2RD)
    else:
        n = c.count(r, "nboundary", "BL", "boundary")
        _vals(c, r, n, "boundary", c.P2RD)
    c.H(r, "imagedef", HARD_POINTER)
    c.H(r, "reactor", HARD_OWNER)


def _sab_len(m) -> int:
    save = m.pos
    rest = m.raw((m.end - m.pos) >> 3)
    m.pos = save
    if rest.startswith((b"ACIS BinaryFile", b"ASM BinaryFile")):
        ends = [rest.find(x) + len(x) for x in ACIS_ENDS if x in rest]
    else:
        ends = [rest.find(x) + len(x) for x in SAT_ENDS if x in rest]
    if not ends:
        raise ValueError("ACIS data has no end marker")
    return min(ends)


def _acis_data(c, r):
    c.B(r, "acis_unknown")
    ver = c.BS(r, "acis_version")
    if ver == 1:
        if c.reading:
            blocks = []
            while True:
                n = c.m.bl()
                if n <= 0:
                    r["acis_end"] = n
                    break
                blocks.append(c.m.raw(n))
            r["sat_blocks"] = blocks
        else:
            for b in r["sat_blocks"]:
                c.m.bl(len(b))
                c.m.raw(b)
            c.m.bl(r.get("acis_end", 0))
    elif ver == 2:
        if c.reading:
            r["sab"] = c.m.raw(_sab_len(c.m))
        else:
            c.m.raw(r["sab"])
    else:
        raise ValueError("ACIS data version %d" % ver)


def _wire(c, w):
    c.RC(w, "type")
    c.BL(w, "selection_marker")
    c.BS(w, "color")
    c.BL(w, "acis_index")
    n = c.count(w, "npoints", "BL", "points")
    _vals(c, w, n, "points", c.P3BD)
    if c.B(w, "has_transform"):
        c.P3BD(w, "x_axis")
        c.P3BD(w, "y_axis")
        c.P3BD(w, "z_axis")
        c.P3BD(w, "translation")
        c.BD(w, "scale")
        c.B(w, "has_rotation")
        c.B(w, "has_reflection")
        c.B(w, "has_shear")


def _acis(c, r):
    if not c.B(r, "acis_empty"):
        _acis_data(c, r)
        wire = c.B(r, "wireframe")
    else:
        wire = 1
    if wire:
        if c.B(r, "has_point"):
            c.P3BD(r, "point")
        c.BL(r, "isolines")
        c.B(r, "isolines_present")
        for w in _each(c, r, "nwires", "wires", "BL"):
            _wire(c, w)
        for s in _each(c, r, "nsilhouettes", "silhouettes", "BL"):
            c.BL(s, "vp_id")
            c.P3BD(s, "target")
            c.P3BD(s, "direction")
            c.P3BD(s, "up")
            c.B(s, "perspective")
            for w in _each(c, s, "nwires", "wires", "BL"):
                _wire(c, w)
    if not c.B(r, "acis_empty2"):
        r2 = r.setdefault("acis2", {}) if c.reading else r["acis2"]
        _acis_data(c, r2)
    if c.ver >= 2007:
        c.BL(r, "unknown_2007")
    if c.ver >= 2013:
        c.B(r, "guid_flag")
        c.BL(r, "guid1")
        c.BS(r, "guid2")
        c.BS(r, "guid3")
        c.RAW(r, "guid4", 8)
        c.BS(r, "unknown_2013")


@codes("REGION", "BODY")
def region(c, r):
    _acis(c, r)


@codes("3DSOLID")
def solid3d(c, r):
    _acis(c, r)
    if c.ver >= 2007:
        c.H(r, "history", HARD_OWNER)


@codes("PDFUNDERLAY", "DWFUNDERLAY", "DGNUNDERLAY")
def underlay(c, r):
    c.P3BD(r, "extrusion")
    c.P3BD(r, "insert")
    c.BD(r, "rotation")
    c.P3BD(r, "scale")
    c.RC(r, "flags")
    c.RC(r, "contrast")
    c.RC(r, "fade")
    n = c.count(r, "nboundary", "BL", "boundary")
    _vals(c, r, n, "boundary", c.P2RD)
    c.H(r, "definition")


@codes("OLE2FRAME")
def ole2frame(c, r):
    c.BS(r, "flags")
    if c.ver >= 2000:
        c.BS(r, "mode")
    n = c.count(r, "ndata", "BL", "data")
    c.RAW(r, "data", n)
    if c.ver >= 2000:
        c.RC(r, "unknown")


@codes("PROXY_ENTITY")
def proxy_entity(c, r):
    if c.ver >= 2000:
        c.BL(r, "class_id")
        if c.ver >= 2018:
            c.BL(r, "proxy_version")
            c.BL(r, "proxy_maint")
        else:
            c.BL(r, "drawing_format")
        c.B(r, "dxf_format")
    c.REST(r, "data")
    _srest(c, r, "strings")
    if c.reading:
        hs = []
        while c.hs.end - c.hs.pos >= 8:
            hs.append(c.read_handle())
        r["objids"] = hs
    else:
        for h in r["objids"]:
            c.write_handle(h)


@codes("MESH")
def mesh(c, r):
    c.BS(r, "version")
    c.B(r, "blend_crease")
    c.BL(r, "subdivision")
    n = c.count(r, "nverts", "BL", "verts")
    _vals(c, r, n, "verts", c.P3BD)
    n = c.count(r, "nfacedata", "BL", "facedata")
    _vals(c, r, n, "facedata", c.BL)
    for e in _each(c, r, "nedges", "edges", "BL"):
        c.BL(e, "a")
        c.BL(e, "b")
    n = c.count(r, "ncreases", "BL", "creases")
    _vals(c, r, n, "creases", c.BD)
    c.BL(r, "noverrides")


def _leader_line(c, ln):
    n = c.count(ln, "npoints", "BL", "points")
    _vals(c, ln, n, "points", c.P3BD)
    for b in _each(c, ln, "nbreakinfo", "breakinfo", "BL"):
        c.BL(b, "segment")
        for p in _each(c, b, "npairs", "pairs", "BL"):
            c.P3BD(p, "start")
            c.P3BD(p, "end")
    c.BL(ln, "index")
    if c.ver >= 2010:
        c.BS(ln, "leader_type")
        c.CMC(ln, "color")
        c.H(ln, "linetype")
        c.BL(ln, "lineweight")
        c.BD(ln, "arrow_size")
        c.H(ln, "arrow")
        c.BL(ln, "overrides")


def _mleader_context(c, x):
    for root in _each(c, x, "nroots", "roots", "BL"):
        c.B(root, "content_valid")
        c.B(root, "unknown")
        c.P3BD(root, "connection")
        c.P3BD(root, "direction")
        for p in _each(c, root, "nbreaks", "breaks", "BL"):
            c.P3BD(p, "start")
            c.P3BD(p, "end")
        c.BL(root, "index")
        c.BD(root, "landing")
        for ln in _each(c, root, "nlines", "lines", "BL"):
            _leader_line(c, ln)
        if c.ver >= 2010:
            c.BS(root, "attach_dir")
    c.BD(x, "scale")
    c.P3BD(x, "base")
    c.BD(x, "text_height")
    c.BD(x, "arrow_size")
    c.BD(x, "landing_gap")
    c.BS(x, "left_attach")
    c.BS(x, "right_attach")
    c.BS(x, "text_align")
    c.BS(x, "attach_type")
    if c.B(x, "has_text"):
        c.T(x, "text")
        c.P3BD(x, "text_normal")
        c.H(x, "text_style")
        c.P3BD(x, "text_location")
        c.P3BD(x, "text_direction")
        c.BD(x, "text_rotation")
        c.BD(x, "box_width")
        c.BD(x, "box_height")
        c.BD(x, "line_spacing")
        c.BS(x, "line_spacing_style")
        c.CMC(x, "text_color")
        c.BS(x, "alignment")
        c.BS(x, "flow")
        c.CMC(x, "bg_color")
        c.BD(x, "bg_scale")
        c.BL(x, "bg_transparency")
        c.B(x, "bg_fill")
        c.B(x, "bg_mask")
        c.BS(x, "column_type")
        c.B(x, "auto_height")
        c.BD(x, "column_width")
        c.BD(x, "column_gutter")
        c.B(x, "column_flow_reversed")
        n = c.count(x, "ncolumn_sizes", "BL", "column_sizes")
        _vals(c, x, n, "column_sizes", c.BD)
        c.B(x, "word_break")
        c.B(x, "unknown")
    elif c.B(x, "has_block"):
        c.H(x, "block", SOFT_POINTER)
        c.P3BD(x, "block_normal")
        c.P3BD(x, "block_location")
        c.P3BD(x, "block_scale")
        c.BD(x, "block_rotation")
        c.CMC(x, "block_color")
        _vals(c, x, 16, "block_matrix", c.BD)
    c.P3BD(x, "base_point")
    c.P3BD(x, "base_dir")
    c.P3BD(x, "base_vertical")
    c.B(x, "normal_reversed")
    if c.ver >= 2010:
        c.BS(x, "top_attach")
        c.BS(x, "bottom_attach")


@codes("MULTILEADER")
def multileader(c, r):
    if c.ver >= 2010:
        c.BS(r, "version")
    x = r.setdefault("context", {}) if c.reading else r["context"]
    _mleader_context(c, x)
    c.H(r, "style")
    c.BL(r, "overrides")
    c.BS(r, "leader_type")
    c.CMC(r, "leader_color")
    c.H(r, "leader_linetype")
    c.BL(r, "leader_lineweight")
    c.B(r, "landing")
    c.B(r, "dogleg")
    c.BD(r, "landing_distance")
    c.H(r, "arrow")
    c.BD(r, "arrow_size")
    c.BS(r, "content_type")
    c.H(r, "text_style")
    c.BS(r, "left_attach")
    c.BS(r, "right_attach")
    c.BS(r, "text_angle")
    c.BS(r, "unknown")
    c.CMC(r, "text_color")
    c.B(r, "text_frame")
    c.H(r, "block")
    c.CMC(r, "block_color")
    c.P3BD(r, "block_scale")
    c.BD(r, "block_rotation")
    c.BS(r, "block_attach")
    c.B(r, "annotative")
    for a in _each(c, r, "narrows", "arrows", "BL"):
        c.B(a, "is_default")
        c.H(a, "arrow")
    if c.ver < 2010:
        for b in _each(c, r, "nlabels", "labels", "BL"):
            c.H(b, "attdef", SOFT_POINTER)
            c.T(b, "text")
            c.BS(b, "ui_index")
            c.BD(b, "width")
    c.B(r, "text_dir_negative")
    c.BS(r, "ipe_align")
    c.BS(r, "justification")
    c.BD(r, "scale_factor")
    if c.ver >= 2010:
        c.BS(r, "attach_dir")
        c.BS(r, "top_attach")
        c.BS(r, "bottom_attach")
    if c.ver >= 2013:
        c.B(r, "extend_to_text")


def _value(c, v):
    flags = c.BL(v, "flags") if c.ver >= 2007 else 0
    kind = c.BL(v, "kind")
    if not flags & 1:
        if kind in (0, 1):
            c.BL(v, "data")
        elif kind == 2:
            c.BD(v, "data")
        elif kind == 4 and c.ver < 2007:
            c.T(v, "data")
        elif kind in (4, 8, 16, 32, 128, 512):
            n = c.count(v, "size", "BL", "data")
            c.RAW(v, "data", n)
        elif kind == 64:
            c.H(v, "data", SOFT_POINTER)
        else:
            raise ValueError("table value type %d" % kind)
    if c.ver >= 2007:
        c.BL(v, "units")
        c.T(v, "format")
        c.T(v, "text")


CELL_OVERRIDES = ((0x40, "top_color", "CMC"), (0x400, "top_lineweight", "BS"), (0x4000, "top_visible", "BS"),
                  (0x80, "right_color", "CMC"), (0x800, "right_lineweight", "BS"), (0x8000, "right_visible", "BS"),
                  (0x100, "bottom_color", "CMC"), (0x1000, "bottom_lineweight", "BS"), (0x10000, "bottom_visible", "BS"),
                  (0x200, "left_color", "CMC"), (0x2000, "left_lineweight", "BS"), (0x20000, "left_visible", "BS"))
TABLE_OVERRIDES = ((0x1, "title_suppressed", "B"), (0x4, "flow_direction", "BS"), (0x8, "h_margin", "BD"), (0x10, "v_margin", "BD"),
                   (0x20, "title_color", "CMC"), (0x40, "header_color", "CMC"), (0x80, "data_color", "CMC"),
                   (0x100, "title_fill_none", "B"), (0x200, "header_fill_none", "B"), (0x400, "data_fill_none", "B"),
                   (0x800, "title_fill_color", "CMC"), (0x1000, "header_fill_color", "CMC"), (0x2000, "data_fill_color", "CMC"),
                   (0x4000, "title_align", "BS"), (0x8000, "header_align", "BS"), (0x10000, "data_align", "BS"),
                   (0x20000, "title_style", "H"), (0x40000, "header_style", "H"), (0x80000, "data_style", "H"),
                   (0x100000, "title_height", "BD"), (0x200000, "header_height", "BD"), (0x400000, "data_height", "BD"))


def _tcmc(c, r, name):
    v = max(c.ver, 2004)
    return c._rw(r, name, lambda: c.m.cmc(v), lambda x: c.m.cmc(x, v))


def _field(c, kind):
    return (lambda r, name: _tcmc(c, r, name)) if kind == "CMC" else getattr(c, kind)


def _flagged(c, r, flag, table):
    for bit, name, kind in table:
        if flag & bit:
            _field(c, kind)(r, name)


def _table_cell(c, e):
    kind = c.BS(e, "kind")
    c.RC(e, "edge_flags")
    c.B(e, "merged")
    c.B(e, "autofit")
    c.BL(e, "merged_width")
    c.BL(e, "merged_height")
    c.BD(e, "rotation")
    if kind == 1:
        h = c.H(e, "value_handle")
        if c.ver < 2007 and not (h["ref"] if isinstance(h, dict) else h):
            c.T(e, "text")
    elif kind == 2:
        c.H(e, "block")
        c.BD(e, "block_scale")
        if c.B(e, "has_attdefs"):
            for a in _each(c, e, "nattdefs", "attdefs", "BS"):
                c.H(a, "attdef", SOFT_POINTER)
                c.BS(a, "index")
                c.T(a, "text")
    if c.B(e, "has_overrides"):
        f = c.BL(e, "override_flags")
        c.RC(e, "virtual_edges")
        if f & 0x1:
            c.BS(e, "alignment")
        if f & 0x2:
            c.B(e, "fill_none")
        if f & 0x4:
            _tcmc(c, e, "fill_color")
        if f & 0x8:
            _tcmc(c, e, "content_color")
        if f & 0x10:
            c.H(e, "text_style")
        if f & 0x20:
            c.BD(e, "text_height")
        _flagged(c, e, f, CELL_OVERRIDES)
    if c.ver >= 2007:
        c.BL(e, "unknown")
        v = e.setdefault("value", {}) if c.reading else e["value"]
        _value(c, v)


def _table_insert(c, r):
    c.P3BD(r, "insert")
    if c.ver < 2000:
        c.P3BD(r, "scale")
    else:
        sc = tuple(r.get("scale", (1.0, 1.0, 1.0))) if not c.reading else None
        if not c.reading and "scale_flags" not in r:
            r["scale_flags"] = 3 if sc == (1.0, 1.0, 1.0) else 0
        f = c.BB(r, "scale_flags")
        if f == 3:
            if c.reading:
                r["scale"] = (1.0, 1.0, 1.0)
        elif f == 1:
            s = {"x": 1.0}
            if not c.reading:
                s["y"], s["z"] = r["scale"][1], r["scale"][2]
            c.DD(s, "y", 1.0)
            c.DD(s, "z", 1.0)
            r["scale"] = (1.0, s["y"], s["z"])
        elif f == 2:
            s = {} if c.reading else {"x": r["scale"][0]}
            c.RD(s, "x")
            r["scale"] = (s["x"], s["x"], s["x"])
        else:
            s = {} if c.reading else {"x": r["scale"][0], "y": r["scale"][1], "z": r["scale"][2]}
            x = c.RD(s, "x")
            c.DD(s, "y", x)
            c.DD(s, "z", x)
            r["scale"] = (s["x"], s["y"], s["z"])
    c.BD(r, "rotation")
    c.P3BD(r, "extrusion")
    has = c.B(r, "has_attribs")
    n = 0
    if c.ver >= 2004 and has:
        n = c.BL(r, "owned_count")
    c.H(r, "block_header")
    if has:
        if c.ver < 2004:
            c.H(r, "first_attrib", SOFT_POINTER)
            c.H(r, "last_attrib", SOFT_POINTER)
        else:
            c.Hs(r, "attribs", n, SOFT_POINTER)
        c.H(r, "seqend", HARD_OWNER)


def _table_r21(c, r):
    _table_insert(c, r)
    c.H(r, "table_style")
    c.BS(r, "flags")
    c.P3BD(r, "direction")
    nc = c.BL(r, "ncols")
    nr = c.BL(r, "nrows")
    _vals(c, r, nc, "col_widths", c.BD)
    _vals(c, r, nr, "row_heights", c.BD)
    for i in range(nr * nc):
        _table_cell(c, c.item(r, "cells", i))
    if c.B(r, "has_table_overrides"):
        f = c.BL(r, "table_override_flags")
        _flagged(c, r, f, TABLE_OVERRIDES)
    for key in ("border_color", "border_lineweight", "border_visibility"):
        if c.B(r, "has_" + key):
            f = c.BL(r, key + "_flags")
            kind = "CMC" if key == "border_color" else "BS"
            for k in range(18):
                if f & (1 << k):
                    _field(c, kind)(r, "%s_%d" % (key, k))


def _sub(c, r, name):
    return r.setdefault(name, {}) if c.reading else r[name]


def _content_format(c, f):
    c.BL(f, "overrides")
    c.BL(f, "property_flags")
    c.BL(f, "value_type")
    c.BL(f, "value_units")
    c.T(f, "value_format")
    c.BD(f, "rotation")
    c.BD(f, "block_scale")
    c.BL(f, "alignment")
    _tcmc(c, f, "color")
    c.H(f, "text_style")
    c.BD(f, "text_height")


def _cell_style(c, s):
    c.BL(s, "style_type")
    if not c.BS(s, "has_data"):
        return
    c.BL(s, "overrides")
    c.BL(s, "merge_flags")
    _tcmc(c, s, "bg_color")
    c.BL(s, "layout")
    _content_format(c, _sub(c, s, "format"))
    if c.BS(s, "margin_flags") & 1:
        _vals(c, s, 6, "margins", c.BD)
    for b in _each(c, s, "nborders", "borders", "BL"):
        if c.BL(b, "edges"):
            c.BL(b, "overrides")
            c.BL(b, "border_type")
            _tcmc(c, b, "color")
            c.BL(b, "lineweight")
            c.H(b, "linetype")
            c.BL(b, "invisible")
            c.BD(b, "spacing")


def _custom_data(c, x):
    c.BL(x, "custom")
    for d in _each(c, x, "ncustom_items", "custom_items", "BL"):
        c.T(d, "name")
        _value(c, _sub(c, d, "value"))


def _content_geometry(c, g):
    c.P3BD(g, "top_left")
    c.P3BD(g, "center")
    c.BD(g, "content_width")
    c.BD(g, "content_height")
    c.BD(g, "width")
    c.BD(g, "height")
    c.BL(g, "flags")


def _content_cell(c, e):
    c.BL(e, "state")
    c.T(e, "tooltip")
    _custom_data(c, e)
    if c.BL(e, "has_link"):
        c.H(e, "link")
        c.BL(e, "link_rows")
        c.BL(e, "link_cols")
        c.BL(e, "link_unknown")
    for k in _each(c, e, "ncontents", "contents", "BL"):
        kind = c.BL(k, "kind")
        if kind == 1:
            _value(c, _sub(c, k, "value"))
        elif kind in (2, 4):
            c.H(k, "object")
        for a in _each(c, k, "nattrs", "attrs", "BL"):
            c.H(a, "attdef", SOFT_POINTER)
            c.T(a, "value")
            c.BL(a, "index")
        if c.BS(k, "has_format"):
            _content_format(c, _sub(c, k, "format"))
    _cell_style(c, _sub(c, e, "style"))
    c.BL(e, "style_id")
    if c.BL(e, "has_geometry_info"):
        c.BL(e, "geom_unknown")
        c.BD(e, "geom_d1")
        c.BD(e, "geom_d2")
        geo = c.BL(e, "geom_flags")
        c.H(e, "geom_handle", SOFT_POINTER)
        if geo:
            _content_geometry(c, _sub(c, e, "geometry"))


def _table_content(c, t):
    c.T(t, "name")
    c.T(t, "description")
    for col in _each(c, t, "ncols", "cols", "BL"):
        c.T(col, "name")
        _custom_data(c, col)
        _cell_style(c, _sub(c, col, "style"))
        c.BL(col, "style_id")
        c.BD(col, "width")
    for row in _each(c, t, "nrows", "rows", "BL"):
        for e in _each(c, row, "ncells", "cells", "BL"):
            _content_cell(c, e)
        _custom_data(c, row)
        _cell_style(c, _sub(c, row, "style"))
        c.BL(row, "style_id")
        c.BD(row, "height")
    n = c.count(t, "nfields", "BL", "fields")
    c.Hs(t, "fields", n, HARD_OWNER)
    _cell_style(c, _sub(c, t, "table_style_overrides"))
    for m in _each(c, t, "nmerged", "merged", "BL"):
        c.BL(m, "top")
        c.BL(m, "left")
        c.BL(m, "bottom")
        c.BL(m, "right")
    c.H(t, "table_style")


def _table_r24(c, r):
    _table_insert(c, r)
    c.RC(r, "unknown_rc")
    c.H(r, "unknown_handle", SOFT_POINTER)
    c.BL(r, "unknown_bl")
    if c.ver == 2010:
        c.B(r, "unknown_b")
    else:
        c.BL(r, "unknown_bl2")
    _table_content(c, _sub(c, r, "content"))
    c.BS(r, "unknown_bs")
    c.P3BD(r, "direction")
    if c.BL(r, "has_breaks"):
        c.BL(r, "break_options")
        c.BL(r, "break_flow")
        c.BD(r, "break_spacing")
        c.BL(r, "break_flags1")
        c.BL(r, "break_flags2")
        for b in _each(c, r, "nbreak_heights", "break_heights", "BL"):
            c.P3BD(b, "position")
            c.BD(b, "height")
            c.BL(b, "flags")
    for b in _each(c, r, "nranges", "ranges", "BL"):
        c.P3BD(b, "position")
        c.BL(b, "start")
        c.BL(b, "end")


@codes("ACAD_TABLE")
def acad_table(c, r):
    if c.ver < 2010:
        _table_r21(c, r)
    else:
        _table_r24(c, r)
