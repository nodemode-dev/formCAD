import struct

SYS_POLY = 0x169
DATA_POLY = 0x11D
SYS_K = 239
DATA_K = 251


class RSError(ValueError):
    pass


class _GF:
    def __init__(self, poly: int, nroots: int):
        exp = [0] * 512
        log = [0] * 256
        x = 1
        for i in range(255):
            exp[i] = x
            log[x] = i
            x <<= 1
            if x & 0x100:
                x ^= poly
        for i in range(255, 512):
            exp[i] = exp[i - 255]
        self.exp = exp
        self.log = log
        self.nroots = nroots
        g = [1]
        for j in range(1, nroots + 1):
            ng = [0] * (len(g) + 1)
            for i, c in enumerate(g):
                ng[i + 1] ^= c
                if c:
                    ng[i] ^= exp[log[c] + j]
            g = ng
        self.gen = g

    def mul(self, a: int, b: int) -> int:
        if not a or not b:
            return 0
        return self.exp[self.log[a] + self.log[b]]

    def div(self, a: int, b: int) -> int:
        if not a:
            return 0
        return self.exp[(self.log[a] - self.log[b]) % 255]

    def parity(self, data: bytes) -> bytes:
        nr = self.nroots
        exp = self.exp
        log = self.log
        gen = self.gen
        reg = [0] * nr
        for b in reversed(data):
            fb = b ^ reg[nr - 1]
            for i in range(nr - 1, 0, -1):
                reg[i] = reg[i - 1] ^ (exp[log[fb] + log[gen[i]]] if fb and gen[i] else 0)
            reg[0] = exp[log[fb] + log[gen[0]]] if fb and gen[0] else 0
        return bytes(reg)

    def syndromes(self, cw) -> list:
        exp = self.exp
        log = self.log
        out = []
        for j in range(1, self.nroots + 1):
            s = 0
            for b in reversed(cw):
                s = (exp[log[s] + j] if s else 0) ^ b
            out.append(s)
        return out

    def correct(self, cw: bytearray) -> int:
        synd = self.syndromes(cw)
        if not any(synd):
            return 0
        exp = self.exp
        log = self.log
        lam = [1]
        prev = [1]
        el = 0
        m = 1
        bb = 1
        for n in range(self.nroots):
            d = synd[n]
            for i in range(1, el + 1):
                if i < len(lam):
                    d ^= self.mul(lam[i], synd[n - i])
            if d == 0:
                m += 1
                continue
            coef = self.div(d, bb)
            t = lam[:] + [0] * max(0, len(prev) + m - len(lam))
            for i, c in enumerate(prev):
                t[i + m] ^= self.mul(coef, c)
            if 2 * el <= n:
                prev = lam
                el = n + 1 - el
                bb = d
                m = 1
            else:
                m += 1
            lam = t
        while len(lam) > 1 and lam[-1] == 0:
            lam.pop()
        if len(lam) - 1 != el or el > self.nroots // 2:
            raise RSError("uncorrectable block")
        omega = [0] * self.nroots
        for i in range(self.nroots):
            v = 0
            for j in range(min(i, len(lam) - 1) + 1):
                v ^= self.mul(lam[j], synd[i - j])
            omega[i] = v
        found = 0
        for pos in range(255):
            xinv = exp[(255 - pos) % 255]
            v = 0
            for c in reversed(lam):
                v = self.mul(v, xinv) ^ c
            if v:
                continue
            num = 0
            for c in reversed(omega):
                num = self.mul(num, xinv) ^ c
            den = 0
            for i in range(1, len(lam), 2):
                den ^= self.mul(lam[i], exp[(log[xinv] * (i - 1)) % 255]) if lam[i] else 0
            if den == 0:
                raise RSError("uncorrectable block")
            if pos >= len(cw):
                raise RSError("uncorrectable block")
            cw[pos] ^= self.div(num, den)
            found += 1
        if found != el or any(self.syndromes(cw)):
            raise RSError("uncorrectable block")
        return found


_SYS = None
_DATA = None


def _codec(system: bool) -> _GF:
    global _SYS, _DATA
    if system:
        if _SYS is None:
            _SYS = _GF(SYS_POLY, 16)
        return _SYS
    if _DATA is None:
        _DATA = _GF(DATA_POLY, 4)
    return _DATA


def rs_decode(buf: bytes, blocks: int, system: bool, interleaved: bool = True, correct: bool = True, length: int | None = None) -> tuple:
    gf = _codec(system)
    nr = gf.nroots
    k = 255 - nr
    out = bytearray()
    fixed = 0
    if length is None:
        length = blocks * k
    for j in range(blocks):
        if interleaved:
            cw = bytearray(buf[j:j + 255 * blocks:blocks])
            if len(cw) < 255:
                cw += bytes(255 - len(cw))
        else:
            part = bytearray(buf[j * k:min((j + 1) * k, length)])
            used = len(part)
            tail = length + blocks * nr
            pad = bytearray(buf[tail:tail + k - used])
            cw = part + pad + bytes(k - used - len(pad)) + bytearray(buf[length + j * nr:length + (j + 1) * nr])
            if len(cw) < 255:
                cw += bytes(255 - len(cw))
            if used < k and len(pad) < k - used:
                out += cw[:used]
                continue
        if correct:
            fixed += gf.correct(cw)
        out += cw[:k] if interleaved else cw[:used]
    return bytes(out), fixed


def rs_encode(data: bytes, system: bool, interleaved: bool = True, pad=None) -> bytes:
    gf = _codec(system)
    k = 255 - gf.nroots
    blocks = max(1, (len(data) + k - 1) // k)
    full = bytearray(data)
    if len(full) < blocks * k:
        extra = blocks * k - len(full)
        full += pad(extra) if pad else bytes(extra)
    cws = []
    for j in range(blocks):
        d = bytes(full[j * k:(j + 1) * k])
        cws.append(d + gf.parity(d))
    if interleaved:
        out = bytearray(255 * blocks)
        for j, cw in enumerate(cws):
            out[j::blocks] = cw
        return bytes(out)
    return bytes(data) + b"".join(cw[k:] for cw in cws) + bytes(full[len(data):])


_COPY = {
    1: ((1, 0),), 2: ((1, 1), (1, 0)), 3: ((1, 2), (1, 1), (1, 0)), 4: ((1, 0), (1, 1), (1, 2), (1, 3)),
    5: ((1, 4), (4, 0)), 6: ((1, 5), (4, 1), (1, 0)), 7: ((2, 5), (4, 1), (1, 0)), 8: ((4, 0), (4, 4)),
    9: ((1, 8), (8, 0)), 10: ((1, 9), (8, 1), (1, 0)), 11: ((2, 9), (8, 1), (1, 0)), 12: ((4, 8), (8, 0)),
    13: ((1, 12), (4, 8), (8, 0)), 14: ((1, 13), (4, 9), (8, 1), (1, 0)), 15: ((2, 13), (4, 9), (8, 1), (1, 0)),
    16: ((8, 8), (8, 0)), 17: ((8, 9), (1, 8), (8, 0)), 18: ((1, 17), (16, 1), (1, 0)), 19: ((3, 16), (16, 0)),
    20: ((4, 16), (16, 0)), 21: ((1, 20), (4, 16), (16, 0)), 22: ((2, 20), (4, 16), (16, 0)),
    23: ((3, 20), (4, 16), (16, 0)), 24: ((8, 16), (16, 0)), 25: ((8, 17), (1, 16), (16, 0)),
    26: ((1, 25), (8, 17), (1, 16), (16, 0)), 27: ((2, 25), (8, 17), (1, 16), (16, 0)),
    28: ((4, 24), (8, 16), (16, 0)), 29: ((1, 28), (4, 24), (8, 16), (16, 0)), 30: ((2, 28), (4, 24), (8, 16), (16, 0)),
    31: ((1, 30), (4, 26), (8, 18), (16, 2), (2, 0)), 32: ((16, 16), (16, 0)),
}


def _perm(n: int) -> list:
    if n == 1:
        return [0]
    out = []
    for size, at in _COPY[n]:
        out += [at + k for k in _perm(size)]
    return out


_PERM = {n: _perm(n) for n in range(1, 33)}
_INV = {}
for _n, _p in _PERM.items():
    _q = [0] * _n
    for _i, _s in enumerate(_p):
        _q[_s] = _i
    _INV[_n] = _q


def _lit_order(chunk, perm_table) -> bytes:
    out = bytearray()
    n = len(chunk)
    p = 0
    while n - p >= 32:
        out += bytes(chunk[p + s] for s in perm_table[32])
        p += 32
    if p < n:
        out += bytes(chunk[p + s] for s in perm_table[n - p])
    return bytes(out)


class CompressError(ValueError):
    pass


def decompress(src: bytes, size: int) -> bytes:
    out = bytearray()
    n = len(src)
    i = 0

    def lit_len(op: int) -> int:
        nonlocal i
        length = op + 8
        if length == 0x17:
            v = src[i]
            i += 1
            length += v
            if v == 0xFF:
                while True:
                    v = src[i] | (src[i + 1] << 8)
                    i += 2
                    length += v
                    if v != 0xFFFF:
                        break
        return length

    def instr(op: int) -> tuple:
        nonlocal i
        hi = op >> 4
        if hi == 0:
            length = (op & 0xF) + 0x13
            off = src[i]
            op = src[i + 1]
            i += 2
            length += (op >> 3) & 0x10
            off += ((op & 0x78) << 5) + 1
        elif hi == 1:
            length = (op & 0xF) + 3
            off = src[i]
            op = src[i + 1]
            i += 2
            off += ((op & 0xF8) << 5) + 1
        elif hi == 2:
            off = src[i] | (src[i + 1] << 8)
            i += 2
            length = op & 7
            if not op & 8:
                op = src[i]
                i += 1
                length += op & 0xF8
            else:
                off += 1
                length += src[i] << 3
                op = src[i + 1]
                i += 2
                length += ((op & 0xF8) << 8) + 0x100
        else:
            length = hi
            off = op & 0xF
            op = src[i]
            i += 1
            off += ((op & 0xF8) << 1) + 1
        return off, length, op

    def copy(off: int, length: int) -> None:
        start = len(out) - off
        if start < 0:
            raise CompressError("back reference before the start")
        for k in range(length):
            out.append(out[start + k])

    lit = 0
    if n and src[0] >> 4 == 2:
        i = 1
        off, length, op = instr(src[0])
        if length:
            copy(off, length)
        lit = op & 7
    while i < n or lit:
        if not lit:
            op = src[i]
            i += 1
            lit = lit_len(op)
        if i + lit > n:
            raise CompressError("literal past the end")
        out += _lit_order(src[i:i + lit], _PERM)
        i += lit
        lit = 0
        if i >= n:
            break
        op = src[i]
        i += 1
        first = True
        while True:
            if not first and op >> 4 == 0xF:
                op &= 0xF
            first = False
            off, length, op = instr(op)
            copy(off, length)
            lit = op & 7
            if lit or i >= n:
                break
            op = src[i]
            i += 1
            if op >> 4 == 0:
                lit = lit_len(op)
                break
        if len(out) > size + 0x10000:
            raise CompressError("output overrun")
    return bytes(out[:size])


def _lit_opcode(n: int) -> bytes:
    if n < 0x17:
        return bytes((n - 8,))
    rem = n - 0x17
    if rem < 0xFF:
        return bytes((0x0F, rem))
    out = bytearray((0x0F, 0xFF))
    rem -= 0xFF
    while rem >= 0xFFFF:
        out += b"\xff\xff"
        rem -= 0xFFFF
    out += struct.pack("<H", rem)
    return bytes(out)


def _match_ops(off: int, length: int, follow: int) -> bytes:
    lb = follow if 0 < follow < 8 else 0
    if length <= 14 and off <= 0x200:
        o = off - 1
        return bytes(((length << 4) | (o & 0xF), ((o >> 4) << 3) | lb))
    if length <= 18 and off <= 0x2000:
        o = off - 1
        return bytes((0x10 | (length - 3), o & 0xFF, ((o >> 8) << 3) | lb))
    if length <= 0xFF:
        return bytes((0x20 | (length & 7), off & 0xFF, off >> 8, (length & 0xF8) | lb))
    x = length - 0x100
    o = off - 1
    return bytes((0x28 | (x & 7), o & 0xFF, o >> 8, (x >> 3) & 0xFF, ((x >> 11) << 3) | lb))


MAX_MATCH = 0x100 + 0xFFFF
WINDOW = 0xFFFF


def compress(data: bytes, chain: int = 16) -> bytes:
    n = len(data)
    if n == 0:
        return b""
    tokens = []
    heads = {}
    i = 0
    lit_start = 0
    while i < n:
        best_len = 0
        best_off = 0
        if i + 4 <= n:
            key = data[i:i + 4]
            cands = heads.get(key)
            if cands:
                limit = min(MAX_MATCH, n - i)
                for p in reversed(cands):
                    off = i - p
                    if off > WINDOW:
                        break
                    if data[p + best_len:p + best_len + 1] != data[i + best_len:i + best_len + 1] and best_len:
                        continue
                    k = 4
                    while k < limit and data[p + k] == data[i + k]:
                        k += 1
                    if k > best_len:
                        best_len = k
                        best_off = off
                        if k == limit:
                            break
                cands.append(i)
                if len(cands) > chain:
                    del cands[0]
            else:
                heads[key] = [i]
        if best_len >= 4 and i > 0:
            tokens.append((data[lit_start:i], best_off, best_len))
            end = i + best_len
            step = 1 if best_len < 32 else 4
            j = i + 1
            while j < end and j + 4 <= n:
                key = data[j:j + 4]
                c = heads.get(key)
                if c is None:
                    heads[key] = [j]
                else:
                    c.append(j)
                    if len(c) > chain:
                        del c[0]
                j += step
            i = end
            lit_start = i
        else:
            i += 1
    tail = data[lit_start:]
    out = bytearray()
    first_lit = tokens[0][0] if tokens else tail
    if len(first_lit) < 8:
        out += bytes((0x20, 0, 0, len(first_lit)))
    else:
        out += _lit_opcode(len(first_lit))
    out += _lit_order(first_lit, _INV)
    for k, (lit, off, length) in enumerate(tokens):
        nxt = tokens[k + 1][0] if k + 1 < len(tokens) else tail
        out += _match_ops(off, length, len(nxt))
        if nxt:
            if len(nxt) >= 8:
                out += _lit_opcode(len(nxt))
            out += _lit_order(nxt, _INV)
    return bytes(out)


M64 = (1 << 64) - 1


def _table_normal(poly: int) -> list:
    t = []
    for i in range(256):
        c = i << 56
        for _ in range(8):
            c = ((c << 1) ^ poly) & M64 if c >> 63 else (c << 1) & M64
        t.append(c)
    return t


def _table_mirrored(poly: int) -> list:
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ poly if c & 1 else c >> 1
        t.append(c)
    return t


CRC_NORMAL = _table_normal(0x42F0E1EBA9EA3693)
CRC_MIRRORED = _table_mirrored(0x95AC9329AC4BC9B5)
_CRC_ORDER = {1: (0,), 2: (0, 1), 3: (0, 1, 2), 4: (2, 3, 0, 1), 5: (2, 3, 0, 1, 4), 6: (2, 3, 0, 1, 4, 5), 7: (2, 3, 0, 1, 4, 5, 6), 8: (6, 7, 4, 5, 2, 3, 0, 1)}


def _crc_bytes(data):
    n = len(data)
    p = 0
    o8 = _CRC_ORDER[8]
    while n - p >= 8:
        for k in o8:
            yield data[p + k]
        p += 8
    if p < n:
        for k in _CRC_ORDER[n - p]:
            yield data[p + k]


def update_seed1(seed: int, length: int) -> int:
    seed = ((seed + length) * 0x343FD + 0x269EC3) & M64
    seed |= (seed * (0x343FD << 32) + (0x269EC3 << 32)) & M64
    return ~seed & M64


def update_seed2(seed: int, length: int) -> int:
    seed = ((seed + length) * 0x343FD + 0x269EC3) & M64
    seed = (seed * ((1 << 32) + 0x343FD) + (length + 0x269EC3)) & M64
    return ~seed & M64


def crc64_normal(data, crc: int) -> int:
    t = CRC_NORMAL
    for b in _crc_bytes(data):
        crc = t[(b ^ (crc >> 56)) & 0xFF] ^ ((crc << 8) & M64)
    return ~crc & M64


def crc64_mirrored(data, crc: int) -> int:
    t = CRC_MIRRORED
    for b in _crc_bytes(data):
        crc = t[(crc ^ b) & 0xFF] ^ (crc >> 8)
    return crc


def page_checksum(seed: int, data) -> int:
    length = len(data)
    seed = ((seed + length) * 0x343FD + 0x269EC3) & M64
    s1 = seed & 0xFFFF
    s2 = (seed >> 16) & 0xFFFF
    p = 0
    while length:
        big = min(0x15B0, length)
        length -= big
        for _ in range(big >> 3):
            for k in (6, 7, 4, 5, 2, 3, 0, 1):
                s1 += data[p + k]
                s2 += s1
            p += 8
        rem = big & 7
        if rem:
            for k in ((0,), (0, 1), (0, 1, 2), (2, 3, 0, 1), (2, 3, 0, 1, 4), (2, 3, 0, 1, 4, 5), (2, 3, 0, 1, 4, 5, 6))[rem - 1]:
                s1 += data[p + k]
                s2 += s1
            p += rem
        s1 %= 0xFFF1
        s2 %= 0xFFF1
    return ((s2 << 16) | (s1 & 0xFFFF)) & 0xFFFFFFFF


class RandomEncoder:
    def __init__(self, seed: int):
        self.seed = seed
        t = [0] * 0x270
        t[0] = ((seed & 0xFFFFFFFF) * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        t[1] = (((seed >> 32) & 0xFFFFFFFF) * 0x343FD + 0x269EC3) & 0xFFFFFFFF
        v = t[1]
        for i in range(2, 0x270):
            v = ((((v >> 0x1E) ^ v) * 0x6C078965) + i) & 0xFFFFFFFF
            t[i] = v
        self.table = t
        self.index = 0
        self.padding = []
        for _ in range(0x80):
            if self.index >= 0x270:
                self.index = 0
            self.padding.append(t[self.index])
            self.index += 1
        self.pad_pos = 0

    def next64(self) -> int:
        self.index += 2
        if self.index >= 0x270:
            self.index = 0
        t = self.table
        return (t[self.index] << 32) | t[(self.index + 1) % 0x270]

    def encode(self, value: int) -> int:
        r = self.next64()
        lo = r & 0xDF7DF7DF
        hi = (r >> 32) & 0xF7DF7DF7
        for bit, mask in ((0x200, 0x20), (0x100, 0x800), (0x80, 0x20000), (0x40, 0x800000), (0x20, 0x20000000)):
            if value & bit:
                lo |= mask
        for bit, mask in ((0x10, 0x08), (0x8, 0x200), (0x4, 0x8000), (0x2, 0x200000), (0x1, 0x8000000)):
            if value & bit:
                hi |= mask
        return lo | (hi << 32)

    @staticmethod
    def decode(value: int) -> int:
        out = 0
        hi = value >> 32
        lo = value & 0xFFFFFFFF
        for bit, mask in ((0x01, 0x8000000), (0x02, 0x200000), (0x04, 0x8000), (0x08, 0x200), (0x10, 0x8)):
            if hi & mask:
                out |= bit
        for bit, mask in ((0x20, 0x20000000), (0x40, 0x800000), (0x80, 0x20000), (0x100, 0x800), (0x200, 0x20)):
            if lo & mask:
                out |= bit
        return out

    def pad(self, n: int) -> bytes:
        src = b"".join(struct.pack("<I", v) for v in self.padding)
        out = bytearray()
        while len(out) < n:
            take = min(n - len(out), len(src) - self.pad_pos)
            out += src[self.pad_pos:self.pad_pos + take]
            self.pad_pos = (self.pad_pos + take) % len(src)
        return bytes(out)


def rotl_encode(value: int, control: int) -> int:
    s = control & 0x1F
    if s:
        value = ((value << s) | (value >> (64 - s))) & M64
    return value


def check_data(rnd: "RandomEncoder", crc_seed: int) -> tuple:
    r1 = rnd.next64()
    r2 = rnd.next64()
    enc = rnd.encode(crc_seed)
    b = [0] * 8
    b[0] = rotl_encode(r1, r2)
    b[1] = rotl_encode(b[0], b[0])
    b[2] = rotl_encode(r2, b[1])
    b[3] = rotl_encode(b[2], b[2])
    b[4] = rotl_encode(r1, b[3])
    b[5] = rotl_encode(b[4], b[4])
    b[6] = rotl_encode(b[5], b[5])
    b[7] = rotl_encode(b[6], b[6])
    normal = crc64_normal(struct.pack("<8Q", *b), ~r2 & M64)
    m = [0] * 8
    m[0] = rotl_encode(r1, r2)
    m[1] = rotl_encode(normal, m[0])
    m[2] = rotl_encode(r2, m[1])
    m[3] = rotl_encode(normal, m[2])
    m[4] = rotl_encode(r1, m[3])
    m[5] = rotl_encode(normal, m[4])
    m[6] = rotl_encode(r2, m[5])
    m[7] = rotl_encode(m[6], m[6])
    mirrored = crc64_mirrored(struct.pack("<8Q", *m), ~r1 & M64)
    return normal, mirrored, r1, r2, enc


HEADER_FIELDS = (
    "header_size", "file_size", "pm_crc_comp", "pm_factor", "pm_crc_seed", "pm2_offset", "pm2_id", "pm_offset", "pm_id",
    "header2_offset", "pm_size_comp", "pm_size_uncomp", "pages_amount", "pages_max_id", "unknown_20", "unknown_40",
    "pm_crc_uncomp", "unknown_f800", "unknown_4", "unknown_1", "sections_amount", "sm_crc_uncomp", "sm_size_comp",
    "sm2_id", "sm_id", "sm_size_uncomp", "sm_crc_comp", "sm_factor", "sm_crc_seed", "stream_version", "crc_seed",
    "crc_seed_encoded", "random_seed", "header_crc",
)


def read_file_header(raw: bytes, at: int = 0x80) -> dict:
    page = raw[at:at + 0x400]
    data, fixed = rs_decode(page[:3 * 255], 3, True)
    seqcrc, seqkey, ccrc, clen = struct.unpack_from("<QQQq", data, 0)
    if clen < 0:
        body = data[32:32 - clen]
    else:
        body = decompress(data[32:32 + clen], 0x110)
    out = dict(zip(HEADER_FIELDS, struct.unpack_from("<34Q", body, 0)))
    out["_rs_fixed"] = fixed
    out["_check"] = struct.unpack_from("<5Q", page, 0x3D8)
    out["_seq"] = (seqcrc, seqkey, ccrc, clen)
    out["_raw"] = body
    return out


def read_system_page(raw: bytes, offset: int, csize: int, usize: int, factor: int) -> bytes:
    aligned = (csize + 7) & ~7
    blocks = (aligned * max(1, factor) + SYS_K - 1) // SYS_K
    data, _fixed = rs_decode(raw[offset:offset + blocks * 255], blocks, True)
    body = data[:csize]
    return decompress(body, usize) if csize < usize else body[:usize]


class Section:
    __slots__ = ("name", "size", "max_size", "encryption", "hashcode", "unknown", "encoding", "pages")

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class File2007:
    def __init__(self, raw: bytes):
        self.raw = raw
        self.rs_fixed = 0
        try:
            self.fh = read_file_header(raw)
        except (RSError, CompressError, struct.error, IndexError):
            self.fh = read_file_header(raw, len(raw) - 0x400)
        fh = self.fh
        pm = read_system_page(raw, 0x480 + fh["pm_offset"], fh["pm_size_comp"], fh["pm_size_uncomp"], fh["pm_factor"])
        self.page_list = []
        self.pages = {}
        off = 0
        for k in range(0, len(pm) - 15, 16):
            size, pid = struct.unpack_from("<qq", pm, k)
            self.page_list.append((size, pid))
            self.pages[abs(pid)] = (off + 0x480, size, pid)
            off += size
        smoff = self.pages[fh["sm_id"]][0]
        sm = read_system_page(raw, smoff, fh["sm_size_comp"], fh["sm_size_uncomp"], fh["sm_factor"])
        self.sections = {}
        self.section_order = []
        p = 0
        while p + 64 <= len(sm):
            dsize, maxsize, enc, hashc, nlen, unk, encoding, npages = struct.unpack_from("<8Q", sm, p)
            p += 64
            name = sm[p:p + nlen].decode("utf-16-le", "replace").rstrip("\0")
            p += nlen
            pages = []
            for _ in range(npages):
                pages.append(struct.unpack_from("<7Q", sm, p))
                p += 56
            s = Section(name=name, size=dsize, max_size=maxsize, encryption=enc, hashcode=hashc, unknown=unk, encoding=encoding, pages=pages)
            self.section_order.append(s)
            if name:
                self.sections[name] = s

    def page_data(self, sec: Section, page: tuple) -> bytes:
        _off, _psize, pid, usize, csize, _sum, _crc = page
        addr, fsize, _pid = self.pages[pid]
        aligned = (csize + 7) & ~7
        blocks = (aligned + DATA_K - 1) // DATA_K
        inter = sec.encoding == 4
        data, fixed = rs_decode(self.raw[addr:addr + min(blocks * 255, fsize)], blocks, False, inter, True, None if inter else aligned)
        self.rs_fixed += fixed
        body = data[:csize]
        return decompress(body, usize) if csize < usize else body[:usize]

    def section(self, name: str) -> bytes:
        sec = self.sections[name]
        out = bytearray(sec.size)
        for page in sec.pages:
            start = page[0]
            chunk = self.page_data(sec, page)
            take = min(len(chunk), sec.size - start)
            out[start:start + take] = chunk[:take]
        return bytes(out)

    def meta(self) -> bytes:
        return self.raw[:0x80]


HASHES = {
    "AcDb:Security": 0x4A0204EA, "AcDb:FileDepList": 0x6C4205CA, "AcDb:VBAProject": 0x586E0544, "AcDb:AppInfo": 0x3FA0043E,
    "AcDb:Preview": 0x40AA0473, "AcDb:SummaryInfo": 0x717A060F, "AcDb:RevHistory": 0x60A205B3, "AcDb:AcDbObjects": 0x674C05A9,
    "AcDb:ObjFreeSpace": 0x77E2061F, "AcDb:Template": 0x4A1404CE, "AcDb:Handles": 0x3F6E0450, "AcDb:Classes": 0x3F54045F,
    "AcDb:AuxHeader": 0x54F0050A, "AcDb:Header": 0x32B803D9, "AcDb:AppInfoHistory": 0x96DE0737,
}
MAP_ORDER = ("AcDb:AppInfoHistory", "AcDb:AppInfo", "AcDb:Preview", "AcDb:SummaryInfo", "AcDb:RevHistory", "AcDb:AcDbObjects",
             "AcDb:ObjFreeSpace", "AcDb:Template", "AcDb:Handles", "AcDb:Classes", "AcDb:AuxHeader", "AcDb:Header")
FILE_ORDER = ("AcDb:SummaryInfo", "AcDb:Preview", "AcDb:AppInfo", "AcDb:AppInfoHistory", "AcDb:RevHistory", "AcDb:AcDbObjects",
              "AcDb:ObjFreeSpace", "AcDb:Template", "AcDb:Handles", "AcDb:Classes", "AcDb:AuxHeader", "AcDb:Header")
RAW_SECTIONS = {"AcDb:SummaryInfo": 0x80, "AcDb:Preview": 0x400, "AcDb:AppInfo": 0x300, "AcDb:AppInfoHistory": 0x600}
PACKED_SECTIONS = {"AcDb:RevHistory": 0x1000, "AcDb:AcDbObjects": 0xF800, "AcDb:ObjFreeSpace": 0xF800, "AcDb:Template": 0x400,
                   "AcDb:Handles": 0xF800, "AcDb:Classes": 0xF800, "AcDb:AuxHeader": 0x800, "AcDb:Header": 0x800}
PREVIEW_START = bytes.fromhex("1f256d07d43628289d57ca3f9d44102b")
PREVIEW_END = bytes.fromhex("e0da92f82bc9d7d762a835c062bbefd4")
OBJECTS_LEAD = struct.pack("<I", 0x0DCA)


def _align(v: int, a: int) -> int:
    return (v + a - 1) & ~(a - 1)


def system_page_size(n: int) -> int:
    aligned = _align(n, 8)
    size = (aligned * 2 + SYS_K - 1) // SYS_K * 255
    return 0x400 if size < 0x400 else _align(size, 0x20)


def _tu16(s: str) -> bytes:
    return struct.pack("<H", len(s) + 1) + (s + "\0").encode("utf-16-le")


def object_map(entries) -> bytes:
    from app.interchange.dwgcodec.bits import crc8, mc_bytes

    out = bytearray()
    body = bytearray()
    last_h = 0
    last_loc = 0

    def flush() -> None:
        sec = struct.pack(">H", len(body) + 2) + bytes(body)
        out.extend(sec)
        out.extend(struct.pack(">H", crc8(0xC0C1, sec)))

    for handle, loc in sorted(entries):
        item = mc_bytes(handle - last_h, False) + mc_bytes(loc - last_loc, True)
        if len(body) + len(item) + 2 > 2032:
            flush()
            body = bytearray()
            last_h = 0
            last_loc = 0
            item = mc_bytes(handle, False) + mc_bytes(loc, True)
        body += item
        last_h = handle
        last_loc = loc
    if body:
        flush()
    body = bytearray()
    flush()
    return bytes(out)


def default_summary(tdcreate=(0, 0), tdupdate=(0, 0)) -> bytes:
    out = bytearray()
    for _ in range(8):
        out += _tu16("")
    out += bytes(8)
    out += struct.pack("<II", *tdcreate) + struct.pack("<II", *tdupdate)
    out += struct.pack("<H", 0) + bytes(8)
    return bytes(out)


def default_preview() -> bytes:
    return PREVIEW_START + struct.pack("<I", 1) + b"\0" + PREVIEW_END


def default_appinfo() -> bytes:
    out = bytearray(struct.pack("<I", 2))
    out += _tu16("AppInfoDataList")
    out += struct.pack("<I", 3)
    out += bytes(16) + _tu16("1.0")
    out += bytes(16) + _tu16("")
    out += bytes(16) + _tu16('<ProductInformation name ="formCAD" build_version="1.0" registry_version="1.0" install_id_string="formCAD" registry_localeID="1033"/>')
    out += _tu16("1.0.0.0")
    return bytes(out)


def default_auxheader(maint: int, tdcreate=(0, 0), tdupdate=(0, 0), handseed: int = 0, saves: int = 1) -> bytes:
    out = bytearray(b"\xff\x77\x01")
    out += struct.pack("<hhii", 27, maint, saves, -1)
    out += struct.pack("<hhi", saves, 0, 0)
    out += struct.pack("<hhhh", 27, maint, 27, maint)
    out += struct.pack("<hhhhhh", 5, 0x893, 5, 0x893, 0, 1)
    out += bytes(20)
    out += struct.pack("<II", *tdcreate) + struct.pack("<II", *tdupdate)
    out += struct.pack("<ii", handseed if handseed < 0x7FFFFFFF else -1, 0)
    out += struct.pack("<hh", 0, saves)
    out += struct.pack("<iiii", 0, 0, 0, saves)
    out += bytes(16)
    return bytes(out)


def default_objfreespace(nobjects: int, tdupdate=(0, 0)) -> bytes:
    out = bytearray(struct.pack("<iI", 0, nobjects))
    out += struct.pack("<II", *tdupdate)
    out += struct.pack("<IB", 0, 4)
    out += struct.pack("<8I", 0x32, 0, 0x64, 0, 0x200, 0, 0xFFFFFFFF, 0)
    return bytes(out)


def default_template(measurement: int = 0) -> bytes:
    return struct.pack("<H", 1) + b"\0\0" + struct.pack("<H", measurement & 0xFFFF)


def _rebase_preview(data: bytes, page_addr: int) -> bytes:
    if data[:16] != PREVIEW_START or len(data) < 21:
        return data
    count = data[20]
    entries = []
    p = 21
    for _ in range(count):
        code, start, size = struct.unpack_from("<BII", data, p)
        entries.append((p, code, start, size))
        p += 9
    if not entries:
        return data
    base = min(e[2] for e in entries)
    out = bytearray(data)
    for at, code, start, size in entries:
        struct.pack_into("<I", out, at + 1, start - base + page_addr + p)
    return bytes(out)


class _Writer:
    def __init__(self, seed: int):
        self.rnd = RandomEncoder(seed)
        self.crc_seed = 0
        self.pages = []
        self.next_id = 1

    def pad(self, n: int) -> bytes:
        return self.rnd.pad(n)

    def raw_page(self, data: bytes, max_size: int) -> tuple:
        aligned = _align(len(data), 8)
        buf = bytes(data) + self.pad(aligned - len(data))
        blocks = max(1, (aligned + DATA_K - 1) // DATA_K)
        enc = rs_encode(buf, False, False, self.pad)
        psz = max(max_size, aligned)
        fsize = _align(psz + 4 * ((psz + DATA_K - 1) // DATA_K), 0x20)
        fsize = max(fsize, _align(aligned + 4 * blocks, 0x20))
        body = enc[:fsize]
        body += self.pad(fsize - len(body))
        crc = crc64_mirrored(data, update_seed1(self.crc_seed, len(data)))
        return body, len(data), len(data), crc, psz

    def packed_page(self, data: bytes) -> tuple:
        comp = compress(data)
        if len(comp) >= len(data):
            comp = bytes(data)
        aligned = _align(len(comp), 8)
        buf = comp + bytes(aligned - len(comp))
        enc = rs_encode(buf, False, True, self.pad)
        fsize = _align(len(enc), 0x20)
        body = enc + bytes(fsize - len(enc))
        crc = crc64_mirrored(comp, update_seed1(self.crc_seed, len(comp)))
        return body, len(data), len(comp), crc

    def system_page(self, data: bytes) -> tuple:
        usize = len(data)
        psize = system_page_size(usize)
        ucrc = crc64_mirrored(data, update_seed1(self.crc_seed, usize))
        comp = compress(data)
        if len(comp) >= usize:
            comp = bytes(data)
        ccrc = crc64_mirrored(comp, update_seed1(self.crc_seed, len(comp)))
        aligned = _align(len(comp), 8)
        unit = comp + bytes(aligned - len(comp))
        max_blocks = psize // 255
        factor = max(1, (max_blocks * SYS_K) // aligned)
        buf = unit * factor
        enc = rs_encode(buf, True, True, self.pad)
        body = enc + self.pad(psize - len(enc))
        return body, usize, len(comp), ucrc, ccrc, factor


def _objects_stream(objects) -> tuple:
    out = bytearray(OBJECTS_LEAD)
    entries = []
    for item in objects:
        if isinstance(item, dict):
            handle = item["handle"]
            data = item.get("data", item.get("bytes"))
        else:
            handle, data = item
        if isinstance(handle, dict):
            handle = handle.get("ref", handle.get("value", 0))
        entries.append((handle, len(out)))
        out += data
    return bytes(out), entries


def _split_pages(data: bytes, max_size: int) -> list:
    if not data:
        return []
    out = []
    pos = 0
    n = len(data)
    while pos < n:
        end = min(n, pos + max_size)
        out.append((pos, data[pos:end]))
        pos = end
    return out


def write_file_2007(ver, header_rec, classes, objects, maint: int | None = None, extras: dict | None = None, seed: int | None = None) -> bytes:
    from app.interchange.dwgcodec import header as hdr

    if ver not in (2007, "AC1021", b"AC1021"):
        raise ValueError("write_file_2007 writes DWG 2007 only")
    extras = dict(extras or {})
    meta_in = extras.pop("meta", None)
    if maint is None:
        maint = meta_in[0x0B] if meta_in else 0
    header_rec = header_rec or {}
    tdc = (header_rec.get("TDCREATE_DAY", 0), header_rec.get("TDCREATE_MS", 0))
    tdu = (header_rec.get("TDUPDATE_DAY", 0), header_rec.get("TDUPDATE_MS", 0))
    hs = header_rec.get("HANDSEED", 0)
    hs = hs.get("ref", 0) if isinstance(hs, dict) else int(hs or 0)
    objdata, entries = _objects_stream(objects)
    sections = {
        "AcDb:Header": hdr.encode_header(header_rec, 2007, maint) if header_rec else extras.get("AcDb:Header", b""),
        "AcDb:Classes": hdr.encode_classes(classes, 2007, maint) if isinstance(classes, dict) else bytes(classes),
        "AcDb:AcDbObjects": objdata,
        "AcDb:Handles": object_map(entries),
        "AcDb:Template": default_template(header_rec.get("MEASUREMENT", 0) or 0),
        "AcDb:AuxHeader": default_auxheader(maint, tdc, tdu, hs),
        "AcDb:ObjFreeSpace": default_objfreespace(len(entries), tdu),
        "AcDb:RevHistory": struct.pack("<4I", 0, 0, 1, 0),
        "AcDb:SummaryInfo": default_summary(tdc, tdu),
        "AcDb:Preview": default_preview(),
        "AcDb:AppInfo": default_appinfo(),
    }
    for name, data in extras.items():
        if data is None:
            sections.pop(name, None)
        else:
            sections[name] = bytes(data)
    if seed is None:
        seed = int.from_bytes(struct.pack("<II", *tdu), "little") ^ 0x5A17C3D2E4B69081
    w = _Writer(seed & M64)
    fh = {}
    fh["sm_crc_seed"] = w.rnd.encode(0)
    fh["pm_crc_seed"] = w.rnd.encode(0)
    check = check_data(w.rnd, 0)
    fh["crc_seed_encoded"] = w.rnd.encode(0)

    plan = []
    for name in FILE_ORDER:
        if name not in sections:
            continue
        data = sections[name]
        if name in RAW_SECTIONS:
            max_size = max(RAW_SECTIONS[name], _align(len(data), 0x80))
            plan.append((name, max_size, 1, [(0, data)] if data else []))
        else:
            max_size = PACKED_SECTIONS.get(name, 0xF800)
            plan.append((name, max_size, 4, _split_pages(data, max_size)))
    for name in sorted(set(sections) - set(FILE_ORDER)):
        data = sections[name]
        plan.append((name, 0xF800, 4, _split_pages(data, 0xF800)))

    page_count = sum(len(p[3]) for p in plan)
    pm_entries = page_count + 4
    pm_psize = system_page_size(16 * pm_entries)

    layout = []
    addr = 0x480 + pm_psize
    sec_entries = {}
    pid = 1
    meta_addr = {}
    for name, max_size, encoding, chunks in plan:
        pages = []
        for start, chunk in chunks:
            if encoding == 1:
                if name == "AcDb:Preview":
                    chunk = _rebase_preview(chunk, addr)
                body, usize, csize, crc, psz = w.raw_page(chunk, max_size)
            else:
                body, usize, csize, crc = w.packed_page(chunk)
                psz = max(max_size, usize) if len(chunks) == 1 else usize
            checksum = page_checksum(w.crc_seed, chunk)
            layout.append((pid, addr, body))
            meta_addr.setdefault(name, addr)
            pages.append((start, psz, pid, usize, csize, checksum, crc))
            addr += len(body)
            pid += 1
        sec_entries[name] = (len(sections[name]), max_size, encoding, pages)

    smap = bytearray()
    order = [n for n in MAP_ORDER if n in sec_entries] + [n for n in sec_entries if n not in MAP_ORDER]
    for name in order:
        size, max_size, encoding, pages = sec_entries[name]
        nm = (name + "\0").encode("utf-16-le")
        smap += struct.pack("<8Q", size, max_size, 0, HASHES.get(name, 0), len(nm), 0, encoding, len(pages)) + nm
        for pg in pages:
            smap += struct.pack("<7Q", *pg)
    smap += struct.pack("<8Q", 0, 0xF800, 0, 0, 0, 0, 4, 0)
    sm_body, sm_u, sm_c, sm_ucrc, sm_ccrc, sm_factor = w.system_page(bytes(smap))
    sm_id = pid
    sm2_id = pid + 1
    pm_id = pid + 2
    pm2_id = pid + 3
    layout.append((sm_id, addr, sm_body))
    addr += len(sm_body)
    layout.append((sm2_id, addr, sm_body))
    addr += len(sm_body)
    pm2_addr = addr
    pmap = bytearray(struct.pack("<qq", pm_psize, pm_id))
    for lid, _a, body in layout:
        pmap += struct.pack("<qq", len(body), lid)
    pmap += struct.pack("<qq", pm_psize, pm2_id)
    if len(pmap) != 16 * pm_entries:
        raise ValueError("page map size mismatch")
    pm_body, pm_u, pm_c, pm_ucrc, pm_ccrc, pm_factor = w.system_page(bytes(pmap))
    if len(pm_body) != pm_psize:
        raise ValueError("page map page size mismatch")
    header2_addr = pm2_addr + pm_psize
    file_size = header2_addr + 0x400

    fh.update(
        header_size=0x70, file_size=file_size, pm_crc_comp=pm_ccrc, pm_factor=pm_factor, pm2_offset=pm2_addr - 0x480,
        pm2_id=pm2_id, pm_offset=0, pm_id=pm_id, header2_offset=header2_addr - 0x480, pm_size_comp=pm_c, pm_size_uncomp=pm_u,
        pages_amount=pm_entries, pages_max_id=pm2_id, unknown_20=0x20, unknown_40=0x40, pm_crc_uncomp=pm_ucrc,
        unknown_f800=0xF800, unknown_4=4, unknown_1=1, sections_amount=len(order) + 1, sm_crc_uncomp=sm_ucrc, sm_size_comp=sm_c,
        sm2_id=sm2_id, sm_id=sm_id, sm_size_uncomp=sm_u, sm_crc_comp=sm_ccrc, sm_factor=sm_factor, stream_version=0x60100,
        crc_seed=0, random_seed=seed & M64, header_crc=0,
    )
    hdr_page = _file_header_page(w, fh, check)

    meta = bytearray(meta_in[:0x80]) if meta_in else bytearray(0x80)
    if not meta_in:
        meta[0x0C] = 3
        meta[0x11] = 27
        meta[0x13:0x15] = struct.pack("<H", 30)
        meta[0x28:0x2C] = struct.pack("<I", 0x80)
    meta[0:6] = b"AC1021"
    meta[6:0x0B] = bytes(5)
    meta[0x0B] = maint & 0xFF
    meta[0x0D:0x11] = struct.pack("<I", meta_addr.get("AcDb:Preview", 0))
    meta[0x20:0x24] = struct.pack("<I", meta_addr.get("AcDb:SummaryInfo", 0))
    meta[0x24:0x28] = struct.pack("<I", meta_addr.get("AcDb:VBAProject", 0))
    meta[0x2C:0x30] = struct.pack("<I", meta_addr.get("AcDb:AppInfo", 0))
    meta[0x30:0x34] = struct.pack("<I", meta_addr.get("AcDb:AppInfoHistory", 0))

    out = bytearray(meta)
    out += hdr_page
    out += pm_body
    for _lid, a, body in layout:
        if len(out) != a:
            raise ValueError("page layout mismatch")
        out += body
    out += pm_body
    out += hdr_page
    if len(out) != file_size:
        raise ValueError("file size mismatch")
    return bytes(out)


def _file_header_page(w: _Writer, fh: dict, check: tuple) -> bytes:
    vals = [fh[k] for k in HEADER_FIELDS]
    body = bytearray(struct.pack("<34Q", *vals))
    crc = crc64_normal(body, update_seed2(0, len(body)))
    struct.pack_into("<Q", body, 0x108, crc)
    comp = compress(bytes(body))
    if len(comp) < len(body):
        data = comp
        clen = len(comp)
    else:
        data = bytes(body)
        clen = -len(body)
    ccrc = crc64_normal(data, update_seed2(0, len(data)))
    seqkey = w.rnd.next64()
    seq2 = rotl_encode(seqkey, seqkey)
    seqcrc = crc64_normal(struct.pack("<QQ", seqkey, seq2), update_seed1(0, 16))
    block = bytearray(struct.pack("<QQQq", seqcrc, seqkey, ccrc, clen)) + data
    block += w.pad(_align(len(block), 8) - len(block))
    total = 3 * SYS_K
    buf = bytearray()
    while len(buf) + len(block) <= total:
        buf += block
    buf += w.pad(total - len(buf))
    enc = rs_encode(bytes(buf), True, True)
    page = bytearray(enc + w.pad(0x3D8 - len(enc)))
    page += struct.pack("<5Q", *check)
    return bytes(page)
