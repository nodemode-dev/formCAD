import math
import re

import ezdxf
import pytest

from app.doc.entities import Hatch, Insert, LwPolyline, MText, Text
from app.interchange import dxf_read, dxf_write, dxflean
from app.interchange.errors import Report
from tests.interchange.test_dxf_quick_reading import VERSIONS, drawing

LIVE = re.compile(r"(  9\n\$(?:TDUPDATE|TDCREATE|VERSIONGUID|FINGERPRINTGUID)\n +\d+\n).*|.* @ \d{4}-.*")


def loop(points, outer=True, bulge=0.0):
    return {"vertices": [{"p": [float(x), float(y)], "bulge": bulge} for x, y in points], "sources": [], "outer": outer, "depth": 0 if outer else 1}


def full_drawing(tmp_path, version):
    path = tmp_path / "in.dxf"
    drawing(version).saveas(path)
    d, _ = dxf_read.read_file(str(path), report=Report())
    box, hole = [(0, 0), (90, 0), (90, 60), (0, 60)], [(10, 10), (20, 10), (20, 20)]
    for e in (
        Hatch(pattern="SOLID", solid=True, loops=[loop(box), loop(hole, False, 0.25)]), Hatch(pattern="ANSI31", pattern_angle=0.3, pattern_scale=2.5, loops=[loop(box)]),
        Hatch(pattern="ANSI31", origin=[3.0, 4.0], loops=[loop(box)]), Hatch(pattern="ANSI37", annotative=True, loops=[loop(box)]),
        Insert(block="PLAIN", position=[1.0, 2.0, 0.0], rotation=1.0, array={"rows": 2, "cols": 3, "row_spacing": 4.0, "col_spacing": 5.0}),
        MText(contents="long ^ text " * 60 + "\nü", width=40.0, rotation=0.2, line_spacing=1.5), Text(text="a^", rotation=0.5, halign=1, valign=2, align_point=[1.0, 2.0, 0.0]),
        LwPolyline(vertices=[{"p": [0.0, 0.0], "bulge": 1.0, "sw": 1.0, "ew": 0.0}, {"p": [5.0, 0.0], "bulge": 0.0, "sw": 0.0, "ew": 0.0}], closed=True, const_width=0.5, elevation=3.0, linetype_gen=True),
    ):
        d.add_entity(e, "model")
    return d


@pytest.mark.parametrize("version", VERSIONS)
def test_plain_objects_are_written_letter_for_letter_as_by_the_full_writer(version, tmp_path, monkeypatch):
    d = full_drawing(tmp_path, version)
    texts, taken = [], []
    export = dxflean.Lean.export_dxf
    monkeypatch.setattr(dxflean.Lean, "export_dxf", lambda self, w: (taken.append(self.kind), export(self, w))[1])
    for lean in (True, False):
        monkeypatch.setattr(dxf_write, "LEAN", lean)
        path = tmp_path / ("%s.dxf" % lean)
        dxf_write.write_file(d, str(path), version, Report())
        texts.append(LIVE.sub(r"\1", path.read_text(encoding="utf-8" if version >= "R2007" else "cp1252")))
    assert texts[0].splitlines() == texts[1].splitlines()
    assert {"LINE", "CIRCLE", "ARC", "POINT", "TEXT", "INSERT"} <= set(taken)
    assert version == "R12" or {"HATCH", "LWPOLYLINE", "MTEXT"} <= set(taken)


def test_a_saved_drawing_comes_back_the_same_and_opens_elsewhere(tmp_path):
    d = full_drawing(tmp_path, "R2018")
    path = tmp_path / "out.dxf"
    dxf_write.write_file(d, str(path), "R2018", Report())
    again, _ = dxf_read.read_file(str(path), report=Report())
    for h, e in d.ents.items():
        if e.owner != "model" or e.kind == "dimension":
            continue
        a, b = e.to_dict(), again.ents[h].to_dict()
        assert a["kind"] == b["kind"] and a["layer"] == b["layer"] and a["color"] == b["color"]
        if e.kind in ("circle", "line", "lwpolyline"):
            assert a == b
    before, after = ([e.to_dict() for e in x.ents.values() if e.kind == "hatch"] for x in (d, again))
    assert before == after
    doc = ezdxf.readfile(path)
    assert not doc.audit().errors
    solid = next(h for h in doc.modelspace().query("HATCH") if h.dxf.solid_fill and len(h.paths) == 2 and len(h.paths[0].vertices) == 4)
    assert not solid.xdata and [v[:2] for v in solid.paths[0].vertices] == [(0, 0), (90, 0), (90, 60), (0, 60)]
    turned = next(h for h in doc.modelspace().query("HATCH") if h.pattern and math.isclose(h.dxf.pattern_scale, 2.5))
    assert math.isclose(turned.pattern.lines[0].angle, 45 + math.degrees(0.3))
