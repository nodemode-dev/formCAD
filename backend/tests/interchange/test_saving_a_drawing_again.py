import ezdxf
import pytest
from ezdxf.entities.dxfentity import DXFTagStorage
from ezdxf.lldxf.extendedtags import ExtendedTags

from app.interchange import draworder, dwg, dwgdoc
from tests.interchange.common import draw_sample, metric, ok

FORMATS = ["R2000", "R2004", "R2007", "R2010", "R2013", "R2018", "dxf"]
KEEPS_ORDER = FORMATS[1:]


def write(doc, folder, version):
    path = folder / ("drawing." + ("dxf" if version == "dxf" else "dwg"))
    ok(doc, "export", path=str(path), version="" if version == "dxf" else version)
    return path


def reopen(docs, path):
    """The engine answers with the drawing that is already open, so that one is closed first."""
    docs.open(path).post("/close", {"force": True})
    return docs.open(path)


def order(doc):
    """Bottom to top in every space: the radius of a circle, the kind of anything else."""
    out = {}
    for e in doc.entities():
        out.setdefault(e["owner"], []).append(int(e["radius"]) if e["kind"] == "circle" else e["kind"])
    return out


def handle(doc, radius, owner="model"):
    return next(e["handle"] for e in doc.entities("circle") if e["radius"] == radius and e["owner"] == owner)


def same(a, b, at=""):
    if isinstance(a, dict) and isinstance(b, dict):
        assert set(a) == set(b), (at, set(a) ^ set(b))
        for k in a:
            same(a[k], b[k], "%s.%s" % (at, k))
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), at
        for i, (x, y) in enumerate(zip(a, b)):
            same(x, y, "%s[%d]" % (at, i))
    elif isinstance(a, float) or isinstance(b, float):
        assert a == pytest.approx(b, rel=1e-9, abs=1e-9), at
    else:
        assert a == b, at


@pytest.mark.parametrize("version", FORMATS)
def test_a_rectangle_with_a_hatch_can_be_saved_again_and_again(docs, tmp_path, version):
    src = metric(docs())
    src.command("rectangle", p1=[0, 0], p2=[10, 5])
    ok(src, "hatch", points=[[5, 2]], pattern="ANSI31")
    path = write(src, tmp_path, version)
    want = reopen(docs, path).entities()
    assert [e["kind"] for e in want] == (["lwpolyline", "hatch"] if version == "R2000" else ["hatch", "lwpolyline"])
    for _ in range(3):
        back = reopen(docs, path)
        back.post("/save", {})
        back.post("/save", {})
        same(want, reopen(docs, path).entities())


@pytest.mark.parametrize("version", KEEPS_ORDER)
def test_the_draw_order_is_kept_in_model_space_layouts_and_blocks_over_several_saves(docs, tmp_path, version):
    d = metric(docs())
    for r in range(1, 6):
        ok(d, "circle", center=[0, 0], radius=r)
    ok(d, "block", name="B", handles=[ok(d, "circle", center=[50, 0], radius=r)["handle"] for r in range(11, 15)], base=[0, 0], mode="delete")
    ok(d, "insert", name="B", point=[30, 30])
    d.post("/layouts", {"action": "new", "name": "Sheet"})
    d.post("/layouts", {"action": "set", "name": "Sheet"})
    for r in range(21, 25):
        ok(d, "circle", center=[50, 50], radius=r)
    ok(d, "draworder", handles=[handle(d, 23, "layout:Sheet")], option="back")
    d.post("/layouts", {"action": "set", "name": "Model"})
    ok(d, "draworder", handles=[handle(d, 5), handle(d, 3)], option="back")
    ok(d, "bedit", name="B")
    inside = "block:" + next(o for o in order(d) if o.startswith("block:") and o != "block:B")[6:]
    ok(d, "draworder", handles=[handle(d, 14, inside)], option="back")
    ok(d, "bclose", save=True)
    want = order(d)
    assert want["model"] == [3, 5, 1, 2, 4, "insert"] and want["block:B"] == [14, 11, 12, 13]
    assert [x for x in want["layout:Sheet"] if x != "viewport"] == [23, 21, 22, 24]

    path = write(d, tmp_path, version)
    for _ in range(3):
        d = reopen(docs, path)
        assert order(d) == want
        d.post("/save", {})

    d = reopen(docs, path)
    ok(d, "draworder", handles=[handle(d, 1)], option="front")
    ok(d, "draworder", handles=[handle(d, 2)], option="under", reference=[handle(d, 5)])
    d.post("/save", {})
    d = reopen(docs, path)
    assert order(d)["model"] == [3, 2, 5, 4, "insert", 1]
    ok(d, "erase", handles=[handle(d, 5)])
    ok(d, "circle", center=[0, 0], radius=6)
    ok(d, "draworder", handles=[handle(d, 6)], option="back")
    d.post("/layouts", {"action": "set", "name": "Sheet"})
    ok(d, "draworder", handles=[handle(d, 21, "layout:Sheet")], option="front")
    d.post("/layouts", {"action": "set", "name": "Model"})
    d.post("/save", {})
    for _ in range(2):
        d = reopen(docs, path)
        now = order(d)
        assert now["model"] == [6, 3, 2, 4, "insert", 1] and now["block:B"] == [14, 11, 12, 13]
        assert [x for x in now["layout:Sheet"] if x != "viewport"] == [23, 22, 24, 21]
        d.post("/save", {})

    ok(d, "draworder", handles=[handle(d, r) for r in (4, 6)], option="front")
    ok(d, "draworder", handles=[handle(d, 1), handle(d, 2), handle(d, 3), handle(d, 4)], option="back")
    want = order(d)["model"]
    d.post("/save", {})
    assert order(reopen(docs, path))["model"] == want


@pytest.mark.parametrize("version", FORMATS)
def test_a_drawing_with_many_kinds_of_objects_is_the_same_after_every_save(docs, tmp_path, version):
    d = draw_sample(docs())
    ok(d, "mtext", text="Two\nlines", point=[0, -40], height=2.5, width=30)
    ok(d, "point", point=[7, 7])
    ok(d, "spline", points=[[0, 200], [20, 220], [40, 190], [60, 210]])
    ok(d, "ray", base=[0, 300], through=[1, 301])
    ok(d, "xline", base=[0, 310], through=[1, 310])
    ok(d, "mline", points=[[0, 320], [50, 320], [50, 350]])
    ok(d, "3dpoly", points=[[0, 0, 0], [10, 0, 5], [10, 10, 9]])
    ok(d, "donut", center=[150, 150], inside=5, outside=9)
    ok(d, "solid", points=[[0, 400], [10, 400], [0, 410], [10, 410]])
    ok(d, "wipeout", points=[[100, 200], [120, 200], [120, 220]])
    ok(d, "leader", points=[[0, 500], [10, 510], [20, 510]], text="Here")
    ok(d, "mleader", points=[[100, 500], [120, 520]], text="There")
    ok(d, "table", point=[200, 500], rows=3, cols=2)
    ok(d, "dimaligned", p13=[0, 0], p14=[30, 40], location=[-5, 25])
    ring = ok(d, "circle", center=[300, 0], radius=20)["handle"]
    ok(d, "dimradius", handle=ring, location=[330, 10])
    ok(d, "dimangular", vertex=[0, 0], p1=[10, 0], p2=[0, 10], location=[5, 5])
    ok(d, "gdtframe", point=[0, 600], char="position", tolerance="0.1", datums=["A"])
    ok(d, "group", name="PAIR", handles=[ring, ok(d, "circle", center=[300, 0], radius=5)["handle"]])
    ok(d, "draworder", handles=[ring], option="back")
    kinds = {e["kind"] for e in d.entities() if e["owner"] == "model"}
    assert len(kinds) >= 20, kinds

    before = [e["kind"] for e in d.entities()]
    path = write(d, tmp_path, version)
    first = reopen(docs, path)
    want = first.entities()
    assert {e["kind"] for e in want if e["owner"] == "model"} == kinds
    if version != "R2000":
        assert [e["kind"] for e in want] == before
        assert next(e for e in want if e["owner"] == "model")["radius"] == 20
    first.post("/save", {})
    for _ in range(2):
        back = reopen(docs, path)
        same(want, back.entities())
        back.post("/save", {})
    same(want, reopen(docs, path).entities())


def test_a_file_of_another_program_keeps_its_order_when_an_object_needs_a_new_handle(docs, tmp_path):
    src = ezdxf.new("R2010")
    m = src.modelspace()
    own = [int(m.add_circle((0, 0), r).dxf.handle, 16) for r in range(1, 6)]
    taken = src.layers.get("0").dxf.handle
    under = [own[3], own[1], own[0], own[4], own[2]]
    m.set_redraw_order([("%X" % h, "%X" % s) for h, s in zip(under, own) if h != s])
    text = tmp_path / "other.dxf"
    src.saveas(text)
    swap = {taken: "%X" % own[1], "%X" % own[1]: taken}
    lines = text.read_text().split("\n")
    for i in range(0, len(lines) - 1, 2):
        code = int(lines[i])
        if code in (5, 105) or 320 <= code < 370 or 390 <= code < 400 or 480 <= code < 482:
            lines[i + 1] = swap.get(lines[i + 1], lines[i + 1])
    text.write_text("\n".join(lines))
    want = [e.dxf.radius for e in draworder.ordered(ezdxf.readfile(text).modelspace())]
    assert want == [2, 4, 1, 5, 3]
    path = tmp_path / "other.dwg"
    dwg.dxf_to_dwg(str(text), str(path), "R2010")
    dwgdoc.to_dxf(str(path), str(tmp_path / "back.dxf"))
    assert [e.dxf.radius for e in draworder.ordered(ezdxf.readfile(tmp_path / "back.dxf").modelspace())] == want
    for _ in range(3):
        d = reopen(docs, path)
        assert [e["radius"] for e in d.entities("circle")] == want
        d.post("/save", {})


def test_a_sort_table_held_as_plain_tags_is_read_and_replaced():
    doc = ezdxf.new("R2010")
    m = doc.modelspace()
    a, b, c = (m.add_circle((0, 0), r).dxf.handle for r in (1, 2, 3))
    m.set_redraw_order([(a, c), (c, a)])
    xdict = m.get_extension_dict().dictionary
    old = xdict[draworder.NAME]
    text = "0\nSORTENTSTABLE\n5\nFFF\n330\n%s\n100\nAcDbSortentsTable\n330\n%s\n331\n%s\n5\n%s\n331\n%s\n5\n%s\n" % (xdict.dxf.handle, m.layout_key, a, c, c, a)
    raw = DXFTagStorage.load(ExtendedTags.from_text(text), doc)
    doc.entitydb.add(raw)
    doc.objects.add_object(raw)
    xdict[draworder.NAME] = raw
    doc.objects.delete_entity(old)
    assert [e.dxf.radius for e in draworder.ordered(m)] == [3, 2, 1]
    assert draworder.stamp(doc, True) == 0
    assert dict(m.get_redraw_order()) == {} and [e.dxf.radius for e in draworder.ordered(m)] == [1, 2, 3]
    assert sum(o.dxftype() == "SORTENTSTABLE" for o in doc.objects) == 1
