import io
import math
import re
import struct
import zlib

import ezdxf
import pytest

from tests.annotation import _read as R
from tests.interchange.common import ok

PT = 72.0 / 25.4
INCH = 25.4
NAMES = ["A-101", "Detail", "Strip"]
SHEETS = {"A-101": (914.4, 609.6), "Detail": (420.0, 297.0), "Strip": (300.0, 200.0)}


def setup(lay, order, **values):
    lay.dxf.taborder = order
    for k, v in values.items():
        lay.dxf.set(k, v)


def window(lay, number, centre, size, view, height, **more):
    return lay.new_entity("VIEWPORT", {"id": number, "status": number, "center": centre, "width": size[0], "height": size[1], "view_center_point": view, "view_height": height, **more})


def foreign(units=1):
    """An inch sheet, a turned metric sheet with uneven margins and a window plot at 25.4:1, none of them made by FormCAD."""
    doc = ezdxf.new("R2018")
    doc.header["$MEASUREMENT"] = units
    doc.header["$INSUNITS"] = 4 if units else 1
    doc.layers.add("VP", color=8).dxf.plot = 0
    doc.layers.add("WALLS", color=1).dxf.lineweight = 70
    doc.layers.add("NOTES", color=3)
    doc.layers.get("NOTES").dxf.flags = 2
    msp = doc.modelspace()
    msp.add_line((1000, 500), (1480, 500), {"layer": "WALLS"})
    msp.add_line((1000, 500), (1000, 600), {"layer": "NOTES"})

    a = doc.paperspace()
    doc.layouts.rename(a.name, "A-101")
    setup(a, 2, paper_width=914.4, paper_height=609.6, paper_size="ARCH_D_(36.00_x_24.00_Inches)", plot_paper_units=0, plot_rotation=0, plot_type=5, plot_layout_flags=688)
    window(a, 1, (18, 12), (39.6, 26.4), (18, 12), 26.4)
    window(a, 2, (15, 12), (24, 18), (1240, 550), 18 * 48, layer="VP")
    a.add_line((0.5, 0.5), (35.5, 0.5))

    b = doc.layouts.new("Detail")
    setup(b, 1, paper_width=297, paper_height=420, paper_size="ISO_A3_(297.00_x_420.00_MM)", plot_paper_units=1, plot_rotation=1, plot_type=5, plot_layout_flags=688,
          left_margin=5, bottom_margin=17, right_margin=6, top_margin=18, current_style_sheet="monochrome.ctb")
    window(b, 1, (180, 140), (420, 297), (180, 140), 297)
    turned = window(b, 2, (180, 140), (300, 200), (40, 30), 400, view_twist_angle=30, view_target_point=(1200, 520, 0), flags=16384)
    turned.frozen_layers = ["NOTES"]
    window(b, 3, (20, 20), (30, 30), (0, 0), 30, status=0, flags=131072)
    b.add_line((0, 0), (100, 0))

    c = doc.layouts.new("Strip")
    setup(c, 3, paper_width=300, paper_height=200, paper_size="Strip", plot_paper_units=1, plot_rotation=0, plot_type=4, plot_layout_flags=128 + 32 + 512,
          left_margin=10, bottom_margin=12, right_margin=10, top_margin=12, plot_window_x1=2, plot_window_y1=1, plot_window_x2=11, plot_window_y2=7,
          scale_numerator=INCH, scale_denominator=1, standard_scale_type=0, plot_origin_x_offset=3, plot_origin_y_offset=4, current_style_sheet="Office.ctb")
    c.add_line((2, 1), (6, 1))
    return doc


def written(tmp_path, kind, doc=None):
    doc = doc or foreign()
    if kind == "dxf":
        path = tmp_path / "foreign.dxf"
        doc.saveas(path)
    else:
        from app.interchange.dwgcodec import writer

        path = tmp_path / ("foreign-%s.dwg" % kind)
        writer.write_dwg(doc, str(path), kind)
    return path


KINDS = ["dxf", "R2000", "R2018"]


def setup_of(doc, name):
    return doc.get("/layouts/%s/pagesetup" % name)


def windows(doc, name):
    return doc.get("/viewports", layout=name)["viewports"]


def plotted(engine, doc, name, **more):
    _job, data = R.plot(engine, doc, "pdf", {"layout": name, "compress": False, **more})
    return data


def lengths(data):
    return [math.dist(a, b) / PT for a, b in R.pdf_segments(data)]


def has(values, want, tol=0.01):
    return any(abs(v - want) <= tol for v in values)


@pytest.mark.parametrize("kind", KINDS)
def test_sheets_of_another_program_keep_their_order_size_margins_and_windows(docs, tmp_path, kind):
    d = docs.open(written(tmp_path, kind))
    rows = d.get("/layouts")["layouts"]
    assert [r["name"] for r in rows] == ["Detail", "A-101", "Strip"]
    for r in rows:
        assert (r["width"], r["height"]) == pytest.approx(SHEETS[r["name"]])
    ps = setup_of(d, "Detail")
    assert ps["margins"] == pytest.approx([18, 5, 17, 6])
    assert ps["style_table"] == "monochrome.ctb"
    vps = windows(d, "A-101")
    assert len(vps) == 1
    assert (vps[0]["center"], vps[0]["size"]) == ([15, 12], [24, 18])
    assert vps[0]["viewCenter"] == pytest.approx([1240, 550]) and vps[0]["scale"] == pytest.approx(48)
    turned, off = windows(d, "Detail")
    assert (turned["locked"], turned["frozen"], turned["on"], off["on"]) == (True, ["NOTES"], True, False)
    assert windows(d, "Strip") == []


@pytest.mark.parametrize("kind", KINDS)
def test_layer_lineweight_no_plot_and_new_window_freeze_are_read(docs, tmp_path, kind):
    layers = {r["name"]: r for r in docs.open(written(tmp_path, kind)).get("/layers")["layers"]}
    assert layers["VP"]["plot"] is False and layers["WALLS"]["plot"] is True
    assert (layers["WALLS"]["lineweight"], layers["NOTES"]["lineweight"]) == (70, -3)
    assert (layers["NOTES"]["new_vp_freeze"], layers["WALLS"]["new_vp_freeze"]) == (True, False)


@pytest.mark.parametrize("kind", KINDS)
def test_a_window_on_a_no_plot_layer_plots_what_it_shows_and_not_its_frame(engine, docs, tmp_path, kind):
    d = docs.open(written(tmp_path, kind))
    data = plotted(engine, d, "A-101")
    x0, y0, x1, y1 = R.pdf_media_boxes(data)[0]
    assert ((x1 - x0) / PT, (y1 - y0) / PT) == pytest.approx((914.4, 609.6), abs=0.02)
    got = lengths(data)
    assert has(got, 480 / 48 * INCH) and has(got, 35 * INCH)
    _job, svg = R.plot(engine, d, "plot", {"layout": "A-101", "output": "svg"})
    drawn = [math.dist(a, b) for a, b in R.svg_segments(re.sub(rb"<clipPath.*?</clipPath>", b"", svg, flags=re.S))]
    assert has(drawn, 480 / 48 * INCH) and not has(drawn, 24 * INCH) and not has(drawn, 18 * INCH)


@pytest.mark.parametrize("state", ["off", "frozen"])
def test_a_window_on_a_layer_that_is_off_plots_and_on_a_frozen_layer_does_not(engine, docs, tmp_path, state):
    doc = foreign()
    layer = doc.layers.get("VP")
    layer.off() if state == "off" else layer.freeze()
    d = docs.open(written(tmp_path, "dxf", doc))
    assert has(lengths(plotted(engine, d, "A-101")), 480 / 48 * INCH) is (state == "off")


@pytest.mark.parametrize("kind", ["dxf", "R2018"])
def test_paper_space_starts_at_the_corner_of_the_printable_area(engine, docs, tmp_path, kind):
    d = docs.open(written(tmp_path, kind))
    sheet = d.get("/display", space="Detail")["sheet"]
    assert sheet == pytest.approx([-18, -5, 402, 292])
    line = [(a, b) for a, b in R.pdf_segments(plotted(engine, d, "Detail")) if abs(math.dist(a, b) / PT - 100) < 0.01]
    assert any(min(a, b)[0] / PT == pytest.approx(18, abs=0.01) and a[1] / PT == pytest.approx(5, abs=0.01) for a, b in line)


@pytest.mark.parametrize("kind", ["dxf", "R2018"])
def test_a_turned_window_shows_the_model_turned_and_at_its_place(docs, tmp_path, kind):
    d = docs.open(written(tmp_path, kind))
    vp = d.get("/layouts/Detail")["viewports"][0]
    assert len(vp["items"]) == 1
    g = vp["items"][0]["geom"]

    def paper(x, y):
        dx, dy, t = x - 1200, y - 520, math.radians(30)
        return [180 + (dx * math.cos(t) - dy * math.sin(t) - 40) / 2, 140 + (dx * math.sin(t) + dy * math.cos(t) - 30) / 2]

    assert g["p1"][:2] == pytest.approx(paper(1000, 500)) and g["p2"][:2] == pytest.approx(paper(1480, 500))


@pytest.mark.parametrize("kind", ["dxf", "R2018"])
def test_a_sheet_that_plots_a_window_takes_its_own_area_scale_and_origin(engine, docs, tmp_path, kind):
    d = docs.open(written(tmp_path, kind))
    data = plotted(engine, d, "Strip")
    x0, y0, x1, y1 = R.pdf_media_boxes(data)[0]
    assert ((x1 - x0) / PT, (y1 - y0) / PT) == pytest.approx((300, 200), abs=0.02)
    line = [(a, b) for a, b in R.pdf_segments(data) if abs(math.dist(a, b) / PT - 4 * INCH) < 0.01]
    assert len(line) == 1
    a = min(line[0])
    assert (a[0] / PT, a[1] / PT) == pytest.approx((13, 16), abs=0.01)


def test_a_missing_plot_style_table_is_named_and_a_known_one_is_applied(engine, docs, tmp_path):
    d = docs.open(written(tmp_path, "dxf"))
    ok(d, "plot", layout="Strip", path=str(tmp_path / "strip.pdf"))
    assert any("Office.ctb" in line for line in d.output())
    got = ok(d, "plot", layout="Detail", path=str(tmp_path / "detail.svg"), output="svg", transparency=False)
    assert got["pages"]
    text = (tmp_path / "detail.svg").read_text().lower()
    assert "#000000" in text and "#ff0000" not in text


def test_plot_on_the_command_line_offers_the_sheet_settings_and_refuses_an_unknown_style_table(docs, tmp_path):
    d = docs.open(written(tmp_path, "dxf"))
    d.post("/space", {"tab": "A-101"})
    out = tmp_path / "a.pdf"
    d.type("-PLOT", "A-101", "", "", "", "", "Napkin.ctb")
    assert any("Napkin.ctb" in line and "not known" in line for line in d.output())
    assert d.idle()
    d.type("-PLOT", "A-101", "", "", "", "", "", "", str(out))
    x0, y0, x1, y1 = R.pdf_media_boxes(out.read_bytes())[0]
    assert ((x1 - x0) / PT, (y1 - y0) / PT) == pytest.approx((914.4, 609.6), abs=0.02)


SETUP = ("paper_width", "paper_height", "paper_size", "left_margin", "bottom_margin", "right_margin", "top_margin", "plot_origin_x_offset", "plot_origin_y_offset", "plot_paper_units",
         "plot_rotation", "plot_type", "plot_layout_flags", "scale_numerator", "scale_denominator", "standard_scale_type", "current_style_sheet", "plot_window_x1", "plot_window_y1", "plot_window_x2", "plot_window_y2")


def facts_dxf(doc):
    out = {}
    for name in doc.layout_names_in_taborder():
        lay = doc.layouts.get(name)
        if lay.is_modelspace:
            continue
        rows = []
        for v in lay.query("VIEWPORT"):
            if v.dxf.id == 1:
                continue
            m = v.dxf.view_target_point
            t = math.radians(v.dxf.view_twist_angle)
            c = v.dxf.view_center_point
            at = (m.x + c[0] * math.cos(t) + c[1] * math.sin(t), m.y - c[0] * math.sin(t) + c[1] * math.cos(t))
            rows.append([v.dxf.center.x, v.dxf.center.y, v.dxf.width, v.dxf.height, at[0], at[1], v.dxf.view_height, v.dxf.view_twist_angle, bool(v.dxf.flags & 131072), bool(v.dxf.flags & 16384), v.dxf.layer, sorted(v.frozen_layers)])
        out[name] = ({k: lay.dxf.get(k, lay.dxf.get_default(k)) for k in SETUP}, rows)
    layers = {l.dxf.name: (l.dxf.plot, l.dxf.lineweight, l.dxf.flags & 7) for l in doc.layers if l.dxf.name in ("VP", "WALLS", "NOTES")}
    return out, layers


CODEC = {"paper_width": "paper_width", "paper_height": "paper_height", "left_margin": "margin_left", "bottom_margin": "margin_bottom", "right_margin": "margin_right", "top_margin": "margin_top",
         "plot_paper_units": "paper_units", "plot_rotation": "plot_rotation", "plot_type": "plot_type", "plot_layout_flags": "plot_flags", "scale_numerator": "real_world_units", "scale_denominator": "drawing_units",
         "standard_scale_type": "scale_type", "current_style_sheet": "style_sheet", "paper_size": "paper_size"}


def facts_dwg(path):
    """The records of the file itself, before anything is made of them."""
    from app.interchange import dwgdoc, dwgread

    recs = dwgdoc._records(dwgread.read(str(path)))
    out = {}
    for r in sorted((r for r in recs.values() if r["_name"] == "LAYOUT" and r["name"] != "Model"), key=lambda r: r["tab_order"]):
        row = {k: r[v] for k, v in CODEC.items()}
        row.update(plot_origin_x_offset=r["plot_origin"][0], plot_origin_y_offset=r["plot_origin"][1])
        row.update(zip(("plot_window_x1", "plot_window_y1", "plot_window_x2", "plot_window_y2"), (*r["window_min"], *r["window_max"])))
        out[r["name"]] = row
    return out


def near(a, b, at=""):
    if isinstance(a, dict):
        assert set(a) == set(b), at
        for k in a:
            near(a[k], b[k], "%s.%s" % (at, k))
    elif isinstance(a, (list, tuple)):
        assert len(a) == len(b), at
        for i, (x, y) in enumerate(zip(a, b)):
            near(x, y, "%s[%d]" % (at, i))
    elif isinstance(a, float):
        assert a == pytest.approx(b, abs=1e-6), at
    else:
        assert a == b, at


def test_three_saves_as_dxf_keep_the_sheets_for_other_programs(docs, tmp_path):
    path = written(tmp_path, "dxf")
    want = facts_dxf(ezdxf.readfile(path))
    for i in range(3):
        d = docs.open(path)
        path = tmp_path / ("save-%d.dxf" % i)
        ok(d, "export", path=str(path))
        d.close()
        near(want, facts_dxf(ezdxf.readfile(path)), "save %d" % i)


@pytest.mark.parametrize("version", ["R2000", "R2018"])
def test_three_saves_as_dwg_keep_the_sheets_for_other_programs(docs, tmp_path, version):
    path = written(tmp_path, version)
    want = facts_dwg(path)
    assert list(want) == ["Detail", "A-101", "Strip"]
    for i in range(3):
        d = docs.open(path)
        path = tmp_path / ("save-%d.dwg" % i)
        ok(d, "export", path=str(path), version=version)
        d.close()
        near(want, facts_dwg(path), "save %d" % i)
    d = docs.open(path)
    assert [len(windows(d, n)) for n in NAMES] == [1, 2, 0]


def test_a_sheet_made_here_lies_at_the_same_place_in_another_program(docs, tmp_path):
    d = docs()
    d.set_var("INSUNITS", 4)
    d.post("/layouts", {"action": "new", "name": "Own"})
    d.put("/layouts/Own/pagesetup", {"paper": "A3", "orientation": "landscape", "margins": [10, 5, 7, 12]})
    for i in range(3):
        path = tmp_path / ("own-%d.dxf" % i)
        ok(d, "export", path=str(path))
        lay = ezdxf.readfile(path).layouts.get("Own")
        x = lay.dxf
        assert (x.paper_width, x.paper_height, x.plot_rotation) == (297, 420, 1)
        left, bottom = x.top_margin, x.left_margin
        assert (left, bottom, x.bottom_margin, x.right_margin) == pytest.approx((10, 5, 7, 12))
        assert (left + x.plot_origin_x_offset, bottom + x.plot_origin_y_offset) == pytest.approx((0, 0))
        d = docs.open(path)
        assert setup_of(d, "Own")["margins"] == pytest.approx([10, 5, 7, 12])
        assert d.get("/display", space="Own")["sheet"] == pytest.approx([0, 0, 420, 297])


LONG = "North wing " * 30


@pytest.mark.parametrize("kind", ["dxf", "R2000", "R2018"])
def test_every_sheet_is_kept_whatever_the_file_calls_it(docs, tmp_path, kind):
    """Names that differ in case only, twice the same, with spaces at the end, too long or empty, and places that are missing or taken twice."""
    raw = ["layout1", "Layout1", "Layout1", "Stairs  ", LONG, "", "a/b"]
    doc = ezdxf.new("R2018")
    doc.header["$MEASUREMENT"] = 1
    lays = [doc.paperspace()] + [doc.layouts.new("tmp%d" % i) for i in range(1, len(raw))]
    for i, lay in enumerate(lays):
        lay.add_circle((10, 10), i + 1)
    for lay, name, place in zip(lays, raw, (2, 2, 0, 1, 7, 7, 3)):
        lay.dxf_layout.dxf.name = name
        lay.dxf_layout.dxf.taborder = place
    if kind == "dxf":
        table = doc.rootdict["ACAD_LAYOUT"]
        for i, lay in enumerate(lays[1:]):
            table.discard("tmp%d" % (i + 1))
            if raw[i + 1] and raw[i + 1] not in table:
                table[raw[i + 1]] = lay.dxf_layout
        table.discard("Layout1")
        table["layout1"] = lays[0].dxf_layout
        table["Layout1"] = lays[1].dxf_layout
    path = written(tmp_path, kind, doc)
    d = docs.open(path)

    def sheets(d):
        order = [r["name"] for r in d.get("/layouts")["layouts"]]
        found = {e["owner"].split(":", 1)[1]: round(e["radius"]) for e in d.entities("circle")}
        return [(n, found[n]) for n in order]

    got = sheets(d)
    assert sorted(r for _n, r in got) == list(range(1, 8))
    names = [n for n, _r in got]
    assert len({n.casefold() for n in names}) == 7 and all(n == n.strip() and 0 < len(n) <= 255 for n in names)
    by = {r: n for n, r in got}
    assert {by[r].casefold() for r in (1, 2, 3)} == {"layout1", "layout1 (2)", "layout1 (3)"} and by[4] == "Stairs"
    order = [r for _n, r in got]
    assert (order[0], set(order[1:3]), order[3]) == (4, {1, 2}, 7)
    for i in range(3):
        for ext in ("dwg", "dxf"):
            out = tmp_path / ("again-%d.%s" % (i, ext))
            ok(d, "export", path=str(out))
            again = docs.open(out)
            assert sheets(again) == got
            again.close()


@pytest.mark.parametrize("kind", ["dxf", "R2018"])
def test_a_renamed_sheet_is_named_in_the_notes(engine, tmp_path, kind):
    from app.interchange import files

    doc = ezdxf.new("R2018")
    two = doc.layouts.new("Second")
    two.add_line((0, 0), (1, 1))
    doc.layouts.get("Layout1").add_line((0, 0), (1, 1))
    if kind == "dxf":
        doc.rootdict["ACAD_LAYOUT"].discard("Second")
        doc.rootdict["ACAD_LAYOUT"]["LAYOUT1"] = two.dxf_layout
    two.dxf_layout.dxf.name = "LAYOUT1"
    d, report, _fmt = files.read_any(str(written(tmp_path, kind, doc)))
    assert sorted(n.casefold() for n in d.tables["layouts"].names()) == ["layout1", "layout1 (2)"]
    assert any("ayout1 (2)" in n or "AYOUT1 (2)" in n for n in report.notes + report.warnings)


def test_one_part_that_cannot_be_read_does_not_stop_a_dwg(tmp_path):
    from app.interchange import dwgdoc, dwgread

    doc = foreign()
    doc.blocks.new("Door").add_line((0, 0), (1, 0))
    doc.modelspace().add_blockref("Door", (5, 5))
    doc.styles.add("Notes", font="arial.ttf")
    info = dwgread.read(str(written(tmp_path, "R2018", doc)))
    for o in info["objects"].values():
        if o.name in ("LAYER", "STYLE", "BLOCK_HEADER") and o.fields.get("name") in ("WALLS", "Notes", "Door"):
            o.fields["name"] = o.fields["name"][:3] + "*bad?/"
        if o.name == "LAYOUT" and o.fields.get("name") == "Strip":
            o.fields["name"] = None
    made, stats = dwgdoc.build(info)
    out = tmp_path / "made.dxf"
    made.saveas(out)
    back = ezdxf.readfile(out)
    assert len(back.layouts) == 4
    assert len(back.modelspace().query("LINE")) == 2
    assert stats["notes"]


def test_a_ctb_file_beside_the_drawing_gives_the_colours_and_lineweights(docs, tmp_path):
    from ezdxf.addons import acadctb

    ctb = acadctb.new_ctb()
    ctb[1].color = (0, 0, 255)
    ctb[1].set_lineweight(0.5)
    text = io.StringIO()
    ctb.write_content(text)
    body = zlib.compress(text.getvalue().encode() + b"\0")
    (tmp_path / "OFFICE.CTB").write_bytes(b"PIAFILEVERSION_2.0,CTBVER1,compress\r\npmzlibcodec" + struct.pack("<LLL", zlib.adler32(body), len(text.getvalue()), len(body)) + body)
    doc = foreign()
    doc.layouts.get("Strip").add_line((2, 3), (6, 3), {"color": 1})
    d = docs.open(written(tmp_path, "dxf", doc))
    got = ok(d, "plot", layout="Strip", path=str(tmp_path / "strip.svg"), output="svg")
    text = (tmp_path / "strip.svg").read_text().lower()
    assert "#0000ff" in text and "#ff0000" not in text and 'stroke-width="0.5"' in text
    assert not any("was not found" in line for line in d.output()) and got["pages"]


def test_layer_changes_in_one_window_survive_saves_and_reach_other_programs(tmp_path):
    from app.doc import viewports
    from app.interchange import files

    doc = foreign()
    vp = doc.layouts.get("A-101").query("VIEWPORT")[1]
    over = doc.layers.get("WALLS").get_vp_overrides()
    over.set_color(vp.dxf.handle, 5)
    over.set_lineweight(vp.dxf.handle, 30)
    over.commit()
    path = written(tmp_path, "R2018", doc)
    for i, ext in enumerate(("dwg", "dxf", "dwg")):
        d, _report, _fmt = files.read_any(str(path))
        assert [v.overrides for v in viewports.of_layout(d, "A-101")] == [{"walls": {"name": "WALLS", "color": 5, "lineweight": 30}}]
        path = tmp_path / ("over-%d.%s" % (i, ext))
        files.write_any(d, str(path))
        if ext == "dxf":
            back = ezdxf.readfile(path)
            got = back.layers.get("WALLS").get_vp_overrides()
            assert got.get_color(back.layouts.get("A-101").query("VIEWPORT")[1].dxf.handle) == 5


@pytest.mark.parametrize("ext", ["dxf", "dwg"])
def test_a_sheet_renamed_in_capitals_only_keeps_its_objects_in_every_save(docs, tmp_path, ext):
    d = docs()
    d.post("/layouts", {"action": "rename", "name": "Layout1", "to": "layout1"})
    d.post("/space", {"tab": "layout1"})
    ok(d, "circle", center=[50, 50], radius=7)
    for i in range(3):
        path = tmp_path / ("caps-%d.%s" % (i, ext))
        ok(d, "export", path=str(path))
        d = docs.open(path)
        assert "layout1" in [r["name"] for r in d.get("/layouts")["layouts"]]
        assert [(e["radius"], e["owner"]) for e in d.entities("circle")] == [(7, "layout:layout1")]


def test_a_page_setup_given_back_unchanged_keeps_the_paper_of_the_file(docs, tmp_path):
    d = docs.open(written(tmp_path, "dxf"))
    before = setup_of(d, "Detail")
    d.put("/layouts/Detail/pagesetup", {"width": 297, "height": 420, "landscape": True, "plot_area": "layout"})
    after = setup_of(d, "Detail")
    assert (after["paper"], after["rotation"], after["sheet"]) == (before["paper"], before["rotation"], before["sheet"]) and "ISO_A3" in after["paper"]
    d.put("/layouts/Detail/pagesetup", {"orientation": "portrait"})
    out = tmp_path / "turned.dxf"
    ok(d, "export", path=str(out))
    x = ezdxf.readfile(out).layouts.get("Detail").dxf
    assert (x.paper_width, x.paper_height, x.plot_rotation) == (297, 420, 0)
