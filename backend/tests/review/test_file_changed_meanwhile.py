"""Somebody else works in the PDF between our opening and our saving: what both sides did stays."""

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Rectangle
from pypdf.generic import ArrayObject, FloatObject, NameObject, TextStringObject

from tests.review import pdfs
from tests.support.engine import Refused

NAMES = ("same", "edited", "moved", "gone", "mine", "both", "dropped")


def annots(path):
    return [a.get_object() for a in PdfReader(str(path)).pages[0].get("/Annots", []) if "/IRT" not in a.get_object()]


def said(path):
    return sorted(str(a.get("/Contents", "")) for a in annots(path))


def left(path, words):
    return next(float(a["/Rect"][0]) for a in annots(path) if a.get("/Contents") == words)


def theirs(path, change):
    """What another program does to the file: change gets the annotations by their text."""
    w = PdfWriter(clone_from=str(path))
    page = w.pages[0]
    by = {str(a.get_object()["/Contents"]): a.get_object() for a in page["/Annots"]}
    gone = change(by) or ()
    page[NameObject("/Annots")] = ArrayObject([a for a in page["/Annots"] if str(a.get_object()["/Contents"]) not in gone])
    w.add_annotation(0, Rectangle(rect=(100, 100, 200, 200)))
    page["/Annots"][-1].get_object()[NameObject("/Contents")] = TextStringObject("new")
    w.write(str(path))


def say(a, words):
    a[NameObject("/Contents")] = TextStringObject(words)


def shift(a, mm):
    r = [float(v) for v in a["/Rect"]]
    a[NameObject("/Rect")] = ArrayObject([FloatObject(v + (mm * pdfs.MM if i % 2 == 0 else 0)) for i, v in enumerate(r)])


@pytest.fixture()
def shared(doc, tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    ids = {t: pdfs.mark(doc, sid, "rect", [[40 + 45 * i, 50], [70 + 45 * i, 80]], text=t)["id"] for i, t in enumerate(NAMES)}
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    return sid, src, ids


def colleague(by):
    say(by["edited"], "edited by Ann")
    shift(by["moved"], 7)
    say(by["both"], "Ann says")
    say(by["dropped"], "dropped, no!")
    return ("gone",)


@pytest.mark.parametrize("copy", [False, True])
def test_a_save_keeps_the_edits_moves_removals_and_new_marks_of_a_colleague_and_our_own(doc, tmp_path, shared, copy):
    sid, src, ids = shared
    was = left(src, "moved")
    theirs(src, colleague)
    doc.patch("/review/marks/%s" % ids["mine"], {"text": "mine, changed"})
    doc.patch("/review/marks/%s" % ids["both"], {"text": "we say"})
    doc.delete("/review/marks/%s" % ids["dropped"])
    pdfs.mark(doc, sid, "rect", [[40, 100], [70, 130]], text="ours too")
    out = tmp_path / "copy.pdf" if copy else src
    r = doc.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    assert said(out) == sorted(["same", "edited by Ann", "moved", "mine, changed", "Ann says", "we say", "dropped, no!", "new", "ours too"])
    assert left(out, "moved") - was == pytest.approx(7 * pdfs.MM, abs=0.05)
    assert r["taken_over"] == {"added": 1, "changed": 2, "removed": 1, "conflicts": 2}
    if copy:
        return
    now = {m["text"]: m for m in pdfs.marks(doc, sid)}
    assert set(now) == set(said(out)) and now["we say"]["id"] == ids["both"]
    assert "changed here and in the file" in now["Ann says"]["replies"][-1]["text"]
    before = src.read_bytes()
    r = doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert "taken_over" not in r and (r["added"], r["changed"], r["removed"]) == (0, 0, 0) and said(src) == said(out) and src.read_bytes().startswith(before)


def test_an_answer_of_a_colleague_and_our_move_stay_one_markup(doc, shared):
    sid, src, ids = shared
    w = PdfWriter(clone_from=str(src))
    page = w.pages[0]
    up = next(a for a in page["/Annots"] if a.get_object()["/Contents"] == "both")
    w.add_annotation(0, Rectangle(rect=(1, 1, 2, 2)))
    a = page["/Annots"][-1].get_object()
    a.update({NameObject("/Subtype"): NameObject("/Text"), NameObject("/IRT"): up, NameObject("/Contents"): TextStringObject("Answer"), NameObject("/T"): TextStringObject("Ann"), NameObject("/NM"): TextStringObject("ann-1")})
    w.write(str(src))
    doc.patch("/review/marks/%s" % ids["both"], {"pts": [[300, 200], [330, 230]]})
    r = doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert r["taken_over"]["conflicts"] == 0 and said(src) == sorted(NAMES)
    m = next(m for m in pdfs.marks(doc, sid) if m["id"] == ids["both"])
    assert [x["text"] for x in m["replies"]] == ["Answer"] and m["pts"] == [[300, 200], [330, 230]]


def test_marks_from_a_copy_of_the_same_project_stay_and_undone_ones_do_not_come_back(engine, doc, tmp_path, shared):
    sid, src, _ids = shared
    doc.post("/save", {"path": str(tmp_path / "a.fcad")})
    (tmp_path / "b.fcad").write_bytes((tmp_path / "a.fcad").read_bytes())
    other = engine.open_doc(tmp_path / "b.fcad")
    pdfs.mark(other, sid, "rect", [[40, 200], [70, 230]], text="from the copy")
    other.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    pdfs.mark(doc, sid, "rect", [[80, 200], [110, 230]], text="ours")
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert said(src) == sorted([*NAMES, "from the copy", "ours"])
    pdfs.mark(doc, sid, "rect", [[120, 200], [150, 230]], text="undone")
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    doc.post("/undo")
    doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert "undone" not in said(src) and "from the copy" in said(src)


def test_a_file_that_got_other_pages_is_not_written_over(doc, shared):
    sid, src, _ids = shared
    w = PdfWriter(clone_from=str(src))
    w.insert_blank_page(500, 500, 0)
    w.write(str(src))
    data = src.read_bytes()
    with pytest.raises(Refused, match="has 2 sheets now and had 1"):
        doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    assert src.read_bytes() == data


def test_files_of_requests_stay_in_the_project():
    from app.review import kept

    assert kept.in_use({"REVIEW": {"marks": [{"kept": "review/a"}], "request_files": [{"kept": "review/b"}, {}]}}) == {"review/a", "review/b"}


@pytest.mark.parametrize("removed", [False, True])
def test_undo_after_a_save_takes_back_our_step_and_nothing_of_a_colleague(doc, shared, removed):
    sid, src, _ids = shared
    save = lambda: doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    want = sorted([*(n for n in NAMES if n != "edited"), "new", *([] if removed else ["edited by Ann"])])
    theirs(src, (lambda by: ("edited",)) if removed else (lambda by: say(by["edited"], "edited by Ann")))
    pdfs.mark(doc, sid, "rect", [[40, 200], [70, 230]], text="ours")
    save()
    assert said(src) == sorted([*want, "ours"])
    doc.undo()
    assert sorted(m["text"] for m in pdfs.marks(doc, sid)) == want, "the window shows it at once"
    assert not doc.get("/review")["sets"][0]["stale"]
    save()
    assert said(src) == want
    save()
    assert said(src) == want


def test_undo_of_an_edit_and_redo_work_past_a_save_with_changes_of_others(doc, shared):
    sid, src, ids = shared
    save = lambda: doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    texts = lambda: sorted(m["text"] for m in pdfs.marks(doc, sid))
    doc.patch("/review/marks/%s" % ids["mine"], {"text": "mine, changed"})
    theirs(src, colleague)
    save()
    after = said(src)
    doc.patch("/review/marks/%s" % ids["same"], {"text": "second step"})
    save()
    doc.undo()
    assert texts() == after
    doc.undo()
    assert texts() == sorted(["mine" if t == "mine, changed" else t for t in after])
    save()
    assert said(src) == texts()
    theirs(src, lambda by: say(by["moved"], "moved, said Ann"))
    save()
    assert "moved, said Ann" in said(src) and "mine" in said(src) and "edited by Ann" in said(src)
    doc.undo()
    save()
    assert "moved, said Ann" in said(src) and "edited by Ann" in said(src)


def test_undo_and_redo_of_a_new_mark_with_a_colleague_in_between(doc, shared):
    sid, src, _ids = shared
    save = lambda: doc.post("/review/sets/%s/annotated" % sid, {"path": str(src)})
    theirs(src, colleague)
    pdfs.mark(doc, sid, "rect", [[40, 200], [70, 230]], text="ours")
    save()
    full = said(src)
    doc.undo()
    save()
    assert said(src) == [t for t in full if t != "ours"]
    doc.redo()
    save()
    assert said(src) == full
