"""Places where the work of several parts of the app meets: an agent edits walls, faces of other programs are moved, a drawing in the Block Editor is exported, and a command says which value is missing."""
import ezdxf
import pytest

from tests.building.test_openings_and_floors_follow import area
from tests.core.agent import call, tab_token


def test_an_agent_makes_a_floor_that_follows_and_splits_turns_and_lengthens_walls(engine):
    doc = engine.new_doc(template="bim")
    pts = [[0, 0], [6000, 0], [6000, 4000], [0, 4000]]
    ids = [doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": pts[i], "end": pts[(i + 1) % 4], "thickness": 200, "height": 3000})["result"]["id"] for i in range(4)]
    with tab_token() as token:
        def add(what, **values):
            got, bad = call(engine, token, "building_add", {"what": what, "values": values, "document": doc.id})
            assert not bad, got
            return got

        def rows(kind):
            return {e["id"]: e for e in doc.get("/building")["elements"] if e["kind"] == kind}

        add("from_walls", kind="slab", storey="L0")
        (floor,) = rows("slab")
        assert area(doc, floor) == pytest.approx(6.2 * 4.2, abs=0.01)
        add("wall_length", wall=ids[0], length=7000, end="end")
        assert area(doc, floor) > 6.2 * 4.2 + 2.0
        add("wall_split", storey="L0", at=[3000, 0])
        assert len(rows("wall")) == 5
        add("wall_turn", elements=[ids[2]])
        got, bad = call(engine, token, "building_add", {"what": "wall_length", "values": {"wall": "none", "length": 10}, "document": doc.id})
        assert bad


def test_bars_grow_with_a_storey_and_an_agent_numbers_and_cuts_the_steel(engine):
    from app.building import model as M
    from app.doc.service import service

    doc = engine.new_doc(template="bim")
    h = lambda: M.header(service.get(doc.id).drawing)["elements"]
    height = next(s for s in doc.get("/building")["storeys"] if s["id"] == "L0")["height"]
    concrete = doc.post("/building/elements", {"kind": "column", "storey": "L0", "at": [0, 0], "height": height, "profile": {"shape": "rect", "w": 400, "d": 400}, "material": "Concrete"})["result"]["id"]
    for x in (5000, 9000):
        doc.post("/building/elements", {"kind": "column", "storey": "L0", "at": [x, 0], "height": height, "profile": "HEB200"})
    with tab_token() as token:
        def steel(what, **values):
            got, bad = call(engine, token, "steel_edit", {"what": what, "values": values, "document": doc.id})
            assert not bad, got
            return got

        steel("rebar_place", host=concrete)
        top = lambda: max(p[2] for e in h().values() if e["kind"] == "rebar" and e["host"] == concrete for bar in e["bars"] for p in bar)
        first = top()
        doc.patch("/building/storeys/L0", {"height": height + 600})
        assert h()[concrete]["height"] == pytest.approx(height + 600)
        assert top() == pytest.approx(first + 600, abs=1.0)
        steel("number")
        (part,) = [p for p in steel("marks")["parts"] if "HEB200" in p["size"].replace(" ", "")]
        assert part["count"] == 2
        assert steel("cut_list", stock=[12000])


def test_a_face_of_another_program_moves_and_turns(engine, tmp_path):
    src = ezdxf.new("R2018")
    src.modelspace().add_3dface([(0, 0, 0), (10, 0, 0), (10, 10, 5), (0, 10, 5)])
    src.saveas(tmp_path / "face.dxf")
    doc = engine.open_doc(tmp_path / "face.dxf")
    (h,) = doc.handles()
    doc.command("move", handles=[h], delta=[100, 50])
    assert not doc.error(), doc.error()
    doc.command("rotate", handles=[h], base=[100, 50], angle=90)
    assert not doc.error(), doc.error()
    out = tmp_path / "out.dxf"
    doc.post("/interchange/export", {"path": str(out)})
    f = next(iter(ezdxf.readfile(out).modelspace().query("3DFACE")))
    assert tuple(f.dxf.vtx0) == pytest.approx((100, 50, 0)) and tuple(f.dxf.vtx2) == pytest.approx((90, 60, 5))


def test_a_drawing_that_is_open_in_the_block_editor_is_exported(engine, tmp_path):
    doc = engine.new_doc()
    doc.command("line", points=[[0, 0], [10, 0]])
    doc.command("bedit", name="<Current Drawing>")
    assert not doc.error(), doc.error()
    for ext in ("dxf", "dwg"):
        out = tmp_path / ("open." + ext)
        doc.post("/interchange/export", {"path": str(out)})
        assert out.stat().st_size > 1000


def test_a_command_without_a_needed_value_names_it(engine):
    doc = engine.new_doc()
    doc.command("dimradius", at=[0, 0])
    assert "needs the value" in doc.error() and "Internal" not in doc.error()
