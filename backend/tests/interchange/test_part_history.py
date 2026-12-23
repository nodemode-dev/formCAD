import math
import struct

import pytest

from app.interchange.solidworks import sketches
from tests.solids import kit

MARK = b"\xff" * 8 + b"\x00\x00\x80\xbf"
FLAGS = b"\x01\0\0\0\0\0\x04\0\x02\0\x01\0"
ONE = b"\0\0\x80\xbf\0\0\x04\0" + b"\0" * 14 + struct.pack("<d", 1.0)


def point(x, y):
    return MARK + FLAGS + b"\0\0\0\0" + ONE + b"\x1e\0" + struct.pack("<2d", x / 1000, y / 1000) + b"\0" * 24


def curve(a, b, centre=None, turn=1, real=True):
    tail = struct.pack("<iH", 0 if centre is None else turn, centre or 0) + b"\0" * 24
    return MARK + FLAGS + struct.pack("<I", int(real)) + ONE + struct.pack("<4H", a, b, 1, 0) + struct.pack("<d", -1.0) + tail


def name(text):
    return b"\xff\xfe\xff" + bytes([len(text)]) + text.encode("utf-16le")


class Stored:
    """A part as the file holds it: the list of words and the stream of features."""

    def __init__(self, words: str, stream: bytes) -> None:
        self.held = {"swXmlContents/KeyWords": ('<?xml version="1.0"?><Keywords>%s</Keywords>' % words).encode(), "Contents/Config-0-ResolvedFeatures": stream}

    def read(self, what, limit=0):
        return self.held.get(what, b"")

    def has(self, what):
        return what in self.held

    def names(self):
        return list(self.held)


PLATE = [(0, 0), (60, 0), (60, 40), (0, 40)]
WORDS = ('<Sketch id="20" Name="Outline"><Dimension Name="D1">60</Dimension></Sketch><Extrusion id="30" Name="Plate" Type="Boss-Extrude"><Dimension Name="D1">5</Dimension></Extrusion>'
         '<Sketch id="31" Name="Openings"/><Extrusion id="40" Name="Cut-Extrude1" DissectableChildren="31"/><Feature id="1" Name="Front" Type="Plane"/>')


def outline_stream():
    return name("Outline") + b"".join(point(*p) for p in PLATE) + b"".join(curve(i, (i + 1) % 4) for i in range(4)) + curve(0, 2, real=False) + name("Plate") + b"\0" * 40


def openings_stream():
    """A round hole of radius 4 at 15, 20 and a slot of radius 3 from 35, 20 to 45, 20; one end of the slot turns clockwise."""
    pts = [(15, 20), (19, 20), (35, 17), (45, 17), (45, 23), (35, 23), (35, 20), (45, 20)]
    curves = curve(1, 1, 0) + curve(2, 3) + curve(3, 4, 7) + curve(4, 5) + curve(2, 5, 6, turn=-1)
    return name("Openings") + b"".join(point(*p) for p in pts) + curves + name("Cut-Extrude1") + b"\0" * 40


def test_an_outline_is_read_with_its_lines_arcs_and_guides():
    got = sketches.read(Stored(WORDS, outline_stream() + openings_stream()), 0, sketches.rows(Stored(WORDS, b"")))
    assert [(c["t"], c["real"]) for c in got["Outline"]["curves"]] == [("line", True)] * 4 + [("line", False)]
    assert got["Outline"]["closed"] and got["Openings"]["closed"]
    circle, _l, right, _m, left = got["Openings"]["curves"]
    assert (circle["t"], circle["c"], circle["r"]) == ("circle", (15.0, 20.0), pytest.approx(4.0))
    assert right["a"] == (45.0, 17.0) and right["b"] == (45.0, 23.0)
    assert left["a"] == (35.0, 23.0) and left["b"] == (35.0, 17.0)


@pytest.fixture
def plate(docs, tmp_path):
    """The same plate drawn in FormCAD and read back as the solid a file would hold."""
    from app.interchange.errors import Report
    from app.interchange.xt import read as xt

    doc = kit.metric(docs())
    kit.extrude(doc, kit.rectangle(doc, 0, 0, 60, 40), 5)
    kit.cut(doc, kit.sketch(doc, "XY", ("CIRCLE", "15,20", "4"), ("PLINE", "35,17", "45,17", "A", "45,23", "L", "35,23", "A", "CL")), 5)
    path = tmp_path / "plate.x_t"
    doc.command("export", path=str(path))
    body = xt.tree(path.read_bytes(), Report())[0].bodies[0]
    drawing = doc.engine.post("/api/interchange/open", {"path": str(path)})
    return doc, body, drawing["id"]


def expected():
    return (60 * 40 - math.pi * 16 - (10 * 6 + math.pi * 9)) * 5


@pytest.mark.kernel
def test_a_part_is_made_again_from_its_list_and_can_be_changed(engine, plate):
    from app.doc.service import service
    from app.interchange.errors import Report
    from app.interchange.solidworks import rebuilt
    from app.part import store

    _doc, body, opened = plate
    report = Report()
    made = rebuilt.attempt(Stored(WORDS, outline_stream() + openings_stream()), 0, body, service.get(opened).drawing, "plate", "mm", report)
    assert made is not None, report.notes
    assert [(r["label"], r["type"]) for r in store.ordered(made)] == [("Outline", "sketch"), ("Plate", "extrude"), ("Openings", "sketch"), ("Cut-Extrude1", "extrude_cut")]
    assert rebuilt._numbers(made)["volume"] == pytest.approx(expected(), rel=1e-6)
    cut = store.ordered(made)[3]
    assert cut["params"]["end1"] == "through"


@pytest.mark.kernel
@pytest.mark.parametrize("words, stream, says", [
    (WORDS, outline_stream(), "was not fully read"),
    (WORDS.replace('<Extrusion id="40"', '<Feature id="35" Name="Lofted" Type="Loft"/><Extrusion id="40"'), outline_stream() + openings_stream(), "Lofted"),
    (WORDS.split('<Sketch id="31"')[0], outline_stream(), "volume"),
])
def test_a_list_that_is_not_understood_leaves_the_finished_solid(engine, plate, words, stream, says):
    from app.doc.service import service
    from app.interchange.errors import Report
    from app.interchange.solidworks import rebuilt

    _doc, body, opened = plate
    report = Report()
    assert rebuilt.attempt(Stored(words, stream), 0, body, service.get(opened).drawing, "plate", "mm", report) is None
    assert any(says in n and "finished solid" in n for n in report.notes), report.notes


def test_damaged_streams_are_read_without_a_fault():
    whole = outline_stream() + openings_stream()
    listed = sketches.rows(Stored(WORDS, b""))
    for cut in range(0, len(whole), 97):
        for data in (whole[:cut], whole[:cut] + b"\xff" * 40 + whole[cut + 13:]):
            got = sketches.read(Stored(WORDS, data), 0, listed)
            assert set(got) <= {"Outline", "Openings"}
