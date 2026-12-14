import collections
import math
import os
import struct

import ezdxf
from ezdxf.entities import MText
from ezdxf.proxygraphic import ProxyGraphic

from app.interchange import dwgread

DRAWN = {"LINE", "CIRCLE", "ARC", "POINT", "TEXT", "MTEXT", "INSERT", "MINSERT", "LWPOLYLINE", "ELLIPSE", "SOLID", "TRACE", "3DFACE", "RAY", "XLINE",
         "POLYLINE_2D", "POLYLINE_3D", "DIMENSION", "ATTDEF", "SPLINE", "HATCH", "POLYFACE", "POLYMESH", "LEADER", "TOLERANCE",
         "MLINE", "IMAGE", "WIPEOUT", "VIEWPORT", "REGION", "3DSOLID", "BODY", "PDFUNDERLAY", "DWFUNDERLAY", "DGNUNDERLAY", "SHAPE"}
PARTS = {"VERTEX_2D", "VERTEX_3D", "VERTEX_MESH", "VERTEX_PFACE", "VERTEX_PFACE_FACE", "SEQEND", "ATTRIB", "BLOCK", "ENDBLK"}
NOT_YET = {"OLEFRAME"}
SHX_MAX = 8_000_000
DXFVER = {13: "R2000", 14: "R2000", 2000: "R2000", 2004: "R2018", 2007: "R2018", 2010: "R2018", 2013: "R2013", 2018: "R2018"}
UNDERLAY_DEFS = {"PDFUNDERLAY": "PDFDEFINITION", "DWFUNDERLAY": "DWFDEFINITION", "DGNUNDERLAY": "DGNDEFINITION"}


def _attrs(o, ctx: dict) -> dict:
    a = {"layer": ctx["layers"].get(o.layer, "0")}
    lt = o.ltype if isinstance(o.ltype, str) else ctx["ltypes"].get(o.ltype)
    if lt:
        a["linetype"] = {"BYBLOCK": "ByBlock", "CONTINUOUS": "Continuous"}.get(lt.upper(), lt)
    st = ctx["styles"].get(o.fields.get("style"))
    if st and o.name in ("TEXT", "MTEXT", "ATTDEF", "ATTRIB"):
        a["style"] = st
    col = o.color
    if "true" in col:
        a["true_color"] = col["true"]
    aci = col.get("aci", 256)
    if 0 <= aci <= 257 and aci != 256:
        a["color"] = aci
    if o.invisible:
        a["invisible"] = 1
    return a


def _unique(name: str, used: set) -> str:
    base = name or "BLOCK"
    if base not in used:
        used.add(base)
        return base
    k = 1
    while "%s%d" % (base, k) in used:
        k += 1
    used.add("%s%d" % (base, k))
    return "%s%d" % (base, k)


def build(info: dict):
    objs = info["objects"]
    doc = ezdxf.new(DXFVER.get(info["version"], "R2018"), setup=False)
    m = info.get("measurement")
    doc.header["$MEASUREMENT"] = 1 if m == 1 else 0
    doc.header["$INSUNITS"] = {0: 1, 1: 4}.get(m, 0)
    hdr = info.get("header") or {}
    if 0 <= hdr.get("insunits", -1) <= 24:
        doc.header["$INSUNITS"] = hdr["insunits"]
    if hdr.get("ltscale", 0) > 0:
        doc.header["$LTSCALE"] = hdr["ltscale"]
    if "extmin" in hdr and "extmax" in hdr and all(abs(x) < 1e20 for x in hdr["extmin"] + hdr["extmax"]):
        doc.header["$EXTMIN"] = hdr["extmin"]
        doc.header["$EXTMAX"] = hdr["extmax"]
    ltypes = {}
    for h, o in sorted(objs.items()):
        if o.name != "LTYPE" or not o.fields.get("name") or o.fields.get("broken"):
            continue
        name = _name(o.fields["name"])
        ltypes[h] = name
        if name.upper() in ("BYLAYER", "BYBLOCK", "CONTINUOUS") or name in doc.linetypes:
            continue
        dashes = [d for d, _flag in o.fields.get("dashes", [])]
        if dashes:
            doc.linetypes.add(name, [sum(abs(d) for d in dashes)] + dashes, description=o.fields.get("description", ""))
        else:
            doc.linetypes.add(name, [0.0], description=o.fields.get("description", ""))
    styles = {}
    for h, o in sorted(objs.items()):
        if o.name != "STYLE" or not o.fields.get("name") or o.fields.get("broken") or o.fields.get("shapefile"):
            continue
        name = _name(o.fields["name"])
        styles[h] = name
        if name in doc.styles:
            continue
        doc.styles.add(name, font=o.fields.get("font") or "txt", dxfattribs={"height": o.fields.get("height", 0.0), "width": o.fields.get("width") or 1.0,
                                                                                  "oblique": o.fields.get("oblique", 0.0)})
    info["_ltypes"] = ltypes
    info["_styles"] = styles
    layers = {}
    for h, o in sorted(objs.items()):
        if o.name != "LAYER" or "name" not in o.fields:
            continue
        name = _name(o.fields["name"]) or "0"
        layers[h] = name
        col = o.fields.get("color") or {"aci": 7}
        aci = col.get("aci", 7)
        aci = aci if 1 <= aci <= 255 else 7
        if name in doc.layers:
            lay = doc.layers.get(name)
        else:
            lay = doc.layers.add(name)
        lay.dxf.color = -aci if o.fields.get("off") else aci
        if "true" in col:
            lay.dxf.true_color = col["true"]
        if o.fields.get("frozen"):
            lay.freeze()
        if o.fields.get("locked"):
            lay.lock()
        lt = ltypes.get(o.fields.get("ltype"))
        if lt:
            lay.dxf.linetype = lt
    ctrl = next((o for o in objs.values() if o.name == "BLOCK_CONTROL" and "model" in o.fields), None)
    model_h = ctrl.fields["model"] if ctrl else 0
    paper_h = ctrl.fields["paper"] if ctrl else 0
    headers = {h: o for h, o in objs.items() if o.name == "BLOCK_HEADER" and "name" in o.fields}
    for h, o in headers.items():
        low = o.fields["name"].lower()
        if not model_h and low == "*model_space":
            model_h = h
        if not paper_h and low == "*paper_space":
            paper_h = h
    used = {"*Model_Space", "*Paper_Space"}
    spaces = {model_h: doc.modelspace(), paper_h: doc.paperspace()}
    names = {}
    skipped = collections.Counter()
    layouts = 0
    defs = {}
    titles = {o.fields["block"]: _name(o.fields.get("name")) for o in objs.values() if o.name == "LAYOUT" and o.fields.get("block") and o.fields.get("name")}
    first = titles.get(paper_h)
    if first and first not in doc.layouts.names():
        doc.layouts.rename(doc.paperspace().name, first)
    for h, o in sorted(headers.items()):
        if h in spaces:
            continue
        nm = _name(o.fields["name"]) or "BLOCK"
        if nm.lower().startswith("*paper_space"):
            layouts += 1
            lay = doc.layouts.new(_unique(titles.get(h) or "Layout%d" % (layouts + 1), set(doc.layouts.names())))
            spaces[h] = lay
            continue
        if o.fields.get("xref"):
            skipped["external reference " + nm] += 1
        safe = _unique(nm if not nm.startswith("*") else "*" + nm[1:2].upper() + str(h), used)
        names[h] = safe
        spaces[h] = doc.blocks.new(safe, base_point=o.fields.get("base", (0, 0, 0)))
    owned = collections.defaultdict(list)
    for h, o in sorted(objs.items()):
        if o.name in DRAWN or o.name in PARTS:
            owned[o.owner].append(o)
    placed = 0
    notes = collections.Counter()
    ctx = {"layers": layers, "ltypes": ltypes, "styles": styles, "objs": objs, "defs": defs, "notes": notes, "source_dir": info.get("source_dir")}
    class_entities = {c["dxf"] for c in info.get("classes", {}).values() if c.get("entity")}
    for h, o in sorted(objs.items()):
        if o.name not in DRAWN:
            if o.name in NOT_YET or o.name in class_entities:
                space = spaces.get(model_h if o.entmode == 2 else paper_h if o.entmode == 1 else o.owner)
                if space is not None and o.fields.get("graphics") and _proxy(space, o, doc, layers):
                    placed += 1
                    continue
                skipped[o.name] += 1
            continue
        if o.fields.get("broken"):
            skipped[o.name + " (unreadable)"] += 1
            continue
        if o.entmode == 2:
            space = spaces.get(model_h)
        elif o.entmode == 1:
            space = spaces.get(paper_h)
        else:
            space = spaces.get(o.owner)
        if space is None:
            continue
        try:
            if _add(space, o, ctx, names, owned):
                placed += 1
        except (ValueError, TypeError, ezdxf.DXFError) as err:
            skipped["%s (%s)" % (o.name, str(err)[:40])] += 1
    lines = [msg if n == 1 else "%s (%d times)" % (msg, n) for msg, n in notes.items()]
    return doc, {"placed": placed, "skipped": dict(skipped), "layers": len(layers), "blocks": len(names), "notes": lines}


def _add(space, o, layers: dict, names: dict, owned: dict) -> bool:
    f = o.fields
    a = _attrs(o, layers)
    n = o.name
    if n == "LINE":
        space.add_line(f["start"], f["end"], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n == "CIRCLE":
        space.add_circle(f["center"], f["radius"], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n == "ARC":
        space.add_arc(f["center"], f["radius"], f["start"], f["end"], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n == "POINT":
        space.add_point(f["location"], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n == "TEXT":
        space.add_text(_clean(f["text"]), dxfattribs={**a, **_text_attrs(f)})
    elif n == "ATTDEF":
        if not f.get("tag") and not f.get("multiline"):
            return False
        ad = space.add_attdef(_tag(f.get("tag")), f["insert"], text=_attr_text(f), dxfattribs={**a, **_text_attrs(f), "prompt": _clean(f.get("prompt", ""))})
        _multiline(ad, f)
    elif n == "MTEXT":
        x = f["xdir"]
        space.add_mtext(_clean(f["text"], "\\P"), dxfattribs={**a, "insert": f["insert"], "char_height": f["height"] or 1.0,
                        "width": f["width"], "attachment_point": f["attach"] if 1 <= f["attach"] <= 9 else 1, "text_direction": x, "extrusion": f["extrusion"]})
    elif n in ("INSERT", "MINSERT"):
        name = names.get(f.get("block"))
        if not name:
            return False
        sx, sy, sz = f["scale"]
        ins = space.add_blockref(name, f["insert"], dxfattribs={**a, "xscale": sx, "yscale": sy, "zscale": sz, "rotation": f["rotation"], "extrusion": f["extrusion"]})
        if n == "MINSERT":
            ins.dxf.column_count = max(1, f.get("cols", 1))
            ins.dxf.row_count = max(1, f.get("rows", 1))
            ins.dxf.column_spacing = f.get("colsp", 0.0)
            ins.dxf.row_spacing = f.get("rowsp", 0.0)
        for at in owned.get(o.handle, []):
            if at.name == "ATTRIB" and not at.fields.get("broken") and (at.fields.get("tag") or at.fields.get("multiline")):
                ae = ins.add_attrib(_tag(at.fields.get("tag")), _attr_text(at.fields), at.fields["insert"], dxfattribs={**_attrs(at, layers), **_text_attrs(at.fields)})
                _multiline(ae, at.fields)
    elif n == "LWPOLYLINE":
        pts = f["points"]
        bul = f["bulges"] + [0.0] * (len(pts) - len(f["bulges"]))
        wid = f["widths"] + [(f["constwidth"], f["constwidth"])] * (len(pts) - len(f["widths"]))
        rows = [(p[0], p[1], w[0], w[1], b) for p, w, b in zip(pts, wid, bul)]
        if not rows:
            return False
        space.add_lwpolyline(rows, format="xyseb", close=f["closed"], dxfattribs={**a, "elevation": f["elevation"], "extrusion": f["extrusion"]})
    elif n == "POLYLINE_2D":
        vs = [v for v in owned.get(o.handle, []) if v.name == "VERTEX_2D" and not v.fields.get("broken")]
        if not vs:
            return False
        z = f["elevation"]
        pl = space.add_polyline2d([], dxfattribs={**a, "elevation": (0, 0, z), "extrusion": f["extrusion"]}, close=bool(f["flags"] & 1))
        pl.append_formatted_vertices([(v.fields["point"][0], v.fields["point"][1], v.fields["sw"], v.fields["ew"], v.fields["bulge"]) for v in vs], format="xyseb")
    elif n == "POLYLINE_3D":
        vs = [v for v in owned.get(o.handle, []) if v.name == "VERTEX_3D" and not v.fields.get("broken")]
        if not vs:
            return False
        space.add_polyline3d([v.fields["point"] for v in vs], dxfattribs=a, close=bool(f["flags"] & 1))
    elif n == "ELLIPSE":
        ratio = min(max(f["ratio"], 1e-6), 1.0)
        space.add_ellipse(f["center"], f["major"], ratio, f["start"], f["end"], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n in ("SOLID", "TRACE"):
        p = f["points"]
        (space.add_solid if n == "SOLID" else space.add_trace)([p[0], p[1], p[2], p[3]], dxfattribs={**a, "extrusion": f["extrusion"]})
    elif n == "3DFACE":
        space.add_3dface(f["points"], dxfattribs={**a, "invisible_edges": f.get("invis", 0)})
    elif n == "SPLINE":
        if f["control"]:
            sp = space.add_spline(dxfattribs={**a, "degree": f["degree"]})
            sp.control_points = f["control"]
            sp.knots = f["knots"]
            if f["weights"]:
                sp.weights = f["weights"]
            sp.closed = f["closed"]
        elif len(f["fit"]) >= 2:
            sp = space.add_spline(f["fit"], dxfattribs={**a, "degree": f["degree"] or 3})
            if "start_tangent" in f and any(f["start_tangent"]):
                sp.dxf.start_tangent = f["start_tangent"]
            if "end_tangent" in f and any(f["end_tangent"]):
                sp.dxf.end_tangent = f["end_tangent"]
        else:
            return False
    elif n == "HATCH":
        _hatch(space, f, a)
    elif n == "POLYFACE":
        kids = [v for v in owned.get(o.handle, []) if not v.fields.get("broken")]
        pts = [v.fields["point"] for v in kids if v.name == "VERTEX_PFACE"]
        faces = []
        for v in kids:
            if v.name == "VERTEX_PFACE_FACE":
                idx = [abs(i) for i in v.fields["index"] if i]
                if len(idx) >= 3 and all(i <= len(pts) for i in idx):
                    faces.append([pts[i - 1] for i in idx])
        if not faces:
            return False
        pf = space.add_polyface(dxfattribs=a)
        pf.append_faces(faces)
    elif n == "POLYMESH":
        pts = [v.fields["point"] for v in owned.get(o.handle, []) if v.name == "VERTEX_MESH" and not v.fields.get("broken")]
        m, k = f["m"], f["n"]
        if m < 2 or k < 2 or len(pts) != m * k:
            return False
        pm = space.add_polymesh(size=(m, k), dxfattribs={**a, "flags": 16 | (f["flags"] & 33)})
        for i in range(m):
            for j in range(k):
                pm.set_mesh_vertex((i, j), pts[i * k + j])
    elif n == "LEADER":
        if len(f["points"]) < 2:
            return False
        space.add_leader(f["points"], dxfattribs={**a, "has_arrowhead": int(f["arrow"])})
    elif n == "MLINE":
        verts = f["verts"]
        if len(verts) < 2:
            return False
        for k in range(f["nlines"]):
            pts = []
            for p, _d, m, lines in verts:
                off = lines[k][0] if k < len(lines) and lines[k] else 0.0
                pts.append((p[0] + m[0] * off, p[1] + m[1] * off, p[2] + m[2] * off))
            space.add_polyline3d(pts, dxfattribs=a, close=f["closed"])
    elif n in ("IMAGE", "WIPEOUT"):
        if n == "IMAGE":
            d = layers["objs"].get(f.get("def"))
            if d is None or d.name != "IMAGEDEF" or not d.fields.get("path"):
                return False
            key = f["def"]
            if key not in layers["defs"]:
                layers["defs"][key] = space.doc.add_image_def(_clean(d.fields["path"]), d.fields.get("pixels") or f["size"])
            e = space.add_image(layers["defs"][key], f["insert"], (1, 1), dxfattribs=a)
        else:
            e = space.new_entity("WIPEOUT", dxfattribs=a)
        e.dxf.insert = f["insert"]
        e.dxf.u_pixel = f["u"]
        e.dxf.v_pixel = f["v"]
        e.dxf.image_size = f["size"]
        e.dxf.flags = f["display"]
        e.dxf.clipping = int(f["clipping"])
        e.dxf.clipping_boundary_type = f["clip_type"] if f["clip_type"] in (1, 2) else 1
        if len(f["boundary"]) >= 2:
            e.boundary_path = f["boundary"]
    elif n == "VIEWPORT":
        if f["width"] <= 0 or f["height"] <= 0 or not hasattr(space, "add_viewport"):
            return False
        vp = space.add_viewport(f["center"], (f["width"], f["height"]), f["view_center"], f["view_height"] or 1.0, dxfattribs=a)
        vp.dxf.view_target_point = f["target"]
        vp.dxf.view_direction_vector = f["direction"]
        vp.dxf.view_twist_angle = math.degrees(f["twist"])
        vp.dxf.status = 1
    elif n == "TOLERANCE":
        space.new_entity("TOLERANCE", dxfattribs={**a, "content": _clean(f["text"], "^J"), "insert": f["insert"], "x_axis_vector": f["xdir"], "extrusion": f["extrusion"]})
    elif n in ("RAY", "XLINE"):
        (space.add_ray if n == "RAY" else space.add_xline)(f["start"], f["vector"], dxfattribs=a)
    elif n == "DIMENSION":
        name = names.get(f.get("block"))
        if not name:
            return False
        space.add_blockref(name, (0, 0, 0), dxfattribs=a)
    elif n in ("REGION", "3DSOLID", "BODY"):
        return _acis(space, o, a, layers)
    elif n in UNDERLAY_DEFS:
        return _underlay(space, o, a, layers)
    elif n == "SHAPE":
        return _shape(space, o, a, layers)
    else:
        return False
    return True


def _proxy(space, o, doc, layers: dict) -> bool:
    try:
        ves = list(ProxyGraphic(o.fields["graphics"], doc).virtual_entities())
    except Exception:
        return False
    layer = layers.get(o.layer, "0")
    n = 0
    for ve in ves:
        if ve.dxf.get("layer", "0") == "0":
            ve.dxf.layer = layer
        if ve.dxftype() in ("TEXT", "MTEXT", "ATTRIB") and isinstance(getattr(ve.dxf, "text", None), str):
            ve.dxf.text = _clean(ve.dxf.text)
        try:
            space.add_entity(ve)
            n += 1
        except Exception:
            continue
    return n > 0


def _acis(space, o, a: dict, ctx: dict) -> bool:
    f = o.fields
    binary = space.doc.dxfversion >= "AC1027"
    data = f.get("sab") if binary else f.get("sat")
    if not data:
        return bool(f.get("graphics")) and _proxy(space, o, space.doc, ctx["layers"])
    e = space.new_entity(o.name, dxfattribs=a)
    if binary:
        e.sab = data
    else:
        e.sat = data
    return True


def _underlay(space, o, a: dict, ctx: dict) -> bool:
    f = o.fields
    d = ctx["objs"].get(f.get("def"))
    if d is None or d.name != UNDERLAY_DEFS[o.name] or not d.fields.get("path"):
        return False
    key = f["def"]
    if key not in ctx["defs"]:
        ctx["defs"][key] = space.doc.add_underlay_def(_clean(d.fields["path"]), fmt=o.name[:3].lower(), name=_clean(d.fields.get("name") or "1"))
    sx, sy, sz = f["scale"]
    u = space.add_underlay(ctx["defs"][key], insert=f["insert"], scale=(sx or 1.0, sy or 1.0, sz or 1.0), rotation=math.degrees(f["rotation"]),
                           dxfattribs={**a, "extrusion": f["extrusion"]})
    u.dxf.flags = f["flags"]
    u.dxf.contrast = min(max(f["contrast"], 20), 100)
    u.dxf.fade = min(max(f["fade"], 0), 80)
    if len(f["boundary"]) >= 2:
        u.boundary_path = f["boundary"]
    return True


def _attr_text(f: dict) -> str:
    m = f.get("mtext")
    if f.get("multiline") and m and not f.get("text"):
        return _clean(m["text"].replace("\\P", " "))
    return _clean(f["text"])


def _multiline(att, f: dict) -> None:
    m = f.get("mtext")
    if not f.get("multiline") or not m or att.doc is None or att.doc.dxfversion < "AC1032":
        return
    mt = MText.new(dxfattribs={"insert": m["insert"], "char_height": m["height"] or 1.0, "width": m["width"], "extrusion": m["extrusion"],
                               "attachment_point": m["attach"] if 1 <= m["attach"] <= 9 else 1, "text_direction": m["xdir"],
                               "style": att.dxf.get("style", "Standard")}, doc=att.doc)
    mt.text = _clean(m["text"], "\\P")
    att.set_mtext(mt, graphic_properties=False)


def _shape(space, o, a: dict, ctx: dict) -> bool:
    f = o.fields
    st = ctx["objs"].get(f.get("style"))
    font = st.fields.get("font", "") if st is not None and st.name == "STYLE" else ""
    leaf = font.replace("\\", "/").rsplit("/", 1)[-1] or "(no shape file)"
    key = ("shx", font)
    if key not in ctx["defs"]:
        path = _shx_file(font, ctx.get("source_dir"))
        ctx["defs"][key] = _shx_names(path) if path else None
        if font and space.doc.styles.find_shx(font) is None:
            space.doc.styles.add_shx(font)
    names = ctx["defs"][key]
    num = f["number"]
    name = names.get(num) if names else None
    if name is None:
        name = "SHAPE%d" % num
        if names is None:
            ctx["notes"]["SHAPE kept without its shape file %s, which was not found next to the drawing; it is not shown" % leaf] += 1
        else:
            ctx["notes"]["SHAPE kept, but shape number %d is not in %s; it is not shown" % (num, leaf)] += 1
    space.add_shape(name, f["insert"], f["size"] or 1.0, dxfattribs={**a, "rotation": f["rotation"], "xscale": f["width"] or 1.0,
                                                                      "oblique": f["oblique"], "thickness": f["thickness"], "extrusion": f["extrusion"]})
    return True


def _shx_file(font: str, base) -> str | None:
    if not font:
        return None
    if os.path.isfile(font):
        return font
    leaf = font.replace("\\", "/").rsplit("/", 1)[-1]
    if not os.path.splitext(leaf)[1]:
        leaf += ".shx"
    if not base or not os.path.isdir(base):
        return None
    low = leaf.lower()
    for name in os.listdir(base):
        if name.lower() == low and os.path.isfile(os.path.join(base, name)):
            return os.path.join(base, name)
    return None


def _shx_names(path: str) -> dict:
    try:
        with open(path, "rb") as fh:
            data = fh.read(SHX_MAX)
        k = data.find(b"\x1a")
        if not data.startswith(b"AutoCAD-86 shapes") or k < 0:
            return {}
        p = k + 1
        _first, _last, count = struct.unpack_from("<HHH", data, p)
        p += 6
        index = [struct.unpack_from("<HH", data, p + 4 * i) for i in range(count)]
        p += 4 * count
        out = {}
        for num, size in index:
            name = data[p:p + size].split(b"\0", 1)[0].decode("cp1252", "replace").strip()
            p += size
            if name:
                out[num] = name
        return out
    except (OSError, struct.error):
        return {}


def _hatch(space, f: dict, a: dict) -> None:
    h =space.add_hatch(dxfattribs={**a, "elevation": (0, 0, f["elevation"]), "extrusion": f["extrusion"], "hatch_style": f["style"] if 0 <= f["style"] <= 2 else 0})
    for p in f["paths"]:
        if "poly" in p:
            h.paths.add_polyline_path(p["poly"], is_closed=p["closed"], flags=p["flag"])
            continue
        ep = h.paths.add_edge_path(flags=p["flag"])
        for e in p["edges"]:
            if e[0] == "line":
                ep.add_line(e[1], e[2])
            elif e[0] == "arc":
                ep.add_arc(e[1], e[2], math.degrees(e[3]), math.degrees(e[4]), e[5])
            elif e[0] == "ellipse":
                ep.add_ellipse(e[1], e[2], e[3], math.degrees(e[4]), math.degrees(e[5]), e[6])
            elif e[0] == "spline":
                ep.add_spline(control_points=e[5], knot_values=e[4], weights=e[6] or None, degree=e[1], periodic=int(e[3]))
    pat = f["pattern"]
    if f["solid"]:
        h.set_solid_fill(color=a.get("color", 256) if a.get("color", 256) != 256 else 256, style=f["style"] if 0 <= f["style"] <= 2 else 0)
    else:
        lines = [(math.degrees(ang), base, off, dashes) for ang, base, off, dashes in pat.get("lines", [])]
        h.dxf.solid_fill = 0
        h.dxf.pattern_name = f["pattern_name"] or "USER"
        h.dxf.pattern_type = f["ptype"] if 0 <= f["ptype"] <= 2 else 1
        h.dxf.pattern_angle = math.degrees(pat.get("angle", 0.0))
        h.dxf.pattern_scale = pat.get("scale", 1.0) or 1.0
        h.dxf.pattern_double = int(pat.get("double", False))
        if lines:
            h.set_pattern_definition(lines)


def _name(s) -> str:
    s = _clean(s or "").strip()
    head = "*" if s.startswith("*") else ""
    return (head + "".join(ch for ch in s[len(head):] if ch not in '<>/\\":;?*|=`').strip())[:255]


def _tag(s) -> str:
    t = _clean(s or "").replace(" ", "_")
    return t or "ATTRIBUTE"


def _clean(s: str, newline: str = " ") -> str:
    s = s.replace("^", "^ ").replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
    return "".join(ch if ch >= " " or ch == "\t" else " " for ch in s)


def _text_attrs(f: dict) -> dict:
    out = {"insert": f["insert"], "height": f["height"] or 1.0, "rotation": f["rotation"], "width": f["width"] or 1.0, "oblique": f["oblique"],
           "halign": f["halign"] if 0 <= f["halign"] <= 5 else 0, "valign": f["valign"] if 0 <= f["valign"] <= 3 else 0, "extrusion": f["extrusion"]}
    if out["halign"] or out["valign"]:
        out["align_point"] = f["align"]
    if f.get("gen"):
        out["text_generation_flag"] = f["gen"]
    return out


def to_dxf(path: str, out: str) -> dict:
    info = dwgread.read(path)
    info["source_dir"] = os.path.dirname(os.path.abspath(path))
    try:
        doc, stats = build(info)
        doc.saveas(out)
    except (ValueError, TypeError, KeyError, AssertionError, ezdxf.DXFError) as err:
        raise dwgread.DwgUnsupported("The DWG could not be turned into a drawing (%s)." % str(err)[:60])
    stats["version"] = info["version"]
    stats["unreadable"] = info["unreadable"]
    return stats
