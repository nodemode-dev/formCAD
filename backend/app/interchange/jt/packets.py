"""The packed lists of whole numbers inside a JT file. Three generations: version 8, version 9 and version 10."""

from bisect import bisect_right

import numpy as np

from app.interchange.jt.box import JtError

NULL, BITS, HUFFMAN, ARITHMETIC, CHOPPER, FRONT = 0, 1, 2, 3, 4, 5
MAX_VALUES = 60_000_000
DEEP = 8
EMPTY = np.zeros(0, dtype=np.int64)


def bit_text(words, n):
    """The first n bits of big-endian words as a string of 0 and 1."""
    return bin(int.from_bytes(b"\1" + np.asarray(words, dtype=">u4").tobytes(), "big"))[3:3 + n]


def signed(s):
    v = int(s, 2) if s else 0
    return v - (1 << len(s)) if s and s[0] == "1" else v


def wrap(a):
    """Back into 32 bits with a sign."""
    return ((np.asarray(a, dtype=np.int64) + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def wrap64(values):
    return np.array([((int(x) + (1 << 63)) & 0xFFFFFFFFFFFFFFFF) - (1 << 63) for x in values], dtype=np.int64)


def words_of(c, nbits):
    if nbits < 0 or nbits > 8 * c.left():
        raise JtError("A packed list is longer than the data that follows.")
    n = (nbits + 31) // 32
    return np.frombuffer(c.raw(4 * n), dtype=c.e + "u4")


def fixed(s, at, width, n, low):
    if width == 0:
        return np.full(n, low, dtype=np.int64)
    if width > 64 or at + width * n > len(s):
        raise JtError("A packed list ends early.")
    if width > 32:
        return wrap64([(int(s[k:k + 32], 2) | int(s[k + 32:k + width], 2) << 32) + low for k in range(at, at + width * n, width)])
    b = np.frombuffer(s[at:at + width * n].encode("ascii"), dtype=np.uint8).reshape(n, width) - 48
    return b.astype(np.int64) @ (1 << np.arange(width - 1, -1, -1, dtype=np.int64)) + low


def steps(s, n):
    """Version 8: before each value, the change of its width in steps of two bits."""
    out, i, w = [], 0, 0
    try:
        for _ in range(n):
            if s[i] == "0":
                i += 1
            else:
                up = s[i + 1]
                j = s.index("0" if up == "1" else "1", i + 1)
                w += 2 * (j - i - 1) if up == "1" else -2 * (j - i - 1)
                i = j + 1
                if not 0 <= w <= 32:
                    raise JtError("A packed list has a width out of range.")
            if w:
                v = int(s[i:i + w], 2)
                out.append(v - (1 << w) if s[i] == "1" else v)
                i += w
            else:
                out.append(0)
    except (IndexError, ValueError):
        raise JtError("A packed list ends early.")
    return np.array(out, dtype=np.int64)


def nibbles(s, i):
    """Version 10: a number in groups of four bits, the lowest first, each followed by a bit that says whether more come."""
    v = k = 0
    while True:
        if i + 5 > len(s) or k > 60:
            raise JtError("A packed list ends early.")
        v |= int(s[i:i + 4], 2) << k
        k += 4
        i += 5
        if s[i - 1] == "0":
            break
    if v >> (k - 1):
        v -= 1 << k
    return v, i


def whole64(s, i):
    """A number of 64 bits, its lower half first."""
    if i + 64 > len(s):
        raise JtError("A packed list ends early.")
    v = int(s[i:i + 32], 2) | int(s[i + 32:i + 64], 2) << 32
    return v - (1 << 64) if v >> 63 else v


def blocks(s, n, major, wide_values=False):
    """Versions 9 and 10: one width for all, or runs of values that share a width."""
    if not s:
        raise JtError("A packed list is empty.")
    if s[0] == "0":
        if wide_values:
            low, high, i = whole64(s, 1), whole64(s, 65), 129
        elif major >= 10:
            low, i = nibbles(s, 1)
            high, i = nibbles(s, i)
        else:
            a, b = int(s[1:7] or "0", 2), int(s[7:13] or "0", 2)
            low, high, i = signed(s[13:13 + a]), signed(s[13 + a:13 + a + b]), 13 + a + b
        if high < low:
            raise JtError("A packed list has its limits the wrong way round.")
        return fixed(s, i, (high - low).bit_length(), n, low)
    if major >= 10:
        mean, i = (whole64(s, 1), 65) if wide_values else nibbles(s, 1)
        wide, long = 4, 4
    else:
        mean, wide, long, i = signed(s[1:33]), int(s[33:36] or "0", 2), int(s[36:39] or "0", 2), 39
        if not wide or not long:
            raise JtError("A packed list is damaged.")
    ends = (-(1 << (wide - 1)), (1 << (wide - 1)) - 1)
    out, w = [], 0
    end = len(s)
    while len(out) < n:
        while True:
            if i + wide > end:
                raise JtError("A packed list ends early.")
            step = signed(s[i:i + wide])
            i += wide
            w += step
            if step not in ends:
                break
        if not 0 <= w <= 64:
            raise JtError("A packed list has a width out of range.")
        run = int(s[i:i + long] or "0", 2)
        i += long
        if i + run * w > end:
            raise JtError("A packed list ends early.")
        if w == 0:
            out.extend([mean] * run)
            if not run and i >= end:
                raise JtError("A packed list ends early.")
        else:
            half, full = 1 << (w - 1), 1 << w
            for _ in range(run):
                v = int(s[i:i + w], 2) if w <= 32 else int(s[i:i + 32], 2) | int(s[i + 32:i + w], 2) << 32
                out.append((v - full if v >= half else v) + mean)
                i += w
    return wrap64(out[:n]) if max(map(abs, out), default=0) >> 62 else np.array(out[:n], dtype=np.int64)


class Table:
    """How often each value comes, for the arithmetic coder."""

    def __init__(self, rows):
        self.cum, self.rows, total = [], [], 0
        for escape, count, value, follow in rows:
            if count <= 0:
                continue
            self.cum.append(total)
            self.rows.append((total, total + count, escape, value, follow))
            total += count
        self.total = total
        if not 0 < total <= 0xFFFF + 1:
            raise JtError("A table of frequencies is damaged.")
        self.direct = None

    def find(self, x):
        if x >= self.total:
            raise JtError("A packed list is damaged.")
        return self.rows[bisect_right(self.cum, x) - 1]


def arithmetic(s, tables, n_symbols, n_values, extra, dtype=np.int64):
    """The arithmetic coder with 16-bit limits."""
    s = s + "0" * 64
    code, at, end = int(s[:16], 2), 16, len(s)
    low, high = 0, 0xFFFF
    out, k, table = [], 0, tables[0]
    extra = extra.tolist() if len(extra) else []
    single = len(tables) == 1
    direct = None
    if single and table.total < 4096 and n_symbols > 2 * table.total:
        direct = [r for r in table.rows for _ in range(r[1] - r[0])]
    total = table.total
    for _ in range(n_symbols):
        span = high - low + 1
        x = ((code - low + 1) * total - 1) // span
        try:
            a, b, escape, value, follow = direct[x] if direct is not None and x >= 0 else table.find(x)
        except IndexError:
            raise JtError("A packed list is damaged.")
        if not escape:
            out.append(value)
        elif single or table is tables[0]:
            if k >= len(extra):
                raise JtError("A packed list has fewer rare values than it needs.")
            out.append(extra[k])
            k += 1
        high = low + span * b // total - 1
        low = low + span * a // total
        while True:
            if (high ^ low) & 0x8000:
                if low & 0x4000 and not high & 0x4000:
                    code ^= 0x4000
                    low &= 0x3FFF
                    high |= 0x4000
                else:
                    break
            if at >= end:
                raise JtError("A packed list ends early.")
            low = (low << 1) & 0xFFFF
            high = (high << 1) & 0xFFFF | 1
            code = (code << 1) & 0xFFFF | (s[at] == "1")
            at += 1
        if not single:
            if not 0 <= follow < len(tables):
                raise JtError("A packed list refers to a table that is not there.")
            table = tables[follow]
            total = table.total
    if len(out) != n_values:
        raise JtError("A packed list has another length than it says.")
    return np.array(out, dtype=dtype)


class BitCursor:
    def __init__(self, c):
        self.c, self.start = c, c.i
        self.text, self.at = "", 0

    def bits(self, n):
        while len(self.text) - self.at < n:
            chunk = bytes(self.c.b[self.start + len(self.text) // 8:self.start + len(self.text) // 8 + 4096])
            if not chunk:
                raise JtError("A table of frequencies ends early.")
            self.text += bin(int.from_bytes(b"\1" + chunk, "big"))[3:]
        v = int(self.text[self.at:self.at + n], 2) if n else 0
        self.at += n
        return v

    def long(self, n):
        """More than 32 bits stand with their lower 32 first."""
        if n <= 32:
            return self.bits(n)
        low = self.bits(32)
        return low | self.bits(n - 32) << 32

    def close(self):
        self.c.i = self.start + (self.at + 7) // 8


def low32(v):
    return v - (1 << 32) if v >> 31 else v


def table_two(c, wide=False):
    """Versions 9 and 10: one table. Version 9 numbers its symbols and marks a rare value with 0, version 10 has a mark of one bit."""
    b = BitCursor(c)
    n = b.bits(16)
    sb = b.bits(6) if c.major < 10 else 1
    cb, vb = b.bits(6), b.bits(6 if c.major < 10 else 7)
    low = b.long(64) if wide else low32(b.bits(32))
    if wide and low >> 63:
        low -= 1 << 64
    rows = []
    for _ in range(n):
        e = b.bits(sb)
        k = b.bits(cb)
        rows.append((e == 0 if c.major < 10 else e == 1, k, b.long(vb) + low, 0))
    b.close()
    return [Table(rows)]


def tables_one(c):
    """Version 8: one or two tables; an entry names the table for the next symbol."""
    b = BitCursor(c)
    n_tables = b.bits(8)
    if not 1 <= n_tables <= 2:
        raise JtError("A table of frequencies is damaged.")
    out, vb, low = [], 0, 0
    for t in range(n_tables):
        n = b.bits(32)
        sb, cb = b.bits(6), b.bits(6)
        if t == 0:
            vb = b.bits(6)
        nb = b.bits(6)
        if t == 0:
            low = low32(b.bits(32))
        if n > 1 << 20:
            raise JtError("A table of frequencies is damaged.")
        rows = []
        for _ in range(n):
            sym = b.bits(sb) - 2
            k = b.bits(cb)
            v = b.bits(vb) + low if t == 0 else None
            follow = b.bits(nb)
            rows.append([sym, k, v, follow])
        out.append(rows)
    b.close()
    names = {r[0]: r[2] for r in out[0]}
    return [Table([(r[0] == -2, r[1], names.get(r[0], 0), r[3]) for r in rows]) for rows in out]


def one(c, depth=0):
    """A packed list of version 8."""
    if depth > DEEP:
        raise JtError("A packed list is nested too deeply.")
    kind = c.u8()
    if kind == NULL:
        n = c.count(4)
        return np.frombuffer(c.raw(4 * n), dtype=c.e + "i4").astype(np.int64)
    if kind == BITS:
        nbits, n = c.i32(), c.i32()
        if c.count(4) != (max(nbits, 0) + 31) // 32:
            raise JtError("A packed list is damaged.")
        s = bit_text(words_of(c, nbits), nbits)
        if not 0 <= n <= len(s):
            raise JtError("A packed list has another length than it says.")
        return steps(s, c.spend(n))
    if kind in (HUFFMAN, ARITHMETIC):
        tables = tables_one(c)
        rare = c.i32()
        extra = one(c, depth + 1) if rare > 0 else EMPTY
        nbits, n = c.i32(), c.i32()
        symbols = c.i32() if len(tables) > 1 else n
        if c.count(4) != (max(nbits, 0) + 31) // 32 or not 0 <= n <= MAX_VALUES or not n <= symbols <= 2 * n:
            raise JtError("A packed list is damaged.")
        c.spend(symbols)
        s = bit_text(words_of(c, nbits), nbits)
        if kind == HUFFMAN:
            if len(tables) > 1:
                raise JtError("The file uses a coding of old JT files that is not read.")
            return huffman(s, tables[0], n, extra)
        return arithmetic(s, tables, symbols, n, extra)
    raise JtError("A packed list uses a coding that is not known.")


def huffman(s, table, n, extra):
    """Version 8: a code of its own for each value. The file does not store which of two equally rare branches comes first, so
    the ways to build the tree are tried until every value comes as often as the table says."""
    from collections import Counter

    rows = table.rows
    want = {k: len(extra) if r[2] else r[1] - r[0] for k, r in enumerate(rows)}
    want = Counter({k: n for k, n in want.items() if n})
    for late in (True, False):
        for turn in (False, True):
            codes = tree_codes([r[1] - r[0] for r in rows], late, turn)
            got = coded(s, codes, n)
            if got is None or Counter(got) != want:
                continue
            out, k = [], 0
            for g in got:
                if rows[g][2]:
                    if k >= len(extra):
                        raise JtError("A packed list has fewer rare values than it needs.")
                    out.append(int(extra[k]))
                    k += 1
                else:
                    out.append(rows[g][3])
            return np.array(out, dtype=np.int64)
    raise JtError("The file uses a coding of old JT files that is not read.")


def tree_codes(counts, late, turn):
    import heapq

    if len(counts) == 1:
        return {"0": 0}
    heap = [(n, k, k) for k, n in enumerate(counts)]
    heapq.heapify(heap)
    serial = len(counts)
    while len(heap) > 1:
        a, b = heapq.heappop(heap), heapq.heappop(heap)
        pair = (a[2], b[2]) if turn else (b[2], a[2])
        heapq.heappush(heap, (a[0] + b[0], serial if late else -serial, pair))
        serial += 1
    out, stack = {}, [("", heap[0][2])]
    while stack:
        code, node = stack.pop()
        if isinstance(node, tuple):
            stack += [(code + "0", node[0]), (code + "1", node[1])]
        else:
            out[code] = node
    return out


def coded(s, codes, n):
    out, at = [], 0
    longest = max(len(k) for k in codes)
    for _ in range(n):
        for w in range(1, longest + 1):
            g = codes.get(s[at:at + w])
            if g is not None and at + w <= len(s):
                out.append(g)
                at += w
                break
        else:
            return None
    return out if at == len(s) else None


def two(c, depth=0, wide=False, plain=False):
    """A packed list of version 9 or 10; wide for numbers of 64 bits. Exact geometry keeps its rare values plain, meshes pack
    them once more."""
    if depth > DEEP:
        raise JtError("A packed list is nested too deeply.")
    n = c.i32()
    if n == 0:
        return EMPTY
    c.spend(n)
    kind = c.u8()
    if kind == CHOPPER:
        top = c.u8()
        if top == 0:
            return two(c, depth + 1, wide, plain)
        bias, span = c.take("q")[0] if wide else c.i32(), c.u8()
        if not 0 < top <= span <= (64 if wide else 32):
            raise JtError("A packed list is damaged.")
        high = two(c, depth + 1, wide, plain)
        low = two(c, depth + 1, wide, plain)
        if len(high) != n or len(low) != n:
            raise JtError("A packed list has another length than it says.")
        if wide:
            return wrap64([(a | (b << (span - top))) + bias for a, b in zip(low.tolist(), high.tolist())])
        return wrap((low | (high << (span - top))) + bias)
    if kind == FRONT:
        values = two(c, depth + 1, wide, plain).tolist()
        offsets = two(c, depth + 1, wide, plain).tolist()
        return front(values, offsets, n)
    if kind == NULL:
        nbits = c.i32()
        a = words_of(c, nbits)
        if len(a) != (2 * n if wide else n):
            raise JtError("A packed list has another length than it says.")
        if wide:
            return np.frombuffer(a.tobytes(), dtype=c.e + "i8").astype(np.int64)
        return a.astype(np.uint32).view(np.int32).astype(np.int64)
    if kind not in (BITS, ARITHMETIC):
        raise JtError("A packed list uses a coding that is not known.")
    nbits = c.i32()
    words = words_of(c, nbits)
    if kind == BITS:
        got = blocks(bit_text(words, nbits), n, c.major, wide)
        return got if wide else wrap(got)
    tables = table_two(c, wide)
    if c.major >= 10 and not any(r[2] for r in tables[0].rows):
        extra = EMPTY
    elif plain or wide:
        extra = np.array(c.many("q" if wide else "i", c.count(8 if wide else 4)), dtype=np.int64)
    else:
        extra = two(c, depth + 1)
    if nbits == 0 and len(extra) == n:
        return extra
    got = arithmetic(bit_text(words, nbits), tables, n, n, extra, object if wide else np.int64)
    return wrap64(got) if wide else wrap(got)


def reals(c):
    """A packed list of real numbers. Version 8 has a form of its own, later ones pack the 64 bits as whole numbers."""
    if c.major >= 9:
        return two(c, 0, True).view(np.float64)
    kind = c.u8()
    if kind == NULL:
        return np.array(c.many("d", c.count(8)), dtype=np.float64)
    if kind not in (BITS, ARITHMETIC):
        raise JtError("A packed list of real numbers uses a coding that is not read.")
    tables = []
    n = c.i32()
    if not (kind == ARITHMETIC) <= n <= 2:
        raise JtError("A table of frequencies is damaged.")
    if n == 0:
        c.many("d", 2)
        extra = np.array(c.many("d", c.count(8)), dtype=np.float64) if c.i32() > 0 else np.zeros(0)
        nbits, n = c.i32(), c.i32()
        c.raw(4 * c.count(4))
        if nbits or n != len(extra):
            raise JtError("A packed list of real numbers uses a coding that is not read.")
        return extra
    for _ in range(n):
        tables.append([(c.i32(), c.i32(), c.f64(), c.i32()) for _ in range(c.count(20))])
    names = {r[0]: r[2] for r in tables[0]}
    tables = [Table([(r[0] == -2, r[1], names.get(r[0], 0.0), r[3]) for r in rows]) for rows in tables]
    c.many("d", 2)
    extra = np.array(c.many("d", c.count(8))) if c.i32() > 0 else EMPTY
    nbits, n = c.i32(), c.i32()
    symbols = c.i32() if len(tables) > 1 else n
    if c.count(4) != (max(nbits, 0) + 31) // 32 or not 0 <= n <= MAX_VALUES or not n <= symbols <= 2 * n:
        raise JtError("A packed list is damaged.")
    c.spend(symbols)
    return arithmetic(bit_text(words_of(c, nbits), nbits), tables, symbols, n, extra, np.float64)


def front(values, offsets, n):
    """Move to front: a value again from the last sixteen, or a new one."""
    window, out, k = [], [], 0
    if len(offsets) != n:
        raise JtError("A packed list has another length than it says.")
    for o in offsets:
        if o == -1:
            if k >= len(values):
                raise JtError("A packed list has fewer values than it needs.")
            v = values[k]
            k += 1
            window.insert(0, v)
            del window[16:]
        else:
            if not 0 <= o < len(window):
                raise JtError("A packed list is damaged.")
            v = window.pop(o)
            window.insert(0, v)
        out.append(v)
    return np.array(out, dtype=np.int64)


LAG1, LAG2, STRIDE1, STRIDE2, STRIP, RAMP, XOR1, XOR2 = range(8)


def undo(r, how):
    """From differences back to values. The first four stand as they are."""
    if len(r) <= 4:
        return wrap(r)
    if how == LAG1:
        return wrap(np.concatenate([r[:3], np.cumsum(r[3:])]))
    if how == LAG2:
        out = r.copy()
        out[2::2] = np.concatenate([r[2:3], r[2] + np.cumsum(r[4::2])]) if len(r[4::2]) else r[2::2]
        out[3::2] = np.concatenate([r[3:4], r[3] + np.cumsum(r[5::2])]) if len(r[5::2]) else r[3::2]
        return wrap(out)
    v = r.tolist()
    if how == STRIDE1:
        for i in range(4, len(v)):
            v[i] += 2 * v[i - 1] - v[i - 2]
    elif how == STRIDE2:
        for i in range(4, len(v)):
            v[i] += 2 * v[i - 2] - v[i - 4]
    elif how == STRIP:
        for i in range(4, len(v)):
            d = v[i - 2] - v[i - 4]
            v[i] += v[i - 2] + (d if -8 < d < 8 else 2)
    elif how == RAMP:
        for i in range(4, len(v)):
            v[i] += i
    elif how in (XOR1, XOR2):
        k = 1 if how == XOR1 else 2
        for i in range(4, len(v)):
            v[i] ^= v[i - k]
    return wrap(np.array([((x + 0x80000000) & 0xFFFFFFFF) - 0x80000000 for x in v], dtype=np.int64))


def hashed(arrays, seed=0, half=False):
    """The check sum stored beside packed lists (Bob Jenkins, 1996, free to use), over 32-bit or 16-bit words."""
    M = 0xFFFFFFFF
    for k in arrays:
        k = [int(x) & (0xFFFF if half else M) for x in k]
        n = len(k)
        if half:
            k = k + [0] * (n % 2)
            w = [k[i] | (k[i + 1] << 16) for i in range(0, len(k), 2)]
            whole = n // 6
        else:
            w = k
            whole = n // 3
        a = b = 0x9E3779B9
        c = seed
        for i in range(0, 3 * whole, 3):
            a, b, c = mixed((a + w[i]) & M, (b + w[i + 1]) & M, (c + w[i + 2]) & M)
        rest = w[3 * whole:] + [0, 0, 0]
        c = (c + n) & M
        a, b = (a + rest[0]) & M, (b + rest[1]) & M
        if half:
            c = (c + (rest[2] << 16)) & M
        seed = mixed(a, b, c)[2]
    return seed


def mixed(a, b, c):
    M = 0xFFFFFFFF
    a = ((a - b - c) & M) ^ (c >> 13)
    b = ((b - c - a) & M) ^ ((a << 8) & M)
    c = ((c - a - b) & M) ^ (b >> 13)
    a = ((a - b - c) & M) ^ (c >> 12)
    b = ((b - c - a) & M) ^ ((a << 16) & M)
    c = ((c - a - b) & M) ^ (b >> 5)
    a = ((a - b - c) & M) ^ (c >> 3)
    b = ((b - c - a) & M) ^ ((a << 10) & M)
    c = ((c - a - b) & M) ^ (b >> 15)
    return a, b, c
