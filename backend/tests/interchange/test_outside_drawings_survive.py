import math

import ezdxf
import pytest
from ezdxf.entities.mleader import LeaderData, LeaderLine


def _outside_drawing(path):
    d = ezdxf.new("R2018", setup=True)
    d.header["$MEASUREMENT"] = 1
    d.header["$INSUNITS"] = 4
    m = d.modelspace()
    m.add_lwpolyline([(0, 0), (9, 0), (9, 4)], dxfattribs={"flags": 128, "thickness": 3, "lineweight": 50})
    m.add_spline([(20, 500), (80, 540), (160, 510), (220, 560)])
    blk = d.blocks.new("TAG")
    blk.add_attdef("SECRET", (0, 0), "x", height=2.0, dxfattribs={"flags": 1})
    dim = m.add_linear_dim(base=(0, -20), p1=(0, 0), p2=(90, 0))
    dim.render()
    h = m.add_hatch()
    h.dxf.discard("color")
    h.set_pattern_fill("ANSI31", scale=2.0, angle=30, color=256)
    p = h.paths.add_edge_path()
    p.add_line((0, 0), (100, 0))
    p.add_line((100, 0), (100, 50))
    p.add_arc((50, 50), 50, 0, 180)
    p.add_line((0, 50), (0, 0))
    ml = m.add_multileader_mtext("Standard")
    ml.set_content("NOTE", char_height=4.0)
    ml.build(insert=ezdxf.math.Vec2(700, 460))
    one = LeaderData()
    one.has_last_leader_line = one.has_dogleg_vector = 1
    one.last_leader_point = ezdxf.math.Vec3(690, 458, 0)
    line = LeaderLine()
    line.vertices = [ezdxf.math.Vec3(630, 410, 0)]
    one.lines.append(line)
    ml.multileader.context.leaders.append(one)
    d.saveas(path)
    return dim.dimension.dxf.geometry


def _area(verts):
    total = 0.0
    for a, b in zip(verts, verts[1:] + verts[:1]):
        (x0, y0), (x1, y1) = a["p"][:2], b["p"][:2]
        total += (x0 * y1 - x1 * y0) / 2.0
        ang = 4.0 * math.atan(a["bulge"])
        chord = math.dist((x0, y0), (x1, y1))
        if ang:
            r = chord / (2.0 * math.sin(abs(ang) / 2.0))
            total += math.copysign(r * r * (abs(ang) - math.sin(abs(ang))) / 2.0, ang)
    return abs(total)


def _one(doc, kind):
    found = [e for e in doc.entities(kind) if e["owner"] == "model"]
    assert len(found) == 1, (kind, len(found))
    return found[0]


def _check(doc, picture):
    line = _one(doc, "lwpolyline")
    assert (line["linetype_gen"], line["thickness"], line["lineweight"]) == (True, 3.0, 50)
    assert _one(doc, "spline")["fit_points"] == [[20, 500, 0], [80, 540, 0], [160, 510, 0], [220, 560, 0]]
    hatch = _one(doc, "hatch")
    assert hatch["color"] == 256 and _area(hatch["loops"][0]["vertices"]) == pytest.approx(5000 + math.pi * 1250, rel=1e-9)
    assert _one(doc, "mleader")["leaders"][0]["pts"] == [[630, 410], [690, 458]]
    assert _one(doc, "dimension")["block"] == picture


def test_what_another_program_drew_is_still_there_after_a_save_as_dwg(docs, tmp_path):
    picture = _outside_drawing(tmp_path / "outside.dxf")
    first = docs.open(tmp_path / "outside.dxf")
    _check(first, picture)
    for version in ("R2000", "R2018"):
        saved = tmp_path / ("saved-%s.dwg" % version)
        first.post("/interchange/export", {"path": str(saved), "version": version})
        if version == "R2018":
            _check(docs.open(saved), picture)
        else:
            assert _one(docs.open(saved), "lwpolyline")["thickness"] == 3.0


def test_a_hatch_is_written_with_the_lines_the_dxf_rules_ask_for(docs, tmp_path):
    _outside_drawing(tmp_path / "outside.dxf")
    doc = docs.open(tmp_path / "outside.dxf")
    doc.post("/interchange/export", {"path": str(tmp_path / "out.dxf")})
    line = ezdxf.readfile(tmp_path / "out.dxf").modelspace().query("HATCH").first.pattern.lines[0]
    spacing = 3.175 * 2.0
    turn = math.radians(75.0)
    assert line.angle % 360.0 == pytest.approx(75.0)
    assert (line.offset.x, line.offset.y) == pytest.approx((-spacing * math.sin(turn), spacing * math.cos(turn)), abs=1e-6)
