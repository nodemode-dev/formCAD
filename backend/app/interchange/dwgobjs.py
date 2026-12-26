"""The objects of a DWG file as the drawing builder takes them, made from the records of the codec, so that the bits of an object are
decoded once. Solids and objects the codec stops at are read by the older reader in `dwgread`."""

import math

ACI = 0x1FF
ACIS = {"REGION", "3DSOLID", "BODY"}
RENAMED = {"POLYLINE_PFACE": "POLYFACE", "POLYLINE_MESH": "POLYMESH"}


def _s(v) -> str:
    s = str(v or "").split("\0", 1)[0]
    if any("\ud800" <= ch <= "\udfff" for ch in s):
        s = s.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return s


def _ref(v) -> int:
    return int(v.get("ref") or 0) if isinstance(v, dict) else int(v or 0)


def _p(p, n: int = 3) -> tuple:
    return tuple(p[:n])


def _color(c: dict, ver: int) -> dict:
    if ver < 2004:
        return {"aci": c.get("index", 256)}
    out = {"aci": c.get("index", 256) & ACI, "book": bool(c.get("flags", 0) & 0x4000)}
    return _rgb(out, c.get("rgb")) if "rgb" in c else out


def _rgb(out: dict, rgb: int) -> dict:
    kind = rgb >> 24
    if kind == 0xC3:
        out["aci"] = rgb & 0xFF
    elif kind == 0xC2:
        out["true"] = rgb & 0xFFFFFF
    elif kind == 0xC1:
        out["aci"] = 0
    elif kind == 0xC0:
        out["aci"] = 256
    return out


def _text(r, ver):
    z = r["elevation"]
    ins, al = r["insert"], r["align"]
    f = {"insert": (ins[0], ins[1], z), "align": (al[0], al[1], z), "extrusion": _p(r["extrusion"]), "oblique": math.degrees(r["oblique"]), "rotation": math.degrees(r["rotation"]),
         "height": r["height"], "width": r["width"], "text": _s(r["text"]), "gen": r["generation"], "halign": r["halign"], "valign": r["valign"], "style": _ref(r["style"])}
    if ver >= 2000 and r["dataflags"] & 2 and (f["halign"] or f["valign"]):
        f["unaligned"] = True
    return f


def _attrib(r, ver):
    f = _text(r, ver)
    if ver >= 2018 and r.get("attr_type") in (2, 4) and r.get("mtext"):
        m = r["mtext"][0]
        f["multiline"] = True
        f["mtext"] = {"color": _color(m["color"], ver), "insert": _p(m["insert"]), "extrusion": _p(m["extrusion"]), "xdir": _p(m["xdir"]), "width": m["rect_width"],
                      "height": m["height"], "attach": m["attach"], "text": _s(m["text"]), "ls_factor": m["ls_factor"]}
    f["tag"], f["flags"] = _s(r["tag"]), r["flags"]
    if "prompt" in r:
        f["prompt"] = _s(r["prompt"])
    return f


def _insert(r, ver):
    f = {"insert": _p(r["insert"]), "scale": _p(r["scale"]), "rotation": math.degrees(r["rotation"]), "extrusion": _p(r["extrusion"]), "block": _ref(r["block"])}
    if r["_name"] == "MINSERT":
        f.update(cols=r["cols"], rows=r["rows"], colsp=r["col_spacing"], rowsp=r["row_spacing"])
    return f


def _circle(r, ver):
    return {"center": _p(r["center"]), "radius": r["radius"], "extrusion": _p(r["extrusion"])}


def _arc(r, ver):
    return {**_circle(r, ver), "start": math.degrees(r["start_angle"]), "end": math.degrees(r["end_angle"])}


def _line(r, ver):
    return {"start": _p(r["start"]), "end": _p(r["end"]), "extrusion": _p(r["extrusion"])}


def _point(r, ver):
    return {"location": _p(r["point"]), "extrusion": _p(r["extrusion"])}


def _face(r, ver):
    return {"points": [_p(r[k]) for k in ("p1", "p2", "p3", "p4")], "invis": 0 if ver >= 2000 and r["no_flags"] else r["invis_flags"]}


def _solid(r, ver):
    z = r["elevation"]
    return {"points": [(r[k][0], r[k][1], z) for k in ("p1", "p2", "p3", "p4")], "extrusion": _p(r["extrusion"])}


def _ellipse(r, ver):
    return {"center": _p(r["center"]), "major": _p(r["major_axis"]), "extrusion": _p(r["extrusion"]), "ratio": r["axis_ratio"], "start": r["start_angle"], "end": r["end_angle"]}


def _ray(r, ver):
    return {"start": _p(r["point"]), "vector": _p(r["vector"])}


def _mtext(r, ver):
    return {"insert": _p(r["insert"]), "extrusion": _p(r["extrusion"]), "xdir": _p(r["xdir"]), "width": r["rect_width"], "height": r["height"], "attach": r["attach"],
            "text": _s(r["text"]), "style": _ref(r["style"])}


def _lwpolyline(r, ver):
    return {"points": [_p(p, 2) for p in r["points"]], "bulges": list(r.get("bulges") or ()), "widths": [_p(w, 2) for w in r.get("widths") or ()], "closed": bool(r["flag"] & 512),
            "constwidth": r.get("const_width", 0.0), "elevation": r.get("elevation", 0.0), "extrusion": _p(r.get("extrusion") or (0.0, 0.0, 1.0))}


def _vertex2d(r, ver):
    return {"flags": r["flags"], "point": _p(r["point"]), "sw": abs(r["start_width"]), "ew": r["end_width"], "bulge": r["bulge"]}


def _vertex(r, ver):
    return {"flags": r["flags"], "point": _p(r["point"])}


def _spline(r, ver):
    f = {"degree": r["degree"], "closed": bool(r.get("closed")), "periodic": bool(r.get("periodic")), "rational": bool(r.get("rational")), "knots": list(r.get("knots") or ()),
         "control": [_p(p) for p in r.get("ctrl_points") or ()], "weights": list(r.get("weights") or ()), "fit": [_p(p) for p in r.get("fit_points") or ()]}
    if "start_tangent" in r:
        f.update(closed=ver >= 2013 and bool(r["spline_flags"] & 4), start_tangent=_p(r["start_tangent"]), end_tangent=_p(r["end_tangent"]))
    return f


def _edge(e) -> tuple:
    k = e["kind"]
    if k == 1:
        return "line", _p(e["start"], 2), _p(e["end"], 2)
    if k == 2:
        return "arc", _p(e["center"], 2), e["radius"], e["start_angle"], e["end_angle"], bool(e["ccw"])
    if k == 3:
        return "ellipse", _p(e["center"], 2), _p(e["major"], 2), e["ratio"], e["start_angle"], e["end_angle"], bool(e["ccw"])
    ctrl = e.get("control") or []
    return ("spline", e["degree"], bool(e["rational"]), bool(e["periodic"]), list(e.get("knots") or ()), [_p(c["point"], 2) for c in ctrl],
            [c["weight"] for c in ctrl if "weight" in c])


def _hatch(r, ver):
    paths = []
    for p in r.get("paths") or ():
        if p["flag"] & 2:
            paths.append({"flag": p["flag"], "poly": [(v["point"][0], v["point"][1], v.get("bulge", 0.0)) for v in p.get("verts") or ()], "closed": bool(p["closed"])})
        else:
            paths.append({"flag": p["flag"], "edges": [_edge(e) for e in p.get("edges") or ()]})
    f = {"elevation": r["elevation"], "extrusion": _p(r["extrusion"]), "pattern_name": _s(r["name"]), "solid": bool(r["solid"]), "paths": paths, "style": r["style"],
         "ptype": r["pattern_type"], "pattern": {}}
    if ver >= 2004:
        f["gradient"] = bool(r["gradient"])
    if not f["solid"]:
        f["pattern"] = {"angle": r["angle"], "scale": r["scale"], "double": bool(r["double"]),
                        "lines": [(ln["angle"], _p(ln["base"], 2), _p(ln["offset"], 2), list(ln.get("dashes") or ())) for ln in r.get("lines") or ()]}
    return f


def _leader(r, ver):
    return {"points": [_p(p) for p in r["points"]], "extrusion": _p(r["extrusion"]), "xdir": _p(r["xdir"]), "arrow": bool(r["arrow_on"])}


def _tolerance(r, ver):
    return {"insert": _p(r["insert"]), "xdir": _p(r["xdir"]), "extrusion": _p(r["extrusion"]), "text": _s(r["text"])}


def _mline(r, ver):
    verts = [(_p(v["point"]), _p(v["dir"]), _p(v["miter"]), [list(ln["seg"]) for ln in v.get("lines") or ()]) for v in r.get("verts") or ()]
    return {"scale": r["scale"], "just": r["just"], "base": _p(r["base"]), "extrusion": _p(r["extrusion"]), "closed": r["open_closed"] == 3, "verts": verts, "nlines": r["nlines"]}


def _image(r, ver):
    f = {"insert": _p(r["insert"]), "u": _p(r["u"]), "v": _p(r["v"]), "size": _p(r["size"], 2), "display": r["display"], "clipping": bool(r["clipping"]), "brightness": r["brightness"],
         "contrast": r["contrast"], "fade": r["fade"], "clip_type": r["clip_type"], "boundary": [_p(p, 2) for p in r["boundary"]], "def": _ref(r["imagedef"])}
    if "clip_inside" in r:
        f["clip_inside"] = bool(r["clip_inside"])
    return f


def _viewport(r, ver):
    f = {"center": _p(r["center"]), "width": r["width"], "height": r["height"]}
    if ver < 2000:
        return {**f, "target": (0.0, 0.0, 0.0), "direction": (0.0, 0.0, 1.0), "twist": 0.0, "view_height": f["height"], "view_center": f["center"][:2], "status": 1}
    return {**f, "target": _p(r["target"]), "direction": _p(r["direction"]), "twist": r["twist"], "view_height": r["view_height"], "lens": r["lens"],
            "view_center": _p(r["view_center"], 2), "status": r["status"]}


def _shape(r, ver):
    return {"insert": _p(r["insert"]), "size": r["scale"], "rotation": math.degrees(r["rotation"]), "width": r["width_factor"], "oblique": math.degrees(r["oblique"]),
            "thickness": r["thickness"], "number": r["shape_no"] & 0xFFFF, "extrusion": _p(r["extrusion"]), "style": _ref(r["style"])}


def _underlay(r, ver):
    return {"extrusion": _p(r["extrusion"]), "insert": _p(r["insert"]), "rotation": r["rotation"], "scale": _p(r["scale"]), "flags": r["flags"], "contrast": r["contrast"],
            "fade": r["fade"], "boundary": [_p(p, 2) for p in r.get("boundary") or ()], "def": _ref(r["definition"])}


def _ltype(r, ver):
    return {"name": _s(r["name"]), "description": _s(r["description"]), "length": r["pattern_length"], "dashes": [(d["length"], d["shape_flag"]) for d in r.get("dashes") or ()]}


def _style(r, ver):
    return {"name": _s(r["name"]), "shapefile": bool(r["shapefile"]), "vertical": bool(r["vertical"]), "height": r["fixed_height"], "width": r["width_factor"],
            "oblique": math.degrees(r["oblique"]), "font": _s(r["font"]), "bigfont": _s(r["bigfont"])}


def _layer(r, ver):
    if ver < 2000:
        v = r["frozen"] | r["off"] << 1 | r["frozen_new"] << 2 | r["locked"] << 3 | 16 | 31 << 5
    else:
        v = r["values"]
    c = r["color"]
    col = _rgb({"aci": c["index"]}, c["rgb"]) if ver >= 2004 else {"aci": c["index"]}
    return {"name": _s(r["name"]), "frozen": bool(v & 1), "off": bool(v & 2), "new_frozen": bool(v & 4), "locked": bool(v & 8), "plot": bool(v & 16), "lineweight": v >> 5 & 31,
            "color": col, "ltype": _ref(r["ltype"])}


def _block_header(r, ver):
    return {"name": _s(r["name"]), "anonymous": bool(r["anonymous"]), "xref": bool(r["xref"]), "overlaid": bool(r["overlaid"]), "base": _p(r["base"])}


def _dimension(r, ver):
    return {"block": _ref(r["block"]), "extrusion": _p(r["extrusion"])}


FIELDS = {
    "TEXT": _text, "ATTRIB": _attrib, "ATTDEF": _attrib, "INSERT": _insert, "MINSERT": _insert, "ARC": _arc, "CIRCLE": _circle, "LINE": _line, "POINT": _point,
    "3DFACE": _face, "SOLID": _solid, "TRACE": _solid, "ELLIPSE": _ellipse, "RAY": _ray, "XLINE": _ray, "MTEXT": _mtext, "LWPOLYLINE": _lwpolyline,
    "VERTEX_2D": _vertex2d, "VERTEX_3D": _vertex, "VERTEX_MESH": _vertex, "VERTEX_PFACE": _vertex, "SPLINE": _spline, "HATCH": _hatch, "LEADER": _leader,
    "TOLERANCE": _tolerance, "MLINE": _mline, "IMAGE": _image, "WIPEOUT": _image, "VIEWPORT": _viewport, "SHAPE": _shape, "PDFUNDERLAY": _underlay,
    "DWFUNDERLAY": _underlay, "DGNUNDERLAY": _underlay, "LTYPE": _ltype, "STYLE": _style, "LAYER": _layer, "BLOCK_HEADER": _block_header,
    "BLOCK": lambda r, ver: {"name": _s(r["name"])},
    "POLYLINE_2D": lambda r, ver: {"flags": r["flags"], "elevation": r["elevation"], "extrusion": _p(r["extrusion"])},
    "POLYLINE_3D": lambda r, ver: {"flags": r["closed_flags"]},
    "VERTEX_PFACE_FACE": lambda r, ver: {"index": [r["i1"], r["i2"], r["i3"], r["i4"]]},
    "POLYLINE_PFACE": lambda r, ver: {"nverts": r["n_verts"], "nfaces": r["n_faces"]},
    "POLYLINE_MESH": lambda r, ver: {"flags": r["flags"], "curve": r["curve_type"], "m": r["m_count"], "n": r["n_count"]},
    "BLOCK_CONTROL": lambda r, ver: {"model": _ref(r["model_space"]), "paper": _ref(r["paper_space"])},
    "IMAGEDEF": lambda r, ver: {"pixels": _p(r["size"], 2), "path": _s(r["path"])},
    "LAYOUT": lambda r, ver: {"name": _s(r["name"]), "order": r["tab_order"], "block": _ref(r["block"])},
    "PDFDEFINITION": lambda r, ver: {"path": _s(r["filename"]), "name": _s(r["name"])},
}
FIELDS["DWFDEFINITION"] = FIELDS["DGNDEFINITION"] = FIELDS["PDFDEFINITION"]


def of_record(r: dict, ver: int, classes: dict):
    """None when the older reader has to look at the object."""
    from app.interchange import dwgread

    name, kind = r["_name"], r["type"]
    if r.get("_error") or name in ACIS:
        return None
    make = _dimension if name.startswith("DIMENSION_") else FIELDS.get(name)
    if make is None and dwgread.DECODE.get(name):
        return None
    o = dwgread.Obj()
    o.type, o.handle = kind, r["handle"]
    if name.startswith("DIMENSION_"):
        o.name = "DIMENSION"
    else:
        o.name = RENAMED.get(name) or dwgread.FIXED.get(kind) or (("CLASS_%d" % kind if kind not in classes else name) if kind >= 500 else "TYPE_%d" % kind)
    if r["_entity"]:
        o.entmode = r["entmode"]
        o.color = _color(r["color"], ver)
        o.invisible = bool(r["invisible"] & 1)
        o.layer = _ref(r["layer"])
        flag = r["ltype_flags"]
        o.ltype = _ref(r["ltype"]) if flag == 3 else {1: "BYBLOCK", 2: "CONTINUOUS"}.get(flag)
    o.owner = _ref(r["owner"]) if r.get("owner") else 0
    if make is not None:
        o.fields = make(r, ver)
    if r.get("graphics"):
        o.fields["graphics"] = r["graphics"]
    return o
