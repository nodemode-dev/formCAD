"""The words of a title block stay inside their fields."""
import json

import pytest

from tests.annotation.test_drawing_symbols import made


def widths(doc):
    from app.dim import textmeasure
    from app.display.resolve import Context
    from app.display.state import session_values
    from app.doc import attribs, blockdefs
    from app.doc.service import service
    from app.drawann import titleblock

    d = service.docs[doc.id]
    ins = next(e for e in d.drawing.ents.values() if e.kind == "insert" and e.block == "TITLEBLOCK")
    measure = textmeasure.measurer(Context(d, session_values()), "Standard")[0]
    ents = blockdefs.children(d.drawing, "TITLEBLOCK")
    out = {}
    for adef in (e for e in ents if e.kind == "attdef"):
        a = attribs.find(ins, adef.tag)
        t = attribs.reference_text(adef, a["value"], (1, 0, 0, 1, 0, 0), a, d.drawing)
        out[adef.tag] = (t.text, measure(t.text, t.height) * t.width_factor, titleblock._room(ents, adef), t.width_factor, t.height)
    return out


def test_the_most_common_steel_stays_in_its_field(mm):
    mm.post("/space", {"tab": "Layout1"})
    made(mm, "titleblock", point=[200, 10], values={"MATERIAL": "Structural steel S235", "TITLE": "Part1"})
    seen = widths(mm)
    text, wide, room, factor, height = seen["MATERIAL"]
    assert text == "Structural steel S235" and 0 < wide <= room + 1e-6 and factor < 1.0 and height == 2.5
    assert seen["TITLE"][3:] == (1.0, 2.5)


def test_every_field_fits_and_goes_back_to_full_size(mm):
    from app.drawann import titleblock

    mm.post("/space", {"tab": "Layout1"})
    tags = [t for t, _k, _p in titleblock.FIELDS]
    made(mm, "titleblock", point=[200, 10], values={t: "Welded support bracket for the outer pump housing, left hand" for t in tags})
    seen = widths(mm)
    assert set(seen) == set(tags)
    for tag, (_text, wide, room, _factor, height) in seen.items():
        assert room > 15 and wide <= room + 1e-6 and height < 2.5, tag
    made(mm, "titleblock", values={t: "A" for t in tags})
    assert all(row[3:] == (1.0, 2.5) for row in widths(mm).values())


@pytest.mark.kernel
def test_solids_are_written_into_a_picture_as_their_edges(mm, tmp_path):
    import re

    mm.command("box", corner=[0, 0, 0], size=[40, 30, 10])
    mm.command("cylinder", center=[100, 0, 0], radius=5, height=10)
    out = mm.command("svgout", path=str(tmp_path / "a.svg"))
    assert not out["error"], out
    text = (tmp_path / "a.svg").read_text()
    assert "<path" in text and json.dumps(text)
    nums = [float(v) for d in re.findall(r' d="([^"]*)"', text) for v in re.findall(r"[ML](-?[\d.]+)", d)]
    assert max(nums) - min(nums) == pytest.approx(105, abs=0.1)
    pdf = mm.command("exportpdf", path=str(tmp_path / "a.pdf"))
    assert not pdf["error"] and (tmp_path / "a.pdf").stat().st_size > 800
    mm.type("LINE", "0,-50", "10,-50", "")
