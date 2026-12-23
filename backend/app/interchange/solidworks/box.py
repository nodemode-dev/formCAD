"""Both containers of the SolidWorks formats, worked out from sample files.

Older files are OLE compound files. A stream whose name ends in __ZLB or __Zip holds blocks: a 16 byte mark, the plain size, the
packed size and zlib data. Newer files are a run of records like the entries of a zip archive, with a 4 byte key before each:
version 14 00, 06 00 08 00, a number, a checksum, the packed size, the plain size, the length of the name, the name with the two
halves of every byte swapped, and raw deflate data."""

import struct
import zlib

from app.interchange import compound
from app.interchange.errors import InterchangeError

MARK = bytes.fromhex("231dd571da8148a2a85898b21b89ef99")
ENTRY = b"\x14\x00\x06\x00\x08\x00"
MAX_STREAM = 512 * 1024 * 1024
MAX_STREAMS = 20_000


class Box:
    def __init__(self, data):
        self.ole = None
        self.at = {}
        if data[:8] == compound.MAGIC:
            self.ole = compound.Compound(data)
            for n in self.ole.names():
                short = n[: -len("__ZLB")] if n.endswith(("__ZLB", "__Zip", "__zip")) else n
                self.at.setdefault(short, n)
            return
        self.data = data
        i = data.find(ENTRY)
        while i >= 0 and len(self.at) < MAX_STREAMS:
            step = 1
            if i + 26 <= len(data):
                _num, _sum, packed, plain, size = struct.unpack_from("<5I", data, i + 6)
                start = i + 26 + size
                if 0 < size < 1024 and start + packed <= len(data):
                    name = bytes(((c << 4) | (c >> 4)) & 255 for c in data[i + 26 : start]).decode("utf-8", "replace")
                    if "\0" not in name and name not in self.at and (sound(data[start : start + min(packed, 4096)]) if packed else not plain):
                        self.at[name] = (start, packed, plain)
                        step = 26 + size + packed
            i = data.find(ENTRY, i + step)
        if not self.at:
            raise InterchangeError("The file is not a SolidWorks file FormCAD knows.", "unknown")

    def names(self):
        return list(self.at)

    def has(self, name):
        return name in self.at

    def read(self, name, limit=MAX_STREAM):
        """A stream with its packing undone."""
        at = self.at.get(name)
        if at is None:
            return b""
        if self.ole is not None:
            raw = self.ole.read(at, limit)
            return b"".join(unpack(raw, 0, len(raw), limit)) if raw[:16] == MARK else raw
        start, packed, plain = at
        if plain > limit:
            raise InterchangeError("A part of the file is larger than allowed.", "toobig")
        return compound.inflate(self.data[start : start + packed], min(limit, max(plain, 1)), -15) if packed else b""


def sound(head):
    try:
        zlib.decompressobj(-15).decompress(head, 65536)
        return True
    except zlib.error:
        return False


def unpack(raw, i, end, limit):
    """The blocks after a mark. The mark may come once or before every block."""
    total = 0
    while i + 8 <= end:
        if raw[i : i + 16] == MARK:
            i += 16
            if i + 8 > end:
                return
        plain, packed = struct.unpack_from("<II", raw, i)
        i += 8
        if not packed or i + packed > end:
            return
        total += plain
        if total > limit:
            raise InterchangeError("A part of the file is larger than allowed.", "toobig")
        yield compound.inflate(raw[i : i + packed], max(plain, 1))
        i += packed


def sections(raw, limit=MAX_STREAM):
    """The solid model streams: sections with their own length, each a mark and blocks."""
    i = 0
    while i + 28 <= len(raw):
        size = struct.unpack_from("<I", raw, i)[0]
        if size < 24 or raw[i + 4 : i + 20] != MARK or i + 4 + size > len(raw):
            return
        yield b"".join(unpack(raw, i + 4, i + 4 + size, limit))
        i += 4 + size
