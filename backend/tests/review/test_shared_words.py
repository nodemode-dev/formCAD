"""When two people change one markup at the same time, the words of neither are lost."""
from tests.review.test_shared_review_file import join, mark, pair, sync  # noqa: F401


def edit(d, mid, **v):
    d.patch("/review/marks/%s" % mid, v)


def test_new_words_win_over_a_later_change_of_the_status_and_over_a_blind_delete(pair):  # noqa: F811
    a, b = pair
    mid = mark(a, "Check this wall")
    join(a, b)
    other = b.get("/review")["marks"][0]["id"]
    edit(b, other, text="Move the wall")
    sync(b, "Eva")
    edit(a, mid, colour=1)
    for d, who in ((a, "Tom"), (b, "Eva"), (a, "Tom")):
        sync(d, who)
    for d in (a, b):
        m = d.get("/review")["marks"][0]
        assert (m["text"], m.get("replies") or []) == ("Move the wall", [])
    edit(b, other, text="Move the wall by 200")
    sync(b, "Eva")
    a.delete("/review/marks/%s" % mid)
    for d, who in ((a, "Tom"), (b, "Eva")):
        sync(d, who)
    assert [d.get("/review")["marks"][0]["text"] for d in (a, b)] == ["Move the wall by 200"] * 2
    a.delete("/review/marks/%s" % a.get("/review")["marks"][0]["id"])
    for d, who in ((a, "Tom"), (b, "Eva")):
        sync(d, who)
    assert [len(d.get("/review")["marks"]) for d in (a, b)] == [0, 0]


def test_the_words_of_the_earlier_change_stay_as_a_reply(pair):  # noqa: F811
    a, b = pair
    mid = mark(a, "Check this wall")
    join(a, b)
    other = next(m for m in b.get("/review")["marks"] if m["text"] == "Check this wall")
    edit(b, other["id"], text="Move the wall 200 mm to the left")
    sync(b, "Eva")
    edit(a, mid, text="Wall is fine")
    for d, who in ((a, "Tom"), (b, "Eva"), (a, "Tom")):
        sync(d, who)
    for d in (a, b):
        m = next(m for m in d.get("/review")["marks"] if "all" in m["text"])
        said = [r["text"] for r in m.get("replies") or []]
        assert {"Wall is fine", "Move the wall 200 mm to the left"} <= {m["text"], *[s.split("were: ")[-1] for s in said]}, (m["text"], said)
        assert len(said) == 1 and m["replies"][0]["author"] == "FormCAD"
