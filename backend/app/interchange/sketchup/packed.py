"""SketchUp files from version 2021 on: a zip package whose model.dat is a tree of tagged records."""

import io
import struct
import zipfile
import zlib

from app.interchange import safexml
from app.interchange.sketchup.scene import Face, Part, Place, Scene
from app.interchange.sketchup.stream import finite

MAX_PART = 2 << 30
MAX_ENTRIES = 100000
MAX_RECORDS = 40_000_000
PICTURE = ("meta/model_thumbnail.png", "meta/preview_thumbnail.png")


class Broken(ValueError):
    pass


def rows(b, a: int, z: int):
    while a < z:
        if a + 6 > z:
            raise Broken("a record is cut short")
        tag, n = struct.unpack_from("<HI", b, a)
        a += 6
        if a + n > z:
            raise Broken("a record is cut short")
        yield tag, a, a + n
        a += n


def kids(b, span) -> dict:
    """The first record of every kind inside a span."""
    out = {}
    for tag, a, z in rows(b, *span):
        out.setdefault(tag, (a, z))
    return out


def number(b, span) -> int:
    return int.from_bytes(b[span[0]:span[1]], "little") if span else 0


def text(b, span) -> str:
    return bytes(b[span[0]:span[1]]).decode("utf-8", "replace") if span else ""


def doubles(b, span, n: int):
    if not span or span[1] - span[0] < 8 * n:
        raise Broken("a record holds too few numbers")
    out = struct.unpack_from("<%dd" % n, b, span[0])
    if not finite(out):
        raise Broken("a number is not usable")
    return out


def ident(b, rec) -> int:
    """The number of a record, kept in 05DC / 05DE."""
    return number(b, kids(b, rec[0x05DC]).get(0x05DE)) if 0x05DC in rec else 0


class Reader:
    def __init__(self, zf: zipfile.ZipFile, data: bytes):
        self.z = zf
        self.b = data
        self.scene = Scene()

    def run(self) -> Scene:
        b = self.b
        top = next(rows(b, 0, len(b)), None)
        if top is None:
            raise Broken("the model is empty")
        main = kids(b, top[1:])
        s = self.scene
        if 0x0200 in main:
            s.unit = self.unit(main[0x0200])
        if 0x01F7 in main:
            self.materials(main[0x01F7])
        if 0x01F8 in main:
            self.layers(main[0x01F8])
        if 0x01F9 in main:
            for tag, a, z in rows(b, *main[0x01F9]):
                for tag2, a2, z2 in rows(b, a, z):
                    for tag3, a3, z3 in rows(b, a2, z2):
                        if tag3 == 0x157C:
                            self.definition((a3, z3))
        body = kids(b, main[0x01F6]) if 0x01F6 in main else {}
        s.root = self.part(body[0x1388], "Model") if 0x1388 in body else Part("Model")
        return s

    def unit(self, span) -> int:
        at = bytes(self.b[span[0]:span[1]]).find(b"LengthUnit")
        if at < 0:
            return 0
        i = span[0] + at + 10
        try:
            tag, a, z = next(rows(self.b, i, span[1]))
            return number(self.b, kids(self.b, (a, z)).get(0x38A7))
        except (Broken, StopIteration):
            return 0

    def materials(self, span) -> None:
        b = self.b
        for _t, a, z in rows(b, *span):
            for _t2, a2, z2 in rows(b, a, z):
                for tag, a3, z3 in rows(b, a2, z2):
                    if tag == 0x32C8:
                        rec = kids(b, (a3, z3))
                        name = text(b, rec.get(0x32CC))
                        self.scene.materials[ident(b, rec)] = (name, *self.look(name))

    def look(self, name: str):
        try:
            info = self.z.getinfo("materials/%s/material.xml" % name)
            if info.file_size > 1 << 20:
                return None, 1.0
            root = safexml.parse(self.z.read(info))
        except Exception:
            return None, 1.0
        for e in safexml.each(root, "material"):
            try:
                rgb = tuple(max(0, min(255, int(e.get(k)))) for k in ("colorRed", "colorGreen", "colorBlue"))
                see = float(e.get("trans") or 1.0) if e.get("useTrans") == "1" else 1.0
                self.scene.textures += int(e.get("hasTexture") == "1")
                return rgb, max(0.0, min(1.0, see))
            except (TypeError, ValueError):
                break
        return None, 1.0

    def layers(self, span) -> None:
        b = self.b
        for _t, a, z in rows(b, *span):
            for tag, a2, z2 in rows(b, a, z):
                if tag != 0x3A99:
                    continue
                for tag3, a3, z3 in rows(b, a2, z2):
                    if tag3 == 0x3C8C:
                        rec = kids(b, (a3, z3))
                        self.scene.layers[ident(b, rec)] = (text(b, rec.get(0x3C8D)), not number(b, rec.get(0x3C8E)))

    def definition(self, span) -> None:
        b = self.b
        rec = kids(b, span)
        if 0x1388 not in rec:
            return
        inner = kids(b, rec[0x1388])
        head = kids(b, inner[0x07D0]) if 0x07D0 in inner else {}
        self.scene.parts[ident(b, head)] = self.part(rec[0x1388], text(b, rec.get(0x157E)))

    def drawn(self, rec) -> tuple:
        """Number, material, layer and hidden state of something that is drawn."""
        b = self.b
        d = kids(b, rec[0x07D0]) if 0x07D0 in rec else {}
        flags = number(b, d[0x07D3]) if 0x07D3 in d else 6
        return ident(b, d), number(b, d.get(0x07D1)) or None, number(b, d.get(0x07D2)) or None, bool(flags & 1)

    def part(self, span, name: str) -> Part:
        b = self.b
        out = Part(name)
        slot, edges, used = {}, {}, set()
        for tag, a, z in rows(b, *span):
            if tag == 0x1389:
                for _t, a2, z2 in rows(b, a, z):
                    rec = kids(b, (a2, z2))
                    slot[ident(b, rec)] = len(out.points)
                    out.points.append(doubles(b, rec.get(0x09C5), 3))
            elif tag == 0x138A:
                for _t, a2, z2 in rows(b, a, z):
                    rec = kids(b, (a2, z2))
                    num, _m, layer, hidden = self.drawn(rec)
                    edges[num] = (slot.get(number(b, rec.get(0x0BB9))), slot.get(number(b, rec.get(0x0BBA))), layer, hidden)
            elif tag == 0x138B:
                for _t, a2, z2 in rows(b, a, z):
                    self.face(out, kids(b, (a2, z2)), edges, used)
            elif 0x1388 < tag < 0x139B and tag not in (0x138E, 0x1396):
                self.places(out, (a, z))
        for num, (p, q, layer, hidden) in edges.items():
            if num not in used and not hidden and p is not None and q is not None:
                out.lines.append((p, q, layer))
        return out

    def face(self, out: Part, rec, edges, used) -> None:
        b = self.b
        _num, front, layer, hidden = self.drawn(rec)
        rings = []
        for _t, a, z in rows(b, *rec.get(0x0DAE, (0, 0))):
            for tag, a2, z2 in rows(b, a, z):
                if tag != 0x1195:
                    continue
                ring = []
                for tag3, a3, z3 in rows(b, a2, z2):
                    if tag3 != 0x0FA0:
                        continue
                    use = kids(b, (a3, z3))
                    num = number(b, use.get(0x0FA1))
                    e = edges.get(num)
                    if e is None:
                        raise Broken("a face uses a missing edge")
                    used.add(num)
                    ring.append(e[1] if number(b, use.get(0x0FA2)) else e[0])
                rings.append(ring)
        if rings and not any(p is None for r in rings for p in r):
            out.faces.append(Face(rings, front or number(b, rec.get(0x0DAF)) or None, layer, hidden))

    def places(self, out: Part, span) -> None:
        b = self.b
        try:
            for tag, a, z in rows(b, *span):
                rec = kids(b, (a, z))
                if 0x1966 not in rec or 0x1967 not in rec:
                    self.scene.other[tag] = self.scene.other.get(tag, 0) + 1
                    continue
                _num, mat, layer, hidden = self.drawn(rec)
                out.places.append(Place(number(b, rec[0x1967]), doubles(b, rec[0x1966], 13), text(b, rec.get(0x1965)), mat, layer, hidden))
        except Broken:
            self.scene.other["record %04X" % 0] = self.scene.other.get("record %04X" % 0, 0) + 1


def read(data: bytes, at: int) -> Scene:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data[at:]))
        if len(zf.infolist()) > MAX_ENTRIES:
            raise Broken("the package holds too many parts")
        info = zf.getinfo("model.dat")
        if info.file_size > MAX_PART or info.file_size > 2000 * max(info.compress_size, 1):
            raise Broken("the model is too large")
        with zf.open(info) as fh:
            body = fh.read(MAX_PART + 1)
    except (zipfile.BadZipFile, KeyError, EOFError, OSError, NotImplementedError, RuntimeError, zlib.error) as err:
        raise Broken("the package cannot be opened (%s)" % str(err)[:80])
    out = Reader(zf, body).run()
    out.other.pop("record 0000", None)
    return out
