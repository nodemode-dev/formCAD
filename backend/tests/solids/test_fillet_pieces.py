import math

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
CORNER = {"fillet": (1 - math.pi / 4) * 16, "chamfer": 8.0}


def edges(doc, fid):
    from app.doc.service import service
    from app.solid import work

    entry = service.get(doc.id).part_cache.entries[fid]
    return work.kcall("feat_signatures", {"id": entry.wid, "edges": "all"}, 20)["edges"]


def front(doc, fid):
    rows = [(s["c"][0], int(i)) for i, s in edges(doc, fid).items() if abs(s["c"][1]) < 1e-6 and abs(s["c"][2] - 20) < 1e-6]
    return [i for _x, i in sorted(rows)]


def slot(doc, after, name, a, b):
    doc.post("/part/rollback", {"to": after})
    doc.command("partsketch", plane="XY", name=name)
    doc.type("RECTANG", "%g,-5" % a, "%g,10" % b)
    doc.type("PARTSKETCHDONE")
    fid = kit.cut(doc, name, 30)
    doc.post("/part/rollback", {"to": None})
    return fid


def left(length, cut, rounded, kind="fillet"):
    return length * 40 * 20 - cut * 10 * 20 - rounded * CORNER[kind]


@pytest.fixture()
def bar(doc):
    kit.metric(doc)
    return doc


@pytest.mark.parametrize("kind", ["fillet", "chamfer"])
@pytest.mark.parametrize("length, slots", [(100, [(20, 30)]), (120, [(10, 20)]), (100, [(60, 70), (20, 30)]), (100, [(40, 50), (10, 15), (80, 85)]), (90, [(5, 10), (15, 20), (70, 75), (40, 45)])])
def test_every_piece_of_an_edge_stays_worked_however_often_it_is_cut(bar, kind, length, slots):
    base = kit.box(bar, length, 40, 20)
    made = kit.add(bar, kind, {"radius" if kind == "fillet" else "distance": 4}, {"edges": [{"index": front(bar, base)[0]}]})["id"]
    after, cut = base, 0
    for n, (a, b) in enumerate(slots):
        after = slot(bar, after, "S%d" % n, a, b)
        cut += b - a
        assert kit.status(bar, made) == "ok"
        assert kit.volume(bar) == pytest.approx(left(length, cut, length - cut, kind), rel=1e-7)


def test_a_piece_left_out_on_purpose_stays_out_when_its_neighbour_is_cut_again(bar):
    base = kit.box(bar, 100, 40, 20)
    first = slot(bar, base, "A", 40, 50)
    kit.add(bar, "fillet", {"radius": 4}, {"edges": [{"index": front(bar, first)[1]}]})
    assert kit.volume(bar) == pytest.approx(left(100, 10, 50), rel=1e-7)
    second = slot(bar, first, "B", 60, 65)
    assert kit.volume(bar) == pytest.approx(left(100, 15, 45), rel=1e-7)
    third = slot(bar, second, "C", 10, 20)
    assert kit.volume(bar) == pytest.approx(left(100, 25, 45), rel=1e-7)
    slot(bar, third, "D", 25, 30)
    slot(bar, base, "E", 90, 95)
    assert kit.volume(bar) == pytest.approx(left(100, 35, 40), rel=1e-7)


def test_the_pieces_follow_a_slot_that_moves_widens_and_goes(bar):
    base = kit.box(bar, 100, 40, 20)
    kit.add(bar, "fillet", {"radius": 4}, {"edges": [{"index": front(bar, base)[0]}]})
    one = slot(bar, base, "A", 20, 30)
    two = slot(bar, one, "B", 60, 70)
    bar.command("featsuppress", id=two)
    assert kit.volume(bar) == pytest.approx(left(100, 10, 90), rel=1e-7)
    bar.command("featunsuppress", id=two)
    assert kit.volume(bar) == pytest.approx(left(100, 20, 80), rel=1e-7)
    bar.delete("/part/features/%s?cascade=0&sketch=1" % one)
    assert kit.volume(bar) == pytest.approx(left(100, 10, 90), rel=1e-7)


def test_a_row_of_slots_that_grows_keeps_every_piece_rounded(bar):
    base = kit.box(bar, 100, 40, 20)
    kit.add(bar, "fillet", {"radius": 4}, {"edges": [{"index": front(bar, base)[0]}]})
    seed = slot(bar, base, "A", 10, 15)
    bar.post("/part/rollback", {"to": seed})
    row = kit.add(bar, "pattern", {"directions": [{"vector": [1, 0, 0], "count": 2, "spacing": 20}]}, {"seed": {"id": seed}})["id"]
    bar.post("/part/rollback", {"to": None})
    for count in (2, 3, 4):
        bar.patch("/part/features/%s" % row, {"params": {"directions": [{"vector": [1, 0, 0], "count": count, "spacing": 20}]}})
        assert kit.volume(bar) == pytest.approx(left(100, 5 * count, 100 - 5 * count), rel=1e-7), count
