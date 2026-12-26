import io

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen

from app.text import fonts, tri
from tests.annotation import _read as R

FRAME = [(75, 0), (75, 800), (825, 800), (825, 0), (700, 0), (700, 60), (200, 60), (200, 0)]
HOLES = [[(200, 160), (700, 160), (700, 380), (200, 380)], [(200, 480), (700, 480), (700, 700), (200, 700)]]
SUN, WEN = "日", "文"


def area(rings):
    return abs(sum(tri.signed_area(r) for r in rings))


def covered(points):
    t = points.reshape(-1, 3, 2)
    a, b, c = t[:, 0], t[:, 1], t[:, 2]
    return float(abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])).sum() / 2.0)


def cff_font(path, weight=0):
    """A small font with two wide characters whose outlines are cubic, as most Chinese and Japanese fonts have them."""
    def glyph(rings):
        pen = T2CharStringPen(1000, None)
        for ring in rings:
            pen.moveTo(ring[0])
            for p in ring[1:]:
                pen.lineTo(p)
            pen.closePath()
        return pen.getCharString()

    fb = FontBuilder(1000, isTTF=False)
    fb.setupGlyphOrder([".notdef", "sun", "wen"])
    fb.setupCharacterMap({ord(SUN): "sun", 0x2F47: "sun", ord(WEN): "wen"})
    fb.setupCFF("TestWide", {}, {".notdef": glyph([]), "sun": glyph([FRAME, *HOLES]), "wen": glyph([[(100 - weight, 0), (100 - weight, 700), (300, 700), (300, 0)]])}, {})
    fb.setupHorizontalMetrics({".notdef": (1000, 0), "sun": (1000, 75), "wen": (1000, 100)})
    fb.setupHorizontalHeader(ascent=880, descent=-120)
    fb.setupNameTable({"familyName": "Test Wide", "styleName": "Regular"})
    fb.setupOS2(sCapHeight=733)
    fb.setupPost()
    fb.save(str(path))


@pytest.fixture()
def wide_fonts(tmp_path, monkeypatch):
    folder = tmp_path / "fonts"
    folder.mkdir()
    cff_font(folder / "NotoSansCJK-Black.otf", weight=90)
    cff_font(folder / "NotoSansCJK-Regular.otf")
    monkeypatch.setattr(fonts, "font_dirs", lambda: [folder])
    monkeypatch.setattr(fonts, "registry", fonts.Registry())
    monkeypatch.setattr(fonts, "SCRIPT_FACES", {})
    return folder


def test_a_shape_with_two_holes_above_each_other_keeps_both_open():
    got = tri.triangulate([FRAME, *HOLES])
    assert covered(got) == pytest.approx(area([FRAME, *(h[::-1] if tri.signed_area(FRAME) * tri.signed_area(h) > 0 else h for h in HOLES)]))
    assert covered(got) == pytest.approx(600000 - 30000 - 110000 - 110000, rel=1e-9)


def test_an_outline_that_crosses_itself_is_filled_once():
    bow = [(0, 0), (4, 4), (4, 0), (0, 4)]
    square = [(10, 0), (12, 0), (12, 2), (10, 2)]
    assert covered(tri.triangulate([square, bow])) == pytest.approx(4.0)
    strips = tri._strips([[(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0)], [(1.0, 1.0), (1.0, 3.0), (3.0, 3.0), (3.0, 1.0)]])
    assert sum(tri._cross(*t) for t in strips) / 2.0 == pytest.approx(12.0)


def test_a_missing_character_comes_from_the_font_of_ordinary_weight(wide_fonts):
    face = fonts.registry.search(SUN)
    assert face.path.endswith("NotoSansCJK-Regular.otf")


def test_chinese_and_japanese_text_is_real_text_in_a_pdf_plot_and_shows_its_holes(engine, mm, wide_fonts):
    import pypdf
    import pypdfium2

    assert not mm.command("mtext", text=SUN + WEN, point=[0, 0], height=50)["error"]
    _job, data = R.plot(engine, mm, "pdf", {"paper": "ISO A4 (210.00 x 297.00 MM)", "landscape": True, "area": "extents", "scale": "1:1"})
    assert pypdf.PdfReader(io.BytesIO(data)).pages[0].extract_text().strip() == SUN + WEN
    page = pypdfium2.PdfDocument(data)[0]
    pic = page.render(scale=4).to_numpy()[:, :, 0] < 128
    k = 4 * 72 / 25.4
    frame = 0.75 * 0.8 - 0.5 * 0.06 - 2 * 0.5 * 0.22
    assert pic.sum() / k ** 2 == pytest.approx((frame + 0.2 * 0.7) * 50 ** 2, rel=0.02)


def test_colours_inside_a_text_stay_beside_letters_of_another_font(engine, mm, wide_fonts):
    assert not mm.command("mtext", text=r"{\C1;red} %s {\C5;blue}" % SUN, point=[0, 0], height=10)["error"]
    _job, data = R.plot(engine, mm, "pdf", {"paper": "ISO A4 (210.00 x 297.00 MM)", "landscape": True, "area": "extents", "scale": "1:1", "compress": False})
    body = b"\n".join(R.pdf_streams(data))
    assert b"1 0 0 RG" in body and b"0 0 1 RG" in body
