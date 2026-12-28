import io
import os

from app.review import money as MN
from app.review import pages as P
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffgroups as G
from app.review.appearance import K, placer
from app.review.report import _esc, _w

FILL, HATCH, GAP = 0.28, 0.9, 3.0
A4 = (595.28, 841.89)


def _rgb(ink: str) -> str:
    return " ".join("%.3f" % (int(ink[i:i + 2], 16) / 255.0) for i in (1, 3, 5))


def _n(*v) -> str:
    return " ".join("%.3f" % x for x in v)


def width(s: str, size: float) -> float:
    return _w(s, size) if _plain(s) else sum(_glyph(c).adv for c in s) * size * 0.72


def _plain(s: str) -> bool:
    try:
        s.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


_fonts: list = []


def _glyph(ch: str):
    from app.text import fonts, stroke

    if not _fonts:
        _fonts.append(fonts.FontSet(stroke.default()))
    return _fonts[0].glyph(ch)


def say(s: str, x: float, y: float, size: float, turn: int = 0, ink: str = "0 0 0") -> str:
    """Text as a reader can search it, or drawn as shapes where the letters are outside the Latin fonts."""
    s = str(s)
    c, d = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[turn]
    if _plain(s):
        body = s.encode("cp1252").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").replace("\r", " ").replace("\n", " ")
        return "BT /TkF %s Tf %s rg %s Tm (%s) Tj ET" % (_n(size), ink, _n(c, d, -d, c, x, y), body)
    out, at, k = ["q %s RG %s rg %s w 1 J 1 j %s cm" % (ink, ink, _n(size * 0.08), _n(c, d, -d, c, x, y))], 0.0, size * 0.72
    for ch in s:
        g = _glyph(ch)
        rings = [q for q in g.contours or [] if len(q) > 2]
        if rings:
            out.append(" ".join(_path([(at + q[0] * k, q[1] * k) for q in c0]) for c0 in rings) + " f")
        for pts in g.strokes or []:
            if len(pts) > 1:
                out.append(" ".join("%s %s" % (_n(at + p[0] * k, p[1] * k), "l" if i else "m") for i, p in enumerate(pts)) + " S")
        at += g.adv * k
    return " ".join([*out, "Q"])


def _path(pts: list, closed: bool = True) -> str:
    return " ".join("%s %s" % (_n(*p), "l" if i else "m") for i, p in enumerate(pts)) + (" h" if closed else "")


def _dot(p: tuple, r: float) -> str:
    k, (x, y) = 0.5523 * r, p
    return "%s m %s c %s c %s c %s c f" % (_n(x + r, y), _n(x + r, y + k, x + k, y + r, x, y + r), _n(x - k, y + r, x - r, y + k, x - r, y), _n(x - r, y - k, x - k, y - r, x, y - r), _n(x + k, y - r, x + r, y - k, x + r, y))


def _hatch(rings: list, cross: bool) -> str:
    xs, ys = [p[0] for p in rings[0]], [p[1] for p in rings[0]]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    h, step, out = y1 - y0, GAP * K, []
    for lean in (1, -1) if cross else (1,):
        x = x0 - h
        while x < x1 + h and len(out) < 4000:
            out.append("%s m %s l" % ((_n(x, y0), _n(x + h, y1)) if lean > 0 else (_n(x + h, y0), _n(x, y1))))
            x += step * 1.41421
    return " ".join(out) + " S"


def words(r: dict) -> str:
    return "%s %s" % (r["name"], amount(r["quantity"], r["unit"]))


def amount(v, unit: str) -> str:
    if v is None:
        return "no scale"
    u = {"m2": "m²", "m3": "m³", "ft2": "ft²", "ft3": "ft³", "yd2": "yd²", "yd3": "yd³", "each": ""}.get(unit, unit)
    return ("%.0f" % v if unit == "each" and v == int(v) else "{:,.2f}".format(v)) + (" " + u if u else "")


def item_ops(R: dict, r: dict, at, turn: int) -> list:
    ink = _rgb(G.ink(R, r))
    pts = [at(p) for p in r["pts"]]
    out = ["q %s RG %s rg 1.6 w 1 J 1 j" % (ink, ink)]
    spot = pts[0]
    if r["kind"] == "count":
        out += ["/TkB gs", *[_dot(p, 1.8 * K) for p in pts]]
    elif r["kind"] == "length":
        out.append(_path(pts, False) + " S")
        spot = ((pts[0][0] + pts[1][0]) / 2.0, (pts[0][1] + pts[1][1]) / 2.0)
    else:
        rings = [pts, *[[at(p) for p in h] for h in r["holes"] or []]]
        shape = " ".join(_path(x) for x in rings)
        look = r.get("pattern") or "solid"
        if look == "solid":
            out.append("q /TkA gs %s f* Q" % shape)
        elif look in ("lines", "cross"):
            out.append("q %s W* n 0.7 w %s Q" % (shape, _hatch(rings, look == "cross")))
        out.append(shape + " S")
        spot = _middle(r["pts"], at) or spot
    s = words(r)
    w = width(s, 7.0)
    c, d = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[turn]
    off = 7.0 if r["kind"] == "count" else 3.0
    x, y = spot[0] + off * c, spot[1] + off * d
    out += ["q /TkB gs 1 1 1 rg %s cm %s re f Q" % (_n(c, d, -d, c, x, y), _n(-1.5, -2.0, w + 3.0, 9.5)), say(s, x, y, 7.0, turn, ink), "Q"]
    return out


def _middle(ring: list, at):
    a = cx = cy = 0.0
    for i, p in enumerate(ring):
        q = ring[(i + 1) % len(ring)]
        k = p[0] * q[1] - q[0] * p[1]
        a, cx, cy = a + k, cx + (p[0] + q[0]) * k, cy + (p[1] + q[1]) * k
    if abs(a) < 1e-9:
        return None
    c = (cx / a / 3.0, cy / a / 3.0)
    inside = False
    for i, p in enumerate(ring):
        q = ring[i - 1]
        if (p[1] > c[1]) != (q[1] > c[1]) and c[0] < (q[0] - p[0]) * (c[1] - p[1]) / (q[1] - p[1]) + p[0]:
            inside = not inside
    return at(c) if inside else None


def legend_rows(R: dict, rows: list) -> list:
    out: dict = {}
    for r in rows:
        g = out.setdefault((r["name"], r["unit"]), {"name": r["name"], "unit": r["unit"], "quantity": 0.0, "ink": G.ink(R, r), "bare": False})
        g["quantity"] += r["quantity"] or 0.0
        g["bare"] |= r["quantity"] is None
    return list(out.values())


def _corner(path: str, page: int, w: float, h: float, bw: float, bh: float) -> tuple:
    dark = P.gray(P.render(path, page, 40.0)) < 0.7
    k = 40.0 / 25.4
    best = None
    for x, y in ((6.0, 6.0), (w - bw - 6.0, 6.0), (6.0, h - bh - 6.0), (w - bw - 6.0, h - bh - 6.0)):
        cut = dark[max(0, int(y * k)):int((y + bh) * k) + 1, max(0, int(x * k)):int((x + bw) * k) + 1]
        n = int(cut.sum())
        if best is None or n < best[0]:
            best = (n, max(0.0, x), max(0.0, y))
    return best[1], best[2]


def legend_ops(R: dict, rows: list, at, turn: int, path: str, page: int, size: tuple) -> list:
    keys = legend_rows(R, rows)[:40]
    said = [amount(None if g["bare"] else g["quantity"], g["unit"]) for g in keys]
    bw = max(width(g["name"], 8.0) + width(s, 8.0) for g, s in zip(keys, said)) / K + 14.0
    bh = 4.2 * len(keys) + 3.0
    x, y = _corner(path, page, *size, bw, bh)
    box = [at(p) for p in ((x, y), (x + bw, y), (x + bw, y + bh), (x, y + bh))]
    out = ["q 1 1 1 rg 0.4 0.4 0.4 RG 0.6 w %s B Q" % _path(box)]
    for i, (g, s) in enumerate(zip(keys, said)):
        yy = y + 1.5 + 4.2 * i
        out.append("q %s rg %s f Q" % (_rgb(g["ink"]), _path([at(p) for p in ((x + 1.5, yy + 0.4), (x + 4.5, yy + 0.4), (x + 4.5, yy + 3.4), (x + 1.5, yy + 3.4))])))
        out.append(say(g["name"], *at((x + 6.0, yy + 3.1)), 8.0, turn))
        out.append(say(s, *at((x + bw - 1.5 - width(s, 8.0) / K, yy + 3.1)), 8.0, turn))
    return out


def _overlay(writer, page, ops: list) -> None:
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, StreamObject

    def stream(text: str):
        s = StreamObject()
        s.set_data(text.encode("latin-1"))
        return writer._add_object(s.flate_encode())

    res = page.get("/Resources")
    res = DictionaryObject(res.get_object() if res is not None else {})
    for key, name, made in (("/Font", "/TkF", {"/Type": NameObject("/Font"), "/Subtype": NameObject("/Type1"), "/BaseFont": NameObject("/Helvetica"), "/Encoding": NameObject("/WinAnsiEncoding")}),
                            ("/ExtGState", "/TkA", {"/Type": NameObject("/ExtGState"), "/ca": FloatObject(FILL)}), ("/ExtGState", "/TkB", {"/Type": NameObject("/ExtGState"), "/ca": FloatObject(HATCH)})):
        sub = DictionaryObject(res[key].get_object() if key in res else {})
        sub[NameObject(name)] = writer._add_object(DictionaryObject({NameObject(k): v for k, v in made.items()}))
        res[NameObject(key)] = sub
    page[NameObject("/Resources")] = res
    had = page.raw_get("/Contents") if "/Contents" in page else None
    inner = had.get_object() if had is not None else None
    old = list(inner) if isinstance(inner, ArrayObject) else [had] if had is not None else []
    page[NameObject("/Contents")] = ArrayObject([stream("q\n"), *old, stream("\nQ\n" + "\n".join(ops))])


class Table:
    """Summary pages after the coloured sheets."""

    def __init__(self, writer, title: str):
        self.writer, self.title = writer, title
        self.ops, self.y = [], 0.0
        self.turn_page()

    def turn_page(self) -> None:
        self.flush()
        self.ops, self.y = [], A4[1] - 48.0
        self.line([(self.title, 0)], 9.0, "0.45 0.45 0.45")
        self.y -= 6.0

    def flush(self) -> None:
        if self.ops:
            _overlay(self.writer, self.writer.add_blank_page(*A4), self.ops)

    def line(self, cells: list, size: float = 9.0, ink: str = "0 0 0", rule: bool = False) -> None:
        """Cells are (text, column): a column below zero ends there, counted from the right edge."""
        if self.y < 48.0:
            self.turn_page()
        for s, x in cells:
            s = str(s)
            left = 42.0 + x if x >= 0 else A4[0] - 42.0 + x - width(s, size)
            self.ops.append(say(s, left, self.y, size, 0, ink))
        if rule:
            self.ops.append("q 0.7 0.7 0.7 RG 0.5 w %s m %s l S Q" % (_n(42.0, self.y - 3.0), _n(A4[0] - 42.0, self.y - 3.0)))
        self.y -= size * 1.5 + (2.0 if rule else 0.0)


def short(s: str, size: float, room: float) -> str:
    while s and width(s, size) > room:
        s = s[:-2].rstrip() + "…" if not s.endswith("…") else s[:-2].rstrip() + "…"
        if len(s) < 3:
            break
    return s


def summary_pages(R: dict, writer, title: str) -> int:
    before = len(writer.pages)
    tab = Table(writer, title)
    cur = R.get("currency", "USD")
    money = MN.written(cur)
    first = G.summary(R, "trade")
    tab.line([("Quantities and cost", 0)], 15.0)
    tab.y -= 4.0
    shown = [first] + [s for s in (G.summary(R, "storey"), G.summary(R, "zone")) if [g["name"] for g in s["groups"]] not in ([], [G.NONE])]
    for s in shown:
        tab.line([("By %s" % s["by"], 0), ("Quantity", -180), ("Total (%s)" % cur, 0 - 0.001)], 10.0, rule=True)
        for g in s["groups"]:
            tab.line([(g["name"], 0), (money(g["total"]), -0.001)], 9.5)
            for n in g["lines"]:
                tab.line([(short(n["name"], 8.5, 280.0), 14), (amount(n["quantity"], n["unit"]) + (" *" if n["uncounted"] else ""), -180), (money(n["total"]), -0.001)], 8.5, "0.25 0.25 0.25")
        tab.line([("Total", 0), (money(s["total"]), -0.001)], 10.0)
        tab.y -= 8.0
    if first["uncounted"]:
        tab.line([("* %d measurements are not counted because their sheet has no scale or a size is missing." % first["uncounted"], 0)], 8.5, "0.7 0.1 0.1")
    tab.flush()
    return len(writer.pages) - before


def write(R: dict, path: str) -> dict:
    from pypdf import PdfReader, PdfWriter

    t = T.table(R)
    by: dict = {}
    for r in t["items"]:
        if r["set"] and not r["superseded"]:
            by.setdefault((r["set"], r["page"]), []).append(r)
    writer = PdfWriter()
    sources: dict = {}
    n = 0
    for sid in R["order"]:
        for pg in (R["sets"].get(sid) or {}).get("pages", []):
            rows = by.get((sid, pg["n"]))
            if not rows:
                continue
            src = S.file_of(R, sid)
            if sid not in sources:
                if R["sets"][sid]["kind"] == "pdf":
                    sources[sid] = PdfReader(src)
                else:
                    from app.output import pdfwrite

                    sources[sid] = PdfReader(io.BytesIO(pdfwrite.render([P.sheet_of(src)], title=R["sets"][sid]["name"])))
            page = writer.add_page(sources[sid].pages[pg["n"] - 1])
            at, turn = placer(page)
            ops = [x for r in rows for x in item_ops(R, r, at, turn)] + legend_ops(R, rows, at, turn, src, pg["n"], (pg["w"], pg["h"]))
            _overlay(writer, page, ops)
            n += 1
    extra = summary_pages(R, writer, "Takeoff")
    writer.add_metadata({"/Title": "Takeoff", "/Producer": "FormCAD"})
    tmp = path + ".part"
    with open(tmp, "wb") as fh:
        writer.write(fh)
    os.replace(tmp, path)
    return {"path": path, "items": len(t["items"]) - t["superseded"], "total": t["total"], "sheets": n, "pages": n + extra}
