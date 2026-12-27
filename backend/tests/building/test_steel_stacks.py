"""Columns that stand on each other, with beams and a brace at the floor between them."""
import pytest


@pytest.fixture
def tower(doc):
    el = lambda **kw: doc.post("/building/elements", kw)
    upper = doc.post("/building/storeys", {"name": "Level 1", "elevation": 4000, "height": 4000})["result"]["id"]
    for x in (0, 6000):
        for level in ("L0", upper):
            el(kind="column", storey=level, at=[x, 0], height=4000, profile="HEB240", rotation=90)
    for z in (4000, 8000):
        el(kind="beam", storey="L0", start=[0, 0], end=[6000, 0], z=z, profile="IPE300")
    return doc


def test_a_beam_at_a_column_joint_has_one_connection_and_the_splice_stands_clear(tower):
    tower.post("/building/steel/autopilot", {"rules": {}})
    from app.building import detailing
    from app.building import model as M
    from app.doc.service import service

    h = M.header(service.get(tower.id).drawing)
    links = [e for e in h["elements"].values() if e["kind"] == "connection"]
    ends = [(c["members"][1], c["end"]) for c in links if c["type"] != "splice" and len(c["members"]) == 2]
    assert len(ends) == len(set(ends)) == 4
    splices = [c for c in links if c["type"] == "splice"]
    assert len(splices) == 2 and all(c.get("rise", 0) >= 350 for c in splices)
    assert not [r for r in detailing.checks(h) if r["check"] == "plates clear of another joint"]
    for c in splices:
        tower.patch("/building/elements/%s" % c["id"], {"rise": 0})
    h = M.header(service.get(tower.id).drawing)
    assert [r for r in detailing.checks(h) if r["check"] == "plates clear of another joint" and not r["ok"]]
