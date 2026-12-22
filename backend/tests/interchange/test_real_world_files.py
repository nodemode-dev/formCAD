import re

import pytest

from tests.interchange.common import metric, ok

SHOWS = {
    "utf8-in-a-western-file": ("ANSI_1252", "AC1015", "Щит ЩО-1".encode("utf-8"), "Щит ЩО-1"),
    "russian-codepage": ("ANSI_1251", "AC1015", "Кухня".encode("cp1251"), "Кухня"),
    "western-accents": ("ANSI_1252", "AC1015", "é Ø °".encode("cp1252"), "é Ø °"),
    "a-codepage-in-a-file-that-must-be-utf8": ("ANSI_1251", "AC1032", "Кухня".encode("cp1251"), "Кухня"),
    "chinese-codepage": ("ANSI_936", "AC1015", "配电盘".encode("gbk"), "配电盘"),
    "half-a-pair": ("ANSI_1252", "AC1015", rb"a\U+D83D\U+DE00b\U+D800c", "a\U0001f600b\ufffdc"),
}


def _dxf(page, version, text, body=b""):
    rows = [b"0", b"SECTION", b"2", b"HEADER", b"9", b"$ACADVER", b"1", version.encode(), b"9", b"$DWGCODEPAGE", b"3", page.encode(), b"0", b"ENDSEC",
            b"0", b"SECTION", b"2", b"ENTITIES", b"0", b"TEXT", b"8", b"0", b"10", b"0.0", b"20", b"0.0", b"30", b"0.0", b"40", b"2.5", b"1", text]
    return b"\r\n".join(rows) + b"\r\n" + body + b"0\r\nENDSEC\r\n0\r\nEOF\r\n"


@pytest.mark.parametrize("name", sorted(SHOWS))
def test_dxf_text_opens_readable_whatever_encoding_the_file_claims(docs, tmp_path, name):
    page, version, raw, shown = SHOWS[name]
    path = tmp_path / (name + ".dxf")
    path.write_bytes(_dxf(page, version, raw))
    assert docs.open(path).only("text")["text"] == shown


def test_a_polyline_without_its_class_marker_opens_with_its_corners(docs, tmp_path):
    body = b"\r\n".join([b"0", b"LWPOLYLINE", b"8", b"TOPO", b"90", b"3", b"70", b"1", b"10", b"0", b"20", b"0", b"10", b"50", b"20", b"5", b"10", b"100", b"20", b"10", b""])
    path = tmp_path / "bare.dxf"
    path.write_bytes(_dxf("ANSI_1252", "AC1015", b"x", body))
    line = docs.open(path).only("lwpolyline")
    assert [v["p"] for v in line["vertices"]] == [[0, 0], [50, 5], [100, 10]]
    assert line["closed"] and line["layer"] == "TOPO"


def test_half_a_character_sent_by_a_program_never_stops_the_drawing_from_being_read(doc):
    body = b'{"command": "text", "args": {"text": "a\\ud800b", "point": [0, 0], "height": 1}}'
    doc.engine.raw("POST", doc.url("/command"), content=body, headers={"content-type": "application/json"})
    assert doc.only("text")["text"] == "a\ufffdb"


def test_a_file_formcad_cannot_open_is_named_with_the_way_round_it(engine, tmp_path):
    path = tmp_path / "housing.x_t"
    path.write_bytes(b"**ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    said = engine.raw("POST", "/api/docs/open", json={"path": str(path)}).json()["detail"]
    assert "Parasolid" in said and "STEP" in said


@pytest.mark.kernel
def test_a_step_box_whose_edge_is_a_composite_curve_opens_with_its_exact_volume(docs, tmp_path):
    src = metric(docs())
    ok(src, "box", corner=[0, 0, 0], size=[10, 20, 30])
    path = tmp_path / "box.step"
    ok(src, "export", path=str(path))
    text = path.read_text("latin-1")
    rows = {int(n): body for n, body in re.findall(r"#(\d+)\s*=\s*([^;]*);", text)}
    refs = lambda n: [int(x) for x in re.findall(r"#(\d+)", rows[n])]
    edge = next(n for n, body in rows.items() if body.startswith("EDGE_CURVE"))
    a, b, curve = refs(edge)
    if not rows[curve].startswith("LINE"):
        curve = refs(curve)[0]
    ends = [[float(x) for x in re.findall(r"[-0-9.E]+", rows[refs(v)[0]].split(",(")[1])] for v in (a, b)]
    middle = ",".join("%.6f" % ((p + q) / 2) for p, q in zip(*ends))
    n = max(rows)
    extra = [
        "CARTESIAN_POINT('',(%s))" % middle,
        "TRIMMED_CURVE('',#%d,(#%d),(#%d),.T.,.CARTESIAN.)" % (curve, refs(a)[0], n + 1),
        "TRIMMED_CURVE('',#%d,(#%d),(#%d),.T.,.CARTESIAN.)" % (curve, n + 1, refs(b)[0]),
        "COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.T.,#%d)" % (n + 2),
        "COMPOSITE_CURVE_SEGMENT(.CONTINUOUS.,.T.,#%d)" % (n + 3),
        "COMPOSITE_CURVE('',(#%d,#%d),.F.)" % (n + 4, n + 5),
    ]
    text = re.sub(r"#%d\s*=\s*[^;]*;" % edge, "#%d=EDGE_CURVE('',#%d,#%d,#%d,.T.);" % (edge, a, b, n + 6), text)
    cut = text.rindex("ENDSEC;")
    path.write_text(text[:cut] + "".join("#%d=%s;\n" % (n + 1 + i, x) for i, x in enumerate(extra)) + text[cut:], "latin-1")
    back = docs.open(path)
    body = back.only("solidbody")
    assert body["summary"]["valid"] and body["summary"]["closed"] and body["summary"]["edges"] == 13
    assert back.get("/solids/%d/massprops" % body["handle"])["volume"] == pytest.approx(6000, rel=1e-9)
