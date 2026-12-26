"""A DWG file is decoded once, and its simple objects go straight into the drawing. Two readers written apart from each other, the
short way and the long way over a DXF text, must give the same drawing."""

import math
import struct

import ezdxf
import pytest

from app.interchange import dwg, dwgdoc, dwgfast, dwgread, files

VERSIONS = ["R2000", "R2004", "R2007", "R2010", "R2013", "R2018"]


def foreign():
    doc = ezdxf.new("R2018", setup=True)
    space = doc.modelspace()
    for i, name in enumerate(("Wände", "Türen", "Maße")):
        doc.layers.add(name, color=i + 1, linetype="DASHED")
    door = doc.blocks.new("DOOR", base_point=(1, 2))
    door.add_line((0, 0), (900, 0), {"color": 0, "linetype": "ByBlock"})
    door.add_arc((0, 0), 900, 0, 90, {"layer": "Türen"})
    outer = doc.blocks.new("OUTER")
    outer.add_blockref("DOOR", (5, 5), {"rotation": 30})
    looks = [{}, {"color": 5}, {"true_color": 0x102030}, {"linetype": "DASHED", "ltscale": 2.5}, {"lineweight": 50}, {"invisible": 1}, {"transparency": 0x02000080}, {"layer": "Wände"}, {"thickness": 3.5}]
    for i, look in enumerate(looks):
        a = {"layer": "Maße", **look}
        flat = {k: v for k, v in a.items() if k != "thickness"}
        space.add_line((i, 0.1 * i, i % 2), (i + 10.3, 7.7, i % 3), a)
        space.add_circle((i, 50, 0), 3 + i, a)
        space.add_arc((i, 80, 1), 2.5, 33.3 * i, 350, a)
        space.add_point((i, 90, i), {**a, "angle": 15 * i})
        space.add_lwpolyline([(0, i, 0, 0, 0.5), (5, i, 1, 2, 0), (9, i + 3, 0, 0, -1)], format="xyseb", close=bool(i % 2), dxfattribs={**a, "flags": 128})
        space.add_lwpolyline([(0, i), (0, i), (9, i + 3)], dxfattribs={**a, "const_width": 0.7, "elevation": 4})
        space.add_ellipse((i, 5), (10, 3), 0.4, 0.1 * i, 5, flat)
        space.add_solid([(0, 0), (1, 0), (0, i + 1), (1, 1)][: 3 + i % 2], a)
        space.add_text("Küche %d ^ 3/4\" \\ %%%%d" % i, height=2.5, dxfattribs={**a, "insert": (i, 100), "rotation": 10 * i, "width": 0.8, "oblique": 5})
        space.add_text("Mitte", height=2, dxfattribs=a).set_placement((i, 120), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
        space.add_text("Fit", height=2, dxfattribs=a).set_placement((i, 130), (i + 9, 131), align=ezdxf.enums.TextEntityAlignment.FIT)
        space.add_mtext("Eins\\PZwei {\\H2x;drei} 日本 %d" % i, dxfattribs={**flat, "insert": (i, 140), "char_height": 3, "width": 40, "attachment_point": i % 9 + 1, "text_direction": (1, 0.3 * i, 0), "line_spacing_factor": 1.2, "style": "OpenSans"})
        space.add_blockref("DOOR" if i % 2 else "OUTER", (i, 200, 1), {**flat, "xscale": -1 if i == 3 else 1, "yscale": 1 + i, "zscale": 1, "rotation": 45 * i})
        space.add_ray((i, 1), (0.6, 0.8), flat)
        space.add_xline((i, 1), (0.6, 0.8), flat)
    tilted = space.add_circle((1, 2, 3), 4, {"extrusion": (0, 0, -1)})
    space.add_line((0, 0), (9, 9)).set_xdata("ACAD", [(1000, "keep me")])
    group = doc.groups.new("PAIR")
    group.set_data([space.add_line((1, 1), (2, 2)), tilted])
    lay = space.add_blockref("DOOR", (7, 7))
    lay.add_attrib("NR", "12", (7, 8))
    hatch = space.add_hatch(3)
    edge = space.add_lwpolyline([(0, 0), (30, 0), (30, 30)], close=True)
    path = hatch.paths.add_polyline_path([(0, 0), (30, 0), (30, 30)], is_closed=True)
    hatch.associate(path, [edge])
    space.add_linear_dim(base=(0, -5), p1=(0, 0), p2=(30, 0)).render()
    doc.layout("Layout1").add_text("Sheet", height=5, dxfattribs={"insert": (10, 10)})
    doc.layout("Layout1").add_line((0, 0), (200, 0))
    return doc


def written(tmp_path, version, doc=None):
    mid, out = tmp_path / "mid.dxf", tmp_path / ("%s.dwg" % version)
    (doc or foreign()).saveas(mid)
    dwg.dxf_to_dwg(str(mid), str(out), version)
    return str(out)


def flat(value):
    if isinstance(value, dict):
        return {k: flat(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [flat(v) for v in value]
    return float("%.11g" % value) + 0.0 if isinstance(value, float) else value


def opened(path):
    d, _report, _kind = files.read_any(path)
    return {h: flat(e.to_dict()) for h, e in d.ents.items()}, {k: list(v) for k, v in d.spaces.items()}


@pytest.mark.parametrize("version", VERSIONS)
def test_the_short_way_gives_the_same_drawing_as_the_long_way(tmp_path, monkeypatch, version):
    path = written(tmp_path, version)
    simple = {}
    info = dwgread.read(path, simple)
    assert len(simple) > 120 and not set(simple) & set(info["objects"]) and not set(simple) & set(info["records"])
    ents, spaces = opened(path)
    monkeypatch.setattr(dwgfast, "take", lambda *_a: {})
    long_ents, long_spaces = opened(path)
    assert ents.keys() == long_ents.keys()
    for h, e in ents.items():
        assert e == long_ents[h]
    assert spaces == long_spaces


@pytest.mark.parametrize("version", ["R2000", "R2007", "R2018"])
def test_the_objects_made_from_the_records_are_those_of_the_older_reader(tmp_path, version):
    info = dwgread.read(written(tmp_path, version))
    c, classes, omap = info["codec"]
    seen = 0
    for h, loc in omap:
        old, new = dwgread.parse_object(c, loc + c.base, classes), info["objects"][h]
        assert (new.name, new.owner, new.layer, new.ltype, new.color, new.entmode, new.invisible) == (old.name, old.owner, old.layer, old.ltype, old.color, old.entmode, old.invisible), old.name
        have = {k: v for k, v in new.fields.items() if k in old.fields}
        assert flat(have) == flat(old.fields), old.name
        seen += 1
    assert seen > 200


def test_the_drawing_order_of_the_file_is_kept(tmp_path, monkeypatch):
    doc = ezdxf.new("R2018")
    space = doc.modelspace()
    made = [space.add_line((i, 0), (i, 9)) if i % 3 else space.add_mline([(i, 0), (i, 9)]) for i in range(12)]
    table = [(e.dxf.handle, "%X" % (0x5000 - i)) for i, e in enumerate(made)]
    space.set_redraw_order(table)
    path = written(tmp_path, "R2018", doc)
    ents, spaces = opened(path)
    order = [ents[h].get("start", ents[h].get("vertices", [{}])[0] if ents[h]["kind"] == "mline" else None) for h in spaces["model"]]
    xs = [p[0] if isinstance(p, list) else p["p"][0] for p in order]
    assert xs == list(range(11, -1, -1))


CODEPAGES = {"cp1251": (29, "Кухня план"), "gbk": (39, "配电盘"), "cp932": (38, "図面"), "cp1250": (28, "Łazienka")}


@pytest.mark.parametrize("codec", CODEPAGES)
@pytest.mark.parametrize("version", ["R2000", "R2004"])
def test_texts_and_layers_are_read_in_the_code_page_of_the_file(tmp_path, monkeypatch, version, codec):
    from app.interchange.dwgcodec import bits, files as F

    number, word = CODEPAGES[codec]
    doc = ezdxf.new("R2000")
    doc.layers.add(word)
    doc.modelspace().add_text(word, dxfattribs={"layer": word})
    doc.modelspace().add_mtext(word + "\\P2", dxfattribs={"layer": word})
    monkeypatch.setattr(bits, "TEXT_CODEC", codec)
    whole = F.write_file
    monkeypatch.setattr(F, "write_file", lambda ver, h, c, o, extras=None: whole(ver, h, c, o, {**(extras or {}), "codepage": number}))
    path = written(tmp_path, version, doc)
    monkeypatch.undo()
    with open(path, "rb") as fh:
        assert struct.unpack_from("<H", fh.read(32), 0x13)[0] == number
    ents, _spaces = opened(path)
    assert sorted((e["kind"], e["layer"], e.get("text") or e.get("contents")) for e in ents.values()) == [("mtext", word, word + "\\P2"), ("text", word, word)]


@pytest.mark.parametrize("version", VERSIONS)
def test_names_in_other_scripts_come_back_from_every_version(tmp_path, version):
    from app.doc import entities as E
    from app.doc import tables as T
    from app.doc.model import Drawing

    word, path = "Кухня 図", str(tmp_path / "names.dwg")
    for _ in range(2):
        d = Drawing(True)
        d.table_set("layers", T.new_layer(word))
        d.table_set("textstyles", T.new_textstyle(word))
        d.define_block(word, [0, 0, 0], word)
        d.add_entity(E.Line(start=[0, 0, 0], end=[1, 1, 0]), "block:" + word)
        d.add_entity(E.Text(text=word, layer=word, style=word))
        d.add_entity(E.Insert(block=word, layer=word))
        files.write_any(d, path, version)
        d, _report, _kind = files.read_any(path)
        assert all(d.tables[t].has(word) for t in ("layers", "textstyles", "blocks"))
        assert {(e.kind, e.layer) for e in d.entities("model")} == {("text", word), ("insert", word)}


def test_an_object_with_a_cut_or_strange_frame_is_left_to_the_long_way(tmp_path):
    path = written(tmp_path, "R2018")
    info = dwgread.read(path)
    c, _classes, omap = info["codec"]
    good = dwgfast.take(c, omap)
    for step in (3, 7, 11):
        body = bytearray(c.objects)
        for i in range(0, len(body), step * 97):
            body[i] ^= 0x5A
        c.objects = bytes(body)
        for row in dwgfast.take(c, omap).values():
            assert row.ent.kind and math.isfinite(row.handle)
        c.objects = bytes(body[: len(body) // 2])
        assert len(dwgfast.take(c, omap)) < len(good)


def test_a_file_that_is_opened_directly_keeps_a_stated_form(tmp_path):
    simple = {}
    info = dwgread.read(written(tmp_path, "R2013"), simple)
    doc, stats = dwgdoc.build(info)
    assert stats["placed"] + len(simple) >= 150 and not stats["skipped"]
    assert len(doc.modelspace()) < len(simple)
