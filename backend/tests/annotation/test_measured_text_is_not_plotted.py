"""The number of a dimension stands in a plot once, also with a font of outlines and with accented signs."""
import io

import pypdf
import pytest

from app.text import fonts
from tests.annotation import _read as R


OUTLINES = ("DejaVuSans.ttf", "LiberationSans-Regular.ttf", "arial.ttf", "verdana.ttf")


@pytest.mark.parametrize("font,text,sign", [("outlines", "", "2034"), ("txt.shx", "é<>", "é")])
def test_a_plot_has_the_number_of_a_dimension_once(engine, mm, font, text, sign):
    if font == "outlines":
        # Without its font FormCAD draws a text as lines, which no reader finds as words.
        font = next((f for f in OUTLINES if fonts.registry.find(f) is not None), None)
        if font is None:
            pytest.skip("no font of outlines on this computer")
    mm.command("style", name="Plan", font=font)
    mm.type("TEXTSTYLE", "Plan")
    mm.command("line", points=[[200, 100], [2234, 100]])
    mm.type("DIMTXSTY", "Plan")
    mm.type("DIMLINEAR", "200,100", "2234,100", *(["T", text] if text else []), "1000,300")
    _job, data = R.plot(engine, mm, "pdf", {"paper": "ISO A4 (210.00 x 297.00 MM)", "landscape": True, "area": "extents"})
    said = pypdf.PdfReader(io.BytesIO(data)).pages[0].extract_text()
    assert said.count(sign) == 1, said
