"""A body that no feature made, such as a block of the Box command or a copy, takes sketches, fillets and cuts like any other."""
import math

import pytest

from tests.solids.test_direct_backdrop import face

pytestmark = pytest.mark.kernel


def solids(doc):
    return doc.entities("solidbody")


def box(doc, x=0, size=20):
    doc.command("box", corner=[x, 0, 0], cube=size)
    return solids(doc)[-1]


def volume(doc, handle):
    return doc.command("massprop", handle=handle)["result"]["volume"]


@pytest.fixture()
def part(engine):
    return engine.new_doc(template="part")


def test_a_fillet_feature_takes_an_edge_of_a_block_of_the_box_command(part):
    b = box(part)
    made = part.post("/part/features", {"type": "fillet", "params": {"radius": 3}, "refs": {"edges": [{"pid": b["edge_ids"][0]}]}})
    assert made["state"]["status"] == "ok", made["state"]
    assert [f["type"] for f in part.get("/part")["features"]] == ["base_body", "fillet"]
    assert volume(part, solids(part)[0]["handle"]) == pytest.approx(8000 - (1 - math.pi / 4) * 9 * 20, rel=1e-6)
    part.post("/undo", {})
    assert volume(part, solids(part)[0]["handle"]) == pytest.approx(8000)


def test_a_pick_in_the_window_brings_the_body_into_the_tree(part):
    b = box(part)
    ref = part.post("/part/refs", {"kind": "edge", "pid": b["edge_ids"][0], "ctx": ""})
    assert ref["pid"] == b["edge_ids"][0]
    made = part.post("/part/features", {"type": "fillet", "params": {"radius": 2}, "refs": {"edges": [ref]}})
    assert made["state"]["status"] == "ok"


@pytest.mark.parametrize("copied", [False, True])
def test_a_sketch_lies_on_a_face_of_a_plain_body_and_cuts_it(part, copied):
    b = box(part)
    if copied:
        part.command("copy", handles=[b["handle"]], delta=[50, 0])
        b = solids(part)[-1]
    top = face(part, b["handle"], (0, 0, 1))
    fid = part.post("/part/sketch", {"face": {"pid": top, "body": b["handle"]}})["id"]
    part.post("/part/sketch/%s/enter" % fid, {})
    part.command("circle", center=[60 if copied else 10, 10], radius=4)
    part.post("/part/sketch/exit", {})
    made = part.post("/part/features", {"type": "extrude_cut", "params": {"depth1": 5}, "refs": {"sketch": fid}})
    assert made["state"]["status"] == "ok", made["state"]
    assert volume(part, b["handle"]) == pytest.approx(8000 - math.pi * 16 * 5, rel=1e-6)
    vols = sorted(volume(part, s["handle"]) for s in solids(part))
    assert not copied or vols[1] == pytest.approx(8000)


def test_a_copy_of_a_body_of_the_tree_is_not_mistaken_for_the_first_one(part):
    b = box(part)
    part.post("/part/features", {"type": "fillet", "params": {"radius": 1}, "refs": {"edges": [{"pid": b["edge_ids"][0], "body": b["handle"]}]}})
    first = solids(part)[0]
    part.command("copy", handles=[first["handle"]], delta=[50, 0])
    second = solids(part)[-1]
    was = volume(part, first["handle"])
    edge = next(i for i in second["edge_ids"] if i in b["edge_ids"][1:])
    made = part.post("/part/features", {"type": "fillet", "params": {"radius": 2}, "refs": {"edges": [{"pid": edge, "body": second["handle"]}]}})
    assert made["state"]["status"] == "ok", made["state"]
    assert volume(part, first["handle"]) == pytest.approx(was) and volume(part, second["handle"]) < was - 1


def test_an_agent_may_give_the_bare_number_of_an_edge(part):
    b = box(part)
    out = part.command("featadd", type="fillet", edges=[b["edge_ids"][0]], radius=3)
    assert not out["error"], out["error"]
    assert volume(part, b["handle"]) == pytest.approx(8000 - (1 - math.pi / 4) * 9 * 20, rel=1e-6)


@pytest.mark.parametrize("off", [0, 0.01])
def test_a_side_with_an_extra_corner_point_is_rounded_over_its_whole_length(part, off):
    from app.automation import ops
    from app.automation.views import topology

    part.type("PARTSKETCH", "XY")
    part.type("PLINE", "0,0", "50,%g" % -off, "100,0", "100,40", "0,40", "C")
    part.type("PARTSKETCHDONE")
    part.command("featextrude", sketch=part.get("/part")["features"][-1]["label"], depth1=20)
    h = solids(part)[0]["handle"]
    was = volume(part, h)
    edge = topology.topology(ops.document(part.id), h, what="edges", near=[25, 0, 20])["edges"][0]
    part.post("/part/features", {"type": "fillet", "params": {"radius": 3}, "refs": {"edges": [{"pid": edge["pid"], "body": h}]}})
    assert was - volume(part, h) == pytest.approx((1 - math.pi / 4) * 9 * 100, rel=1e-3)
