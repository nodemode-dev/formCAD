"""Simple objects are written into a DWG file without a DXF text in between. The file must hold the same records, bit for bit in value,
as the file that goes the long way. Handles that the writer gives out itself are compared by their order."""

import pytest

from app.doc import container
from app.doc import entities as E
from app.doc import groups
from app.doc import tables as T
from app.doc.model import Drawing
from app.interchange import dwgread, dwgstraight, files

VERSIONS = ["R2000", "R2004", "R2007", "R2010", "R2013", "R2018"]
LOOKS = [{}, {"color": 0}, {"color": 5}, {"color": "#102030"}, {"linetype": "ByBlock"}, {"linetype": "Continuous"}, {"linetype": "Hidden"}, {"lineweight": 50}, {"lineweight": -2},
         {"visible": False}, {"transparency": 60}, {"transparency": "ByBlock"}, {"ltscale": 2.5}, {"layer": "Küche 図"}, {"thickness": 4.0}, {"normal": [0.0, 0.0, -1.0]}, {"normal": [0.6, 0.0, 0.8]},
         {"xdata": {"ANOTHER": [[1000, "note"]]}}]


def drawing():
    d = Drawing(True)
    d.table_set("layers", {**T.new_layer("Küche 図"), "color": 3})
    d.table_set("textstyles", {**T.new_textstyle("Back"), "backwards": True})
    d.define_block("DOOR", [1, 2, 0], "")
    d.define_block("*U7", [0, 0, 0], "")
    d.add_entity(E.Line(start=[0, 0, 0], end=[900, 0, 0]), "block:DOOR")
    d.add_entity(E.Arc(center=[0, 0, 0], radius=900, start_angle=0.0, end_angle=1.5), "block:DOOR")
    d.add_entity(E.Circle(center=[0, 0, 0], radius=9), "block:*U7")
    for i, look in enumerate(LOOKS):
        flat = {k: v for k, v in look.items() if k != "thickness"}
        for e in (E.Line(start=[i, 0.1, i % 2], end=[i + 9.3, 7.7, 0], **look), E.Circle(center=[i, 5, 0], radius=2.5 + i, **look), E.Point(position=[i, 9, 1], angle=0.3 * i, **look),
                  E.Arc(center=[i, 8, 3], radius=2, start_angle=0.2 * i, end_angle=5.0, **look), E.Ellipse(center=[i, 5, 0], major=[10, 3, 0], ratio=0.4, start_param=0.1, end_param=5.5, **flat),
                  E.Ray(base=[i, 0, 0], direction=[0.6, 0.8, 0], **flat), E.XLine(base=[i, 0, 0], direction=[0.6, 0.8, 0], **flat),
                  E.Solid(corners=[[0, 0, 0], [5, 0, 0], [0, i + 1, 0]], **look), E.Text(position=[i, 1, 0], text="Tür ^ %%c \t 図 \\U+0041", height=2.5, rotation=0.1 * i, width_factor=0.8, oblique=0.1, **look),
                  E.Text(position=[i, 1, 0], align_point=[i + 5, 1, 0], halign=1, valign=2, text="Mitte", style="Back", **look),
                  E.MText(position=[i, 2, 0], contents="Eins\nZwei {\\H2x;drei} ^ 図", height=3, width=50, rotation=0.2 * i, attachment=i % 9 + 1, line_spacing=1.3, line_spacing_style=2, **flat),
                  E.LwPolyline(vertices=[{"p": [0, i], "bulge": 0.5, "sw": 0.0, "ew": 1.0}, {"p": [9, i], "bulge": 0.0, "sw": 0.0, "ew": 0.0}, {"p": [9, 9 + i], "bulge": -1.0, "sw": 0.0, "ew": 0.0}], closed=bool(i % 2), linetype_gen=True, elevation=2.0, **look),
                  E.LwPolyline(vertices=[{"p": [0, i], "bulge": 0.0, "sw": 0.0, "ew": 0.0}, {"p": [9, i], "bulge": 0.0, "sw": 0.0, "ew": 0.0}], const_width=0.7, **look),
                  E.Insert(block="DOOR", position=[i, 3, 0], scale=[1, 1 + i, 1], rotation=0.5 * i, **flat), E.Insert(block="DOOR", position=[i, 4, 0], array={"rows": 2, "cols": 3, "row_spacing": 10.0, "col_spacing": 20.0}, **flat),
                  E.Insert(block="*U7", position=[i, 4, 0], **flat), E.Polyline3d(points=[[0, 0, 0], [1, 1, i]], **flat)):
            d.add_entity(e)
    edge = d.add_entity(E.LwPolyline(vertices=[{"p": p, "bulge": 0.0, "sw": 0.0, "ew": 0.0} for p in ([0, 0], [30, 0], [30, 30])], closed=True))
    d.add_entity(E.Hatch(pattern="SOLID", solid=True, associative=True, loops=[{"vertices": [{"p": p, "bulge": 0.0} for p in ([0, 0], [30, 0], [30, 30])], "sources": [edge], "outer": True, "depth": 0}]))
    groups.create(d, [d.add_entity(E.Line(start=[0, 0, 0], end=[1, 2, 0])), d.add_entity(E.Line(start=[0, 0, 0], end=[1, 3, 0]))], "PAIR")
    d.add_entity(E.Line(start=[0, 0, 0], end=[300, 0, 0]), "layout:Layout1")
    return d


NOT_COMPARED = {"_hraw", "size_bits", "_strflag", "handle"}


def close(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return a == pytest.approx(b, rel=1e-13, abs=1e-13)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, str) and isinstance(b, str):
        return a.casefold() == b.casefold()
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(map(close, a, b))
    return a == b


def records(d, path, version):
    report = files.write_any(d, str(path), version)
    info = dwgread.read(str(path))
    assert info["unreadable"] == 0
    top = max(d.ents)
    made = {h: "made %d" % i for i, h in enumerate(sorted(h for h in info["records"] if h > top))}

    def named(v):
        if isinstance(v, dict):
            return {k: made.get(x, x) if k == "ref" else named(x) for k, x in v.items()}
        return [named(x) for x in v] if isinstance(v, (list, tuple)) else v

    return {made.get(h, h): {k: named(v) for k, v in r.items() if k not in NOT_COMPARED} for h, r in info["records"].items()}, report


def same_file(d, tmp_path, monkeypatch, version, least):
    with monkeypatch.context() as m:
        m.setattr(dwgstraight, "split", lambda d, *_a: (d, {}))
        want, told = records(d, tmp_path / "long.dwg", version)
    _slim, stands = dwgstraight.split(d, version, files.Report())
    assert sum(len(row) for row, _rest in stands.values()) >= least
    have, said = records(d, tmp_path / "short.dwg", version)
    assert have.keys() == want.keys()
    for h, r in have.items():
        if r["_name"] not in ("XRECORD", "DICTIONARYVAR"):
            if r["_name"] == "MTEXT":
                r["eed"] = want[h]["eed"] = []
            assert close(r, want[h]), (r["_name"], [(k, r.get(k), want[h].get(k)) for k in r if not close(r.get(k), want[h].get(k))])
    assert said.to_dict() == told.to_dict()


@pytest.mark.parametrize("version", VERSIONS)
def test_the_file_is_the_same_as_the_long_way_makes_it(tmp_path, monkeypatch, version):
    same_file(drawing(), tmp_path, monkeypatch, version, 200)


@pytest.mark.parametrize("name", ["blocks", "text", "dimensions", "draw-all-part2", "leaders-tables"])
def test_everyday_drawings_are_written_the_same_both_ways(repo, tmp_path, monkeypatch, name):
    got = container.load(str(repo / "fixtures" / (name + ".fcad")))
    d = got[0] if isinstance(got, tuple) else got
    monkeypatch.setattr(dwgstraight, "FEW", 1)
    same_file(d, tmp_path, monkeypatch, "R2018", 1)


@pytest.mark.parametrize("version", VERSIONS)
@pytest.mark.parametrize("least", [1, 10 ** 9])
def test_a_layer_with_letters_of_another_script_is_in_the_file_once(tmp_path, monkeypatch, version, least):
    monkeypatch.setattr(dwgstraight, "FEW", least)
    d = Drawing(True)
    d.table_set("layers", {**T.new_layer("Küche 図"), "color": 3})
    d.add_entity(E.Line(start=[0, 0, 0], end=[1, 2, 0], layer="Küche 図"))
    d.add_entity(E.Text(text="a", layer="Küche 図"))
    rows, _report = records(d, tmp_path / "once.dwg", version)
    layers = {h: r for h, r in rows.items() if r["_name"] == "LAYER"}
    assert sorted(r["name"] for r in layers.values()) == ["0", "Defpoints", "Küche 図"]
    assert {layers[r["layer"]["ref"]]["name"] for r in rows.values() if r["_name"] in ("LINE", "TEXT")} == {"Küche 図"}


def test_objects_that_are_not_in_the_order_of_their_handles_keep_their_order(tmp_path):
    d = Drawing(True)
    hs = [d.add_entity(E.Line(start=[i, 0, 0], end=[i, 5, 0])) for i in range(300)]
    d.spaces["model"] = hs[150:] + hs[:150]
    files.write_any(d, str(tmp_path / "o.dwg"), "R2018")
    back, _report, _kind = files.read_any(str(tmp_path / "o.dwg"))
    assert [round(back.ents[h].start[0]) for h in back.spaces["model"]] == list(range(150, 300)) + list(range(150))


def test_a_drawing_with_field_codes_is_left_to_the_dxf_writer_that_works_them_out():
    d = Drawing(True)
    for i in range(300):
        d.add_entity(E.Line(start=[i, 0, 0], end=[i, 5, 0]))
    assert dwgstraight.split(d, "R2018", files.Report())[1]
    d.add_entity(E.Text(text="Scale %{sheet:scale}"))
    assert dwgstraight.split(d, "R2018", files.Report()) == (d, {})
