import math

import ezdxf
import pytest
from ezdxf import xref
from ezdxf.entities import MText
from ezdxf.enums import TextEntityAlignment

from app.interchange import dwgdoc, dwgread, facewire
from app.interchange.xt import parse
from tests.interchange.common import metric, model, ok

SAVES = ["R2018", "R2004", "dxf"]


def save(doc, folder, version, name="out"):
    path = folder / ("%s.%s" % (name, "dxf" if version == "dxf" else "dwg"))
    doc.post("/interchange/saveas", {"path": str(path), "version": "" if version == "dxf" else version})
    return path


def reread(docs, path):
    docs.open(path).post("/close", {"force": True})
    return docs.open(path)


def seen_by_others(path):
    if path.suffix == ".dwg":
        dwgdoc.to_dxf(str(path), str(path) + ".dxf")
        return ezdxf.readfile(str(path) + ".dxf")
    return ezdxf.readfile(path)


def groups_in(path):
    return {name: (g.dxf.description, g.dxf.selectable, g.dxf.unnamed, sorted(e.dxftype() for e in g)) for name, g in seen_by_others(path).groups}


@pytest.fixture()
def grouped(tmp_path):
    d = ezdxf.new("R2018")
    m = d.modelspace()
    a, b, c = m.add_line((0, 0), (5, 5)), m.add_circle((3, 3), 2), m.add_line((9, 9), (8, 8))
    d.groups.new("BOLTS", "two things").set_data([a, b])
    d.groups.new(None, selectable=False).set_data([b, c])
    d.saveas(tmp_path / "groups.dxf")
    return tmp_path / "groups.dxf"


@pytest.mark.parametrize("version", SAVES)
def test_groups_of_another_program_and_of_formcad_are_groups_in_the_saved_file(docs, tmp_path, grouped, version):
    doc = docs.open(grouped)
    by = {tuple(e.get("start") or e["center"])[:2]: e["handle"] for e in model(doc)}
    ok(doc, "group", name="MINE", handles=[by[(9, 9)], by[(0, 0)]])
    path = save(doc, tmp_path, version)
    want = {"BOLTS": ("two things", 1, 0, ["CIRCLE", "LINE"]), "*A1": ("", 0, 1, ["CIRCLE", "LINE"]), "MINE": ("", 1, 0, ["LINE", "LINE"])}
    assert groups_in(path) == want
    for _ in range(2):
        doc = reread(docs, path)
        doc.command("line", points=[[1, 1], [2, 3]])
        doc.post("/save", {})
        assert groups_in(path) == want


@pytest.mark.parametrize("version", ["R2018", "dxf"])
def test_a_group_taken_apart_in_formcad_or_elsewhere_stays_apart(docs, tmp_path, grouped, version):
    doc = docs.open(grouped)
    ok(doc, "ungroup", name="BOLTS")
    path = save(doc, tmp_path, version)
    assert set(groups_in(path)) == {"*A1"}
    if version == "dxf":
        d = ezdxf.readfile(path)
        d.groups.delete("*A1")
        d.saveas(path)
        again = save(reread(docs, path), tmp_path, "dxf", "again")
        assert groups_in(again) == {}


@pytest.mark.parametrize("version", ["R2018", "R2000", "dxf"])
def test_the_paths_of_external_references_are_in_the_saved_file(docs, tmp_path, version):
    d = ezdxf.new("R2018")
    xref.define(d, "BASE", "refs\\base.dwg")
    xref.define(d, "OVER", "..\\over.dwg", overlay=True)
    d.modelspace().add_blockref("BASE", (10, 10))
    d.modelspace().add_blockref("OVER", (20, 10))
    d.saveas(tmp_path / "host.dxf")
    doc = docs.open(tmp_path / "host.dxf")
    for n in range(2):
        path = save(doc, tmp_path, version, "host%d" % n)
        blocks = seen_by_others(path).blocks
        assert {b: (blocks.get(b).block.dxf.xref_path, blocks.get(b).block.dxf.flags & 12) for b in ("BASE", "OVER")} == {"BASE": ("refs\\base.dwg", 4), "OVER": ("..\\over.dwg", 12)}
        doc = reread(docs, path)
        assert {e["block"]: e["position"][:2] for e in doc.entities("insert")} == {"BASE": [10, 10], "OVER": [20, 10]}


def test_what_a_loaded_reference_shows_is_not_copied_into_the_drawing_and_not_doubled(docs, tmp_path):
    part = ezdxf.new("R2018")
    part.modelspace().add_circle((0, 0), 4)
    part.blocks.new("CHAIR").add_line((0, 0), (1, 1))
    part.modelspace().add_blockref("CHAIR", (5, 5))
    part.saveas(tmp_path / "part.dxf")
    host = ezdxf.new("R2018")
    xref.define(host, "PART", "part.dxf")
    host.modelspace().add_blockref("PART", (0, 0))
    host.saveas(tmp_path / "host.dxf")
    path = tmp_path / "host.dxf"
    for _ in range(3):
        doc = reread(docs, path)
        assert [e["owner"] for e in doc.entities("circle")] == ["block:PART"]
        path = save(doc, tmp_path, "dxf", "next")
        blocks = ezdxf.readfile(path).blocks
        assert len(blocks.get("PART")) == 0 and "PART|CHAIR" not in blocks


@pytest.fixture()
def title_block(tmp_path):
    d = ezdxf.new("R2018")
    d.layers.add("TXT", color=3)
    m = d.modelspace()
    b = d.blocks.new("TITLE")
    b.add_line((0, 0), (10, 0))
    b.add_attdef("NO", (1, 1), "old", height=1, dxfattribs={"layer": "TXT", "color": 1})
    ref = m.add_blockref("TITLE", (50, 50))
    ref.add_attrib("NO", "A-1", (51, 51), {"height": 1, "layer": "TXT", "color": 1})
    ref.add_attrib("GONE", "no definition", (57, 53), {"height": 1.7, "rotation": 30, "color": 5})
    many = ref.add_attrib("NOTE", "", (51, 59), {"height": 1})
    text = MText.new(dxfattribs={"insert": (51, 59), "char_height": 1, "attachment_point": 5, "rotation": 30, "width": 12}, doc=d)
    text.text = "{\\C1;ONE}\\PTWO\\PTHREE"
    many.set_mtext(text)
    d.saveas(tmp_path / "title.dxf")
    return tmp_path / "title.dxf"


def attributes_in(path):
    return {a.dxf.tag: a for ref in seen_by_others(path).modelspace().query("INSERT") for a in ref.attribs}


@pytest.mark.parametrize("version", ["R2018", "dxf"])
def test_attributes_keep_what_was_edited_and_where_the_file_had_them(docs, tmp_path, title_block, version):
    doc = docs.open(title_block)
    (ref,) = doc.entities("insert")
    ok(doc, "attedit", handle=ref["handle"], values={"NO": "B-2"})
    ok(doc, "-attedit", handles=[ref["handle"]], tag="NO", set={"layer": "0", "color": 256})
    path = save(doc, tmp_path, version)
    for _ in range(2):
        got = attributes_in(path)
        no, stray, note = got["NO"], got["GONE"], got["NOTE"].virtual_mtext_entity()
        assert (no.dxf.text, no.dxf.layer, no.dxf.color) == ("B-2", "0", 256)
        assert stray.dxf.text == "no definition" and tuple(stray.dxf.insert)[:2] == pytest.approx((57, 53))
        assert (stray.dxf.height, stray.dxf.rotation, stray.dxf.color) == pytest.approx((1.7, 30, 5))
        assert note.text == "{\\C1;ONE}\\PTWO\\PTHREE" and tuple(note.dxf.insert)[:2] == pytest.approx((51, 59))
        assert (note.dxf.attachment_point, note.get_rotation(), note.dxf.width) == pytest.approx((5, 30, 12))
        doc = reread(docs, path)
        doc.command("line", points=[[1, 1], [2, 3]])
        doc.post("/save", {})
    ok(doc, "attedit", handle=ref["handle"], values={"NOTE": "FIRST\\PSECOND"})
    doc.post("/save", {})
    note = attributes_in(path)["NOTE"].virtual_mtext_entity()
    assert note.text == "FIRST\\PSECOND" and tuple(note.dxf.insert)[:2] == pytest.approx((51, 59))


def test_justified_text_says_in_a_dwg_where_it_is_aligned(docs, tmp_path):
    d = ezdxf.new("R2010")
    d.modelspace().add_text("MID", height=2).set_placement((33, 44), align=TextEntityAlignment.MIDDLE_CENTER)
    d.saveas(tmp_path / "text.dxf")
    path = save(docs.open(tmp_path / "text.dxf"), tmp_path, "R2010")
    (text,) = [o.fields for o in dwgread.read(str(path))["objects"].values() if o.name == "TEXT"]
    assert text["align"][:2] == (33, 44) and "unaligned" not in text


def test_a_justified_text_without_an_alignment_point_lies_at_the_origin_unless_formcad_wrote_it(docs, tmp_path, monkeypatch):
    from app.interchange.dwgcodec import ents_text

    d = ezdxf.new("R2010")
    d.modelspace().add_text("MID", height=2).set_placement((33, 44), align=TextEntityAlignment.MIDDLE_CENTER)
    d.saveas(tmp_path / "text.dxf")
    real = ents_text._text_flags
    monkeypatch.setattr(ents_text, "_text_flags", lambda r: real(r) | 2)
    from app.interchange import dwg

    dwg.dxf_to_dwg(str(tmp_path / "text.dxf"), str(tmp_path / "other.dwg"), "R2010")
    assert docs.open(tmp_path / "other.dwg").only("text")["align_point"][:2] == [0, 0]
    old = save(docs.open(tmp_path / "text.dxf"), tmp_path, "R2010", "old")
    assert docs.open(tmp_path / old.name).only("text")["align_point"][:2] == [33, 44]


@pytest.mark.parametrize("share", [0.5, 0.8])
def test_a_dxf_that_is_cut_off_says_that_objects_are_missing_and_shows_the_rest(engine, docs, tmp_path, share):
    d = ezdxf.new("R2018")
    for i in range(200):
        d.modelspace().add_line((i, 0), (i, 10))
    d.saveas(tmp_path / "whole.dxf")
    text = (tmp_path / "whole.dxf").read_text()
    first, last = text.index("\nAcDbLine\n"), text.rindex("\nAcDbLine\n")
    (tmp_path / "cut.dxf").write_text(text[:int(first + share * (last - first))])
    out = engine.post("/api/interchange/open", {"path": str(tmp_path / "cut.dxf")})
    assert out["notes"]["warnings"][0].startswith("This file is cut off before its end, so objects are missing") and out["notes"]["dropped"]
    got = docs.open(tmp_path / "cut.dxf").entities("line")
    assert abs(len(got) - 200 * share) <= 2 and [e["start"][0] for e in got] == list(range(len(got)))
    whole = engine.post("/api/interchange/open", {"path": str(tmp_path / "whole.dxf")})
    assert not whole["notes"]["warnings"] and not whole["notes"]["dropped"]
    docs.open(tmp_path / "whole.dxf")


@pytest.fixture()
def faces(tmp_path):
    d = ezdxf.new("R2018")
    m = d.modelspace()
    m.add_3dface([(0, 0, 0), (10, 0, 0), (10, 8, 5), (0, 8, 5)], dxfattribs={"color": 3, "invisible_edges": 2})
    ezdxf.render.forms.cube().scale_uniform(4).translate(30, 0, 0).render_polyface(m, dxfattribs={"color": 1})
    ezdxf.render.forms.cube().translate(20, 0, 0).render_mesh(m)
    net = m.add_polymesh((3, 4))
    for i in range(3):
        for j in range(4):
            net.set_mesh_vertex((i, j), (i * 10, j * 5 + 50, i))
    d.saveas(tmp_path / "faces.dxf")
    return tmp_path / "faces.dxf"


def test_faces_and_meshes_of_other_programs_are_shown_and_saved_in_place(docs, tmp_path, faces):
    from app.doc.service import service

    doc = docs.open(faces)
    ents = list(service.get(doc.id).drawing.ents.values())
    assert [len(facewire.lines(e.raw)) for e in ents] == [3, 12, 12, 17]
    assert [e.bounds() for e in ents] == [[0, 0, 10, 8], [28, -2, 32, 2], [19.5, -0.5, 20.5, 0.5], [0, 50, 20, 65]]
    ok(doc, "chprop", handles=[ents[0].handle], color=6)
    for _ in range(2):
        path = save(doc, tmp_path, "R2018")
        got = list(seen_by_others(path).modelspace())
        assert [e.dxftype() for e in got] == ["3DFACE", "POLYLINE", "MESH", "POLYLINE"]
        assert [tuple(p) for p in got[0].wcs_vertices()] == [(0, 0, 0), (10, 0, 0), (10, 8, 5), (0, 8, 5)] and got[0].dxf.color == 6
        doc = reread(docs, path)


def test_a_face_can_be_turned_and_moved():
    tags = [[0, "3DFACE"], [10, "1"], [20, "0"], [30, "2"], [11, "3"], [21, "0"], [31, "2"], [12, "3"], [22, "4"], [32, "2"], [13, "1"], [23, "4"], [33, "2"], [1001, "X"], [1010, "7"], [1020, "7"], [1030, "7"]]
    out = facewire.placed({"dxf_tags": tags}, ((0, -1, 0), (1, 0, 0), (0, 0, 1)), (10, 0, 1))
    assert facewire.lines(out)[0] == [[10, 1, 3], [10, 3, 3]] and out["dxf_tags"][-3:] == tags[-3:]


@pytest.mark.kernel
def test_parasolid_text_is_written_in_the_schema_whose_layouts_are_published(docs, tmp_path):
    doc = metric(docs())
    ok(doc, "box", corner=[0, 0, 0], size=[40, 30, 10])
    ok(doc, "export", path=str(tmp_path / "box.x_t"))
    data = (tmp_path / "box.x_t").read_bytes()
    assert b"SCH=SCH_1300000_13006;" in data
    part = parse.parse(data)
    assert part.schema.startswith("SCH_1300000_13006")
    points = {tuple(round(1000 * c, 6) for c in n["pvec"]) for n in part.nodes.values() if n.type == 29}
    assert points == {(x, y, z) for x in (0, 40) for y in (0, 30) for z in (0, 10)}
