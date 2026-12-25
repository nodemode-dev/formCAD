import math

import pytest

from tests.automation.mcp_client import outside_agents, tool
from tests.manufacture.helpers import Mill
from tests.solids import kit
from tests.support.engine import Doc

pytestmark = pytest.mark.kernel

NEAR = dict(rel=1e-7)
ROUND = 1 - math.pi / 4


@pytest.fixture()
def agent(engine):
    outside_agents(engine, "allowed")
    made = []

    class Agent:
        id = ""

        def __call__(self, name, **args):
            if self.id and name not in ("formcad_new_document", "formcad_list_documents"):
                args.setdefault("document", self.id)
            reply = tool(engine, name, args)["result"]
            return dict(reply["structuredContent"], refused=bool(reply.get("isError")))

        def new(self, **args):
            out = self("formcad_new_document", **args)
            if not out["refused"]:
                self.id = out["id"]
                made.append(out["id"])
            return out

        def do(self, command, **args):
            return self("formcad_execute", command=command, args=args)

        def sketch(self, name, plane, command, **args):
            for out in (self.do("partsketch", plane=plane, name=name), self.do(command, **args), self.do("partsketchdone")):
                assert out["ok"], out
            return name

        def volume(self):
            return sum(b["mass"]["volume"] for b in self("formcad_bodies", mass=True)["bodies"])

        def edge(self, *near):
            return self("formcad_topology", what="edges", near=list(near))["edges"][0]["pid"]

    yield Agent()
    for doc in made:
        engine.raw("POST", "/api/docs/%s/close" % doc, json={"force": True})
    outside_agents(engine, "ask")


@pytest.fixture()
def block(agent):
    agent.new(template="part")
    agent.sketch("Base", "XY", "rectang", p1=[0, 0], p2=[50, 40])
    made = agent.do("featextrude", sketch="Base", depth=20)
    assert made["ok"] and made["body"]["size"] == [50, 40, 20] and made["body"]["units"] == "millimetres"
    return agent


def test_a_new_document_says_its_unit_and_takes_the_one_asked_for(agent, doc):
    usual = agent.new()
    assert usual["units"] == "inches" and usual["mm_per_unit"] == 25.4 and "setting" in usual["units_note"]
    for unit, mm, word in (("mm", 1.0, "millimetres"), ("in", 25.4, "inches"), ("m", 1000.0, "metres")):
        made = agent.new(units=unit)
        assert (made["units"], made["mm_per_unit"]) == (word, mm)
        assert agent("formcad_inspect")["units"] == word
    assert agent.new(template="part", units="in")["mm_per_unit"] == 25.4
    listed = {d["id"]: d["units"] for d in agent("formcad_list_documents")["documents"]}
    assert listed[usual["id"]] == "inches"


def test_a_new_document_starts_in_the_unit_the_person_set(agent, doc):
    before = doc.var("MEASUREINIT")
    doc.set_var("MEASUREINIT", 1)
    try:
        assert agent.new()["units"] == "millimetres"
    finally:
        doc.set_var("MEASUREINIT", before)


def test_a_feature_that_fails_is_not_called_ok_and_the_answer_says_what_to_do(block):
    bad = block.do("featadd", type="fillet", edges=[block.edge(25, 0, 20)], radius=300)
    assert bad["refused"] and not bad["ok"]
    assert bad["error"].startswith("Fillet1 could not be built") and "FEATEDIT" in bad["error"]
    assert bad["failed_features"][0]["label"] == "Fillet1"
    assert not block.do("featrebuild", force=True)["ok"]
    mended = block.do("featedit", id="Fillet1", radius=4)
    assert mended["ok"] and "failed_features" not in mended
    assert block.volume() == pytest.approx(40000 - ROUND * 16 * 50, **NEAR)


def test_an_edit_that_breaks_a_later_feature_names_the_broken_one(block):
    block.do("featadd", type="fillet", edges=[block.edge(25, 0, 20)], radius=12)
    out = block.do("featedit", id="Extruded boss1", depth1=8)
    assert not out["ok"] and "Fillet1" in out["error"]
    assert out["result"]["state"]["status"] == "ok"


@pytest.mark.parametrize("command, args, words", [
    ("featedit", {"id": "Nothing", "params": {"depth1": 1}}, ("Nothing", "Extruded boss1")),
    ("featedit", {"id": "Extruded boss1", "params": {"dept": 1}}, ("dept", "depth1")),
    ("featedit", {"id": "Extruded boss1", "param": "depth1", "value": 30}, ("param", "params")),
    ("featadd", {"type": "fillet", "raduis": 3, "edges": [1]}, ("raduis", "radius")),
    ("featadd", {"type": "fillet", "radius": 3, "edges": [99999]}, ("99999", "formcad_topology")),
    ("featadd", {"type": "filet"}, ("filet", "fillet")),
    ("featcut", {"sketch": "Base", "deep": 3}, ("deep", "depth1")),
    ("circle", {"center": [0, 0], "radius": 5, "colour": "red"}, ("colour", "Nothing was changed")),
    ("rectang", {"corner": [0, 0]}, ("p1",)),
])
def test_a_wrong_name_is_refused_with_the_right_ones_and_changes_nothing(block, command, args, words):
    before = block("formcad_inspect")["entities"], [f["id"] for f in block("formcad_feature_tree")["features"]]
    out = block.do(command, **args)
    assert out["refused"] and not out["ok"]
    for word in words:
        assert word in out["error"]
    assert (block("formcad_inspect")["entities"], [f["id"] for f in block("formcad_feature_tree")["features"]]) == before


def test_a_fillet_follows_its_edge_into_the_pieces_an_earlier_slot_made_of_it(block):
    block.do("featadd", type="fillet", edges=[block.edge(25, 0, 20)], radius=3)
    assert block.volume() == pytest.approx(40000 - ROUND * 9 * 50, **NEAR)
    block.do("featrollback", to="Extruded boss1")
    block.do("refgeo", kind="plane", method="offset", params={"plane": "XY", "distance": 20})
    block.sketch("Slot", "Plane1", "rectang", p1=[20, -5], p2=[30, 45])
    assert block.do("featcut", sketch="Slot", depth=5, flip=True)["ok"]
    assert block.do("featrollback")["ok"]
    want = 40000 - 10 * 40 * 5 - ROUND * 9 * 40
    assert block.volume() == pytest.approx(want, **NEAR)
    block.do("featforcerebuild")
    assert block.volume() == pytest.approx(want, **NEAR)
    block.do("featsuppress", id="Extruded cut1")
    assert block.volume() == pytest.approx(40000 - ROUND * 9 * 50, **NEAR)
    block.do("featunsuppress", id="Extruded cut1")
    assert block.volume() == pytest.approx(want, **NEAR)


def test_edges_a_fillet_left_sharp_are_counted_in_the_answer(block):
    for mids in ([[25, 0, 20]], [[0, 20, 20], [50, 20, 20]]):
        block.do("featadd", type="fillet", edges=[block.edge(*m) for m in mids], radius=5 if len(mids) > 1 else 3)
    out = block.do("featadd", type="fillet", edges=[block.edge(0, 20, 0), block.edge(0, 0, 10)], radius=5)
    assert out["result"]["state"]["status"] == "warning"
    assert any("1 of the 2 edges" in w for w in out["warnings"])
    assert out["result"]["state"]["failed"]["edges"]


def test_a_boss_with_a_hole_is_not_called_a_counterbore_on_the_drawing(block, engine):
    block.do("refgeo", kind="plane", method="offset", params={"plane": "XY", "distance": 20})
    block.sketch("Boss", "Plane1", "circle", center=[15, 20], radius=12)
    block.do("featextrude", sketch="Boss", depth=20)
    block.sketch("Bore", "XY", "circle", center=[15, 20], radius=5)
    block.do("featcut", sketch="Bore", end1="through")
    block.sketch("Spot", "Plane1", "point", point=[40, 20])
    assert block.do("hole", sketch="Spot", kind="counterbore", diameter=6, cbore_diameter=11, cbore_depth=7, end="through")["ok"]
    d = Doc(engine, {"id": block.id})
    view = d.post("/drawviews", {"type": "base", "layout": "Layout1", "direction": "top", "scale": "1:1", "position": [120, 150]})
    d.post("/space", {"tab": "Layout1"})
    d.command("holetable", view=view["name"], point=[250, 250])
    sizes = sorted(row[-1]["text"] for row in d.only("table")["cells"][2:])
    assert sizes == ["⌀10.00 THRU", "⌀6.00 THRU, CBORE ⌀11.00 x 7.00 DEEP"]


def test_a_collision_in_the_simulation_names_its_operation_and_move(docs):
    doc = docs()
    kit.metric(doc)
    kit.box(doc, 60, 50, 20)
    mill = Mill(doc)
    mill.tool(1, "flat", 6, stickout=8, flute_length=8, holder={"profile": [[20, 0], [20, 40]]})
    op = mill.op("pocket", 1, {"kind": "rect", "min": [20, 15], "max": [40, 35]}, {"stepdown": 5}, heights={"bottom": 5, "top": 20})
    doc.engine.call("PUT", doc.url("/cam/ops/%s" % op), json={"label": "Deep pocket"})
    done = doc.post("/cam/simulate", {"wait": True, "cell": 0.5})
    hits = done["result"]["collisions"]
    assert hits and {h["kind"] for h in hits} >= {"holder_stock"}
    assert all(h["op"] == op and h["name"] == "Deep pocket" and h["move"] >= 1 for h in hits)
