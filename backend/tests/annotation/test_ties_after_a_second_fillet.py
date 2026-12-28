import pytest


def test_dimensions_of_a_rounded_rectangle_keep_their_sizes_when_it_is_rounded_again(doc):
    h = doc.command("pline", vertices=[[0, 0], [100, 0], [100, 60], [0, 60]], closed=True)["result"]["handle"]
    doc.type("DIMLINEAR", "0,0", "100,0", "50,-20")
    doc.type("DIMLINEAR", "100,0", "100,60", "120,30")
    for r in (5, 10, 3):
        doc.command("fillet", polyline=True, handle=h, radius=r)
        assert [d["measurement"] for d in doc.entities("dimension")] == pytest.approx([100, 60])


def test_dimreassociate_keeps_ties_to_a_sharp_corner_that_is_round_now(doc):
    h = doc.command("pline", vertices=[[0, 0], [100, 0], [100, 60], [0, 60]], closed=True)["result"]["handle"]
    doc.type("DIMLINEAR", "0,0", "100,0", "50,-20")
    doc.command("fillet", polyline=True, handle=h, radius=5)
    was = doc.only("dimension")
    assert len(was["associativity"]) == 2
    from app.dim import assoc
    from app.doc.service import service

    d = service.get(doc.id).drawing
    assert assoc.reassociate(d, d.get(was["handle"])) == (2, 2)
