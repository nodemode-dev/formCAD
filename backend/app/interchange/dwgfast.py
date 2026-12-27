"""The simple objects of a DWG file (lines, circles, arcs, points, light polylines, ellipses, filled shapes, texts, block references
without attributes) go straight from their bits into the drawing. An object that carries anything else, such as extended data, a
group, a tilted plane or a picture of itself, is left to the full reader, and so is every object that does not end where it should."""

import math
import struct

from app.doc import entities as E
from app.interchange import dxfcommon as C
from app.interchange.dwgread import modular_char, text_codec

LWEIGHTS = (0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211)
M64 = (1 << 64) - 1
UNPACK = struct.Struct("<d").unpack
PACK = struct.Struct("<d").pack
KINDS = {1: E.Text, 7: E.Insert, 17: E.Arc, 18: E.Circle, 19: E.Line, 27: E.Point, 31: E.Solid, 32: E.Solid, 35: E.Ellipse, 40: E.Ray, 41: E.XLine, 44: E.MText, 77: E.LwPolyline}
MAX_VERTICES = 100000
MODEL = -1


class Slow(Exception):
    """The object is not one of the simple ones."""


def _template(cls) -> tuple:
    base, made = {}, []
    for name, default, make in E.field_specs(cls):
        base[name] = default if make is None else None
        if make is not None:
            made.append((name, make))
    return base, tuple(made)


TEMPLATES = {n: (cls, *_template(cls)) for n, cls in KINDS.items()}


class Cursor:
    __slots__ = ("v", "n", "p", "s", "sp", "se")

    def __init__(self, v: int, n: int):
        self.v, self.n, self.p = v, n, 0
        self.s = self.sp = self.se = 0

    def bits(self, k: int) -> int:
        p = self.p = self.p + k
        return (self.v >> (self.n - p)) & ((1 << k) - 1)

    def rd(self) -> float:
        p = self.p = self.p + 64
        return UNPACK(((self.v >> (self.n - p)) & M64).to_bytes(8, "big"))[0]

    def bd(self) -> float:
        p = self.p = self.p + 2
        c = (self.v >> (self.n - p)) & 3
        if c == 0:
            p = self.p = p + 64
            return UNPACK(((self.v >> (self.n - p)) & M64).to_bytes(8, "big"))[0]
        if c == 1:
            return 1.0
        if c == 2:
            return 0.0
        raise Slow

    def dd(self, default: float) -> float:
        c = self.bits(2)
        if c == 0:
            return default
        if c == 3:
            return self.rd()
        raw = PACK(default)
        if c == 1:
            return UNPACK(self.bits(32).to_bytes(4, "big") + raw[4:])[0]
        b = self.bits(48).to_bytes(6, "big")
        return UNPACK(b[2:] + b[:2] + raw[6:])[0]

    def bs(self) -> int:
        c = self.bits(2)
        if c == 0:
            v = self.bits(16)
            v = (v >> 8) | (v & 0xFF) << 8
            return v - 0x10000 if v & 0x8000 else v
        return self.bits(8) if c == 1 else 0 if c == 2 else 256

    def bl(self) -> int:
        c = self.bits(2)
        if c == 0:
            return int.from_bytes(self.bits(32).to_bytes(4, "big"), "little", signed=True)
        if c == 1:
            return self.bits(8)
        if c == 2:
            return 0
        raise Slow

    def p3(self) -> list:
        return [self.bd(), self.bd(), self.bd()]

    def thickness(self) -> float:
        return 0.0 if self.bits(1) else self.bd()

    def up(self) -> None:
        if not self.bits(1):
            self.upright()

    def upright(self) -> None:
        if (self.bd(), self.bd(), self.bd()) != (0.0, 0.0, 1.0):
            raise Slow

    def handle(self, own: int) -> int:
        head = self.bits(8)
        code, k = head >> 4, head & 15
        off = self.bits(8 * k) if k else 0
        if code == 6:
            return own + 1
        if code == 8:
            return own - 1
        if code == 0xA:
            return own + off
        if code == 0xC:
            return own - off
        return off


def _word(raw: int) -> int:
    return (raw >> 8) | (raw & 0xFF) << 8


def _strings(c: Cursor, end: int) -> int:
    """Finds the texts of an object of 2007 and later. Returns where its other values end."""
    n = c.n
    if not (c.v >> (n - end)) & 1:
        return end - 1
    p = end - 17
    size = _word((c.v >> (n - p - 16)) & 0xFFFF)
    if size & 0x8000:
        p -= 16
        size = (size & 0x7FFF) | _word((c.v >> (n - p - 16)) & 0xFFFF) << 15
    if size > p:
        raise Slow
    c.sp, c.se = p - size, p
    return p - size


def _text(c: Cursor, ver: int, codec: str) -> str:
    if ver < 2007:
        k = c.bs()
        if k <= 0:
            return ""
        s = c.bits(8 * k).to_bytes(k, "big").split(b"\0", 1)[0].decode(codec, "replace")
    else:
        if c.sp >= c.se:
            return ""
        keep, c.p = c.p, c.sp
        k = c.bs()
        if k < 0 or c.p + 16 * k > c.se:
            raise Slow
        s = c.bits(16 * k).to_bytes(2 * k, "big").decode("utf-16-le", "replace").split("\0", 1)[0] if k else ""
        c.sp, c.p = c.p, keep
    return s


def _head(c: Cursor, ver: int) -> tuple:
    """Everything the entities have in common, between the picture and the first value of their own."""
    mode = c.bits(2)
    if c.bits(2) != 2:
        raise Slow
    missing = c.bits(1) if ver >= 2004 else 0
    if ver >= 2004 and not missing:
        raise Slow
    if ver >= 2013 and c.bits(1):
        raise Slow
    links = 0 if ver >= 2004 else not c.bits(1)
    word = c.bs()
    aci, color = word, 256
    alpha = None
    if ver >= 2004:
        word &= 0xFFFF
        if word & 0x4000:
            raise Slow
        aci = word & 0x1FF
        if word & 0x8000:
            rgb = c.bl() & 0xFFFFFFFF
            kind = rgb >> 24
            if kind == 0xC2:
                aci, color = 256, "#%06X" % (rgb & 0xFFFFFF)
            else:
                aci = {0xC3: rgb & 0xFF, 0xC0: 256, 0xC1: 0}.get(kind, aci)
        if word & 0x2000:
            alpha = c.bl() & 0xFFFFFFFF
    if color == 256 and 0 <= aci <= 257:
        color = aci
    scale = c.bd()
    lt = c.bits(2)
    plot = c.bits(2)
    if ver >= 2007:
        material, plot = plot, c.bits(2)
        if material == 3:
            raise Slow
        c.bits(8)
    if ver >= 2010 and c.bits(3):
        raise Slow
    hidden = c.bs() & 1
    weight = c.bits(8)
    look = {"color": color, "lineweight": LWEIGHTS[weight] if weight < 24 else {30: -2, 31: -3}.get(weight, -1),
            "ltscale": scale if abs(scale - 1.0) > 1e-12 and scale else 1.0, "transparency": _transparency(alpha), "visible": not hidden}
    return look, mode, links, lt, plot


def _transparency(alpha):
    if alpha is None:
        return "ByLayer"
    if alpha & 0x01000000:
        return "ByBlock"
    if alpha & 0x02000000:
        return int(round(100 - (alpha & 0xFF) * 100.0 / 255.0))
    return "ByLayer"


def _line(c, ver, codec, into, extra):
    flat = c.bits(1)
    x0 = c.rd()
    x1 = c.dd(x0)
    y0 = c.rd()
    y1 = c.dd(y0)
    z0 = z1 = 0.0
    if not flat:
        z0 = c.rd()
        z1 = c.dd(z0)
    into["thickness"] = c.thickness()
    c.up()
    into["start"], into["end"] = [x0, y0, z0], [x1, y1, z1]


def _circle(c, ver, codec, into, extra):
    into["center"], into["radius"] = c.p3(), c.bd()
    into["thickness"] = c.thickness()
    c.up()


def _arc(c, ver, codec, into, extra):
    _circle(c, ver, codec, into, extra)
    into["start_angle"], into["end_angle"] = c.bd(), c.bd()


def _point(c, ver, codec, into, extra):
    into["position"] = c.p3()
    into["thickness"] = c.thickness()
    c.up()
    into["angle"] = c.bd()


def _solid(c, ver, codec, into, extra):
    into["thickness"] = c.thickness()
    z = c.bd()
    pts = [[c.rd(), c.rd(), z] for _ in range(4)]
    c.up()
    into["corners"] = pts[:3] if pts[3] == pts[2] else pts


def _ellipse(c, ver, codec, into, extra):
    into["center"], into["major"] = c.p3(), c.p3()
    c.upright()
    into["ratio"] = min(max(c.bd(), 1e-6), 1.0)
    into["start_param"], into["end_param"] = c.bd(), c.bd()


def _ray(c, ver, codec, into, extra):
    into["base"], into["direction"] = c.p3(), c.p3()


def _lwpolyline(c, ver, codec, into, extra):
    flag = c.bs()
    width = c.bd() if flag & 4 else 0.0
    into["elevation"] = c.bd() if flag & 8 else 0.0
    if flag & 2:
        into["thickness"] = c.bd()
    if flag & 1:
        c.upright()
    n = c.bl()
    bulges = c.bl() if flag & 16 else 0
    ids = c.bl() if ver >= 2010 and flag & 1024 else 0
    widths = c.bl() if flag & 32 else 0
    if not 0 < n <= MAX_VERTICES or not 0 <= bulges <= n or not 0 <= widths <= n or not 0 <= ids <= MAX_VERTICES:
        raise Slow
    x, y = c.rd(), c.rd()
    rows = [{"p": [x, y], "bulge": 0.0, "sw": 0.0, "ew": 0.0}]
    for _ in range(n - 1):
        x = c.dd(x)
        y = c.dd(y)
        rows.append({"p": [x, y], "bulge": 0.0, "sw": 0.0, "ew": 0.0})
    for i in range(bulges):
        rows[i]["bulge"] = c.bd()
    for _ in range(ids):
        c.bl()
    if widths:
        for row in rows[widths:] if width else ():
            row["sw"] = row["ew"] = width
        for i in range(widths):
            rows[i]["sw"], rows[i]["ew"] = c.bd(), c.bd()
    else:
        into["const_width"] = width
    into["vertices"], into["closed"], into["linetype_gen"] = rows, bool(flag & 512), bool(flag & 256)


def _plain(s: str) -> bool:
    return "^" not in s and "\\" not in s and s.isprintable()


def _clean(s: str, newline: str) -> str:
    s = s.replace("^", "^ ").replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
    return "".join(ch if ch >= " " or ch == "\t" else " " for ch in s)


def _label(c, ver, codec, into, extra):
    f = c.bits(8)
    z = 0.0 if f & 1 else c.rd()
    x, y = c.rd(), c.rd()
    ax, ay = (x, y) if f & 2 else (c.dd(x), c.dd(y))
    c.up()
    into["thickness"] = c.thickness()
    into["oblique"] = 0.0 if f & 4 else c.rd()
    into["rotation"] = 0.0 if f & 8 else c.rd()
    into["height"] = c.rd() or 1.0
    into["width_factor"] = 1.0 if f & 0x10 else c.rd() or 1.0
    s = _text(c, ver, codec)
    if not f & 0x20 and c.bs():
        raise Slow
    h = 0 if f & 0x40 else c.bs()
    v = 0 if f & 0x80 else c.bs()
    h = h if 0 <= h <= 5 else 0
    v = v if 0 <= v <= 3 else 0
    if h or v:
        if f & 2:
            raise Slow
        into["align_point"] = [ax, ay, z]
    into["halign"], into["valign"] = h, v
    into["position"] = [x, y, z]
    into["text"] = s if _plain(s) else C.unesc_line(_clean(s, " "))
    extra["style"] = True


def _mtext(c, ver, codec, into, extra):
    into["position"] = c.p3()
    c.upright()
    x, y, z = c.p3()
    if z or not (x or y):
        raise Slow
    into["rotation"] = 0.0 if x > 0 and y == 0 else math.atan2(y, x)
    into["width"] = c.bd()
    tall = c.bd() if ver >= 2007 else 0.0
    into["height"] = c.bd() or 1.0
    at = c.bs()
    into["attachment"] = at if 1 <= at <= 9 else 1
    way = c.bs()
    c.bd()
    c.bd()
    s = _text(c, ver, codec)
    into["line_spacing_style"] = 2 if c.bs() == 2 else 1
    gap = c.bd()
    into["line_spacing"] = gap if 0.25 <= gap <= 4.0 else 1.0
    c.bits(1)
    if ver >= 2004 and c.bl():
        raise Slow
    if ver >= 2018 and c.bits(1):
        c.bs()
        c.bits(1)
        c.bl()
        c.p3()
        c.p3()
        for _ in range(4):
            c.bd()
        if c.bs():
            raise Slow
    into["contents"] = s if _plain(s) else C.unesc_multi(_clean(s, "\\P"))
    kept = {}
    if way not in (0, 1):
        kept["flow_direction"] = way
    if tall:
        kept["defined_height"] = tall
    if kept:
        into["extra"] = {C.KEEP: {"type": "MTEXT", **kept}}
    extra["style"] = True


def _insert(c, ver, codec, into, extra):
    into["position"] = c.p3()
    f = c.bits(2)
    if f == 3:
        x = y = z = 1.0
    elif f == 1:
        x = 1.0
        y, z = c.dd(1.0), c.dd(1.0)
    elif f == 2:
        x = y = z = c.rd()
    else:
        x = c.rd()
        y, z = c.dd(x), c.dd(x)
    into["scale"] = [x, y, z]
    into["rotation"] = c.bd()
    c.upright()
    if c.bits(1):
        raise Slow
    extra["block"] = True


BODIES = {1: _label, 7: _insert, 17: _arc, 18: _circle, 19: _line, 27: _point, 31: _solid, 32: _solid, 35: _ellipse, 40: _ray, 41: _ray, 44: _mtext, 77: _lwpolyline}


def _kind(buf, p: int, ver: int) -> int:
    word = buf[p] << 8 | buf[p + 1]
    return (word >> 6) & 0xFF if word >> 14 == (0 if ver >= 2010 else 1) else 0


class Row:
    """One simple object: the entity, whose names are filled in when the tables have been read, and the handles of those names."""

    __slots__ = ("ent", "owner", "layer", "ltype", "style", "block", "handle")


def _row(buf, p: int, size: int, kind: int, ver: int, tail: int, codec: str, heads: dict, want: int) -> Row:
    n = size * 8
    c = Cursor(int.from_bytes(buf[p:p + size], "big"), n)
    c.p = 10
    if ver < 2010:
        end = int.from_bytes(c.bits(32).to_bytes(4, "big"), "little", signed=True)
    else:
        end = n - tail
    if not 24 < end <= n:
        raise Slow
    own = c.handle(0)
    if own != want or c.bits(3) != 0b100:
        raise Slow
    known = None
    for length, table in heads.items():
        found = table.get((c.v >> (n - c.p - length)) & ((1 << length) - 1)) if c.p + length < n else None
        if found is not None:
            known = found
            c.p += length
            break
    if known is None:
        at = c.p
        known = _head(c, ver)
        length = c.p - at
        if length in heads or len(heads) < 6:
            heads.setdefault(length, {})[(c.v >> (n - c.p)) & ((1 << length) - 1)] = known
    look, mode, links, lt, plot = known
    stop = _strings(c, end) if ver >= 2007 else end
    cls, base, made = TEMPLATES[kind]
    into, extra = {**base, **look, "handle": own}, {}
    BODIES[kind](c, ver, codec, into, extra)
    if c.p != stop:
        raise Slow
    for name, make in made:
        if into[name] is None:
            into[name] = make()
    c.p = end
    row = Row()
    row.handle = own
    if mode == 0:
        row.owner = c.handle(own)
    elif mode == 2:
        row.owner = MODEL
    else:
        raise Slow
    if ver < 2004:
        if c.handle(own):
            raise Slow
        if links:
            c.handle(own)
            c.handle(own)
    row.layer = c.handle(own)
    row.ltype = c.handle(own) if lt == 3 else {1: "ByBlock", 2: "Continuous"}.get(lt, "ByLayer")
    if plot == 3:
        c.handle(own)
    row.style = c.handle(own) if "style" in extra else 0
    row.block = c.handle(own) if "block" in extra else 0
    if c.p > n:
        raise Slow
    row.ent = ent = object.__new__(cls)
    ent.__dict__ = into
    return row


def take(c, omap: list) -> dict:
    """The simple objects of the file by handle."""
    ver, buf, base = c.ver, c.objects, c.base
    if ver < 2000:
        return {}
    out, heads, codec, size_of = {}, {}, text_codec(c.codepage), len(buf)
    for h, loc in omap:
        p = loc + base
        try:
            size = buf[p] | buf[p + 1] << 8
            if size & 0x8000 or p < 0 or p + size + 6 > size_of:
                continue
            p += 2
            tail = 0
            if ver >= 2010:
                tail = buf[p]
                p += 1
                if tail & 0x80:
                    tail, p = modular_char(buf, p - 1, False)
            kind = _kind(buf, p, ver)
            if kind in BODIES:
                out[h] = _row(buf, p, size, kind, ver, tail, codec, heads, h)
        except (Slow, IndexError, ValueError, OverflowError, struct.error):
            continue
    return out


def spoken_of(recs: dict, rows: dict) -> set:
    """The simple objects that another object refers to, such as the members of a group. They go the long way, so that the reference finds them."""
    out = _homeless(recs, rows)

    def walk(v) -> None:
        if type(v) is dict:
            ref = v.get("ref")
            if type(ref) is int and ref in rows:
                out.add(ref)
            for x in v.values():
                if type(x) in (dict, list):
                    walk(x)
        else:
            for x in v:
                if type(x) in (dict, list):
                    walk(x)

    if rows:
        for r in recs.values():
            if r.get("_name") not in ("BLOCK_HEADER", "SORTENTSTABLE"):
                walk({k: v for k, v in r.items() if type(v) in (dict, list) and k not in ("prev", "next", "layer", "ltype", "owner")})
    return out


def _homeless(recs: dict, rows: dict) -> set:
    """Objects of a sheet, of a picture that is turned over with its dimension, and of a block or with a block that the file does not have."""
    blocks, over, model = set(), set(), 0
    for h, r in recs.items():
        name = r.get("_name", "")
        if r.get("_error"):
            continue
        if name == "BLOCK_HEADER":
            if not str(r["name"]).lower().startswith("*paper_space"):
                blocks.add(h)
        elif name == "BLOCK_CONTROL":
            model = r["model_space"]["ref"]
        elif name.endswith("DIMENSION") or name.startswith("DIMENSION"):
            z = r.get("extrusion") or (0.0, 0.0, 1.0)
            if z[2] < 0 and r.get("block"):
                over.add(r["block"]["ref"])
    out = set()
    for h, row in rows.items():
        if row.owner == model and model:
            row.owner = MODEL
        if row.owner != MODEL and (row.owner not in blocks or row.owner in over) or row.block and row.block not in blocks:
            out.add(h)
    return out


def fill(held, rows: dict, doc, recs: dict, maps: dict) -> int:
    """Gives the simple objects the names of their layers, linetypes, styles and blocks. Returns how many have no place."""
    layers, ltypes, styles, names = maps["layers"], maps["ltypes"], maps["styles"], maps["names"]
    lines = {h: {"BYLAYER": "ByLayer", "BYBLOCK": "ByBlock", "CONTINUOUS": "Continuous"}.get(n.upper(), n) for h, n in ltypes.items()}
    homes, lost = {MODEL: held.spaces.setdefault("model", [])}, 0
    for row in rows.values():
        home = homes.get(row.owner)
        if home is None:
            name = names.get(row.owner)
            home = homes[row.owner] = [] if name is None else held.spaces.setdefault("block:" + name, [])
        into = row.ent.__dict__
        into["layer"] = layers.get(row.layer, "0")
        lt = row.ltype
        into["linetype"] = lines.get(lt, "ByLayer") if type(lt) is int else lt
        if row.style:
            into["style"] = styles.get(row.style, "Standard")
        if row.block:
            name = names.get(row.block)
            if name is None:
                lost += 1
                continue
            into["block"] = name
        home.append(row)
    held.order = order_of(recs)
    held.source = {int(k, 16): h for k, h in maps["source"].items()}
    held.taken = {int(k, 16) for k in doc.entitydb.keys()}
    held.top = max(maps["last"], max(held.taken, default=0))
    return lost


def order_of(recs: dict) -> dict:
    """The handles that objects are sorted by where that is not their own."""
    out = {}
    for r in recs.values():
        if r.get("_name") == "SORTENTSTABLE":
            for en in r.get("entries") or ():
                a, b = en.get("ent"), en.get("sort")
                a, b = (x.get("ref") if isinstance(x, dict) else x for x in (a, b))
                if a and b and a != b:
                    out[int(a)] = int(b)
    return out


def merge(d, held, report) -> None:
    """Puts the simple objects into the drawing that was made from the others, each at its place in the drawing order."""
    if not getattr(held, "spaces", None):
        return
    given, source = held.order, held.source
    for space, rows in held.spaces.items():
        have = d.spaces.get(space)
        if have is None:
            continue
        keyed = sorted(((given.get(r.handle, r.handle), r.ent) for r in rows), key=lambda x: x[0])
        out, i, n = [], 0, len(keyed)
        for h in have:
            was = source.get(h)
            if was is not None:
                key = given.get(was, was)
                while i < n and keyed[i][0] < key:
                    out.append(keyed[i][1])
                    i += 1
            out.append(h)
        out += [e for _k, e in keyed[i:]]
        final = []
        for e in out:
            if type(e) is int:
                final.append(e)
                continue
            h = e.handle
            if h in d.ents or h in held.taken:
                h = e.handle = max(d.next_handle, held.top + 1)
                held.top = h
            e.owner = space
            d.ents[h] = e
            final.append(h)
            if h >= d.next_handle:
                d.next_handle = h + 1
            report.count(e.kind)
        d.spaces[space] = final


class Held(dict):
    """What skips the DXF text on the way from a DWG file to the drawing: whole entities (the dictionary itself) and simple objects."""

    def __init__(self):
        super().__init__()
        self.spaces: dict = {}
        self.source: dict = {}
        self.order: dict = {}
        self.taken: set = set()
        self.top = 0

    def clear(self) -> None:
        super().clear()
        self.__init__()
