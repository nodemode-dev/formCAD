"""A fillet that goes on along tangent edges is the usual case and no warning; a real one still is."""
import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def test_a_fillet_along_tangent_edges_is_ok_and_still_says_what_it_did(docs):
    d = kit.metric(docs())
    kit.extrude(d, kit.sketch(d, "XY", ("RECTANG", "F", "10", "0,0", "80,50")), 12)
    h = kit.bodies(d)[0]["handle"]
    from app.automation import ops
    from app.automation.views import topology

    edges = topology.topology(ops.document(d.id), h, what="edges")["edges"]
    one = next(e for e in edges if abs(e["mid"][2] - 12) < 1e-6 and abs(e["mid"][1]) < 1e-6)
    made = kit.add(d, "fillet", {"radius": 2}, {"edges": [{"pid": one["pid"]}]})
    state = kit.feature(d, made["id"])["state"]
    assert state["status"] == "ok" and state["warnings"] == [] and any("follows tangent edges" in n for n in state["notes"]), state
