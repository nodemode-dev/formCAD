import math
import os
import re
from collections import Counter

from app.cmd.commands.underlays import unit_mm
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.display import palette
from app.doc import geom
from app.doc import underlays as U
from app.doc.entities import Arc, Circle, Hatch, Line, LwPolyline, Spline, Text
from app.doc.tables import LINEWEIGHTS, new_layer, new_textstyle
from app.output import pdfvector as V
from app.output.sheet import clip_polyline

PT_MM = 25.4 / 72.0
LAYER_MODES = ("pdf", "kind", "current")
BAD = re.compile(r'[<>/\\":;?*|=\'`,\x00-\x1f]')
FACES = (("arial", "Arial"), ("helvetica", "Arial"), ("times", "Times New Roman"), ("courier", "Courier New"))


def scale_of(value) -> float:
    s = str(value).strip().replace(" ", "")
    m = re.fullmatch(r"([0-9.]+)[:/]([0-9.]+)", s)
    try:
        k = float(m.group(2)) / float(m.group(1)) if m else float(s)
    except (ValueError, ZeroDivisionError):
        k = 0.0
    if not (math.isfinite(k) and 0 < k <= 1e7):
        raise CommandError("The scale is a ratio such as 1:50, or how many times larger the drawing is than the page.")
    return k


def color_of(rgb):
    if rgb == (0, 0, 0) or rgb == (255, 255, 255):
        return 7
    hit = next((i for i in range(1, 256) if palette.TABLE[i] == tuple(rgb) and i != 7), None)
    return hit if hit is not None else "#%02X%02X%02X" % tuple(rgb)


def weight_of(width_pt):
    mm = width_pt * PT_MM * 100.0
    return 0 if mm <= 0 else min(LINEWEIGHTS, key=lambda v: abs(v - mm))


def layer_name(raw, fallback):
    name = BAD.sub("_", str(raw or "").strip())[:200].strip()
    return name or fallback


class Importer:
    def __init__(self, ctx, got, m, opts):
        self.ctx = ctx
        self.d = ctx.d
        self.got = got
        self.m = m
        self.k = math.sqrt(abs(m[0] * m[3] - m[1] * m[2]))
        self.turn = 1.0 if m[0] * m[3] - m[1] * m[2] > 0 else -1.0
        self.opts = opts
        self.window = opts.get("window")
        self.made = []
        self.count = Counter()
        self.dashes = {}
        self.styles = {}
        self.colors = {}
        self.weights = {}

    def at(self, p):
        return V.apply(self.m, p)

    def layer(self, rec, kind):
        mode = self.opts["layers"]
        if mode == "current":
            return self.d.current_layer()
        if mode == "pdf" and rec["layer"]:
            name = layer_name(rec["layer"], "PDF")
        else:
            name = "PDF_" + kind
        have = self.d.layer(name)
        if have is None:
            color = self.colors.get((rec["layer"] if mode == "pdf" else None, kind if mode == "kind" or not rec["layer"] else ""), 7)
            weight = self.weights.get((rec["layer"] if mode == "pdf" else None, kind if mode == "kind" or not rec["layer"] else ""), -3)
            self.d.table_set("layers", new_layer(name, color=color, lineweight=weight))
            have = self.d.layer(name)
        return have["name"]

    def survey(self):
        tone, wide = {}, {}
        mode = self.opts["layers"]
        for rec, kind, rgb, width in self.pieces():
            key = (rec["layer"] if mode == "pdf" else None, kind if mode == "kind" or not rec["layer"] else "")
            tone.setdefault(key, Counter())[color_of(rgb)] += 1
            if width is not None:
                wide.setdefault(key, Counter())[weight_of(width)] += 1
        self.colors = {k: c.most_common(1)[0][0] for k, c in tone.items()}
        self.weights = {k: c.most_common(1)[0][0] for k, c in wide.items()}

    def pieces(self):
        for rec in self.got["paths"]:
            if rec["stroke"] is not None:
                yield rec, "Geometry", rec["stroke"], rec["width"]
            if rec["fill"] is not None:
                yield rec, "Fills", rec["fill"], None
        for t in self.got["texts"]:
            yield t, "Text", t["rgb"], None

    def put(self, ent, rec, kind, rgb, width=None):
        ent.layer = self.layer(rec, kind)
        ent.color = 256
        ent.linetype = "ByLayer"
        ent.lineweight = -1
        lay = self.d.layer(ent.layer)
        if self.opts["colors"] and lay is not None and lay.get("color", 7) != color_of(rgb):
            ent.color = color_of(rgb)
        if width is not None and self.opts["lineweights"]:
            w = weight_of(width)
            if lay is None or lay.get("lineweight") != w:
                ent.lineweight = w
            if rec["dash"]:
                ent.linetype = self.dash(rec["dash"])
                ent.ltscale = 1.0
        if not ent.valid():
            self.count["left out"] += 1
            return
        self.made.append(self.d.add_entity(ent, self.ctx.doc.current_space))
        self.count[ent.kind] += 1

    def dash(self, arr):
        ls = float(self.d.header.get("LTSCALE", 1.0) or 1.0)
        els = [round(v * self.k / ls, 6) for v in arr]
        key = tuple(els)
        name = self.dashes.get(key)
        if name is None:
            for rec in self.d.tables["linetypes"].values():
                if [round(float(e.get("length", 0.0)), 6) for e in rec.get("elements", ())] == [v if i % 2 == 0 else -v for i, v in enumerate(els)]:
                    name = rec["name"]
                    break
            else:
                name = self.d.tables["linetypes"].first_free("PDF_")
                self.d.table_set("linetypes", {"name": name, "description": "From a PDF", "elements": [{"length": v if i % 2 == 0 else -v} for i, v in enumerate(els)], "pattern_length": sum(els)})
            self.dashes[key] = name
        return name

    def run(self):
        self.survey()
        if self.opts["vectors"] or self.opts["fills"]:
            for rec in self.got["paths"]:
                box = V.meet(rec["clip"], self.window)
                if rec["fill"] is not None and self.opts["fills"]:
                    self.fill(rec, box)
                if rec["stroke"] is not None and self.opts["vectors"]:
                    for s in rec["subs"]:
                        self.stroke(rec, s, box)
        if self.opts["text"]:
            for t in self.got["texts"]:
                if self.window is None or self.window[0] <= t["p"][0] <= self.window[2] and self.window[1] <= t["p"][1] <= self.window[3]:
                    self.text(t)

    def stroke(self, rec, s, box):
        if box is not None and not V.touches(s, box):
            return
        run = s["run"]
        c = whole_circle(run) if s["closed"] else None
        if c is not None:
            o = self.at(c[:2])
            self.put(Circle(center=o, radius=c[2] * self.k), rec, "Geometry", rec["stroke"], rec["width"])
            return
        chain, curve = [], []

        def flush():
            if chain:
                self.chain(rec, list(chain), s["closed"] and len(chain) == len(run))
                chain.clear()
            if curve:
                self.spline(rec, list(curve))
                curve.clear()

        for g in run:
            if len(g) == 5:
                if chain:
                    flush()
                curve.append(g)
                continue
            if curve:
                flush()
            if box is not None and not inside(g, box):
                if g[2] == 0.0:
                    for piece, _start in clip_polyline([g[0], g[1]], box):
                        a, b = tuple(piece[0]), tuple(piece[-1])
                        if chain and not V._near(chain[-1][1], a, 1e-3):
                            flush()
                        chain.append((a, b, 0.0))
                        if not V._near(b, g[1], 1e-3):
                            flush()
                    continue
            if chain and not V._near(chain[-1][1], g[0], 2e-3):
                flush()
            chain.append(g)
        flush()

    def chain(self, rec, segs, closed):
        if len(segs) == 1:
            a, b, bulge = segs[0]
            if bulge:
                got = geom.bulge_to_arc(self.at(a), self.at(b), bulge * self.turn)
                if got:
                    self.put(Arc(center=[got[0][0], got[0][1], 0.0], radius=got[1], start_angle=got[2], end_angle=got[3]), rec, "Geometry", rec["stroke"], rec["width"])
                    return
            self.put(Line(start=self.at(a), end=self.at(b)), rec, "Geometry", rec["stroke"], rec["width"])
            return
        one = one_arc(segs)
        if one is not None:
            c, a, b, ccw = one
            o, p, q = self.at(c[:2]), self.at(a), self.at(b)
            if (ccw > 0) != (self.turn > 0):
                p, q = q, p
            self.put(Arc(center=o, radius=c[2] * self.k, start_angle=math.atan2(p[1] - o[1], p[0] - o[0]) % math.tau, end_angle=math.atan2(q[1] - o[1], q[0] - o[0]) % math.tau), rec, "Geometry", rec["stroke"], rec["width"])
            return
        verts = [{"p": self.at(g[0]), "bulge": g[2] * self.turn} for g in segs]
        if not closed:
            verts.append({"p": self.at(segs[-1][1]), "bulge": 0.0})
        self.put(LwPolyline(vertices=[{"p": v["p"], "bulge": v["bulge"], "sw": 0.0, "ew": 0.0} for v in verts], closed=closed), rec, "Geometry", rec["stroke"], rec["width"])

    def spline(self, rec, segs):
        ctrl = [self.at(segs[0][0])]
        knots = [0.0] * 4
        for i, g in enumerate(segs):
            ctrl += [self.at(g[3]), self.at(g[4]), self.at(g[1])]
            knots += [float(i + 1)] * 3
        knots.append(float(len(segs)))
        self.put(Spline(degree=3, knots=knots, control_points=ctrl), rec, "Geometry", rec["stroke"], rec["width"])

    def fill(self, rec, box):
        loops = []
        for s in rec["subs"]:
            if box is not None and not V.touches(s, box):
                continue
            verts = []
            for g in s["run"]:
                if len(g) == 5:
                    verts += [{"p": self.at(V._bez(g[0], (g[3], g[4], g[1]), t / 8.0)), "bulge": 0.0} for t in range(8)]
                else:
                    verts.append({"p": self.at(g[0]), "bulge": g[2] * self.turn})
            last = s["run"][-1][1]
            if not V._near(last, s["run"][0][0], 1e-3):
                verts.append({"p": self.at(last), "bulge": 0.0})
            if len(verts) >= 2:
                loops.append({"vertices": verts})
        if loops:
            self.put(Hatch(pattern="SOLID", solid=True, loops=loops), rec, "Fills", rec["fill"])

    def style(self, font):
        hit = self.styles.get(font)
        if hit is not None:
            return hit
        from app.text import fonts

        base = re.split(r"[-,]", font)[0]
        plain = re.sub(r"(?:PS)?MT$|PS$", "", base) or "Arial"
        spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", plain)
        family = next((v for k, v in FACES if plain.casefold().startswith(k)), None)
        for name in (plain, spaced, family or "", "Arial"):
            if name and fonts.registry.find(name) is not None:
                family = name
                break
        style = layer_name("PDF " + (base or "text"), "PDF text")
        if self.d.table_get("textstyles", style) is None:
            self.d.table_set("textstyles", new_textstyle(style, font=family or spaced))
        fs = fonts.FontSet(fonts.resolve(self.d.table_get("textstyles", style)["font"]))
        self.styles[font] = (style, fs)
        return self.styles[font]

    def text(self, t):
        from app.text import single

        style, fs = self.style(t["font"])
        em = getattr(fs.primary, "em_over_cap", 1.0)
        height = t["size"] * (V.CAP_SHARE if em <= 1.0 else 1.0 / em) * self.k
        p = self.at(t["p"])
        q = self.at((t["p"][0] + t["dir"][0], t["p"][1] + t["dir"][1]))
        rot = math.atan2(q[1] - p[1], q[0] - p[0])
        shown = t["text"].replace("%%", "%")
        wide = single.layout(fs, shown, height, 1.0, 0.0, False, False, 0, 0, (0.0, 0.0), None, 0.0, False).width
        factor = t["width"] * self.k / wide if wide > 0 and t["width"] > 0 else 1.0
        if not 0.4 < factor < 2.5 or abs(factor - 1.0) < 0.02:
            factor = 1.0
        self.put(Text(position=p, height=height, text=shown, rotation=rot % math.tau, width_factor=round(factor, 4), style=style), t, "Text", t["rgb"])


def inside(g, box):
    return all(box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3] for p in g[:2])


def _circles(segs):
    out = []
    for a, b, bulge in segs:
        if not bulge:
            return None
        got = geom.bulge_to_arc([a[0], a[1], 0.0], [b[0], b[1], 0.0], bulge)
        if not got:
            return None
        out.append((got[0][0], got[0][1], got[1], bulge))
    c = out[0]
    if any(o[3] * c[3] < 0 or math.hypot(o[0] - c[0], o[1] - c[1]) > max(8e-3, 1.5e-3 * c[2]) or abs(o[2] - c[2]) > max(8e-3, 1.5e-3 * c[2]) for o in out):
        return None
    n = len(out)
    return sum(o[0] for o in out) / n, sum(o[1] for o in out) / n, sum(o[2] for o in out) / n


def whole_circle(run):
    return None if len(run) < 2 or any(len(g) != 3 for g in run) else _circles(run)


def one_arc(segs):
    c = _circles(segs)
    if c is None or sum(4.0 * abs(math.atan(g[2])) for g in segs) > math.tau - 1e-3:
        return None
    return c, segs[0][0], segs[-1][1], 1 if segs[0][2] > 0 else -1


def options(args):
    layers = str(args.get("layers", "pdf")).lower()
    if layers not in LAYER_MODES:
        raise CommandError("Layers are pdf (the PDF's own), kind (one for lines, fills and text) or current.")
    out = {"layers": layers}
    for key in ("vectors", "fills", "text", "colors", "lineweights"):
        out[key] = bool(args.get(key, True))
    return out


def bring_in(ctx, full, page, m, opts, window=None):
    try:
        got = V.read(full, page)
    except U.UnderlayError as err:
        raise CommandError(str(err))
    if window is not None:
        opts = {**opts, "window": window}
    if not got["paths"] and not got["texts"]:
        raise CommandError("This page holds %s and no lines or text to import." % ("%d picture(s)" % got["images"] if got["images"] else "nothing"))
    job = Importer(ctx, got, m, opts)
    job.run()
    notes = []
    if got["images"]:
        notes.append("%d picture(s) were left out; attach the page as an underlay to see them." % got["images"])
    if got["shadings"]:
        notes.append("%d colour blend(s) were left out." % got["shadings"])
    if got["skipped"]:
        notes.append("The page is too full: %d object(s) were left out." % got["skipped"])
    if job.count["left out"]:
        notes.append("%d object(s) of no size were left out." % job.count.pop("left out"))
    return {"count": len(job.made), "kinds": {k: n for k, n in job.count.items() if n}, "layers": got["layers"], "handles": job.made if len(job.made) <= 2000 else job.made[:2000], "notes": notes}


def frame(point, k, rotation):
    c, s = math.cos(rotation) * k, math.sin(rotation) * k
    return (c, s, -s, c, float(point[0]), float(point[1]))


def pdfimport_run(ctx, args):
    opts = options(args)
    if args.get("handle") is not None:
        e = ctx.d.get(int(args["handle"]))
        if e is None or e.kind != "underlay" or e.source != "pdf":
            raise CommandError("The object is not a PDF underlay.")
        full, page = U.resolve(e.path, U.folder_of(ctx.doc)), int(e.page)
        try:
            info = U.probe(full, page)
        except U.UnderlayError as err:
            raise CommandError(str(err))
        m = V.to_world(e, info)
        window = None
        area = args.get("window") or (geom.bounds_of_points([[p[0], p[1], 0.0] for p in e.clip_ring()]) if e.clip_ring() else None)
        if area is not None:
            a, b = e.to_local(area[:2]), e.to_local(area[2:4])
            window = (min(a[0], b[0]) * info["w"], min(a[1], b[1]) * info["h"], max(a[0], b[0]) * info["w"], max(a[1], b[1]) * info["h"])
        out = bring_in(ctx, full, page, m, opts, window)
        if args.get("detach"):
            ctx.d.erase_entity(e.handle)
        return out
    path = str(args.get("path", "")).strip().strip('"')
    if not path:
        raise CommandError("Give the path of a PDF file, or the handle of a PDF underlay.")
    full = U.resolve(path, U.folder_of(ctx.doc))
    page = int(args.get("page", 1) or 1)
    try:
        info = U.probe(full, page)
    except U.UnderlayError as err:
        raise CommandError(str(err))
    if info["kind"] != "pdf":
        raise CommandError("%s is not a PDF file." % os.path.basename(full))
    k = scale_of(args.get("scale", 1.0)) * PT_MM / unit_mm(ctx.d)
    w = args.get("window")
    window = tuple(float(v) / PT_MM for v in w) if w else None
    return bring_in(ctx, full, page, frame(geom.as_pt(args.get("point", [0.0, 0.0])), k, math.radians(float(args.get("rotation", 0.0)))), opts, window)


def said(res):
    names = {"line": "lines", "lwpolyline": "polylines", "circle": "circles", "arc": "arcs", "spline": "splines", "hatch": "fills", "text": "texts"}
    return ["Imported %d object(s): %s." % (res["count"], ", ".join("%d %s" % (n, names.get(k, k)) for k, n in res["kinds"].items()))] + res["notes"]


@command("pdfimport", group="insert", label="Import PDF", description="Turn the lines, curves, fills and text of a PDF page into drawing objects at a stated scale. Args: path, page, scale (1:50), point, rotation, window (page millimetres), or handle of a PDF underlay with window and detach; layers (pdf, kind, current), vectors, fills, text, colors, lineweights.", menu="Insert > Import PDF...")
def pdfimport(ctx):
    k = yield ctx.keyword("Import from", ["File", "Underlay"], "File")
    if k.kind not in ("keyword", "enter", "text"):
        return
    args = {}
    if k.kind != "enter" and str(k.value).lower().startswith("u"):
        s = yield ctx.select("Select a PDF underlay", pick_one=True)
        if s.kind != "selection" or not s.value:
            return
        args["handle"] = s.value[0]
        w = yield ctx.point("First corner of the area to import or <everything shown>")
        if w.kind == "point":
            q = yield ctx.point("Opposite corner", base=w.value, rect=True)
            if q.kind != "point":
                return
            args["window"] = [w.value[0], w.value[1], q.value[0], q.value[1]]
        elif w.kind != "enter":
            return
    else:
        p = yield ctx.text("Enter path of the PDF file to import")
        if p.kind != "text" or not p.value.strip():
            return
        args["path"] = p.value
        n = yield ctx.number("Enter page number", default=1, integer=True, positive=True)
        if n.kind not in ("number", "enter"):
            return
        args["page"] = int(n.value) if n.kind == "number" else 1
        s = yield ctx.word("Enter the scale of the page, such as 1:50", [], "1:1")
        if s.kind not in ("text", "enter"):
            return
        args["scale"] = s.value if s.kind == "text" else 1.0
        at = yield ctx.point("Specify insertion point", default=[0.0, 0.0, 0.0])
        if at.kind not in ("point", "enter"):
            return
        args["point"] = at.value if at.kind == "point" else [0.0, 0.0, 0.0]
    try:
        for line in said(pdfimport_run(ctx, args)):
            ctx.say(line)
    except CommandError as err:
        ctx.say(str(err))


@executes("pdfimport")
def pdfimport_exec(ctx, args):
    res = pdfimport_run(ctx, args)
    for line in said(res):
        ctx.say(line)
    return res
