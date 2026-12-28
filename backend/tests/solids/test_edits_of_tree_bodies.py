"""An edge that is rounded or a body that is moved from the Model or Modify menu stays so when the feature tree changes afterwards."""

import math

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def upright(doc, fid):
    from app.doc.service import service
    from app.solid import work

    entry = service.get(doc.id).part_cache.entries[fid]
    rows = work.kcall("feat_signatures", {"id": entry.wid, "edges": "all"}, 20)["edges"]
    index = next(int(i) for i, s in rows.items() if abs(s["c"][0]) < 1e-6 and abs(s["c"][1]) < 1e-6)
    return service.get(doc.id).drawing.get(kit.bodies(doc)[0]["handle"]).edge_ids[index]


@pytest.mark.parametrize("name, size, gone", [("filletedge", {"radius": 3}, (1 - math.pi / 4) * 9), ("chamferedge", {"distance": 2}, 2.0)])
def test_a_worked_edge_stays_when_the_height_changes(doc, name, size, gone):
    kit.metric(doc)
    fid = kit.box(doc, 63, 27, 14)
    body = kit.bodies(doc)[0]["handle"]
    doc.command(name, edges=[{"body": body, "edge": upright(doc, fid)}], **size)
    assert kit.volume(doc) == pytest.approx((63 * 27 - gone) * 14, rel=1e-7)
    doc.patch("/part/features/%s" % fid, {"params": {"depth1": 21}})
    assert kit.volume(doc) == pytest.approx((63 * 27 - gone) * 21, rel=1e-7)


def test_a_moved_body_stays_when_the_height_changes(doc):
    kit.metric(doc)
    fid = kit.box(doc, 63, 27, 14)
    doc.type("MOVE", "ALL", "", "0,0", "41,5")
    assert kit.centroid(doc) == pytest.approx([72.5, 18.5, 7.0])
    doc.patch("/part/features/%s" % fid, {"params": {"depth1": 22}})
    assert kit.centroid(doc) == pytest.approx([72.5, 18.5, 11.0])


@pytest.mark.parametrize("typed", [("0,0,20", ""), ("0,0,0", "0,0,20"), ("D", "0,0,20")])
def test_a_body_moves_up_when_a_height_is_typed_and_flat_objects_stay_in_their_plane(doc, typed):
    kit.metric(doc)
    kit.box(doc, 63, 27, 14)
    doc.type("MOVE", "ALL", "", *typed)
    assert kit.centroid(doc) == pytest.approx([31.5, 13.5, 27.0])


def test_a_move_by_nothing_makes_no_feature(doc):
    kit.metric(doc)
    kit.box(doc, 63, 27, 14)
    before = len(kit.tree(doc)["features"])
    doc.type("MOVE", "ALL", "", "5,5", "5,5")
    assert len(kit.tree(doc)["features"]) == before
