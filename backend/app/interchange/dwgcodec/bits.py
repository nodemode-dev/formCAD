import binascii
import struct

TEXT_CODEC = "cp1252"


def _crc8_table() -> list:
    out = []
    for i in range(256):
        v = i
        for _ in range(8):
            v = (v >> 1) ^ 0xA001 if v & 1 else v >> 1
        out.append(v)
    return out


CRC8_TABLE = _crc8_table()
CRC8_PAIRS = [(v >> 8) ^ CRC8_TABLE[v & 0xFF] for v in ((w >> 8) ^ CRC8_TABLE[w & 0xFF] for w in range(65536))]


def crc8(seed: int, data) -> int:
    dx = seed & 0xFFFF
    n = len(data)
    t = CRC8_PAIRS
    for w in struct.unpack("<%dH" % (n >> 1), data[:n & ~1]):
        dx = t[dx ^ w]
    if n & 1:
        dx = (dx >> 8) ^ CRC8_TABLE[(data[n - 1] ^ dx) & 0xFF]
    return dx


def crc32(data, seed: int = 0) -> int:
    return binascii.crc32(data, seed & 0xFFFFFFFF) & 0xFFFFFFFF


def _same(a: float, b: float) -> bool:
    return struct.pack("<d", a) == struct.pack("<d", b)


def mc_bytes(v: int, signed: bool = True) -> bytes:
    out = bytearray()
    neg = signed and v < 0
    if neg:
        v = -v
    while True:
        if signed:
            if v < 0x40:
                out.append(v | (0x40 if neg else 0))
                return bytes(out)
        elif v < 0x80:
            out.append(v)
            return bytes(out)
        out.append((v & 0x7F) | 0x80)
        v >>= 7


def ms_bytes(v: int) -> bytes:
    out = bytearray()
    while v >= 0x8000:
        out += struct.pack("<H", (v & 0x7FFF) | 0x8000)
        v >>= 15
    out += struct.pack("<H", v)
    return bytes(out)


def read_mc(buf, pos: int, signed: bool = True) -> tuple:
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
            return -(v | ((b & 0x3F) << shift)), pos
        return v | (b << shift), pos


def read_ms(buf, pos: int) -> tuple:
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


ZERO = struct.pack("<d", 0.0)
ONE = struct.pack("<d", 1.0)


class TextX(str):
    raw = b""


def _keep(s: str, raw: bytes) -> str:
    out = TextX(s)
    out.raw = raw
    return out


def _t_read(raw: bytes, codec: str) -> str:
    if raw[-1:] == b"\0" and len(raw) > 1 and raw[-2:-1] != b"\0":
        return raw[:-1].decode(codec, "surrogateescape")
    s = raw.decode(codec, "surrogateescape").rstrip("\0")
    return _keep(s, raw) if codec == TEXT_CODEC else s


def _tu_read(raw: bytes) -> str:
    s = raw.decode("utf-16-le", "surrogatepass")
    if s.endswith("\0"):
        return _keep(s.rstrip("\0"), raw)
    return s


def _text_encode(s: str) -> bytes:
    try:
        return s.encode(TEXT_CODEC, "surrogateescape")
    except UnicodeEncodeError:
        out = bytearray()
        for ch in s:
            try:
                out += ch.encode(TEXT_CODEC, "surrogateescape")
            except UnicodeEncodeError:
                units = ch.encode("utf-16-be", "surrogatepass")
                out += "".join("\\U+%02X%02X" % (units[i], units[i + 1]) for i in range(0, len(units), 2)).encode("ascii")
        return bytes(out)


class BitReader:
    codec = TEXT_CODEC

    def __init__(self, data, bit: int = 0, end: int | None = None):
        self.d = data
        self.pos = bit
        self.end = len(data) * 8 if end is None else end
        self.strings = None

    def remaining(self) -> int:
        return self.end - self.pos

    def bits(self, n: int) -> int:
        if n <= 0:
            return 0
        p = self.pos
        e = p + n
        if e > self.end:
            raise IndexError("read past the end of the stream")
        a = p >> 3
        z = (e + 7) >> 3
        v = int.from_bytes(self.d[a:z], "big")
        v >>= (z << 3) - e
        self.pos = e
        return v & ((1 << n) - 1)

    def b(self) -> int:
        p = self.pos
        if p >= self.end:
            raise IndexError("read past the end of the stream")
        self.pos = p + 1
        return (self.d[p >> 3] >> (7 - (p & 7))) & 1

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

    def raw(self, n: int) -> bytes:
        if n <= 0:
            return b""
        p = self.pos
        if not p & 7:
            if p + 8 * n > self.end:
                raise IndexError("read past the end of the stream")
            self.pos = p + 8 * n
            return bytes(self.d[p >> 3:(p >> 3) + n])
        return self.bits(8 * n).to_bytes(n, "big")

    def rc(self) -> int:
        return self.bits(8)

    def rs(self) -> int:
        return struct.unpack("<h", self.raw(2))[0]

    def rl(self) -> int:
        return struct.unpack("<i", self.raw(4))[0]

    def rll(self) -> int:
        return struct.unpack("<Q", self.raw(8))[0]

    def rd(self) -> float:
        return struct.unpack("<d", self.raw(8))[0]

    def bs(self) -> int:
        c = self.bits(2)
        if c == 0:
            return self.rs()
        if c == 1:
            return self.bits(8)
        return 0 if c == 2 else 256

    def bl(self) -> int:
        c = self.bits(2)
        if c == 0:
            return self.rl()
        if c == 1:
            return self.bits(8)
        if c == 2:
            return 0
        raise ValueError("bitlong code 3")

    def bll(self) -> int:
        n = self.bits(3)
        return int.from_bytes(self.raw(n), "little") if n else 0

    def bd(self) -> float:
        c = self.bits(2)
        if c == 0:
            return self.rd()
        if c == 1:
            return 1.0
        if c == 2:
            return 0.0
        raise ValueError("bitdouble code 3")

    def dd(self, default: float) -> float:
        c = self.bits(2)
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

    def mc(self, signed: bool = True) -> int:
        v = 0
        shift = 0
        while True:
            b = self.bits(8)
            if b & 0x80:
                v |= (b & 0x7F) << shift
                shift += 7
                continue
            if signed and b & 0x40:
                return -(v | ((b & 0x3F) << shift))
            return v | (b << shift)

    def umc(self) -> int:
        return self.mc(False)

    def ms(self) -> int:
        v = 0
        shift = 0
        while True:
            s = struct.unpack("<H", self.raw(2))[0]
            if s & 0x8000:
                v |= (s & 0x7FFF) << shift
                shift += 15
                continue
            return v | (s << shift)

    def h(self) -> tuple:
        code = self.bits(4)
        n = self.bits(4)
        return code, n, int.from_bytes(self.raw(n), "big") if n else 0

    def t(self) -> str:
        n = self.bs()
        return _t_read(self.raw(n), self.codec) if n > 0 else ""

    def tu(self) -> str:
        n = self.bs()
        return _tu_read(self.raw(2 * n)) if n > 0 else ""

    def tv(self, ver: int) -> str:
        if ver >= 2007:
            return (self.strings or self).tu()
        return self.t()

    def be(self, ver: int) -> tuple:
        if ver >= 2000 and self.b():
            return (0.0, 0.0, 1.0)
        return (self.bd(), self.bd(), self.bd())

    def bt(self, ver: int) -> float:
        if ver >= 2000 and self.b():
            return 0.0
        return self.bd()

    def cmc(self, ver: int) -> dict:
        out = {"index": self.bs()}
        if ver >= 2004:
            out["rgb"] = self.bl() & 0xFFFFFFFF
            flag = self.rc()
            out["flag"] = flag
            if flag & 1:
                out["name"] = self.tv(ver)
            if flag & 2:
                out["book"] = self.tv(ver)
        return out

    def enc(self, ver: int) -> dict:
        v = self.bs()
        if ver < 2004:
            return {"index": v}
        v &= 0xFFFF
        out = {"flags": v & 0xE000, "index": v & 0x1FFF}
        if v & 0x8000 and not v & 0x4000:
            out["rgb"] = self.bl() & 0xFFFFFFFF
        if v & 0x2000:
            out["alpha"] = self.bl() & 0xFFFFFFFF
        return out

    def ot(self, ver: int = 2010) -> int:
        if ver < 2010:
            return self.bs()
        c = self.bits(2)
        if c == 0:
            return self.bits(8)
        if c == 1:
            return self.bits(8) + 0x1F0
        return struct.unpack("<H", self.raw(2))[0]

    def rawbits(self, n: int) -> tuple:
        out = bytearray()
        k = n
        while k >= 8:
            take = min(k // 8, 4096)
            out += self.raw(take)
            k -= 8 * take
        tail = self.bits(k) if k else 0
        if k:
            out.append(tail << (8 - k))
        return n, bytes(out)


class BitWriter:
    def __init__(self):
        self.buf = bytearray()
        self.acc = 0
        self.nacc = 0
        self.strings = None

    @property
    def pos(self) -> int:
        return len(self.buf) * 8 + self.nacc

    def bits(self, v: int, n: int) -> None:
        if n <= 0:
            return
        acc = (self.acc << n) | (v & ((1 << n) - 1))
        na = self.nacc + n
        if na >= 8:
            rem = na & 7
            k = na >> 3
            self.buf += (acc >> rem).to_bytes(k, "big")
            acc &= (1 << rem) - 1
            na = rem
        self.acc = acc
        self.nacc = na

    def b(self, v) -> None:
        self.bits(1 if v else 0, 1)

    def bb(self, v: int) -> None:
        self.bits(v, 2)

    def b3(self, v: int) -> None:
        if v == 0:
            self.bits(0, 1)
        elif v == 2:
            self.bits(2, 2)
        elif v == 6:
            self.bits(6, 3)
        elif v == 7:
            self.bits(7, 3)
        else:
            raise ValueError("3B value %d has no encoding" % v)

    def raw(self, data) -> None:
        if not data:
            return
        if not self.nacc:
            self.buf += data
        else:
            self.bits(int.from_bytes(data, "big"), 8 * len(data))

    def rc(self, v: int) -> None:
        self.bits(v & 0xFF, 8)

    def rs(self, v: int) -> None:
        self.raw(struct.pack("<H", v & 0xFFFF))

    def rl(self, v: int) -> None:
        self.raw(struct.pack("<I", v & 0xFFFFFFFF))

    def rll(self, v: int) -> None:
        self.raw(struct.pack("<Q", v & 0xFFFFFFFFFFFFFFFF))

    def rd(self, v: float) -> None:
        self.raw(struct.pack("<d", v))

    def bs(self, v: int) -> None:
        if v == 0:
            self.bits(2, 2)
        elif v == 256:
            self.bits(3, 2)
        elif 0 < v < 256:
            self.bits(0x100 | v, 10)
        else:
            self.bits(0, 2)
            self.rs(v)

    def bl(self, v: int) -> None:
        if v == 0:
            self.bits(2, 2)
        elif 0 < v < 256:
            self.bits(0x100 | v, 10)
        else:
            self.bits(0, 2)
            self.rl(v)

    def bll(self, v: int) -> None:
        n = (v.bit_length() + 7) // 8
        self.bits(n, 3)
        if n:
            self.raw(v.to_bytes(n, "little"))

    def bd(self, v: float) -> None:
        a = struct.pack("<d", v)
        if a == ONE:
            self.bits(1, 2)
        elif a == ZERO:
            self.bits(2, 2)
        else:
            self.bits(int.from_bytes(a, "big"), 66)

    def dd(self, v: float, default: float) -> None:
        a = struct.pack("<d", v)
        d = struct.pack("<d", default)
        if a == d:
            self.bits(0, 2)
        elif a[4:] == d[4:]:
            self.bits(1 << 32 | int.from_bytes(a[0:4], "big"), 34)
        elif a[6:] == d[6:]:
            self.bits(2 << 48 | int.from_bytes(a[4:6] + a[0:4], "big"), 50)
        else:
            self.bits(3 << 64 | int.from_bytes(a, "big"), 66)

    def mc(self, v: int, signed: bool = True) -> None:
        self.raw(mc_bytes(v, signed))

    def umc(self, v: int) -> None:
        self.raw(mc_bytes(v, False))

    def ms(self, v: int) -> None:
        self.raw(ms_bytes(v))

    def h(self, code: int, value: int, n: int | None = None) -> None:
        if n is None:
            n = (value.bit_length() + 7) // 8
        if value.bit_length() > 8 * n or n > 15:
            raise OverflowError("handle %X does not fit" % value)
        self.bits((code << 4 | n) << 8 * n | value, 8 + 8 * n)

    def t(self, s: str) -> None:
        if isinstance(s, TextX):
            data = s.raw
        elif s:
            data = _text_encode(s) + b"\0"
        else:
            data = b""
        self.bs(len(data))
        self.raw(data)

    def tu(self, s: str) -> None:
        if isinstance(s, TextX):
            data = s.raw
        else:
            data = (s or "").encode("utf-16-le", "surrogatepass")
        self.bs(len(data) // 2)
        self.raw(data)

    def tv(self, s: str, ver: int) -> None:
        if ver >= 2007:
            (self.strings or self).tu(s)
        else:
            self.t(s)

    def be(self, v, ver: int) -> None:
        if ver >= 2000:
            if _same(v[0], 0.0) and _same(v[1], 0.0) and _same(v[2], 1.0):
                self.bits(1, 1)
                return
            self.bits(0, 1)
        self.bd(v[0])
        self.bd(v[1])
        self.bd(v[2])

    def bt(self, v: float, ver: int) -> None:
        if ver >= 2000:
            if _same(v, 0.0):
                self.bits(1, 1)
                return
            self.bits(0, 1)
        self.bd(v)

    def cmc(self, v: dict, ver: int) -> None:
        self.bs(v.get("index", 0))
        if ver >= 2004:
            self.bl(v.get("rgb", 0))
            flag = v.get("flag", 0)
            self.rc(flag)
            if flag & 1:
                self.tv(v.get("name", ""), ver)
            if flag & 2:
                self.tv(v.get("book", ""), ver)

    def enc(self, v: dict, ver: int) -> None:
        if ver < 2004:
            self.bs(v.get("index", 0))
            return
        flags = v.get("flags", 0)
        word = flags | (v.get("index", 0) & 0x1FFF)
        self.bs(word - 0x10000 if word & 0x8000 else word)
        if flags & 0x8000 and not flags & 0x4000:
            self.bl(v.get("rgb", 0))
        if flags & 0x2000:
            self.bl(v.get("alpha", 0))

    def ot(self, v: int, ver: int = 2010) -> None:
        if ver < 2010:
            self.bs(v)
        elif v < 256:
            self.bits(v, 10)
        elif 0x1F0 <= v < 0x1F0 + 256:
            self.bits(0x100 | (v - 0x1F0), 10)
        else:
            self.bits(2, 2)
            self.raw(struct.pack("<H", v & 0xFFFF))

    def rawbits(self, n: int, data: bytes) -> None:
        full = n >> 3
        self.raw(data[:full])
        k = n & 7
        if k:
            self.bits(data[full] >> (8 - k), k)

    def append(self, other: "BitWriter") -> None:
        self.raw(bytes(other.buf))
        if other.nacc:
            self.bits(other.acc, other.nacc)

    def bits_at(self, pos: int, v: int, n: int) -> None:
        full = len(self.buf) * 8
        for i in range(n):
            bit = (v >> (n - 1 - i)) & 1
            p = pos + i
            if p < full:
                m = 0x80 >> (p & 7)
                if bit:
                    self.buf[p >> 3] |= m
                else:
                    self.buf[p >> 3] &= ~m & 0xFF
            else:
                s = self.nacc - 1 - (p - full)
                self.acc = (self.acc & ~(1 << s)) | (bit << s)

    def rl_at(self, pos: int, v: int) -> None:
        self.bits_at(pos, int.from_bytes(struct.pack("<I", v & 0xFFFFFFFF), "big"), 32)

    def align(self) -> None:
        if self.nacc:
            self.bits(0, 8 - self.nacc)

    def getvalue(self) -> bytes:
        if self.nacc:
            return bytes(self.buf) + bytes([(self.acc << (8 - self.nacc)) & 0xFF])
        return bytes(self.buf)
