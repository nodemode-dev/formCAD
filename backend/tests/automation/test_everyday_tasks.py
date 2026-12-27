"""Sixteen everyday jobs done the way an agent does them, through the first tool list only, and read back by other means."""

import base64
import math
import re
import struct

import pytest

from tests.automation.mcp_client import outside_agents, tool, tools


class Agent:
    def __init__(self, engine):
        self.engine, self.id, self.made = engine, "", []
        self.first = {t["name"] for t in tools(engine)}

    def __call__(self, called, **args):
        assert called in self.first, "%s is not in the first list" % called
        if self.id and called not in ("formcad_new_document", "formcad_open_document", "formcad_status"):
            args.setdefault("document", self.id)
        reply = tool(self.engine, called, args)
        assert "result" in reply, reply
        self.pictures = [c for c in reply["result"]["content"] if c["type"] == "image"]
        out = reply["result"]["structuredContent"]
        assert not reply["result"].get("isError"), out
        return out

    def start(self, **args):
        out = self("formcad_new_document", **args)
        self.id = out["id"]
        self.made.append(self.id)
        return out

    def open(self, path):
        out = self("formcad_open_document", path=str(path))
        self.id = out["id"]
        self.made.append(self.id)
        return out

    def do(self, command, args=None):
        return self("formcad_execute", command=command, args=args or {})

    def steps(self, *steps):
        return self("formcad_steps", steps=[{"command": c, "args": a} for c, a in steps])["steps"]

    def finds(self, words, wanted):
        found = [f["command"] for f in self("formcad_search", query=words)["found"]]
        assert wanted in found, (words, found)

    def volume(self):
        return sum(b["mass"]["volume"] for b in self("formcad_bodies", mass=True)["bodies"])


@pytest.fixture()
def agent(engine, tmp_path):
    from app.automation import agents

    outside_agents(engine, "allowed")
    agents.set_folder(str(tmp_path), True)
    agents.set_files_all(True)
    a = Agent(engine)
    a.folder = tmp_path
    yield a
    for did in a.made:
        engine.raw("POST", "/api/docs/%s/close" % did, json={"force": True})
    agents.set_files_all(False)
    agents.set_folder(str(tmp_path), False)
    outside_agents(engine, "ask")


def drawn(path):
    import ezdxf

    return ezdxf.readfile(str(path))


def test_01_a_plate_with_holes_on_layers_as_dxf(agent):
    agent.start(units="mm", name="Plate")
    agent.finds("new layer", "layer.new")
    agent.steps(("layer.new", {"name": "HOLES", "color": 1}), ("rectang", {"p1": [0, 0], "p2": [200, 100]}), ("layer.current", {"name": "HOLES"}),
                *[("circle", {"center": [x, y], "radius": 6}) for x in (30, 170) for y in (30, 70)])
    agent("formcad_export", path=str(agent.folder / "plate.dxf"))
    msp = drawn(agent.folder / "plate.dxf").modelspace()
    assert sorted((round(c.dxf.center.x), round(c.dxf.center.y), c.dxf.radius) for c in msp.query('CIRCLE[layer=="HOLES"]')) == [(30, 30, 6), (30, 70, 6), (170, 30, 6), (170, 70, 6)]


def test_02_dimensions_and_a_note(agent):
    agent.start(units="mm")
    agent.finds("dimension between two points", "dimlinear")
    agent.steps(("line", {"points": [[0, 0], [120, 0]]}), ("dimlinear", {"from": [0, 0], "to": [120, 0], "location": [60, -15]}), ("text", {"point": [0, 20], "height": 5, "text": "Deburr all edges"}))
    agent("formcad_export", path=str(agent.folder / "dim.dxf"))
    msp = drawn(agent.folder / "dim.dxf").modelspace()
    assert msp.query("DIMENSION")[0].get_measurement() == pytest.approx(120)
    assert msp.query("TEXT")[0].dxf.text == "Deburr all edges"


def test_03_round_a_corner_and_offset_the_outline(agent):
    agent.start(units="mm")
    made = agent.steps(("rectang", {"p1": [0, 0], "p2": [100, 60], "fillet": 10}), ("offset", {"handle": "$1.handle", "distance": 5, "side": [50, 30]}))
    assert len(made) == 2
    rows = agent("formcad_query_entities", kind="lwpolyline")["entities"]
    assert sorted([round(v, 6) for v in r["bounds"]] for r in rows) == [[0, 0, 100, 60], [5, 5, 95, 55]]


def test_04_hatch_an_area(agent):
    agent.start(units="mm")
    agent.steps(("rectang", {"p1": [0, 0], "p2": [40, 30]}), ("hatch", {"points": [[5, 5]], "pattern": "ANSI31"}))
    agent("formcad_export", path=str(agent.folder / "h.dxf"))
    h = drawn(agent.folder / "h.dxf").modelspace().query("HATCH")[0]
    assert h.dxf.pattern_name == "ANSI31" and len(h.paths.paths) == 1


def test_05_a_block_made_once_and_placed_three_times(agent):
    agent.start(units="mm")
    agent.finds("insert a block", "insert")
    first = agent.steps(("circle", {"center": [0, 0], "radius": 3}), ("block", {"name": "BOLT", "base": [0, 0], "handles": ["$1.handle"]}), *[("insert", {"name": "BOLT", "point": [x, 0]}) for x in (10, 20, 30)])
    assert all(s["ok"] for s in first)
    agent("formcad_export", path=str(agent.folder / "b.dxf"))
    msp = drawn(agent.folder / "b.dxf").modelspace()
    assert {round(i.dxf.insert.x) for i in msp.query('INSERT[name=="BOLT"]')} >= {10, 20, 30}


def test_06_replace_a_word_in_all_texts(agent):
    agent.start(units="mm")
    agent.steps(*[("text", {"point": [0, 10 * i], "height": 3, "text": "Rev A sheet %d" % i}) for i in range(3)])
    agent.do("find", {"text": "Rev A", "replace": "Rev B"})
    assert sorted(t["text"] for t in agent.do("formcad_find_text")["texts"]) == ["Rev B sheet 0", "Rev B sheet 1", "Rev B sheet 2"]


def test_07_a_layout_as_a_pdf_page(agent):
    import pypdf

    agent.start(template="drawing-mm-a3")
    agent.do("rectang", {"p1": [0, 0], "p2": [200, 100]})
    agent("formcad_export", path=str(agent.folder / "s.pdf"), paper="A3")
    page = pypdf.PdfReader(str(agent.folder / "s.pdf")).pages[0]
    assert sorted(round(float(v) * 25.4 / 72) for v in (page.mediabox.width, page.mediabox.height)) == [297, 420]


@pytest.fixture()
def part(agent):
    agent.start(template="part", units="mm")
    agent.finds("extrude a sketch", "featextrude")
    agent.steps(("partsketch", {"plane": "XY", "name": "Base"}), ("rectang", {"p1": [0, 0], "p2": [60, 40]}), ("partsketchdone", {}), ("featextrude", {"sketch": "Base", "depth1": 10}),
                ("partsketch", {"plane": "XY", "name": "Hole"}), ("circle", {"center": [30, 20], "radius": 8}), ("partsketchdone", {}), ("featcut", {"sketch": "Hole", "end1": "through"}))
    return agent


SOLID = 60 * 40 * 10 - math.pi * 64 * 10


@pytest.mark.kernel
def test_08_a_part_with_a_hole_changed_afterwards(part):
    assert part.volume() == pytest.approx(SOLID, rel=1e-6)
    part.do("featedit", {"feature": "Extrude1", "params": {"depth1": 20}} if "Extrude1" in str(part.do("formcad_feature_tree")) else {"id": "F2", "params": {"depth1": 20}})
    assert part.volume() == pytest.approx(2 * SOLID, rel=1e-6)
    part("formcad_undo")
    assert part.volume() == pytest.approx(SOLID, rel=1e-6)


@pytest.mark.kernel
def test_09_round_the_four_upright_edges(part):
    body = part("formcad_bodies")["bodies"][0]["handle"]
    part.finds("round an edge", "roundedge")
    corners = [[0, 0], [60, 0], [60, 40], [0, 40]]
    pids = [e["pid"] for e in part.do("formcad_topology", {"what": "edges"})["edges"] if e["length"] == pytest.approx(10) and [round(v, 6) for v in e["mid"][:2]] in corners]
    assert len(pids) == 4
    part.do("roundedge", {"body": body, "edges": pids, "radius": 5})
    assert part.volume() == pytest.approx(SOLID - (100 - math.pi * 25) * 10, rel=1e-6)


@pytest.mark.kernel
def test_10_step_out_and_in_again(part):
    part("formcad_export", path=str(part.folder / "p.step"))
    assert (part.folder / "p.step").read_text().startswith("ISO-10303-21;")
    part.open(part.folder / "p.step")
    assert part.volume() == pytest.approx(SOLID, rel=1e-6)


@pytest.mark.kernel
def test_11_a_closed_mesh_for_printing(part):
    part("formcad_export", path=str(part.folder / "p.stl"))
    raw = (part.folder / "p.stl").read_bytes()
    n = struct.unpack("<I", raw[80:84])[0]
    total, edges = 0.0, {}
    for k in range(n):
        v = struct.unpack("<9f", raw[84 + 50 * k + 12 : 84 + 50 * k + 48])
        a, b, c = v[:3], v[3:6], v[6:]
        total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6
        for p, q in ((a, b), (b, c), (c, a)):
            edges[(p, q)] = edges.get((p, q), 0) + 1
    assert total == pytest.approx(SOLID, rel=5e-3)
    assert all(edges.get((q, p)) == m for (p, q), m in edges.items())


@pytest.mark.kernel
def test_12_a_picture_shows_the_part(part):
    info = part("formcad_picture", view="top", size=600)
    png = base64.b64decode(part.pictures[0]["data"])
    from app.automation.views import picture

    pix = picture._pixels(png).astype(int)
    body = (abs(pix - [246, 247, 249]).sum(axis=2) > 30).sum()
    scale = 600 * 0.88 / 60
    assert info["of"] == "model" and body == pytest.approx((60 * 40 - math.pi * 64) * scale**2, rel=0.03)


@pytest.fixture()
def house(agent):
    agent.start(template="bim", name="House")
    agent.finds("draw a wall", "building_add")
    corners = [[0, 0], [6000, 0], [6000, 4000], [0, 4000]]
    agent.steps(*[("building_add", {"what": "element", "values": {"kind": "wall", "storey": "L0", "start": corners[i], "end": corners[(i + 1) % 4], "thickness": 200, "external": True}}) for i in range(4)],
                ("building_add", {"what": "element", "values": {"kind": "door", "storey": "L0", "host": "$1.id", "at": 2000}}), ("building_add", {"what": "spaces", "values": {"storey": "L0"}}))
    return agent


def test_13_a_room_and_its_area(house):
    assert "22.04" in str(house.do("building_data", {"what": "schedule", "values": {"kind": "space"}})["rows"])


@pytest.mark.bim
def test_14_the_building_as_ifc(house):
    house.finds("export ifc", "building_export")
    house.do("building_export", {"path": str(house.folder / "h.ifc")})
    text = (house.folder / "h.ifc").read_text()
    assert len(re.findall(r"=IFCWALL(?:STANDARDCASE)?\(", text)) == 4 and text.count("=IFCDOOR(") == 1 and text.count("=IFCSPACE(") == 1


def test_15_a_set_of_sheets_as_pdf(house):
    import pypdf

    house.finds("sheets as pdf", "sheets_publish")
    house.do("sheets_edit", {"what": "make_set", "values": {"paper": "A3"}})
    sheets = house.do("sheets_edit", {"what": "list"})["sheets"]
    out = house.do("sheets_publish", {"path": str(house.folder / "set.pdf")})
    assert len(pypdf.PdfReader(str(house.folder / "set.pdf")).pages) == len(sheets) > 1
    assert out["written"][0]["replaced"] is False
    assert house.do("sheets_publish", {"path": str(house.folder / "set.pdf")})["written"][0]["replaced"] is True


def test_16_quantities_from_the_building(house):
    house.finds("quantity takeoff from the model", "takeoff_edit")
    house.do("takeoff_edit", {"what": "model"})
    items = house.do("takeoff_edit", {"what": "list"})["items"]
    doors = next(i for i in items if i["name"].startswith("Doors"))
    assert doors["quantity"] == 1 and doors["unit"] == "each"
