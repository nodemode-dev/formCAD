import time


def test_erase_undo_and_oops_put_every_object_back_in_its_place_in_the_draw_order(doc):
    doc.command("line", points=[[i, i % 2] for i in range(41)])
    before = doc.handles()
    gone = [before[i] for i in (0, 1, 2, 7, 20, 21, 38, 39)]
    doc.command("erase", handles=gone)
    assert doc.handles() == [h for h in before if h not in gone]
    doc.undo()
    assert doc.handles() == before
    doc.command("erase", handles=list(reversed(gone)))
    doc.command("line", points=[[0, 50], [1, 50]])
    extra = doc.handles()[-1]
    doc.command("oops")
    assert [h for h in doc.handles() if h != extra] == before


def test_selecting_and_erasing_twenty_thousand_lines_does_not_slow_down_with_the_square_of_their_number(doc):
    doc.command("line", points=[[i, i % 2] for i in range(20001)])
    assert len(doc.handles()) == 20000
    doc.type("ERASE")
    start = time.perf_counter()
    doc.type("ALL")
    doc.enter()
    took = time.perf_counter() - start
    assert doc.handles() == []
    assert took < 6.0
