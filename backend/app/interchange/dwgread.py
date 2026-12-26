import math
import struct

from app.interchange.dxfcommon import _u_escapes
from app.interchange.errors import InterchangeError

VERSIONS = {b"AC1012": 13, b"AC1014": 14, b"AC1015": 2000, b"AC1018": 2004, b"AC1021": 2007, b"AC1024": 2010, b"AC1027": 2013, b"AC1032": 2018}
READS = (13, 14, 2000, 2004, 2007, 2010, 2013, 2018)
OBJECTS_MAX = 2_000_000


class DwgUnsupported(InterchangeError):
    def __init__(self, message: str):
        super().__init__(message, "dwgnative")


class Bits:
    codec = "cp1252"

    def __init__(self, data, bit: int = 0, end: int | None = None, ver: int = 2000):
        self.d = data
        self.p = bit
        self.end = len(data) * 8 if end is None else end
        self.ver = ver
        self.text = None

    def b(self) -> int:
        p = self.p
        if p >= self.end:
            raise IndexError("read past the end of the object")
        self.p = p + 1
        return (self.d[p >> 3] >> (7 - (p & 7))) & 1

    def bits(self, n: int) -> int:
        if n <= 0:
            return 0
        p = self.p
        e = p + n
        a = p >> 3
        z = (e + 7) >> 3
        s = self.d[a:z]
        if e > self.end or len(s) != z - a:
            raise IndexError("read past the end of the object")
        self.p = e
        return (int.from_bytes(s, "big") >> ((z << 3) - e)) & ((1 << n) - 1)

    def rc(self) -> int:
        p = self.p
        if p + 8 > self.end:
            raise IndexError("read past the end of the object")
        a = p >> 3
        k = p & 7
        v = self.d[a] if not k else (((self.d[a] << 8) | self.d[a + 1]) >> (8 - k)) & 0xFF
        self.p = p + 8
        return v

    def raw(self, n: int) -> bytes:
        if n <= 0:
            return b""
        p = self.p
        if p & 7:
            return self.bits(8 * n).to_bytes(n, "big")
        if p + 8 * n > self.end:
            raise IndexError("read past the end of the object")
        self.p = p + 8 * n
        return bytes(self.d[p >> 3:(p >> 3) + n])

    def rs(self) -> int:
        return struct.unpack("<h", self.raw(2))[0]

    def rl(self) -> int:
        return struct.unpack("<i", self.raw(4))[0]

    def rd(self) -> float:
        return struct.unpack("<d", self.raw(8))[0]

    def bb(self) -> int:
        return self.bits(2)

    def b3(self) -> int:
        v = 0
        for _ in range(3):
            bit = self.b()
            v = (v << 1) | bit
            if not bit:
                break
        return v

    def bs(self) -> int:
        c = self.bb()
        return self.rs() if c == 0 else self.rc() if c == 1 else 0 if c == 2 else 256

    def bl(self) -> int:
        c = self.bb()
        return self.rl() if c == 0 else self.rc() if c == 1 else 0

    def bll(self) -> int:
        n = self.bits(3)
        return int.from_bytes(self.raw(n), "little") if n else 0

    def bd(self) -> float:
        c = self.bb()
        return self.rd() if c == 0 else 1.0 if c == 1 else 0.0

    def dd(self, default: float) -> float:
        c = self.bb()
        if c == 0:
            return default
        if c == 3:
            return self.rd()
        raw = bytearray(struct.pack("<d", default))
        if c == 1:
            raw[0:4] = self.raw(4)
        else:
            raw[4:6] = self.raw(2)
            raw[0:4] = self.raw(4)
        return struct.unpack("<d", bytes(raw))[0]

    def p2(self) -> tuple:
        return (self.rd(), self.rd())

    def b3d(self) -> tuple:
        return (self.bd(), self.bd(), self.bd())

    def be(self) -> tuple:
        if self.ver >= 2000 and self.b():
            return (0.0, 0.0, 1.0)
        return self.b3d()

    def bt(self) -> float:
        if self.ver >= 2000 and self.b():
            return 0.0
        return self.bd()

    def ot(self) -> int:
        if self.ver < 2010:
            return self.bs()
        c = self.bb()
        if c == 0:
            return self.rc()
        if c == 1:
            return self.rc() + 0x1F0
        return struct.unpack("<H", self.raw(2))[0]

    def h(self, ref: int = 0) -> int:
        code = self.bits(4)
        n = self.bits(4)
        off = int.from_bytes(self.raw(n), "big") if n else 0
        if code == 6:
            return ref + 1
        if code == 8:
            return ref - 1
        if code == 0xA:
            return ref + off
        if code == 0xC:
            return ref - off
        return off

    def tv(self) -> str:
        if self.text is not None:
            return self.text.tu()
        n = self.bs()
        return self.raw(max(0, n)).split(b"\0", 1)[0].decode(self.codec, "replace") if n > 0 else ""

    def tu(self) -> str:
        n = self.bs()
        return self.raw(2 * max(0, n)).decode("utf-16-le", "replace").split("\0", 1)[0] if n > 0 else ""

    def cmc(self) -> dict:
        idx = self.bs()
        if self.ver < 2004:
            return {"aci": idx}
        rgb = self.bl() & 0xFFFFFFFF
        flag = self.rc()
        out = {"aci": idx}
        kind = rgb >> 24
        if kind == 0xC3:
            out["aci"] = rgb & 0xFF
        elif kind == 0xC2:
            out["true"] = rgb & 0xFFFFFF
        elif kind == 0xC1:
            out["aci"] = 0
        elif kind == 0xC0:
            out["aci"] = 256
        if flag & 1:
            self.tv()
        if flag & 2:
            self.tv()
        return out

    def enc(self) -> dict:
        v = self.bs()
        if self.ver < 2004:
            return {"aci": v}
        out = {"aci": v & 0x1FF, "book": bool(v & 0x4000)}
        if v & 0x8000 and not v & 0x4000:
            rgb = self.bl() & 0xFFFFFFFF
            kind = rgb >> 24
            if kind == 0xC3:
                out["aci"] = rgb & 0xFF
            elif kind == 0xC0:
                out["aci"] = 256
            elif kind == 0xC1:
                out["aci"] = 0
            elif kind == 0xC2:
                out["true"] = rgb & 0xFFFFFF
        if v & 0x2000:
            self.bl()
        return out


def modular_char(buf, pos: int, signed: bool = True) -> tuple:
    v = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        if b & 0x80:
            v |= (b & 0x7F) << shift
            shift += 7
            continue
        if signed and b & 0x40:
            v |= (b & 0x3F) << shift
            return -v, pos
        v |= (b & 0x7F) << shift
        return v, pos


def modular_short(buf, pos: int) -> tuple:
    v = 0
    shift = 0
    while True:
        s = buf[pos] | (buf[pos + 1] << 8)
        pos += 2
        if s & 0x8000:
            v |= (s & 0x7FFF) << shift
            shift += 15
            continue
        return v | (s << shift), pos


def magic(n: int) -> bytes:
    seed = 1
    out = bytearray()
    for _ in range(n):
        seed = (seed * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        out.append((seed >> 16) & 0xFF)
    return bytes(out)


def decompress(src: bytes, size: int) -> bytes:
    out = bytearray()
    i = 0
    n = len(src)

    def literal_length() -> int:
        nonlocal i
        b = src[i]
        if b & 0xF0:
            return 0
        i += 1
        if b:
            return b + 3
        total = 0x0F
        while True:
            b = src[i]
            i += 1
            if b:
                return total + b + 3
            total += 0xFF

    def long_offset() -> int:
        nonlocal i
        b = src[i]
        i += 1
        if b:
            return b
        total = 0xFF
        while True:
            b = src[i]
            i += 1
            if b:
                return total + b
            total += 0xFF

    def two_byte() -> tuple:
        nonlocal i
        first = src[i]
        off = (first >> 2) | (src[i + 1] << 6)
        i += 2
        return off, first & 3

    lit = literal_length()
    out += src[i:i + lit]
    i += lit
    while i < n and len(out) < size:
        op = src[i]
        i += 1
        if op == 0x11:
            break
        if op < 0x10:
            raise DwgUnsupported("A compressed DWG section is damaged.")
        if op == 0x10:
            count = long_offset() + 9
            off, lit = two_byte()
            off += 0x3FFF
        elif op < 0x20:
            count = (op & 7) + 2 if op & 7 else long_offset() + 9
            off, lit = two_byte()
            off += 0x3FFF + ((op & 8) << 11)
        elif op == 0x20:
            count = long_offset() + 0x21
            off, lit = two_byte()
        elif op < 0x40:
            count = op - 0x1E
            off, lit = two_byte()
        else:
            count = ((op & 0xF0) >> 4) - 1
            op2 = src[i]
            i += 1
            off = (op2 << 2) | ((op & 0x0C) >> 2)
            lit = op & 3
        if lit == 0 and op < 0x40 or (op >= 0x40 and (op & 3) == 0):
            lit = literal_length()
        start = len(out) - off - 1
        if start < 0 or len(out) + count > size + 0x10000:
            raise DwgUnsupported("A compressed DWG section is damaged.")
        if off + 1 >= count:
            out += out[start:start + count]
        else:
            part = out[start:]
            out += (part * (count // len(part) + 1))[:count]
        if lit:
            out += src[i:i + lit]
            i += lit
    return bytes(out[:size])


class Container:
    def __init__(self, raw: bytes):
        self.raw = raw
        tag = raw[:6]
        if tag not in VERSIONS:
            if tag[:2] == b"AC" and tag[2:6].isdigit():
                raise DwgUnsupported("This DWG is version %s, which the built-in reader does not open." % tag.decode("ascii", "replace"))
            raise InterchangeError("This is not a DWG file.", "notdwg")
        self.ver = VERSIONS[tag]
        if self.ver not in READS:
            raise DwgUnsupported("DWG 2007 files are not opened by the built-in reader yet.")
        self.maint = raw[0x0B]
        self.codepage = struct.unpack_from("<H", raw, 0x13)[0]
        self.codec = text_codec(self.codepage)
        if self.ver <= 2000:
            self._r2000()
        elif self.ver == 2007:
            self._r2007()
        else:
            self._r2004()

    def _r2007(self) -> None:
        from app.interchange.dwgcodec import r2007

        try:
            f = r2007.File2007(self.raw)
        except (r2007.RSError, r2007.CompressError) as err:
            raise DwgUnsupported("The DWG 2007 file could not be decoded (%s)." % str(err)[:60])
        self.file2007 = f
        if any(s.encryption for s in f.sections.values() if s.name in ("AcDb:AcDbObjects", "AcDb:Header", "AcDb:Classes", "AcDb:Handles")):
            raise DwgUnsupported("This DWG is password protected.")
        self.sections = {}
        self.objects = f.section("AcDb:AcDbObjects")
        self.base = 0
        self.classes = f.section("AcDb:Classes")
        self.handles = f.section("AcDb:Handles")
        self.template = f.section("AcDb:Template") if "AcDb:Template" in f.sections else b""
        self.header = f.section("AcDb:Header") if "AcDb:Header" in f.sections else b""

    def _r2000(self) -> None:
        raw = self.raw
        n = struct.unpack_from("<i", raw, 0x15)[0]
        rec = {}
        for k in range(min(n, 8)):
            num, seek, size = struct.unpack_from("<Bii", raw, 0x19 + 9 * k)
            rec[num] = (seek, size)
        self.objects = raw
        self.base = 0
        self.template = raw[rec[4][0]:rec[4][0] + rec[4][1]] if 4 in rec and 0 < rec[4][1] < 4096 else b""
        self.header = raw[rec[0][0]:rec[0][0] + rec[0][1]] if 0 in rec else b""
        seek, size = rec[1]
        self.classes = raw[seek + 16:seek + size]
        seek, size = rec[2]
        if seek + size > len(raw):
            raise DwgUnsupported("The DWG file is incomplete: it ends before the list of its objects. Get the whole file again.")
        self.handles = raw[seek:seek + size]

    def _r2004(self) -> None:
        raw = self.raw
        hdr = bytes(a ^ b for a, b in zip(raw[0x80:0x80 + 0x6C], magic(0x6C)))
        if not hdr.startswith(b"AcFssFcAJMB"):
            raise DwgUnsupported("The DWG file header could not be decoded.")
        map_addr = struct.unpack_from("<Q", hdr, 0x54)[0] + 0x100
        map_id = struct.unpack_from("<I", hdr, 0x5C)[0]
        pages = self._system(map_addr)
        addr = 0x100
        where = {}
        p = 0
        while p + 8 <= len(pages):
            num, size = struct.unpack_from("<ii", pages, p)
            p += 8
            if num < 0:
                p += 16
            else:
                where[num] = addr
            addr += size
        smap = self._system(where[map_id])
        count = struct.unpack_from("<I", smap, 0)[0]
        p = 20
        self.sections = {}
        for _ in range(count):
            size, npages, maxsize, _u, comp, sid, enc = struct.unpack_from("<QIIIIII", smap, p)
            name = smap[p + 32:p + 96].split(b"\0", 1)[0].decode("ascii", "replace")
            p += 96
            refs = []
            for _ in range(npages):
                pnum, dsize, start = struct.unpack_from("<IIQ", smap, p)
                p += 16
                refs.append((pnum, dsize, start))
            self.sections[name] = (size, maxsize, comp, enc, refs)
        self.where = where
        self.objects = self.section("AcDb:AcDbObjects")
        self.base = 0
        self.classes = self.section("AcDb:Classes")
        self.handles = self.section("AcDb:Handles")
        self.template = self.section("AcDb:Template") if "AcDb:Template" in self.sections else b""
        self.header = self.section("AcDb:Header") if "AcDb:Header" in self.sections else b""

    def measurement(self) -> int | None:
        t = self.template
        if len(t) < 4:
            return None
        n = struct.unpack_from("<H", t, 0)[0] * (2 if self.ver >= 2007 else 1)
        if 2 + n + 2 > len(t):
            return None
        m = struct.unpack_from("<H", t, 2 + n)[0]
        return m if m in (0, 1) else None

    def _system(self, addr: int) -> bytes:
        kind, dsize, csize, ctype, _sum = struct.unpack_from("<IIIII", self.raw, addr)
        data = self.raw[addr + 20:addr + 20 + csize]
        return decompress(data, dsize) if ctype == 2 else data[:dsize]

    def section(self, name: str) -> bytes:
        if name not in self.sections:
            raise DwgUnsupported("The DWG file has no %s section." % name)
        size, maxsize, comp, enc, refs = self.sections[name]
        if enc == 1:
            raise DwgUnsupported("This DWG is password protected.")
        out = bytearray(size)
        for pnum, dsize, start in refs:
            addr = self.where[pnum]
            mask = (0x4164536B ^ addr) & 0xFFFFFFFF
            head = bytes(b ^ ((mask >> (8 * (k & 3))) & 0xFF) for k, b in enumerate(self.raw[addr:addr + 32]))
            plen = struct.unpack_from("<I", head, 8)[0]
            body = self.raw[addr + 32:addr + 32 + plen]
            chunk = decompress(body, maxsize) if comp == 2 else body[:maxsize]
            take = min(maxsize, size - start)
            out[start:start + take] = chunk[:take]
        return bytes(out)


HEADER = (
    (2013, "bll"), (0, "bd4"), (0, "tv4"), (0, "bl2"), (-2000, "h"), (0, "b9"), (2004, "b"), (0, "b4"), (0, "b2"), (0, "b3"), (0, "b2"), (0, "bs"),
    (0, "bs5"), (0, "bs"), (0, "bs"), (2004, "bl3"), (0, "bs19"), (0, "LTSCALE"), (0, "bd20"), (-2004, "tv"), (0, "bl4"), (2004, "bl3"), (0, "bl4"),
    (0, "cmc"), (0, "HANDSEED"), (0, "h3"), (2007, "h"), (0, "h2"), (0, "bd"),
    (0, "p3"), (0, "PEXTMIN"), (0, "PEXTMAX"), (0, "rd4"), (0, "bd"), (0, "p3"), (0, "p3"), (0, "p3"), (0, "h2"), (0, "bs"), (0, "h"), (0, "p3x6"),
    (0, "p3"), (0, "EXTMIN"), (0, "EXTMAX"), (0, "rd4"), (0, "bd"), (0, "p3"), (0, "p3"), (0, "p3"), (0, "h2"), (0, "bs"), (0, "h"), (0, "p3x6"),
    (0, "tv2"), (0, "bd9"), (2007, "bd2"), (2007, "bs"), (2007, "cmc"), (0, "b6"), (0, "bs3"), (2007, "bs"), (0, "bd8"), (0, "bd"), (0, "b"), (0, "bs"),
    (0, "b4"), (0, "cmc3"), (0, "bs11"), (0, "b2"), (0, "bs4"), (0, "b"), (0, "bs"), (2007, "b"), (2010, "b"), (2010, "bd"), (2010, "tv"), (2010, "bd"),
    (2010, "tv"), (0, "h5"), (2007, "h3"), (0, "bs2"), (0, "h9"), (-2000, "h"), (0, "h3"), (0, "bs2"), (0, "tv2"), (0, "h3"), (2004, "h2"), (2007, "h"),
    (2013, "h"), (0, "bl"), (0, "INSUNITS"),
)


class _NoText:
    p = 0

    def tu(self) -> str:
        return ""


def read_header(c: "Container") -> dict:
    ver = c.ver
    buf = c.header
    if len(buf) < 24 or ver < 2000:
        return {}
    start = 16 + 4
    if ver >= 2010:
        start += 8
    elif ver == 2007:
        start += 4
    r = Bits(buf, start * 8, None, ver)
    if ver >= 2007:
        r.text = _NoText()
    out = {}
    try:
        for since, step in HEADER:
            if since > 0 and ver < since or since < 0 and ver > -since:
                continue
            kind = step.rstrip("0123456789x")
            n = int(step[len(kind):].replace("x", "") or 1) if step[len(kind):] else 1
            if step == "LTSCALE":
                out["ltscale"] = r.bd()
            elif step in ("PEXTMIN", "PEXTMAX", "EXTMIN", "EXTMAX"):
                out[step.lower()] = r.b3d()
            elif step == "INSUNITS":
                out["insunits"] = r.bs()
            elif step == "HANDSEED":
                code = r.bits(4)
                r.raw(r.bits(4))
                if code:
                    raise ValueError("bad handle seed")
            elif kind == "h":
                if ver < 2007:
                    for _ in range(n):
                        r.h()
            elif kind == "tv":
                for _ in range(n):
                    r.tv()
            elif kind == "p":
                for _ in range(int(step[2:].replace("x", "") or 1) if "x" in step else 1):
                    r.b3d()
            else:
                fn = {"b": r.b, "bs": r.bs, "bl": r.bl, "bll": r.bll, "bd": r.bd, "rd": r.rd, "cmc": r.cmc}[kind]
                for _ in range(n):
                    fn()
    except (IndexError, struct.error, ValueError):
        return out
    return out


def object_map(buf: bytes) -> list:
    out = []
    pos = 0
    while pos + 2 <= len(buf):
        size = (buf[pos] << 8) | buf[pos + 1]
        if size <= 2:
            break
        end = pos + size
        q = pos + 2
        last_h = 0
        last_loc = 0
        while q < end:
            dh, q = modular_char(buf, q, False)
            dl, q = modular_char(buf, q, True)
            last_h += dh
            last_loc += dl
            out.append((last_h, last_loc))
        pos = end + 2
    return out


def read_classes(c: Container) -> dict:
    buf = c.classes
    ver = c.ver
    out = {}
    try:
        start = 0
        if ver >= 2004:
            start = 16
        size = struct.unpack_from("<i", buf, start)[0]
        start += 4
        if ver >= 2010 and c.maint > 3 or ver >= 2018:
            start += 4
        if ver >= 2007:
            bitsize = struct.unpack_from("<i", buf, start)[0]
            r = Bits(buf, (start + 4) * 8, start * 8 + bitsize, ver)
            text_end = start * 8 + bitsize - 1
            r.text = _string_stream(buf, text_end, ver)
            r.bs()
            r.rc()
            r.rc()
            r.b()
        else:
            r = Bits(buf, start * 8, (start + size) * 8, ver)
            if ver >= 2004:
                r.bs()
                r.rc()
                r.rc()
                r.b()
        limit = r.end - 8
        while r.p < limit:
            num = r.bs()
            flags = r.bs()
            app = r.tv()
            cpp = r.tv()
            dxf = r.tv()
            r.b()
            item = r.bs()
            if ver >= 2004:
                for _ in range(5):
                    r.bl()
            if num < 500 or not dxf:
                break
            out[num] = {"dxf": dxf, "cpp": cpp, "app": app, "flags": flags, "entity": item == 0x1F2}
    except (IndexError, struct.error):
        pass
    return out


def _string_stream(buf, endbit: int, ver: int):
    r = Bits(buf, 0, None, ver)
    r.p = endbit
    if not r.b():
        return None
    p = endbit - 16
    r.p = p
    size = struct.unpack("<H", r.raw(2))[0]
    if size & 0x8000:
        p -= 16
        r.p = p
        hi = struct.unpack("<H", r.raw(2))[0]
        size = (size & 0x7FFF) | (hi << 15)
    start = p - size
    s = Bits(buf, start, p, ver)
    return s


FIXED = {1: "TEXT", 2: "ATTRIB", 3: "ATTDEF", 4: "BLOCK", 5: "ENDBLK", 6: "SEQEND", 7: "INSERT", 8: "MINSERT", 10: "VERTEX_2D", 11: "VERTEX_3D", 12: "VERTEX_MESH", 13: "VERTEX_PFACE", 14: "VERTEX_PFACE_FACE",
         15: "POLYLINE_2D", 16: "POLYLINE_3D", 17: "ARC", 18: "CIRCLE", 19: "LINE", 20: "DIMENSION", 21: "DIMENSION", 22: "DIMENSION", 23: "DIMENSION",
         24: "DIMENSION", 25: "DIMENSION", 26: "DIMENSION", 27: "POINT", 28: "3DFACE", 29: "POLYFACE", 30: "POLYMESH", 31: "SOLID", 33: "SHAPE", 32: "TRACE", 34: "VIEWPORT", 35: "ELLIPSE", 36: "SPLINE",
         37: "REGION", 38: "3DSOLID", 39: "BODY", 40: "RAY", 41: "XLINE", 42: "DICTIONARY", 43: "OLEFRAME", 44: "MTEXT", 45: "LEADER", 46: "TOLERANCE", 47: "MLINE",
         48: "BLOCK_CONTROL", 49: "BLOCK_HEADER", 50: "LAYER_CONTROL", 51: "LAYER", 53: "STYLE", 57: "LTYPE", 74: "OLE2FRAME", 77: "LWPOLYLINE", 78: "HATCH", 82: "LAYOUT"}
ENTITIES = {1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 43, 44, 45, 46, 47, 74, 77, 78}


class Obj:
    __slots__ = ("handle", "type", "name", "data", "hdl", "owner", "entmode", "layer", "color", "ltype", "fields", "refs", "invisible")

    def __init__(self):
        self.owner = 0
        self.entmode = 0
        self.layer = 0
        self.color = {"aci": 256}
        self.fields = {}
        self.refs = []
        self.invisible = False
        self.ltype = None


def parse_object(c: Container, loc: int, classes: dict) -> Obj | None:
    buf = c.objects
    ver = c.ver
    size, pos = modular_short(buf, loc)
    hbits = 0
    if ver >= 2010:
        hbits, pos = modular_char(buf, pos, False)
    data = buf[pos:pos + size]
    r = Bits(data, 0, size * 8, ver)
    r.codec = c.codec
    o = Obj()
    o.type = r.ot()
    if 2000 <= ver < 2010:
        endbit = r.rl()
    elif ver >= 2010:
        endbit = size * 8 - hbits
    else:
        endbit = 0
    o.handle = r.h()
    name = FIXED.get(o.type)
    entity = o.type in ENTITIES
    if name is None and o.type >= 500:
        cls = classes.get(o.type)
        name = cls["dxf"] if cls else "CLASS_%d" % o.type
        entity = bool(cls and cls["entity"])
    o.name = name or "TYPE_%d" % o.type
    while True:
        n = r.bs()
        if n <= 0:
            break
        r.h()
        r.p += n * 8
    if ver >= 2007:
        r.text = _string_stream(data, endbit - 1, ver)
        r.end = endbit
    hs = Bits(data, endbit, size * 8, ver)
    o.hdl = hs
    if entity:
        if r.b():
            gsize = r.rl() if ver < 2010 else r.bll()
            if 0 < gsize < 50_000_000:
                o.fields["graphics"] = r.raw(gsize)
            else:
                r.p += gsize * 8
        if ver < 2000:
            hs = _legacy_entity(o, r, data, size)
            o.data = r
            try:
                DECODE.get(o.name, _none)(o, r, hs)
            except (IndexError, struct.error, OverflowError, ValueError):
                o.fields["broken"] = True
            return o
        o.entmode = r.bb()
        nreact = r.bl()
        xmissing = r.b() if ver >= 2004 else 0
        if ver >= 2013:
            r.b()
        nolinks = r.b() if ver < 2004 else 1
        col = r.enc()
        o.color = col
        r.bd()
        ltf = r.bb()
        psf = r.bb()
        matf = 0
        vs = 0
        if ver >= 2007:
            matf = r.bb()
            r.rc()
        if ver >= 2010:
            vs = r.b() + r.b() + r.b()
        o.invisible = bool(r.bs() & 1)
        r.rc()
        try:
            if o.entmode == 0:
                o.owner = hs.h(o.handle)
            for _ in range(max(0, nreact)):
                hs.h(o.handle)
            if not xmissing:
                hs.h(o.handle)
            if ver < 2004 and not nolinks:
                hs.h(o.handle)
                hs.h(o.handle)
            if ver >= 2004 and col.get("book"):
                hs.h(o.handle)
            o.layer = hs.h(o.handle)
            o.ltype = {1: "BYBLOCK", 2: "CONTINUOUS"}.get(ltf)
            if ltf == 3:
                o.ltype = hs.h(o.handle)
            if matf == 3:
                hs.h(o.handle)
            if psf == 3:
                hs.h(o.handle)
            for _ in range(vs):
                hs.h(o.handle)
        except IndexError:
            pass
    else:
        if ver < 2000:
            hs = Bits(data, r.rl(), size * 8, ver)
            o.hdl = hs
        nreact = r.bl()
        xmissing = r.b() if ver >= 2004 else 0
        if ver >= 2013:
            r.b()
        try:
            o.owner = hs.h(o.handle)
            for _ in range(max(0, nreact)):
                hs.h(o.handle)
            if not xmissing:
                hs.h(o.handle)
        except IndexError:
            pass
    o.data = r
    try:
        DECODE.get(o.name, _none)(o, r, hs)
    except (IndexError, struct.error, OverflowError, ValueError):
        o.fields["broken"] = True
    return o


def _legacy_entity(o, r, data, size: int):
    hs = Bits(data, r.rl(), size * 8, r.ver)
    o.hdl = hs
    o.entmode = r.bb()
    nreact = r.bl()
    bylayer_lt = r.b()
    nolinks = r.b()
    o.color = {"aci": r.bs()}
    r.bd()
    o.invisible = bool(r.bs() & 1)
    try:
        if o.entmode == 0:
            o.owner = hs.h(o.handle)
        for _ in range(max(0, nreact)):
            hs.h(o.handle)
        hs.h(o.handle)
        o.layer = hs.h(o.handle)
        if not bylayer_lt:
            o.ltype = hs.h(o.handle)
        if not nolinks:
            hs.h(o.handle)
            hs.h(o.handle)
    except IndexError:
        pass
    return hs


def _none(o, r, hs):
    return None


def _text(o, r, hs):
    if r.ver < 2000:
        elev = r.bd()
        ins = r.p2()
        al = r.p2()
        ext = r.b3d()
        r.bd()
        obl, rot, hgt, wid = r.bd(), r.bd(), r.bd(), r.bd()
        txt = r.tv()
        gen, ha, va = r.bs(), r.bs(), r.bs()
        o.fields.update(insert=(ins[0], ins[1], elev), align=(al[0], al[1], elev), extrusion=ext, oblique=math.degrees(obl), rotation=math.degrees(rot), height=hgt,
                        width=wid, text=txt, gen=gen, halign=ha, valign=va)
        _style_ref(o, hs)
        return
    f = r.rc()
    elev = 0.0 if f & 1 else r.rd()
    ins = r.p2()
    al = ins if f & 2 else (r.dd(ins[0]), r.dd(ins[1]))
    ext = r.be()
    r.bt()
    obl = 0.0 if f & 4 else r.rd()
    rot = 0.0 if f & 8 else r.rd()
    hgt = r.rd()
    wid = 1.0 if f & 0x10 else r.rd()
    txt = r.tv()
    gen = 0 if f & 0x20 else r.bs()
    ha = 0 if f & 0x40 else r.bs()
    va = 0 if f & 0x80 else r.bs()
    o.fields.update(insert=(ins[0], ins[1], elev), align=(al[0], al[1], elev), extrusion=ext, oblique=math.degrees(obl), rotation=math.degrees(rot), height=hgt,
                    width=wid, text=txt, gen=gen, halign=ha, valign=va)
    if f & 2 and (ha or va):
        o.fields["unaligned"] = True
    _style_ref(o, hs)


def _style_ref(o, hs) -> None:
    try:
        o.fields["style"] = hs.h(o.handle)
    except IndexError:
        pass


def _attrib(o, r, hs):
    _text(o, r, hs)
    if r.ver >= 2010:
        r.rc()
    if r.ver >= 2018 and r.rc() in (2, 4):
        o.fields["multiline"] = True
        o.fields["mtext"] = _embedded_mtext(r)
        n = r.bs()
        if n > 0:
            r.raw(n)
            r.bs()
    o.fields["tag"] = r.tv()
    r.bs()
    o.fields["flags"] = r.rc()
    if r.ver >= 2007:
        r.b()
    if o.name == "ATTDEF":
        if r.ver >= 2010:
            r.rc()
        o.fields["prompt"] = r.tv()


def _embedded_mtext(r) -> dict:
    r.bb()
    r.bl()
    r.b()
    r.b()
    col = r.enc()
    r.bd()
    r.bb()
    r.bb()
    r.bb()
    r.rc()
    r.bits(3)
    r.bs()
    r.rc()
    ins, ext, xdir = r.b3d(), r.b3d(), r.b3d()
    width = r.bd()
    r.bd()
    hgt = r.bd()
    att = r.bs()
    r.bs()
    r.bd()
    r.bd()
    out = {"color": col, "insert": ins, "extrusion": ext, "xdir": xdir, "width": width, "height": hgt, "attach": att, "text": r.tv()}
    r.bs()
    out["ls_factor"] = r.bd()
    r.b()
    bg = r.bl()
    if bg & 0x11:
        r.bd()
        r.cmc()
        r.bl()
    if r.b():
        r.bs()
        r.b()
        r.bl()
        r.b3d()
        r.b3d()
        for _ in range(4):
            r.bd()
        ct = r.bs()
        if ct:
            n = r.bl()
            r.bd()
            r.bd()
            auto = r.b()
            r.b()
            if not auto and ct == 2:
                for _ in range(n):
                    r.bd()
    return out


def _shape(o, r, hs):
    o.fields.update(insert=r.b3d(), size=r.bd(), rotation=math.degrees(r.bd()), width=r.bd(), oblique=math.degrees(r.bd()), thickness=r.bd(),
                    number=r.bs() & 0xFFFF, extrusion=r.b3d())
    _style_ref(o, hs)


def _block(o, r, hs):
    o.fields["name"] = r.tv()


def _insert(o, r, hs):
    ins = r.b3d()
    f = -1 if r.ver < 2000 else r.bb()
    if f == -1:
        sc = (r.bd(), r.bd(), r.bd())
    elif f == 3:
        sc = (1.0, 1.0, 1.0)
    elif f == 1:
        sc = (1.0, r.dd(1.0), r.dd(1.0))
    elif f == 2:
        x = r.rd()
        sc = (x, x, x)
    else:
        x = r.rd()
        sc = (x, r.dd(x), r.dd(x))
    rot = r.bd()
    ext = r.b3d()
    o.fields.update(insert=ins, scale=sc, rotation=math.degrees(rot), extrusion=ext)
    if o.name == "MINSERT":
        has = r.b()
        if o.data.ver >= 2004 and has:
            r.bl()
        o.fields.update(cols=r.bs(), rows=r.bs(), colsp=r.bd(), rowsp=r.bd())
    o.fields["block"] = hs.h(o.handle)


def _arc(o, r, hs):
    c = r.b3d()
    rad = r.bd()
    r.bt()
    ext = r.be()
    a0 = r.bd()
    a1 = r.bd()
    o.fields.update(center=c, radius=rad, extrusion=ext, start=math.degrees(a0), end=math.degrees(a1))


def _circle(o, r, hs):
    c = r.b3d()
    rad = r.bd()
    r.bt()
    o.fields.update(center=c, radius=rad, extrusion=r.be())


def _line(o, r, hs):
    if r.ver < 2000:
        a, b = r.b3d(), r.b3d()
        r.bd()
        o.fields.update(start=a, end=b, extrusion=r.b3d())
        return
    zz = r.b()
    x0 = r.rd()
    x1 = r.dd(x0)
    y0 = r.rd()
    y1 = r.dd(y0)
    z0 = z1 = 0.0
    if not zz:
        z0 = r.rd()
        z1 = r.dd(z0)
    r.bt()
    o.fields.update(start=(x0, y0, z0), end=(x1, y1, z1), extrusion=r.be())


def _point(o, r, hs):
    p = r.b3d()
    r.bt()
    o.fields.update(location=p, extrusion=r.be())


def _face(o, r, hs):
    if r.ver < 2000:
        o.fields.update(points=[r.b3d() for _ in range(4)], invis=r.bs())
        return
    noflags = r.b()
    zz = r.b()
    x, y = r.rd(), r.rd()
    z = 0.0 if zz else r.rd()
    pts = [(x, y, z)]
    for _ in range(3):
        q = pts[-1]
        pts.append((r.dd(q[0]), r.dd(q[1]), r.dd(q[2])))
    o.fields.update(points=pts, invis=0 if noflags else r.bs())


def _solid(o, r, hs):
    r.bt()
    z = r.bd()
    pts = [(*r.p2(), z) for _ in range(4)]
    o.fields.update(points=pts, extrusion=r.be())


def _ellipse(o, r, hs):
    o.fields.update(center=r.b3d(), major=r.b3d(), extrusion=r.b3d(), ratio=r.bd(), start=r.bd(), end=r.bd())


def _ray(o, r, hs):
    o.fields.update(start=r.b3d(), vector=r.b3d())


def _mtext(o, r, hs):
    ins = r.b3d()
    ext = r.b3d()
    xdir = r.b3d()
    width = r.bd()
    if o.data.ver >= 2007:
        r.bd()
    hgt = r.bd()
    att = r.bs()
    r.bs()
    r.bd()
    r.bd()
    o.fields.update(insert=ins, extrusion=ext, xdir=xdir, width=width, height=hgt, attach=att, text=r.tv())
    _style_ref(o, hs)


def _lwpline(o, r, hs):
    flag = r.bs()
    cw = r.bd() if flag & 4 else 0.0
    elev = r.bd() if flag & 8 else 0.0
    if flag & 2:
        r.bd()
    ext = r.b3d() if flag & 1 else (0.0, 0.0, 1.0)
    n = r.bl()
    nb = r.bl() if flag & 16 else 0
    nid = r.bl() if o.data.ver >= 2010 and flag & 1024 else 0
    nw = r.bl() if flag & 32 else 0
    if n > 100000 or nb > 100000 or nw > 100000 or nid > 100000:
        raise ValueError("lwpolyline too large")
    pts = []
    if n:
        pts.append(r.p2())
        for _ in range(n - 1):
            q = pts[-1]
            pts.append(r.p2() if r.ver < 2000 else (r.dd(q[0]), r.dd(q[1])))
    bul = [r.bd() for _ in range(nb)]
    for _ in range(nid):
        r.bl()
    wid = [(r.bd(), r.bd()) for _ in range(nw)]
    o.fields.update(points=pts, bulges=bul, widths=wid, closed=bool(flag & 512), constwidth=cw, elevation=elev, extrusion=ext)


def _vertex2d(o, r, hs):
    flags = r.rc()
    p = r.b3d()
    sw = r.bd()
    ew = abs(sw) if sw < 0 else r.bd()
    o.fields.update(flags=flags, point=p, sw=abs(sw), ew=ew, bulge=r.bd())


def _vertex3d(o, r, hs):
    o.fields.update(flags=r.rc(), point=r.b3d())


def _pline2d(o, r, hs):
    flags = r.bs()
    r.bs()
    r.bd()
    r.bd()
    r.bt()
    o.fields.update(flags=flags, elevation=r.bd(), extrusion=r.be())


def _pline3d(o, r, hs):
    r.rc()
    o.fields.update(flags=r.rc())


def _dimension(o, r, hs):
    try:
        hs.h(o.handle)
        o.fields["block"] = hs.h(o.handle)
    except IndexError:
        pass


def _spline(o, r, hs):
    scenario = r.bl()
    if r.ver >= 2013:
        sflags = r.bl()
        knotp = r.bl()
        scenario = 1 if knotp == 15 or not sflags & 1 else 2
    degree = r.bl()
    out = {"degree": degree, "closed": False, "periodic": False, "rational": False, "knots": [], "control": [], "weights": [], "fit": []}
    nfit = 0
    weights = False
    if scenario == 2:
        out["closed"] = r.ver >= 2013 and bool(sflags & 4)
        r.bd()
        out["start_tangent"] = r.b3d()
        out["end_tangent"] = r.b3d()
        nfit = r.bl()
        nknots = nctrl = 0
    else:
        out["rational"] = bool(r.b())
        out["closed"] = bool(r.b())
        out["periodic"] = bool(r.b())
        r.bd()
        r.bd()
        nknots = r.bl()
        nctrl = r.bl()
        weights = bool(r.b())
    if max(nknots, nctrl, nfit) > 200000:
        raise ValueError("spline too large")
    out["knots"] = [r.bd() for _ in range(nknots)]
    for _ in range(nctrl):
        out["control"].append(r.b3d())
        if weights:
            out["weights"].append(r.bd())
    out["fit"] = [r.b3d() for _ in range(nfit)]
    o.fields.update(out)


def _hatch(o, r, hs):
    if r.ver >= 2004:
        grad = r.bl()
        r.bl()
        r.bd()
        r.bd()
        r.bl()
        r.bd()
        for _ in range(max(0, min(r.bl(), 64))):
            r.bd()
            r.bs()
            r.bl()
            r.rc()
        r.tv()
        o.fields["gradient"] = bool(grad)
    z = r.bd()
    ext = r.b3d()
    name = r.tv()
    solid = bool(r.b())
    r.b()
    paths = []
    pixel = False
    for _ in range(max(0, min(r.bl(), 10000))):
        flag = r.bl()
        pixel = pixel or bool(flag & 4)
        if not flag & 2:
            edges = []
            for _ in range(max(0, min(r.bl(), 100000))):
                kind = r.rc()
                if kind == 1:
                    edges.append(("line", r.p2(), r.p2()))
                elif kind == 2:
                    edges.append(("arc", r.p2(), r.bd(), r.bd(), r.bd(), bool(r.b())))
                elif kind == 3:
                    edges.append(("ellipse", r.p2(), r.p2(), r.bd(), r.bd(), r.bd(), bool(r.b())))
                elif kind == 4:
                    deg = r.bl()
                    rat = bool(r.b())
                    per = bool(r.b())
                    nk = r.bl()
                    nc = r.bl()
                    knots = [r.bd() for _ in range(nk)]
                    ctrl = []
                    wts = []
                    for _ in range(nc):
                        ctrl.append(r.p2())
                        if rat:
                            wts.append(r.bd())
                    if r.ver >= 2010:
                        for _ in range(r.bl()):
                            r.p2()
                        r.p2()
                        r.p2()
                    edges.append(("spline", deg, rat, per, knots, ctrl, wts))
                else:
                    raise ValueError("unknown hatch edge")
            paths.append({"flag": flag, "edges": edges})
        else:
            bul = bool(r.b())
            closed = bool(r.b())
            pts = []
            for _ in range(max(0, min(r.bl(), 100000))):
                p = r.p2()
                pts.append((p[0], p[1], r.bd() if bul else 0.0))
            paths.append({"flag": flag, "poly": pts, "closed": closed})
        r.bl()
    style = r.bs()
    ptype = r.bs()
    pattern = {}
    if not solid:
        pattern = {"angle": r.bd(), "scale": r.bd(), "double": bool(r.b()), "lines": []}
        for _ in range(max(0, min(r.bs(), 1000))):
            ang = r.bd()
            base = (r.bd(), r.bd())
            off = (r.bd(), r.bd())
            dashes = [r.bd() for _ in range(max(0, min(r.bs(), 1000)))]
            pattern["lines"].append((ang, base, off, dashes))
    o.fields.update(elevation=z, extrusion=ext, pattern_name=name, solid=solid, paths=paths, style=style, ptype=ptype, pattern=pattern)


def _face_def(o, r, hs):
    o.fields["index"] = [r.bs() for _ in range(4)]


def _polyface(o, r, hs):
    o.fields.update(nverts=r.bs(), nfaces=r.bs())


def _polymesh(o, r, hs):
    o.fields.update(flags=r.bs(), curve=r.bs(), m=r.bs(), n=r.bs())


def _leader(o, r, hs):
    r.b()
    r.bs()
    r.bs()
    n = r.bl()
    if n > 10000:
        raise ValueError("leader too large")
    o.fields["points"] = [r.b3d() for _ in range(n)]
    r.b3d()
    o.fields["extrusion"] = r.b3d()
    o.fields["xdir"] = r.b3d()
    r.b3d()
    r.b3d()
    if r.ver < 2010:
        r.bd()
        r.bd()
    r.b()
    o.fields["arrow"] = bool(r.b())


def _tolerance(o, r, hs):
    o.fields.update(insert=r.b3d(), xdir=r.b3d(), extrusion=r.b3d(), text=r.tv())


def _mline(o, r, hs):
    o.fields["scale"] = r.bd()
    o.fields["just"] = r.rc()
    o.fields["base"] = r.b3d()
    o.fields["extrusion"] = r.b3d()
    o.fields["closed"] = r.bs() == 3
    nlines = r.rc()
    nverts = r.bs()
    if nverts > 100000 or nlines > 64:
        raise ValueError("multiline too large")
    verts = []
    for _ in range(nverts):
        p = r.b3d()
        d = r.b3d()
        m = r.b3d()
        lines = []
        for _ in range(nlines):
            seg = [r.bd() for _ in range(r.bs())]
            for _ in range(r.bs()):
                r.bd()
            lines.append(seg)
        verts.append((p, d, m, lines))
    o.fields["verts"] = verts
    o.fields["nlines"] = nlines


def _image(o, r, hs):
    r.bl()
    o.fields.update(insert=r.b3d(), u=r.b3d(), v=r.b3d(), size=r.p2(), display=r.bs(), clipping=bool(r.b()), brightness=r.rc(),
                    contrast=r.rc(), fade=r.rc())
    if r.ver >= 2010:
        o.fields["clip_inside"] = bool(r.b())
    kind = r.bs()
    o.fields["clip_type"] = kind
    if kind == 1:
        o.fields["boundary"] = [r.p2(), r.p2()]
    else:
        n = r.bl()
        if n > 100000:
            raise ValueError("clip boundary too large")
        o.fields["boundary"] = [r.p2() for _ in range(n)]
    try:
        o.fields["def"] = hs.h(o.handle)
    except IndexError:
        pass


def _imagedef(o, r, hs):
    r.bl()
    o.fields["pixels"] = r.p2()
    o.fields["path"] = r.tv()


def _layout(o, r, hs):
    r.tv()
    r.tv()
    r.bs()
    for _ in range(6):
        r.bd()
    r.tv()
    r.bd()
    r.bd()
    r.bs()
    r.bs()
    r.bs()
    r.bd()
    r.bd()
    r.bd()
    r.bd()
    if r.ver <= 2000:
        r.tv()
    r.bd()
    r.bd()
    r.tv()
    r.bs()
    r.bd()
    r.bd()
    r.bd()
    if r.ver >= 2004:
        r.bs()
        r.bs()
        r.bs()
    o.fields["name"] = r.tv()
    o.fields["order"] = r.bl()
    try:
        if r.ver >= 2004:
            hs.h(o.handle)
        if r.ver >= 2007:
            hs.h(o.handle)
        o.fields["block"] = hs.h(o.handle)
    except IndexError:
        pass


def _viewport(o, r, hs):
    o.fields.update(center=r.b3d(), width=r.bd(), height=r.bd())
    if r.ver < 2000:
        o.fields.update(target=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 1.0), twist=0.0, view_height=o.fields["height"], view_center=o.fields["center"][:2], status=1)
        return
    o.fields.update(target=r.b3d(), direction=r.b3d(), twist=r.bd(), view_height=r.bd(), lens=r.bd())
    r.bd()
    r.bd()
    r.bd()
    o.fields["view_center"] = r.p2()
    r.p2()
    r.p2()
    r.p2()
    r.bs()
    if r.ver >= 2007:
        r.bs()
    r.bl()
    o.fields["status"] = r.bl()


def _ltype(o, r, hs):
    o.fields["name"] = r.tv()
    _table_flags(r)
    o.fields["description"] = r.tv()
    o.fields["length"] = r.bd()
    r.rc()
    dashes = []
    for _ in range(r.rc()):
        d = r.bd()
        r.bs()
        r.rd()
        r.rd()
        r.bd()
        r.bd()
        flag = r.bs()
        dashes.append((d, flag))
    o.fields["dashes"] = dashes


def _style(o, r, hs):
    o.fields["name"] = r.tv()
    _table_flags(r)
    o.fields["shapefile"] = bool(r.b())
    o.fields["vertical"] = bool(r.b())
    o.fields["height"] = r.bd()
    o.fields["width"] = r.bd()
    o.fields["oblique"] = math.degrees(r.bd())
    r.rc()
    r.bd()
    o.fields["font"] = r.tv()
    o.fields["bigfont"] = r.tv()


def _layer_ltype(o, hs) -> None:
    try:
        hs.h(o.handle)
        if hs.ver >= 2000:
            hs.h(o.handle)
        if hs.ver >= 2007:
            hs.h(o.handle)
        o.fields["ltype"] = hs.h(o.handle)
    except IndexError:
        pass


def _block_control(o, r, hs):
    n = r.bl()
    for _ in range(max(0, min(n, 100000))):
        hs.h(o.handle)
    o.fields["model"] = hs.h(o.handle)
    o.fields["paper"] = hs.h(o.handle)


def _table_flags(r) -> None:
    r.b()
    if r.ver < 2007:
        r.bs()
    r.b()


def _block_header(o, r, hs):
    o.fields["name"] = r.tv()
    _table_flags(r)
    o.fields["anonymous"] = bool(r.b())
    r.b()
    o.fields["xref"] = bool(r.b())
    o.fields["overlaid"] = bool(r.b())
    if o.data.ver >= 2000:
        r.b()
    if o.data.ver >= 2004 and not o.fields["xref"] and not o.fields["overlaid"]:
        r.bl()
    o.fields["base"] = r.b3d()


def _layer(o, r, hs):
    o.fields["name"] = r.tv()
    _table_flags(r)
    if r.ver < 2000:
        fr, off, nv, lk = r.b(), r.b(), r.b(), r.b()
        v = fr | (2 if off else 0) | (4 if nv else 0) | (8 if lk else 0) | 16 | 31 << 5
    else:
        v = r.bs()
    o.fields.update(frozen=bool(v & 1), off=bool(v & 2), new_frozen=bool(v & 4), locked=bool(v & 8), plot=bool(v & 16), lineweight=v >> 5 & 31, color=r.cmc())
    _layer_ltype(o, hs)


ACIS_ENDS = (b"End\x0e\x02of\x0e\x04ACIS\x0d\x04data", b"End\x0e\x02of\x0e\x03ASM\x0d\x04data")
SAT_ENDS = ("End-of-ACIS-data", "End-of-ASM-data")
ACIS_MAX = 200_000_000


def _take(r, n: int) -> bytes:
    if n < 0 or r.p + 8 * n > r.end:
        raise IndexError("read past the end of the object")
    q = r.p >> 3
    s = r.p & 7
    if s:
        v = int.from_bytes(r.d[q:q + n + 1], "big") >> (8 - s)
        out = (v & ((1 << (8 * n)) - 1)).to_bytes(n, "big")
    else:
        out = bytes(r.d[q:q + n])
    r.p += 8 * n
    return out


def _sat_lines(raw: bytes) -> list:
    plain = bytes(0x9F - b if 0x21 <= b <= 0x7F else 0x20 if b == 9 else b for b in raw)
    lines = plain.decode("cp1252", "replace").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def _acis(o, r, hs):
    if r.b():
        o.fields["acis_empty"] = True
        return
    r.b()
    ver = r.bs()
    if ver == 1:
        chunks = []
        total = 0
        while True:
            n = r.bl()
            if n <= 0:
                break
            total += n
            if total > ACIS_MAX:
                raise ValueError("ACIS data too large")
            chunks.append(_take(r, n))
        o.fields["sat"] = _sat_lines(b"".join(chunks))
    elif ver == 2:
        start = r.p
        rest = _take(r, (r.end - r.p) >> 3)
        if rest.startswith((b"ACIS BinaryFile", b"ASM BinaryFile")):
            ends = [(rest.find(m), m) for m in ACIS_ENDS]
            ends = [(i + len(m)) for i, m in ends if i >= 0]
            if not ends:
                raise ValueError("ACIS data has no end")
            n = min(ends)
            o.fields["sab"] = rest[:n]
        else:
            text = rest.decode("cp1252", "replace")
            ends = [text.find(m) + len(m) for m in SAT_ENDS if m in text]
            if not ends:
                raise ValueError("ACIS data has no end")
            n = min(ends)
            o.fields["sat"] = [ln for ln in text[:n].replace("\r\n", "\n").split("\n")]
        r.p = start + 8 * n


def _underlay(o, r, hs):
    o.fields.update(extrusion=r.b3d(), insert=r.b3d(), rotation=r.bd(), scale=r.b3d(), flags=r.rc(), contrast=r.rc(), fade=r.rc())
    n = r.bl()
    if n > 100000:
        raise ValueError("clip boundary too large")
    o.fields["boundary"] = [r.p2() for _ in range(max(0, n))]
    try:
        o.fields["def"] = hs.h(o.handle)
    except IndexError:
        pass


def _underlay_def(o, r, hs):
    o.fields["path"] = r.tv()
    o.fields["name"] = r.tv()


def acis_store(buf: bytes) -> dict:
    out = {}
    try:
        head = struct.unpack_from("<I13i", buf, 0)
        segoff, nseg, datidx = head[6], head[8], head[10]
        segs = [struct.unpack_from("<QI", buf, segoff + 48 + 12 * k) for k in range(max(0, min(nseg, 100000)))]
        p = segs[datidx][0] + 48
        n = struct.unpack_from("<i", buf, p)[0]
        by_seg = {}
        for k in range(max(0, min(n, 1000000))):
            seg, loc, _schema = struct.unpack_from("<III", buf, p + 8 + 12 * k)
            if 0 < seg < len(segs):
                by_seg.setdefault(seg, []).append(loc)
        for seg, locs in by_seg.items():
            base, size = segs[seg]
            start = base + (struct.unpack_from("<i", buf, base + 36)[0] << 4)
            for loc in locs:
                _sz, _u, handle, off = struct.unpack_from("<IIQI", buf, base + 48 + loc)
                q = start + off
                dsize = struct.unpack_from("<I", buf, q)[0]
                data = None
                if dsize == 0xBB106BB1:
                    total, npages = struct.unpack_from("<QI", buf, q + 4)
                    parts = []
                    for j in range(max(0, min(npages, 100000))):
                        sidx, plen = struct.unpack_from("<II", buf, q + 36 + 8 * j)
                        if not 0 < sidx < len(segs):
                            parts = None
                            break
                        at = segs[sidx][0] + 80
                        parts.append(bytes(buf[at:at + plen]))
                    if parts is not None:
                        joined = b"".join(parts)
                        data = joined if len(joined) == total else None
                elif q + 4 + dsize <= base + size:
                    data = bytes(buf[q + 4:q + 4 + dsize])
                if data is not None and data.startswith((b"ACIS BinaryFile", b"ASM BinaryFile")):
                    out[handle] = data
    except (struct.error, IndexError):
        pass
    return out


def attach_acis(c, objs: dict) -> None:
    if c.ver < 2013 or "AcDb:AcDsPrototype_1b" not in getattr(c, "sections", {}):
        return
    try:
        store = acis_store(c.section("AcDb:AcDsPrototype_1b"))
    except (DwgUnsupported, struct.error, IndexError, KeyError):
        return
    for h, data in store.items():
        o = objs.get(h)
        if o is not None:
            o.fields["sab"] = data


DECODE = {"TEXT": _text, "ATTRIB": _attrib, "ATTDEF": _attrib, "BLOCK": _block, "INSERT": _insert, "MINSERT": _insert, "ARC": _arc, "CIRCLE": _circle, "LINE": _line,
          "POINT": _point, "3DFACE": _face, "SOLID": _solid, "TRACE": _solid, "ELLIPSE": _ellipse, "RAY": _ray, "XLINE": _ray, "MTEXT": _mtext, "LWPOLYLINE": _lwpline,
          "VERTEX_2D": _vertex2d, "VERTEX_3D": _vertex3d, "POLYLINE_2D": _pline2d, "POLYLINE_3D": _pline3d, "DIMENSION": _dimension,
          "BLOCK_HEADER": _block_header, "LAYER": _layer, "BLOCK_CONTROL": _block_control, "SPLINE": _spline, "HATCH": _hatch, "LTYPE": _ltype,
          "STYLE": _style, "VERTEX_MESH": _vertex3d, "VERTEX_PFACE": _vertex3d, "VERTEX_PFACE_FACE": _face_def, "POLYFACE": _polyface,
          "POLYMESH": _polymesh, "LEADER": _leader, "TOLERANCE": _tolerance, "MLINE": _mline, "IMAGE": _image, "WIPEOUT": _image,
          "IMAGEDEF": _imagedef, "LAYOUT": _layout, "VIEWPORT": _viewport, "REGION": _acis, "3DSOLID": _acis, "BODY": _acis,
          "PDFUNDERLAY": _underlay, "DWFUNDERLAY": _underlay, "DGNUNDERLAY": _underlay, "PDFDEFINITION": _underlay_def,
          "DWFDEFINITION": _underlay_def, "DGNDEFINITION": _underlay_def, "SHAPE": _shape}


def text_codec(number: int) -> str:
    """The Python name of the code page that the texts of a file before 2007 are written in."""
    from app.interchange.dwgpre13 import CODEPAGES

    name = CODEPAGES.get(number, "cp1252")
    return {"ascii": "cp1252", "iso8859_1": "cp1252", "gb2312": "gbk"}.get(name, name)


def read(path: str, simple: dict | None = None) -> dict:
    """`simple` receives the objects that need no document around them; the others are in the result, each decoded once."""
    from app.interchange import dwgfast, dwgobjs

    with open(path, "rb") as fh:
        raw = fh.read()
    try:
        c = Container(raw)
        classes = read_classes(c)
        omap = object_map(c.handles)
    except (struct.error, IndexError, KeyError, ValueError) as err:
        raise DwgUnsupported("The DWG file is damaged or truncated.") from err
    if not omap:
        raise DwgUnsupported("The DWG file is damaged: the list of its objects is empty.")
    if len(omap) > OBJECTS_MAX:
        raise DwgUnsupported("The DWG has more objects than the built-in reader opens.")
    where = dict(omap)
    if simple is not None:
        simple.update(dwgfast.take(c, where.items()))
    objs, recs = {}, {}
    bad = 0

    def full(h: int) -> int:
        at = where[h] + c.base
        rec = record(c, at, classes)
        if rec is not None:
            recs[h] = rec
        try:
            o = dwgobjs.of_record(rec, c.ver, classes) if rec is not None else None
        except (KeyError, IndexError, TypeError, ValueError):
            o = None
        try:
            o = o or parse_object(c, at, classes)
        except (IndexError, struct.error, ValueError):
            return 1
        if o is not None:
            objs[h] = o
        return 0

    for h in where:
        if not simple or h not in simple:
            bad += full(h)
    for h in sorted(dwgfast.spoken_of(recs, simple)) if simple else ():
        del simple[h]
        bad += full(h)
    attach_acis(c, objs)
    return {"version": c.ver, "maint": c.maint, "classes": classes, "objects": objs, "records": recs, "last": max(where), "unreadable": bad, "measurement": c.measurement(),
            "header": read_header(c), "vars": header_vars(c), "codec": (c, classes, omap)}


def record(c: Container, at: int, classes: dict) -> dict | None:
    """Every field of one object, or None when its frame cannot be read."""
    import app.interchange.dwgcodec  # noqa: F401
    from app.interchange.dwgcodec import common

    if at < 0:
        return None
    try:
        rec = common.decode_object(c.objects, c.ver, classes, at, c.codec)
    except Exception:
        return None
    if c.ver < 2007:
        for part in (rec, *(x for x in rec.get("entries") or () if isinstance(x, dict))):
            for key in ("name", "tag"):
                if "\\U+" in str(part.get(key) or ""):
                    part[key] = _u_escapes(str(part[key]))
    return rec


def header_vars(c: Container) -> dict:
    from app.interchange.dwgcodec import header as hcodec

    if len(c.header) < 24:
        return {}
    try:
        rec = hcodec.decode_header(c.header, c.ver, c.maint)
    except Exception:
        return {}
    return {k: v for k, v in rec.items() if not k.startswith("_")}
