"""Reads what is left of a damaged container: its parts without the archive's list, and a drawing whose text breaks off or has holes."""
import json
import re
import struct
import zlib

LOCAL = b"PK\x03\x04"
CENTRAL = b"PK\x01\x02"
STEP = 1 << 16
TOP = ("metric", "header", "tables", "spaces", "entities", "next_handle", "tolerances", "relations", "foreign", "parts", "assemblies", "pmi", "graphs")
KEY = re.compile(r'\s*,?\s*"((?:[^"\\]|\\.)*)"\s*:\s*')
KNOWN = re.compile(r'"(%s)"\s*:\s*' % "|".join(TOP))
ROW = re.compile(r'\{"kind"\s*:\s*"')


def _inflate(raw: bytes, at: int, limit: int) -> tuple:
    """The text up to the first byte that makes no sense, and whether it is all of it."""
    z, out, size = zlib.decompressobj(-15), [], 0
    while not z.eof and at < len(raw) and size <= limit:
        piece = raw[at:at + STEP]
        before = z.copy()
        try:
            out.append(z.decompress(piece))
        except zlib.error:
            for i in range(len(piece)):
                try:
                    out.append(before.decompress(piece[i:i + 1]))
                except zlib.error:
                    break
            return b"".join(out), False
        at += len(piece)
        size += len(out[-1])
    return b"".join(out), z.eof


def names_in(raw: bytes) -> dict:
    """Name and place of every part, from the list at the end where it is there and from the parts themselves where it is not."""
    found: dict = {}
    for mark, head, sizes, name_at in ((CENTRAL, 46, (28, 30, 32), 42), (LOCAL, 30, (26, 28, None), None)):
        at = raw.find(mark)
        while at >= 0:
            if at + head <= len(raw):
                n = struct.unpack_from("<H", raw, at + sizes[0])[0]
                name = raw[at + head:at + head + n]
                place = struct.unpack_from("<I", raw, at + name_at)[0] if name_at else at
                method, crc = struct.unpack_from("<H", raw, at + (10 if name_at else 8))[0], struct.unpack_from("<I", raw, at + (16 if name_at else 14))[0]
                packed = struct.unpack_from("<I", raw, at + (20 if name_at else 18))[0]
                if 0 < n < 300 and method in (0, 8) and re.fullmatch(rb"[\x20-\x7e]+", name):
                    found.setdefault(name.decode("ascii"), (place, method, crc, packed, n))
            at = raw.find(mark, at + 4)
    return found


def part(raw: bytes, row: tuple, limit: int) -> tuple:
    """The content of one part as far as it can be read, and whether it is whole."""
    place, method, crc, packed, n = row
    extra = struct.unpack_from("<H", raw, place + 28)[0] if raw[place:place + 4] == LOCAL and place + 30 <= len(raw) else 0
    at = place + 30 + n + extra
    if method == 0:
        data = raw[at:at + min(packed, limit)]
        return data, len(data) == packed and zlib.crc32(data) == crc
    data, ended = _inflate(raw, at, limit)
    return data, ended and (not crc or zlib.crc32(data) == crc)


class Text:
    def __init__(self, text: str, constant):
        self.text = text
        self.read = json.JSONDecoder(parse_constant=constant).raw_decode
        self.lost = 0
        self.cut = False

    def _value(self, at: int):
        try:
            return self.read(self.text, at)
        except (ValueError, RecursionError):
            return None

    def _rows(self, at: int) -> tuple:
        out, text, n = [], self.text, len(self.text)
        at += 1
        while True:
            while at < n and text[at] in ", \n\r\t":
                at += 1
            if at >= n:
                self.cut = True
                return out, n
            if text[at] == "]":
                return out, at + 1
            got = self._value(at)
            if got is not None:
                out.append(got[0])
                at = got[1]
                continue
            self.lost += 1
            m = ROW.search(text, at + 1)
            end = KNOWN.search(text, at + 1)
            if m is None or end is not None and end.start() < m.start() and '"next_handle"' in text[end.start():end.end()]:
                self.cut = m is None and end is None
                return out, end.start() if end is not None else n
            at = m.start()

    def _dict(self, at: int) -> tuple:
        out, text = {}, self.text
        at += 1
        while True:
            m = KEY.match(text, at)
            if m is None:
                return out, at + 1 if text[at:at + 1] == "}" else at
            got = self._value(m.end())
            if got is None:
                self.lost += 1
                if text[m.end():m.end() + 1] == "[":
                    out[m.group(1)], at = self._rows(m.end())
                    continue
                return out, m.end()
            out[m.group(1)], at = got

    def document(self) -> dict:
        whole = self._value(0)
        if whole is not None and isinstance(whole[0], dict):
            return whole[0]
        out, at, last = {}, 0, -1
        while True:
            m = KNOWN.search(self.text, at)
            if m is None:
                return out
            key, at = m.group(1), m.end()
            if TOP.index(key) <= last:
                continue
            last = TOP.index(key)
            got = self._value(at)
            if got is not None:
                value, at = got
            else:
                self.lost += key != "entities"
                first = self.text[at:at + 1]
                if first == "[":
                    value, at = self._rows(at)
                elif first == "{":
                    value, at = self._dict(at)
                else:
                    continue
            out[key] = value
