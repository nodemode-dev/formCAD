import io
import math
import struct
import zipfile

import pytest

from tests.interchange.common import metric, ok

INCH = 25.4
SPHERE = """400 0 1 0
4 hand 4 none 4 none
1 9.9999999999999995e-007 1e-010
body $-1 $1 $-1 $-1 #
lump $-1 $-1 $2 $0 #
shell $-1 $-1 $-1 $3 $-1 $1 #
face $-1 $-1 $-1 $2 $-1 $4 forward single #
sphere-surface $-1 1 2 3 10 1 0 0 0 0 1 forward_v I I I I #
End-of-ACIS-data
"""


def solids(doc):
    return [e for e in doc.entities() if e["kind"] == "solidbody"]


def volume(doc, e):
    return doc.get("/solids/%d/massprops" % e["handle"])["volume"]


@pytest.mark.kernel
def test_a_drilled_block_written_as_parasolid_text_reads_back_closed_with_its_volume(docs, tmp_path):
    src = metric(docs())
    ok(src, "box", corner=[0, 0, 0], size=[40, 30, 10])
    ok(src, "cylinder", center=[20, 15, -5], radius=6, height=20)
    block, drill = [e["handle"] for e in solids(src)]
    src.post("/bodies/combine", {"op": "subtract", "handles": [block, drill]})
    path = tmp_path / "plate.x_t"
    ok(src, "export", path=str(path))
    back = metric(docs())
    ok(back, "import", path=str(path))
    got = solids(back)
    assert [(e["summary"]["faces"], e["summary"]["valid"], e["summary"]["closed"]) for e in got] == [(7, True, True)]
    assert volume(back, got[0]) == pytest.approx(40 * 30 * 10 - math.pi * 6 ** 2 * 10, rel=1e-6)


@pytest.mark.kernel
def test_a_sphere_in_an_acis_text_file_opens_as_a_solid_of_the_right_size_and_place(docs, tmp_path):
    path = tmp_path / "ball.sat"
    path.write_text(SPHERE)
    doc = docs.open(path)
    (ball,) = solids(doc)
    props = doc.get("/solids/%d/massprops" % ball["handle"])
    assert ball["summary"]["closed"] and props["volume"] == pytest.approx(4 / 3 * math.pi * 10 ** 3, rel=1e-6)
    assert props["centroid"] == pytest.approx([1, 2, 3], abs=1e-6)


def _row(tag, *parts):
    body = b"".join(parts)
    return struct.pack("<HI", tag, len(body)) + body


def _named(n):
    return _row(0x05DC, _row(0x05DE, struct.pack("<I", n)))


def sketchup_box(size):
    corners = [(x, y, z) for z in (0, size[2]) for x, y in ((0, 0), (size[0], 0), (size[0], size[1]), (0, size[1]))]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    edges = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            edges.setdefault((min(a, b), max(a, b)), 100 + len(edges))
    points = [_row(0x09C4, _named(i + 1), _row(0x09C5, struct.pack("<3d", *p))) for i, p in enumerate(corners)]
    lines = [_row(0x0BB8, _row(0x07D0, _named(n)), _row(0x0BB9, struct.pack("<I", a + 1)), _row(0x0BBA, struct.pack("<I", b + 1))) for (a, b), n in edges.items()]
    sides = []
    for k, f in enumerate(faces):
        uses = [_row(0x0FA0, _row(0x0FA1, struct.pack("<I", edges[min(a, b), max(a, b)])), _row(0x0FA2, bytes([a > b]))) for a, b in zip(f, f[1:] + f[:1])]
        sides.append(_row(0x0DAC, _row(0x07D0, _named(200 + k)), _row(0x0DAE, _row(0x1194, _row(0x1195, *uses)))))
    model = _row(0x01F4, _row(0x01F6, _row(0x1388, _row(0x1389, *points), _row(0x138A, *lines), _row(0x138B, *sides))))
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("model.dat", model)
    return b"\xff\xfe\xff\x0e" + "SketchUp Model".encode("utf-16-le") + pack.getvalue()


def test_a_box_drawn_in_inches_in_a_sketchup_file_opens_as_a_closed_body_in_millimetres(docs, tmp_path):
    path = tmp_path / "box.skp"
    path.write_bytes(sketchup_box((3, 2, 1)))
    doc = metric(docs())
    ok(doc, "import", path=str(path))
    body = doc.only("meshbody")
    assert body["summary"]["closed"] and body["summary"]["volume"] == pytest.approx(6 * INCH ** 3, rel=1e-6)
    assert body["summary"]["bbox"] == pytest.approx([0, 0, 0, 3 * INCH, 2 * INCH, INCH], abs=1e-4)


def _items(**values):
    code = {bool: 1, int: 3, float: 6, str: 10}
    rows = "".join('<item name="%s" type_code="%d">%s</item>' % (k.split("__")[0], code[type(v)], v) for k, v in values.items())
    return "<items>%s</items>" % rows


def _chunk(name, items="", *chunks):
    return '<chunk name="%s">%s<chunks>%s</chunks></chunk>' % (name, items, "".join(chunks))


def test_a_grasshopper_definition_opens_as_a_graph_that_gives_the_sum_of_its_two_sliders(doc, engine, tmp_path):
    def slider(n, value):
        inner = _chunk("Slider", _items(Min=0.0, Max=100.0, Value=value, Digits=2))
        return _chunk("Object", _items(GUID="57da07bd-ecab-415d-9d86-af36d7073abc", Name="Number Slider"), _chunk("Container", _items(InstanceGuid=n), inner))

    ends = [_chunk("param_input", _items(InstanceGuid="in-" + s, Name=s.upper(), Source="s" + s)) for s in "ab"] + [_chunk("param_output", _items(InstanceGuid="out", Name="Result"))]
    add = _chunk("Object", _items(GUID="a0d62394-a118-422d-abb3-6af115c75b25", Name="Addition"), _chunk("Container", _items(InstanceGuid="add"), *ends))
    path = tmp_path / "sum.ghx"
    path.write_text('<?xml version="1.0"?><Archive name="Root"><chunks>%s</chunks></Archive>' % _chunk("Definition", "", _chunk("DefinitionObjects", "", slider("sa", 12.25), slider("sb", 30.5), add)))
    ok(doc, "import", path=str(path))
    (graph,) = doc.get("/graphs")["graphs"]
    doc.post("/graphs/%s/solve" % graph["id"], {})
    nodes = {n["type"]: n["id"] for n in doc.get("/graphs/%s" % graph["id"])["definition"]["nodes"]}
    assert float(doc.get("/graphs/%s/tree/%s/result" % (graph["id"], nodes["math.add"]))["page"][0]["items"][0]) == 42.75


@pytest.mark.parametrize("version", ["R2000", "R2018"])
def test_every_object_of_a_drawing_keeps_its_place_in_the_order_after_a_save_to_dwg(docs, tmp_path, version):
    src = metric(docs())
    for n in range(3):
        ok(src, "line", points=[[n, 0, 0], [1 / 3, 2e6 + n / 7, 5]])
        ok(src, "text", text="note %d" % n, point=[n, 5], height=2.5)
        ok(src, "circle", center=[n, 50], radius=0.1 + n)
    path = tmp_path / "order.dwg"
    ok(src, "export", path=str(path), version=version)
    back = docs.open(path)

    def rows(doc):
        return [(e["kind"], e.get("start"), e.get("end"), e.get("text"), e.get("center"), e.get("radius")) for e in doc.entities() if e["owner"] == "model"]

    assert rows(back) == rows(src) and [r[0] for r in rows(back)] == ["line", "text", "circle"] * 3


def test_objects_sent_to_the_back_are_still_at_the_back_after_a_save_to_dwg(docs, tmp_path):
    src = metric(docs())
    for r in range(1, 6):
        ok(src, "circle", center=[0, 0], radius=r)
    ok(src, "draworder", handles=[src.handles()[4], src.handles()[2]], option="back")
    path = tmp_path / "order.dwg"
    ok(src, "export", path=str(path), version="R2018")
    assert [e["radius"] for e in docs.open(path).entities("circle")] == [3, 5, 1, 2, 4]


def test_blocks_that_multiply_inside_each_other_open_at_once(docs, tmp_path):
    insert = "0\nINSERT\n8\n0\n2\nN%d\n10\n%d\n20\n0\n"
    blocks = "".join("0\nBLOCK\n2\nN%d\n10\n0\n20\n0\n%s0\nENDBLK\n" % (i, "".join(insert % (i + 1, 10 ** (8 - i) * k) for k in range(10))) for i in range(8))
    blocks += "0\nBLOCK\n2\nN8\n10\n0\n20\n0\n0\nLINE\n8\n0\n10\n0\n20\n0\n11\n1\n21\n1\n0\nENDBLK\n"
    path = tmp_path / "nest.dxf"
    path.write_text("0\nSECTION\n2\nBLOCKS\n%s0\nENDSEC\n0\nSECTION\n2\nENTITIES\n%s0\nENDSEC\n0\nEOF\n" % (blocks, insert % (0, 0)))
    top = next(e for e in docs.open(path).entities("insert") if e["owner"] == "model")
    assert top["extra"]["box"] == pytest.approx([0, 0, 9 * sum(10 ** n for n in range(1, 9)) + 1, 1])


def test_damaged_drawings_and_hostile_survey_files_are_refused_with_a_sentence(engine, doc, tmp_path):
    ok(doc, "line", points=[[0, 0], [30, 40]])
    whole = tmp_path / "whole.fcad"
    doc.save(whole)
    raw = whole.read_bytes()
    entity = '<?xml version="1.0"?><!DOCTYPE a [<!ENTITY a "aaaaaaaaaa">]><LandXML>&a;</LandXML>'
    files = {"/api/docs/open": {"cut.fcad": raw[: len(raw) // 2], "flipped.fcad": raw[:60] + bytes(b ^ 0x55 for b in raw[60:140]) + raw[140:]},
             doc.url("/site/surfaces"): {"line.csv": b"1,1,1\n2,2,2\n3,3,3\n", "far.csv": b"1e308,1,1\n1,1e308,nan\n1,2,3\n"}, doc.url("/site/landxml/import"): {"entity.xml": entity.encode()}}
    before = len(engine.docs())
    for route, rows in files.items():
        for name, data in rows.items():
            (tmp_path / name).write_bytes(data)
            answer = engine.raw("POST", route, json={"path": str(tmp_path / name)})
            assert answer.status_code == 400 and answer.json()["detail"].endswith("."), (name, answer.text)
    assert len(engine.docs()) == before


@pytest.mark.parametrize("name", ["a.sat", "a.sab", "a.x_t", "a.x_b", "a.sldprt", "a.sldasm", "a.skp", "a.rvt", "a.gh", "a.ghx", "a.3dm", "a.dwg", "a.jt"])
def test_a_damaged_file_of_another_program_is_refused_with_a_reason(engine, tmp_path, name):
    heads = {".sat": SPHERE[:150].encode(), ".sab": b"ACIS BinaryFile" + b"\x90\x01", ".x_t": b"**ABCDEFGHIJKLMNOPQRSTUVWXYZ", ".x_b": b"PS\0\0", ".skp": sketchup_box((1, 1, 1))[:300],
             ".sldprt": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", ".sldasm": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", ".rvt": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", ".ghx": b"<Archive><chunks>", ".3dm": b"3D Geometry File Format ", ".dwg": b"AC1032", ".jt": b"Version 9.5 JT".ljust(80) + b"\0" * 25}
    path = tmp_path / name
    path.write_bytes(heads.get(path.suffix, b"") + b"\xff" * 700)
    before = len(engine.docs())
    answer = engine.raw("POST", "/api/docs/open", json={"path": str(path)})
    assert 400 <= answer.status_code < 500 and len(answer.json()["detail"]) > 20
    assert len(engine.docs()) == before
