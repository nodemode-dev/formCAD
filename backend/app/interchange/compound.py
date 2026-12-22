import struct
import zlib

from app.interchange.errors import InterchangeError

MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
END = 0xFFFFFFF0
MAX_FILE = 1024 * 1024 * 1024
MAX_ENTRIES = 200_000


def damaged(what="The compound file is damaged."):
    return InterchangeError(what, "damaged")


def load(path, limit=MAX_FILE):
    with open(path, "rb") as fh:
        data = fh.read(limit + 1)
    if len(data) > limit:
        raise InterchangeError("The file is larger than %d MB." % (limit >> 20), "toobig")
    return data


def inflate(data, limit, wbits=15):
    """Deflated data, up to a limit. More than that is an error, not a slow machine."""
    d = zlib.decompressobj(wbits)
    try:
        out = d.decompress(data, limit + 1)
    except zlib.error:
        raise damaged("A compressed part of the file is damaged.")
    if len(out) > limit:
        raise InterchangeError("A compressed part of the file is larger than allowed.", "toobig")
    return out


class Compound:
    """The streams of an OLE compound file, by path. The layout is the published MS-CFB one."""

    def __init__(self, data):
        self.b = b = data
        if b[:8] != MAGIC or len(b) < 1024:
            raise damaged()
        try:
            shift, small = struct.unpack_from("<HH", b, 30)
            if shift not in (9, 12) or small != 6:
                raise damaged()
            self.ss = 1 << shift
            self.first_dir = struct.unpack_from("<I", b, 48)[0]
            self.cut, mini, _n, more, _m = struct.unpack_from("<5I", b, 56)
            self.count = (len(b) + self.ss - 1) // self.ss
            fat_at = [i for i in struct.unpack_from("<109I", b, 76) if i < END]
            seen = set()
            while more < END and more not in seen and len(seen) < self.count:
                seen.add(more)
                row = struct.unpack("<%dI" % (self.ss // 4), self._sector(more))
                fat_at += [i for i in row[:-1] if i < END]
                more = row[-1]
            self.fat = []
            for i in fat_at[: self.count]:
                self.fat += struct.unpack("<%dI" % (self.ss // 4), self._sector(i))
            self.entries = self._directory()
            self.mini_fat = self._chain(mini)
            self.mini_fat = struct.unpack("<%dI" % (len(self.mini_fat) // 4), self.mini_fat)
            self.mini = self._chain(self.root_start)
        except (struct.error, IndexError):
            raise damaged()

    def _sector(self, i):
        s = self.b[(i + 1) * self.ss : (i + 2) * self.ss]
        return s if len(s) == self.ss else s + b"\0" * (self.ss - len(s))

    def _chain(self, i, size=None):
        out, n = [], 0
        most = self.count if size is None else size // self.ss + 1
        while i < len(self.fat) and n < most:
            out.append(self._sector(i))
            i = self.fat[i]
            n += 1
        return b"".join(out)

    def _directory(self):
        raw = self._chain(self.first_dir)
        rows = []
        for k in range(0, min(len(raw), MAX_ENTRIES * 128), 128):
            e = raw[k : k + 128]
            n = min(struct.unpack_from("<H", e, 64)[0], 64)
            size = struct.unpack_from("<Q", e, 120)[0]
            if self.ss == 512:
                size &= 0xFFFFFFFF
            rows.append((e[: max(0, n - 2)].decode("utf-16-le", "replace"), e[66], *struct.unpack_from("<3I", e, 68), struct.unpack_from("<I", e, 116)[0], size))
        if not rows:
            raise damaged()
        self.root_start = rows[0][5]
        out, stack, seen = {}, [(rows[0][4], "")], set()
        while stack:
            i, base = stack.pop()
            if i >= len(rows) or i in seen:
                continue
            seen.add(i)
            name, kind, left, right, child, start, size = rows[i]
            stack += [(left, base), (right, base)]
            if kind == 1:
                stack.append((child, base + name + "/"))
            elif kind == 2:
                out[base + name] = (start, size)
        return out

    def names(self):
        return list(self.entries)

    def read(self, name, limit=MAX_FILE):
        got = self.entries.get(name)
        if got is None:
            return b""
        start, size = got
        if size > limit or size > len(self.b):
            raise damaged("A stream of the compound file is larger than the file.")
        if size >= self.cut:
            return self._chain(start, size)[:size]
        out, n = [], 0
        while start < len(self.mini_fat) and n * 64 < size + 64:
            out.append(self.mini[start * 64 : start * 64 + 64])
            start = self.mini_fat[start]
            n += 1
        return b"".join(out)[:size]


def properties(data):
    """The sections of an OLE property set stream: a list of {number or name: value}, by the published MS-OLEPS layout."""
    out = []
    try:
        count = min(struct.unpack_from("<I", data, 24)[0], 8)
        for s in range(count):
            base = struct.unpack_from("<I", data, 28 + 20 * s + 16)[0]
            n = min(struct.unpack_from("<I", data, base + 4)[0], 4096)
            at = [struct.unpack_from("<II", data, base + 8 + 8 * i) for i in range(n)]
            page, names, row = 1252, {}, {}
            for pid, off in at:
                if pid == 1:
                    page = struct.unpack_from("<H", data, base + off + 4)[0]
            wide = page == 1200
            enc = "utf-16-le" if wide else {65001: "utf-8", 932: "cp932", 936: "gbk", 949: "cp949", 950: "cp950"}.get(page, "cp%d" % page)
            text = lambda b: b.decode(enc if _known(enc) else "cp1252", "replace").split("\0")[0]
            for pid, off in at:
                p = base + off
                if pid == 0:
                    k = min(struct.unpack_from("<I", data, p)[0], 4096)
                    p += 4
                    for _ in range(k):
                        num, size = struct.unpack_from("<II", data, p)
                        size = size * 2 if wide else size
                        names[num] = text(data[p + 8 : p + 8 + size])
                        p += 8 + size
                        if wide:
                            p += -size % 4
                    continue
                kind = struct.unpack_from("<I", data, p)[0]
                if kind in (2, 18):
                    row[pid] = struct.unpack_from("<h", data, p + 4)[0]
                elif kind in (3, 19, 22, 23):
                    row[pid] = struct.unpack_from("<i", data, p + 4)[0]
                elif kind == 5:
                    row[pid] = struct.unpack_from("<d", data, p + 4)[0]
                elif kind == 11:
                    row[pid] = bool(struct.unpack_from("<H", data, p + 4)[0])
                elif kind in (30, 31):
                    size = struct.unpack_from("<I", data, p + 4)[0]
                    raw = data[p + 8 : p + 8 + min(size * (2 if kind == 31 else 1), 1 << 20)]
                    row[pid] = raw.decode("utf-16-le", "replace").split("\0")[0] if kind == 31 else text(raw)
                elif kind == 64:
                    ticks = struct.unpack_from("<Q", data, p + 4)[0]
                    row[pid] = ("time", ticks)
            out.append({names.get(k, k): v for k, v in row.items()})
    except (struct.error, IndexError, UnicodeError):
        pass
    return out


def _known(enc):
    import codecs

    try:
        codecs.lookup(enc)
        return True
    except LookupError:
        return False
