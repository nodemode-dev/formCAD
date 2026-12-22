import re

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel

TOOLS = "number;name;kind;diameter;flutes\n1;End 8;flat;8;3\n7;Drill 6;drill;6;2\n"


def test_holes_and_a_pocket_of_an_imported_solid_are_found_and_drilled_with_a_cycle(docs, engine, tmp_path, kernel):
    made = kit.metric(docs())
    kit.box(made, 120, 80, 30)
    kit.sketch(made, "XY", ("POINT", "10,10"), ("POINT", "110,10"), offset=30)
    sketch = kit.tree(made)["features"][-1]["id"]
    kit.add(made, "hole", {"kind": "simple", "diameter": 6, "end": "through"}, {"sketch": {"kind": "sketch", "id": sketch}})
    kit.cut(made, kit.rectangle(made, 30, 30, 70, 60, offset=30), 10, flip=True)
    made.command("export", path=str(tmp_path / "part.step"))

    part = kit.metric(docs())
    part.command("import", path=str(tmp_path / "part.step"))
    engine.post("/api/cam/tools/file", {"text": TOOLS})
    for tool in engine.get("/api/cam/tools")["tools"]:
        engine.put("/api/cam/tools/%s" % tool["id"], {"cutting": {"steel": {"vc": 100, "fz": 0.05}}})
    setup = part.post("/cam/setups", {"label": "Top"})["id"]
    found = part.get("/cam/features", setup=setup)["features"]
    holes = [f for f in found if f["kind"] == "hole"]
    pockets = [f for f in found if f["kind"] == "pocket"]
    assert [(h["diameter"], len(h["points"])) for h in holes] == [(pytest.approx(6.0), 2)]
    assert [p["top"] - p["bottom"] for p in pockets] == [pytest.approx(10.0)]

    part.post("/cam/features", {"setup": setup})
    part.post("/cam/generate", {"setup": setup, "wait": True})
    text = part.post("/cam/preview", {"post": "sinumerik", "options": {}})["text"]
    cycles = re.findall(r"MCALL CYCLE8\d\(.*?\)(.*?)MCALL\s*$", text, re.S | re.M)
    assert len(cycles) == 1
    assert sorted(float(x) for x in re.findall(r"X(-?[\d.]+)", cycles[0])) == pytest.approx([10.0, 110.0], abs=1.5)
