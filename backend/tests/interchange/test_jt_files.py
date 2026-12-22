import lzma
import struct
import uuid
import zlib

import pytest

from tests.interchange.common import metric, ok

INCH = 25.4
BASE = "-2ac8-11d1-9b6b-0080c7bb5997"
PARTITION, INSTANCE, GROUP, LEVELS, STRIPS, STRIPS_DATA = ("10dd103e" + BASE, "10dd102a" + BASE, "10dd101b" + BASE, "10dd104c" + BASE, "10dd1077" + BASE, "10dd10ab" + BASE)
MATERIAL, PLACE, TEXT = "10dd1030" + BASE, "10dd1083" + BASE, "10dd106e" + BASE
PART, ASSEMBLY, PROXY = ("ce35724%d-38fb-11d1-a506-006097bdc6e1" % n for n in (4, 5, 7))
LATE = "e0b05be5-fbbd-11d1-a3a7-00aa00d10954"
END = "ffffffff-ffff-ffff-ffff-ffffffffffff"


class Writer:
    """Just enough of a JT writer for these tests, from the published layout."""

    def __init__(self, major):
        self.major = major
        self.v = b"" if major == 8 else b"\1"
        self.objects, self.atoms, self.table, self.segments = [], [], [], []
        self.next = 100

    def element(self, guid, body=b""):
        return struct.pack("<I", 16 + len(body)) + uuid.UUID(guid).bytes_le + body

    @staticmethod
    def text(s):
        return struct.pack("<I", len(s)) + s.encode("utf-16-le")

    def node(self, guid, ident, attrs=(), kids=None, tail=b""):
        body = struct.pack("<Bi", 1, ident) + self.v + struct.pack("<Ii%di" % len(attrs), 0, len(attrs), *attrs)
        if kids is not None:
            body += self.v + (struct.pack("<i", kids[0]) if guid == INSTANCE else struct.pack("<i%di" % len(kids), len(kids), *kids))
        self.objects.append(self.element(guid, body + tail))
        return ident

    def attribute(self, guid, ident, body):
        self.objects.append(self.element(guid, struct.pack("<Bi", 3, ident) + self.v + struct.pack("<BI", 8, 0) + (b"\0" * 4 if self.major == 10 else b"") + self.v + body))
        return ident

    def place(self, ident, rows):
        return self.attribute(PLACE, ident, struct.pack("<H16f", 0xFFFF, *rows))

    def paint(self, ident, rgb):
        grey = struct.pack("<4f", 0.2, 0.2, 0.2, 1)
        return self.attribute(MATERIAL, ident, struct.pack("<H", 0) + grey + struct.pack("<4f", *rgb, 1) + grey * 2 + struct.pack("<f", 20) + (b"\0" * 8 if self.major == 10 else b""))

    def atom(self, guid, body):
        self.next += 1
        self.atoms.append(self.element(guid, struct.pack("<Bi", 5, self.next) + self.v + struct.pack("<I", 0) + self.v + body))
        return self.next

    def tell(self, owner, **props):
        for k, v in props.items():
            self.table.append((owner, self.atom(TEXT, self.text(k.replace("__", "::"))), self.atom(TEXT, self.text(v))))

    def later(self, owner, kind, data):
        guid = uuid.uuid5(uuid.NAMESPACE_OID, "s%d" % len(self.segments))
        self.segments.append((guid, kind, data))
        tail = struct.pack("<i", 0) if self.major == 10 else b""
        self.table.append((owner, self.atom(TEXT, self.text("data")), self.atom(LATE, guid.bytes_le + struct.pack("<i", kind) + tail)))

    def packed(self, data):
        how, small = (2, zlib.compress(data)) if self.major == 8 else (3, lzma.compress(data, lzma.FORMAT_ALONE))
        return struct.pack("<IIB", how, len(small) + 1, how) + small

    def bytes(self):
        end = self.element(END)
        scene = b"".join(self.objects) + end + b"".join(self.atoms) + end + struct.pack("<hi", 1, len(self.table))
        for owner, key, value in self.table:
            scene += struct.pack("<4i", owner, key, value, 0)
        root = uuid.uuid5(uuid.NAMESPACE_OID, "scene")
        head = ("Version %s JT" % ("8.1" if self.major == 8 else "10.0")).ljust(75).encode() + b" \n\r\n " + b"\0" * 5
        wide = self.major == 10
        start = len(head) + (8 if wide else 4) + 16
        body, toc = b"", b""
        for guid, kind, data in [(root, 1, self.packed(scene))] + [(g, k, d if k > 4 else self.packed(d)) for g, k, d in self.segments]:
            toc += guid.bytes_le + struct.pack("<QII" if wide else "<III", start + len(body), 24 + len(data), kind << 24)
            body += guid.bytes_le + struct.pack("<ii", kind, 24 + len(data)) + data
        return head + struct.pack("<Q" if wide else "<I", start + len(body)) + root.bytes_le + body + struct.pack("<I", len(self.segments) + 1) + toc


def shape_tail(w, triangles):
    box = b"\0" * (48 if w.major == 8 else 24)
    return w.v + box + struct.pack("<f8if", 1.0, 0, 0, 1, 1, triangles, triangles, 0, 0, 0.0)


def block(size):
    c = [(x, y, z) for z in (0, size[2]) for x, y in ((0, 0), (size[0], 0), (size[0], size[1]), (0, size[1]))]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    return [c[i] for a, b, d, e in faces for i in (a, b, d, a, d, e)]


def test_two_placements_of_a_part_in_an_old_jt_assembly_in_inches_come_in_with_name_place_colour_and_layer(docs, tmp_path):
    w = Writer(8)
    w.node(PARTITION, 1, kids=[2], tail=struct.pack("<i", 0) + w.text("a.jt") + b"\0" * 52)
    w.node(ASSEMBLY, 2, kids=[3, 4])
    w.node(INSTANCE, 3, attrs=[20], kids=[5])
    w.node(INSTANCE, 4, attrs=[21], kids=[5])
    w.node(PART, 5, attrs=[22], kids=[6])
    w.node(LEVELS, 6, kids=[7])
    w.node(GROUP, 7, kids=[8])
    w.node(STRIPS, 8, tail=shape_tail(w, 12))
    w.place(20, (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1))
    w.place(21, (0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1, 0, 10, 0, 0, 1))
    w.paint(22, (1, 0.5, 0))
    w.tell(2, JT_PROP_MEASUREMENT_UNITS="Inches", JT_PROP_NAME="frame.asm;1;0:")
    w.tell(3, JT_PROP_NAME="brick.part;1;1:")
    w.tell(4, JT_PROP_NAME="brick.part;1;2:", LAYER__="7")
    corners = block((3, 2, 1))
    raw = zlib.compress(struct.pack("<108f", *(x for p in corners for x in p)))
    starts = [0, 3, 6, 9] + [0] * 9
    data = struct.pack("<BhiIhh7xB14i", 4, 1, 1, 0, 1, 1, 0, 13, *starts) + struct.pack("<ii", 432, len(raw)) + raw
    w.later(8, 7, w.element(STRIPS_DATA, data))
    path = tmp_path / "frame.jt"
    path.write_bytes(w.bytes())
    doc = metric(docs())
    ok(doc, "import", path=str(path))
    a, b = sorted((e for e in doc.entities() if e["kind"] == "meshbody"), key=lambda e: e["summary"]["bbox"][0])
    assert [(e["name"], e["layer"], e["summary"]["closed"]) for e in (a, b)] == [("brick", "0", True), ("brick", "7", True)]
    assert [e["summary"]["volume"] for e in (a, b)] == pytest.approx([6 * INCH ** 3] * 2, rel=1e-6)
    assert a["summary"]["bbox"] == pytest.approx([0, 0, 0, 3 * INCH, 2 * INCH, INCH], abs=1e-4)
    assert b["summary"]["bbox"] == pytest.approx([8 * INCH, 0, 0, 10 * INCH, 3 * INCH, INCH], abs=1e-4)
    assert a["rgb"] == b["rgb"] == pytest.approx([1, 0.5, 0])


def bits(values):
    """A packed list of version 10 with one width for all: limits in groups of four bits, then the values."""
    if not values:
        return struct.pack("<i", 0)
    low, high = min(values), max(values)

    def groups(v):
        out = ""
        while True:
            out += format(v & 15, "04b")
            v >>= 4
            if v == 0 and out[-4] == "0":
                return out + "0"
            out += "1"

    width = (high - low).bit_length()
    s = "0" + groups(low) + groups(high) + "".join(format(v - low, "0%db" % width) for v in values if width)
    full = s.ljust((len(s) + 31) // 32 * 32, "0")
    return struct.pack("<iBi", len(values), 1, len(s)) + b"".join(struct.pack("<I", int(full[i:i + 32], 2)) for i in range(0, len(full), 32))


def test_a_mesh_stored_as_a_walk_in_a_new_jt_file_opens_closed_with_its_volume_and_material(docs, tmp_path):
    w = Writer(10)
    w.node(PARTITION, 1, kids=[2], tail=b"\1" + struct.pack("<i", 0) + w.text("t.jt") + b"\0" * 52)
    w.node(PART, 2, kids=[3])
    w.node(STRIPS, 3, tail=shape_tail(w, 4))
    w.tell(2, JT_PROP_MEASUREMENT_UNITS="Millimeters", JT_PROP_NAME="wedge.part;1;1:")
    w.later(2, 4, w.element(PROXY, struct.pack("<BiB", 9, 0, 1) + w.text("CAD_MATERIAL::") + b"\1" + w.text("Brass") + struct.pack("<i", 0)))
    points = [(0, 0, 0), (0, 10, 0), (10, 0, 0), (0, 0, 10)]
    walk = bits([3, 3, 3]) + bits([3]) + bits([]) * 6 + bits([3] * 4) + bits([0] * 4) * 2 + bits([]) * 9 + struct.pack("<i", 0) + bits([]) * 2 + b"\0" * 4
    walk += struct.pack("<QIii", 2, 0, 4, 0) + struct.pack("<iB", 4, 3) + struct.pack("<ffB", 0, 10, 0) * 3
    for axis in range(3):
        walk += struct.pack("<iBi4f", 4, 0, 128, *(p[axis] for p in points))
    inner = struct.pack("<BiBIB", 9, 1, 1, 77, 1) + walk + b"\0" * 4
    w.later(3, 7, w.element(STRIPS_DATA, struct.pack("<BiBBQ", 4, 0, 1, 1, 2) + w.element(STRIPS_DATA, inner)))
    path = tmp_path / "wedge.jt"
    path.write_bytes(w.bytes())
    doc = docs.open(path)
    body = doc.only("meshbody")
    assert body["summary"]["triangles"] == 4 and body["summary"]["closed"]
    assert body["summary"]["volume"] == pytest.approx(1000 / 6, rel=1e-6)
    assert body["name"] == "wedge" and body["source"]["material"] == "Brass"
