"""When two people change one markup at the same time, the words of neither are lost."""
from tests.review.test_shared_review_file import join, mark, pair, sync  # noqa: F401


def edit(d, mid, **v):
    d.patch("/review/marks/%s" % mid, v)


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
