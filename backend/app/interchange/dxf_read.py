import copy
import io
import logging
import math
import os
from types import SimpleNamespace

import ezdxf
from ezdxf import recover as ezrecover
from ezdxf.lldxf import const as ZC

from app.core import plaintext
from app.doc import scene_objs
from app.doc.entities import Entity
from app.interchange import dxfcommon as C
from app.interchange import draworder, dwgkept, dxfgroups, dxfobjs, dxfquick, dxftext, facewire, fieldtext, mtextcolumns, multiattrib, ocs, sheetfile, tilted
from app.interchange import dxfw_tables as TB
from app.interchange.errors import InterchangeError, Report
from app.text import linepattern

QUICK = True
MAX_FILE = 512 * 1024 * 1024
CUT_OFF = "This file is cut off before its end, so objects are missing from the drawing. Use another copy of the file if you have one, and do not save over this one."
ACIS_SURFACES = {"SURFACE", "EXTRUDEDSURFACE", "LOFTEDSURFACE", "REVOLVEDSURFACE", "SWEPTSURFACE"}
HANDLED = {"LINE", "POINT", "CIRCLE", "ARC", "ELLIPSE", "RAY", "XLINE", "SOLID", "TRACE", "LWPOLYLINE", "POLYLINE", "SPLINE", "TEXT", "MTEXT", "ATTDEF", "INSERT", "HATCH", "DIMENSION", "LEADER", "MULTILEADER", "MLINE", "WIPEOUT", "VIEWPORT", "ACAD_TABLE", "IMAGE", "PDFUNDERLAY"}


def _v3(p):
    return [float(p[0]), float(p[1]), float(p[2]) if len(p) > 2 else 0.0]


def _h(handle) -> int:
    try:
        return int(str(handle), 16)
    except (TypeError, ValueError):
        return 0


class Reader:
    def __init__(self, doc, report: Report, auditor=None, quick=None):
        self.doc = doc
        self.r = report
        self.auditor = auditor
        self.d = None
        self.shift_jobs = []
        self.space_of_record = {}
        self.parts = {}
        self.restored = {}
        self.drop_blocks = set()
        self.skip_handles = set()
        self.block_names = {}
        self.next_aux = 0
        self.objs = None
        self.down_pictures = set()
        self.tilted = {}
        self.stood = {}
        self.block_tags = {}
        self.twins = []
        self.windows = {}
        self.unusable = {}
        self.quick = quick

    def run(self):
        from app.doc.model import Drawing

        doc = self.doc
        hd = doc.header
        metric = int(hd.get("$MEASUREMENT", 0) or 0) == 1
        d = Drawing(metric)
        self.d = d
        for name in ("layers", "linetypes", "dimstyles", "textstyles", "mlinestyles", "mleaderstyles", "layouts", "blocks", "views", "ucs", "vports", "tablestyles"):
            d.tables[name].load_list([])
        d.spaces = {"model": []}
        d.header = dict(d.header)
        fc = self.private()
        try:
            self.objs = dxfobjs.capture(doc, getattr(self, "path", ""))
        except Exception as err:
            self.objs = None
            self.r.warn("The non-graphical objects of the drawing could not be kept: %s" % err)
        self.read_header(fc)
        self.read_tables(fc)
        self.read_blocks(fc)
        self.read_layouts(fc)
        self.read_views()
        self.read_entities()
        self.finish(fc)
        self.looks_of_blocks()
        if self.objs:
            d.foreign[dxfobjs.KEY] = self.objs
            d.next_handle = max(d.next_handle, dxfobjs.max_handle(self.objs) + 1)
        return d

    def looks_of_blocks(self) -> None:
        try:
            from app.interchange import dynread
        except ImportError:
            return
        try:
            dynread.attach(self.doc, self.d)
        except Exception as err:
            logging.getLogger("formcad.interchange").exception("the looks of dynamic blocks could not be read")
            self.r.warn("The choices of dynamic blocks could not be read; the blocks stay as they are drawn: %s" % (str(err) or type(err).__name__))

    def private(self) -> dict:
        out = {}
        try:
            fc = self.doc.rootdict.get("FORMCAD_DATA")
        except Exception:
            fc = None
        if fc is None:
            return out
        try:
            for key in fc.keys():
                rec = fc.get(key)
                tags = [(t.code, t.value) for t in rec.tags] if rec is not None else []
                payload, _s = C.unpack_snapshot(tags)
                if payload is not None:
                    out[key] = payload
        except Exception as err:
            self.r.warn("Private data could not be read: %s" % err)
        return out

    def read_header(self, fc: dict) -> None:
        d = self.d
        hd = self.doc.header
        if isinstance(fc.get("_header"), dict):
            d.header.update(fc["_header"])
        for name, dxf, kind in C.HEADER_MAP:
            if dxf not in hd:
                continue
            try:
                v = hd[dxf]
                if kind == "rad":
                    v = math.degrees(float(v))
                elif kind == "pt2":
                    v = [float(v[0]), float(v[1])]
                elif kind == "pt3":
                    v = [float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0] if name != "INSBASE" else [float(v[0]), float(v[1])]
                elif kind == "int":
                    v = int(v)
                elif kind in ("real", "deg"):
                    v = float(v)
                elif kind == "scale":
                    continue
                else:
                    v = str(v)
                if name == "CELTYPE":
                    v = {"BYLAYER": "ByLayer", "BYBLOCK": "ByBlock"}.get(str(v).upper(), v)
                d.header[name] = v
            except Exception:
                continue
        raw = {}
        for name in hd.varnames():
            if name in C.MAPPED_DXF or name in C.HEADER_SKIP:
                continue
            try:
                v = hd[name]
                if isinstance(v, (int, float, str)):
                    raw[name] = v
                elif isinstance(v, (tuple, list)) or hasattr(v, "__iter__"):
                    raw[name] = [float(x) for x in v]
            except Exception:
                continue
        acad = str(hd.get("$ACADVER", ""))
        info = {"acadver": acad, "header": raw, "source": "dxf"}
        custom = [[str(tag), str(value)] for tag, value in getattr(hd, "custom_vars", ())]
        if custom:
            info["custom"] = custom
        if self.doc.dxfversion < "AC1021" or "$DWGCODEPAGE" in hd:
            info["codepage"] = str(hd.get("$DWGCODEPAGE", "ANSI_1252"))
        d.foreign["dxf"] = info
        d.header["ACADVER"] = acad or d.header.get("ACADVER")
        if self.doc.dxfversion:
            self.r.note("Read DXF %s." % C.CODE_TO_NAME.get(self.doc.dxfversion, self.doc.dxfversion))

    def snap_rec(self, entry):
        try:
            tags = entry.get_xdata(C.APPID)
        except Exception:
            return None
        payload, _s = C.unpack_snapshot(tags)
        if payload and isinstance(payload.get("rec"), dict):
            return copy.deepcopy(payload["rec"])
        return None

    def read_tables(self, fc: dict) -> None:
        from app.doc import tables as T

        d = self.d
        doc = self.doc
        for lt in doc.linetypes:
            n = lt.dxf.name
            rec = self.snap_rec(lt)
            if n.upper() in ("BYLAYER", "BYBLOCK", "CONTINUOUS"):
                d.tables["linetypes"].put({"name": {"BYLAYER": "ByLayer", "BYBLOCK": "ByBlock", "CONTINUOUS": "Continuous"}[n.upper()], "description": lt.dxf.get("description", "") or "", "elements": [], "pattern_length": 0.0})
                continue
            if rec is None:
                els = []
                try:
                    els = linepattern.from_tags(lt.pattern_tags.tags, doc)
                except Exception:
                    els = []
                rec = {"name": n, "description": lt.dxf.get("description", "") or "", "elements": els, "pattern_length": linepattern.total(els)}
            d.tables["linetypes"].put(rec)
        for st in doc.styles:
            n = st.dxf.name
            if not n or n.startswith("*") and False:
                continue
            rec = self.snap_rec(st) or T.new_textstyle(n)
            font = str(st.dxf.get("font", "") or "")
            fam = ""
            try:
                fam = st.get_extended_font_data()[0]
            except Exception:
                fam = ""
            rec["name"] = n
            keep = str(rec.get("font", "")).lower()
            if fam:
                rec["font"] = fam
            elif font and font.lower() not in (keep, keep + ".shx", keep + ".ttf"):
                rec["font"] = font
            rec["big_font"] = str(st.dxf.get("bigfont", "") or "")
            rec["height"] = float(st.dxf.get("height", 0.0) or 0.0)
            rec["width_factor"] = float(st.dxf.get("width", 1.0) or 1.0)
            rec["oblique"] = float(st.dxf.get("oblique", 0.0) or 0.0)
            gf = int(st.dxf.get("generation_flags", 0) or 0)
            rec["backwards"] = bool(gf & 2)
            rec["upside_down"] = bool(gf & 4)
            rec["vertical"] = bool(int(st.dxf.get("flags", 0) or 0) & 4)
            d.tables["textstyles"].put(rec)
        for ly in doc.layers:
            n = ly.dxf.name
            rec = self.snap_rec(ly) or T.new_layer(n)
            rec["name"] = n
            col = int(ly.dxf.get("color", 7) or 7)
            rec["on"] = col >= 0
            aci = abs(col) or 7
            if ly.dxf.hasattr("true_color") and int(ly.dxf.true_color) > 0 and not (isinstance(rec.get("color"), int) and TB.nearest_aci("#%06X" % int(ly.dxf.true_color)) == rec.get("color") and False):
                rec["color"] = "#%06X" % (int(ly.dxf.true_color) & 0xFFFFFF)
            else:
                rec["color"] = aci
            flags = int(ly.dxf.get("flags", 0) or 0)
            rec["frozen"] = bool(flags & 1)
            rec["locked"] = bool(flags & 4)
            rec["new_vp_freeze"] = bool(flags & 2)
            lt = str(ly.dxf.get("linetype", "Continuous") or "Continuous")
            rec["linetype"] = "Continuous" if lt.upper() == "CONTINUOUS" else lt
            rec["lineweight"] = int(ly.dxf.get("lineweight", -3)) if ly.dxf.hasattr("lineweight") else rec.get("lineweight", -3)
            rec["plot"] = bool(ly.dxf.get("plot", 1)) and n.casefold() != "defpoints"
            try:
                t = ly.transparency
                rec["transparency"] = int(round(float(t) * 100)) if t else 0
            except Exception:
                pass
            try:
                if ly.description:
                    rec["description"] = ly.description
            except Exception:
                pass
            d.tables["layers"].put(rec)
        for ds in doc.dimstyles:
            n = ds.dxf.name
            own = self.snap_rec(ds)
            rec = own or T.new_dimstyle(n)
            vars_ = rec.setdefault("vars", {})
            for name, (code, kind) in TB.DIM_CODES.items():
                key = name.lower()
                try:
                    if ds.dxf.hasattr(key):
                        v = ds.dxf.get(key)
                        if kind == "c":
                            v = chr(int(v)) if v else "."
                        elif kind == "i":
                            v = int(v)
                        elif kind == "r":
                            v = float(v)
                        vars_[name] = v
                except Exception:
                    continue
            for name, key in (("DIMTXSTY", "dimtxsty"), ("DIMBLK", "dimblk"), ("DIMBLK1", "dimblk1"), ("DIMBLK2", "dimblk2"), ("DIMLDRBLK", "dimldrblk")):
                try:
                    v = ds.dxf.get(key)
                    if v is not None:
                        vars_[name] = str(v)
                except Exception:
                    pass
            if own is None and not int(ds.dxf.get("dimsah", 0) or 0):
                vars_["DIMBLK1"] = vars_["DIMBLK2"] = ""
            rec["name"] = n
            d.tables["dimstyles"].put(rec)
        for name, st in self.doc.mline_styles:
            try:
                fl = int(st.dxf.get("flags", 0) or 0)
                els = [{"offset": float(el.offset), "color": int(el.color), "linetype": str(el.linetype)} for el in st.elements.elements]
                caps = [{"line": bool(fl & 16 * k), "outer_arc": bool(fl & 64 * k), "inner_arcs": bool(fl & 32 * k), "angle": float(st.dxf.get(key, 90.0))} for k, key in ((1, "start_angle"), (16, "end_angle"))]
                d.tables["mlinestyles"].put({"name": name, "description": st.dxf.get("description", "") or "", "elements": els, "start_cap": caps[0], "end_cap": caps[1], "joints": bool(fl & 2), "fill": int(st.dxf.get("fill_color", 256)) if fl & 1 else None})
            except Exception as err:
                self.r.warn("The multiline style %s could not be read: %s" % (name, err))
        for name, st in self.doc.mleader_styles:
            try:
                rec = T.new_mleaderstyle(d.metric, name)
                for key, dxf in (("arrow_size", "arrow_head_size"), ("text_height", "char_height"), ("landing_gap", "landing_gap_size"), ("dogleg", "dogleg_length")):
                    if st.dxf.hasattr(dxf):
                        rec[key] = float(st.dxf.get(dxf))
                d.tables["mleaderstyles"].put(rec)
            except Exception as err:
                self.r.warn("The multileader style %s could not be read: %s" % (name, err))
        for tname, payload in fc.items():
            if tname.startswith("_") or not isinstance(payload, list):
                continue
            if tname in d.tables:
                d.tables[tname].load_list(payload)
        from app.interchange import dxf_table

        self.table_styles = dxf_table.styles(doc, d.metric)
        for rec in self.table_styles.values() if not len(d.tables["tablestyles"]) else ():
            d.tables["tablestyles"].put(rec)
        if not d.tables["tablestyles"].has("Standard"):
            d.tables["tablestyles"].put(T.new_tablestyle(d.metric))
        if not d.tables["tablestyles"].has(str(d.header.get("CTABLESTYLE", "Standard"))):
            d.header["CTABLESTYLE"] = "Standard"

    def read_blocks(self, fc: dict) -> None:
        d = self.d
        for blk in self.doc.blocks:
            if blk.is_any_layout:
                continue
            name = blk.name
            br = blk.block_record
            rec = self.snap_rec(br) if br is not None else None
            if rec is None:
                rec = {"name": name, "base": [0.0, 0.0, 0.0], "description": "", "explodable": True, "insunits": 0, "annotative": False, "anonymous": name.startswith("*"), "xref": None}
            rec["name"] = name
            try:
                rec["base"] = _v3(blk.block.dxf.get("base_point", (0, 0, 0)))
                rec["anonymous"] = name.startswith("*")
                rec["description"] = C.unesc_line(blk.block.dxf.get("description", "") or rec.get("description", ""))
                if br is not None:
                    if int(br.dxf.get("scale", 0) or 0):
                        rec["scaling"] = 1
                    rec["insunits"] = int(br.dxf.get("units", rec.get("insunits", 0)) or 0)
                    rec["explodable"] = bool(br.dxf.get("explode", 1))
            except Exception:
                pass
            bf = int(blk.block.dxf.get("flags", 0) or 0)
            if bf & 12:
                path = str(blk.block.dxf.get("xref_path", "") or "")
                overlay = bool(bf & 8)
                try:
                    from app.doc import xref as XR

                    info = XR.new_info(path, overlay)
                except Exception:
                    info = {"path": path, "overlay": overlay, "status": "notloaded", "reason": "", "resolved": "", "objects": 0, "unloaded": False, "typed": False}
                old = rec.get("xref")
                if isinstance(old, dict) and old.get("unloaded") and old.get("path") == path:
                    info["unloaded"] = True
                rec["xref"] = info
            d.tables["blocks"].put(rec)
            d.spaces.setdefault("block:" + name, [])

    def read_layouts(self, fc: dict) -> None:
        d = self.d
        base = {r["name"].casefold(): r for r in (fc.get("layouts") or [])} if isinstance(fc.get("layouts"), list) else {}
        from app.doc import tables as T

        sheetfile.rescue(self.doc, self.r)
        used = set()
        sheets = [lay for lay in self.doc.layouts if not lay.is_modelspace]
        for lay in self.doc.layouts:
            if lay.is_modelspace:
                self.space_of_record[lay.layout_key] = "model"
        for i, lay in enumerate(sheetfile.tab_order(sheets), 1):
            raw = C._u_escapes(lay.name)
            name = sheetfile.free_name(raw, used)
            if told := sheetfile.renamed(raw, name):
                self.r.note(told)
            own = base.get(name.casefold())
            rec = {**T.new_layout(name, i, d.metric), **(copy.deepcopy(own) if isinstance(own, dict) else {})}
            rec["name"], rec["tab_order"] = name, i
            rec["page_setup"] = sheetfile.read_setup(self.doc, lay, dict(rec.get("page_setup") or {}), own is not None, self.r)
            d.tables["layouts"].put(rec)
            d.spaces.setdefault("layout:" + name, [])
            self.space_of_record[lay.layout_key] = "layout:" + name
        sheetfile.read_scales(self.doc, d)

    def read_views(self) -> None:
        d = self.d
        for v in self.doc.views:
            try:
                rec = self.snap_rec(v) or {"name": v.dxf.name, "space": "model", "center": [0.0, 0.0], "height": 1.0, "width": 1.0, "twist": 0.0, "layer_state": ""}
                rec["name"] = v.dxf.name
                rec["center"] = [float(v.dxf.center[0]), float(v.dxf.center[1])]
                rec["height"] = float(v.dxf.get("height", 1.0))
                rec["width"] = float(v.dxf.get("width", 1.0))
                rec["twist"] = float(v.dxf.get("view_twist", 0.0) or 0.0)
                if not (int(v.dxf.get("flags", 0) or 0) & 1):
                    rec["space"] = "model"
                d.tables["views"].put(rec)
            except Exception:
                continue
        for u in self.doc.ucs:
            try:
                rec = self.snap_rec(u) or {"name": u.dxf.name}
                rec["name"] = u.dxf.name
                rec["origin"] = _v3(u.dxf.get("origin", (0, 0, 0)))
                rec["x_axis"] = _v3(u.dxf.get("xaxis", (1, 0, 0)))
                rec["y_axis"] = _v3(u.dxf.get("yaxis", (0, 1, 0)))
                d.tables["ucs"].put(rec)
            except Exception:
                continue
        try:
            groups = {}
            for ent in self.doc.viewports:
                n = ent.dxf.name
                groups.setdefault(n, []).append(ent)
            for n, items in groups.items():
                rec = self.snap_rec(items[0]) if items else None
                tiles = []
                for ent in items:
                    tiles.append({"lower_left": [float(ent.dxf.lower_left[0]), float(ent.dxf.lower_left[1])], "upper_right": [float(ent.dxf.upper_right[0]), float(ent.dxf.upper_right[1])], "center": [float(ent.dxf.center[0]), float(ent.dxf.center[1])], "height": float(ent.dxf.get("height", 1.0)), "aspect": float(ent.dxf.get("aspect_ratio", 1.0) or 1.0)})
                out = rec or {"name": n}
                out["name"] = n
                out["tiles"] = tiles
                d.tables["vports"].put(out)
        except Exception:
            pass

    def common(self, e, dst) -> None:
        x = e.dxf
        dst.layer = str(x.get("layer", "0") or "0")
        if x.hasattr("true_color") and int(x.true_color) >= 0:
            dst.color = "#%06X" % (int(x.true_color) & 0xFFFFFF)
        else:
            dst.color = int(x.get("color", 256))
        lt = str(x.get("linetype", "BYLAYER") or "BYLAYER")
        dst.linetype = {"BYLAYER": "ByLayer", "BYBLOCK": "ByBlock"}.get(lt.upper(), lt)
        dst.lineweight = int(x.get("lineweight", -1)) if x.hasattr("lineweight") else -1
        dst.ltscale = float(x.get("ltscale", 1.0) or 1.0) if x.is_supported("ltscale") else 1.0
        t = x.get("transparency") if x.hasattr("transparency") else None
        if t is None:
            dst.transparency = "ByLayer"
        elif int(t) & 0x01000000:
            dst.transparency = "ByBlock"
        elif int(t) & 0x02000000:
            dst.transparency = int(round(100 - (int(t) & 0xFF) * 100.0 / 255.0))
        else:
            dst.transparency = "ByLayer"
        dst.visible = not bool(x.get("invisible", 0))
        dst.thickness = float(x.get("thickness", 0.0) or 0.0) if x.is_supported("thickness") else 0.0
        if x.is_supported("extrusion") and x.hasattr("extrusion"):
            ex = x.extrusion
            dst.normal = [float(ex[0]), float(ex[1]), float(ex[2])]
        dst.handle = _h(x.get("handle"))
        try:
            xd = {}
            for app in e.xdata.data.keys() if e.xdata is not None else []:
                if app == C.APPID or app == "ACAD" and e.dxftype() in C.OWN_XDATA:
                    continue
                xd[app] = [[t.code, t.value if not hasattr(t.value, "x") else [t.value.x, t.value.y, t.value.z]] for t in e.get_xdata(app)]
            dst.xdata = xd
        except Exception as err:
            self.r.drop("extended data")
            self.r.warn("Extended data on a %s could not be read and was left out: %s" % (e.dxftype(), str(err) or type(err).__name__))

    def read_entities(self) -> None:
        d = self.d
        faces = {True: set(), False: set()}
        for e in self.doc.entitydb.values():
            if e.dxftype() in ("DIMENSION", "ARC_DIMENSION"):
                faces[ocs.faces_down(e)].add(str(e.dxf.get("geometry", "") or "").casefold())
        self.down_pictures = {"block:" + name for name in faces[True] - faces[False]}
        for lay in self.doc.layouts:
            space = self.space_of_record.get(lay.layout_key, "model")
            self.read_space(lay, space)
        for blk in self.doc.blocks:
            if blk.is_any_layout:
                continue
            self.read_space(blk, "block:" + blk.name)
        if self.quick is not None and not dxfquick.all_used(self.quick):
            raise dxfquick.Reread
        if self.unusable:
            n = sum(self.unusable.values())
            self.r.warn("%d object%s with a place or size that is no usable number %s left out: %s." % (n, "" if n == 1 else "s", "was" if n == 1 else "were", ", ".join("%d %s" % (c, k) for k, c in sorted(self.unusable.items()))))

    def in_order(self, lay) -> list:
        if self.quick is None:
            return draworder.ordered(lay)
        rows, table, given = dxfquick.merged(self.quick, self.doc, lay), draworder._table(lay), {}
        for h, s in table or ():
            try:
                given[int(h, 16)] = int(s, 16)
            except (TypeError, ValueError):
                continue
        if not given:
            return rows

        def place(row) -> int:
            h = row.handle if isinstance(row, Entity) else row[0].handle if type(row) is tuple else int(row.dxf.handle, 16)
            return given.get(h, h) or 1 << 128

        return sorted(rows, key=place)

    def taken(self, row, down: bool):
        """An object that did not need the full reader, with what is still to do for it."""
        ent, tags = row, None
        if type(row) is tuple:
            ent, paths, lines, tags = (*row, None)[:4]
            if paths is not None:
                ent.loops = dxfquick.loops(paths, lambda edges: self.path_vertices(SimpleNamespace(edges=edges)))
            if lines and not ent.solid:
                self.pattern_drawn(SimpleNamespace(pattern=SimpleNamespace(lines=lines)), ent)
        if tags:
            kept = ent.extra.get(C.KEEP)
            ent = self.apply_payload(*C.unpack_snapshot(tags), ent)
            ent.extra.pop(C.KEEP, None)
            if kept:
                ent.extra[C.KEEP] = kept
        if down:
            ocs.flip(self.d, ent, True, math.pi - ent.rotation if ent.kind == "mtext" else None)
        if isinstance(ent.extra, dict):
            ent.extra.pop(dxfobjs.LINK, None)
        return ent

    def read_space(self, lay, space: str) -> None:
        d = self.d
        down, held = space.casefold() in self.down_pictures, d.spaces.setdefault(space, [])
        for e in self.in_order(lay):
            if isinstance(e, Entity) or type(e) is tuple:
                ent = self.taken(e, down) if down or type(e) is tuple else e
                ent.owner = space
                if not ent.handle or ent.handle in d.ents:
                    self.next_aux += 1
                    ent.handle = -self.next_aux
                d.ents[ent.handle] = ent
                held.append(ent.handle)
                self.r.count(ent.kind)
                continue
            try:
                if self.is_marker(e):
                    continue
                ents = self.convert(e, space)
            except Exception as err:
                self.r.drop(e.dxftype())
                self.r.warn("A %s was not read: %s" % (e.dxftype(), err))
                continue
            for ent in ents:
                if ent is None:
                    continue
                if not dxfquick.usable(ent):
                    self.unusable[ent.kind] = self.unusable.get(ent.kind, 0) + 1
                    self.r.drop(ent.kind)
                    continue
                ent.owner = space
                if not ent.handle or ent.handle in d.ents:
                    self.next_aux += 1
                    ent.handle = -self.next_aux
                d.ents[ent.handle] = ent
                d.spaces.setdefault(space, []).append(ent.handle)
                self.r.count(ent.kind)

    def is_marker(self, e) -> bool:
        try:
            if not e.has_xdata(C.APPID):
                return False
            tags = e.get_xdata(C.APPID)
        except Exception:
            return False
        first = str(tags[0].value) if len(tags) else ""
        if first in ("FCSHEETVP", "FCVPCLIP"):
            return True
        if first == "FCPART":
            self.parts.setdefault(int(str(tags[1].value), 16), []).append(_h(e.dxf.handle))
        return False

    def snapshot(self, e):
        try:
            if not e.has_xdata(C.APPID):
                return None, ""
            tags = e.get_xdata(C.APPID)
        except Exception:
            return None, ""
        if len(tags) and str(tags[0].value).startswith(C.SNAP_MAGIC):
            return C.unpack_snapshot(tags)
        return None, ""

    def convert(self, e, space: str) -> list:
        t = e.dxftype()
        fn = getattr(self, "r_" + t.lower(), None)
        if fn is None:
            return self.linked(e, [self.unknown(e)])
        out = fn(e)
        if out is None:
            return []
        ents = out if isinstance(out, list) else [out]
        if not ents:
            return []
        first = ents[0]
        if first.kind != "unknown":
            self.common(e, first)
            first = self.apply_snapshot(e, first)
            ents[0] = self.to_world(e, first, space.casefold() in self.down_pictures)
            self.keep(e, ents[0])
        return self.linked(e, ents)

    def keep(self, e, ent) -> None:
        t, x = e.dxftype(), e.dxf
        ent.extra.pop(C.KEEP, None)
        kept = {}
        for k in C.KEPT_ATTRS.get(t, ()):
            if x.is_supported(k) and x.hasattr(k):
                v = x.get(k)
                kept[k] = _v3(v) if hasattr(v, "x") else v
        if t == "LEADER" and int(x.get("annotation_type", 3) or 0) != 3 and _h(x.get("annotation_handle")):
            kept.update(annotation=[int(x.annotation_type), _h(x.annotation_handle)], of=ent.handle)
        if kept:
            ent.extra[C.KEEP] = {"type": t, **kept}

    def to_world(self, e, ent, picture: bool = False):
        x = e.dxf
        if ent.kind in ("text", "attdef"):
            ocs.lettering(self.d, ent, int(x.get("text_generation_flag", 0) or 0))
        face = -1 if picture else ocs.facing(ent.normal)
        if face < 0:
            turn = None
            if ent.kind == "mtext" and (x.hasattr("text_direction") or not x.hasattr("rotation")):
                way = x.get("text_direction", (1, 0, 0))
                turn = math.atan2(way[1], way[0])
                turn = math.pi - turn if picture else turn
            ocs.flip(self.d, ent, picture, turn)
        elif face == 0:
            stood = tilted.stand(ent)
            if stood is not None:
                if not tilted.nearly_up(ent.normal):
                    self.stood[ent.kind] = self.stood.get(ent.kind, 0) + 1
                if ent.kind == "insert" and ent.attributes:
                    self.twins.append((ent, stood))
                return stood
            if ent.kind not in ocs.HELD_TILTED and not tilted.nearly_up(ent.normal):
                self.tilted[ent.kind] = self.tilted.get(ent.kind, 0) + 1
        return ent

    def linked(self, e, ents: list) -> list:
        first = ents[0] if ents else None
        if first is not None and isinstance(getattr(first, "extra", None), dict):
            first.extra.pop(dxfobjs.LINK, None)
            if self.objs:
                lk = dxfobjs.links(e, self.objs["items"])
                if lk:
                    first.extra[dxfobjs.LINK] = lk
        return ents

    def apply_snapshot(self, e, ent):
        return self.apply_payload(*self.snapshot(e), ent)

    def apply_payload(self, payload, sig, ent):
        if not payload:
            return ent
        from app.doc.entities import entity_from_dict

        kind = payload.get("kind")
        if "ent" in payload and kind in C.FULL_KINDS:
            try:
                snap = entity_from_dict(copy.deepcopy(payload["ent"]))
            except Exception:
                return ent
            if kind == "table" and ent.kind in ("table", "insert"):
                from app.interchange import dxf_table

                if not dxf_table.adopted(ent, snap):
                    self.r.note("A table was changed by another program; it is read as it is now in the file.")
                    return ent
            elif sig and C.sig_of(C.sig_values(ent)) != sig and ent.kind == kind:
                self.r.note("A %s was edited by another program; its extra FormCAD data was ignored." % kind)
                return ent
            if ent.kind not in (kind, "insert", "lwpolyline", "spline", "leader", "mleader", "mline", "dimension", "hatch"):
                return ent
            for k in ("layer", "color", "linetype", "lineweight", "ltscale", "transparency", "visible", "thickness", "normal", "handle"):
                setattr(snap, k, copy.deepcopy(getattr(ent, k)))
            snap.xdata = ent.xdata
            self.restored[snap.handle] = snap
            if ent.kind == "insert" and kind in ("table", "assoc_array", "gdtframe", "datumsym", "balloon", "finishmark", "centermark", "weldmark"):
                self.drop_blocks.add(getattr(ent, "block", ""))
            if kind == "dimension":
                drawn = getattr(ent, "block", "")
                if drawn and not snap.block:
                    self.drop_blocks.add(drawn)
                snap.block = drawn if snap.block else ""
            return snap
        extras = payload.get("extras") or {}
        for k, v in extras.items():
            try:
                setattr(ent, k, copy.deepcopy(v))
            except Exception:
                pass
        for k, v in (payload.get("kfields") or {}).items():
            if hasattr(ent, k):
                setattr(ent, k, copy.deepcopy(v))
        fieldtext.back(ent)
        return ent

    def r_line(self, e):
        from app.doc.entities import Line

        return Line(start=_v3(e.dxf.start), end=_v3(e.dxf.end))

    def r_point(self, e):
        from app.doc.entities import Point

        return Point(position=_v3(e.dxf.location), angle=math.radians(float(e.dxf.get("angle", 0.0) or 0.0)))

    def r_circle(self, e):
        from app.doc.entities import Circle

        return Circle(center=_v3(e.dxf.center), radius=float(e.dxf.radius))

    def r_arc(self, e):
        from app.doc.entities import Arc

        return Arc(center=_v3(e.dxf.center), radius=float(e.dxf.radius), start_angle=math.radians(float(e.dxf.start_angle)), end_angle=math.radians(float(e.dxf.end_angle)))

    def r_ellipse(self, e):
        from app.doc.entities import Ellipse

        return Ellipse(center=_v3(e.dxf.center), major=_v3(e.dxf.major_axis), ratio=float(e.dxf.ratio), start_param=float(e.dxf.get("start_param", 0.0)), end_param=float(e.dxf.get("end_param", math.tau)))

    def r_ray(self, e):
        from app.doc.entities import Ray

        return Ray(base=_v3(e.dxf.start), direction=_v3(e.dxf.unit_vector))

    def r_xline(self, e):
        from app.doc.entities import XLine

        return XLine(base=_v3(e.dxf.start), direction=_v3(e.dxf.unit_vector))

    def r_solid(self, e):
        from app.doc.entities import Solid

        c = [_v3(e.dxf.get("vtx%d" % i, e.dxf.vtx0)) for i in range(4)]
        if c[3] == c[2]:
            c = c[:3]
        return Solid(corners=c)

    r_trace = r_solid

    def r_lwpolyline(self, e):
        from app.doc.entities import LwPolyline

        verts = [{"p": [float(p[0]), float(p[1])], "bulge": float(p[4]), "sw": float(p[2]), "ew": float(p[3])} for p in e.get_points("xyseb")]
        return LwPolyline(vertices=verts, closed=bool(e.closed), const_width=float(e.dxf.get("const_width", 0.0) or 0.0), elevation=float(e.dxf.get("elevation", 0.0) or 0.0), linetype_gen=bool(int(e.dxf.get("flags", 0) or 0) & 128))

    def r_polyline(self, e):
        from app.doc.entities import LwPolyline, Polyline3d

        if e.is_3d_polyline:
            return Polyline3d(points=[_v3(v.dxf.location) for v in e.vertices], closed=bool(e.is_closed))
        if e.is_2d_polyline:
            verts = []
            sw, ew = (float(e.dxf.get(k, 0.0) or 0.0) for k in ("default_start_width", "default_end_width"))
            for v in e.vertices:
                if int(v.dxf.get("flags", 0) or 0) & 16:
                    continue
                loc = v.dxf.location
                verts.append({"p": [float(loc[0]), float(loc[1])], "bulge": float(v.dxf.get("bulge", 0.0) or 0.0), "sw": float(v.dxf.get("start_width", sw) or 0.0), "ew": float(v.dxf.get("end_width", ew) or 0.0)})
            pl = LwPolyline(vertices=verts, closed=bool(e.is_closed), elevation=float(e.dxf.get("elevation", (0, 0, 0))[2]) if e.dxf.hasattr("elevation") else 0.0, linetype_gen=bool(int(e.dxf.get("flags", 0) or 0) & 128))
            pl.extra["old_style"] = True
            return pl
        return self.unknown(e)

    def r_spline(self, e):
        from app.doc.entities import Spline

        flags = int(e.dxf.get("flags", 0) or 0)
        st = e.dxf.get("start_tangent")
        en = e.dxf.get("end_tangent")
        return Spline(degree=int(e.dxf.get("degree", 3)), knots=[float(k) for k in e.knots], control_points=[_v3(p) for p in e.control_points], weights=[float(w) for w in e.weights], fit_points=[_v3(p) for p in e.fit_points], closed=bool(flags & 1), start_tangent=_v3(st) if st is not None else None, end_tangent=_v3(en) if en is not None else None, fit_tolerance=float(e.dxf.get("fit_tolerance", 0.0) or 0.0))

    def r_text(self, e):
        from app.doc.entities import Text

        x = e.dxf
        ap = x.get("align_point")
        return Text(position=_v3(x.insert), align_point=_v3(ap) if ap is not None and (int(x.get("halign", 0) or 0) or int(x.get("valign", 0) or 0)) else None, height=float(x.get("height", 2.5)), text=C.unesc_line(x.get("text", "")), rotation=math.radians(float(x.get("rotation", 0.0) or 0.0)), width_factor=float(x.get("width", 1.0) or 1.0), oblique=math.radians(float(x.get("oblique", 0.0) or 0.0)), style=str(x.get("style", "Standard")), halign=int(x.get("halign", 0) or 0), valign=int(x.get("valign", 0) or 0))

    def r_mtext(self, e):
        from app.doc.entities import MText

        x = e.dxf
        rot = float(x.get("rotation", 0.0) or 0.0)
        if not x.hasattr("rotation") and x.hasattr("text_direction"):
            td = x.text_direction
            rot = math.degrees(math.atan2(td[1], td[0]))
        text, cols = mtextcolumns.read(e)
        return MText(columns=cols, position=_v3(x.insert), height=float(x.get("char_height", 2.5)), width=float(e.columns.width if cols else x.get("width", 0.0) or 0.0), attachment=int(x.get("attachment_point", 1)), rotation=math.radians(rot), style=str(x.get("style", "Standard")), contents=C.unesc_multi(text), line_spacing=float(x.get("line_spacing_factor", 1.0) or 1.0), line_spacing_style=int(x.get("line_spacing_style", 1) or 1))

    def r_attdef(self, e):
        from app.doc.entities import AttDef

        x = e.dxf
        f = int(x.get("flags", 0) or 0)
        ap = x.get("align_point")
        modes = {"invisible": bool(f & 1), "constant": bool(f & 2), "verify": bool(f & 4), "preset": bool(f & 8), "lock_position": bool(x.get("lock_position", 0))}
        several = multiattrib.read(e, str(x.get("style", "Standard")))
        if several:
            value, kept, t = several
            return AttDef(tag=str(x.get("tag", "")), prompt=C.unesc_line(x.get("prompt", "")), default=value, modes={**modes, "multiline": True}, extra={"mtext": kept}, **{k: getattr(t, k) for k in ("position", "align_point", "style", "height", "rotation", "halign", "valign", "width_factor")})
        return AttDef(position=_v3(x.insert), tag=str(x.get("tag", "")), prompt=C.unesc_line(x.get("prompt", "")), default=C.unesc_line(x.get("text", "")), height=float(x.get("height", 2.5)), rotation=math.radians(float(x.get("rotation", 0.0) or 0.0)), style=str(x.get("style", "Standard")), modes=modes, align_point=_v3(ap) if ap is not None and (int(x.get("halign", 0) or 0) or int(x.get("valign", 0) or 0)) else None, halign=int(x.get("halign", 0) or 0), valign=int(x.get("valign", 0) or 0), width_factor=float(x.get("width", 1.0) or 1.0), oblique=math.radians(float(x.get("oblique", 0.0) or 0.0)))

    def tags_of(self, name: str) -> dict:
        key = name.casefold()
        if key not in self.block_tags:
            try:
                blk = self.doc.blocks.get(name)
            except Exception:
                blk = None
            self.block_tags[key] = {str(a.dxf.tag).casefold(): a for a in blk or () if a.dxftype() == "ATTDEF"}
        return self.block_tags[key]

    def r_insert(self, e):
        from app.doc.entities import Insert

        x = e.dxf
        ins = Insert(block=str(x.name), position=_v3(x.insert), scale=[float(x.get("xscale", 1.0)), float(x.get("yscale", 1.0)), float(x.get("zscale", 1.0))], rotation=math.radians(float(x.get("rotation", 0.0) or 0.0)))
        rows, cols = int(x.get("row_count", 1) or 1), int(x.get("column_count", 1) or 1)
        if rows > 1 or cols > 1:
            ins.array = {"rows": rows, "cols": cols, "row_spacing": float(x.get("row_spacing", 0.0) or 0.0), "col_spacing": float(x.get("column_spacing", 0.0) or 0.0)}
        defs = self.tags_of(ins.block) if e.attribs else {}
        atts, texts = [], []

        def look(at) -> dict:
            own = type(ins)()
            self.common(at, own)
            if own.xdata and at.dxftype() == "ATTRIB":
                rec["xdata"] = own.xdata
            return {"layer": own.layer, "color": own.color, "linetype": own.linetype, "lineweight": own.lineweight}

        for a in e.attribs:
            tag = str(a.dxf.get("tag", ""))
            adef = defs.get(tag.casefold())
            rec ={"tag": tag, "value": C.unesc_line(a.dxf.get("text", "")), "lock_position": bool(a.dxf.get("lock_position", 0)), "layer": None, "color": None, "linetype": None, "lineweight": None, "shift": None, "at": None, "vis": not bool(int(a.dxf.get("flags", 0) or 0) & 1)}
            if int(a.dxf.get("invisible", 0) or 0) & 1:
                rec["off"], rec["vis"] = True, False
            if adef is not None:
                hidden = bool(int(a.dxf.get("flags", 0) or 0) & 1)
                if hidden != bool(int(adef.dxf.get("flags", 0) or 0) & 1):
                    rec["hidden"] = hidden
                rec.update({k: v for (k, v), old in zip(look(a).items(), look(adef).values()) if str(v).casefold() != str(old).casefold()})
            else:
                rec.update(look(a), hidden=bool(int(a.dxf.get("flags", 0) or 0) & 1))
            several = multiattrib.read(a, str(a.dxf.get("style", "Standard")))
            if several:
                rec["value"], rec["mtext"] = several[:2]
            texts.append((several[2] if several else self.r_text(a), int(a.dxf.get("text_generation_flag", 0) or 0), ocs.faces_down(a)))
            atts.append(rec)
        ins.attributes = atts
        self.shift_jobs.append((ins, texts))
        return ins

    def r_acad_table(self, e):
        from app.doc.entities import Insert
        from app.interchange import dxf_table

        name = str(e.dxf.get("geometry", "") or "")
        blk = self.doc.blocks.get(name) if name else None
        own = dxf_table.table(e, blk)
        if own is not None:
            if name:
                self.drop_blocks.add(name)
            style = self.table_styles.get(str(e.xtags.get_subclass("AcDbTable").get_first_value(342, "")).upper())
            if style is not None and self.d.tables["tablestyles"].has(style["name"]):
                own.style = style["name"]
            return own
        if blk is None:
            self.r.warn("A table has neither cells FormCAD reads nor a picture in the file; it is left out.")
            return None
        self.r.convert("table to block reference")
        return Insert(block=name, position=_v3(e.dxf.insert), normal=ocs.table_normal(e))

    def attrib_shifts(self, ins, texts) -> None:
        try:
            from app.doc import attribs as AT
            from app.doc import blockdefs, blockxf

            rec = blockdefs.lookup(self.d, ins.block)
            if rec is None or not ins.attributes:
                return
            defs = {x.tag.casefold(): x for x in AT.definitions(self.d, ins.block)}
            m = blockxf.insert_matrices(ins, rec)[0]
            det = m[0] * m[3] - m[1] * m[2]
            if abs(det) < 1e-18:
                return
            for row, (text, flags, down) in zip(ins.attributes, texts):
                adef = defs.get(str(row["tag"]).casefold())
                if adef is None:
                    row["stray"] = AT.as_stray(text)
                    adef = AT.stray(row)
                own = text.style
                AT.place_like(self.d, adef, m, row, text, flags, down)
                if own.casefold() != adef.style.casefold():
                    drawn = self.d.tables["textstyles"].get(adef.style) or {}
                    row["style"] = ocs.style_like(self.d, own, bool(drawn.get("backwards")), bool(drawn.get("upside_down")))
        except Exception:
            return

    def r_hatch(self, e):
        from app.doc.entities import Hatch

        h = Hatch()
        x = e.dxf
        h.solid = bool(x.get("solid_fill", 0))
        h.pattern = "SOLID" if h.solid else str(x.get("pattern_name", "ANSI31") or "ANSI31")
        h.pattern_angle = math.radians(float(x.get("pattern_angle", 0.0) or 0.0))
        h.pattern_scale = float(x.get("pattern_scale", 1.0) or 1.0)
        h.associative = bool(x.get("associative", 0))
        h.style = int(x.get("hatch_style", 0) or 0)
        el = x.get("elevation", (0, 0, 0))
        h.elevation = float(el[2]) if el is not None else 0.0
        g = getattr(e, "gradient", None)
        if g is not None:
            h.solid = False
            h.pattern = "SOLID"
            h.gradient = {"name": str(g.name), "color1": TB.rgb_hex(g.color1), "color2": TB.rgb_hex(g.color2), "tint": float(g.tint), "one": bool(g.one_color), "angle": math.radians(float(g.rotation)), "centered": bool(g.centered)}
        loops = []
        for i, path in enumerate(e.paths):
            verts = self.path_vertices(path)
            if len(verts) < 2:
                continue
            flags = int(getattr(path, "path_type_flags", 0) or 0)
            src = [_h(s) for s in getattr(path, "source_boundary_objects", [])]
            loops.append({"vertices": verts, "sources": [s for s in src if s], "outer": bool(flags & 1) or i == 0, "depth": 0 if (flags & 1 or i == 0) else 1})
        h.loops = loops
        if not h.solid and h.gradient is None:
            self.pattern_drawn(e, h)
        return h

    def pattern_drawn(self, e, h) -> None:
        """A file stores the lines a hatch is drawn with, turned and scaled into the drawing. They are kept unless they are
        FormCAD's own pattern of that name, where only the start point is taken from them."""
        from app.doc import patterns

        lines = list(getattr(e.pattern, "lines", None) or [])
        if not lines:
            return
        k = (h.pattern_scale or 1.0) * patterns.scale_unit(self.d.metric)
        fams = []
        for ln in lines:
            bx, by = _spun(ln.base_point, -h.pattern_angle)
            ox, oy = _spun(ln.offset, -math.radians(ln.angle))
            fams.append({"angle": (ln.angle - math.degrees(h.pattern_angle)) % 360.0, "origin": [bx / k, by / k], "offset": [ox / k, oy / k], "dashes": [float(v) / k for v in ln.dash_length_items]})
        own = patterns.lookup(h.pattern)[1]
        shift = _same_pattern(fams, own) if own else None
        if shift is None:
            h.pattern_lines = fams
        else:
            x, y = _spun(shift, h.pattern_angle)
            h.origin = [round(x * k, 9) + 0.0, round(y * k, 9) + 0.0]

    def path_vertices(self, path) -> list:
        try:
            if hasattr(path, "vertices"):
                out = []
                for v in path.vertices:
                    out.append({"p": [float(v[0]), float(v[1])], "bulge": float(v[2]) if len(v) > 2 else 0.0})
                return out
            if hasattr(path, "edges"):
                return self.edge_chain(path.edges)
        except Exception:
            return []
        return []

    def edge_run(self, ed) -> list:
        """One edge of a hatch boundary as points in running order, each with the bulge of the piece that follows it."""
        t = ed.type.name
        if t == "LINE":
            return [[float(ed.start[0]), float(ed.start[1]), 0.0], [float(ed.end[0]), float(ed.end[1]), 0.0]]
        if t == "ARC":
            sweep = math.radians((float(ed.end_angle) - float(ed.start_angle)) % 360.0) or math.tau
            a0 = math.radians(float(ed.start_angle))
            stops = [a0, a0 + sweep / 2.0, a0 + sweep] if sweep > math.pi else [a0, a0 + sweep]
            bulge = math.tan(sweep / (len(stops) - 1) / 4.0)
            run = [[ed.center[0] + ed.radius * math.cos(a), ed.center[1] + ed.radius * math.sin(a), bulge] for a in stops]
            run[-1][2] = 0.0
            return run if ed.ccw else _turned(run)
        tool = ed.construction_tool()
        size = max(1e-9, ed.major_axis.magnitude if t == "ELLIPSE" else _spread(ed.control_points))
        run = [[float(v[0]), float(v[1]), 0.0] for v in tool.flattening(size * 1e-3)]
        self.r.convert("hatch edges to polyline")
        return _turned(run) if t == "ELLIPSE" and not ed.ccw else run

    def edge_chain(self, edges) -> list:
        out: list = []
        for ed in edges:
            run = self.edge_run(ed)
            if out:
                end = out[-1]
                if math.dist(end[:2], run[-1][:2]) < math.dist(end[:2], run[0][:2]):
                    run = _turned(run)
                out.pop()
                if math.dist(end[:2], run[0][:2]) > 1e-6 * max(1.0, abs(end[0]), abs(end[1])):
                    out.append(end)
            out += run
        if len(out) > 1 and math.dist(out[0][:2], out[-1][:2]) <= 1e-6 * max(1.0, abs(out[0][0]), abs(out[0][1])):
            out.pop()
        return [{"p": [x, y], "bulge": b} for x, y, b in out]

    def named(self, var: str, handle: str):
        """The name behind a handle in the overrides of a dimension; the filled arrow of every program has none."""
        from ezdxf.render.arrows import ARROWS

        if not _h(handle):
            return "" if "BLK" in var else None
        rec = self.doc.entitydb.get(handle.upper())
        if rec is None or not rec.dxf.hasattr("name"):
            return None
        return ARROWS.arrow_name(rec.dxf.name) if "BLK" in var else str(rec.dxf.name)

    def r_arc_dimension(self, e):
        dim = self.r_dimension(e)
        dim.dim_type = "arc"
        dim.marks = {}
        return dim

    def r_dimension(self, e):
        from app.doc.entities import Dimension

        x = e.dxf
        dt = int(x.get("dimtype", 0) or 0)
        base = dt & 7
        kinds = {0: "linear", 1: "aligned", 2: "angular", 3: "diameter", 4: "radius", 5: "angular3", 6: "ordinate", 7: "angular3"}
        dim = Dimension(dim_type=kinds.get(base, "linear"))
        dim.def_point = _v3(x.get("defpoint", (0, 0, 0)))
        dim.text_point = _v3(x.get("text_midpoint", (0, 0, 0)))
        for k, name in (("p13", "defpoint2"), ("p14", "defpoint3"), ("p15", "defpoint4"), ("p16", "defpoint5")):
            v = x.get(name) if x.is_supported(name) and x.hasattr(name) else None
            setattr(dim, k, _v3(v) if v is not None else None)
        dim.text_override = str(x.get("text", "") or "")
        if dim.text_override == "<>":
            dim.text_override = ""
        dim.style = str(x.get("dimstyle", "Standard") or "Standard")
        dim.measurement = float(x.get("actual_measurement", 0.0) or 0.0)
        dim.rotation = math.radians(float(x.get("angle", 0.0) or 0.0)) if base == 0 and x.is_supported("angle") else 0.0
        dim.text_moved = bool(dt & 128)
        dim.block = str(x.get("geometry", "") or "")
        if base == 6:
            dim.marks = {"ordinate": "x" if dt & 64 else "y"}
            dim.rotation = -math.radians(float(x.get("horizontal_direction", 0.0) or 0.0))
        elif x.get("horizontal_direction", 0.0):
            dim.marks = {**(dim.marks or {}), "level": -math.radians(float(x.get("horizontal_direction")))}
        try:
            if e.has_xdata("ACAD"):
                dim.overrides = TB.parse_dstyle(e.get_xdata("ACAD"), self.named)
        except Exception as err:
            self.r.drop("dimension style overrides")
            self.r.warn("The style overrides of a dimension could not be read; it uses its style as it is: %s" % (str(err) or type(err).__name__))
        return dim

    def r_leader(self, e):
        from app.doc.entities import KINDS

        Leader = KINDS["leader"]

        return Leader(points=[_v3(p) for p in e.vertices], arrowhead=bool(e.dxf.get("has_arrowhead", 1)), spline=bool(e.dxf.get("path_type", 0)), style=str(e.dxf.get("dimstyle", "Standard") or "Standard"))

    def r_multileader(self, e):
        from app.doc.entities import KINDS

        from app.doc.kinds.mleader import upright

        MLeader = KINDS["mleader"]

        ctx = e.context
        ml = MLeader()
        ml.style = "Standard"
        try:
            st = self.doc.entitydb.get(e.dxf.get("style_handle"))
            if st is not None:
                ml.style = str(st.dxf.name)
        except Exception:
            pass
        leaders, side = [], None
        for i, ld in enumerate(ctx.leaders):
            for j, ln in enumerate(ld.lines):
                pts = [[float(v[0]), float(v[1])] for v in ln.vertices]
                end = [float(ld.last_leader_point[0]), float(ld.last_leader_point[1])]
                if pts and (ld.has_last_leader_line or len(pts) < 2) and math.dist(pts[-1], end) > 1e-9:
                    pts.append(end)
                if len(pts) >= 2:
                    leaders.append({"id": len(leaders) + 1, "pts": pts})
                    if len(leaders) == 1:
                        side = [float(v) for v in ld.dogleg_vector][:2]
                        ml.dogleg_length = float(ld.dogleg_length)
        ml.leaders = leaders
        ml.leader_type = {0: "none", 2: "spline"}.get(int(e.dxf.get("leader_type", 1)), "straight") if leaders else "straight"
        ml.has_landing = bool(e.dxf.get("has_landing", 1)) and bool(e.dxf.get("has_dogleg", 1))
        ml.arrow_size = float(ctx.arrow_head_size) if ctx.arrow_head_size else None
        ml.landing_gap = float(ctx.landing_gap_size)
        mt = ctx.mtext
        blk = self.doc.entitydb.get(ctx.block.block_record_handle) if ctx.block is not None and ctx.block.block_record_handle else None
        if mt is not None:
            ml.text = str(mt.default_content or "")
            ml.content_pos = _v3(mt.insert)
            ml.content_type = "mtext"
            ml.text_height = float(ctx.char_height) if getattr(ctx, "char_height", None) else None
            face = self.doc.entitydb.get(mt.style_handle) if mt.style_handle else None
            if face is not None and face.dxf.hasattr("name"):
                ml.text_style = str(face.dxf.name)
        elif blk is not None:
            ml.content_type = "block"
            ml.block = str(blk.dxf.name)
            ml.content_pos = _v3(ctx.block.insert)
            ml.block_scale = float(ctx.block.scale[0]) or 1.0
            ml.block_rotation = float(ctx.block.rotation)
        else:
            ml.content_type = "none"
        if mt is not None and math.hypot(mt.text_direction[0], mt.text_direction[1]) > 1e-9:
            ml.rotation = math.atan2(mt.text_direction[1], mt.text_direction[0])
        elif side and math.hypot(*side) > 1e-9:
            ml.rotation = upright(side)[0]
        if side:
            ml.dogleg_dir = -1.0 if side[0] * math.cos(ml.rotation) + side[1] * math.sin(ml.rotation) < -1e-9 else 1.0
        if leaders:
            ml.landing = [leaders[0]["pts"][-1][0], leaders[0]["pts"][-1][1], 0.0]
        return ml

    def r_mline(self, e):
        from app.doc.entities import KINDS

        MLine = KINDS["mline"]

        m = MLine()
        m.style = str(e.dxf.get("style_name", "STANDARD") or "STANDARD")
        m.scale = float(e.dxf.get("scale_factor", 1.0))
        m.justification = int(e.dxf.get("justification", 0) or 0)
        fl = int(e.dxf.get("flags", 0) or 0)
        m.closed = bool(fl & 2)
        m.no_start_cap = bool(fl & 4)
        m.no_end_cap = bool(fl & 8)
        m.vertices = [{"p": [float(v.location[0]), float(v.location[1])], "cuts": []} for v in e.vertices]
        rec = self.d.tables["mlinestyles"].get(m.style)
        if rec is not None:
            m.style_def = copy.deepcopy(rec)
        return m

    def r_wipeout(self, e):
        from app.doc.entities import KINDS

        Wipeout = KINDS["wipeout"]

        try:
            pts = [[float(v[0]), float(v[1]), 0.0] for v in e.boundary_path_wcs()]
        except Exception:
            pts = [[float(v[0]), float(v[1]), 0.0] for v in e.get_boundary_path()]
        if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-12:
            pts = pts[:-1]
        return Wipeout(points=pts)

    def r_image(self, e):
        from app.doc.kinds.underlay import Underlay

        idef = e.image_def
        if idef is None:
            self.r.drop("IMAGE")
            self.r.warn("An image without its definition was dropped.")
            return None
        path = str(idef.dxf.get("filename", "") or "")
        w, h = (float(c) for c in tuple(idef.dxf.get("image_size", (1, 1)))[:2])
        w, h = max(1.0, w), max(1.0, h)
        o, u, v = e.dxf.insert, e.dxf.u_pixel, e.dxf.v_pixel
        ul = Underlay(source="image", path=path, name=os.path.splitext(os.path.basename(path.replace("\\", "/")))[0], pixels=[int(w), int(h)])
        ul.corners = [[float(o[0]), float(o[1]), 0.0], [float(o[0] + u[0] * w), float(o[1] + u[1] * w), 0.0], [float(o[0] + v[0] * h), float(o[1] + v[1] * h), 0.0]]
        ul.fade = max(0, min(100, int(e.dxf.get("fade", 0) or 0)))
        flags = int(e.dxf.get("flags", 3) or 0)
        ul.show = bool(flags & 1)
        if int(e.dxf.get("clipping_boundary_type", 1) or 1) in (1, 2) and e.boundary_path and len(e.boundary_path) >= 2:
            pts = [(float(p[0]), float(p[1])) for p in e.boundary_path]
            if len(pts) == 2:
                (x0, y0), (x1, y1) = pts
                pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            elif len(pts) > 3 and abs(pts[0][0] - pts[-1][0]) < 1e-9 and abs(pts[0][1] - pts[-1][1]) < 1e-9:
                pts = pts[:-1]
            clip = [[(x + 0.5) / w, 1.0 - (y + 0.5) / h] for x, y in pts]
            full = all(min(abs(c[0]), abs(c[0] - 1)) < 1e-6 and min(abs(c[1]), abs(c[1] - 1)) < 1e-6 for c in clip) and len(clip) == 4
            if not full:
                ul.clip = clip
                ul.clip_on = bool(flags & 4) and int(e.dxf.get("clipping", 0) or 0) != 0
        return ul

    def r_pdfunderlay(self, e):
        from app.doc import underlays as U
        from app.doc.kinds.underlay import Underlay

        udef = e.get_underlay_def()
        if udef is None:
            self.r.drop("PDFUNDERLAY")
            self.r.warn("A PDF underlay without its definition was dropped.")
            return None
        path = str(udef.dxf.get("filename", "") or "")
        try:
            page = max(1, int(str(udef.dxf.get("name", "1") or "1").strip() or 1))
        except ValueError:
            page = 1
            self.r.note('A PDF underlay names its page "%s"; page 1 is used.' % udef.dxf.get("name", ""))
        full = U.resolve(path, getattr(self, "folder", ""))
        try:
            if not os.path.isfile(full):
                raise U.UnderlayError("The file was not found.")
            info = U.pdf_info(full, page)
            wp, hp = info["w"], info["h"]
        except U.UnderlayError as err:
            wp, hp = 612.0, 792.0
            self.r.warn("PDF underlay %s: %s Its size is a placeholder until the file is found." % (os.path.basename(path.replace("\\", "/")), err))
        wn, hn = wp / 72.0, hp / 72.0
        sx, sy, _sz = e.scaling
        rot = math.radians(float(e.dxf.get("rotation", 0.0) or 0.0))
        ca, sa = math.cos(rot), math.sin(rot)
        o = e.dxf.insert
        uw, vh = wn * sx, hn * sy
        ul = Underlay(source="pdf", path=path, name=os.path.splitext(os.path.basename(path.replace("\\", "/")))[0], page=page, pixels=[wp, hp])
        ul.corners = [[float(o[0]), float(o[1]), 0.0], [float(o[0] + uw * ca), float(o[1] + uw * sa), 0.0], [float(o[0] - vh * sa), float(o[1] + vh * ca), 0.0]]
        ul.fade = max(0, min(100, int(e.dxf.get("fade", 0) or 0)))
        ul.show = bool(e.on)
        bp = [(float(p[0]), float(p[1])) for p in (e.boundary_path or [])]
        if len(bp) == 2:
            (x0, y0), (x1, y1) = bp
            bp = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        elif len(bp) > 3 and abs(bp[0][0] - bp[-1][0]) < 1e-9 and abs(bp[0][1] - bp[-1][1]) < 1e-9:
            bp = bp[:-1]
        if len(bp) >= 3:
            ul.clip = [[x / wn, y / hn] for x, y in bp]
            ul.clip_on = bool(e.clipping)
        return ul

    def r_viewport(self, e):
        from app.doc.entities import KINDS

        x = e.dxf
        cls = KINDS.get("viewport")
        vp = cls()
        vp.center = _v3(x.center)
        vp.width = float(x.width)
        vp.height = float(x.height)
        vh = float(x.get("view_height", vp.height) or vp.height)
        if sheetfile.is_sheet_itself(int(x.get("id", 0) or 0), vp.center, vp.width, vp.height, x.get("view_center_point", (0, 0)), vh):
            return None
        sheetfile.read_window(vp, x)
        self.windows[_h(x.handle)] = (vp.extra.get("view"), sheetfile.window_scale_name(self.doc, e))
        if "direction" in vp.extra.get("view", ()):
            self.r.note("A viewport on a layout looks at the model from the side; FormCAD draws what lies on the ground plane there and leaves out heights.")
        vp.scale = vh / vp.height if vp.height else 1.0
        fl = int(x.get("flags", 0) or 0)
        vp.on = int(x.get("status", 1) or 0) != 0 and not (fl & 131072)
        vp.locked = bool(fl & 16384)
        vp.vp_id = int(x.get("id", 0) or 0)
        try:
            vp.frozen = [str(n) for n in e.frozen_layers]
        except Exception:
            vp.frozen = []
        h = x.get("clipping_boundary_handle")
        if h:
            poly = self.doc.entitydb.get(h)
            if poly is not None:
                vp.clip = sheetfile.clip_of(poly) or None
        return vp

    def unknown(self, e):
        from app.doc.entities import Unknown

        u = Unknown()
        u.type_name = e.dxftype()
        u.handle = _h(e.dxf.get("handle"))
        try:
            u.layer = str(e.dxf.get("layer", "0") or "0")
        except Exception:
            pass
        try:
            from ezdxf.lldxf.tagwriter import TagCollector

            tc = TagCollector(dxfversion=self.doc.dxfversion)
            e.export_dxf(tc)
            flat = []
            for t in tc.tags:
                v = t.value
                if hasattr(v, "x"):
                    comps = [v.x, v.y, v.z]
                    flat.extend([[t.code + 10 * i, repr(float(c))] for i, c in enumerate(comps)])
                elif isinstance(v, (tuple, list)):
                    flat.extend([[t.code + 10 * i, repr(float(c))] for i, c in enumerate(v)])
                elif isinstance(v, bool):
                    flat.append([t.code, "1" if v else "0"])
                elif isinstance(v, (bytes, bytearray)):
                    flat.append([t.code, bytes(v).hex().upper()])
                else:
                    flat.append([t.code, str(v)])
            u.raw = {"dxf_tags": flat}
            if u.type_name in facewire.TYPES + tuple(facewire.WAYS):
                self.common(e, u)
                u.normal = [0.0, 0.0, 1.0]
                u.raw["look"] = True
            if u.type_name == dwgkept.TYPE:
                data = dwgkept.of_tags(flat) or {}
                u.type_name = str(data.get("type") or u.type_name)
                self.r.note("Entity type %s is not decoded; its picture is drawn and its data is written again when the drawing is saved as DWG %s." % (u.type_name, data.get("ver", "")))
            elif u.type_name in ("REGION", "3DSOLID", "BODY") and self.keep_acis(e, u):
                self.r.note("Entity type %s is kept with its ACIS data and drawn from it." % u.type_name)
            elif u.type_name in ACIS_SURFACES and self.keep_acis(e, u):
                self.r.note("Entity type %s is kept with its ACIS data but not shown." % u.type_name)
            elif u.type_name in scene_objs.TYPES:
                self.r.note("Entity type %s is kept and drawn as a symbol." % u.type_name)
            elif not facewire.lines(u.raw):
                self.r.note("Entity type %s is kept but not shown." % u.type_name)
        except Exception as err:
            self.r.drop(u.type_name)
            self.r.warn("An unknown %s could not be kept: %s" % (u.type_name, err))
        return u

    def r_light(self, e):
        return self.scene_obj(e)

    def r_camera(self, e):
        return self.scene_obj(e)

    def r_ole2frame(self, e):
        return self.scene_obj(e)

    def r_oleframe(self, e):
        return self.scene_obj(e)

    def scene_obj(self, e):
        u = self.unknown(e)
        tags = u.raw.get("dxf_tags")
        if not tags:
            return u
        out = []
        skip = False
        for c, v in tags:
            if c == 102:
                skip = str(v).startswith("{")
                continue
            if not skip:
                out.append([c, v])
        u.raw["dxf_tags"] = out
        try:
            self.common(e, u)
        except Exception:
            pass
        if u.type_name == "CAMERA":
            v = self.doc.entitydb.get(str(e.dxf.get("view_handle", "0")))
            if v is not None and v.dxftype() == "VIEW":
                x = v.dxf
                u.raw["camera"] = {"view": str(x.name), "target": _v3(x.get("target", (0, 0, 0))), "direction": _v3(x.get("direction", (0, 0, 1))),
                                   "lens": float(x.get("focal_length", 50.0)), "height": float(x.get("height", 1.0)), "width": float(x.get("width", 1.0)),
                                   "plottable": int(x.get("camera_plottable", 0) or 0)}
        return u

    def keep_acis(self, e, u) -> bool:
        import base64

        try:
            if getattr(e, "has_binary_data", False) and e.sab:
                u.raw["acis"] = {"sab": base64.b64encode(bytes(e.sab)).decode("ascii")}
            elif e.sat:
                u.raw["acis"] = {"sat": "\n".join(str(s) for s in e.sat)}
            else:
                return False
        except Exception as err:
            self.r.warn("The ACIS data of a %s could not be read: %s" % (u.type_name, err))
            return False
        out = []
        inside = None
        xdict = False
        for c, v in u.raw["dxf_tags"]:
            if c == 102 and str(v).startswith("{ACAD_XDICTIONARY"):
                xdict = True
                continue
            if xdict:
                xdict = not (c == 102 and str(v).startswith("}"))
                continue
            if c == 100:
                inside = v
            elif c == 1001:
                inside = None
            if inside == "AcDbModelerGeometry" and c in (1, 3):
                continue
            if inside == "AcDb3dSolid" and c == 350:
                continue
            out.append([c, v])
        u.raw["dxf_tags"] = out
        try:
            self.common(e, u)
        except Exception:
            pass
        return True

    def finish(self, fc: dict) -> None:
        d = self.d
        sheetfile.finish_windows(self.doc, d, self.windows)
        for ins, texts in self.shift_jobs:
            self.attrib_shifts(ins, texts)
        for stored, shown in self.twins:
            shown.attributes = copy.deepcopy(stored.attributes)
        if self.stood:
            n = sum(self.stood.values())
            self.r.note("%d object%s in a tilted plane (%s) %s shown as seen from above, at the right place. Saved as DXF or DWG without a change of shape, %s back in %s plane." % (n, "" if n == 1 else "s", ", ".join("%d %s" % (c, k) for k, c in sorted(self.stood.items())), "is" if n == 1 else "are", "it goes" if n == 1 else "they go", "its" if n == 1 else "their"))
        if self.tilted:
            n = sum(self.tilted.values())
            self.r.note("%d object%s in a tilted plane (%s) %s drawn flat, so the place can be wrong. The direction of the plane is kept when the drawing is saved." % (n, "" if n == 1 else "s", ", ".join("%d %s" % (c, k) for k, c in sorted(self.tilted.items())), "is" if n == 1 else "are"))
        for h in list(self.restored.keys()):
            for ph in self.parts.get(h, []):
                if ph in d.ents:
                    ent = d.ents.pop(ph)
                    lst = d.spaces.get(ent.owner)
                    if lst is not None and ph in lst:
                        lst.remove(ph)
        for name in self.drop_blocks:
            if name and name.startswith("*"):
                self.remove_block(name)
        used = {h for h in d.ents if h > 0}
        top = max(used | {0x100, dxfobjs.max_handle(self.objs)})
        remap = {}
        for h in list(d.ents.keys()):
            if h <= 0:
                top += 1
                ent = d.ents.pop(h)
                ent.handle = top
                remap[h] = top
                d.ents[top] = ent
        if remap:
            for sp, lst in d.spaces.items():
                d.spaces[sp] = [remap.get(h, h) for h in lst]
        dxfgroups.read(self.doc, d, self.objs, fc)
        hs = fc.get("_handles")
        d.next_handle = max(top + 1, int(hs["next"]) if isinstance(hs, dict) and isinstance(hs.get("next"), int) else 0, d.next_handle)
        rest = fc.get("_drawing")
        if isinstance(rest, dict):
            d.relations = copy.deepcopy(rest.get("relations", {}))
            for k, v in (rest.get("foreign") or {}).items():
                if k != dxfobjs.KEY:
                    d.foreign[k] = v
            d.tolerances = {**d.tolerances, **(rest.get("tolerances") or {})}
        from app.doc import container

        container.repair(d)
        if not d.tables["layouts"]:
            d.tables["layouts"].put(__import__("app.doc.tables", fromlist=["new_layout"]).new_layout("Layout1", 1, d.metric))
            d.spaces.setdefault("layout:Layout1", [])
        for h, ent in d.ents.items():
            if ent.kind == "hatch" and ent.associative:
                pass
        if self.auditor is not None:
            try:
                for m in list(self.auditor.fixes)[:20]:
                    self.r.warn("Repaired: " + str(m.message))
                for m in list(self.auditor.errors)[:20]:
                    self.r.warn("Problem: " + str(m.message))
            except Exception:
                pass

    def remove_block(self, name: str) -> None:
        d = self.d
        d.tables["blocks"].drop(name)
        sp = "block:" + name
        for h in d.spaces.pop(sp, []):
            d.ents.pop(h, None)


def _turned(run: list) -> list:
    return [[p[0], p[1], -run[i - 1][2] if i else 0.0] for i, p in list(enumerate(run))[::-1]]


def _spread(points) -> float:
    xs, ys = [float(p[0]) for p in points], [float(p[1]) for p in points]
    return max(max(xs) - min(xs), max(ys) - min(ys)) if xs else 0.0


def _spun(p, angle: float) -> tuple:
    c, s = math.cos(angle), math.sin(angle)
    return c * p[0] - s * p[1], s * p[0] + c * p[1]


def _same_pattern(fams: list, own: list):
    """The start point of a pattern when its lines are the given ones moved as a whole, else None."""
    if len(fams) != len(own):
        return None
    shift = None
    for a, b in zip(fams, own):
        turn = (a["angle"] - b["angle"]) % 360.0
        near = max(1e-9, 2e-3 * math.hypot(*b["offset"]))
        if min(turn, 360.0 - turn) > 1e-3 or len(a["dashes"]) != len(b.get("dashes") or []):
            return None
        if any(abs(p - q) > near for p, q in zip(a["offset"] + a["dashes"], list(b["offset"]) + list(b.get("dashes") or []))):
            return None
        move = (a["origin"][0] - b["origin"][0], a["origin"][1] - b["origin"][1])
        if shift is not None and math.dist(shift, move) > near:
            return None
        shift = shift or move
    return shift


class _Heard(logging.Handler):
    WORDS = ("invalid", "remove", "misplaced", "ignore", "skip", "discard")

    def __init__(self):
        super().__init__(logging.DEBUG)
        self.lines: list = []

    def emit(self, record):
        text = record.getMessage()
        if record.levelno >= logging.WARNING or any(w in text.lower() for w in self.WORDS):
            self.lines.append(text)


def _quick_text(path: str, report: Report):
    """The plain objects of the file and the document of all the rest, or nothing where the full reader has to look at every object."""
    words = dxftext.load(path)
    text = words.text if words.text is not None else words.ascii
    if text is None or dxftext.cut_off(path):
        return None, None
    encoding, note = words.encoding, words.note
    del words
    found = dxfquick.split(text, lambda e, dst: Reader(None, report).common(e, dst))
    del text
    if found is None:
        return None, None
    try:
        doc = ezdxf.read(io.StringIO(found.rest))
    except (ZC.DXFError, UnicodeDecodeError, ValueError, KeyError, IndexError):
        return None, None
    found.rest = ""
    if encoding:
        doc.encoding = encoding
    else:
        doc.filename = path
    if note:
        report.note(note)
    return doc, found


def load_quick(path: str, report: Report):
    return _heard(report, lambda: _quick_text(path, report), lambda got: got[0] is not None)


def load_ezdxf(path: str, recover: bool, report: Report):
    return _heard(report, lambda: _load_ezdxf(path, recover, report))


def _heard(report: Report, load, counts=lambda got: True):
    log = logging.getLogger("ezdxf")
    heard, level, spread = _Heard(), log.level, log.propagate
    log.addHandler(heard)
    log.setLevel(logging.DEBUG)
    log.propagate = False
    told = True
    try:
        got = load()
        told = counts(got)
        return got
    finally:
        log.removeHandler(heard)
        log.setLevel(level)
        log.propagate = spread
        for text in heard.lines[:40] if told else ():
            if "xdata" in text.lower():
                report.drop("extended data")
            report.warn("Left out or repaired while reading: %s" % text)


def _repaired(path: str, words):
    try:
        if words.text is None:
            return ezrecover.readfile(path)
        return ezrecover.read(io.BytesIO(words.escaped()))
    except ZC.DXFStructureError as err:
        marked, n = _marked(path, words, err)
        if not n:
            raise
        return ezrecover.read(io.BytesIO(marked.escaped()))


def _marked(path: str, words, err) -> tuple:
    return dxftext.with_markers(path, words) if "subclass" in str(err) else (words, 0)


def _load_ezdxf(path: str, recover: bool, report: Report):
    auditor = None
    try:
        words = dxftext.load(path)
    except OSError as err:
        raise InterchangeError("Cannot open the file: %s" % err, "io")
    if words.note:
        report.note(words.note)
    if dxftext.cut_off(path):
        report.warnings.insert(0, CUT_OFF)
        report.drop("end of the file")
        if not dxftext.is_binary(path):
            words = dxftext.mended(path, words)
            report.note("The file has structure errors, so it was read again in repair mode.")
            try:
                return _repaired(path, words)
            except (ZC.DXFError, ValueError, KeyError, IndexError, TypeError, AttributeError) as err:
                raise InterchangeError("This DXF file is damaged and could not be repaired. Save it again from the program that made it, or use another copy.", "corrupt") from err
    if recover:
        doc, auditor = _repaired(path, words)
        report.note("The file was repaired while reading.")
        return doc, auditor
    try:
        if words.text is None:
            return ezdxf.readfile(path), None
        doc = ezdxf.read(words.stream())
        doc.encoding = words.encoding
        return doc, None
    except (ZC.DXFStructureError, ZC.DXFError, UnicodeDecodeError, ValueError, KeyError, IndexError) as err:
        try:
            marked, n = _marked(path, words, err)
            if n:
                doc = ezdxf.read(marked.stream())
                doc.encoding = marked.encoding
                report.note("%d object%s named no class for %s values; the names were filled in while reading." % (n, "" if n == 1 else "s", "its" if n == 1 else "their"))
                return doc, None
        except (ZC.DXFError, ValueError, KeyError, IndexError, OSError):
            pass
        log = logging.getLogger("formcad.interchange")
        log.info("reading a damaged DXF again in repair mode: %r", err)
        report.note("The file has structure errors, so it was read again in repair mode.")
        try:
            doc, auditor = _repaired(path, words)
        except InterchangeError as err2:
            raise InterchangeError("The DXF file could not be read, even in repair mode: %s" % err2, "corrupt") from err2
        except Exception as err2:
            log.info("a damaged DXF could not be repaired: %r", err2)
            raise InterchangeError("This DXF file is damaged and could not be repaired. Save it again from the program that made it, or use another copy.", "corrupt") from err2
        return doc, auditor
    except IOError as err:
        raise InterchangeError("Cannot open the file: %s" % err.strerror if err.strerror else "This file is not a DXF drawing, or it is empty.", "io") from err


def read_file(path: str, recover: bool = False, report: Report | None = None, held: dict | None = None):
    """`held` holds entities of a DWG that are not in the DXF made from it."""
    report = report or Report()
    src = os.path.realpath(os.path.expanduser(path))
    try:
        size = os.path.getsize(src)
    except OSError as err:
        raise InterchangeError("Cannot open the file: %s" % err, "io")
    if size > MAX_FILE:
        raise InterchangeError("The file is larger than the 512 MB limit.", "toolarge")
    doc = found = auditor = None
    before = copy.deepcopy(report.__dict__)
    if QUICK and not recover and not held:
        try:
            doc, found = load_quick(src, report)
        except OSError as err:
            raise InterchangeError("Cannot open the file: %s" % err, "io")
    if doc is None:
        doc, auditor = load_ezdxf(src, recover, report)
    if held:
        from app.interchange import dwgplain

        dwgplain.put_back(doc, held)

    def drawing(doc, auditor, found):
        rd = Reader(doc, report, auditor, found)
        rd.folder = os.path.dirname(src)
        rd.path = src
        return rd.run()

    try:
        try:
            d = drawing(doc, auditor, found)
        except dxfquick.Reread:
            report.__dict__.update(before)
            doc = found = None
            doc, auditor = load_ezdxf(src, recover, report)
            d = drawing(doc, auditor, None)
    except InterchangeError:
        raise
    except Exception as err:
        logging.getLogger("formcad.interchange").exception("a DXF could not be turned into a drawing")
        raise InterchangeError("This DXF file holds something FormCAD could not turn into a drawing. It is damaged. Save it again from the program that made it, or use another copy.", "baddoc") from err
    if auditor is not None or dxftext.is_binary(src):
        plaintext.clean_drawing(d)
    return d, report
