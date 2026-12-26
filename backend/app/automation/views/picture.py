"""A picture of anything in a document, made without a window: the drawing, a layout, a part, a building, a storey plan, a sheet or a page of a PDF."""

import base64

import numpy as np

from app.automation import ops
from app.automation.ops import OpError
from app.automation.views import local, render3d

OF = ("auto", "drawing", "layout", "model", "building", "plan", "sheet", "page")


def _png_size(data: bytes) -> tuple:
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def _pixels(png: bytes):
    """The pixels of a picture this program wrote."""
    import zlib

    w, h = _png_size(png)
    chans, at, raw = {0: 1, 2: 3, 6: 4}[png[25]], 8, b""
    while at < len(png):
        n = int.from_bytes(png[at : at + 4], "big")
        if png[at + 4 : at + 8] == b"IDAT":
            raw += png[at + 8 : at + 8 + n]
        at += n + 12
    rows = np.frombuffer(zlib.decompress(raw), np.uint8).reshape(h, 1 + w * chans)
    return None if rows[:, 0].any() else rows[:, 1:].reshape(h, w, chans)


def _smaller(pix: np.ndarray, size: int) -> np.ndarray:
    h, w, _chans = pix.shape
    k = size / max(w, h)
    if k >= 1:
        return pix
    nw, nh = max(1, round(w * k)), max(1, round(h * k))
    ys, xs = (np.arange(nh) * h) // nh, (np.arange(nw) * w) // nw
    small = np.add.reduceat(np.add.reduceat(pix.astype(np.float64), ys, axis=0), xs, axis=1)
    count = np.diff(np.append(ys, h))[:, None, None] * np.diff(np.append(xs, w))[None, :, None]
    return np.clip(small / count + 0.5, 0, 255).astype(np.uint8)


def _layout(doc, name: str, size: int, box=None) -> bytes:
    """A layout as a picture; box (x0, y0, x1, y1 in millimetres of paper) cuts a part out."""
    from app.output import plot, pngwrite
    from app.output import request as R

    try:
        first = plot.run(doc, {"layout": name, "dpi": 50.0}, "png")
        w, h = _png_size(first["data"])
        page = first["pages"][0]
        wide = box[2] - box[0] if box else page["width"]
        tall = box[3] - box[1] if box else page["height"]
        dpi = max(50.0, min(600.0, 25.4 * size / max(wide, tall, 1.0)))
        png = first["data"] if dpi == 50.0 else plot.run(doc, {"layout": name, "dpi": dpi}, "png")["data"]
    except R.PlotError as err:
        raise OpError(str(err))
    pix = _pixels(png)
    if pix is None:
        return png
    if box:
        h, w = pix.shape[:2]
        k = w / page["width"]
        pix = pix[max(0, round(h - box[3] * k)) : max(1, round(h - box[1] * k)), max(0, round(box[0] * k)) : max(1, round(box[2] * k))]
    return pngwrite.encode(np.ascontiguousarray(_smaller(pix, size)))


def _header(doc) -> dict:
    from app.building import model as M

    return M.header(doc.drawing)


def building_bodies(doc, storey: str = "", handles=None) -> list:
    from app.building import service

    h = _header(doc)
    if not h.get("elements"):
        return []
    known = {s["id"]: s["id"] for s in h["storeys"]} | {s["name"].casefold(): s["id"] for s in h["storeys"]}
    if storey and storey not in known and storey.casefold() not in known:
        raise OpError("There is no storey %s. The storeys are %s." % (storey, ", ".join("%s (%s)" % (s["id"], s["name"]) for s in h["storeys"])))
    _key, a = service.arrays(doc.id, h, "material", (known.get(storey) or known.get(storey.casefold()) or "") if storey else "")
    if not len(a["tris"]):
        return []
    counts = np.diff(np.append(a["tstart"], len(a["tris"])))
    part = np.repeat(np.arange(len(counts)), counts)
    colours = np.asarray(a["colours"], np.float64)
    top = colours[:, :3].max() if len(colours) else 1.0
    rgb = colours[:, :3] * (255.0 if top <= 1.0 else 1.0)
    return [{"pos": np.asarray(a["verts"], np.float64), "idx": np.asarray(a["tris"], np.int64), "rgb": None, "tint": rgb[part], "part": part, "edges": np.zeros((0, 4), np.int64), "epos": np.zeros((0, 3))}]


def _sheet_doc(doc, sheet: str):
    from app.building import sheets as BS

    h, S = _header(doc), BS.header(doc.drawing)
    if not S["sheets"]:
        raise OpError("The drawing set has no sheets yet; sheets_edit {what: 'make_set'} makes them.")
    want = next((s for s in S["sheets"] if sheet in ("", s["id"], s["number"]) or s["name"].casefold() == sheet.casefold()), None)
    if want is None:
        raise OpError("There is no sheet %s. The sheets are %s." % (sheet, ", ".join("%s %s" % (s["number"], s["name"]) for s in S["sheets"])))
    return BS.compose(h, S, [want["id"]]), BS._layout_name(want), "%s %s" % (want["number"], want["name"]), None


def _plan_doc(doc, storey: str):
    from app.building import sheets as BS

    h, S = _header(doc), BS.blank()
    ids = {s["name"].casefold(): s["id"] for s in h["storeys"]} | {s["id"].casefold(): s["id"] for s in h["storeys"]}
    if not ids:
        raise OpError("The building has no storeys yet.")
    sid = ids.get(storey.casefold()) if storey else h["storeys"][0]["id"]
    if not sid:
        raise OpError("There is no storey %s. The storeys are %s." % (storey, ", ".join(s["id"] for s in h["storeys"])))
    view = BS.add_view(h, S, {"type": "plan", "storey": sid, "scale": 100})
    for scale in (50, 100, 200, 500, 1000):
        view = BS.edit_view(h, S, view["id"], {"scale": scale})
        w, hgt = _plan_size(BS, h, S, view)
        if w <= 500 and hgt <= 340:
            break
    sheet = BS.add_sheet(S, {"name": "Plan", "number": "P1", "paper": "A2"})
    BS.place(S, sheet["id"], view["id"])
    r = BS.placed(h, S, sheet)[0]
    box = [r["at"][0] - 4.0, r["at"][1] - 4.0, r["at"][0] + r["w"] + 4.0, r["at"][1] + r["h"] + BS.TITLE_BAND + 4.0]
    return BS.compose(h, S, [sheet["id"]]), BS._layout_name(sheet), sid, box


def _plan_size(BS, h, S, view) -> tuple:
    _prims, box = BS._body(h, view)[:2]
    s = float(view["scale"])
    return ((box[2] - box[0]) / s, (box[3] - box[1]) / s) if box else (0.0, 0.0)


def choose(doc) -> str:
    from app.solid import scene

    if doc.kind == "bim" and _header(doc).get("elements"):
        return "building"
    if any(e.kind in scene.BODY_KINDS for e in doc.drawing.entities("model")):
        return "model"
    return "drawing" if str(doc.current_space).lower() == "model" else "layout"


def draw(doc, a: dict) -> tuple:
    what, size = a.get("of") or "auto", max(200, min(int(a.get("size", 1000)), 3000))
    if what == "auto":
        what = choose(doc)
    info = {"of": what}
    three = {"view": a.get("view") or "iso", "direction": a.get("direction"), "style": a.get("style") or "shaded_edges", "section": a.get("section")}
    if what == "drawing":
        png = ops.render_png(doc, a.get("window"), size)
        info["window"] = a.get("window") or doc.drawing.extents(doc.current_space)
    elif what == "layout":
        from app.doc import layouts

        names = layouts.names(doc.drawing)
        want = str(a.get("name") or (doc.current_space if str(doc.current_space).lower() != "model" else (names or [""])[0]))
        hit = next((n for n in names if n.casefold() == want.casefold()), None)
        if hit is None:
            raise OpError("There is no layout %s. The layouts are %s." % (want or "yet", ", ".join(names) or "none"))
        png = _layout(doc, hit, size)
        info["name"] = hit
    elif what == "model":
        png = render3d.render(doc, three["view"], three["direction"], size, three["style"], a.get("handles"), three["section"], 1.0)
        info["view"] = three["direction"] or three["view"]
    elif what == "building":
        bodies = building_bodies(doc, str(a.get("name") or ""))
        if not bodies:
            raise OpError("The building has no elements to show yet.")
        png = render3d.picture_of(bodies, three["view"], three["direction"], size, three["style"], three["section"])
        info["view"] = three["direction"] or three["view"]
    elif what in ("sheet", "plan"):
        from app.building.sheets import SheetError

        try:
            made, layout, said, box = (_sheet_doc if what == "sheet" else _plan_doc)(doc, str(a.get("name") or ""))
        except SheetError as err:
            raise OpError(str(err))
        png = _layout(made, layout, size, box)
        info["name"] = said
    elif what == "page":
        sid, _, page = str(a.get("name") or "").partition("/")
        if not sid:
            raise OpError("Give name as the plan set's id and the page, such as 'P1/3'; review_edit {what: 'list'} names the sets.")
        res = local.call("GET", "/api/docs/%s/review/sets/%s/pages/%d.png" % (doc.id, sid, int(page or 1)))
        if res.status_code >= 400:
            raise OpError(local.detail(res))
        png = res.content
        info["name"] = "%s/%d" % (sid, int(page or 1))
    else:
        raise OpError("of is one of %s." % ", ".join(OF))
    w, h = _png_size(png)
    info.update(width=w, height=h, bytes=len(png), mime="image/png", rev=doc.rev)
    return png, info


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        png, info = draw(ops.document(str(a.get("document") or "")), a)
        return _result(info, False, [{"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"}])

    vec = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
    desc = (
        "See the document: a PNG in the answer, made without a window. of: drawing (2D model space), layout (a paper sheet), model (3D bodies), "
        "building (the BIM model in 3D), plan (one storey's floor plan), sheet (of the building's drawing set), page (a PDF page under review) or auto. "
        "Look after every important change."
    )
    schema = _obj({
        "of": {"type": "string", "enum": list(OF), "description": "What to show; auto when left out."},
        "name": {"type": "string", "description": "Which layout, storey, sheet or PDF page ('P1/3')."},
        "view": {"type": "string", "enum": list(render3d.VIEWS), "description": "The side to look from in 3D."},
        "direction": dict(vec, description="Instead of view: [x, y, z] from the model to the eye."),
        "section": {"type": "object", "properties": {"origin": dict(vec, description="A point on it, in document units."), "normal": dict(vec, description="The side that is cut away.")}, "additionalProperties": False, "description": "Cuts a 3D picture open."},
        "style": {"type": "string", "enum": list(render3d.STYLES), "description": "How 3D is drawn."},
        "window": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4, "description": "[x1, y1, x2, y2] of a 2D drawing, in document units."},
        "handles": {"type": "array", "items": {"type": "integer"}, "description": "Only these 3D bodies."},
        "size": {"type": "integer", "minimum": 200, "maximum": 3000, "description": "The longer side in pixels; 1000."},
        "document": DOC,
    })
    return [("formcad_picture", desc, schema, _ann("Take a picture of the document", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), handler)]
