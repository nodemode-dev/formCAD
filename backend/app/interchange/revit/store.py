"""The outside of a Revit file: a compound file whose large streams are cut into pages with check bytes, and whose pages hold
deflated blocks. The description of every class is stored in the file itself (`schema.py`)."""

import struct
import zlib

from app.interchange import compound
from app.interchange.errors import InterchangeError

DATA, PAGE = 64896, 65249
MARK = b"\x1f\x8b\x08\0\0\0\0\0"
MAX_OUT = 3 << 30
MAX_BLOCK = 256 << 20
HEADERS, ELEMENTS, PICTURES = 101, 102, 103


def flat(data: bytes) -> bytes:
    """The stream without the check bytes that end every page."""
    if len(data) <= DATA:
        return data
    return b"".join(data[i:i + DATA] for i in range(0, len(data), PAGE))


def member(data, at: int) -> tuple:
    d = zlib.decompressobj(31)
    try:
        out = d.decompress(data[at:], MAX_BLOCK)
    except zlib.error as err:
        raise InterchangeError("The Revit file is damaged (%s)." % err, "badfile")
    if not d.eof:
        raise InterchangeError("The Revit file is damaged or cut short.", "badfile")
    return out, len(data) - len(d.unused_data)


class Store:
    def __init__(self, path: str):
        self.box = compound.Compound(compound.load(path))
        self.names = self.box.names()

    def raw(self, name: str) -> bytes:
        return self.box.read(name) if name in self.names else b""

    def whole(self, name: str) -> bytes:
        """The content of a stream that is one deflated block."""
        data = flat(self.raw(name))
        at = data.find(MARK)
        return member(data, at)[0] if at >= 0 else b""

    def blocks(self):
        """Runs of element records: kind and bytes. A long record goes on in the next block."""
        total = 0
        for name in self.names:
            if not name.startswith("Partitions/"):
                continue
            data = flat(self.raw(name))
            open_runs, i = {}, 12
            view = memoryview(data)
            while True:
                k = data.find(MARK, i)
                if k < 32:
                    break
                head = struct.unpack_from("<HIHIIIII", data, k - 32)
                flags, kind = head[3], head[7]
                out, i = member(view, k)
                total += len(out)
                if total > MAX_OUT:
                    raise InterchangeError("The Revit file holds more than 3 GB of data.", "too_large")
                if not flags & 1 and open_runs.get(kind):
                    yield kind, b"".join(open_runs.pop(kind))
                open_runs.setdefault(kind, []).append(out)
                if not flags & 2:
                    yield kind, b"".join(open_runs.pop(kind))
            for kind, rows in open_runs.items():
                yield kind, b"".join(rows)
