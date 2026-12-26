"""Two projects and one file in a shared folder: what one person does arrives at the other, and nothing gets lost."""
import base64
import json
import os
import zipfile

import pytest

from tests.review.test_requests import _plans, do, mounted, png, rfi  # noqa: F401


@pytest.fixture()
def pair(docs, tmp_path):
    a, b = docs("a"), docs("b")
    path = tmp_path / "plans.pdf"
    path.write_bytes(_plans(["A-101", "S-201"]))
    a.sid = a.post("/review/sets", {"path": str(path)})["result"]["id"]
    a.file = b.file = str(tmp_path / "job.fcreview")
    b.sid = ""
    return a, b


def sync(d, who, **v):
    return d.post("/requests/share", {"who": who, **v})["result"]


def papers(d) -> dict:
    return {x["number"]: x for x in d.get("/requests")["items"]}


def mark(d, text, page=1):
    return d.post("/review/marks", {"set": d.sid, "page": page, "kind": "rect", "pts": [[10, 10], [30, 20]], "text": text})["result"]["id"]


def join(a, b):
    sync(a, "Tom", path=a.file)
    out = sync(b, "Eva", path=b.file)
    b.sid = b.get("/review")["sets"][0]["id"]
    return out


def test_an_empty_project_gets_the_sheets_the_markups_the_requests_and_the_files(pair):
    a, b = pair
    x = rfi(a, send=True, pin={"set": a.sid, "page": 2, "box": [[50, 60], [90, 80]]}, files=[{"name": "site.png", "data": base64.b64encode(png()).decode()}])
    rfi(a, title="Only a draft")
    b.post("/requests", {"title": "Moves the numbers of ids"})
    out = join(a, b)
    assert (out["sheets_in"], len(out["new"]), out["marks_in"], out["lost_files"]) == (1, 1, 1, 0)
    r = b.get("/review")
    assert r["sets"][0]["file"] == "plans.pdf" and r["sets"][0]["here"] and len(r["marks"]) == 1 and r["marks"][0]["set"] == b.sid
    y = next(p for p in b.get("/requests")["items"] if p["status"] == "Open")
    assert y["links"][0]["place"] == {"set": b.sid, "page": 2, "mark": r["marks"][0]["id"], "box": [50, 60, 90, 80]}
    assert b.get("/requests/%s/files/%s" % (y["id"], x["files"][0]["id"])).content == png()
    assert b.get("/review/sets/%s/pages/2.png" % b.sid, dpi=30).status_code == 200


def test_an_answer_goes_back_and_a_second_look_changes_nothing(pair):
    a, b = pair
    x = rfi(a, send=True, to="Eva")
    join(a, b)
    do(b, x, "answer", who="Eva", text="Yes")
    assert a.get("/requests/share/state")["news"] is False
    assert sync(b, "Eva")["sent"] == 1
    assert a.get("/requests/share/state")["news"] is True
    assert len(sync(a, "Tom")["changed"]) == 1
    y = papers(a)["RFI-001"]
    assert (y["status"], y["answers"][0]["text"], [g["what"] for g in y["log"]]) == ("Answered", "Yes", ["Made", "Sent", "Answered"])
    was, rev = os.stat(a.file).st_mtime_ns, a.get("/requests")["rev"]
    out = sync(a, "Tom")
    assert (out["sent"], out["changed"], out["new"], out["marks_in"], out["marks_out"]) == (0, [], [], 0, 0)
    assert os.stat(a.file).st_mtime_ns == was and a.get("/requests")["rev"] == rev


def test_two_reviewers_stamp_at_the_same_time_and_both_stamps_stay(pair):
    a, b = pair
    x = a.post("/requests", {"kind": "submittal", "title": "Railing", "steps": ["Tom", "Eva"], "in_turn": False, "send": True})["result"]
    join(a, b)
    do(a, x, "review", who="Tom", stamp="Approved")
    do(b, x, "review", who="Eva", stamp="Revise and resubmit", note="Too low")
    sync(a, "Tom"), sync(b, "Eva"), sync(a, "Tom")
    for d in (a, b):
        y = papers(d)["SUB-001"]
        assert [(s["who"], s["stamp"]) for s in y["steps"]] == [("Tom", "Approved"), ("Eva", "Revise and resubmit")] and (y["status"], y["verdict"]) == ("Returned", "Revise and resubmit")


def test_a_number_taken_twice_is_changed_once_and_said(pair):
    a, b = pair
    join(a, b)
    rfi(a, title="From Tom", send=True), rfi(b, title="From Eva", send=True)
    sync(a, "Tom")
    assert sync(b, "Eva")["renumbered"] == [["RFI-001", "RFI-002"]]
    sync(a, "Tom")
    assert {k: x["title"] for k, x in papers(a).items()} == {k: x["title"] for k, x in papers(b).items()} == {"RFI-001": "From Tom", "RFI-002": "From Eva"}


def test_both_change_different_fields_and_the_same_markup(pair):
    a, b = pair
    x = rfi(a, send=True)
    k = mark(a, "Check")
    join(a, b)
    a.patch("/requests/RFI-001", {"due": "2030-01-02"})
    b.patch("/requests/RFI-001", {"priority": "High"})
    a.patch("/review/marks/" + k, {"reply": "Seen", "status": "Accepted"})
    b.patch("/review/marks/" + b.get("/review")["marks"][0]["id"], {"reply": "Why?"})
    sync(a, "Tom"), sync(b, "Eva"), sync(a, "Tom")
    for d in (a, b):
        y, m = papers(d)[x["number"]], d.get("/review")["marks"][0]
        assert (y["due"], y["priority"]) == ("2030-01-02", "High")
        assert {"Seen", "Why?"} <= {r["text"] for r in m["replies"]}


def test_a_markup_taken_away_goes_everywhere_but_one_changed_since_stays(pair):
    a, b = pair
    one, two = mark(a, "One"), mark(a, "Two")
    join(a, b)
    a.delete("/review/marks/" + one), a.delete("/review/marks/" + two)
    b.patch("/review/marks/" + next(m["id"] for m in b.get("/review")["marks"] if m["text"] == "Two"), {"reply": "Still true"})
    sync(a, "Tom"), sync(b, "Eva"), sync(a, "Tom")
    assert [m["text"] for m in a.get("/review")["marks"]] == [m["text"] for m in b.get("/review")["marks"]] == ["Two"]


def test_removing_the_set_here_takes_nothing_from_the_others(pair):
    a, b = pair
    mark(a, "One")
    join(a, b)
    b.delete("/review/sets/" + b.sid)
    sync(b, "Eva"), sync(a, "Tom")
    assert len(a.get("/review")["marks"]) == 1 and b.get("/review")["sets"] == []


def test_a_step_taken_back_after_it_was_shared_is_taken_back_for_the_others(pair):
    a, b = pair
    x = rfi(a, send=True)
    k = mark(a, "Check")
    join(a, b)
    do(a, x, "answer", who="Anna", text="Wrong one")
    a.patch("/review/marks/" + k, {"text": "Changed"})
    sync(a, "Tom"), sync(b, "Eva")
    assert papers(b)["RFI-001"]["status"] == "Answered"
    a.post("/undo"), a.post("/undo")
    assert papers(a)["RFI-001"]["status"] == "Open"
    sync(a, "Tom"), sync(b, "Eva")
    for d in (a, b):
        y = papers(d)["RFI-001"]
        assert (y["status"], y["answers"]) == ("Open", []) and d.get("/review")["marks"][0]["text"] == "Check"


def test_a_request_undone_after_it_was_shared_leaves_the_file(pair):
    a, b = pair
    join(a, b)
    rfi(a, send=True)
    sync(a, "Tom"), sync(b, "Eva")
    assert list(papers(b)) == ["RFI-001"]
    a.post("/undo")
    sync(a, "Tom"), sync(b, "Eva")
    assert papers(a) == papers(b) == {}


def test_a_project_closed_without_saving_takes_everything_back_from_the_file(pair, docs):
    a, b = pair
    rfi(a, send=True)
    mark(a, "Check")
    join(a, b)
    a.post("/close", {"force": True})
    c = docs("c")
    sync(c, "Tom", path=a.file)
    assert list(papers(c)) == ["RFI-001"] and len(c.get("/review")["marks"]) == 1


def test_a_damaged_or_missing_file_changes_nothing_and_a_busy_one_is_waited_for(pair, monkeypatch):
    from app.review import rfi_share as SH

    a, b = pair
    rfi(a, send=True)
    join(a, b)
    whole = open(a.file, "rb").read()
    monkeypatch.setattr(SH, "WAIT", 0.3)
    for bad in (whole[: len(whole) // 2], b"", b"PK"):
        open(a.file, "wb").write(bad)
        r = a.engine.raw("POST", a.url("/requests/share"), json={})
        assert r.status_code == 400 and "damaged" in r.json()["detail"] and open(a.file, "rb").read() == bad
    open(a.file, "wb").write(whole)
    open(a.file + ".lock", "w").close()
    r = a.engine.raw("POST", a.url("/requests/share"), json={})
    assert r.status_code == 400 and "writing" in r.json()["detail"]
    os.utime(a.file + ".lock", (1, 1))
    assert sync(a, "Tom")["papers"] == 1 and not os.path.exists(a.file + ".lock")
    os.unlink(a.file)
    r = a.engine.raw("POST", a.url("/requests/share"), json={})
    assert r.status_code == 400 and "not there" in r.json()["detail"] and list(papers(a)) == ["RFI-001"]


def test_a_file_that_was_tampered_with_is_refused(pair):
    a, b = pair
    x = rfi(a, send=True)
    sync(a, "Tom", path=a.file)
    with zipfile.ZipFile(a.file) as z:
        v, rest = json.loads(z.read("review.json")), {n: z.read(n) for n in z.namelist() if n != "review.json"}
    for spoil in (lambda p: p.update(kind="none"), lambda p: p.update(files=[{"id": "a", "at": 1, "kept": "../../x"}]), lambda p: p.update(due="soon"), lambda p: p.pop("answers") and None or p.update(answers=[1])):
        w = json.loads(json.dumps(v))
        spoil(w["papers"][x["uid"]])
        with zipfile.ZipFile(b.file, "w") as z:
            z.writestr("review.json", json.dumps(w))
            for n, data in rest.items():
                z.writestr(n, data)
        assert b.engine.status_of("POST", b.url("/requests/share"), json={"path": b.file}) == 400
        assert papers(b) == {}


def test_the_project_does_not_say_where_the_shared_file_lies(pair, tmp_path):
    a, _b = pair
    sync(a, "Tom", path=a.file)
    a.post("/save", {"path": str(tmp_path / "a.fcad")})
    with zipfile.ZipFile(tmp_path / "a.fcad") as z:
        assert not any(b"job.fcreview" in z.read(n) for n in z.namelist())
    assert a.get("/requests")["share"]["path"] == a.file
    a.delete("/requests/share/link")
    assert a.get("/requests")["share"]["path"] == "" and os.path.isfile(a.file)
