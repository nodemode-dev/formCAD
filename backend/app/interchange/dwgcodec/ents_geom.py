from app.interchange.dwgcodec.dual import codes


def _seq(c, r, name, n, fn):
    if c.reading:
        out = []
        for _ in range(n):
            t = {}
            fn(c, t)
            out.append(t["v"])
        r[name] = out
        return out
    out = r.get(name) or []
    for v in out:
        fn(c, {"v": v})
    return out


def _bd(c, t):
    c.BD(t, "v")


def _bl(c, t):
    c.BL(t, "v")


def _p3bd(c, t):
    c.P3BD(t, "v")


def _p2bd(c, t):
    c.P2BD(t, "v")


def _flat(c, r, keys):
    if c.reading:
        return {}
    t = {}
    for k, src in keys.items():
        name, i = src
        t[k] = r[name][i]
    return t


@codes("SEQEND")
def seqend(c, r):
    return None


@codes("POINT")
def point(c, r):
    c.P3BD(r, "point")
    c.BT(r, "thickness")
    c.BE(r, "extrusion")
    c.BD(r, "x_angle")


@codes("LINE")
def line(c, r):
    if c.ver < 2000:
        c.P3BD(r, "start")
        c.P3BD(r, "end")
    else:
        t = _flat(c, r, {"x0": ("start", 0), "y0": ("start", 1), "z0": ("start", 2),
                         "x1": ("end", 0), "y1": ("end", 1), "z1": ("end", 2)})
        c.B(r, "z_zero")
        c.RD(t, "x0")
        c.DD(t, "x1", t["x0"])
        c.RD(t, "y0")
        c.DD(t, "y1", t["y0"])
        if r["z_zero"]:
            t["z0"] = t["z1"] = 0.0
        else:
            c.RD(t, "z0")
            c.DD(t, "z1", t["z0"])
        r["start"] = (t["x0"], t["y0"], t["z0"])
        r["end"] = (t["x1"], t["y1"], t["z1"])
    c.BT(r, "thickness")
    c.BE(r, "extrusion")


@codes("CIRCLE")
def circle(c, r):
    c.P3BD(r, "center")
    c.BD(r, "radius")
    c.BT(r, "thickness")
    c.BE(r, "extrusion")


@codes("ARC")
def arc(c, r):
    circle(c, r)
    c.BD(r, "start_angle")
    c.BD(r, "end_angle")


@codes("ELLIPSE")
def ellipse(c, r):
    c.P3BD(r, "center")
    c.P3BD(r, "major_axis")
    c.P3BD(r, "extrusion")
    c.BD(r, "axis_ratio")
    c.BD(r, "start_angle")
    c.BD(r, "end_angle")


@codes("RAY", "XLINE")
def ray(c, r):
    c.P3BD(r, "point")
    c.P3BD(r, "vector")


@codes("3DFACE")
def face3d(c, r):
    if c.ver < 2000:
        for k in ("p1", "p2", "p3", "p4"):
            c.P3BD(r, k)
        c.BS(r, "invis_flags")
        return
    c.B(r, "no_flags")
    c.B(r, "z_zero")
    t = _flat(c, r, {"x": ("p1", 0), "y": ("p1", 1), "z": ("p1", 2)})
    c.RD(t, "x")
    c.RD(t, "y")
    if r["z_zero"]:
        t["z"] = 0.0
    else:
        c.RD(t, "z")
    prev = r["p1"] = (t["x"], t["y"], t["z"])
    for k in ("p2", "p3", "p4"):
        prev = c.P3DD(r, k, prev)
    if r["no_flags"]:
        r.setdefault("invis_flags", 0)
    else:
        c.BS(r, "invis_flags")


@codes("SOLID", "TRACE")
def solid(c, r):
    c.BT(r, "thickness")
    c.BD(r, "elevation")
    for k in ("p1", "p2", "p3", "p4"):
        c.P2RD(r, k)
    c.BE(r, "extrusion")


@codes("SHAPE")
def shape(c, r):
    c.P3BD(r, "insert")
    c.BD(r, "scale")
    c.BD(r, "rotation")
    c.BD(r, "width_factor")
    c.BD(r, "oblique")
    c.BD(r, "thickness")
    c.BS(r, "shape_no")
    c.P3BD(r, "extrusion")
    c.H(r, "style", 5)


@codes("LWPOLYLINE")
def lwpolyline(c, r):
    f = c.BS(r, "flag")
    if f & 4:
        c.BD(r, "const_width")
    if f & 8:
        c.BD(r, "elevation")
    if f & 2:
        c.BD(r, "thickness")
    if f & 1:
        c.P3BD(r, "extrusion")
    n = c.count(r, "n_points", "BL", "points")
    nb = c.count(r, "n_bulges", "BL", "bulges") if f & 16 else 0
    ni = c.count(r, "n_ids", "BL", "vertex_ids") if c.ver >= 2010 and f & 1024 else 0
    nw = c.count(r, "n_widths", "BL", "widths") if f & 32 else 0
    if c.ver < 2000:
        _seq(c, r, "points", n, lambda cc, t: cc.P2RD(t, "v"))
    else:
        pts = r["points"] if not c.reading else []
        prev = None
        for i in range(n):
            t = {} if c.reading else {"v": pts[i]}
            if i == 0:
                prev = c.P2RD(t, "v")
            else:
                prev = c.P2DD(t, "v", prev)
            if c.reading:
                pts.append(prev)
        r["points"] = pts
    _seq(c, r, "bulges", nb, _bd)
    _seq(c, r, "vertex_ids", ni, _bl)
    _seq(c, r, "widths", nw, _p2bd)


def _owned(c, r):
    if c.ver < 2004:
        c.H(r, "first_vertex", 4)
        c.H(r, "last_vertex", 4)
    else:
        c.Hs(r, "vertices", r["n_owned"], 3)
    c.H(r, "seqend", 3)


def _owned_count(c, r):
    if c.ver >= 2004:
        c.count(r, "n_owned", "BL", "vertices")


@codes("POLYLINE_2D")
def polyline_2d(c, r):
    c.BS(r, "flags")
    c.BS(r, "curve_type")
    c.BD(r, "start_width")
    c.BD(r, "end_width")
    c.BT(r, "thickness")
    c.BD(r, "elevation")
    c.BE(r, "extrusion")
    _owned_count(c, r)
    _owned(c, r)


@codes("POLYLINE_3D")
def polyline_3d(c, r):
    c.RC(r, "spline_flags")
    c.RC(r, "closed_flags")
    _owned_count(c, r)
    _owned(c, r)


@codes("POLYLINE_PFACE")
def polyline_pface(c, r):
    c.BS(r, "n_verts")
    c.BS(r, "n_faces")
    _owned_count(c, r)
    _owned(c, r)


@codes("POLYLINE_MESH")
def polyline_mesh(c, r):
    c.BS(r, "flags")
    c.BS(r, "curve_type")
    c.BS(r, "m_count")
    c.BS(r, "n_count")
    c.BS(r, "m_density")
    c.BS(r, "n_density")
    _owned_count(c, r)
    _owned(c, r)


@codes("VERTEX_2D")
def vertex_2d(c, r):
    c.RC(r, "flags")
    c.P3BD(r, "point")
    sw = c.BD(r, "start_width")
    if sw < 0:
        if c.reading:
            r["end_width"] = -sw
    else:
        c.BD(r, "end_width")
    c.BD(r, "bulge")
    if c.ver >= 2010:
        c.BL(r, "vertex_id")
    c.BD(r, "tangent_dir")


@codes("VERTEX_3D", "VERTEX_MESH", "VERTEX_PFACE")
def vertex_3d(c, r):
    c.RC(r, "flags")
    c.P3BD(r, "point")


@codes("VERTEX_PFACE_FACE")
def vertex_pface_face(c, r):
    for k in ("i1", "i2", "i3", "i4"):
        c.BS(r, k)


def _w3bd(c, t):
    c.P3BD(t, "p")
    c.BD(t, "w")


@codes("SPLINE")
def spline(c, r):
    c.BL(r, "scenario")
    if c.ver >= 2013:
        c.BL(r, "spline_flags")
        c.BL(r, "knot_param")
        sc = 1 if r["knot_param"] == 15 or not r["spline_flags"] & 1 else 2
    else:
        sc = r["scenario"]
    c.BL(r, "degree")
    nk = nc = nf = 0
    weighted = False
    if sc == 2:
        c.BD(r, "fit_tol")
        c.P3BD(r, "start_tangent")
        c.P3BD(r, "end_tangent")
        nf = c.count(r, "n_fit", "BL", "fit_points")
    else:
        c.B(r, "rational")
        c.B(r, "closed")
        c.B(r, "periodic")
        c.BD(r, "knot_tol")
        c.BD(r, "ctrl_tol")
        nk = c.count(r, "n_knots", "BL", "knots")
        nc = c.count(r, "n_ctrl", "BL", "ctrl_points")
        weighted = c.B(r, "weighted")
    _seq(c, r, "knots", nk, _bd)
    if weighted:
        if c.reading:
            cp, ws = [], []
            for _ in range(nc):
                t = {}
                _w3bd(c, t)
                cp.append(t["p"])
                ws.append(t["w"])
            r["ctrl_points"], r["weights"] = cp, ws
        else:
            for p, w in zip(r["ctrl_points"], r["weights"]):
                _w3bd(c, {"p": p, "w": w})
    else:
        _seq(c, r, "ctrl_points", nc, _p3bd)
    _seq(c, r, "fit_points", nf, _p3bd)
