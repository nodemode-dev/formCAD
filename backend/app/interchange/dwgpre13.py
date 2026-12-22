import collections
import math
import os
import struct

import ezdxf

from app.interchange.errors import InterchangeError

LEVELS = {b"AC1.50": 2, b"AC2.10": 3, b"AC2.21": 4, b"AC2.22": 5, b"AC1001": 6, b"AC1002": 7, b"AC1003": 8, b"AC1004": 9, b"AC1006": 10, b"AC1009": 11}
RELEASES = {2: "2.05", 3: "2.1", 4: "2.5", 5: "2.5", 6: "2.6", 7: "2.6", 8: "9", 9: "9", 10: "10", 11: "11 or 12"}
OLDER = (b"AC1.2", b"AC1.40")
MAX_BYTES = 256 * 1024 * 1024
MAX_ENTITIES = 2_000_000
TYPES = {1: "LINE", 2: "POINT", 3: "CIRCLE", 4: "SHAPE", 7: "TEXT", 8: "ARC", 9: "TRACE", 11: "SOLID", 12: "BLOCK", 13: "ENDBLK", 14: "INSERT",
         15: "ATTDEF", 16: "ATTRIB", 17: "SEQEND", 18: "JUMP", 19: "POLYLINE", 20: "VERTEX", 21: "3DLINE", 22: "3DFACE", 23: "DIMENSION",
         24: "VIEWPORT"}
FLAT = (1, 2, 22)
SENT_ENTITIES = bytes.fromhex("c46e6854f86e3330633ec1852adc9401")
TABLES = ("block", "layer", "style", "ltype", "view")
LATE_TABLES = (("ucs", 0x3EF), ("vport", 0x500), ("appid", 0x512), ("dimstyle", 0x522), ("vx", 0x69F))
VAR_SIZES = {"d": 8, "h": 2, "H": 2, "b": 1, "B": 1, "i": 4, "p2": 16, "p3": 24, "t": 8, "tab": 10}
HVARS = (
    ("INSBASE", "p3"), ("PLINEGEN", "h"), ("EXTMIN", "p3"), ("EXTMAX", "p3"), ("LIMMIN", "p2"), ("LIMMAX", "p2"), ("VIEWCTR", "p3"), ("VIEWSIZE", "d"),
    ("SNAPMODE", "h"), ("SNAPUNIT", "p2"), ("SNAPBASE", "p2"), ("SNAPANG", "d"), ("SNAPSTYLE", "h"), ("SNAPISOPAIR", "h"), ("GRIDMODE", "h"),
    ("GRIDUNIT", "p2"), ("ORTHOMODE", "h"), ("REGENMODE", "h"), ("FILLMODE", "h"), ("QTEXTMODE", "h"), ("DRAGMODE", "h"), ("LTSCALE", "d"),
    ("TEXTSIZE", "d"), ("TRACEWID", "d"), ("CLAYER", "h"), ("", "x8"), ("", "x2"), ("PSLTSCALE", "H"), ("TREEDEPTH", "H"), ("", "x2"), ("", "x8"),
    ("LUNITS", "h"), ("LUPREC", "h"), ("AXISMODE", "h"), ("AXISUNIT", "p2"), ("SKETCHINC", "d"), ("FILLETRAD", "d"), ("AUNITS", "h"), ("AUPREC", "h"),
    ("TEXTSTYLE", "h"), ("OSMODE", "h"), ("ATTMODE", "h"), ("MENU", "s15"), ("DIMSCALE", "d"), ("DIMASZ", "d"), ("DIMEXO", "d"), ("DIMDLI", "d"),
    ("DIMEXE", "d"), ("DIMTP", "d"), ("DIMTM", "d"), ("DIMTXT", "d"), ("DIMCEN", "d"), ("DIMTSZ", "d"), ("DIMTOL", "b"), ("DIMLIM", "b"),
    ("DIMTIH", "b"), ("DIMTOH", "b"), ("DIMSE1", "b"), ("DIMSE2", "b"), ("DIMTAD", "b"), ("LIMCHECK", "h"), ("", "x45"), ("ELEVATION", "d"),
    ("THICKNESS", "d"), ("VIEWDIR", "p3"), ("", "x144"), ("", "x2"), ("BLIPMODE", "h"), ("DIMZIN", "b"), ("DIMRND", "d"), ("DIMDLE", "d"),
    ("DIMBLK", "s33"), ("", "x2"), ("COORDS", "h"), ("CECOLOR", "h"), ("CELTYPE", "h"), ("TDCREATE", "t"), ("TDUPDATE", "t"), ("TDINDWG", "t"),
    ("TDUSRTIMER", "t"), ("USRTIMER", "h"), ("FASTZOOM", "H"), ("SKPOLY", "H"), ("", "x14"), ("ANGBASE", "d"), ("ANGDIR", "h"), ("PDMODE", "h"),
    ("PDSIZE", "d"), ("PLINEWID", "d"), ("USERI1", "h"), ("USERI2", "h"), ("USERI3", "h"), ("USERI4", "h"), ("USERI5", "h"), ("USERR1", "d"),
    ("USERR2", "d"), ("USERR3", "d"), ("USERR4", "d"), ("USERR5", "d"), ("DIMALT", "b"), ("DIMALTD", "b"), ("DIMASO", "b"), ("DIMSHO", "b"),
    ("DIMPOST", "s16"), ("DIMAPOST", "s16"), ("DIMALTF", "d"), ("DIMLFAC", "d"), ("SPLINESEGS", "h"), ("SPLFRAME", "h"), ("ATTREQ", "H"),
    ("ATTDIA", "H"), ("CHAMFERA", "d"), ("CHAMFERB", "d"), ("MIRRTEXT", "h"), ("", "tab"), ("CODEPAGE", "H"), ("UCSORG", "p3"), ("UCSXDIR", "p3"),
    ("UCSYDIR", "p3"), ("TARGET", "p3"), ("LENSLENGTH", "d"), ("VIEWTWIST", "d"), ("FRONTZ", "d"), ("BACKZ", "d"), ("VIEWMODE", "H"),
    ("DIMTOFL", "B"), ("DIMBLK1", "s33"), ("DIMBLK2", "s33"), ("DIMSAH", "B"), ("DIMTIX", "B"), ("DIMSOXD", "B"), ("DIMTVP", "d"), ("", "x33"),
    ("HANDLING", "H"), ("", "x8"), ("SURFU", "H"), ("SURFV", "H"), ("SURFTYPE", "H"), ("SURFTAB1", "H"), ("SURFTAB2", "H"), ("", "tab"),
    ("FLATLAND", "H"), ("SPLINETYPE", "H"), ("UCSICON", "H"), ("UCSNAME", "h"), ("", "tab"), ("WORLDVIEW", "H"), ("", "x4"), ("", "tab"), ("", "x5"),
    ("DIMCLRD", "H"), ("DIMCLRE", "H"), ("DIMCLRT", "H"), ("SHADEDGE", "H"), ("SHADEDIF", "H"), ("", "x2"), ("UNITMODE", "H"), ("", "x160"),
    ("DIMTFAC", "d"), ("PUCSORG", "p3"), ("PUCSXDIR", "p3"), ("PUCSYDIR", "p3"), ("PUCSNAME", "h"), ("TILEMODE", "H"), ("PLIMCHECK", "H"),
    ("", "x2"), ("PEXTMIN", "p3"), ("PEXTMAX", "p3"), ("PLIMMIN", "p2"), ("PLIMMAX", "p2"), ("PINSBASE", "p3"), ("", "tab"), ("MAXACTVP", "H"),
    ("DIMGAP", "d"), ("PELEVATION", "d"), ("VISRETAIN", "H"),
)
SINCE = {"PLINEGEN": 10, "PSLTSCALE": 10, "TREEDEPTH": 11}
DIM_REALS = (("DIMSCALE", 40), ("DIMASZ", 41), ("DIMEXO", 42), ("DIMDLI", 43), ("DIMEXE", 44), ("DIMRND", 45), ("DIMDLE", 46), ("DIMTP", 47),
             ("DIMTM", 48), ("DIMTXT", 140), ("DIMCEN", 141), ("DIMTSZ", 142), ("DIMALTF", 143), ("DIMLFAC", 144), ("DIMTVP", 145))
DIM_BYTES = ("DIMTOL", "DIMLIM", "DIMTIH", "DIMTOH", "DIMSE1", "DIMSE2", "DIMTAD", "DIMZIN", "DIMALT", "DIMALTD", "DIMTOFL", "DIMSAH", "DIMTIX",
             "DIMSOXD")
FIRST_NAMES = {"layer": b"0", "ltype": b"CONTINUOUS", "style": b"STANDARD", "vport": b"*ACTIVE", "appid": b"ACAD"}
NAME_BYTES = 32
PROBE_ROWS, PROBE_BYTES = 256, 512
WHOLE_ONLY = ("view", "ucs", "vport", "dimstyle", "vx")
UNREAD = {
    "layer": "Layer colours, line types and the off, frozen and locked states were not read from this old drawing; layers have the default colour",
    "ltype": "Line type patterns were not read from this old drawing; its line types are drawn solid",
    "style": "Fonts and sizes of text styles were not read from this old drawing",
    "view": "Named views were not read from this old drawing",
    "ucs": "Named coordinate systems were not read from this old drawing",
    "vport": "Viewport settings were not read from this old drawing",
    "dimstyle": "Dimension styles were not read from this old drawing; its dimensions use the standard style",
}


class DwgOldUnsupported(InterchangeError):
    def __init__(self, message: str):
        super().__init__(message, "dwgold")


def is_pre13(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            head = fh.read(6)
    except OSError:
        return False
    return head in LEVELS or head.startswith(OLDER)


class Cur:
    def __init__(self, d: bytes, p: int, end: int):
        self.d = d
        self.p = p
        self.end = end

    def take(self, n: int) -> bytes:
        if n < 0 or self.p + n > self.end:
            raise ValueError("record runs past its end")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def u(self, fmt: str):
        n = struct.calcsize(fmt)
        v = struct.unpack_from("<" + fmt, self.take(n))
        if "d" in fmt and not all(map(math.isfinite, v)):
            raise ValueError("a coordinate is not a number")
        return v[0] if len(v) == 1 else v

    def rd(self) -> float:
        return self.u("d")

    def p2(self) -> tuple:
        return self.u("2d")

    def p3(self) -> tuple:
        return self.u("3d")

    def text(self, n: int, codepage: str) -> str:
        return _str(self.take(n), codepage)

    def counted(self, codepage: str) -> str:
        n = self.u("h")
        return self.text(max(0, n), codepage)


def _str(b: bytes, codepage: str) -> str:
    b = b.split(b"\0", 1)[0]
    try:
        return b.decode(codepage)
    except (UnicodeDecodeError, LookupError):
        return b.decode("latin-1")


def _name_at(row: bytes, k: int | None) -> bytes | None:
    if k is None:
        return None
    text, end, _rest = row[k:k + NAME_BYTES].partition(b"\0")
    return text if end and all(b >= 0x20 and b != 0x7F for b in text) else None


class Reader:
    def __init__(self, raw: bytes):
        self.d = raw
        tag = raw[:6]
        if tag.startswith(OLDER):
            raise DwgOldUnsupported("This DWG comes from release 1 (%s), which is not opened." % tag.decode("ascii", "replace").strip("\0"))
        if tag not in LEVELS:
            raise InterchangeError("This is not a DWG file from before R13.", "notdwg")
        self.tag = tag.decode("ascii")
        self.lv = LEVELS[tag]
        self.codepage = "cp1252" if LEVELS[tag] >= 11 else "cp437"
        self.notes = collections.Counter()
        self.skipped = collections.Counter()
        self.bad = 0
        self.count = 0
        self.name_columns = None
        self.block_column = None
        if len(raw) < 0x5E:
            raise ValueError("file too short")
        (self.es, self.ee, self.bs, braw, self.xs, xraw) = struct.unpack_from("<iiiIiI", raw, 0x14)
        self.bsize = braw & 0xFFFFFF
        self.xsize = xraw & 0xFFFFFF
        self.tables = {}
        for i, name in enumerate(TABLES):
            size, n, _u, beg = struct.unpack_from("<HH2sI", raw, 0x2C + 10 * i)
            self.tables[name] = (size, n, beg)
        self.limit = self.es - (18 if self.lv >= 11 else 0)
        if self.lv >= 11:
            for name, off in LATE_TABLES:
                if off + 10 <= self.limit:
                    size, n, _u, beg = struct.unpack_from("<HH2sI", raw, off)
                    self.tables[name] = (size, n, beg)
        self.header = self._header()
        cp = self.header.get("CODEPAGE")
        if self.lv >= 11 and isinstance(cp, int) and cp in CODEPAGES:
            self.codepage = CODEPAGES[cp]

    def _header(self) -> dict:
        out = {}
        p = 0x5E
        d = self.d
        for name, kind in HVARS:
            n = int(kind[1:]) if kind[0] in "xs" else VAR_SIZES[kind]
            if p + n > self.limit:
                break
            if name and self.lv >= SINCE.get(name, 0):
                if kind == "d":
                    out[name] = struct.unpack_from("<d", d, p)[0]
                elif kind in ("h", "H", "b", "B", "i"):
                    out[name] = struct.unpack_from("<" + kind, d, p)[0]
                elif kind == "p2":
                    out[name] = struct.unpack_from("<2d", d, p)
                elif kind == "p3":
                    out[name] = struct.unpack_from("<3d", d, p)
                elif kind == "t":
                    out[name] = struct.unpack_from("<2I", d, p)
                elif kind[0] == "s":
                    out[name] = _str(d[p:p + n], "latin-1")
            p += n
        return out

    def records(self, name: str) -> list:
        size, n, beg = self.tables.get(name, (0, 0, 0))
        out = []
        if size <= 0 or n <= 0 or beg <= 0 or beg + size * n > len(self.d):
            return out
        for i in range(n):
            start = beg + i * size
            try:
                out.append(self._record(name, Cur(self.d, start, start + size), size))
            except (ValueError, struct.error):
                out.append({"flag": 0, "name": "", "bad": True})
                self.notes["A %s table entry could not be read" % name] += 1
        return out

    def _record(self, name: str, c: Cur, size: int) -> dict:
        """What the file itself proves about one table entry: its name, and for a block where its objects start."""
        row = c.take(size)
        at = self._name_column(name)
        out = {"flag": 0, "name": _str(_name_at(row, at) or b"", self.codepage)}
        if name in UNREAD:
            self.notes[UNREAD[name]] = 1
        if name in WHOLE_ONLY:
            out["bad"] = True
        if name == "block":
            col, starts = self._block_column()
            addr = struct.unpack_from("<I", row, col)[0] if col is not None else -1
            if self.bsize and addr & 0xBFFFFFFF not in starts:
                self.notes["A block whose contents could not be located was left out"] += 1
                out["bad"] = True
            out["addr"] = max(addr, 0)
        return out

    def _rows(self, name: str) -> list:
        size, n, beg = self.tables.get(name, (0, 0, 0))
        if size <= 0 or n <= 0 or beg <= 0 or beg + size * n > len(self.d):
            return []
        return [self.d[beg + i * size:beg + (i + 1) * size][:PROBE_BYTES] for i in range(min(n, PROBE_ROWS))]

    def _name_column(self, name: str) -> int | None:
        """The place of the name in an entry, taken from the entries every drawing starts with."""
        if self.name_columns is None:
            self.name_columns = {}
            for table, word in FIRST_NAMES.items():
                rows = self._rows(table)
                k = rows[0].upper().find(word + b"\0") if rows else -1
                if k >= 0 and all(_name_at(r, k) is not None for r in rows):
                    self.name_columns[table] = k
        if name in self.name_columns:
            return self.name_columns[name]
        agreed = set(self.name_columns.values())
        return agreed.pop() if len(agreed) == 1 else None

    def _block_column(self) -> tuple:
        """The place of the address in a block entry: the one column whose numbers are starts of blocks in the block section."""
        if self.block_column is None:
            starts = set()
            p, end = self.bs, min(self.bs + self.bsize, len(self.d))
            while 0 < p and p + 4 <= end:
                step = struct.unpack_from("<H", self.d, p + 2)[0]
                if step < 8 or p + step > end:
                    break
                if self.d[p] & 0x7F == 12:
                    starts.add(p - self.bs)
                p += step
            rows = self._rows("block")
            best, found = 0, {}
            for k in range(len(rows[0]) - 3 if rows and starts else 0):
                values = tuple(struct.unpack_from("<I", r, k)[0] & 0xBFFFFFFF for r in rows)
                hits = tuple(v if v in starts else None for v in values)
                score = len(set(hits) - {None})
                if score > best:
                    best, found = score, {}
                if score and score == best:
                    found.setdefault(hits, k)
            self.block_column = (next(iter(found.values())) if len(found) == 1 else None, starts)
        return self.block_column

    def section(self, which: str):
        if which == "entities":
            return self.es, self.ee
        if which == "blocks":
            return self.bs, self.bs + self.bsize
        return self.xs, self.xs + self.xsize

    def resolve(self, raw: int):
        hi = raw >> 24
        off = raw & 0xFFFFFF
        if hi & 0x80:
            return "extras", self.xs + off
        if hi & 0x40:
            return "blocks", self.bs + off
        return "entities", off

    def walk(self, which: str, start: int, stop_at_endblk: bool = False) -> list:
        out = []
        cur = which
        p = start
        seen = set()
        lo, hi = self.section(cur)
        while lo <= p < hi:
            if p in seen or len(seen) > MAX_ENTITIES:
                self.notes["The entity list loops back on itself and was cut short"] += 1
                break
            seen.add(p)
            if p + 4 > hi:
                break
            t = self.d[p]
            size = struct.unpack_from("<H", self.d, p + 2)[0]
            if size < 8 or p + size > hi:
                if size >= 8 or t:
                    self.bad += 1
                break
            if t == 18:
                target = struct.unpack_from("<I", self.d, p + 4)[0]
                cur, p = self.resolve(target)
                lo, hi = self.section(cur)
                continue
            if not t & 0x80:
                try:
                    e = self.entity(p, size)
                except (ValueError, struct.error):
                    e = None
                    self.bad += 1
                if e is not None:
                    out.append(e)
                    if stop_at_endblk and e["type"] == "ENDBLK":
                        break
            p += size
        return out

    def entity(self, p: int, size: int) -> dict | None:
        lv = self.lv
        cp = self.codepage
        d = self.d
        t = d[p]
        mode = d[p + 1]
        name = TYPES.get(t)
        if name is None:
            self.skipped["entity type %d" % t] += 1
            return None
        c = Cur(d, p + 4, p + size - (2 if lv >= 11 else 0))
        e = {"type": name, "layer": c.u("h")}
        opts = c.u("H")
        ex = 0
        if lv >= 11 and mode & 0x40:
            e["paper"] = True
            ex = c.u("B")
            if ex & 2:
                n = c.u("H")
                c.take(n)
                self.notes["Extended data on objects was left out"] += 1
        if mode & 1:
            e["color"] = c.u("B")
        if mode & 2:
            e["ltype"] = c.u("h") if lv >= 11 else c.u("B")
        flat = t in FLAT and lv >= 10
        if t == 14 or lv < 11:
            if mode & 4 and not flat:
                e["elevation"] = c.rd()
            if mode & 8:
                e["thickness"] = c.rd()
        else:
            if mode & 8:
                e["thickness"] = c.rd()
            if mode & 4 and not flat:
                e["elevation"] = c.rd()
        if mode & 0x20:
            c.take(c.u("B"))
        if lv >= 11 and mode & 0x40 and ex & 4:
            c.u("H")
        z3 = lv >= 10 and not mode & 4

        def pt():
            x, y = c.p2()
            return (x, y, c.rd() if z3 else 0.0)

        def ext(bit):
            if lv >= 10 and opts & bit:
                e["extrusion"] = c.p3()

        if t == 1:
            e["start"], e["end"] = pt(), pt()
            ext(1)
        elif t == 2:
            e["location"] = pt()
            ext(1)
        elif t == 3:
            e["center"] = c.p2()
            e["radius"] = c.rd()
            ext(1)
        elif t == 8:
            e["center"] = c.p2()
            e["radius"], e["start_angle"], e["end_angle"] = c.u("3d")
            ext(1)
        elif t in (9, 11):
            e["points"] = [c.p2() for _ in range(4)]
            if t == 11:
                ext(1)
        elif t == 4:
            e["insert"] = c.p2()
            e["size"] = c.rd()
            e["number"] = c.u("B")
            if opts & 1:
                e["rotation"] = c.rd()
        elif t == 7:
            e["insert"] = c.p2()
            e["height"] = c.rd()
            e["text"] = c.counted(cp)
            self._text_opts(c, e, opts, ("rotation", 1), ("width", 2), ("oblique", 4), ("style", 8), ("gen", 16), ("halign", 32), ("align", 64),
                            ("valign", 256 if lv >= 11 else 0))
        elif t in (15, 16):
            e["insert"] = c.p2()
            e["height"] = c.rd()
            e["text"] = c.counted(cp)
            if t == 15:
                e["prompt"] = c.counted(cp)
            e["tag"] = c.counted(cp)
            e["flags"] = c.u("B")
            self._text_opts(c, e, opts, ("rotation", 2), ("width", 4), ("oblique", 8), ("style", 16), ("gen", 32), ("halign", 64), ("align", 128),
                            ("extrusion", 256 if lv >= 10 else 0), ("valign", 512 if lv >= 11 else 0))
        elif t == 12:
            e["base"] = c.p2()
            if lv >= 11 and opts & 2:
                c.text(c.u("H"), cp)
            if lv >= 11 and opts & 4:
                e["name"] = c.text(c.u("H"), cp)
        elif t == 14:
            e["block"] = c.u("h")
            e["insert"] = c.p2()
            for key, bit in (("xscale", 1), ("yscale", 2), ("rotation", 4), ("zscale", 8)):
                if opts & bit:
                    e[key] = c.rd()
            if opts & 16:
                e["columns"] = c.u("H")
            if opts & 32:
                e["rows"] = c.u("H")
            if opts & 64:
                e["column_spacing"] = c.rd()
            if opts & 128:
                e["row_spacing"] = c.rd()
            if lv >= 10 and opts & 256:
                e["extrusion"] = c.p3()
            e["attribs"] = bool(mode & 0x80)
        elif t == 19:
            if opts & 1:
                e["flags"] = c.u("B")
            if opts & 2:
                e["start_width"] = c.rd()
            if opts & 4:
                e["end_width"] = c.rd()
            if lv >= 10 and opts & 8:
                e["extrusion"] = c.p3()
            for key, bit in (("m", 16), ("n", 32), ("m_density", 64), ("n_density", 128), ("smooth", 256)):
                if lv >= 10 and opts & bit:
                    e[key] = c.u("H")
        elif t == 20:
            if not (lv >= 11 and opts & 0x4000):
                e["location"] = c.p2()
            if opts & 1:
                e["start_width"] = c.rd()
            if opts & 2:
                e["end_width"] = c.rd()
            if opts & 4:
                e["bulge"] = c.rd()
            if opts & 8:
                e["flags"] = c.u("B")
            if opts & 16:
                e["tangent"] = c.rd()
            for k, bit in enumerate((32, 64, 128, 256)):
                if lv >= 11 and opts & bit:
                    e.setdefault("vtx", [0, 0, 0, 0])[k] = c.u("h")
        elif t == 21:
            e["start"], e["end"] = c.p3(), c.p3()
            ext(1)
        elif t == 22:
            e["points"] = [pt() for _ in range(4)]
            if opts & 1:
                e["invisible"] = c.u("H") & 0x0F
        elif t == 23:
            self._dimension(c, e, opts)
        elif t == 24:
            e["center"] = c.p3()
            e["width"], e["height"] = c.u("2d")
            e["id"] = c.u("h")
        return e

    def _text_opts(self, c: Cur, e: dict, opts: int, *spec) -> None:
        for key, bit in spec:
            if not bit or not opts & bit:
                continue
            if key in ("style", "gen", "halign", "valign"):
                e[key] = c.u("B")
            elif key == "align":
                e[key] = c.p2()
            elif key == "extrusion":
                e[key] = c.p3()
            else:
                e[key] = c.rd()

    def _dimension(self, c: Cur, e: dict, opts: int) -> None:
        lv = self.lv
        z = e.get("elevation", 0.0)

        def p3():
            return c.p3() if lv >= 10 else c.p2() + (z,)

        e["block"] = c.u("h")
        e["defpoint"] = p3()
        e["text_point"] = c.p2()
        if lv >= 10 and opts & 1:
            e["clone_point"] = c.p2()
        if opts & 2:
            e["dimtype"] = c.u("B")
        if opts & 4:
            e["text"] = c.counted(self.codepage)
        for key, bit in (("defpoint2", 8), ("defpoint3", 16), ("defpoint4", 32)):
            if opts & bit:
                e[key] = p3()
        if opts & 64:
            e["defpoint5"] = c.p2() if lv >= 11 or lv < 10 else c.p3()
        if lv < 10:
            if opts & 256:
                e["angle"] = c.rd()
            return
        if opts & 128:
            e["leader"] = c.rd()
            if lv >= 11:
                c.rd()
        if opts & 256:
            e["angle"] = c.rd()
        if lv >= 11:
            if opts & 0x200:
                c.rd()
            if opts & 0x400:
                e["text_rotation"] = c.rd()
            if opts & 0x800:
                c.rd()
            if opts & 0x1000:
                c.rd()
            if opts & 0x2000:
                c.rd()
            if opts & 0x4000:
                e["extrusion"] = c.p3()
            if opts & 0x8000:
                e["dimstyle"] = c.u("H")


CODEPAGES = {0: "cp1252", 1: "ascii", 2: "iso8859_1", 3: "iso8859_2", 4: "iso8859_3", 5: "iso8859_4", 6: "iso8859_5", 7: "iso8859_6",
             8: "iso8859_7", 9: "iso8859_8", 10: "iso8859_9", 11: "cp437", 12: "cp850", 13: "cp852", 14: "cp855", 15: "cp857", 16: "cp860",
             17: "cp861", 18: "cp863", 19: "cp864", 20: "cp865", 21: "cp869", 22: "cp932", 23: "mac_roman", 24: "big5", 25: "cp949",
             26: "johab", 27: "cp866", 28: "cp1250", 29: "cp1251", 30: "cp1252", 31: "gb2312", 32: "cp1253", 33: "cp1254", 34: "cp1255",
             35: "cp1256", 36: "cp1257", 37: "cp874", 38: "cp932", 39: "gbk", 40: "cp949", 41: "cp950", 42: "johab", 44: "cp1258"}


def read(path: str) -> dict:
    if os.path.getsize(path) > MAX_BYTES:
        raise DwgOldUnsupported("The DWG file is larger than 256 MB.")
    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        r = Reader(raw)
        tables = {name: r.records(name) for name in ("layer", "ltype", "style", "block", "view", "ucs", "vport", "appid", "dimstyle")}
        ents = r.walk("entities", r.es)
        blocks = []
        for rec in tables["block"]:
            if rec.get("bad") or rec["flag"] & 0x80 and not _clean(rec["name"]):
                blocks.append([])
                continue
            which, at = r.resolve(rec["addr"] | 0x40000000) if rec["addr"] >> 24 == 0 else r.resolve(rec["addr"])
            blocks.append(r.walk(which, at, True) if r.bsize else [])
    except (ValueError, struct.error, IndexError) as err:
        raise DwgOldUnsupported("The DWG file is damaged or truncated.") from err
    return {"tag": r.tag, "level": r.lv, "release": RELEASES[r.lv], "header": r.header, "tables": tables, "entities": ents, "blocks": blocks,
            "notes": r.notes, "skipped": r.skipped, "unreadable": r.bad}


BAD_CHARS = '<>/\\":;?*|=`'


def _clean(name: str) -> str:
    s = "".join(ch for ch in str(name or "") if ch >= " ").strip()
    head = "*" if s.startswith("*") else ""
    return (head + "".join(ch for ch in s[len(head):] if ch not in BAD_CHARS).strip())[:255]


def _deg(v) -> float:
    return math.degrees(v or 0.0)


def _set(entity, attrs: dict) -> None:
    for k, v in attrs.items():
        try:
            entity.dxf.set(k, v)
        except (ezdxf.DXFError, ValueError, TypeError):
            continue


class Builder:
    def __init__(self, info: dict):
        self.info = info
        self.lv = info["level"]
        self.doc = ezdxf.new("R2000", setup=False)
        self.notes = collections.Counter(info["notes"])
        self.skipped = collections.Counter(info["skipped"])
        self.placed = 0
        self.units = ""
        t = info["tables"]
        self.layers = {}
        self.ltypes = {}
        self.styles = {}
        self.blocks = {}
        self.dimstyles = {}
        self.ucs = {}
        self._tables(t)

    def _unique(self, name: str, used, fallback: str) -> str:
        name = _clean(name) or fallback
        base, k = name, 1
        while name.upper() in used:
            k += 1
            name = "%s_%d" % (base, k)
        used.add(name.upper())
        return name

    def _tables(self, t: dict) -> None:
        doc = self.doc
        used = {"BYLAYER", "BYBLOCK"}
        for i, r in enumerate(t["ltype"]):
            if r.get("bad") or not _clean(r["name"]):
                continue
            name = _clean(r["name"])
            if name.upper() == "CONTINUOUS":
                self.ltypes[i] = "Continuous"
                continue
            name = self._unique(name, used, "LTYPE%d" % i)
            dashes = list(r.get("dashes") or [])
            try:
                doc.linetypes.add(name, [sum(abs(x) for x in dashes) or r.get("length", 0.0)] + dashes if dashes else [0.0],
                                  description=r.get("description", ""))
            except (ezdxf.DXFError, ValueError):
                self.notes["Linetype %s could not be added" % name] += 1
                continue
            self.ltypes[i] = name
        used = set()
        for i, r in enumerate(t["layer"]):
            if r.get("bad") or r["flag"] & 0x80 and not _clean(r["name"]):
                continue
            name = self._unique(r["name"], used, "0" if i == 0 else "LAYER%d" % i)
            lay = doc.layers.get(name) if name in doc.layers else doc.layers.add(name)
            col = r.get("color", 7)
            aci = abs(col) if 1 <= abs(col) <= 255 else 7
            lay.dxf.color = -aci if col < 0 else aci
            lt = self.ltypes.get(r.get("ltype"))
            if lt:
                lay.dxf.linetype = lt
            if r["flag"] & 1:
                lay.freeze()
            if r["flag"] & 4:
                lay.lock()
            self.layers[i] = name
        used = set()
        for i, r in enumerate(t["style"]):
            if r.get("bad") or r["flag"] & 0x80 and not _clean(r["name"]):
                continue
            font = (r.get("font") or "").strip()
            if r["flag"] & 1:
                if font and doc.styles.find_shx(font) is None:
                    doc.styles.add_shx(font)
                continue
            name = self._unique(r["name"], used, "STYLE%d" % i)
            attrs = {"height": r.get("height", 0.0), "width": r.get("width") or 1.0, "oblique": _deg(r.get("oblique")),
                     "generation_flags": r.get("gen", 0) & 6, "last_height": r.get("last", 0.0)}
            if r.get("bigfont"):
                attrs["bigfont"] = r["bigfont"]
            if name in doc.styles:
                st = doc.styles.get(name)
                st.dxf.font = font or "txt"
                for k, v in attrs.items():
                    st.dxf.set(k, v)
            else:
                doc.styles.add(name, font=font or "txt", dxfattribs=attrs)
            self.styles[i] = name
        used = set()
        for r in t["view"]:
            if r.get("bad") or not _clean(r["name"]):
                continue
            name = self._unique(r["name"], used, "VIEW")
            a = {"height": r.get("height", 1.0), "width": r.get("width", 1.0), "center": r.get("center", (0, 0))}
            if "direction" in r:
                a["direction"] = r["direction"]
            if "target" in r:
                a.update(target=r["target"], focal_length=r["lens"], front_clipping=r["front"], back_clipping=r["back"], view_twist=_deg(r["twist"]),
                         view_mode=r["mode"])
            _set(doc.views.add(name), a)
        used = set()
        for i, r in enumerate(t["ucs"]):
            if r.get("bad") or not _clean(r["name"]):
                continue
            name = self._unique(r["name"], used, "UCS%d" % i)
            _set(doc.ucs.add(name), {"origin": r["origin"], "xaxis": r["xaxis"], "yaxis": r["yaxis"]})
            self.ucs[i] = name
        active = False
        for r in t["vport"]:
            if r.get("bad") or not _clean(r["name"]):
                continue
            name = _clean(r["name"])
            if name.upper() == "*ACTIVE":
                if active:
                    continue
                active = True
                name = "*Active"
            _set(doc.viewports.new(name), {
                "lower_left": r["lower_left"], "upper_right": r["upper_right"], "center": r["center"], "height": r["height"],
                "aspect_ratio": r["aspect"], "target": r["target"], "direction": r["direction"], "view_twist": _deg(r["twist"]),
                "focal_length": r["lens"], "front_clipping": r["front"], "back_clipping": r["back"], "view_mode": r["mode"],
                "circle_sides": r["circle_zoom"], "fast_zoom": r["fast_zoom"], "ucs_icon": r["ucs_icon"], "snap_on": r["snap_on"],
                "grid_on": r["grid_on"], "snap_style": r["snap_style"], "snap_isopair": r["snap_isopair"], "snap_rotation": _deg(r["snap_angle"]),
                "snap_base": r["snap_base"], "snap_spacing": r["snap_spacing"], "grid_spacing": r["grid_spacing"]})
        for r in t["appid"]:
            name = _clean(r.get("name"))
            if name and name not in doc.appids:
                doc.appids.add(name)
        used = set()
        for i, r in enumerate(t["dimstyle"]):
            if r.get("bad") or not _clean(r["name"]):
                continue
            name = self._unique(r["name"], used, "DIMSTYLE%d" % i)
            a = {k.lower(): r[k] for k, _c in DIM_REALS}
            a.update({k.lower(): r[k] for k in DIM_BYTES})
            a.update(dimpost=r["DIMPOST"], dimapost=r["DIMAPOST"], dimclrd=r["DIMCLRD"], dimclre=r["DIMCLRE"], dimclrt=r["DIMCLRT"],
                     dimupt=r["DIMUPT"], dimtfac=r["DIMTFAC"], dimgap=r["DIMGAP"])
            ds = doc.dimstyles.get(name) if name in doc.dimstyles else doc.dimstyles.new(name)
            for k, v in a.items():
                try:
                    ds.dxf.set(k, v)
                except (ezdxf.DXFError, ValueError, TypeError):
                    pass
            self.dimstyles[i] = ds.dxf.name

    def header(self) -> None:
        from app.interchange.dwgcodec import header as hcodec

        h = dict(self.info["header"])
        if "MENU" in h:
            h["MENUNAME"] = h.pop("MENU")
        if h.get("CELTYPE") in (256, 0x7FFF):
            h["CELTYPE"] = "BYLAYER"
        elif h.get("CELTYPE") in (255, 0x7FFE):
            h["CELTYPE"] = "BYBLOCK"
        tables = {"LAYER": self.layers, "STYLE": self.styles, "LTYPE": self.ltypes, "UCS": self.ucs, "DIMSTYLE": self.dimstyles}

        def name_of(v, table):
            if isinstance(v, str):
                return "ByLayer" if v == "BYLAYER" else "ByBlock" if v == "BYBLOCK" else v
            return tables.get(table, {}).get(v, "")

        for key, val in hcodec.dxf_values(h, name_of).items():
            if key in ("$INSUNITS", "$MEASUREMENT") or key == "$LTSCALE" and val <= 0:
                continue
            try:
                self.doc.header[key] = val
            except (ezdxf.DXFError, ValueError, TypeError, KeyError):
                continue
            for prefix, layout in (("$", self.doc.modelspace()), ("$P", self.doc.paperspace())):
                attr = key[len(prefix):].lower() if key.startswith(prefix) else ""
                if attr in ("extmin", "extmax", "limmin", "limmax"):
                    try:
                        layout.dxf.set(attr, val)
                    except (ezdxf.DXFError, ValueError, TypeError):
                        pass
        inches = h.get("LUNITS") in (3, 4)
        self.doc.header["$INSUNITS"] = 1 if inches else 0
        self.doc.header["$MEASUREMENT"] = 0
        self.units = "lunits" if inches else ""

    def attrs(self, e: dict) -> dict:
        a = {"layer": self.layers.get(e.get("layer"), "0")}
        col = e.get("color")
        if col is not None:
            a["color"] = col if 0 <= col <= 255 else 256
        lt = e.get("ltype")
        if lt is not None:
            if lt in self.ltypes:
                a["linetype"] = self.ltypes[lt]
            elif lt in (255, 0x7FFE):
                a["linetype"] = "ByBlock"
        if e.get("thickness"):
            a["thickness"] = e["thickness"]
        if e.get("extrusion") and tuple(e["extrusion"]) != (0.0, 0.0, 1.0):
            a["extrusion"] = e["extrusion"]
        return a

    def _block_names(self) -> None:
        used = set()
        for i, rec in enumerate(self.info["tables"]["block"]):
            if rec.get("bad") or rec["flag"] & 0x80 and not _clean(rec["name"]):
                continue
            ents = self.info["blocks"][i] if i < len(self.info["blocks"]) else []
            name = _clean(rec["name"])
            given = _clean(ents[0].get("name", "")) if ents and ents[0]["type"] == "BLOCK" else ""
            if given.startswith("*") and len(given) > 2:
                name = given
            elif name.startswith("*") and len(name) <= 2:
                name = "%s%d" % (name or "*U", i)
            self.blocks[i] = self._unique(name, used, "BLOCK%d" % i)

    def blocks_in(self) -> None:
        self._block_names()
        for i, name in self.blocks.items():
            ents = self.info["blocks"][i]
            rec = self.info["tables"]["block"][i]
            first = ents[0] if ents and ents[0]["type"] == "BLOCK" else {}
            base = first.get("base", (0.0, 0.0))
            try:
                blk = self.doc.blocks.new(name, base_point=(base[0], base[1], first.get("elevation", 0.0)))
            except (ezdxf.DXFError, ValueError):
                self.notes["Block %s could not be created" % name] += 1
                continue
            flags = (1 if name.startswith("*") else 0) | (2 if any(e["type"] == "ATTDEF" for e in ents) else 0)
            blk.block.dxf.flags = flags
            if rec["flag"] & 4 and self.lv >= 11:
                self.notes["External reference %s came in as an empty block" % name] += 1
            body = [e for e in ents if e["type"] not in ("BLOCK", "ENDBLK")]
            self.add_all(blk, body)

    def add_all(self, space, ents: list) -> None:
        i = 0
        n = len(ents)
        while i < n:
            e = ents[i]
            ty = e["type"]
            if ty == "INSERT":
                j = i + 1
                atts = []
                if e.get("attribs"):
                    while j < n and ents[j]["type"] == "ATTRIB":
                        atts.append(ents[j])
                        j += 1
                    if j < n and ents[j]["type"] == "SEQEND":
                        j += 1
                self.insert(space, e, atts)
                i = j
                continue
            if ty == "POLYLINE":
                j = i + 1
                verts = []
                while j < n and ents[j]["type"] == "VERTEX":
                    verts.append(ents[j])
                    j += 1
                if j < n and ents[j]["type"] == "SEQEND":
                    j += 1
                self.polyline(space, e, verts)
                i = j
                continue
            if ty in ("VERTEX", "SEQEND", "ATTRIB"):
                self.notes["A %s outside its polyline or block reference was left out" % ty] += 1
                i += 1
                continue
            target = self.doc.paperspace() if e.get("paper") and space is self.doc.modelspace() else space
            try:
                self.one(target, e)
            except (ezdxf.DXFError, ValueError, TypeError, KeyError, IndexError) as err:
                self.notes["A %s could not be placed (%s)" % (ty, str(err)[:40])] += 1
            i += 1

    def one(self, space, e: dict) -> None:
        ty = e["type"]
        a = self.attrs(e)
        z = e.get("elevation", 0.0)
        old = self.lv < 10
        if ty == "LINE":
            s, t = e["start"], e["end"]
            if old:
                s, t = (s[0], s[1], z), (t[0], t[1], z)
            space.add_line(s, t, dxfattribs=a)
        elif ty == "3DLINE":
            space.add_line(e["start"], e["end"], dxfattribs=a)
        elif ty == "POINT":
            p = e["location"]
            space.add_point((p[0], p[1], z) if old else p, dxfattribs=a)
        elif ty == "CIRCLE":
            space.add_circle((e["center"][0], e["center"][1], z), e["radius"], dxfattribs=a)
        elif ty == "ARC":
            space.add_arc((e["center"][0], e["center"][1], z), e["radius"], _deg(e["start_angle"]), _deg(e["end_angle"]), dxfattribs=a)
        elif ty in ("SOLID", "TRACE"):
            pts = [(p[0], p[1], z) for p in e["points"]]
            (space.add_solid if ty == "SOLID" else space.add_trace)(pts, dxfattribs=a)
        elif ty == "3DFACE":
            if e.get("invisible"):
                a["invisible_edges"] = e["invisible"]
            space.add_3dface(e["points"], dxfattribs=a)
        elif ty == "TEXT":
            space.add_text(e.get("text", ""), dxfattribs=self.text_attrs(e, a))
        elif ty == "ATTDEF":
            t = self.text_attrs(e, a)
            t.update(prompt=e.get("prompt", ""), flags=e.get("flags", 0) & 0x0F)
            space.add_attdef(_clean(e.get("tag", "")).replace(" ", "_") or "TAG", t.pop("insert"), e.get("text", ""), dxfattribs=t)
        elif ty == "DIMENSION":
            self.dimension(space, e, a)
        elif ty == "SHAPE":
            self.skipped["shapes"] += 1
            return
        elif ty == "VIEWPORT":
            self.skipped["paper space viewports"] += 1
            return
        else:
            self.skipped[ty.lower()] += 1
            return
        self.placed += 1

    def text_attrs(self, e: dict, a: dict) -> dict:
        z = e.get("elevation", 0.0)
        t = dict(a)
        t["insert"] = (e["insert"][0], e["insert"][1], z)
        t["height"] = e.get("height") or 1.0
        if e.get("rotation"):
            t["rotation"] = _deg(e["rotation"])
        if e.get("width"):
            t["width"] = e["width"]
        if e.get("oblique"):
            t["oblique"] = _deg(e["oblique"])
        style = self.styles.get(e.get("style", -1))
        if style:
            t["style"] = style
        if e.get("gen"):
            t["text_generation_flag"] = e["gen"] & 6
        if e.get("halign"):
            t["halign"] = e["halign"]
        if e.get("valign"):
            t["valign"] = e["valign"]
        if (e.get("halign") or e.get("valign")) and "align" in e:
            t["align_point"] = (e["align"][0], e["align"][1], z)
        return t

    def insert(self, space, e: dict, atts: list) -> None:
        name = self.blocks.get(e.get("block"))
        target = self.doc.paperspace() if e.get("paper") and space is self.doc.modelspace() else space
        if not name:
            self.notes["A block reference to a missing block was left out"] += 1
            return
        a = self.attrs(e)
        a.pop("thickness", None)
        for key, attr in (("xscale", "xscale"), ("yscale", "yscale"), ("zscale", "zscale")):
            if key in e:
                a[attr] = e[key]
        if e.get("rotation"):
            a["rotation"] = _deg(e["rotation"])
        if e.get("columns", 1) > 1 or e.get("rows", 1) > 1:
            a.update(column_count=max(1, e.get("columns", 1)), row_count=max(1, e.get("rows", 1)),
                     column_spacing=e.get("column_spacing", 0.0), row_spacing=e.get("row_spacing", 0.0))
        z = e.get("elevation", 0.0)
        try:
            ref = target.add_blockref(name, (e["insert"][0], e["insert"][1], z), dxfattribs=a)
        except (ezdxf.DXFError, ValueError, TypeError) as err:
            self.notes["A block reference could not be placed (%s)" % str(err)[:40]] += 1
            return
        self.placed += 1
        for att in atts:
            t = self.text_attrs(att, self.attrs(att))
            t["flags"] = att.get("flags", 0) & 0x0F
            try:
                ref.add_attrib(_clean(att.get("tag", "")).replace(" ", "_") or "TAG", att.get("text", ""), t.pop("insert"), dxfattribs=t)
            except (ezdxf.DXFError, ValueError, TypeError):
                self.notes["An attribute could not be placed"] += 1

    def polyline(self, space, e: dict, verts: list) -> None:
        target = self.doc.paperspace() if e.get("paper") and space is self.doc.modelspace() else space
        a = self.attrs(e)
        flags = e.get("flags", 0)
        z = e.get("elevation", 0.0)
        if e.get("start_width"):
            a["default_start_width"] = e["start_width"]
        if e.get("end_width"):
            a["default_end_width"] = e["end_width"]
        for key, attr in (("m_density", "m_smooth_density"), ("n_density", "n_smooth_density"), ("smooth", "smooth_type")):
            if e.get(key):
                a[attr] = e[key]

        def p3(v):
            loc = v.get("location", (0.0, 0.0))
            return (loc[0], loc[1], v.get("elevation", 0.0))

        try:
            if flags & 64:
                pl = target.add_polyface(dxfattribs=a)
                for v in verts:
                    va = {"flags": v.get("flags", 0)}
                    for k, idx in enumerate(v.get("vtx") or ()):
                        va["vtx%d" % k] = idx
                    pl.append_vertex(p3(v), dxfattribs=va)
                pl.dxf.m_count = sum(1 for v in verts if v.get("flags", 0) & 64)
                pl.dxf.n_count = sum(1 for v in verts if not v.get("flags", 0) & 64)
            elif flags & 16:
                m, n = max(1, e.get("m", 1)), max(1, e.get("n", 1))
                if m * n != len(verts):
                    raise ValueError("mesh size does not match its vertices")
                pl = target.add_polymesh(size=(m, n), dxfattribs=a)
                pl.dxf.flags = flags
                for k, v in enumerate(verts):
                    pl.set_mesh_vertex((k // n, k % n), p3(v))
            elif flags & 8:
                pl = target.add_polyline3d([], dxfattribs=a)
                pl.dxf.flags = flags
                for v in verts:
                    pl.append_vertex(p3(v), dxfattribs={"flags": v.get("flags", 0) | 32})
            else:
                a["elevation"] = (0.0, 0.0, z)
                pl = target.add_polyline2d([], dxfattribs=a)
                pl.dxf.flags = flags
                for v in verts:
                    loc = v.get("location", (0.0, 0.0))
                    va = {"flags": v.get("flags", 0)}
                    for key, attr in (("bulge", "bulge"), ("start_width", "start_width"), ("end_width", "end_width")):
                        if v.get(key):
                            va[attr] = v[key]
                    if v.get("tangent"):
                        va["tangent"] = _deg(v["tangent"])
                    pl.append_vertex((loc[0], loc[1], z), dxfattribs=va)
        except (ezdxf.DXFError, ValueError, TypeError, IndexError) as err:
            self.notes["A polyline could not be placed (%s)" % str(err)[:40]] += 1
            return
        self.placed += 1

    def dimension(self, space, e: dict, a: dict) -> None:
        z = e.get("elevation", 0.0)
        block = self.blocks.get(e.get("block"))
        if not block:
            self.skipped["dimensions without their block"] += 1
            return
        tp = e.get("text_point", (0.0, 0.0))
        a.update(geometry=block, defpoint=e.get("defpoint", (0, 0, 0)), text_midpoint=(tp[0], tp[1], z), dimtype=e.get("dimtype", 0),
                 dimstyle=self.dimstyles.get(e.get("dimstyle"), "Standard"))
        if "text" in e:
            a["text"] = e["text"]
        if "clone_point" in e:
            a["insert"] = (e["clone_point"][0], e["clone_point"][1], z)
        for key in ("defpoint2", "defpoint3", "defpoint4"):
            if key in e:
                a[key] = e[key]
        if "defpoint5" in e:
            p = e["defpoint5"]
            a["defpoint5"] = (p[0], p[1], p[2] if len(p) > 2 else z)
        if "leader" in e:
            a["leader_length"] = e["leader"]
        if e.get("angle"):
            a["angle"] = _deg(e["angle"])
        if e.get("text_rotation"):
            a["text_rotation"] = _deg(e["text_rotation"])
        space.new_entity("DIMENSION", a)

    def run(self):
        self.header()
        self.blocks_in()
        self.add_all(self.doc.modelspace(), self.info["entities"])
        return self.doc


def build(info: dict):
    b = Builder(info)
    doc = b.run()
    lines = [msg if n == 1 else "%s (%d times)" % (msg, n) for msg, n in b.notes.items()]
    return doc, {"placed": b.placed, "skipped": dict(b.skipped), "layers": len(b.layers), "blocks": len(b.blocks), "notes": lines, "units": b.units}


def to_dxf(path: str, out: str) -> dict:
    info = read(path)
    try:
        doc, stats = build(info)
        doc.saveas(out)
    except (ValueError, TypeError, KeyError, AssertionError, ezdxf.DXFError) as err:
        raise DwgOldUnsupported("The DWG could not be turned into a drawing (%s)." % str(err)[:60])
    stats["version"] = info["tag"]
    stats["release"] = info["release"]
    stats["unreadable"] = info["unreadable"]
    return stats
