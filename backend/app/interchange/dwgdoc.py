import collections
import contextlib
import math
import os
import struct

import ezdxf
from ezdxf.entities import MText
from ezdxf.proxygraphic import ProxyGraphic

from app.doc import scene_objs
from app.interchange import dwgfast, dwgfit, dwgkept, dwgplain, dwgraw, dwgread, dxfobjs, mtextcolumns, sheetfile
from app.interchange.dxfcommon import _u_escapes
from app.text import linepattern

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
    free = ctx.get("free")
    if free is not None and o.handle and free(o.handle):
        a["handle"] = "%X" % o.handle
        ctx["kept"].add(a["handle"])
    return a


def _unique(name: str, used: set) -> str:
    """`used` holds folded names: two names that differ in case only are the same name in a drawing."""
    base = name or "BLOCK"
    if base.casefold() not in used:
        used.add(base.casefold())
        return base
    k = 1
    while ("%s%d" % (base, k)).casefold() in used:
        k += 1
    used.add(("%s%d" % (base, k)).casefold())
    return "%s%d" % (base, k)


@contextlib.contextmanager
def _spared(notes, kind: str, name: str):
    """One part that cannot be read does not stop the file; the notes name it."""
    try:
        yield
    except Exception as err:
        notes['%s "%s" could not be read and was left out (%s)' % (kind, str(name)[:60], str(err)[:60])] += 1


def _layer_look(lay, f: dict, ltypes: dict) -> None:
    col = f.get("color") or {"aci": 7}
    aci = col.get("aci", 7)
    aci = aci if 1 <= aci <= 255 else 7
    lay.dxf.color = -aci if f.get("off") else aci
    if "true" in col:
        lay.dxf.true_color = col["true"]
    if f.get("frozen"):
        lay.freeze()
    if f.get("locked"):
        lay.lock()
    if f.get("new_frozen"):
        lay.dxf.flags = int(lay.dxf.flags) | 2
    lay.dxf.plot = 1 if f.get("plot", True) else 0
    lw = f.get("lineweight", 31)
    lay.dxf.lineweight = LWEIGHTS[lw] if lw < len(LWEIGHTS) else -3
    lt = ltypes.get(f.get("ltype"))
    if lt:
        lay.dxf.linetype = lt


def _rehandle(doc, e, h: int, ctx: dict) -> None:
    free = ctx.get("free")
    if free is None or not free(h):
        return
    _move(doc, e, h)


def _move(doc, e, h: int) -> bool:
    k = "%X" % h
    if not h or k in doc.entitydb or e is None:
        return False
    del doc.entitydb[e.dxf.handle]
    e.dxf.handle = k
    doc.entitydb[k] = e
    return True


def _style_handle(doc, o, name) -> str:
    st = doc.styles.get(name) if name else doc.styles.find_shx(o.fields["font"]) if o is not None and o.name == "STYLE" and o.fields.get("font") else None
    return st.dxf.handle if st is not None else ""


def _move_block(doc, layout, rec) -> None:
    if not rec:
        return
    br = layout.block_record
    if _move(doc, br, rec.get("handle", 0)):
        for sub in (br.block, br.endblk):
            if sub is not None:
                sub.dxf.owner = br.dxf.handle
    _move(doc, br.block, _ref(rec.get("block_entity")))
    _move(doc, br.endblk, _ref(rec.get("endblk_entity")))


def _reference(layout, o, rec: dict, name: str, skipped) -> None:
    block, row = layout.block, layout.block_record.dxf
    if rec.get("description"):
        block.dxf.description = _name(rec["description"])
    if "insunits" in rec and layout.doc.dxfversion >= "AC1021":
        row.units, row.explode, row.scale = int(rec["insunits"] or 0), int(rec.get("explodable", 1)), int(rec.get("block_scaling") or 0)
    if not o.fields.get("xref") and not o.fields.get("overlaid"):
        return
    path = str(rec.get("xref_path") or "")
    block.dxf.flags = int(block.dxf.get("flags", 0)) | 4 | (8 if o.fields.get("overlaid") else 0)
    block.dxf.xref_path = path
    if not path:
        skipped["path of the external reference " + name] += 1


def _dimstyles(doc, recs: dict, ver: int,styles: dict, ltypes: dict, names: dict) -> dict:
    from ezdxf.entities.dimstyle import acdb_dimstyle

    out = {}
    blocks = lambda v: names.get(_ref(v), "")
    for h, r in sorted(recs.items()):
        if r.get("_name") != "DIMSTYLE" or not r.get("name"):
            continue
        name = _name(r["name"])
        out[h] = name
        try:
            ds = doc.dimstyles.get(name) if name in doc.dimstyles else doc.dimstyles.add(name)
        except (ValueError, ezdxf.DXFError):
            continue
        if ds.dxf.handle != "%X" % h and name not in ("Standard",):
            _move(doc, ds, h)
        for k, v in r.items():
            a = acdb_dimstyle.attribs.get(k)
            if not k.startswith("dim") or a is None or a.code <= 0 or isinstance(v, dict):
                if k in ("dimclrd", "dimclre", "dimclrt", "dimtfillclr") and isinstance(v, dict):
                    ds.dxf.set(k, _aci(v))
                continue
            try:
                ds.dxf.set(k, math.degrees(v) if k == "dimjogang" else v)
            except (ValueError, TypeError, ezdxf.DXFError):
                continue
        if ver >= 2000 and "dimfit" in r:
            ds.dxf.dimatfit = int(r["dimfit"])
        st = styles.get(_ref(r.get("dimtxsty")))
        if st and st in doc.styles:
            ds.dxf.dimtxsty_handle = doc.styles.get(st).dxf.handle
        for key, attr in (("dimblk_h", "dimblk"), ("dimblk1_h", "dimblk1"), ("dimblk2_h", "dimblk2"), ("dimldrblk", "dimldrblk")):
            b = blocks(r.get(key))
            if b and b in doc.blocks:
                ds.dxf.set(attr + "_handle", doc.blocks.get(b).block_record_handle)
        for key in ("dimltype", "dimltex1", "dimltex2"):
            lt = ltypes.get(_ref(r.get(key)))
            if lt and lt in doc.linetypes:
                ds.dxf.set(key + "_handle", doc.linetypes.get(lt).dxf.handle)
    return out


def _vport_attrs(r: dict) -> dict:
    h = float(r.get("height", 1.0)) or 1.0
    mode = (1 if r.get("vm_1") else 0) | (2 if r.get("vm_2") else 0) | (4 if r.get("vm_4") else 0) | (8 if r.get("ucsfollow") else 0)
    mode |= 0 if r.get("vm_16_off", 1) else 16
    a = {"flags": 0, "lower_left": tuple(r.get("lower_left", (0, 0)))[:2], "upper_right": tuple(r.get("upper_right", (1, 1)))[:2],
         "center": tuple(r.get("center", (0, 0)))[:2], "snap_base": tuple(r.get("snap_base", (0, 0)))[:2],
         "snap_spacing": tuple(r.get("snap_spacing", (0.5, 0.5)))[:2], "grid_spacing": tuple(r.get("grid_spacing", (0.5, 0.5)))[:2],
         "direction": r.get("direction", (0, 0, 1)), "target": r.get("target", (0, 0, 0)), "height": h,
         "aspect_ratio": float(r.get("aspect", h)) / h, "focal_length": r.get("lens_length", 50.0), "front_clipping": r.get("front_clip", 0.0),
         "back_clipping": r.get("back_clip", 0.0), "snap_rotation": math.degrees(r.get("snap_rotation", 0.0)),
         "view_twist": math.degrees(r.get("twist", 0.0)), "view_mode": mode, "circle_sides": r.get("circle_zoom", 1000),
         "fast_zoom": r.get("fast_zoom", 1), "ucs_icon": (1 if r.get("ucsicon_1") else 0) | (2 if r.get("ucsicon_2") else 0),
         "snap_on": r.get("snap_on", 0), "grid_on": r.get("grid_on", 0), "snap_style": r.get("snap_style", 0), "snap_isopair": r.get("snap_isopair", 0)}
    a.update(render_mode=r.get("render_mode", 0), ucs_vp=r.get("ucs_per_viewport", 1), ucs_origin=r.get("ucs_origin", (0, 0, 0)),
             ucs_xaxis=r.get("ucs_x", (1, 0, 0)), ucs_yaxis=r.get("ucs_y", (0, 1, 0)), elevation=r.get("ucs_elevation", 0.0),
             ucs_ortho_type=r.get("ucs_ortho_type", 0))
    if "grid_flags" in r:
        from ezdxf.colors import aci2rgb

        a.update(unknown1=r["grid_flags"], major_grid_lines=r.get("grid_major", 5), default_lighting_on=r.get("use_default_lights", 1),
                 default_lighting_type=r.get("default_lighting_type", 1), brightness=r.get("brightness", 0.0), contrast=r.get("contrast", 0.0))
        amb = r.get("ambient_color") or {}
        rgb = int(amb.get("rgb", 0)) & 0xFFFFFFFF
        if rgb >> 24 == 0xC2:
            c = ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF)
            pal = {i: tuple(aci2rgb(i)) for i in range(1, 250)}
            pal.update({250 + k: (g, g, g) for k, g in enumerate((0x33, 0x50, 0x69, 0x82, 0xBE, 0xFF))})
            aci = min(pal, key=lambda i: sum((p - q) ** 2 for p, q in zip(pal[i], c)))
            a.update(ambient_color_aci=aci, ambient_true_color=rgb & 0xFFFFFF)
        elif rgb >> 24 == 0xC3:
            a["ambient_color_aci"] = rgb & 0xFF
    return a


def _tables_extra(doc, recs: dict) -> dict:
    moved = {}
    active = list(doc.viewports.get_config("*Active")) if "*Active" in doc.viewports else []
    for h, r in sorted(recs.items()):
        n = r.get("_name")
        name = _name(r.get("name") or "")
        if not name or n not in ("APPID", "VIEW", "VPORT", "UCS"):
            continue
        try:
            if n == "VPORT":
                a = _vport_attrs(r)
                if name.upper() == "*ACTIVE" and active:
                    vp = active.pop(0)
                    vp.dxf.name = "*Active"
                    for k, v in a.items():
                        if vp.dxf.is_supported(k):
                            vp.dxf.set(k, v)
                else:
                    vp = doc.viewports.add("*Active" if name.upper() == "*ACTIVE" else name,
                                           dxfattribs={k: v for k, v in a.items() if k not in ("ambient_true_color",)})
                    if "ambient_true_color" in a and vp.dxf.is_supported("ambient_true_color"):
                        vp.dxf.ambient_true_color = a["ambient_true_color"]
                if vp.dxf.handle == "%X" % h or _move(doc, vp, h):
                    moved[h] = vp.dxf.handle
            elif n == "UCS" and name not in doc.ucs:
                u = doc.ucs.add(name, dxfattribs={"origin": r.get("origin", (0, 0, 0)), "xaxis": r.get("x_dir", (1, 0, 0)),
                                                  "yaxis": r.get("y_dir", (0, 1, 0))})
                _move(doc, u, h)
                moved[h] = u.dxf.handle
            elif n == "APPID" and name not in doc.appids:
                _move(doc, doc.appids.add(name), h)
            elif n == "VIEW" and name not in doc.views:
                mode = (1 if r.get("vm_1") else 0) | (2 if r.get("vm_2") else 0) | (4 if r.get("vm_4") else 0) | (0 if r.get("vm_16_off", 1) else 16)
                c = tuple(r.get("center", (0.0, 0.0)))[:2]
                a = {"height": r.get("height", 1.0), "width": r.get("width", 1.0), "center": c, "direction": r.get("direction", (0, 0, 1)),
                     "target": r.get("target", (0, 0, 0)), "focal_length": r.get("lens_length", 50.0), "front_clipping": r.get("front_clip", 0.0),
                     "back_clipping": r.get("back_clip", 0.0), "view_twist": math.degrees(r.get("twist", 0.0)), "view_mode": mode,
                     "render_mode": r.get("render_mode", 0), "ucs": r.get("associated_ucs", 0), "flags": 0}
                if r.get("associated_ucs"):
                    a.update(ucs_origin=r.get("ucs_origin", (0, 0, 0)), ucs_xaxis=r.get("ucs_x", (1, 0, 0)), ucs_yaxis=r.get("ucs_y", (0, 1, 0)),
                             ucs_ortho_type=r.get("ucs_ortho_view_type", 0), elevation=r.get("ucs_elevation", 0.0))
                if "camera_plottable" in r:
                    a["camera_plottable"] = r["camera_plottable"]
                _move(doc, doc.views.add(name, dxfattribs=a), h)
        except (ValueError, TypeError, ezdxf.DXFError):
            continue
    return moved


def _records(info: dict) -> dict:
    return info.get("records") or {}


def _targets(doc, objs: dict, recs: dict, layers: dict, ltypes: dict, styles: dict, names: dict, spaces: dict) -> dict:
    t = {}
    for h, name in layers.items():
        if name in doc.layers:
            t[h] = doc.layers.get(name).dxf.handle
    for h, name in ltypes.items():
        if name in doc.linetypes:
            t[h] = doc.linetypes.get(name).dxf.handle
    for h, name in styles.items():
        if name in doc.styles:
            t[h] = doc.styles.get(name).dxf.handle
    for h, name in names.items():
        if name in doc.blocks:
            t[h] = doc.blocks.get(name).block_record_handle
    for h, sp in spaces.items():
        t[h] = sp.block_record_handle
        lay = getattr(sp, "dxf_layout", None)
        if lay is not None:
            for lh, o in objs.items():
                if o.name == "LAYOUT" and o.fields.get("block") == h:
                    t[lh] = lay.dxf.handle
    heads = {"BLOCK_CONTROL": "block_records", "LAYER_CONTROL": "layers", "STYLE_CONTROL": "styles", "LTYPE_CONTROL": "linetypes",
             "VIEW_CONTROL": "views", "UCS_CONTROL": "ucs", "VPORT_CONTROL": "viewports", "APPID_CONTROL": "appids", "DIMSTYLE_CONTROL": "dimstyles"}
    for h, r in recs.items():
        n = r.get("_name")
        if n in heads:
            head = getattr(getattr(doc, heads[n], None), "head", None)
            if head is not None:
                t[h] = head.dxf.handle
        elif n in ("VIEW", "APPID") and _name(r.get("name") or "") in getattr(doc, "views" if n == "VIEW" else "appids"):
            t[h] = getattr(doc, "views" if n == "VIEW" else "appids").get(_name(r["name"])).dxf.handle
        elif n == "DIMSTYLE" and str(r.get("name", "")) in doc.dimstyles:
            t[h] = doc.dimstyles.get(str(r["name"])).dxf.handle
        elif n == "LTYPE" and h not in t:
            nm = str(r.get("name", "")).upper()
            for key in ("ByLayer", "ByBlock", "Continuous"):
                if nm == key.upper() and key in doc.linetypes:
                    t[h] = doc.linetypes.get(key).dxf.handle
    return t


def units_of(hv: dict, measurement) -> tuple:
    ins = hv.get("INSUNITS")
    lunits = hv.get("LUNITS")
    if isinstance(ins, int) and 0 <= ins <= 24:
        meas = measurement if measurement in (0, 1) else (1 if ins in (4, 5, 6, 7, 14) else 0)
        return ins, meas, "header"
    if lunits in (3, 4):
        return 1, 0 if measurement is None else measurement, "lunits"
    if measurement in (0, 1):
        return {0: 1, 1: 4}[measurement], measurement, "measurement"
    return 0, 0, ""


def _header_units(doc, info: dict, recs: dict) -> None:
    from app.interchange.dwgcodec import header as hcodec

    objs = info.get("objects") or {}
    hv = dict(info.get("vars") or {})
    old = info.get("header") or {}
    if not hv:
        if 0 <= old.get("insunits", -1) <= 24:
            hv["INSUNITS"] = old["insunits"]
        if old.get("ltscale", 0) > 0:
            hv["LTSCALE"] = old["ltscale"]
        if "extmin" in old and "extmax" in old:
            hv["EXTMIN"], hv["EXTMAX"] = old["extmin"], old["extmax"]

    def name_of(ref, table):
        h = ref.get("ref") if isinstance(ref, dict) else ref
        o = objs.get(h)
        name = o.fields.get("name") if o is not None and o.name == table else None
        if name is None:
            r = recs.get(h) or {}
            name = r.get("name") if r.get("_name") == table else None
        return _name(name) if name else ""

    for key, val in hcodec.dxf_values(hv, name_of).items():
        if key in ("$INSUNITS", "$MEASUREMENT"):
            continue
        if key == "$LTSCALE" and val <= 0:
            continue
        try:
            doc.header[key] = val
        except (ezdxf.DXFError, ValueError, TypeError, KeyError):
            continue
        for prefix, layout in (("$", doc.modelspace()), ("$P", doc.paperspace())):
            attr = key[len(prefix):].lower() if key.startswith(prefix) else ""
            if attr in ("extmin", "extmax", "limmin", "limmax"):
                try:
                    layout.dxf.set(attr, val)
                except (ezdxf.DXFError, ValueError, TypeError):
                    pass
    ins, meas, source = units_of(hv, info.get("measurement"))
    doc.header["$MEASUREMENT"] = meas
    doc.header["$INSUNITS"] = ins
    info["units_source"] = source


def _alignment(objs: dict, recs: dict) -> None:
    """A justified text whose alignment point is left out has it at the origin. FormCAD up to 0.85 left it out when it lay on the insertion point."""
    if any(r.get("_name") == "APPID" and str(r.get("name")).upper() == "FORMCAD" for r in recs.values()):
        return
    for o in objs.values():
        if o.fields.get("unaligned"):
            o.fields["align"] = (0.0, 0.0, o.fields["align"][2])


def build(info: dict):
    objs = info["objects"]
    notes = collections.Counter()
    doc = ezdxf.new(DXFVER.get(info["version"], "R2018"), setup=False)
    recs = _records(info)
    if objs:
        doc.entitydb.handles.reset("%X" % (max(max(objs), info.get("last", 0)) + 1))
    _header_units(doc, info, recs)
    _alignment(objs, recs)
    ltypes = {}
    for h, o in sorted(objs.items()):
        if o.name != "LTYPE" or not o.fields.get("name") or o.fields.get("broken"):
            continue
        name = _name(o.fields["name"])
        with _spared(notes, "Linetype", name):
            if name.upper() not in ("BYLAYER", "BYBLOCK", "CONTINUOUS") and name not in doc.linetypes:
                dashes = [d for d, _flag in o.fields.get("dashes", [])]
                _move(doc, doc.linetypes.add(name, [sum(abs(d) for d in dashes)] + dashes if dashes else [0.0], description=o.fields.get("description", "")), h)
            ltypes[h] = name
    styles = {}
    for h, o in sorted(objs.items()):
        if o.name == "STYLE" and o.fields.get("shapefile") and o.fields.get("font") and not o.fields.get("broken"):
            with _spared(notes, "Shape file", o.fields["font"]):
                if doc.styles.find_shx(o.fields["font"]) is None:
                    _move(doc, doc.styles.add_shx(o.fields["font"]), h)
            continue
        if o.name != "STYLE" or not o.fields.get("name") or o.fields.get("broken") or o.fields.get("shapefile"):
            continue
        name = _name(o.fields["name"])
        with _spared(notes, "Text style", name):
            if name not in doc.styles:
                st = doc.styles.add(name, font=o.fields.get("font") or "txt", dxfattribs={"height": o.fields.get("height", 0.0), "width": o.fields.get("width") or 1.0,
                                                                                               "oblique": o.fields.get("oblique", 0.0)})
                rec = recs.get(h) or {}
                st.dxf.generation_flags = int(rec.get("generation") or 0) & 6
                st.dxf.bigfont = str(rec.get("bigfont") or "")
                if rec.get("vertical"):
                    st.dxf.flags = int(st.dxf.get("flags", 0)) | 4
                _move(doc, st, h)
            styles[h] = name
    linepattern.dress(doc, recs, ltypes, lambda v: _style_handle(doc, objs.get(_ref(v)), styles.get(_ref(v))), info["version"] >= 2007)
    info["_ltypes"] = ltypes
    info["_styles"] = styles
    layers = {}
    for h, o in sorted(objs.items()):
        if o.name != "LAYER" or "name" not in o.fields:
            continue
        name = _name(o.fields["name"]) or "0"
        with _spared(notes, "Layer", name):
            if name in doc.layers:
                lay = doc.layers.get(name)
            else:
                lay = doc.layers.add(name)
                _move(doc, lay, h)
            layers[h] = name
            _layer_look(lay, o.fields, ltypes)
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
    used = {"*model_space", "*paper_space"}
    spaces = {model_h: doc.modelspace(), paper_h: doc.paperspace()}
    names = {}
    skipped = collections.Counter()
    defs = {}
    papers = [paper_h] + [h for h, o in sorted(headers.items()) if h not in spaces and str(o.fields["name"]).lower().startswith("*paper_space")]
    sheets, wins = sheetfile.of_records(doc, objs, recs, papers, notes)
    spaces.update(sheets)
    for h, o in sorted(headers.items()):
        if h in spaces or h in papers:
            continue
        nm = _name(o.fields["name"]) or "BLOCK"
        own = _name((recs.get(_ref((recs.get(h) or {}).get("block_entity"))) or {}).get("name") or "")
        if nm.startswith("*") and own[:2].upper() == nm[:2].upper() and own[2:].isdigit():
            nm = own
        safe = _unique(nm if not nm.startswith("*") or nm[2:].isdigit() else "*" + nm[1:2].upper() + str(h), used)
        with _spared(notes, "Block", safe):
            spaces[h] = doc.blocks.new(safe, base_point=o.fields.get("base", (0, 0, 0)))
            names[h] = safe
            _move_block(doc, spaces[h], recs.get(h))
            _reference(spaces[h], o, recs.get(h) or {}, nm, skipped)
    owned = collections.defaultdict(list)
    for h, o in sorted(objs.items()):
        if o.name in DRAWN or o.name in PARTS:
            owned[o.owner].append(o)
    placed = 0
    kept = set()
    dimstyles = _dimstyles(doc, recs, info["version"], styles, ltypes, names)
    tabled = _tables_extra(doc, recs)
    ctx = {"windows": wins, "dimstyles": dimstyles,"layers": layers, "ltypes": ltypes, "styles": styles, "objs": objs, "defs": defs, "notes": notes, "source_dir": info.get("source_dir"),
           "kept": kept, "moved": {}, "names": names, "target": _targets(doc, objs, recs, layers, ltypes, styles, names, spaces),
           "free": lambda h: "%X" % h not in doc.entitydb and "%X" % h not in kept}
    ctx["target"].update(tabled)
    ctx["ltype_entries"] = next(([_ref(x) for x in r.get("entries") or []] for r in recs.values() if r.get("_name") == "LTYPE_CONTROL"), [])
    imp = _Importer(doc, info, ctx, recs)
    try:
        imp.plan({"%X" % h for h, r in recs.items() if r.get("_entity") and ctx["free"](h)})
    except Exception as err:
        notes["Non-graphical objects were not read (%s)" % str(err)[:60]] += 1
        imp.imported, imp.replace, imp.merged, imp.owners = [], {}, {}, set()
    class_entities = {c["dxf"] for c in info.get("classes", {}).values() if c.get("entity")}
    undecoded = 0
    ctx["source"] = {}
    place = lambda o: spaces.get(model_h if o.entmode == 2 else paper_h if o.entmode == 1 else o.owner)
    for h, o in _followed(objs, spaces, place, ctx["source"]):
        if o.name.startswith("TYPE_") and recs.get(h, {}).get("_name") in TAGGED and recs[h].get("_entity"):
            _from_rec(o, recs[h])
        if o.name in TAGGED and h in recs and not o.fields.get("broken"):
            space = spaces.get(model_h if o.entmode == 2 else paper_h if o.entmode == 1 else o.owner)
            if space is None:
                continue
            handle = "%X" % h if ctx["free"](h) else doc.entitydb.next_handle()
            try:
                if imp.entity(space, o, recs[h], handle):
                    if handle == "%X" % h:
                        kept.add(handle)
                    elif handle in doc.entitydb:
                        ctx["moved"][h] = ctx["target"][h] = handle
                    placed += 1
                    continue
            except Exception as err:
                if o.name not in DRAWN:
                    skipped["%s (%s)" % (o.name, str(err)[:40])] += 1
                    continue
                notes["%s kept as a block reference (%s)" % (o.name, str(err)[:40])] += 1
        if o.name not in DRAWN and dwgkept.keepable(o.name, recs.get(h), class_entities):
            _from_rec(o, recs[h])
            space = spaces.get(model_h if o.entmode == 2 else paper_h if o.entmode == 1 else o.owner)
            handle = "%X" % h if ctx["free"](h) else doc.entitydb.next_handle()
            try:
                if space is not None and imp.undecoded(space, o, recs[h], handle):
                    if handle == "%X" % h:
                        kept.add(handle)
                    undecoded += 1
                    placed += 1
                    continue
            except (ValueError, IndexError, KeyError, TypeError, ezdxf.DXFError) as err:
                notes["An undecoded %s could not be kept (%s)" % (o.name, str(err)[:40])] += 1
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
                if "%X" % h not in kept and o.name not in ("MLINE", "DIMENSION"):
                    ctx["moved"][h] = ctx["target"][h] = space[-1].dxf.handle
        except (ValueError, TypeError, ezdxf.DXFError) as err:
            skipped["%s (%s)" % (o.name, str(err)[:40])] += 1
    for key, d in defs.items():
        if isinstance(key, int) and hasattr(d, "dxf"):
            ctx["target"][key] = d.dxf.handle
    for step in (imp.run, imp.extras):
        try:
            step()
        except Exception as err:
            notes["Some non-graphical objects were not read (%s)" % str(err)[:60]] += 1
    skipped.update(imp.skipped)
    lines = [msg if n == 1 else "%s (%d times)" % (msg, n) for msg, n in notes.items()]
    return doc, {"placed": placed, "skipped": dict(skipped), "layers": len(layers), "blocks": len(names), "notes": lines,
                 "maps": {"layers": layers, "ltypes": ltypes, "styles": styles, "names": names, "source": ctx["source"], "last": max(info.get("last", 0), max(objs, default=0))},
                 "classes": ([dxfobjs.CARRY_CLASS] if imp.carry_rows else []) + ([dwgkept.CLASS] if undecoded else [])}


def _followed(objs: dict, spaces: dict, place, source: dict):
    """The objects by handle. `source` receives, for every entity made from one of them, the handle that object has in the file."""
    seen = {id(s): len(s.entity_space.entities) for s in spaces.values()}
    for h, o in sorted(objs.items()):
        yield h, o
        space = place(o)
        if space is None:
            continue
        made = space.entity_space.entities
        for e in made[seen[id(space)]:]:
            source[e.dxf.handle] = h
        seen[id(space)] = len(made)


def _from_rec(o, r: dict) -> None:
    o.name = r["_name"]
    o.entmode = int(r.get("entmode", 2))
    o.owner = _ref(r.get("owner"))
    o.layer = _ref(r.get("layer"))
    c = r.get("color") or {}
    col = {"aci": int(c.get("index", 256)) & 0x1FF}
    rgb = int(c.get("rgb", 0)) & 0xFFFFFFFF
    kind = rgb >> 24
    if kind == 0xC3:
        col["aci"] = rgb & 0xFF
    elif kind == 0xC0:
        col["aci"] = 256
    elif kind == 0xC1:
        col["aci"] = 0
    elif kind == 0xC2:
        col["true"] = rgb & 0xFFFFFF
    o.color = col
    o.invisible = bool(int(r.get("invisible", 0)) & 1)
    lf = r.get("ltype_flags", 0)
    o.ltype = _ref(r.get("ltype")) if lf == 3 else {1: "BYBLOCK", 2: "CONTINUOUS"}.get(lf)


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
                if ae.dxf.handle not in layers["kept"]:
                    layers["moved"][at.handle] = ae.dxf.handle
    elif n == "LWPOLYLINE":
        pts = f["points"]
        bul = f["bulges"] + [0.0] * (len(pts) - len(f["bulges"]))
        const = f["constwidth"] if not f["widths"] else 0.0
        wid = f["widths"] + [(0.0, 0.0) if const else (f["constwidth"], f["constwidth"])] * (len(pts) - len(f["widths"]))
        rows = [(p[0], p[1], w[0], w[1], b) for p, w, b in zip(pts, wid, bul)]
        if not rows:
            return False
        space.add_lwpolyline(rows, format="xyseb", close=f["closed"], dxfattribs={**a, "elevation": f["elevation"], "extrusion": f["extrusion"], **({"const_width": const} if const else {})})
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
            sp = space.add_spline(degree=f["degree"], dxfattribs=a)
            sp.control_points = f["control"]
            sp.knots = f["knots"]
            if f["weights"]:
                sp.weights = f["weights"]
            sp.closed = f["closed"]
        elif len(f["fit"]) >= 2:
            sp = space.add_spline(f["fit"], degree=f["degree"] or 3, dxfattribs=a)
            if f["closed"]:
                sp.dxf.flags = 1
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
            if k:
                a.pop("handle", None)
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
                _rehandle(space.doc, layers["defs"][key], key, layers)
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
        number = layers["windows"].get(o.handle) or max([v.dxf.get("id", 0) for v in space.query("VIEWPORT")] + [1]) + 1
        vp = space.new_entity("VIEWPORT", {**a, "id": number, "center": f["center"], "width": f["width"], "height": f["height"], "view_center_point": f["view_center"], "view_height": f["view_height"] or 1.0})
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
        space.add_blockref(name, (0, 0, 0), dxfattribs={**a, "extrusion": _dimension_normal(o)})
    elif n in ("REGION", "3DSOLID", "BODY"):
        return _acis(space, o, a, layers)
    elif n in UNDERLAY_DEFS:
        return _underlay(space, o, a, layers)
    elif n == "SHAPE":
        return _shape(space, o, a, layers)
    else:
        return False
    return True


def _dimension_normal(o) -> tuple:
    """The extrusion direction, the first value of a dimension after its class version. The older reader of the objects stops before it."""
    if "extrusion" in o.fields:
        n = o.fields["extrusion"]
        return n if all(map(math.isfinite, n)) and any(n) else (0.0, 0.0, 1.0)
    r = o.data
    at = r.p
    try:
        if r.ver >= 2010:
            r.rc()
        n = tuple(r.b3d())
    except (IndexError, struct.error, OverflowError, ValueError):
        return 0.0, 0.0, 1.0
    finally:
        r.p = at
    return n if all(map(math.isfinite, n)) and any(n) else (0.0, 0.0, 1.0)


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
    if not data and (f.get("sat") if binary else f.get("sab")):
        from app.interchange import acis

        try:
            data = acis.to_sab(f["sat"]) if binary else acis.to_sat(f["sab"])
        except acis.AcisError:
            data = None
    if not data:
        return bool(f.get("graphics")) and _proxy(space, o, space.doc, ctx["layers"])
    e = space.new_entity(o.name, dxfattribs=a)
    if binary:
        e.sab = data
    else:
        e.sat = [str(x).replace("\t", " ") for x in data]
    return True


def _underlay(space, o, a: dict, ctx: dict) -> bool:
    f = o.fields
    d = ctx["objs"].get(f.get("def"))
    if d is None or d.name != UNDERLAY_DEFS[o.name] or not d.fields.get("path"):
        return False
    key = f["def"]
    if key not in ctx["defs"]:
        ctx["defs"][key] = space.doc.add_underlay_def(_clean(d.fields["path"]), fmt=o.name[:3].lower(), name=_clean(d.fields.get("name") or "1"))
        _rehandle(space.doc, ctx["defs"][key], key, ctx)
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
    keep = {k: att.dxf.get(k) for k in ("insert", "align_point", "halign", "valign", "height", "rotation") if att.dxf.hasattr(k)}
    att.set_mtext(mt, graphic_properties=False)
    for k, v in keep.items():
        att.dxf.set(k, v)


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
        for e in _forward(p["edges"]):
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
        if "color" not in a:
            h.dxf.discard("color")


def _rgb(raw) -> tuple:
    v = int(raw) & 0xFFFFFFFF
    if v >> 24 == 0xC3:
        return tuple(ezdxf.colors.aci2rgb(v & 0xFF))
    return (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF


def _edge_ends(e, turned: bool):
    if e[0] == "line":
        return e[1], e[2]
    if e[0] == "spline":
        return (e[5][0], e[5][-1]) if e[5] else None
    a0, a1 = (-e[-3], -e[-2]) if turned and not e[-1] else (e[-3], e[-2])
    if e[0] == "arc":
        return tuple((e[1][0] + e[2] * math.cos(a), e[1][1] + e[2] * math.sin(a)) for a in (a0, a1))
    mx, my = e[2]
    return tuple((e[1][0] + mx * math.cos(a) - my * e[3] * math.sin(a), e[1][1] + my * math.cos(a) + mx * e[3] * math.sin(a)) for a in (a0, a1))


def _forward(edges: list) -> list:
    """A clockwise arc or ellipse of a hatch boundary is stored with its angles counted clockwise, as in DXF; FormCAD
    before 0.70 stored them counted the other way. Whichever way makes the edges meet is taken, and the result has the
    angles counted anticlockwise from start to end with the direction beside them."""
    if all(e[0] in ("line", "spline") or e[-1] for e in edges):
        return edges

    def gap(turned: bool) -> float:
        ends = [x for x in (_edge_ends(e, turned) for e in edges) if x]
        return sum(math.dist(p[1], q[0]) for p, q in zip(ends, ends[1:] + ends[:1]))

    turned = gap(True) <= gap(False) + 1e-9
    out = []
    for e in edges:
        if e[0] in ("arc", "ellipse") and not e[-1]:
            a0, a1 = (-e[-2], -e[-3]) if turned else (e[-2], e[-3])
            e = (*e[:-3], a0, a1, e[-1])
        out.append(e)
    return out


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


def to_dxf(path: str, out: str, held: dict | None = None) -> dict:
    """`held` receives the entities that skip the text; the reader of the DXF puts them back."""
    simple = {} if hasattr(held, "spaces") else None
    info = dwgread.read(path, simple)
    info["source_dir"] = os.path.dirname(os.path.abspath(path))
    try:
        doc, stats = build(info)
        maps = stats.pop("maps")
        dxfobjs.add_classes(doc, stats.pop("classes", ()))
        if held is not None:
            held.update(dwgplain.lift(doc))
        marked = "utf-8-sig" if doc.dxfversion < "AC1021" and simple is not None else None
        try:
            doc.saveas(out, encoding=marked)
        except Exception:
            lost = sheetfile.sift(doc)
            if not lost:
                raise
            stats["notes"] += lost
            doc.saveas(out, encoding=marked)
        if simple:
            dwgfast.fill(held, simple, doc, info["records"], maps)
    except (ValueError, TypeError, KeyError, AssertionError, AttributeError, IndexError, ezdxf.DXFError) as err:
        raise dwgread.DwgUnsupported("The DWG could not be turned into a drawing (%s)." % str(err)[:60])
    stats["version"] = info["version"]
    stats["units"] = info.get("units_source", "")
    stats["unreadable"] = info["unreadable"]
    return stats


LWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
TAGGED = {"MULTILEADER", "MESH", "ACAD_TABLE", "DIMENSION", "ARC_DIMENSION", "MLINE", "LIGHT", "CAMERA", "OLE2FRAME", "OLEFRAME"}
DIM_TYPES = {"DIMENSION_LINEAR": 0, "DIMENSION_ALIGNED": 1, "DIMENSION_ANG2LN": 2, "DIMENSION_DIAMETER": 3, "DIMENSION_RADIUS": 4,
             "DIMENSION_ANG3PT": 5, "DIMENSION_ORDINATE": 6, "ARC_DIMENSION": 8}
DXF_NAMES = {"PLACEHOLDER": "ACDBPLACEHOLDER"}
CELL_TAGS = ((0x1, "alignment", 170, "i"), (0x4, "fill_color", 63, "c"), (0x8, "content_color", 64, "c"), (0x2, "fill_none", 283, "i"),
             (0x10, "text_style", 7, "s"), (0x20, "text_height", 140, "d"), (0x800, "right_lineweight", 275, "i"), (0x80, "right_color", 65, "c"),
             (0x8000, "right_visible", 285, "i"), (0x1000, "bottom_lineweight", 276, "i"), (0x100, "bottom_color", 66, "c"),
             (0x10000, "bottom_visible", 286, "i"), (0x2000, "left_lineweight", 278, "i"), (0x200, "left_color", 68, "c"),
             (0x20000, "left_visible", 288, "i"), (0x400, "top_lineweight", 279, "i"), (0x40, "top_color", 69, "c"), (0x4000, "top_visible", 289, "i"))
VS_OLD_CODES = {"face_lighting_model": 71, "face_lighting_quality": 72, "face_color_mode": 73, "face_modifiers": 90, "face_opacity": 40,
                "face_specular": 41, "face_mono_color": 63, "edge_model": 74, "edge_style": 91, "edge_intersection_color": 64,
                "edge_obscured_color": 65, "edge_obscured_ltype": 75, "edge_intersection_ltype": 175, "edge_crease_angle": 42,
                "edge_modifiers": 92, "edge_color": 66, "edge_opacity": 43, "edge_width": 76, "edge_overhang": 77, "edge_jitter": 78,
                "edge_silhouette_color": 67, "edge_silhouette_width": 79, "edge_halo_gap": 170, "edge_isolines": 171,
                "edge_hide_precision": 290, "display_settings": 174, "display_brightness": 93, "brightness": 44, "shadow_type": 173}
VS_PROPS = ("face_lighting_model", "face_lighting_quality", "face_color_mode", "face_modifiers", "face_opacity", "face_specular",
            "face_mono_color", "edge_model", "edge_style", "edge_intersection_color", "edge_obscured_color", "edge_obscured_ltype",
            "edge_intersection_ltype", "edge_crease_angle", "edge_modifiers", "edge_color", "edge_opacity", "edge_width", "edge_overhang",
            "edge_jitter", "edge_silhouette_color", "edge_silhouette_width", "edge_halo_gap", "edge_isolines", "edge_hide_precision",
            "display_brightness", "brightness", "shadow_type")


def _ref(v) -> int:
    if isinstance(v, dict):
        return int(v.get("ref") or 0)
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _dxfstr(s) -> str:
    s = str(s if s is not None else "")
    out = []
    for ch in s:
        if ch == "^":
            out.append("^ ")
        elif ch < " ":
            out.append("^" + chr(ord(ch) + 64))
        else:
            out.append(ch)
    return "".join(out)


def _num(v) -> str:
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, int):
        return str(v)
    f = float(v)
    if math.isnan(f) or math.isinf(f):
        f = 0.0
    return repr(f)


def _tags_text(tags) -> str:
    out = []
    for code, v in tags:
        if isinstance(v, (tuple, list)):
            for k, x in enumerate(v):
                out.append("%d\n%s\n" % (code + 10 * k, _num(x)))
        elif isinstance(v, (bytes, bytearray)):
            out.append("%d\n%s\n" % (code, bytes(v).hex().upper()))
        elif isinstance(v, str):
            out.append("%d\n%s\n" % (code, _dxfstr(v)))
        else:
            out.append("%d\n%s\n" % (code, _num(v)))
    return "".join(out)


def _load_tags(tags, doc):
    from io import StringIO

    from ezdxf.entities import factory
    from ezdxf.lldxf.extendedtags import ExtendedTags
    from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
    from ezdxf.lldxf.tags import Tags

    compiled = Tags(tag_compiler(iter(ascii_tags_loader(StringIO(_tags_text(tags) + "0\nEOF\n")))))
    if compiled and compiled[-1] == (0, "EOF"):
        del compiled[-1]
    e = factory.load(ExtendedTags(compiled), doc)
    doc.entitydb.add(e)
    return e


def _chunks(data: bytes, n: int = 127) -> list:
    return [data[i:i + n] for i in range(0, len(data), n)] or [b""]


def _raw_color(c) -> int:
    c = c or {}
    if "rgb" in c:
        v = int(c["rgb"]) & 0xFFFFFFFF
    else:
        i = int(c.get("index", 256))
        v = 0xC0000000 if i == 256 else 0xC1000000 if i == 0 else 0xC8000000 if i == 257 else 0xC3000000 | (i & 0xFF)
    return v - 0x100000000 if v >= 0x80000000 else v


def _nearest_aci(rgb: int) -> int:
    from ezdxf.colors import aci2rgb

    r, g, b = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    return min(range(1, 256), key=lambda i: sum((p - q) ** 2 for p, q in zip(aci2rgb(i), (r, g, b))))


def _aci(c) -> int:
    c = c or {}
    if "rgb" not in c:
        return int(c.get("index", 256))
    v = int(c["rgb"]) & 0xFFFFFFFF
    kind = v >> 24
    if kind == 0xC0:
        return 256
    if kind == 0xC1:
        return 0
    if kind == 0xC8:
        return 257
    if kind == 0xC2:
        return _nearest_aci(v & 0xFFFFFF)
    if kind == 0xC3:
        return v & 0xFF
    return int(c.get("index", 256))


def _color_tags(code: int, c, rgb_code: int = 420) -> list:
    out = [(code, _aci(c))]
    v = int((c or {}).get("rgb", 0)) & 0xFFFFFFFF
    if v >> 24 == 0xC2:
        out.append((rgb_code, v & 0xFFFFFF))
    return out


def _utf16(v) -> str:
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode("utf-16-le", "replace").split("\0", 1)[0]
    return str(v if v is not None else "")


def _eed_tags(data: bytes, ver: int, layer_name) -> list:
    out = []
    p = 0
    n = len(data)
    while p < n:
        k = data[p]
        p += 1
        if k == 0:
            if ver >= 2007:
                m = struct.unpack_from("<H", data, p)[0]
                s = data[p + 2:p + 2 + 2 * m].decode("utf-16-le", "replace")
                p += 2 + 2 * m
            else:
                m = data[p]
                page = data[p + 1] or data[p + 2]
                s = _u_escapes(data[p + 3:p + 3 + m].decode(dwgread.text_codec(page), "replace"))
                p += 3 + m
            out.append((1000, s))
        elif k == 2:
            out.append((1002, "}" if data[p] else "{"))
            p += 1
        elif k in (3, 5):
            h = int.from_bytes(data[p:p + 8], "big")
            p += 8
            out.append((1003, layer_name(h)) if k == 3 else (1005, "%X" % h))
        elif k == 4:
            m = data[p]
            out.append((1004, bytes(data[p + 1:p + 1 + m])))
            p += 1 + m
        elif 10 <= k <= 13:
            out.append((1000 + k, struct.unpack_from("<3d", data, p)))
            p += 24
        elif 40 <= k <= 42:
            out.append((1000 + k, struct.unpack_from("<d", data, p)[0]))
            p += 8
        elif k == 70:
            out.append((1070, struct.unpack_from("<h", data, p)[0]))
            p += 2
        elif k == 71:
            out.append((1071, struct.unpack_from("<i", data, p)[0]))
            p += 4
        else:
            raise ValueError("extended data code %d" % k)
    return out


class _Importer:
    def __init__(self, doc, info: dict, ctx: dict, recs: dict):
        self.doc = doc
        self.ver = info["version"]
        self.ctx = ctx
        self.recs = recs
        self.target = ctx["target"]
        self.assigned = {}
        self.new = doc.dxfversion >= "AC1021"
        self.skipped = collections.Counter()
        self.made = {}
        self.appnames = {h: str(r.get("name") or "") for h, r in recs.items() if r.get("_name") == "APPID"}
        self.cpp = {str(c.get("dxf")): str(c.get("cpp") or "") for c in (info.get("classes") or {}).values() if not c.get("entity")}
        self.carry_rows = {}
        self.classes = info.get("classes") or {}

    def x(self, v):
        h = _ref(v)
        if not h:
            return None
        t = self.target.get(h) or self.assigned.get(h)
        if t:
            return t
        k = "%X" % h
        if k in self.ctx["kept"] and k in self.doc.entitydb:
            return k
        return None

    def hx(self, v) -> str:
        return self.x(v) or "0"

    def style_name(self, v) -> str:
        return self.ctx["styles"].get(_ref(v)) or "Standard"

    def ltype_name(self, v) -> str:
        return self.ctx["ltypes"].get(_ref(v)) or "ByLayer"

    def layer_name(self, h) -> str:
        return self.ctx["layers"].get(h, "0")

    def xdata(self, rec: dict) -> list:
        return [(app, rows) for app, rows in self.all_xdata(rec) if not dwgfit.is_mark(app, rows)]

    def all_xdata(self, rec: dict) -> list:
        out = []
        for item in rec.get("eed") or []:
            app = self.appnames.get(_ref(item.get("app")))
            data = item.get("data")
            if not app or not isinstance(data, (bytes, bytearray)):
                continue
            try:
                tags = _eed_tags(bytes(data), self.ver, self.layer_name)
            except (ValueError, struct.error, IndexError):
                self.skipped["extended data of %s" % rec.get("_name")] += 1
                continue
            if app not in self.doc.appids:
                self.doc.appids.add(app)
            tags = [(c, self.x(int(v, 16)) or v) if c == 1005 else (c, v) for c, v in tags]
            out.append((app, tags))
        return out

    def head(self, name: str, rec: dict, handle: str) -> list:
        dxf_name = "ACDBDATATABLE" if name == "DATATABLE" and self.doc.dxfversion < "AC1018" else DXF_NAMES.get(name, name)
        t = [(0, dxf_name), (5, handle)]
        rs = [x for x in (self.x(r) for r in rec.get("reactor_handles") or []) if x]
        if rs:
            t += [(102, "{ACAD_REACTORS")] + [(330, r) for r in rs] + [(102, "}")]
        t.append((330, self.hx(rec.get("owner"))))
        return t

    def tail(self, rec: dict) -> list:
        out = []
        for app, tags in self.xdata(rec):
            out.append((1001, app))
            out += tags
        return out

    def load(self, tags: list):
        return _load_tags(tags, self.doc)

    def entity_tags(self, name: str, o, rec: dict, handle: str) -> list:
        a = _attrs(o, self.ctx)
        t = [(0, name), (5, handle), (100, "AcDbEntity"), (8, a.get("layer", "0"))]
        if a.get("linetype"):
            t.append((6, a["linetype"]))
        if "color" in a:
            t.append((62, a["color"]))
        if "true_color" in a:
            t.append((420, a["true_color"]))
        if a.get("invisible"):
            t.append((60, 1))
        g = rec.get("graphics")
        if isinstance(g, (bytes, bytearray)) and g:
            t.append((92 if self.doc.dxfversion < "AC1021" else 160, len(g)))
            t += [(310, ch) for ch in _chunks(bytes(g))]
        return t

    def undecoded(self, space, o, rec: dict, handle: str) -> bool:
        name = rec["_name"]
        cls = next((c for c in self.classes.values() if c.get("dxf") == name), {})
        tags = self.entity_tags(dwgkept.TYPE, o, {}, handle)
        if getattr(space, "is_any_paperspace", False):
            tags.insert(3, (67, 1))
        tags += dwgkept.pack(rec, name, cls, self.ver, o.fields.get("sab"), self.classes)
        for app, xt in self.xdata(rec):
            tags += [(1001, app)] + xt
        e = self.load(tags)
        space.add_entity(e)
        if e.dxf.get("owner") != space.block_record_handle:
            e.dxf.owner = space.block_record_handle
        return True

    def entity(self, space, o, rec: dict, handle: str) -> bool:
        fn = getattr(self, "t_" + o.name.lower(), None)
        if fn is None:
            return False
        tags = self.entity_tags(o.name, o, rec, handle)
        if getattr(space, "is_any_paperspace", False):
            tags.insert(3, (67, 1))
        tags += fn(rec)
        for app, xt in self.xdata(rec):
            tags += [(1001, app)] + xt
        e = self.load(tags)
        space.add_entity(e)
        if e.dxf.get("owner") != space.block_record_handle:
            e.dxf.owner = space.block_record_handle
        return True

    def t_multileader(self, r: dict) -> list:
        x = r.get("context") or {}
        t = [(100, "AcDbMLeader"), (270, int(r.get("version", 2))), (300, "CONTEXT_DATA{"), (40, x.get("scale", 1.0)), (10, x.get("base", (0, 0, 0))),
             (41, x.get("text_height", 0.0)), (140, x.get("arrow_size", 0.0)), (145, x.get("landing_gap", 0.0)), (174, x.get("left_attach", 1)),
             (175, x.get("right_attach", 1)), (176, x.get("text_align", 0)), (177, x.get("attach_type", 0))]
        if x.get("has_text"):
            t += [(290, 1), (304, x.get("text", "")), (11, x.get("text_normal", (0, 0, 1))), (340, self.hx(x.get("text_style"))),
                  (12, x.get("text_location", (0, 0, 0))), (13, x.get("text_direction", (1, 0, 0))), (42, x.get("text_rotation", 0.0)),
                  (43, x.get("box_width", 0.0)), (44, x.get("box_height", 0.0)), (45, x.get("line_spacing", 1.0)),
                  (170, x.get("line_spacing_style", 1)), (90, _raw_color(x.get("text_color"))), (171, x.get("alignment", 1)),
                  (172, x.get("flow", 1)), (91, _raw_color(x.get("bg_color"))), (141, x.get("bg_scale", 1.5)), (92, x.get("bg_transparency", 0)),
                  (291, x.get("bg_fill", 0)), (292, x.get("bg_mask", 0)), (173, x.get("column_type", 0)), (293, x.get("auto_height", 0)),
                  (142, x.get("column_width", 0.0)), (143, x.get("column_gutter", 0.0)), (294, x.get("column_flow_reversed", 0))]
            t += [(144, v) for v in x.get("column_sizes") or []]
            t.append((295, x.get("word_break", 1)))
        else:
            t.append((290, 0))
        if not x.get("has_text") and x.get("has_block"):
            t += [(296, 1), (341, self.hx(x.get("block"))), (14, x.get("block_normal", (0, 0, 1))), (15, x.get("block_location", (0, 0, 0))),
                  (16, x.get("block_scale", (1, 1, 1))), (46, x.get("block_rotation", 0.0)), (93, _raw_color(x.get("block_color")))]
            mat = list(x.get("block_matrix") or [])
            if len(mat) != 16:
                mat = [1.0 if i % 5 == 0 else 0.0 for i in range(16)]
            t += [(47, v) for v in mat]
        else:
            t.append((296, 0))
        t += [(110, x.get("base_point", (0, 0, 0))), (111, x.get("base_dir", (1, 0, 0))), (112, x.get("base_vertical", (0, 1, 0))),
              (297, x.get("normal_reversed", 0))]
        for root in x.get("roots") or []:
            t += [(302, "LEADER{"), (290, root.get("content_valid", 0)), (291, root.get("unknown", 0)), (10, root.get("connection", (0, 0, 0))),
                  (11, root.get("direction", (1, 0, 0)))]
            for b in root.get("breaks") or []:
                t += [(12, b["start"]), (13, b["end"])]
            t += [(90, root.get("index", 0)), (40, root.get("landing", 0.0))]
            for ln in root.get("lines") or []:
                t.append((304, "LEADER_LINE{"))
                t += [(10, p) for p in ln.get("points") or []]
                for b in ln.get("breakinfo") or []:
                    t.append((90, b.get("segment", 0)))
                    for p in b.get("pairs") or []:
                        t += [(11, p["start"]), (12, p["end"])]
                t.append((91, ln.get("index", 0)))
                if "color" in ln:
                    t.append((92, _raw_color(ln["color"])))
                t.append((305, "}"))
            t += [(271, root.get("attach_dir", 0)), (303, "}")]
        t += [(272, x.get("top_attach", 9)), (273, x.get("bottom_attach", 9)), (301, "}")]
        t += [(340, self.hx(r.get("style"))), (90, r.get("overrides", 0)), (170, r.get("leader_type", 1)), (91, _raw_color(r.get("leader_color"))),
              (341, self.hx(r.get("leader_linetype"))), (171, r.get("leader_lineweight", -2)), (290, r.get("landing", 1)), (291, r.get("dogleg", 1)),
              (41, r.get("landing_distance", 0.0))]
        if self.x(r.get("arrow")):
            t.append((342, self.x(r.get("arrow"))))
        t += [(42, r.get("arrow_size", 0.0)), (172, r.get("content_type", 2)), (343, self.hx(r.get("text_style"))), (173, r.get("left_attach", 1)),
              (95, r.get("right_attach", 1)), (174, r.get("text_angle", 1)), (175, r.get("unknown", 0)), (92, _raw_color(r.get("text_color"))),
              (292, r.get("text_frame", 0))]
        if self.x(r.get("block")):
            t.append((344, self.x(r.get("block"))))
        t += [(93, _raw_color(r.get("block_color"))), (10, r.get("block_scale", (1, 1, 1))), (43, r.get("block_rotation", 0.0)),
              (176, r.get("block_attach", 0)), (293, r.get("annotative", 0))]
        for a in r.get("arrows") or []:
            t += [(94, a.get("is_default", 0)), (345, self.hx(a.get("arrow")))]
        for b in r.get("labels") or []:
            t += [(330, self.hx(b.get("attdef"))), (177, b.get("ui_index", 0)), (44, b.get("width", 0.0)), (302, b.get("text", ""))]
        t += [(294, r.get("text_dir_negative", 0)), (178, r.get("ipe_align", 0)), (179, r.get("justification", 1)), (45, r.get("scale_factor", 1.0)),
              (271, r.get("attach_dir", 0)), (272, r.get("top_attach", 9)), (273, r.get("bottom_attach", 9)), (295, r.get("extend_to_text", 0))]
        return t

    def t_arc_dimension(self, r: dict) -> list:
        return self.t_dimension(r)

    def t_dimension(self, r: dict) -> list:
        kind = r.get("_name", "")
        base = DIM_TYPES.get(kind)
        block = self.ctx["names"].get(_ref(r.get("block")))
        style = self.ctx["dimstyles"].get(_ref(r.get("dimstyle")))
        if base is None or not block:
            raise ValueError("dimension kind %s" % kind)
        f1 = int(r.get("flags1", 1))
        dt = base | (32 if f1 & 2 else 0) | (0 if f1 & 1 else 128) | (64 if base == 6 and r.get("flags2", 0) & 1 else 0)
        tm = tuple(r.get("text_mid", (0.0, 0.0)))[:2]
        t = [(100, "AcDbDimension")]
        if self.new:
            t.append((280, r.get("dim_version", 0)))
        t += [(2, block), (10, r.get("pt10", (0, 0, 0))), (11, (tm[0], tm[1], r.get("elevation", 0.0)))]
        p12 = tuple(r.get("pt12", (0.0, 0.0)))[:2]
        if any(p12):
            t.append((12, (p12[0], p12[1], 0.0)))
        t.append((70, dt))
        if r.get("user_text"):
            t.append((1, r["user_text"]))
        if r.get("text_rotation"):
            t.append((53, math.degrees(r["text_rotation"])))
        if base in (0, 1) and r.get("ext_rotation"):
            t.append((52, math.degrees(r["ext_rotation"])))
        if r.get("horiz_dir"):
            t.append((51, math.degrees(r["horiz_dir"])))
        t.append((71, r.get("attach", 5)))
        if r.get("ls_style", 1) != 1:
            t.append((72, r["ls_style"]))
        if r.get("ls_factor", 1.0) != 1.0:
            t.append((41, r["ls_factor"]))
        t.append((42, r.get("measurement", 0.0)))
        if self.new:
            t += [(73, r.get("unknown73", 0)), (74, r.get("flip_arrow1", 0)), (75, r.get("flip_arrow2", 0))]
        t.append((3, style or "Standard"))
        if tuple(r.get("extrusion", (0, 0, 1))) != (0.0, 0.0, 1.0):
            t.append((210, r["extrusion"]))
        p = lambda k: r.get(k, (0.0, 0.0, 0.0))
        if base in (0, 1):
            t += [(100, "AcDbAlignedDimension"), (13, p("pt13")), (14, p("pt14"))]
            if base == 0:
                t.append((50, math.degrees(r.get("dim_rotation", 0.0))))
            if base == 0:
                t.append((100, "AcDbRotatedDimension"))
        elif base == 5:
            t += [(100, "AcDb3PointAngularDimension"), (13, p("pt13")), (14, p("pt14")), (15, p("pt15"))]
        elif base == 2:
            p16 = tuple(r.get("pt16", (0.0, 0.0)))[:2]
            t += [(100, "AcDb2LineAngularDimension"), (13, p("pt13")), (14, p("pt14")), (15, p("pt15")), (16, (p16[0], p16[1], 0.0))]
        elif base == 8:
            t += [(100, "AcDbArcDimension"), (13, p("pt13")), (14, p("pt14")), (15, p("pt15")), (70, int(r.get("is_partial", 0))), (40, r.get("start_angle", 0.0)), (41, r.get("end_angle", 0.0)),
                  (71, int(r.get("has_leader", 0))), (16, p("pt16")), (17, p("pt17"))]
        elif base in (3, 4):
            t += [(100, "AcDbDiametricDimension" if base == 3 else "AcDbRadialDimension"), (15, p("pt15")), (40, r.get("leader_len", 0.0))]
        else:
            t += [(100, "AcDbOrdinateDimension"), (13, p("pt13")), (14, p("pt14"))]
        return t

    def t_mline(self, r: dict) -> list:
        verts = r.get("verts") or []
        if not verts:
            raise ValueError("multiline without vertices")
        st = self.recs.get(_ref(r.get("mlinestyle"))) or {}
        t = [(100, "AcDbMline"), (2, st.get("name") or "Standard"), (340, self.hx(r.get("mlinestyle"))), (40, r.get("scale", 1.0)),
             (70, r.get("just", 0)), (71, r.get("open_closed", 1)), (72, len(verts)), (73, r.get("nlines", 0)), (10, r.get("base", (0, 0, 0))),
             (210, r.get("extrusion", (0, 0, 1)))]
        for v in verts:
            t += [(11, v.get("point", (0, 0, 0))), (12, v.get("dir", (1, 0, 0))), (13, v.get("miter", (0, 1, 0)))]
            for ln in v.get("lines") or []:
                seg = ln.get("seg") or []
                fill = ln.get("fill") or []
                t += [(74, len(seg))] + [(41, x) for x in seg] + [(75, len(fill))] + [(42, x) for x in fill]
        return t

    def t_mesh(self, r: dict) -> list:
        verts = r.get("verts") or []
        fd = r.get("facedata") or []
        edges = r.get("edges") or []
        creases = r.get("creases") or []
        t = [(100, "AcDbSubDMesh"), (71, r.get("version", 2)), (72, r.get("blend_crease", 0)), (91, r.get("subdivision", 0)), (92, len(verts))]
        t += [(10, v) for v in verts]
        t.append((93, len(fd)))
        t += [(90, v) for v in fd]
        t.append((94, len(edges)))
        for e in edges:
            t += [(90, e["a"]), (90, e["b"])]
        t.append((95, len(creases)))
        t += [(140, v) for v in creases]
        t.append((90, 0))
        return t

    def t_light(self, r: dict) -> list:
        t = [(100, "AcDbLight"), (90, int(r.get("class_version", 1))), (1, _name(r.get("name") or "")), (70, int(r.get("light_type", 2))),
             (290, int(bool(r.get("status", 1))))]
        t += _color_tags(63, r.get("lamp_color") or {"index": 7}, 421)
        t += [(291, int(bool(r.get("plot_glyph", 0)))), (40, float(r.get("intensity", 1.0))), (10, tuple(r.get("position") or (0, 0, 0))),
              (11, tuple(r.get("target") or (0, 0, -1))), (72, int(r.get("attenuation_type", 0))), (292, int(bool(r.get("use_limits", 0)))),
              (41, float(r.get("limit_start", 1.0))), (42, float(r.get("limit_end", 10.0))), (50, math.degrees(float(r.get("hotspot", 0.0)))),
              (51, math.degrees(float(r.get("falloff", 0.0)))), (293, int(bool(r.get("cast_shadows", 1)))), (73, int(r.get("shadow_type", 0))),
              (91, int(r.get("shadow_map_size", 256))), (280, int(r.get("shadow_softness", 1)))]
        return t

    def t_camera(self, r: dict) -> list:
        return [(100, "AcDbCamera"), (340, self.hx(r.get("view")))]

    def t_ole2frame(self, r: dict) -> list:
        data = bytes(r.get("data") or b"")
        box = scene_objs.ole_corners(data) or [(0.0, 0.0, 0.0)] * 4
        t = [(100, "AcDbOle2Frame"), (70, int(r.get("flags", 2))), (3, scene_objs.ole_name(data) or "OLE"), (10, tuple(box[0])), (11, tuple(box[2])),
             (71, 2), (72, int(r.get("mode", 0))), (73, int(r.get("unknown", 1))), (90, len(data))]
        return t + [(310, ch) for ch in _chunks(data)] + [(1, "OLE")]

    def t_oleframe(self, r: dict) -> list:
        data = bytes(r.get("data") or b"")
        return [(100, "AcDbOleFrame"), (70, int(r.get("flags", 2))), (90, len(data))] + [(310, ch) for ch in _chunks(data)] + [(1, "OLE")]

    def value(self, v: dict, has_flags: bool) -> list:
        v = v or {}
        t = []
        dt = int(v.get("data_type", 0))
        flags = int(v.get("flags", 0)) if has_flags else (0 if v.get("value") not in (None, "") else 1)
        if self.new:
            t += [(93, flags), (90, dt)]
        else:
            t.append((90, dt))
        empty = has_flags and flags & 1
        if not empty or not self.new:
            val = v.get("value")
            if dt in (0, 1):
                t.append((91, int(val or 0)))
            elif dt == 2:
                t.append((140, float(val or 0.0)))
            elif dt == 4:
                s = _utf16(val) if self.ver >= 2007 else str(val or "")
                parts = [s[i:i + 250] for i in range(0, len(s), 250)] or [""]
                t += [(3, p) for p in parts[:-1]] + [(1, parts[-1])]
            elif dt in (8, 128, 512):
                t += [(310, ch) for ch in _chunks(bytes(val or b""))]
            elif dt in (16, 32):
                data = bytes(val or b"")
                n = 2 if dt == 16 else 3
                p = struct.unpack_from("<%dd" % n, data) if len(data) >= 8 * n else (0.0,) * n
                t.append((11, tuple(p) + ((0.0,) if n == 2 else ())))
            elif dt == 64:
                t.append((330, self.hx(val)))
        if self.new:
            text = v.get("text", "") if has_flags else (str(v.get("value") or "") if dt == 4 else "")
            t += [(94, v.get("unit_type", 0)), (300, v.get("format", "")), (302, text), (304, "ACVALUE_END")]
        return t

    def datamap(self, items: list, has_flags: bool) -> list:
        t = [(301, "CUSTOMDATA"), (1, "DATAMAP_BEGIN"), (90, len(items or []))]
        for it in items or []:
            t += [(300, it.get("name", "")), (301, "DATAMAP_VALUE")] + self.value((it.get("value") or [{}])[0], has_flags)
        t.append((309, "DATAMAP_END"))
        return t

    def content_format(self, f: dict) -> list:
        return ([(300, "CONTENTFORMAT"), (1, "CONTENTFORMAT_BEGIN"), (90, f.get("override_flags", 0)), (91, f.get("property_flags", 0)),
                 (92, f.get("value_data_type", 0)), (93, f.get("value_unit_type", 0)), (300, f.get("value_format", "")), (40, f.get("rotation", 0.0)),
                 (140, f.get("block_scale", 1.0)), (94, f.get("alignment", 1))] + _color_tags(62, f.get("content_color"))
                + [(340, self.hx(f.get("text_style"))), (144, f.get("text_height", 0.0)), (309, "CONTENTFORMAT_END")])

    def table_format(self, name: str, s: dict) -> list:
        t = [(300, name), (1, "TABLEFORMAT_BEGIN"), (90, s.get("style_type", 0)), (170, s.get("data_flags", 0))]
        if s.get("data_flags"):
            t += [(91, s.get("override_flags", 0)), (92, s.get("merge_flags", 0))] + _color_tags(62, s.get("background"))
            t.append((93, s.get("content_layout", 1)))
            t += self.content_format((s.get("content") or [{}])[0])
            t.append((171, s.get("margin_flags", 0)))
            if s.get("margin_flags", 0) & 1:
                t += [(301, "MARGIN"), (1, "CELLMARGIN_BEGIN")]
                t += [(40, s.get(k, 0.0)) for k in ("margin_vertical", "margin_horizontal", "margin_bottom", "margin_right", "margin_hspacing",
                                                     "margin_vspacing")]
                t.append((309, "CELLMARGIN_END"))
            borders = s.get("borders") or []
            t.append((94, len(borders)))
            for b in borders:
                t += [(95, b.get("edge", 0)), (302, "GRIDFORMAT"), (1, "GRIDFORMAT_BEGIN")]
                if b.get("edge"):
                    t += [(90, b.get("override_flags", 0)), (91, b.get("border_type", 1))] + _color_tags(62, b.get("color"))
                    t += [(92, b.get("lineweight", -2)), (340, self.hx(b.get("ltype"))), (93, b.get("invisible", 0)), (40, b.get("double_spacing", 0.0))]
                t.append((309, "GRIDFORMAT_END"))
        t.append((309, "TABLEFORMAT_END"))
        return t

    def content_cell(self, e: dict, has_flags: bool) -> list:
        t = [(300, "CELL"), (1, "LINKEDTABLEDATACELL_BEGIN"), (90, e.get("state", 0)), (300, e.get("tooltip", "")), (91, e.get("custom", 0))]
        t += self.datamap(e.get("custom_items"), has_flags)
        t.append((92, e.get("has_link", 0)))
        if e.get("has_link"):
            t += [(340, self.hx(e.get("link"))), (93, e.get("link_rows", 0)), (94, e.get("link_cols", 0)), (96, e.get("link_unknown", 0))]
        contents = e.get("contents") or []
        t.append((95, len(contents)))
        for k in contents:
            t += [(302, "CONTENT"), (1, "CELLCONTENT_BEGIN"), (90, k.get("type", 0))]
            if k.get("type") == 1:
                t.append((300, "VALUE"))
                t += self.value((k.get("value") or [{}])[0], has_flags)
            elif k.get("type") in (2, 4):
                t.append((340, self.hx(k.get("ref"))))
            attrs = k.get("attrs") or []
            t.append((91, len(attrs)))
            for a in attrs:
                t += [(330, self.hx(a.get("attdef"))), (301, a.get("value", "")), (92, a.get("index", 0))]
            t += [(309, "CELLCONTENT_END"), (1, "FORMATTEDCELLCONTENT_BEGIN"), (170, k.get("has_format", 0))]
            if k.get("has_format"):
                t += self.content_format((k.get("format") or [{}])[0])
            t.append((309, "FORMATTEDCELLCONTENT_END"))
        t += [(309, "LINKEDTABLEDATACELL_END"), (1, "FORMATTEDTABLEDATACELL_BEGIN")]
        t += self.table_format("CELLTABLEFORMAT", (e.get("style") or [{}])[0])
        t += [(309, "FORMATTEDTABLEDATACELL_END"), (1, "TABLECELL_BEGIN"), (90, e.get("style_id", 0)), (91, e.get("geom_flag", 0))]
        if e.get("geom_flag"):
            t += [(91, e.get("geom_unknown", 0)), (40, e.get("geom_w", 0.0)), (41, e.get("geom_h", 0.0)), (330, self.hx(e.get("geom_h_unknown"))),
                  (92, e.get("geom_data_flags", 0))]
            if e.get("geom_data_flags"):
                k = (e.get("geometry") or [{}])[0]
                t += [(10, k.get("top_left", (0, 0, 0))), (11, k.get("center", (0, 0, 0))), (43, k.get("content_width", 0.0)),
                      (44, k.get("content_height", 0.0)), (45, k.get("width", 0.0)), (46, k.get("height", 0.0)), (95, k.get("flags", 0))]
        t.append((309, "TABLECELL_END"))
        return t

    def table_content(self, r: dict) -> list:
        has_flags = self.ver >= 2007
        cols = r.get("cols") or []
        rows = r.get("rows") or []
        t = [(100, "AcDbLinkedData"), (1, r.get("name", "")), (300, r.get("description", "")), (100, "AcDbLinkedTableData"), (90, len(cols))]
        for col in cols:
            t += [(300, "COLUMN"), (1, "LINKEDTABLEDATACOLUMN_BEGIN"), (300, col.get("name", "")), (91, col.get("custom", 0))]
            t += self.datamap(col.get("custom_items"), has_flags)
            t += [(309, "LINKEDTABLEDATACOLUMN_END"), (1, "FORMATTEDTABLEDATACOLUMN_BEGIN")]
            t += self.table_format("COLUMNTABLEFORMAT", (col.get("style") or [{}])[0])
            t += [(309, "FORMATTEDTABLEDATACOLUMN_END"), (1, "TABLECOLUMN_BEGIN"), (90, col.get("style_id", 0)), (40, col.get("width", 0.0)),
                  (309, "TABLECOLUMN_END")]
        t.append((91, len(rows)))
        for row in rows:
            cells = row.get("cells") or []
            t += [(301, "ROW"), (1, "LINKEDTABLEDATAROW_BEGIN"), (90, len(cells))]
            for cell in cells:
                t += self.content_cell(cell, has_flags)
            t.append((91, row.get("custom", 0)))
            t += self.datamap(row.get("custom_items"), has_flags)
            t += [(309, "LINKEDTABLEDATAROW_END"), (1, "FORMATTEDTABLEDATAROW_BEGIN")]
            t += self.table_format("ROWTABLEFORMAT", (row.get("style") or [{}])[0])
            t += [(309, "FORMATTEDTABLEDATAROW_END"), (1, "TABLEROW_BEGIN"), (90, row.get("style_id", 0)), (40, row.get("height", 0.0)),
                  (309, "TABLEROW_END")]
        fields = [self.hx(f.get("h") if isinstance(f, dict) and "h" in f else f) for f in r.get("fields") or []]
        t.append((92, len(fields)))
        t += [(360, f) for f in fields]
        t.append((100, "AcDbFormattedTableData"))
        t += self.table_format("TABLEFORMAT", (r.get("table_style_override") or [{}])[0])
        merged = r.get("merged") or []
        t.append((90, len(merged)))
        for m in merged:
            t += [(91, m.get("top", 0)), (92, m.get("left", 0)), (93, m.get("bottom", 0)), (94, m.get("right", 0))]
        t += [(100, "AcDbTableContent"), (340, self.hx(r.get("tablestyle")))]
        return t

    def old_cell(self, c: dict) -> list:
        f = int(c.get("override_flags", 0)) if c.get("has_overrides") else 0
        kind = c.get("kind", 1)
        t = [(171, kind), (172, c.get("edge_flags", 0)), (173, c.get("merged", 0)), (174, c.get("autofit", 0)), (175, c.get("merged_width", 1)),
             (176, c.get("merged_height", 1))]
        if self.new:
            t.append((91, f))
        else:
            t.append((177, ((f & 0xFFFF) ^ 0x8000) - 0x8000))
            if f > 0xFFFF:
                t.append((91, f))
        t += [(178, c.get("virtual_edges", 0)), (145, math.degrees(c.get("rotation", 0.0)))]
        if kind == 2:
            ats = c.get("attdefs") or []
            t += [(340, self.hx(c.get("block"))), (144, c.get("block_scale", 1.0)), (179, len(ats))]
            for a in ats:
                t += [(331, self.hx(a.get("attdef"))), (179, a.get("index", 0)), (300, a.get("text", ""))]
        if kind == 1 and not self.new:
            t.append((1, c.get("text", "")))
        for bit, key, code, kind2 in CELL_TAGS:
            if f & bit and key in c:
                v = c[key]
                if kind2 == "c":
                    t.append((code, _aci(v)))
                elif kind2 == "s":
                    t.append((code, self.style_name(v)))
                else:
                    t.append((code, v))
        if self.new:
            t += [(92, 0), (301, "CELL_VALUE")]
            if "value" in c:
                t += self.value(c["value"], True)
            else:
                text = c.get("text", "") if kind == 1 else ""
                t += self.value({"flags": 0 if text else 1, "data_type": 4 if text else 0, "value": text, "text": text}, False)
        return t

    def content_cells(self, r: dict) -> list:
        content = r.get("content") or {}
        merged = {}
        inside = set()
        for m in content.get("merged") or []:
            merged[(m.get("top", 0), m.get("left", 0))] = (m.get("right", 0) - m.get("left", 0) + 1, m.get("bottom", 0) - m.get("top", 0) + 1)
            for i in range(m.get("top", 0), m.get("bottom", 0) + 1):
                for j in range(m.get("left", 0), m.get("right", 0) + 1):
                    if (i, j) != (m.get("top", 0), m.get("left", 0)):
                        inside.add((i, j))
        out = []
        for i, row in enumerate(content.get("rows") or []):
            for j, cell in enumerate(row.get("cells") or []):
                k = (cell.get("contents") or [{}])[0]
                kind = 2 if k.get("type") == 2 else 1
                w, h = merged.get((i, j), (1, 1))
                c = {"kind": kind, "edge_flags": 0, "merged": 1 if (i, j) in inside else 0, "autofit": 0, "merged_width": w, "merged_height": h,
                     "rotation": 0.0, "virtual_edges": 0}
                if kind == 2:
                    c.update(block=k.get("ref"), block_scale=1.0, attdefs=[{"attdef": a.get("attdef"), "index": a.get("index", 0), "text": a.get("value", "")}
                                                                            for a in k.get("attrs") or []])
                else:
                    v = (k.get("value") or [None])[0]
                    if v is not None:
                        c["value"] = v
                        c["text"] = _utf16(v.get("value")) if v.get("data_type") == 4 else v.get("text", "")
                    fmt = (k.get("format") or [{}])[0] if k.get("has_format") else {}
                    if fmt.get("text_height"):
                        c.update(has_overrides=1, override_flags=0x20, text_height=fmt["text_height"])
                out.append(c)
        return out

    def t_acad_table(self, r: dict) -> list:
        name = self.ctx["names"].get(_ref(r.get("block_header")), "")
        t = [(100, "AcDbBlockReference"), (2, name), (10, r.get("insert", (0, 0, 0)))]
        sx, sy, sz = r.get("scale", (1.0, 1.0, 1.0))
        if (sx, sy, sz) != (1.0, 1.0, 1.0):
            t += [(41, sx), (42, sy), (43, sz)]
        if r.get("rotation"):
            t.append((50, math.degrees(r["rotation"])))
        if tuple(r.get("extrusion", (0, 0, 1))) != (0.0, 0.0, 1.0):
            t.append((210, r["extrusion"]))
        t.append((100, "AcDbTable"))
        if self.new:
            t.append((280, 0))
        if self.ver >= 2010:
            content = r.get("content") or {}
            style = content.get("tablestyle")
            widths = [c.get("width", 0.0) for c in content.get("cols") or []]
            heights = [w.get("height", 0.0) for w in content.get("rows") or []]
            cells = self.content_cells(r)
            flags, tflags, values = 22, 0, []
        else:
            style = r.get("table_style")
            widths = list(r.get("col_widths") or [])
            heights = list(r.get("row_heights") or [])
            cells = r.get("cells") or []
            flags = r.get("flags", 22)
            tflags = int(r.get("table_override_flags", 0)) if r.get("has_table_overrides") else 0
            values = [(code, r[key]) for bit, key, code in ((0x8, "h_margin", 40), (0x10, "v_margin", 41), (0x400000, "data_height", 140),
                                                            (0x100000, "title_height", 140), (0x200000, "header_height", 140))
                      if tflags & bit and key in r]
            if tflags & 1:
                values.insert(0, (280, int(r.get("title_suppressed", 1))))
            if tflags & 2:
                values.insert(tflags & 1, (281, 1))
            tflags &= 0x1 | 0x2 | 0x8 | 0x10 | 0x100000 | 0x200000 | 0x400000
        t += [(342, self.hx(style)), (343, self.hx(r.get("block_header"))), (11, r.get("direction", (1, 0, 0))), (90, flags),
              (91, len(heights)), (92, len(widths)), (93, tflags), (94, 0), (95, 0), (96, 0)]
        t += values
        t += [(141, v) for v in heights] + [(142, v) for v in widths]
        for c in cells:
            t += self.old_cell(c)
        return t

    def common(self, name: str, rec: dict, handle: str) -> list:
        fn = getattr(self, "o_" + name.lower(), None)
        if fn is None:
            if self.carried(name) and not dxfobjs.carriable(rec):
                rec = dwgraw.opened(rec)
            if rec is None or not self.carried(name):
                return None
            self.carry_rows[name] = self.cpp.get(name) or ""
            return self.head(dxfobjs.CARRY_TYPE, rec, handle) + dxfobjs.pack(rec, self.carry_rows[name], self.hx, self.ver, name) + self.tail(rec)
        body = fn(rec)
        if body is None:
            return None
        return self.head(name, rec, handle) + body + self.tail(rec)

    def o_dictionary(self, r: dict) -> list:
        hard = int(r.get("hard_owner", 0))
        t = [(100, "AcDbDictionary")]
        if hard:
            t.append((280, 1))
        t.append((281, int(r.get("cloning", 1))))
        for en in r.get("entries") or []:
            x = self.x(en.get("h"))
            if x:
                t += [(3, en.get("name", "")), (360 if hard else 350, x)]
        return t

    def o_acdbdictionarywdflt(self, r: dict) -> list:
        return self.o_dictionary(r) + [(100, "AcDbDictionaryWithDefault"), (340, self.hx(r.get("default")))]

    def o_xrecord(self, r: dict) -> list:
        from app.interchange.dwgcodec import objects as OB

        t = [(100, "AcDbXrecord"), (280, int(r.get("cloning", 1)))]
        for it in r.get("items") or []:
            code, v = int(it["code"]), it["value"]
            try:
                kind = OB.xr_kind(code)
            except ValueError:
                continue
            if kind == "hdl":
                v = self.hx(v)
            elif kind == "bin":
                v = bytes(v)
            elif kind == OB.XR_STR:
                v = str(v)
            t.append((code, v))
        return t

    def o_dictionaryvar(self, r: dict) -> list:
        return [(100, "DictionaryVariables"), (280, r.get("intval", 0)), (1, r.get("value", ""))]

    def o_scale(self, r: dict) -> list:
        return [(100, "AcDbScale"), (70, r.get("unknown", 0)), (300, r.get("name", "")), (140, r.get("paper_units", 1.0)),
                (141, r.get("drawing_units", 1.0)), (290, r.get("unit_scale", 0))]

    def o_dbcolor(self, r: dict) -> list:
        c = r.get("color") or {}
        t = [(100, "AcDbColor")]
        rgb = int(c.get("rgb", 0)) & 0xFFFFFFFF
        if rgb:
            t += [(62, c.get("index") or (_nearest_aci(rgb & 0xFFFFFF) if rgb >> 24 == 0xC2 else _aci(c))), (420, rgb & 0xFFFFFF)]
            if c.get("name"):
                t.append((430, "%s$%s" % (c.get("book", ""), c["name"])))
        return t

    def osnap(self, ref: dict) -> list:
        t = [(1, ref.get("class_name", "AcDbOsnapPointRef")), (72, ref.get("osnap_type", 0))]
        t += [(331, self.hx(o.get("h"))) for o in ref.get("objects") or []]
        t += [(73, ref.get("subent_type", 0)), (91, ref.get("gs_marker", 0))]
        t += [(301, self.hx(o.get("h"))) for o in ref.get("xrefs") or []]
        t += [(40, ref.get("geom_param", 0.0)), (10, ref.get("point", (0, 0, 0)))]
        if "int_subent_type" in ref:
            t += [(332, self.hx(o.get("h"))) for o in ref.get("int_objects") or []]
            t += [(74, ref.get("int_subent_type", 0)), (92, ref.get("int_gs_marker", 0))]
            t += [(302, self.hx(o.get("h"))) for o in ref.get("int_xrefs") or []]
        t.append((75, ref.get("has_last", 0)))
        if ref.get("has_last"):
            t += self.osnap((ref.get("last") or [{}])[0])
        return t

    def o_dimassoc(self, r: dict) -> list:
        t = [(100, "AcDbDimAssoc"), (330, self.hx(r.get("dimension"))), (90, r.get("assoc_flags", 0)), (70, r.get("trans_space", 0)),
             (71, r.get("rotated_type", 0))]
        for ref in r.get("refs") or []:
            t += self.osnap(ref)
        return t

    def o_acdb_textobjectcontextdata_class(self, r: dict) -> list:
        return [(100, "AcDbObjectContextData"), (70, r.get("version", 4)), (290, r.get("default_flag", 0)), (100, "AcDbAnnotScaleObjectContextData"),
                (340, self.hx(r.get("scale"))), (70, r.get("horizontal_mode", 0)), (50, r.get("rotation", 0.0)),
                (10, tuple(r.get("insertion", (0, 0)))[:2]), (11, tuple(r.get("alignment", (0, 0)))[:2])]

    def o_acsh_history_class(self, r: dict) -> list:
        return [(100, "AcDbShHistory"), (90, r.get("major", 33)), (91, r.get("minor", 329)), (360, self.hx(r.get("owner_graph"))),
                (92, r.get("unknown", 0)), (280, r.get("show_history", 0)), (281, r.get("record_history", 0))]

    def o_acdb_blockrepresentation_data(self, r: dict) -> list:
        return [(100, "AcDbBlockRepresentationData"), (70, r.get("version", 1)), (340, self.hx(r.get("block")))]

    def o_acdb_dynamicblockpurgepreventer_version(self, r: dict) -> list:
        return [(100, "AcDbDynamicBlockPurgePreventer"), (70, r.get("version", 1))]

    def o_acdbperssubentmanager(self, r: dict) -> list:
        return [(100, "AcDbPersSubentManager")] + [(90, v) for v in r.get("values") or []]

    def o_acdbassocperssubentmanager(self, r: dict) -> list:
        return [(100, "AcDbAssocPersSubentManager")] + [(90, v) for v in r.get("values") or []] + [(290, r.get("flag", 0))]

    def eval_expr(self, r: dict) -> list:
        t = [(100, "AcDbEvalExpr"), (90, r.get("node_id", 0)), (98, r.get("major", 33)), (99, r.get("minor", 329))]
        vt = r.get("value_type", -9999)
        if vt != -9999:
            t += [(1, ""), (70, vt)]
            if vt and "value" in r:
                v = r["value"]
                if 40 <= vt <= 59 or 140 <= vt <= 149:
                    t.append((140, 1.797693134862314e99 if float(v) >= 1.7976931348623e99 else float(v)))
                elif 330 <= vt <= 369:
                    t.append((vt, self.hx(v)))
                elif 1 <= vt <= 9 or 300 <= vt <= 309:
                    t.append((300, str(v)))
                elif 10 <= vt <= 39:
                    t.append((vt, v))
                else:
                    t.append((vt, int(v)))
        return t

    def block_element(self, r: dict) -> list:
        return self.eval_expr(r) + [(100, "AcDbBlockElement"), (300, r.get("name", "")), (98, r.get("el_major", 33)), (99, r.get("el_minor", 329)),
                                    (1071, r.get("eval_flag", 0))]

    def block_grip(self, r: dict) -> list:
        return self.block_element(r) + [(100, "AcDbBlockGrip"), (91, r.get("bbox_x", 0)), (92, r.get("bbox_y", 0)), (1010, r.get("location", (0, 0, 0))),
                                        (280, r.get("insert_cycling", 0)), (93, r.get("insert_weight", -1))]

    def o_blocklineargrip(self, r: dict) -> list:
        o = r.get("orientation", (0, 0, 0))
        return self.block_grip(r) + [(100, "AcDbBlockLinearGrip"), (140, o[0]), (141, o[1]), (142, o[2])]

    def o_blockvisibilitygrip(self, r: dict) -> list:
        return self.block_grip(r) + [(100, "AcDbBlockVisibilityGrip")]

    def o_blockgriplocationcomponent(self, r: dict) -> list:
        return self.eval_expr(r) + [(100, "AcDbBlockGripExpr"), (91, r.get("grip_type", 0)), (300, r.get("grip_expr", ""))]

    def block_parameter(self, r: dict) -> list:
        return self.block_element(r) + [(100, "AcDbBlockParameter"), (280, r.get("show_properties", 0)), (281, r.get("chain_actions", 0))]

    def o_blocklinearparameter(self, r: dict) -> list:
        t = self.block_parameter(r) + [(100, "AcDbBlock2PtParameter"), (1010, r.get("def_point1", (0, 0, 0))), (1011, r.get("def_point2", (0, 0, 0))),
                                       (170, 4)]
        t += [(91, p.get("v", 0)) for p in (r.get("code_91") or [])[:4]]
        for k, info in enumerate((r.get("prop_infos") or [])[:4]):
            conns = info.get("conns") or []
            t.append((171 + k, len(conns)))
            for c in conns:
                t += [(92 + k, c.get("code", 0)), (301 + k, c.get("name", ""))]
        t += [(177, r.get("code_177", 0)), (100, "AcDbBlockLinearParameter"), (305, r.get("label", "")),
              (306, r.get("description", "")), (140, r.get("offset", 0.0)), (307, ""), (96, r.get("value_flags", 0)), (141, r.get("minimum", 0.0)),
              (142, r.get("maximum", 0.0)), (143, r.get("increment", 0.0)), (175, len(r.get("values") or []))]
        t += [(144, v.get("v", 0.0)) for v in r.get("values") or []]
        return t

    def o_blockvisibilityparameter(self, r: dict) -> list:
        t = self.block_parameter(r) + [(100, "AcDbBlock1PtParameter"), (1010, r.get("def_point", (0, 0, 0))), (93, r.get("prop_id", 0))]
        infos = (r.get("prop_infos") or []) + [{}, {}]
        for count, code, name, info in ((170, 91, 301, infos[0]), (171, 92, 302, infos[1])):
            conns = info.get("conns") or []
            t.append((count, len(conns)))
            for c in conns:
                t += [(code, c.get("code", 0)), (name, c.get("name", ""))]
        ents = [self.hx(e.get("h")) for e in r.get("ents") or []]
        t += [(100, "AcDbBlockVisibilityParameter"), (281, r.get("code_281", 0)), (301, r.get("label", "")), (302, r.get("description", "")),
              (91, r.get("code_91", 0)), (93, len(ents))] + [(331, h) for h in ents]
        states = r.get("states") or []
        t.append((92, len(states)))
        for s in states:
            se = [self.hx(e.get("h")) for e in s.get("ents") or []]
            sp = [self.hx(e.get("h")) for e in s.get("params") or []]
            t += [(303, s.get("name", "")), (94, len(se))] + [(332, h) for h in se] + [(95, len(sp))] + [(333, h) for h in sp]
        return t

    def o_blockscaleaction(self, r: dict) -> list:
        ents = [self.hx(e.get("h")) for e in r.get("ents") or []]
        deps = [d.get("v", 0) for d in r.get("deps") or []]
        conn = lambda k: (r.get(k) or [{}])[0]
        t = self.block_element(r) + [(100, "AcDbBlockAction"), (70, len(deps)), (71, len(ents))]
        t += [(330, h) for h in ents] + [(91, v) for v in deps]
        t += [(1010, r.get("display_location", (0, 0, 0))), (100, "AcDbBlockActionWithBasePt"), (92, conn("conn_x").get("code", 0)),
              (93, conn("conn_y").get("code", 0)), (301, conn("conn_x").get("name", "")), (302, conn("conn_y").get("name", "")),
              (1011, r.get("base_point", (0, 0, 0))), (280, r.get("dependent", 0)), (1012, r.get("base_offset", (0, 0, 0))),
              (100, "AcDbBlockScaleAction")]
        t += [(94 + i, conn(k).get("code", 0)) for i, k in enumerate(("conn_scale", "conn_xscale", "conn_yscale"))]
        t += [(303 + i, conn(k).get("name", "")) for i, k in enumerate(("conn_scale", "conn_xscale", "conn_yscale"))]
        return t

    def sh_node(self, r: dict) -> list:
        t = self.eval_expr(r) + [(100, "AcDbShHistoryNode"), (90, r.get("sh_major", 33)), (91, r.get("sh_minor", 329))]
        mat = [m.get("v", 0.0) for m in r.get("matrix") or []][:16]
        mat += [0.0] * (16 - len(mat))
        t += [(40 + k, math.degrees(v) if 50 <= 40 + k <= 55 else v) for k, v in enumerate(mat)]
        t += _color_tags(62, r.get("color"), 421) + [(92, r.get("step_id", 0)), (347, self.hx(r.get("material"))), (100, "AcDbShPrimitive")]
        return t

    def o_acsh_box_class(self, r: dict) -> list:
        return self.sh_node(r) + [(100, "AcDbShBox"), (90, r.get("prim_major", 33)), (91, r.get("prim_minor", 329)), (40, r.get("length", 0.0)),
                                  (41, r.get("width", 0.0)), (42, r.get("height", 0.0))]

    def blob(self, r: dict, bits_key: str, data_key: str) -> list:
        nbits, data = r.get(data_key) or (0, b"")
        return [(90, nbits)] + [(310, ch) for ch in _chunks(bytes(data))]

    def sweep(self, r: dict, final: str) -> list:
        t = self.sh_node(r) + [(100, "AcDbShSweepBase"), (90, r.get("sweep_major", 33)), (91, r.get("sweep_minor", 329)),
                               (10, r.get("sweep_vector", (0, 0, 0))), (92, r.get("profile_type", 0))]
        t += self.blob(r, "profile_bits", "profile_data")
        t.append((93, r.get("path_type", 0)))
        if r.get("path_type"):
            t += self.blob(r, "path_bits", "path_data")
        t += [(code, r.get(k, 0.0)) for k, code in (("draft_angle", 42), ("draft_start_distance", 43), ("draft_end_distance", 44),
                                                     ("twist_angle", 45), ("scale_factor", 48), ("align_angle", 49))]
        t += [(46, m.get("v", 0.0)) for m in r.get("sweep_matrix") or []] + [(47, m.get("v", 0.0)) for m in r.get("path_matrix") or []]
        t += [(290, r.get("solid", 1)), (70, r.get("sweep_alignment", 0)), (71, r.get("unknown_71", 0))]
        t += [(code, r.get(k, 0)) for k, code in zip(("align_start", "bank", "base_point_set", "sweep_transform_computed", "path_transform_computed"),
                                                     range(292, 297))]
        t += [(11, r.get("reference_vector", (0, 0, 0))), (100, final)]
        return t

    def o_acsh_extrusion_class(self, r: dict) -> list:
        return self.sweep(r, "AcDbShExtrusion")

    def o_acsh_sweep_class(self, r: dict) -> list:
        return self.sweep(r, "AcDbShSweep")

    def sh_spec(self, r: dict) -> list:
        from app.interchange.dwgcodec.fromdoc import DXF_SPECS

        sub, spec = DXF_SPECS[r["_name"]]
        return self.sh_node(r) + [(100, sub)] + self.spec(r, spec)

    o_acsh_cylinder_class = o_acsh_cone_class = o_acsh_wedge_class = o_acsh_sphere_class = sh_spec
    o_acsh_boolean_class = o_acsh_subent_material_class = sh_spec

    def o_acsh_revolve_class(self, r: dict) -> list:
        return self.sh_spec(r) + [(92, r.get("profile_type", 0))] + self.blob(r, "profile_bits", "profile_data")

    def o_acsh_fillet_class(self, r: dict) -> list:
        t = self.sh_spec(r)
        for key, code, cnt in (("edges", 93, 92), ("radii", 41, 94), ("start_setbacks", 42, 95), ("end_setbacks", 43, 96)):
            items = r.get(key) or []
            t += [(cnt, len(items))] + [(code, it.get("v", 0)) for it in items]
        return t

    def o_acsh_loft_class(self, r: dict) -> list:
        t = self.sh_spec(r)
        for key, cnt in (("sections", 94), ("guides", 95)):
            items = r.get(key) or []
            t.append((cnt, len(items)))
            for it in items:
                t += [(92, it.get("type", 0))] + self.blob(it, "bits", "data")
        t.append((93, r.get("path_type", 0)))
        if r.get("path_type"):
            t += self.blob(r, "path_bits", "path_data")
        from app.interchange.dwgcodec.fromdoc import LOFT_TAIL

        return t + self.spec(r, LOFT_TAIL)

    def o_acsh_brep_class(self, r: dict) -> list:
        t = self.sh_node(r) + [(100, "AcDbShBrep"), (290, r.get("acis_empty", 0)), (280, r.get("acis_unknown", 0)), (70, r.get("acis_version", 2))]
        if r.get("acis_version", 2) == 1:
            blocks = r.get("sat_blocks") or []
            t += [(91, len(blocks))]
            for b in blocks:
                t += [(92, len(b))] + [(310, ch) for ch in _chunks(bytes(b))]
            return t + [(93, r.get("acis_end", 0))]
        data = bytes(r.get("sab") or b"")
        return t + [(90, len(data))] + [(310, ch) for ch in _chunks(data)]

    def o_sun(self, r: dict) -> list:
        col = r.get("sun_color") or {}
        t = [(100, "AcDbSun"), (90, r.get("class_version", 1)), (290, r.get("status", 0))] + _color_tags(63, col, 421)
        t += [(40, r.get("intensity", 1.0)), (291, r.get("shadows", 1)), (91, r.get("julian_day", 0)), (92, int(r.get("msecs", 0)) // 1000),
              (292, r.get("dst", 0)), (70, r.get("shadow_type", 0)), (71, r.get("shadow_map_size", 256)), (280, r.get("shadow_softness", 1))]
        ms = int(r.get("msecs", 0)) % 1000
        if ms:
            t.append((93, ms))
        return t

    def o_renderglobal(self, r: dict) -> list:
        from app.interchange.dwgcodec.fromdoc import DXF_SPECS

        sub, spec = DXF_SPECS["RENDERGLOBAL"]
        return [(100, sub)] + self.spec(r, spec)

    def plain_spec(self, r: dict) -> list:
        from app.interchange.dwgcodec.fromdoc import DXF_SPECS

        sub, spec = DXF_SPECS[r["_name"]]
        return [(100, sub)] + self.spec(r, spec)

    o_skylight_background = o_renderentry = plain_spec

    def o_mentalrayrendersettings(self, r: dict) -> list:
        from app.interchange.dwgcodec.fromdoc import DXF_SPECS, RENDER_SETTINGS

        sub, spec = DXF_SPECS["MENTALRAYRENDERSETTINGS"]
        return [(100, "AcDbRenderSettings")] + self.spec(r, RENDER_SETTINGS) + [(100, sub)] + self.spec(r, spec)

    def o_acad_evaluation_graph(self, r: dict) -> list:
        t = [(100, "AcDbEvalGraph"), (96, r.get("last_node", 0)), (97, r.get("last_edge", 0))]
        for nd in r.get("nodes") or []:
            t += [(91, nd.get("index", 0)), (93, nd.get("flags", 0)), (95, nd.get("next", 0)), (360, self.hx(nd.get("expr")))]
            t += [(92, e.get("v", -1)) for e in nd.get("edges") or []]
        for ed in r.get("edges") or []:
            t += [(92, ed.get("id", 0)), (93, ed.get("flags", 0)), (94, ed.get("count", 0)), (91, ed.get("from", 0)), (91, ed.get("to", 0))]
            t += [(92, e.get("v", -1)) for e in ed.get("links") or []]
        return t

    def spec(self, r: dict, spec) -> list:
        t = []
        for code, key, kind in spec:
            if key is None:
                t.append((code, kind))
                continue
            v = r.get(key)
            if kind == "h":
                t.append((code, self.hx(v)))
            elif kind == "c":
                t.append((code, _aci(v)))
            elif kind == "d":
                t.append((code, float(v or 0.0)))
            elif kind == "s":
                t.append((code, str(v or "")))
            elif kind == "p":
                t.append((code, tuple(v or (0.0, 0.0, 0.0))))
            else:
                t.append((code, int(v or 0)))
        return t

    def view_style(self, r: dict, name: str, spec) -> list:
        t = [(100, "AcDbModelDocViewStyle"), (70, r.get("mdoc_version", 0)), (3, r.get("description", "")), (290, r.get("modified_for_recompute", 0))]
        if "display_name" in r:
            t += [(300, r.get("display_name", "")), (90, r.get("mdoc_flags", 0))]
        return t + [(100, name)] + self.spec(r, spec)

    def o_acdbdetailviewstyle(self, r: dict) -> list:
        line = lambda p: ((340, p + "_ltype", "h"), (90, p + "_lweight", "i"), (62, p + "_color", "c"))
        spec = (((70, "class_version", "i"), (71, None, 0), (90, "flags", "i"), (71, None, 1), (340, "id_style", "h"), (62, "id_color", "c"),
                 (40, "id_height", "d"), (340, "arrow_block", "h"), (62, "arrow_color", "c"), (40, "arrow_size", "d"), (300, "id_exclude_chars", "s"),
                 (40, "id_offset", "d"), (280, "id_placement", "i"), (71, None, 2)) + line("boundary")
                + ((71, None, 3), (340, "label_style", "h"), (62, "label_color", "c"), (40, "label_height", "d"), (90, "label_attachment", "i"),
                   (40, "label_offset", "d"), (90, "label_alignment", "i"), (300, "label_pattern", "s"), (71, None, 4))
                + line("connection") + line("border") + ((280, "model_edge", "i"),))
        return self.view_style(r, "AcDbDetailViewStyle", spec)

    def o_acdbsectionviewstyle(self, r: dict) -> list:
        line = lambda p: ((340, p + "_ltype", "h"), (90, p + "_lweight", "i"), (62, p + "_color", "c"))
        spec = (((70, "class_version", "i"), (71, None, 0), (90, "flags", "i"), (71, None, 1), (340, "id_style", "h"), (62, "id_color", "c"),
                 (40, "id_height", "d"), (340, "arrow_start_block", "h"), (340, "arrow_end_block", "h"), (62, "arrow_color", "c"),
                 (40, "arrow_size", "d"), (300, "id_exclude_chars", "s"), (40, "id_offset", "d"), (90, "id_position", "i"),
                 (40, "arrow_extension", "d"), (90, "arrow_position", "i"), (71, None, 2)) + line("plane") + line("bend")
                + ((40, "bend_length", "d"), (40, "end_overshoot", "d"), (40, "end_length", "d"), (71, None, 3), (340, "label_style", "h"),
                   (62, "label_color", "c"), (40, "label_height", "d"), (90, "label_attachment", "i"), (40, "label_offset", "d"),
                   (90, "label_alignment", "i"), (300, "label_pattern", "s"), (71, None, 4), (62, "hatch_color", "c"), (62, "hatch_bg_color", "c"),
                   (300, "hatch_pattern", "s"), (40, "hatch_scale", "d"), (90, "hatch_transparency", "i"), (290, "unknown_290a", "i"),
                   (290, "unknown_290b", "i")))
        angles = [a.get("v", 0.0) for a in r.get("hatch_angles") or []]
        return self.view_style(r, "AcDbSectionViewStyle", spec) + [(90, len(angles))] + [(40, a) for a in angles]

    def o_datatable(self, r: dict) -> list:
        cols = r.get("cols") or []
        t = [(100, "ACDBDATATABLE" if self.doc.dxfversion < "AC1018" else "AcDbDataTable"), (70, r.get("flags", 0)), (90, len(cols)),
             (91, r.get("nrows", 0)), (1, r.get("name", ""))]
        for col in cols:
            kind = col.get("type", 1)
            code = {1: 93, 2: 40, 6: 360}.get(kind)
            if code is None:
                return None
            t += [(92, kind), (2, col.get("name", ""))]
            for cell in col.get("cells") or []:
                v = cell.get("value")
                t.append((code, self.hx(v) if kind == 6 else v))
        return t

    def o_spatial_filter(self, r: dict) -> list:
        pts = [tuple(p["p"])[:2] for p in r.get("points") or []]
        t = [(100, "AcDbFilter"), (100, "AcDbSpatialFilter"), (70, len(pts))] + [(10, p) for p in pts]
        t += [(210, r.get("extrusion", (0, 0, 1))), (11, r.get("origin", (0, 0, 0))), (71, r.get("display_boundary", 1)), (72, r.get("front_clip", 0))]
        if r.get("front_clip"):
            t.append((40, r.get("front_dist", 0.0)))
        t.append((73, r.get("back_clip", 0)))
        if r.get("back_clip"):
            t.append((41, r.get("back_dist", 0.0)))
        t += [(40, m.get("v", 0.0)) for m in r.get("inverse_block") or []] + [(40, m.get("v", 0.0)) for m in r.get("clip_bound") or []]
        return t

    def o_sortentstable(self, r: dict) -> list:
        block = self.hx(r.get("block"))
        t = [(100, "AcDbSortentsTable"), (330, block)]
        given = {_ref(en.get("ent")): _ref(en.get("sort")) for en in r.get("entries") or []}
        source = self.ctx["source"]
        for e in next((s for s in self.doc.blocks if s.block_record_handle == block), ()):
            h = source.get(e.dxf.handle)
            if h is not None and given.get(h, h) != int(e.dxf.handle, 16):
                t += [(331, e.dxf.handle), (5, "%X" % given.get(h, h))]
        return t

    def o_rastervariables(self, r: dict) -> list:
        return [(100, "AcDbRasterVariables"), (90, r.get("class_version", 0)), (70, r.get("display_frame", 1)), (71, r.get("display_quality", 1)),
                (72, r.get("units", 0))]

    def o_wipeoutvariables(self, r: dict) -> list:
        return [(100, "AcDbWipeoutVariables"), (70, r.get("display_frame", 0))]

    def o_group(self, r: dict) -> list:
        t = [(100, "AcDbGroup"), (300, r.get("name", "")), (70, r.get("unnamed", 1)), (71, r.get("selectable", 1))]
        for en in r.get("entities") or []:
            x = self.x(en.get("h"))
            if x:
                t.append((340, x))
        return t

    def mline_ltype(self, item: dict) -> str:
        if "ltype" in item:
            return self.ltype_name(item.get("ltype"))
        i = int(item.get("ltindex", 32767))
        if i == 32767:
            return "BYLAYER"
        if i == 32766:
            return "BYBLOCK"
        ents = self.ctx.get("ltype_entries") or []
        return self.ctx["ltypes"].get(ents[i], "BYLAYER") if 0 <= i < len(ents) else "BYLAYER"

    def o_mlinestyle(self, r: dict) -> list:
        lines = r.get("lines") or []
        t = [(100, "AcDbMlineStyle"), (2, r.get("name", "Standard")), (70, r.get("flags", 0)), (3, r.get("desc", "")), (62, _aci(r.get("fill_color"))),
             (51, math.degrees(r.get("start_angle", math.pi / 2))), (52, math.degrees(r.get("end_angle", math.pi / 2))), (71, len(lines))]
        for ln in lines:
            t += [(49, ln.get("offset", 0.0)), (62, _aci(ln.get("color"))), (6, self.mline_ltype(ln))]
        return t

    def o_mleaderstyle(self, r: dict) -> list:
        sc = r.get("block_scale", (1.0, 1.0, 1.0))
        t = [(100, "AcDbMLeaderStyle")]
        if self.new:
            t.append((179, r.get("version", 2)))
        t += [(170, r.get("content_type", 2)), (171, r.get("multileader_order", 1)), (172, r.get("leader_order", 0)), (90, r.get("max_points", 2)),
              (40, r.get("first_angle", 0.0)), (41, r.get("second_angle", 0.0)), (173, r.get("leader_type", 1)),
              (91, _raw_color(r.get("leader_color"))), (340, self.hx(r.get("leader_ltype"))), (92, r.get("leader_lweight", -2)),
              (290, r.get("landing_enabled", 1)), (42, r.get("landing_gap", 0.0)), (291, r.get("dogleg_enabled", 1)),
              (43, r.get("landing_distance", 0.0)), (3, r.get("description", "Standard")), (341, self.hx(r.get("arrow_block"))),
              (44, r.get("arrow_size", 0.0)), (300, r.get("text_default", "")), (342, self.hx(r.get("text_style"))),
              (174, r.get("left_attachment", 1)), (178, r.get("right_attachment", 1)), (175, r.get("text_angle_type", 1)),
              (176, r.get("text_alignment", 0)), (93, _raw_color(r.get("text_color"))), (45, r.get("text_height", 0.0)),
              (292, r.get("text_frame", 0)), (297, r.get("text_align_left", 0)), (46, r.get("align_space", 0.0)),
              (343, self.hx(r.get("block"))), (94, _raw_color(r.get("block_color"))), (47, sc[0]), (49, sc[1]), (140, sc[2]),
              (293, r.get("block_scale_enabled", 1)), (141, r.get("block_rotation", 0.0)), (294, r.get("block_rotation_enabled", 1)),
              (177, r.get("block_connection", 0)), (142, r.get("scale", 1.0)), (295, r.get("annotative", 0)), (296, r.get("changed", 0)),
              (143, r.get("break_size", 0.0))]
        if self.new:
            t += [(271, r.get("attachment_direction", 0)), (272, r.get("bottom_attachment", 9)), (273, r.get("top_attachment", 9))]
            if "text_extended" in r:
                t.append((298, r["text_extended"]))
        return [x for x in t if not (x[0] in (341, 343) and x[1] == "0")]

    def n_material(self, r: dict) -> dict:
        a = {"name": r.get("name", ""), "description": r.get("description", "")}
        for key in ("ambient", "diffuse", "specular"):
            c = (r.get(key) or [{}])[0]
            a[key + "_color_method"] = int(c.get("method", 0))
            a[key + "_color_factor"] = float(c.get("factor", 1.0))
            if c.get("method") == 1:
                v = int(c.get("rgb", 0)) & 0xFFFFFFFF
                a[key + "_color_value"] = v - 0x100000000 if v >= 0x80000000 else v
        for key in ("diffuse", "specular", "reflection", "opacity", "bump", "refraction"):
            m = (r.get(key + "_map") or [{}])[0]
            a[key + "_map_blend_factor"] = float(m.get("blend", 1.0))
            a[key + "_map_source"] = int(m.get("source", 1))
            a[key + "_map_file_name"] = str(m.get("filename", "") or "")
            a[key + "_map_projection_method"] = int(m.get("projection", 1))
            a[key + "_map_tiling_method"] = int(m.get("tiling", 1))
            a[key + "_map_auto_transform_method"] = int(m.get("autotransform", 1))
        a.update(specular_gloss_factor=float(r.get("gloss", 0.5)), opacity=float(r.get("opacity", 1.0)),
                 refraction_index=float(r.get("refraction_index", 1.0)))
        if "channel_flags" in r:
            a.update(color_bleed_scale=float(r.get("color_bleed_scale", 0.0)), indirect_dump_scale=float(r.get("indirect_bump_scale", 0.0)),
                     reflectance_scale=float(r.get("reflectance_scale", 0.0)), channel_flags=int(r.get("channel_flags", 63)),
                     illumination_model=int(r.get("mode", 0)))
            if float(r.get("reflectance_scale", 0.0)):
                a["reflectivity"] = float(r["reflectance_scale"])
            if float(r.get("color_bleed_scale", 0.0)):
                a["translucence"] = float(r["color_bleed_scale"])
        return a

    def material_matrices(self, e, r: dict) -> None:
        from ezdxf.math import Matrix44

        for key, attr in (("diffuse", "diffuse_mapper_matrix"), ("specular", "specular_mapper_matrix"), ("reflection", "reflexion_mapper_matrix"),
                          ("opacity", "opacity_mapper_matrix"), ("bump", "bump_mapper_matrix"), ("refraction", "refraction_mapper_matrix")):
            vals = [x.get("v", 0.0) for x in ((r.get(key + "_map") or [{}])[0].get("matrix") or [])]
            if len(vals) == 16 and vals != [1.0 if i % 5 == 0 else 0.0 for i in range(16)]:
                setattr(e, attr, Matrix44(vals))

    def o_visualstyle(self, r: dict) -> list:
        from app.interchange.dwgcodec import objects as OB

        t = [(100, "AcDbVisualStyle"), (2, r.get("description", "")), (70, r.get("style_type", 0))]
        if "props" not in r and self.new:
            props = []
            for name in VS_PROPS:
                v = r.get(name, 0)
                props.append({"value": abs(float(v)) if name in ("face_opacity", "face_specular") else v, "flag": 1})
            r = dict(r, props=props, ext_version=2)
        if "props" in r:
            kinds = (OB.VS_2010 if self.ver < 2013 or len(r["props"]) < 58 else OB.VS_2013).split()
            t += [(177, 3 if len(kinds) >= 58 else r.get("ext_version", 2)), (291, r.get("internal", 0))]
            if self.new and len(kinds) >= 58:
                t.append((70, len(kinds)))
            for kind, p in zip(kinds, r["props"]):
                v = p.get("value")
                if kind == "CMC":
                    t += _color_tags(62, v)
                elif kind == "BD":
                    t.append((40, v))
                elif kind == "T":
                    t.append((1, v))
                elif kind == "B":
                    t.append((290, v))
                else:
                    t.append((90, v))
                t.append((176, p.get("flag", 0)))
            return t
        for kind, name in OB.VS_OLD:
            code = VS_OLD_CODES[name]
            v = r.get(name)
            if kind == "CMC":
                if code == 63:
                    t.append((62, 5))
                t.append((code, _aci(v)))
            else:
                t.append((code, v if v is not None else 0))
        t += [(291, r.get("internal", 0)), (45, 0.0)]
        return t

    def tablestyle_rows(self, r: dict) -> list:
        if "rows" in r:
            return r["rows"]
        styles = {s.get("name"): s for s in r.get("styles") or []}
        rows = []
        for name in ("_DATA", "_TITLE", "_HEADER"):
            s = styles.get(name) or {}
            cf = (s.get("content") or [{}])[0]
            bg = s.get("background") or {}
            none = (int(bg.get("rgb", 0)) & 0xFFFFFFFF) >> 24 == 0xC8
            borders = []
            bmap = {b.get("edge"): b for b in s.get("borders") or []}
            for k in range(6):
                b = bmap.get(1 << k) or {}
                borders.append({"lineweight": b.get("lineweight", -2), "visible": 0 if b.get("invisible") else 1, "color": b.get("color") or {}})
            rows.append({"text_style": cf.get("text_style"), "text_height": cf.get("text_height", 0.18), "alignment": cf.get("alignment", 1),
                         "text_color": cf.get("content_color") or {}, "fill_color": {"index": 7} if none else bg, "bg_enabled": 0 if none else 1,
                         "data_type": cf.get("value_data_type", 512), "unit_type": cf.get("value_unit_type", 0), "format": cf.get("value_format", ""),
                         "borders": borders})
        return rows

    def o_tablestyle(self, r: dict) -> list:
        t = [(100, "AcDbTableStyle")]
        if self.new:
            t.append((280, 0))
        ts = (r.get("table_style") or [{}])[0]
        t += [(3, r.get("description", "")), (70, r.get("flow", 0)), (71, r.get("flags", 0)), (40, r.get("hmargin", ts.get("margin_horizontal", 0.06))),
              (41, r.get("vmargin", ts.get("margin_vertical", 0.06))), (280, r.get("suppress_title", 0)), (281, r.get("suppress_header", 0))]
        for row in self.tablestyle_rows(r):
            t += [(7, self.style_name(row.get("text_style"))), (140, row.get("text_height", 0.18)), (170, row.get("alignment", 1))]
            t += [(62, _aci(row.get("text_color"))), (63, _aci(row.get("fill_color"))), (283, row.get("bg_enabled", 0))]
            if self.new:
                t += [(90, row.get("data_type", 512)), (91, row.get("unit_type", 0)), (1, row.get("format", ""))]
            for k, b in enumerate((row.get("borders") or [])[:6]):
                t += [(274 + k, b.get("lineweight", -2)), (284 + k, b.get("visible", 1)), (64 + k, _aci(b.get("color")))]
        return t

    def cellstyles(self, styles: list) -> list:
        t = [(100, "AcDbCellStyleMap"), (90, len(styles))]
        for s in styles:
            t += self.table_format("CELLSTYLE", s)
            t += [(1, "CELLSTYLE_BEGIN"), (90, s.get("id", 0)), (91, s.get("class", 0)), (300, s.get("name", "")), (309, "CELLSTYLE_END")]
        return t

    def o_cellstylemap(self, r: dict) -> list:
        return self.cellstyles(r.get("styles") or [])

    def o_tablecontent(self, r: dict) -> list:
        return self.table_content(r)

    def o_tablegeometry(self, r: dict) -> list:
        cells = r.get("cells") or []
        t = [(100, "AcDbTableGeometry"), (90, r.get("nrows", 0)), (91, r.get("ncols", 0)), (92, len(cells))]
        for c in cells:
            cont = c.get("contents") or []
            t += [(93, c.get("flags", 0)), (40, c.get("width", 0.0)), (41, c.get("height", 0.0)), (330, self.hx(c.get("unknown"))), (94, len(cont))]
            for k in cont:
                t += [(10, k.get("top_left", (0, 0, 0))), (11, k.get("center", (0, 0, 0))), (43, k.get("content_width", 0.0)),
                      (44, k.get("content_height", 0.0)), (45, k.get("width", 0.0)), (46, k.get("height", 0.0)), (95, k.get("flags", 0))]
        return t

    def plan(self, predicted: set) -> None:
        from ezdxf.entities.dictionary import Dictionary

        doc = self.doc
        recs = self.recs
        root = next((h for h, r in sorted(recs.items()) if r.get("_name") == "DICTIONARY" and not _ref(r.get("owner"))
                     and any(en.get("name") == "ACAD_GROUP" for en in r.get("entries") or [])), 0)
        merged = self.merged = {}
        replace = self.replace = {}

        def merge(dh: int, edict) -> None:
            self.target[dh] = edict.dxf.handle
            merged[dh] = edict
            for en in recs[dh].get("entries") or []:
                ch = _ref(en.get("h"))
                cr = recs.get(ch)
                if cr is None or ch in self.target:
                    continue
                name = en.get("name", "")
                key = next((k for k in edict.keys() if str(k).upper() == name.upper()), None)
                ex = edict.get(key) if key is not None else None
                if ex is None:
                    continue
                name = key
                if isinstance(ex, Dictionary) and cr.get("_name") in ("DICTIONARY", "ACDBDICTIONARYWDFLT"):
                    merge(ch, ex)
                elif self.emits(cr.get("_name", "")) and cr.get("_name") not in ("DICTIONARY", "ACDBDICTIONARYWDFLT"):
                    replace[ch] = (edict, name, ex)
                else:
                    self.target[ch] = ex.dxf.handle

        if root in recs:
            merge(root, doc.rootdict)
        cand = {h: r for h, r in recs.items() if not r.get("_entity") and self.emits(r.get("_name", "")) and h not in self.target}
        owners = set(self.target)
        imported = self.imported = []
        while True:
            grew = False
            for h, r in cand.items():
                if h in owners:
                    continue
                own = _ref(r.get("owner"))
                if own in owners or ("%X" % own) in predicted:
                    owners.add(h)
                    imported.append(h)
                    grew = True
            if not grew:
                break
        self.owners = owners
        for h in imported:
            k = "%X" % h
            self.assigned[h] = k if k not in doc.entitydb and k not in predicted else doc.entitydb.next_handle()

    def emits(self, name: str) -> bool:
        return hasattr(self, "o_" + name.lower()) or hasattr(self, "n_" + name.lower()) or self.carried(name)

    def carried(self, name: str) -> bool:
        from ezdxf.entities import factory

        return bool(name) and name in self.cpp and (name in dwgraw.ALSO or name not in factory.ENTITY_CLASSES) and name not in DXF_NAMES and not name.startswith("TYPE_")

    def native(self, name: str, r: dict, handle: str):
        from ezdxf.entities import factory

        attribs = getattr(self, "n_" + name.lower())(r)
        attribs.update(handle=handle, owner=self.hx(r.get("owner")))
        e = factory.create_db_entry(name, attribs, self.doc)
        if name == "MATERIAL":
            self.material_matrices(e, r)
        rs =[x for x in (self.x(v) for v in r.get("reactor_handles") or []) if x]
        if rs:
            e.set_reactors(rs)
        for app, tags in self.xdata(r):
            e.set_xdata(app, tags)
        return e

    def run(self) -> None:
        from ezdxf.entities.dictionary import Dictionary

        doc = self.doc
        recs = self.recs
        merged = self.merged
        late = {}
        for dh, edict in list(merged.items()):
            for en in recs[dh].get("entries") or []:
                ch = _ref(en.get("h"))
                name = en.get("name", "")
                if ch not in self.assigned or ch in self.replace or name not in edict:
                    continue
                ex = edict.get(name)
                self.assigned[ch] = ex.dxf.handle
                cr = recs[ch]
                if ex.dxftype() == "RASTERVARIABLES" and cr.get("_name") == "RASTERVARIABLES":
                    ex.dxf.frame = cr.get("display_frame", 1)
                    ex.dxf.quality = cr.get("display_quality", 1)
                    ex.dxf.units = cr.get("units", 0)
                elif ex.dxftype() == "WIPEOUTVARIABLES" and cr.get("_name") == "WIPEOUTVARIABLES":
                    ex.dxf.frame = cr.get("display_frame", 0)
                if isinstance(ex, Dictionary) and recs[ch].get("_name") in ("DICTIONARY", "ACDBDICTIONARYWDFLT"):
                    late[ch] = ex
        for ch, ex in late.items():
            merged[ch] = ex
        for ch, (edict, name, ex) in self.replace.items():
            if ch in self.owners:
                edict.discard(name)
                if ex.is_alive:
                    doc.objects.delete_entity(ex)
        loaded = []
        for h in self.imported:
            r = recs[h]
            if self.assigned[h] in doc.entitydb:
                continue
            try:
                if hasattr(self, "n_" + r["_name"].lower()):
                    e = self.native(r["_name"], r, self.assigned[h])
                    doc.objects.add_object(e)
                    self.made[h] = e
                    continue
                tags = self.common(r["_name"], r, self.assigned[h])
                if tags is None:
                    self.skipped[r["_name"]] += 1
                    continue
                e = self.load(tags)
                doc.objects.add_object(e)
                loaded.append(e)
                self.made[h] = e
            except (ValueError, TypeError, KeyError, IndexError, AttributeError, ezdxf.DXFError) as err:
                self.skipped["%s (%s)" % (r["_name"], str(err)[:40])] += 1
        commands = [e.post_load_hook(doc) for e in loaded]
        for cmd in commands:
            if cmd is not None:
                cmd()
        for h, e in self.made.items():
            if e.dxftype() == "GROUP":
                ents = [doc.entitydb.get(x) for x in (self.x(en.get("h")) for en in recs[h].get("entities") or []) if x]
                try:
                    e.set_data([x for x in ents if x is not None and x.is_alive])
                except (ezdxf.DXFError, ValueError, TypeError):
                    pass
        for dh, edict in merged.items():
            for en in recs[dh].get("entries") or []:
                ch = _ref(en.get("h"))
                obj = self.made.get(ch)
                name = en.get("name", "")
                if obj is not None and name not in edict:
                    edict[name] = obj
        self.link()
        self.cellstylemaps()

    def link(self) -> None:
        from ezdxf.entities.xdict import ExtensionDict

        db = self.doc.entitydb
        for h, r in self.recs.items():
            xd = self.made.get(_ref(r.get("xdic")))
            if xd is None or xd.dxftype() != "DICTIONARY":
                continue
            owner = self.x(h)
            e = db.get(owner) if owner else None
            if e is None or not e.is_alive:
                continue
            if getattr(e, "has_extension_dict", False):
                ex = e.get_extension_dict().dictionary
                for k, v in list(xd.items()):
                    if k not in ex:
                        ex[k] = v
                        v.dxf.owner = ex.dxf.handle
                continue
            xd.dxf.owner = e.dxf.handle
            e.extension_dict = ExtensionDict(xd)

    def cellstylemaps(self) -> None:
        for h, r in self.recs.items():
            if r.get("_name") != "TABLESTYLE" or not r.get("styles"):
                continue
            ts = self.made.get(h)
            if ts is None:
                continue
            xd = ts.get_extension_dict() if ts.has_extension_dict else ts.new_extension_dict()
            key = "ACAD_ROUNDTRIP_2008_TABLESTYLE_CELLSTYLEMAP"
            if key in xd.dictionary:
                continue
            handle = self.doc.entitydb.next_handle()
            tags = [(0, "CELLSTYLEMAP"), (5, handle), (102, "{ACAD_REACTORS"), (330, xd.dictionary.dxf.handle), (102, "}"),
                    (330, xd.dictionary.dxf.handle)] + self.cellstyles(r["styles"])
            try:
                e = self.load(tags)
            except (ValueError, TypeError, KeyError, ezdxf.DXFError):
                self.skipped["CELLSTYLEMAP"] += 1
                continue
            self.doc.objects.add_object(e)
            xd.dictionary[key] = e

    def details(self, e, r: dict) -> None:
        n, d = r.get("_name"), e.dxf
        if r.get("thickness") and d.is_supported("thickness"):
            d.thickness = float(r["thickness"])
        if n == "LWPOLYLINE" and int(r.get("flag", 0)) & 256 and e.dxftype() == "LWPOLYLINE":
            d.flags = int(d.get("flags", 0)) | 128
        elif n == "POLYLINE_2D" and int(r.get("flags", 0)) & 128 and e.dxftype() == "POLYLINE":
            d.flags = int(d.get("flags", 0)) | 128
        elif n in ("ATTDEF", "ATTRIB") and e.dxftype() == n:
            d.flags = int(r.get("flags", 0)) & 15
            if r.get("lock_position") and self.doc.dxfversion >= "AC1021":
                d.lock_position = 1
        elif n == "MTEXT" and e.dxftype() == "MTEXT":
            self.mtext_details(d, r)
            cols = mtextcolumns.of_record(r)
            if cols is not None and self.doc.dxfversion >= "AC1032" and not e.has_columns:
                e.setup_columns(cols)
        elif n == "IMAGE" and e.dxftype() == "IMAGE":
            d.brightness, d.contrast, d.fade = (max(0, min(100, int(r.get(k, v)))) for k, v in (("brightness", 50), ("contrast", 50), ("fade", 0)))
        elif n == "SPLINE" and e.dxftype() == "SPLINE":
            if float(r.get("fit_tol") or 0.0) > 1e-9:
                d.fit_tolerance = float(r["fit_tol"])
            for app, rows in self.all_xdata(r) if r.get("eed") else ():
                if dwgfit.is_mark(app, rows):
                    dwgfit.given_back(e, rows)
        elif n == "POINT" and r.get("x_angle") and e.dxftype() == "POINT":
            d.angle = math.degrees(float(r["x_angle"]))
        elif n == "LEADER" and e.dxftype() == "LEADER":
            d.path_type = 1 if r.get("path_type") else 0
            style = self.ctx["dimstyles"].get(_ref(r.get("dimstyle")))
            if style:
                d.dimstyle = style
            note = self.x(r.get("annotation"))
            if note and int(r.get("annot_type", 3)) in (0, 1, 2):
                d.annotation_type, d.annotation_handle = int(r["annot_type"]), note
            for k, src in (("text_height", "box_height"), ("text_width", "box_width"), ("hookline_direction", "hook_xdir"), ("horizontal_direction", "xdir"),
                           ("leader_offset_block_ref", "offset_block"), ("leader_offset_annotation_placement", "endpt_proj")):
                if r.get(src):
                    d.set(k, r[src])
        elif n == "VIEWPORT" and e.dxftype() == "VIEWPORT":
            d.flags = int(r.get("status", 0))
            d.circle_zoom = int(r.get("circle_zoom", 100))
            names = [self.ctx["layers"].get(_ref(x)) for x in r.get("frozen") or []]
            if any(names):
                e.frozen_layers = [x for x in names if x]
            clip = self.x(r.get("clip"))
            if clip:
                d.clipping_boundary_handle = clip
        elif n == "HATCH" and e.dxftype() == "HATCH":
            self.hatch_details(e, r)

    def mtext_details(self, d, r: dict) -> None:
        d.line_spacing_style = 2 if r.get("ls_style") == 2 else 1
        if 0.25 <= float(r.get("ls_factor", 1.0)) <= 4.0:
            d.line_spacing_factor = float(r.get("ls_factor", 1.0))
        d.flow_direction = int(r.get("direction") or 1)
        if r.get("rect_height"):
            d.defined_height = float(r["rect_height"])
        flags = int(r.get("bg_flags") or 0)
        if not flags & 0x13:
            return
        d.bg_fill = flags
        d.box_fill_scale = float(r.get("bg_scale", 1.5))
        col = r.get("bg_color") or {}
        rgb = int(col.get("rgb", 0)) & 0xFFFFFFFF
        d.bg_fill_color = _aci(col)
        if rgb >> 24 == 0xC2:
            d.bg_fill_true_color = rgb & 0xFFFFFF
        if r.get("bg_transparency"):
            d.bg_fill_transparency = int(r["bg_transparency"])

    def hatch_details(self, e, r: dict) -> None:
        if int(r.get("gradient") or 0):
            cols = [_rgb(g.get("rgb", 0)) for g in r.get("gradient_colors") or []]
            name = str(r.get("gradient_name") or "LINEAR").upper()
            if cols:
                e.set_gradient(cols[0], cols[-1], rotation=math.degrees(float(r.get("gradient_angle", 0.0))), centered=float(r.get("gradient_shift", 0.0)),
                               one_color=int(r.get("gradient_single", 0)), tint=float(r.get("gradient_tint", 0.0)), name=name)
        if r.get("associative") and len(r.get("paths") or []) == len(e.paths):
            links = [[self.x(b) for b in p.get("boundary") or []] for p in r["paths"]]
            if any(links) and all(all(row) for row in links):
                e.dxf.associative = 1
                for path, row in zip(e.paths, links):
                    path.source_boundary_objects = row

    def extras(self) -> None:
        db = self.doc.entitydb
        for h, r in self.recs.items():
            if r.get("_name") == "VIEW" and self.x(h) and self.x(r.get("visual_style")):
                v = db.get(self.x(h))
                if v is not None and v.dxf.is_supported("visual_style_handle"):
                    v.dxf.visual_style_handle = self.x(r.get("visual_style"))
            if r.get("_name") in ("VPORT", "UCS", "LAYER") and self.target.get(h):
                v = db.get(self.target[h])
                if v is None:
                    continue
                for key, attr in (("visual_style", "visual_style_handle"), ("background", "background_handle"), ("named_ucs", "ucs_handle"),
                                  ("base_ucs", "base_ucs_handle"), ("sun", "sun_handle")):
                    x = self.x(r.get(key))
                    if x and v.dxf.is_supported(attr):
                        v.dxf.set(attr, x)
                for app, tags in self.xdata(r):
                    if not v.has_xdata(app):
                        v.set_xdata(app, tags)
        for k, h in [(k, int(k, 16)) for k in self.ctx["kept"]] + [(k, h) for h, k in self.ctx["moved"].items()]:
            e = db.get(k)
            r = self.recs.get(h)
            if e is None or r is None or not e.is_alive:
                continue
            d = e.dxf
            try:
                self.details(e, r)
                lw = int(r.get("lineweight", 29))
                if 0 <= lw < len(LWEIGHTS) and d.is_supported("lineweight"):
                    d.lineweight = LWEIGHTS[lw]
                elif lw == 30 and d.is_supported("lineweight"):
                    d.lineweight = -2
                elif lw == 31 and d.is_supported("lineweight"):
                    d.lineweight = -3
                c = r.get("color") or {}
                if c.get("flags", 0) & 0x2000 and "alpha" in c and d.is_supported("transparency"):
                    d.transparency = int(c["alpha"])
                book = self.recs.get(_ref(r.get("color_book")))
                if book is not None and book.get("_name") == "DBCOLOR" and d.is_supported("color_name"):
                    bc = book.get("color") or {}
                    if bc.get("name"):
                        d.color_name = "%s$%s" % (bc.get("book", ""), bc["name"])
                    rgb = int(bc.get("rgb", 0)) & 0xFFFFFFFF
                    if rgb >> 24 == 0xC2:
                        d.true_color = rgb & 0xFFFFFF
                if abs(float(r.get("ltype_scale", 1.0)) - 1.0) > 1e-12 and d.is_supported("ltscale"):
                    d.ltscale = float(r["ltype_scale"])
                if r.get("material_flags") == 3 and d.is_supported("material_handle"):
                    m = self.x(r.get("material"))
                    if m:
                        d.material_handle = m
                for key, attr in (("history", "history_handle"), ("sun", "sun_handle"), ("visual_style", "visual_style_handle"), ("background", "background_handle"), ("shadeplot", "shade_plot_handle")):
                    x = self.x(r.get(key)) if key in r else None
                    if x and d.is_supported(attr) and x in db:
                        d.set(attr, x)
                for app, tags in self.xdata(r):
                    if not e.has_xdata(app):
                        e.set_xdata(app, tags)
                for rh in r.get("reactor_handles") or []:
                    x = self.x(rh)
                    if x:
                        e.append_reactor_handle(x)
            except (ValueError, TypeError, ezdxf.DXFError) as err:
                self.skipped["%s extras (%s)" % (r.get("_name"), str(err)[:30])] += 1
