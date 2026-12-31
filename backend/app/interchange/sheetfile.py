"""Sheets in DXF and DWG files: their names, page setups, windows and layer overrides, in the terms of the file and in FormCAD's own."""
import math

from ezdxf.layouts import Paperspace

from app.doc import layouts as L
from app.doc import papers, viewlook
from app.interchange.dxfcommon import _u_escapes

AREAS = {0: "display", 1: "extents", 2: "limits", 3: "view", 4: "window", 5: "layout"}
CODES = {v: k for k, v in AREAS.items()}
KEPT = ("page_setup_name", "plot_view_name", "plot_configuration_file", "shade_plot_mode", "shade_plot_resolution_level", "shade_plot_custom_dpi", "paper_image_origin_x", "paper_image_origin_y",
        "unit_factor", "standard_scale_type")
STYLES_SHOWN, CENTRED, STANDARD, STYLES, LINEWEIGHTS = 2, 4, 16, 32, 128
RECORD = {"page_setup": "page_setup_name", "printer": "plot_configuration_file", "paper_size": "paper_size", "plot_flags": "plot_layout_flags", "margin_left": "left_margin", "margin_bottom": "bottom_margin",
          "margin_right": "right_margin", "margin_top": "top_margin", "paper_width": "paper_width", "paper_height": "paper_height", "paper_units": "plot_paper_units", "plot_rotation": "plot_rotation",
          "plot_type": "plot_type", "plot_view_name": "plot_view_name", "real_world_units": "scale_numerator", "drawing_units": "scale_denominator", "style_sheet": "current_style_sheet",
          "scale_type": "standard_scale_type", "scale_factor": "unit_factor", "shade_plot_mode": "shade_plot_mode", "shade_plot_res": "shade_plot_resolution_level", "shade_plot_dpi": "shade_plot_custom_dpi",
          "flags": "layout_flags", "limmin": "limmin", "limmax": "limmax", "insbase": "insert_base", "extmin": "extmin", "extmax": "extmax", "elevation": "elevation"}
PAIRS = {"plot_origin": ("plot_origin_x_offset", "plot_origin_y_offset"), "window_min": ("plot_window_x1", "plot_window_y1"), "window_max": ("plot_window_x2", "plot_window_y2"),
         "paper_image_origin": ("paper_image_origin_x", "paper_image_origin_y")}


def _same(a, b) -> bool:
    return all(abs(p - q) <= 1e-6 for p, q in zip(a, b))


def free_name(raw, used: set) -> str:
    """A name that a sheet can have here; `used` holds the names taken so far, folded."""
    clean = "".join("_" if c in L.BAD_CHARS or ord(c) < 32 else c for c in str(raw or "")).strip()[:L.MAX_NAME].strip()
    n = 1
    if not clean:
        while "layout%d" % n in used:
            n += 1
        clean = "Layout%d" % n
    name = clean
    n = 1
    while name.casefold() in used or name.casefold() == "model":
        n += 1
        tail = " (%d)" % n
        name = clean[:L.MAX_NAME - len(tail)] + tail
    used.add(name.casefold())
    return name


def renamed(raw, name: str) -> str:
    raw = str(raw or "")
    if raw == name:
        return ""
    if not raw.strip():
        return "A layout without a name is now called \"%s\"." % name
    short = raw if len(raw) <= 60 else raw[:60] + "..."
    return "Layout \"%s\" is now called \"%s\", because the name was taken or cannot be used." % (short, name if len(name) <= 60 else name[:60] + "...")


def rescue(doc, report) -> None:
    """Sheets that ezdxf leaves aside because their name is there twice, or because only the block of their objects is left."""
    held = doc.layouts._layouts
    seen = {lay.dxf_layout.dxf.handle for lay in held.values()}
    blocks = {lay.layout_key for lay in held.values()}
    used = {str(lay.name).strip().casefold() for lay in held.values()}
    lost = []
    for o in doc.objects:
        if o.dxftype() != "LAYOUT" or o.dxf.handle in seen or o.dxf.get("block_record_handle") in blocks:
            continue
        br = doc.entitydb.get(o.dxf.get("block_record_handle") or "0")
        if br is not None and br.dxftype() == "BLOCK_RECORD" and str(br.dxf.name).casefold().startswith("*paper_space"):
            lost.append((o, br))
            blocks.add(br.dxf.handle)
    for o, br in lost:
        try:
            br.dxf.layout = o.dxf.handle
            raw = o.dxf.get("name")
            name = free_name(raw, used)
            doc.layouts._add_layout(name, Paperspace(o, doc))
            report.note(renamed(raw, name) or "Layout \"%s\" was missing in the list of layouts of the file and is back." % name)
        except Exception as err:
            report.warn("Layout \"%s\" could not be read and was left out: %s" % (o.dxf.get("name"), err))
    for blk in list(doc.blocks):
        if not str(blk.name).casefold().startswith("*paper_space") or blk.block_record_handle in blocks or not len(blk):
            continue
        name = free_name("", used)
        try:
            doc.layouts._new_from_block_layout(name, blk, 1 + len(held))
            report.note("The objects of a layout without a page setup are now on layout \"%s\"." % name)
        except Exception as err:
            report.warn("The objects of a layout without a page setup were left out: %s" % err)


def tab_order(lays) -> list:
    """The sheets as the tabs show them: the ones without a place, or with a place that is taken, come after the others of that place."""
    rows = list(enumerate(lays))
    place = lambda lay: int(lay.dxf.get("taborder", 0) or 0)
    rows.sort(key=lambda r: (place(r[1]) <= 0, place(r[1]), r[0]))
    return [lay for _i, lay in rows]


def turned(m, rot: int) -> list:
    """Left, bottom, right and top margin as the sheet shows them, from those of the paper before it is turned."""
    left, bottom, right, top = m
    return [[left, bottom, right, top], [top, left, bottom, right], [right, top, left, bottom], [bottom, right, top, left]][rot % 4]


def turned_back(m, rot: int) -> list:
    return turned(m, 4 - rot % 4)


def read_setup(doc, lay, ps: dict, ours: bool, report) -> dict:
    """`ours`: `ps` came with the file, written by FormCAD."""
    x = lay.dxf
    num = lambda k, v=0.0: float(x.get(k, v) or 0.0)
    whole = lambda k, v=0: int(x.get(k, v) or 0)
    word = lambda k: _u_escapes(str(x.get(k, "") or ""))
    if doc.dxfversion < "AC1015":
        return old_setup(doc, ps)
    try:
        w, h, rot = num("paper_width"), num("paper_height"), whole("plot_rotation") % 4
        ps["paper"] = word("paper_size")
        ps["paper_mm"] = whole("plot_paper_units", 1) != 0
        if not (w > 0 and h > 0):
            size = papers.lookup(ps["paper"])
            w, h, rot = (size["width"], size["height"], rot) if size else (0.0, 0.0, 0)
        if w > 0 and h > 0:
            w, h = (h, w) if rot % 2 else (w, h)
            ps["width"], ps["height"], ps["landscape"], ps["rotation"] = w, h, w >= h, rot
        raw = [num("left_margin"), num("bottom_margin"), num("right_margin"), num("top_margin")]
        margins = turned(raw, rot)
        if not (ours and _same(ps.get("margins") or raw, raw)):
            ps["margins"] = margins
        fl = whole("plot_layout_flags")
        ps["display_styles"], ps["center"], ps["plot_lineweights"] = bool(fl & STYLES_SHOWN), bool(fl & CENTRED), bool(fl & LINEWEIGHTS)
        ps["plot_area"] = AREAS.get(whole("plot_type", 5), "layout")
        ps["plot_view"] = word("plot_view_name")
        ps["window"] = [num("plot_window_x1"), num("plot_window_y1"), num("plot_window_x2"), num("plot_window_y2")]
        a, b = num("scale_numerator", 1), num("scale_denominator", 1)
        scale = a / b if a > 0 and b > 0 else 1.0
        kept_fit = ours and ps.get("fit") and abs(float(ps.get("scale") or 1.0) - scale) <= 1e-9 * scale
        ps["fit"] = bool(kept_fit or fl & STANDARD and whole("standard_scale_type", 16) == 0)
        if abs(float(ps.get("scale") or 1.0) - scale) > 1e-9 * scale:
            ps.pop("scale_text", None)
        ps["scale"] = scale
        shift = [num("plot_origin_x_offset"), num("plot_origin_y_offset")]
        if not ours:
            ps["corner"] = "printable"
        if not ours or ps.get("corner") == "printable" or ps["plot_area"] != "layout":
            ps["offset"] = shift
        elif not _same(ps.get("offset") or [0.0, 0.0], shift):
            ps["offset"] = [margins[0] + shift[0], margins[1] + shift[1]]
        ps["style_table"] = word("current_style_sheet")
        ps["use_styles"] = bool(fl & STYLES) or not ps["style_table"]
        cfg = word("plot_configuration_file")
        ps["device"] = cfg if cfg and cfg.casefold() != "none_device" else "None"
        ps["source"] = {"flags": fl, "scale": scale, **{k: word(k) if isinstance(x.get(k), str) else x.get(k) for k in KEPT if isinstance(x.get(k), (int, float, str))}}
    except Exception as err:
        report.warn("Page setup of layout %s was read partly: %s" % (lay.name, err))
    return ps


def old_setup(doc, ps: dict) -> dict:
    """R12 has no page setup; the limits of paper space are the sheet."""
    try:
        lo, hi = doc.header["$PLIMMIN"], doc.header["$PLIMMAX"]
        w, h = float(hi[0]) - float(lo[0]), float(hi[1]) - float(lo[1])
        ps["paper_mm"] = max(w, h) > 100.0
        k = L.base_mm(ps)
        if papers.sane(w * k, h * k):
            ps.update(width=w * k, height=h * k, landscape=w >= h, offset=[-float(lo[0]) * k, -float(lo[1]) * k], paper="")
        else:
            ps["paper_mm"] = True
    except Exception:
        ps["paper_mm"] = True
    return ps


def write_setup(d, lay, rec: dict, report) -> None:
    ps = L.normalize(d, rec.get("page_setup"))
    src = ps.get("source") or {}
    x = lay.dxf
    try:
        for k in KEPT:
            if k in src and x.is_supported(k):
                x.set(k, src[k])
        w, h = L.sheet_size(ps)
        rot = int(ps.get("rotation", 1 if ps["landscape"] else 0))
        x.paper_width, x.paper_height = (h, w) if rot % 2 else (w, h)
        x.plot_rotation = rot
        m = ps["margins"]
        x.left_margin, x.bottom_margin, x.right_margin, x.top_margin = turned_back(m, rot)
        x.plot_paper_units = 1 if ps["paper_mm"] else 0
        area = ps["plot_area"]
        x.plot_type = CODES.get(area, 5)
        x.plot_view_name = str(ps.get("plot_view") or "")
        x.plot_window_x1, x.plot_window_y1, x.plot_window_x2, x.plot_window_y2 = [float(v) for v in ps["window"]]
        s = 1.0 if area == "layout" and ps["fit"] else float(ps["scale"] or 1.0)
        x.scale_numerator, x.scale_denominator = (s, 1.0) if s >= 1 else (1.0, 1.0 / s)
        flags = int(src.get("flags", 0)) & ~(STYLES_SHOWN | CENTRED | STANDARD | LINEWEIGHTS)
        if ps["style_table"]:
            flags = flags | STYLES if ps.get("use_styles", True) else flags & ~STYLES
        if ps["fit"] and area != "layout":
            flags |= STANDARD
            x.standard_scale_type = 0
        elif "scale" in src and abs(float(src["scale"]) - s) <= 1e-9 * s:
            flags |= int(src.get("flags", 0)) & STANDARD
        else:
            x.standard_scale_type, x.unit_factor = 16, s
            flags |= STANDARD if s == 1.0 else 0
        for bit, on in ((STYLES_SHOWN, ps["display_styles"]), (CENTRED, ps["center"]), (LINEWEIGHTS, ps["plot_lineweights"])):
            flags |= bit if on else 0
        x.plot_layout_flags = flags
        off = ps["offset"]
        if area == "layout" and ps.get("corner") != "printable":
            off = [off[0] - m[0], off[1] - m[1]]
        x.plot_origin_x_offset, x.plot_origin_y_offset = float(off[0]), float(off[1])
        x.current_style_sheet = str(ps["style_table"] or "")
        if ps["device"] and ps["device"] != "None":
            x.plot_configuration_file = str(ps["device"])
        x.paper_size = str((rec.get("page_setup") or {}).get("paper") or "")
        x0, y0, x1, y1 = L.sheet_rect(d, ps)
        x.limmin, x.limmax = (x0, y0), (x1, y1)
    except Exception as err:
        report.warn('Page setup of layout "%s" was written partly: %s' % (rec["name"], err))


def from_record(lay, r: dict) -> None:
    """A page setup out of the LAYOUT record of a DWG file."""
    x = lay.dxf
    got = {attr: r[k] for k, attr in RECORD.items() if k in r}
    for k, two in PAIRS.items():
        if k in r:
            got.update(zip(two, r[k]))
    for k, v in got.items():
        if x.is_supported(k):
            x.set(k, str(v).replace("\r", " ").replace("\n", " ") if isinstance(v, str) else v)


def is_sheet_itself(number: int, centre, width: float, height: float, view, view_height: float) -> bool:
    """Whether a window is paper space itself, the first one of every sheet: it shows the paper at its own place and size,
    or lies about the corner of the paper as it does on a sheet that was never opened."""
    if number != 1:
        return False
    if abs(centre[0]) <= 1e-9 and abs(centre[1]) <= 1e-9:
        return True
    slack = 1e-3 * max(abs(width), abs(height), 1e-9)
    return abs(view_height - height) <= slack and abs(view[0] - centre[0]) <= slack and abs(view[1] - centre[1]) <= slack


def read_window(vp, x) -> None:
    centre = x.get("view_center_point", (0, 0))
    target, direction = x.get("view_target_point", (0, 0, 0)), x.get("view_direction_vector", (0, 0, 1))
    vp.view_center, look = viewlook.from_file(target, direction, math.radians(float(x.get("view_twist_angle", 0.0) or 0.0)), centre)
    vp.extra = {**vp.extra, "view": look} if look else {k: v for k, v in vp.extra.items() if k != "view"}


def window_attribs(vp) -> dict:
    v = viewlook.to_file(vp)
    out = {"view_center_point": v["center"]}
    if v["direction"] != viewlook.TOP:
        out["view_direction_vector"] = v["direction"]
    if v["twist"]:
        out["view_twist_angle"] = math.degrees(v["twist"])
    return out


def read_scales(doc, d) -> None:
    from app.doc import annotation

    try:
        lst = doc.rootdict.get("ACAD_SCALELIST")
        rows = [o for _k, o in lst.items()] if lst is not None else []
    except Exception:
        return
    table = d.tables["scales"]
    for o in rows:
        try:
            tags = {t.code: t.value for t in o.xtags.get_subclass("AcDbScale")}
            name, paper, drawing = str(tags[300]).strip(), float(tags[140]), float(tags[141])
        except Exception:
            continue
        if name and "_XREF" not in name.upper() and paper > 0 and drawing > 0 and not table.has(name) and len(table) < annotation.MAX_SCALES:
            table.put({"name": name, "paper": paper, "drawing": drawing})


def window_scale_name(doc, e) -> str:
    """The annotation scale that a window has in the file."""
    try:
        rec = e.get_extension_dict().dictionary.get("ASDK_XREC_ANNOTATION_SCALE_INFO") if e.has_extension_dict else None
        for t in rec.tags if rec is not None else ():
            if t.code == 340:
                return str(next(v.value for v in doc.entitydb[t.value].xtags.get_subclass("AcDbScale") if v.code == 300)).strip()
    except Exception:
        pass
    return ""


def read_overrides(doc, d) -> None:
    for layer in doc.layers:
        if not layer.has_extension_dict:
            continue
        try:
            made = layer.get_vp_overrides()
            rows = dict(made._overrides)
        except Exception:
            continue
        for handle, o in rows.items():
            vp = d.ents.get(int(handle, 16))
            if vp is None or vp.kind != "viewport":
                continue
            plain = made._get_overrides("-")
            row = {}
            if o.rgb is not None and o.rgb != plain.rgb:
                row["color"] = "#%02X%02X%02X" % tuple(o.rgb)
            elif o.aci != plain.aci or o.rgb != plain.rgb:
                row["color"] = o.aci
            if o.linetype != plain.linetype:
                row["linetype"] = o.linetype
            if o.lineweight != plain.lineweight:
                row["lineweight"] = o.lineweight
            if abs(o.transparency - plain.transparency) > 1e-6:
                row["transparency"] = int(round(o.transparency * 100))
            if row:
                name = layer.dxf.name
                vp.overrides = {**vp.overrides, name.casefold(): {"name": name, **vp.overrides.get(name.casefold(), {}), **row}}


def write_overrides(doc, made: list, report) -> None:
    """`made`: the windows with the entity each became."""
    asked = {}
    for vp, e in made:
        for key, o in vp.overrides.items():
            asked.setdefault(key, []).append((e.dxf.handle, o))
    for layer in doc.layers:
        rows = asked.get(str(layer.dxf.name).casefold(), [])
        if not rows and not layer.has_extension_dict:
            continue
        try:
            made_here = layer.get_vp_overrides()
            if not rows and not made_here.has_overrides():
                continue
            made_here._overrides.clear()
            for handle, o in rows:
                col = o.get("color")
                if isinstance(col, str) and col.startswith("#"):
                    made_here.set_rgb(handle, tuple(int(col[i:i + 2], 16) for i in (1, 3, 5)))
                elif col is not None:
                    made_here.set_color(handle, int(col))
                    made_here.set_rgb(handle, None)
                if o.get("linetype") and o["linetype"] in doc.linetypes:
                    made_here.set_linetype(handle, o["linetype"])
                if o.get("lineweight") is not None:
                    made_here.set_lineweight(handle, int(o["lineweight"]))
                if o.get("transparency") is not None:
                    made_here.set_transparency(handle, max(0.0, min(1.0, float(o["transparency"]) / 100.0)))
            made_here.commit()
        except Exception as err:
            report.warn("The changes of layer \"%s\" in single viewports were not written: %s" % (layer.dxf.name, err))


def clip_of(e):
    """The corners of the outline that cuts a window, whatever closed object it is."""
    kind = e.dxftype()
    if kind == "LWPOLYLINE":
        side = -1.0 if e.dxf.get("extrusion", (0, 0, 1))[2] < 0 else 1.0
        return [{"p": [side * float(p[0]), float(p[1])], "bulge": side * float(p[4])} for p in e.get_points("xyseb")]
    if kind == "POLYLINE" and e.is_2d_polyline:
        return [{"p": [float(v.dxf.location[0]), float(v.dxf.location[1])], "bulge": float(v.dxf.get("bulge", 0.0) or 0.0)} for v in e.vertices]
    if kind == "CIRCLE":
        c, r = e.ocs().to_wcs(e.dxf.center), float(e.dxf.radius)
        return [{"p": [c[0] + r, c[1]], "bulge": 1.0}, {"p": [c[0] - r, c[1]], "bulge": 1.0}]
    if kind in ("ELLIPSE", "SPLINE"):
        pts = [(float(p[0]), float(p[1])) for p in e.flattening(max(1e-6, 1e-3))]
        if len(pts) > 1 and _same(pts[0], pts[-1]):
            pts.pop()
        return [{"p": list(p), "bulge": 0.0} for p in pts[:4096]]
    return None


def finish_windows(doc, d, windows: dict) -> None:
    """What the file says about a window counts, not what FormCAD kept with it."""
    for h, (look, scale) in windows.items():
        vp = d.ents.get(h)
        if vp is None or vp.kind != "viewport":
            continue
        vp.extra = {k: v for k, v in vp.extra.items() if k != "view"}
        if look:
            vp.extra["view"] = look
        if not vp.anno_scale:
            near = next((r["name"] for r in d.tables["scales"].values() if abs(d.scale_value(r["name"]) - vp.scale) <= 1e-9 * max(1.0, vp.scale)), "")
            vp.anno_scale = scale if d.tables["scales"].has(scale) else near
    read_overrides(doc, d)


def first_sheet(doc, name: str):
    """The paper space that every file has, under a new name that may differ from the old one in case only."""
    old = doc.paperspace()
    if old.name != name:
        doc.layouts._discard(old)
        doc.layouts._add_layout(name, old)
    return old


def _ref(v) -> int:
    return int((v.get("ref") if isinstance(v, dict) else v) or 0)


def of_records(doc, objs: dict, recs: dict, blocks: list, notes) -> tuple:
    """The sheets of a DWG file by the handle of their block, and the windows that are paper space itself, each with number 1.
    `blocks`: the paper space blocks, the active one first."""
    raw, place, records = {}, {}, {}
    for h, o in sorted(objs.items()):
        if o.name == "LAYOUT" and o.fields.get("block") in blocks and o.fields["block"] not in raw:
            raw[o.fields["block"]], place[o.fields["block"]] = str(o.fields.get("name") or ""), int(o.fields.get("order") or 0)
    for h, r in sorted(recs.items()):
        if r.get("_name") == "LAYOUT" and _ref(r.get("block")) in blocks:
            b = _ref(r.get("block"))
            records.setdefault(b, r)
            raw.setdefault(b, str(r.get("name") or ""))
            place.setdefault(b, int(r.get("tab_order") or 0))
    held = {o.owner if o.entmode == 0 else blocks[0] for o in objs.values() if getattr(o, "entmode", 2) in (0, 1)}
    order = sorted((b for b in blocks if b in raw or b == blocks[0] or b in held), key=lambda b: (b not in raw, place.get(b, 0) <= 0, place.get(b, 0), blocks.index(b)))
    used, sheets = set(), {}
    chosen = {b: free_name(raw.get(b, ""), used) for b in order}
    for i, b in enumerate(order, 1):
        name = chosen[b]
        try:
            sheets[b] = first_sheet(doc, name) if b == blocks[0] else None
        except Exception as err:
            notes['Layout "%s" could not be read and was left out (%s)' % (name[:60], str(err)[:60])] += 1
    for i, b in enumerate(order, 1):
        name = chosen[b]
        try:
            if sheets.get(b) is None:
                sheets[b] = doc.layouts.new(name)
            sheets[b].dxf.taborder = i
            if b in raw and (told := renamed(raw[b], name)):
                notes[told.rstrip(".")] += 1
            if b in records:
                from_record(sheets[b], records[b])
        except Exception as err:
            sheets.pop(b, None)
            notes['Layout "%s" could not be read and was left out (%s)' % (name[:60], str(err)[:60])] += 1
    windows = {}
    for b in order:
        own = [_ref(x.get("h")) for x in (records.get(b) or {}).get("viewports") or []]
        mine = [h for h, o in sorted(objs.items()) if o.name == "VIEWPORT" and not o.fields.get("broken") and (o.owner == b if o.entmode == 0 else o.entmode == 1 and b == blocks[0])]
        first = next((h for h in own if h in mine), mine[0] if mine else 0)
        if first:
            f = objs[first].fields
            if is_sheet_itself(1, f["center"], f["width"], f["height"], f["view_center"], f["view_height"]):
                windows[first] = 1
    return sheets, windows


def sift(doc) -> list:
    """Takes out what cannot be written, and names it."""
    from ezdxf.lldxf.tagwriter import TagCollector

    lost = []
    for e in list(doc.entitydb.values()):
        try:
            if e.is_alive:
                e.export_dxf(TagCollector(dxfversion=doc.dxfversion))
        except Exception as err:
            lost.append("A %s (handle %s) could not be read and was left out (%s)" % (e.dxftype(), e.dxf.get("handle"), str(err)[:60]))
            lay = next((b for b in doc.blocks if b.block_record_handle == e.dxf.get("owner")), None)
            if lay is not None:
                lay.delete_entity(e)
            else:
                e.destroy()
    return lost
