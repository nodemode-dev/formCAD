import math
import os

from app.doc import layouts as L
from app.output import build, devices, pdfwrite, plotstyle, pngwrite, printers, raster, request as R, svgwrite
from app.output.sheet import Sheet

MIMES = {"pdf": "application/pdf", "png": "image/png", "svg": "image/svg+xml"}


def _target(path, ext: str) -> str:
    from app.core import outputs

    try:
        return outputs.checked(str(path), (ext,), ext)
    except outputs.OutputRefused as err:
        raise R.PlotError(str(err))


def _put(path, ext: str, data: bytes) -> str:
    from app.interchange import faults
    from app.interchange.errors import InterchangeError

    full = _target(path, ext)
    try:
        with faults.writing(full) as tmp:
            with open(tmp, "wb") as fh:
                fh.write(data)
    except InterchangeError as err:
        raise R.PlotError(str(err))
    return full


def _told(path, ext: str, fn):
    from app.interchange import faults

    try:
        return fn()
    except Exception as err:
        if faults.own(err):
            raise
        faults.log("a plot stopped", err)
        if not path:
            raise
        name = str(path) if os.path.splitext(str(path))[1] else str(path) + ext
        raise R.PlotError(faults.not_written(name, err)) from err


def requests_of(raw):
    if not isinstance(raw, dict):
        raise R.PlotError("A plot request must be an object.")
    base = {k: v for k, v in raw.items() if k not in ("sheets",)}
    items = raw.get("sheets")
    if items is None:
        return [R.clean(base)]
    if not isinstance(items, list) or not items:
        raise R.PlotError("Sheets are a list of page options.")
    if len(items) > R.MAX_SHEETS:
        raise R.PlotError("A file holds at most 256 sheets.")
    out = []
    for it in items:
        if isinstance(it, str):
            it = {"layout": it}
        if not isinstance(it, dict):
            raise R.PlotError("A sheet is a layout name or an object.")
        merged = {**base, **it}
        merged.pop("layouts", None)
        if "layout" not in merged:
            raise R.PlotError("Every sheet names a layout.")
        source = merged.pop("file", None) if isinstance(it, dict) and "file" in it else None
        req = R.clean(merged)
        if source:
            req["file"] = str(source)
        out.append(req)
    return out


def source_doc(doc, path):
    from app.doc.document import Document
    from app.doc.service import service

    full = os.path.realpath(os.path.expanduser(str(path)))
    for d in list(service.docs.values()):
        if d.path and os.path.realpath(d.path) == full:
            return d
    from app.core import reach

    reach.need(path, R.PlotError)
    if not os.path.isfile(full):
        raise R.PlotError('The drawing "%s" was not found.' % path)
    try:
        if os.path.splitext(full)[1].lower() == ".fcad":
            from app.doc import container

            drawing, _ = container.load(full)
        else:
            from app.interchange import files

            drawing, _, _ = files.read_any(full)
    except Exception as err:
        raise R.PlotError('The drawing "%s" could not be read: %s' % (os.path.basename(full), err))
    from app.doc import xref

    xref.resolve_all(drawing, full)
    return Document(drawing, os.path.splitext(os.path.basename(full))[0], full, "drawing", drawing.metric)


def by_source(doc, reqs):
    groups = []
    read = {}
    for r in reqs:
        src = doc
        if r.get("file"):
            src = r.get("source") or read.get(r["file"]) or source_doc(doc, r["file"])
            read[r["file"]] = src
        if groups and groups[-1][0] is src:
            groups[-1][1].append(r)
        else:
            groups.append((src, [r]))
    return groups


def output_of(reqs, raw):
    first = reqs[0]
    if first.get("output"):
        return first["output"]
    dev = devices.find(first.get("device")) if first.get("device") else None
    if dev is not None:
        return dev["output"]
    path = str(first.get("path", ""))
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    return ext if ext in devices.OUTPUTS else "pdf"


def make_sheets(doc, reqs, output):
    d = doc.drawing
    names = []
    for r in reqs:
        for n in r["layouts"]:
            names.append((r, n))
    if not names:
        raise R.PlotError("Name at least one layout.")
    if len(names) > R.MAX_SHEETS:
        raise R.PlotError("A file holds at most 256 sheets.")
    want_text = output == "pdf" and all(r.get("text_mode", "text") == "text" for r in reqs)
    cache = build.Cache(doc, any(r.get("include_off") for r in reqs), want_text)
    sheets = []
    dev = None
    for r, name in names:
        dev = R.device_for(r, output)
        spec = R.resolve_sheet(d, r, name, dev)
        table = R.style_table(d, spec, doc.path)
        spec["transparency"] = override_transparency(doc, spec["transparency"])
        sheets.append(build.SheetBuilder(doc, r, spec, table, cache, output).build())
        if table is None and str(spec["style_table"] or "").strip().casefold() not in plotstyle.NONE_NAMES:
            sheets[-1].notes.append('Plot style table "%s" was not found; %s is plotted in the colours and lineweights of its objects.' % (spec["style_table"], spec["name"]))
    return sheets, dev


def override_transparency(doc, current):
    try:
        from app.sysvars import registry as sv

        mode = int(sv.get_var(doc, "PLOTTRANSPARENCYOVERRIDE"))
    except Exception:
        return current
    return {0: False, 2: True}.get(mode, current)


def info_of(sheets):
    return [{"name": s.name, "width": s.width, "height": s.height, "empty": s.empty, "ops": len(s.ops), "layers": len(s.layers), "links": len(s.links)} for s in sheets]


def render_bytes(sheets, output, reqs, dev):
    r = reqs[0]
    mw = r.get("min_width", R.MIN_WIDTH_DEFAULT)
    if output == "pdf":
        title = r.get("title") or "FormCAD plot"
        return pdfwrite.render(sheets, title=title, compress=r.get("compress", True), layers=r.get("layers", True), min_width=mw, links=r.get("hyperlinks", True))
    if len(sheets) != 1:
        raise R.PlotError("A %s file holds one sheet; use PDF for several." % output.upper())
    if output == "svg":
        return svgwrite.render(sheets[0], min_width=mw)
    dpi = r.get("dpi") or (dev["resolution"] if dev else 300)
    arr, used = raster.render(sheets[0], dpi)
    return pngwrite.encode(arr, used)


def run(doc, raw, output=None):
    reqs = requests_of(raw)
    if raw.get("separate"):
        return _apart(doc, reqs, raw)
    asked = output or output_of(reqs, raw)
    out = "pdf" if asked == printers.OUTPUT else asked
    return _told("" if asked == printers.OUTPUT else reqs[0].get("path"), "." + out, lambda: _run(doc, reqs, asked, out))


def _apart(doc, reqs, raw):
    """One file for each sheet, named after the file asked for (or its drawing) and the layout. A sheet that fails is named and the others are still written."""
    path = str(raw.get("path") or "").strip()
    if not path:
        raise R.PlotError("Sheets in files of their own need a file name to start from.")
    stem, ext = os.path.splitext(path)
    out = ext.lower().lstrip(".") or "pdf"
    if out not in devices.OUTPUTS:
        raise R.PlotError("The output is pdf, png or svg.")
    folder, base = os.path.split(stem)
    made, notes, pages, size, taken, read = [], [], [], 0, set(), {}
    for r in reqs:
        lead = os.path.splitext(os.path.basename(str(r["file"])))[0] if r.get("file") else base
        if r.get("file"):
            r["source"] = read.setdefault(r["file"], None) or source_doc(doc, r["file"])
            read[r["file"]] = r["source"]
        for name in r["layouts"]:
            plain = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in "%s-%s" % (lead, name)).rstrip(" .")
            label, n = plain, 2
            while label.casefold() in taken:
                label, n = "%s (%d)" % (plain, n), n + 1
            taken.add(label.casefold())
            target = os.path.join(folder, "%s.%s" % (label, out))
            one = {**r, "layouts": [name], "path": target}
            try:
                res = _told(target, "." + out, lambda one=one: _run(doc, [one], out, out))
            except R.PlotError as err:
                notes.append("%s was left out: %s" % (name, err))
                continue
            made.append(res["path"])
            notes += res["notes"]
            pages += res["pages"]
            size += res["size"]
    if not made:
        raise R.PlotError("No sheet could be written. " + " ".join(notes[:3]))
    return {"output": out, "mime": MIMES[out], "pages": pages, "size": size, "device": "", "data": b"", "path": os.path.dirname(made[0]), "files": made, "notes": list(dict.fromkeys(notes))}


def _run(doc, reqs, asked, out):
    sheets, dev = [], None
    for src, group in by_source(doc, reqs):
        with src.lock:
            part, dev = make_sheets(src, group, out)
        sheets.extend(part)
    if len(sheets) > R.MAX_SHEETS:
        raise R.PlotError("A file holds at most 256 sheets.")
    data = render_bytes(sheets, out, reqs, dev)
    result = {"output": out, "mime": MIMES[out], "pages": info_of(sheets), "size": len(data), "device": dev["name"] if dev else "", "data": data, "notes": list(dict.fromkeys(n for s in sheets for n in s.notes))}
    if asked == printers.OUTPUT:
        target = (dev or {}).get("printer") or printers.find(reqs[0].get("device"))
        if not target:
            raise R.PlotError("That printer is no longer on this computer.")
        dpi = reqs[0].get("dpi") or (dev["resolution"] if dev else 300)
        pages = lambda: [pngwrite.encode(*raster.render(s, dpi)) for s in sheets]
        try:
            said = printers.send(target, data, pages, reqs[0].get("title") or doc.name, reqs[0].get("copies", 1))
        except printers.PrintError as err:
            raise R.PlotError(str(err))
        result.update(printed=target["name"][len(printers.PREFIX):], message=said)
        return result
    path = reqs[0].get("path")
    if path:
        result["path"] = _put(path, "." + out, data)
    return result


def preview(doc, raw, long_side=1600):
    reqs = requests_of(raw)
    reqs = [reqs[0]]
    try:
        long_side = max(400.0, min(5000.0, float(raw.get("long_side") or long_side)))
    except (TypeError, ValueError):
        raise R.PlotError("The long side of a preview is a number of pixels.")
    with doc.lock:
        sheets, dev = make_sheets(doc, reqs, "png")
    sh = sheets[0]
    inch = max(sh.width, sh.height) / 25.4
    dpi = max(50.0, min(300.0, long_side / inch))
    arr, used = raster.render(sh, dpi)
    data = pngwrite.encode(arr, used)
    return {"data": data, "mime": "image/png", "width": int(arr.shape[1]), "height": int(arr.shape[0]), "dpi": used, "paper": reqs[0].get("paper", {}).get("name") if isinstance(reqs[0].get("paper"), dict) else "", "sheet": {"name": sh.name, "width": sh.width, "height": sh.height, "printable": sh.printable}}


def export_svg(doc, raw):
    r = R.clean(raw)
    return _told(r.get("path"), ".svg", lambda: _svg(doc, r))


def _svg(doc, r):
    name = r["layouts"][0]
    d = doc.drawing
    out = "svg"
    with doc.lock:
        cache = build.Cache(doc, r.get("include_off", False), False)
        is_model = str(name).strip().casefold() == "model"
        ps = None if is_model else L.page_setup(d, name)
        if not is_model and L.find(d, name) is None:
            raise R.PlotError('Layout "%s" not found.' % name)
        unit = 1.0 if (d.metric or is_model and d.metric) else 25.4
        if not is_model:
            unit = L.unit_mm(d, ps)
        spec = {"name": "Model" if is_model else L.find(d, name)["name"], "model": is_model, "ps": ps, "width": 1.0, "height": 1.0, "paper": "", "landscape": True, "margins": [0.0] * 4, "printable": [0.0, 0.0, 1.0, 1.0], "unit": unit, "area": r.get("area", "extents" if is_model else "layout"), "window": r.get("window"), "fit": False, "scale": 1.0, "explicit_scale": True, "center": False, "offset": [0.0, 0.0], "lineweights": r.get("lineweights", True), "transparency": r.get("transparency", True), "display_styles": True, "style_table": ""}
        if not is_model and r.get("style_table") is None and ps and ps.get("display_styles"):
            spec["style_table"] = ps.get("style_table", "")
        if r.get("style_table") is not None:
            spec["style_table"] = r["style_table"]
        table = R.style_table(d, spec, doc.path)
        sb = build.SheetBuilder(doc, r, spec, table, cache, out)
        key = "model" if is_model else "layout:" + spec["name"]
        if is_model:
            cache.show_solids()
        src = cache.get(key)
        if is_model or spec["area"] != "layout":
            area = sb.area_model(src) if is_model else sb.area_from(src, spec)
            if spec["area"] != "window":
                pad = 0.02 * max(area[2] - area[0], area[3] - area[1], 1e-9)
                if area[2] - area[0] < 1e-12 and area[3] - area[1] < 1e-12:
                    area = [area[0] - 0.5, area[1] - 0.5, area[2] + 0.5, area[3] + 0.5]
                    pad = 0.0
                area = [area[0] - pad, area[1] - pad, area[2] + pad, area[3] + pad]
        else:
            unit = L.on_paper(d, ps)[0]
            area = L.sheet_rect(d, ps)
        w, h = (area[2] - area[0]) * unit, (area[3] - area[1]) * unit
        if w > 100000.0 or h > 100000.0 or not (math.isfinite(w) and math.isfinite(h)):
            raise R.PlotError("The export area is too large.")
        spec["width"], spec["height"], spec["printable"] = w, h, [0.0, 0.0, w, h]
        sb.sheet = Sheet(spec["name"], w, h, spec["printable"])
        M = (unit, -area[0] * unit, -area[1] * unit)
        sb.draw_items(key, M)
        if sb.sheet.empty and is_model:
            raise R.PlotError("The plot area is empty.")
        data = svgwrite.render(sb.sheet, min_width=r.get("min_width", 0.0 if False else max(max(w, h) / 1500.0 if not r.get("lineweights", True) else R.MIN_WIDTH_DEFAULT, 0.001)))
    result = {"output": out, "mime": MIMES[out], "size": len(data), "data": data, "pages": info_of([sb.sheet])}
    path = r.get("path")
    if path:
        result["path"] = _put(path, ".svg", data)
    return result
