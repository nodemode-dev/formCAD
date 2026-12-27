import pytest

from tests.building.test_takeoff_bid import Sheets, lists, plan  # noqa: F401


def test_a_wall_by_length_that_is_priced_by_area_keeps_its_studs_in_the_workbook(doc, plan, tmp_path):  # noqa: F811
    plan(kind="length", pts=((60, 60), (120, 60)), name="Wall", gives="area", depth=2500, unit_cost=10, formulas=[{"name": "Track", "expr": "q*2", "unit": "m", "unit_cost": 3}])
    path = tmp_path / "wall.xlsx"
    doc.post("/review/takeoff/book/export", {"path": str(path)})
    Sheets(path).right()


def test_a_markup_sent_without_its_base_keeps_the_one_it_has(doc, plan):  # noqa: F811
    plan(name="Slab", unit_cost=100)
    doc.put("/review/takeoff/bid/lines", {"lines": [{"id": "overhead", "percent": 10}, {"id": "profit", "percent": 5}]})
    line = next(x for x in doc.get("/review/takeoff/bid")["lines"] if x["id"] == "profit")
    assert line["on"] == "subtotal" and line["value"] == pytest.approx(550)


def test_objects_on_hidden_layers_are_said(engine, tmp_path):
    d = engine.new_doc()
    d.command("line", points=[[0, 0], [100, 0]])
    d.type("-LAYER", "M", "Hidden", "")
    d.command("line", points=[[0, 0], [0, 100]])
    d.type("-LAYER", "S", "0", "OFF", "Hidden", "")
    path = tmp_path / "a.dxf"
    d.post("/save", {"path": str(path)})
    notes = " ".join(engine.post("/api/review/takeoff/file", {"path": str(path)})["notes"])
    assert "1 objects lie on layers that are switched off" in notes
