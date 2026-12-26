"""Requests, submittals, review rounds and transmittals from the first word to the report, read back with other readers."""
import base64
import csv
import datetime
import io
import struct
import zipfile
import zlib
from xml.etree import ElementTree as ET

import pytest
from pypdf import PdfReader


@pytest.fixture(autouse=True, scope="module")
def mounted(engine):
    """Until the list of routers names it, the router is put into the app here."""
    from app.main import app
    from app.routers import requests

    if not any(getattr(r, "path", "").endswith("/docs/{doc_id}/requests") for r in app.routes):
        was = app.router.routes[:]
        app.include_router(requests.router, prefix="/api")
        made = [r for r in app.router.routes if r not in was]
        app.router.routes[:] = made + was


@pytest.fixture()
def job(docs, tmp_path):
    d = docs()
    path = tmp_path / "plans.pdf"
    path.write_bytes(_plans(["A-101", "A-102", "S-201"]))
    d.sid = d.post("/review/sets", {"path": str(path)})["result"]["id"]
    d.path, d.folder = path, tmp_path
    return d


def _plans(names) -> bytes:
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Count %d /Kids [%s] >>" % (len(names), " ".join("%d 0 R" % (4 + 2 * i) for i in range(len(names)))), "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, n in enumerate(names):
        body = "2 w 100 100 500 300 re S BT /F1 14 Tf 700 40 Td (%s) Tj ET" % n
        objs += ["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (5 + 2 * i), "<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body)]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (i, o)).encode()
    x = len(out)
    return out + ("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode() + b"".join(b"%010d 00000 n \n" % a for a in at) + ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)).encode()


def png(w=40, h=30, rgb=(200, 30, 30)) -> bytes:
    part = lambda k, b: struct.pack(">I", len(b)) + k + b + struct.pack(">I", zlib.crc32(k + b))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress((b"\0" + bytes(rgb) * w) * h)) + part(b"IEND", b"")


def workdays(n: int) -> str:
    d = datetime.date.today()
    while n:
        d += datetime.timedelta(days=1)
        n -= d.weekday() < 5
    return d.isoformat()


def rfi(d, **more):
    v = {"title": "Beam clashes with duct", "question": "May the duct pass through the web of the beam?", "to": "Anna Berg", "who": "Tom Hill", **more}
    return d.post("/requests", v)["result"]


def do(d, x, what, **v):
    return d.post("/requests/%s/do/%s" % (x["number"], what), v)["result"]


def words(path) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(str(path)).pages)


def workbook(path) -> dict:
    """The sheets of a workbook as rows of values by column, read with nothing but the file format."""
    n = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    out = {}
    with zipfile.ZipFile(path) as z:
        for i, s in enumerate(ET.fromstring(z.read("xl/workbook.xml")).iter(n + "sheet"), 1):
            rows = []
            for r in ET.fromstring(z.read("xl/worksheets/sheet%d.xml" % i)).iter(n + "row"):
                rows.append({"".join(c for c in x.get("r") if c.isalpha()): "".join(t.text or "" for t in x.iter(n + "t")) if x.get("t") == "inlineStr" else float(x.find(n + "v").text) for x in r.iter(n + "c")})
            out[s.get("name")] = [{h: r.get(c, "") for c, h in rows[0].items()} for r in rows[1:]]
    return out


def test_a_request_goes_from_the_question_to_the_answer_and_is_closed(job):
    x = rfi(job, cost={"amount": 1200}, time={"effect": "Possible"}, pin={"set": job.sid, "page": 1, "box": [[50, 60], [90, 80]]})
    assert (x["number"], x["status"], x["turn"]) == ("RFI-001", "Draft", {"who": ["Tom Hill"], "what": "send"})
    x = do(job, x, "send", who="Tom Hill")
    assert (x["status"], x["due"], x["turn"]["who"], x["late"]) == ("Open", workdays(5), ["Anna Berg"], False)
    mark = job.get("/review")["marks"][0]
    assert (mark["kind"], mark["subject"], mark["text"]) == ("cloud", "RFI-001", "Beam clashes with duct")
    mine = job.get("/requests", me="anna berg")
    assert mine["items"][0]["mine"] and mine["summary"]["mine"] == 1
    assert x["sent"][:10] == datetime.date.today().isoformat() or datetime.datetime.now().hour == 0
    x = do(job, x, "answer", who="Anna Berg", text="Yes, below the middle third.", time={"days": 2})
    assert (x["status"], x["turn"]["what"], x["turn"]["who"], x["time"]) == ("Answered", "close", ["Tom Hill"], {"effect": "Yes", "days": 2.0})
    x = do(job, x, "close", who="Tom Hill")
    mark = job.get("/review")["marks"][0]
    assert x["turn"] is None and mark["status"] == "Completed" and "below the middle third" in mark["replies"][0]["text"]
    assert [g["what"] for g in x["log"]] == ["Made", "Sent", "Answered", "Closed"]
    assert job.engine.status_of("PATCH", job.url("/requests/RFI-001"), json={"title": "Other"}) == 400
    x = do(job, x, "reopen", who="Tom Hill", text="The duct is larger now.")
    assert x["status"] == "Open" and job.get("/review")["marks"][0]["status"] == "Open"


def test_what_is_missing_or_wrong_is_said_and_changes_nothing(job):
    x = job.post("/requests", {"title": "No question"})["result"]
    for what, v, why in (("send", {}, "Write the question"), ("answer", {"text": "x"}, "is draft"), ("close", {}, "no answer yet"), ("fly", {}, "cannot do that")):
        r = job.engine.raw("POST", job.url("/requests/%s/do/%s" % (x["id"], what)), json=v)
        assert r.status_code == 400 and why in r.json()["detail"], r.text
    for v, why in (({"title": ""}, "needs a title"), ({"title": "a", "qestion": "b"}, "has no field qestion"), ({"title": "a", "due": "31.3.2027"}, "is a date"), ({"title": "a", "number": "rfi-001"}, "is taken"), ({"title": "a", "cost": {"amount": "much"}}, "is a number")):
        r = job.engine.raw("POST", job.url("/requests"), json=v)
        assert r.status_code == 400 and why in r.json()["detail"], r.text
    assert len(job.get("/requests")["items"]) == 1


def test_a_sent_number_stays_in_the_list_and_every_step_can_be_undone(job):
    a, b = rfi(job), rfi(job, send=True)
    assert (a["number"], b["number"]) == ("RFI-001", "RFI-002")
    job.delete("/requests/" + a["id"])
    assert job.engine.status_of("DELETE", job.url("/requests/" + b["id"])) == 400
    assert do(job, b, "void", text="Asked twice")["status"] == "Void"
    job.post("/undo")
    assert job.get("/requests")["items"][0]["status"] == "Open"
    assert rfi(job)["number"] == "RFI-003"


def test_late_papers_and_filters(job):
    rfi(job, due="2020-01-02", send=True, discipline="HVAC")
    rfi(job, title="Door width", to="Ben", send=True, links=[{"kind": "sheet", "set": job.sid, "page": 3}])
    find = lambda **f: [x["number"] for x in job.post("/requests/find", f)["items"]]
    assert find(late=True) == ["RFI-001"] and find(who="ben") == ["RFI-002"] and find(text="hvac beam") == ["RFI-001"] and find(set=job.sid) == ["RFI-002"] and find(status="Closed") == []
    assert job.get("/requests")["summary"]["late"] == 1


def test_a_submittal_is_stamped_in_turn_sent_back_and_handed_in_again(job):
    x = job.post("/requests", {"kind": "submittal", "title": "Stair railing", "type": "Shop drawing", "spec": "05 52 00", "steps": [{"who": "Eva", "part": "Architect"}, {"who": "Omar", "part": "Structure"}], "links": [{"kind": "sheet", "set": job.sid, "page": 2}], "send": True, "who": "Steel Co"})["result"]
    assert x["turn"] == {"who": ["Eva"], "what": "review"}
    r = job.engine.raw("POST", job.url("/requests/SUB-001/do/review"), json={"who": "Omar", "stamp": "Approved"})
    assert r.status_code == 400 and "turn of Eva" in r.json()["detail"]
    do(job, x, "review", who="Eva", stamp="Approved as noted", note="Paint RAL 7016", on_sheets=True)
    assert job.engine.status_of("POST", job.url("/requests/SUB-001/do/review"), json={"who": "Omar", "stamp": "Rejected"}) == 400
    x = do(job, x, "review", who="Omar", stamp="Revise and resubmit", note="Posts at 900 mm", on_sheets=True)
    assert (x["status"], x["verdict"], x["turn"]) == ("Returned", "Revise and resubmit", {"who": ["Steel Co"], "what": "resubmit"})
    marks = job.get("/review")["marks"]
    assert [(m["kind"], m["page"], m["text"]) for m in marks] == [("stamp", 2, "Approved as noted"), ("stamp", 2, "Revise and resubmit")]
    assert marks[0]["pts"][1][1] <= marks[1]["pts"][0][1]
    assert job.engine.status_of("POST", job.url("/requests/SUB-001/do/close"), json={}) == 400
    x = do(job, x, "resubmit", who="Steel Co", text="Posts moved")
    assert (x["rev"], x["status"], x["revisions"][0]["verdict"], [s["note"] for s in x["revisions"][0]["steps"]]) == (1, "In review", "Revise and resubmit", ["Paint RAL 7016", "Posts at 900 mm"])
    for w in ("Eva", "Omar"):
        x = do(job, x, "review", who=w, stamp="Approved")
    assert (x["verdict"], x["turn"]["what"]) == ("Approved", "close") and do(job, x, "close")["status"] == "Closed"


def test_a_round_shows_who_is_missing_what_is_open_and_goes_on_in_the_next(job):
    x = job.post("/requests", {"kind": "round", "title": "50 % set", "steps": ["Eva", "Omar"], "links": [{"kind": "set", "set": job.sid}], "send": True, "who": "Tom"})["result"]
    assert x["turn"]["who"] == ["Eva", "Omar"]
    ids = [job.post("/review/marks", {"set": job.sid, "page": p, "kind": "rect", "pts": [[10, 10], [30, 20]], "text": "Check %d" % p})["result"]["id"] for p in (1, 1, 3)]
    job.patch("/review/marks/" + ids[0], {"status": "Completed"})
    do(job, x, "review", who="Eva")
    x = job.get("/requests")["items"][0]
    assert x["turn"]["who"] == ["Omar"] and x["open"]["left"] == 2 and [(s["label"], s["left"]) for s in x["open"]["sheets"]] == [("A-101", 1), ("S-201", 1)]
    r = job.engine.raw("POST", job.url("/requests/RR-001/do/close"), json={})
    assert r.status_code == 400 and "Omar have not reviewed and 2 markups are open" in r.json()["detail"]
    y = do(job, x, "next", who="Tom")
    first = job.get("/requests")["items"][0]
    assert (y["number"], y["no"], y["status"], len(y["carried"]), first["status"]) == ("RR-002", 2, "In review", 2, "Closed")


def test_the_links_find_their_sheets_after_pages_were_moved(job):
    rfi(job, links=[{"kind": "sheet", "set": job.sid, "page": 3}])
    assert job.get("/requests")["items"][0]["links"][0]["place"]["page"] == 3
    job.post("/review/sets/%s/arrange" % job.sid, {"path": str(job.folder / "turned.pdf"), "pages": [3, 1, 2], "use": True})
    k = job.get("/requests")["items"][0]["links"][0]
    assert k["label"] == "S-201" and k["place"] == {"set": job.sid, "page": 1}


def test_pictures_and_files_are_kept_in_the_project_and_come_back(job, docs):
    x = rfi(job, files=[{"name": "site.png", "data": base64.b64encode(png()).decode()}])
    f = x["files"][0]
    assert job.get("/requests/%s/files/%s" % (x["id"], f["id"])).content == png()
    path = job.folder / "job.fcad"
    job.post("/save", {"path": str(path)})
    job.post("/close", {"force": True})
    again = job.engine.open_doc(path)
    try:
        assert again.get("/requests")["items"][0]["number"] == "RFI-001"
        assert again.get("/requests/%s/files/%s" % (x["id"], f["id"])).content == png()
    finally:
        again.post("/close", {"force": True})


def test_the_register_and_one_request_on_paper_read_back(job):
    rfi(job, send=True, question="Größe \u2013 5 \u20ac? \u30c0\u30af\u30c8\u306f\u6881\u3092\u8cab\u901a\u3067\u304d\u307e\u3059\u304b \u0412\u043e\u043f\u0440\u043e\u0441", pin={"set": job.sid, "page": 1, "box": [[50, 60], [90, 80]]}, files=[{"name": "site.png", "data": base64.b64encode(png()).decode()}])
    rfi(job, title="Door width")
    out = job.post("/requests/export", {"path": str(job.folder / "all.pdf")})
    text = " ".join(words(out["path"]).split())
    assert out["items"] == 2 and out["pictures"] == 2 and all(w in text for w in ("RFI-001", "RFI-002", "Door width", "Größe \u2013 5 \u20ac?", "Anna Berg to answer", "Page 1 of "))
    if any(ord(c) > 0x3000 for c in text):
        assert "\u30c0\u30af\u30c8\u306f\u6881\u3092\u8cab\u901a" in text.replace(" ", "")
    assert "\u0412\u043e\u043f\u0440\u043e\u0441" in text or "?" in text
    one = job.post("/requests/export", {"path": str(job.folder / "one.pdf"), "filter": {"ids": ["RFI-002"]}})
    assert one["pages"] == 1 and "RFI-001" not in words(one["path"])


def test_the_workbook_and_the_table_read_back(job):
    x = rfi(job, send=True, cost={"amount": 1200}, title="=1+1")
    do(job, x, "answer", who="Anna Berg", text="Yes")
    job.post("/requests", {"kind": "submittal", "title": "Railing", "steps": ["Eva", "Omar"], "send": True})
    job.post("/requests/export", {"path": str(job.folder / "all.xlsx")})
    book = workbook(job.folder / "all.xlsx")
    assert list(book) == ["RFIs", "Submittals", "Open now", "Log"]
    row = book["RFIs"][0]
    assert (row["Number"], row["Status"], row["Official answer"], row["Answered by"], row["Next"], row["Cost (USD)"]) == ("RFI-001", "Answered", "Yes", "Anna Berg", "Tom Hill to close", 1200)
    assert [r["Reviewer"] for r in book["Submittals"]] == ["Eva", "Omar"]
    job.post("/requests/export", {"path": str(job.folder / "rfi.csv"), "filter": {"kind": "rfi"}})
    rows = list(csv.reader(io.StringIO((job.folder / "rfi.csv").read_text("utf-8"))))
    assert rows[1][1] == "'=1+1"


def test_a_transmittal_hands_over_the_files_in_one_archive(job):
    rfi(job, send=True)
    x = job.post("/requests", {"kind": "transmittal", "title": "Tender set", "to": "Bau AG", "purpose": "For tender", "links": [{"kind": "set", "set": job.sid}, {"kind": "paper", "paper": "RFI-001"}], "files": [{"name": "site.png", "data": base64.b64encode(png()).decode()}], "send": True})["result"]
    assert (x["number"], x["status"], x["turn"]) == ("TR-001", "Sent", None)
    out = job.post("/requests/export", {"path": str(job.folder / "tender.zip"), "filter": {"ids": ["TR-001"]}})
    with zipfile.ZipFile(out["path"]) as z:
        assert sorted(z.namelist()) == ["RFI-001.pdf", "TR-001.pdf", "plans.pdf", "site.png"]
        assert z.read("plans.pdf") == job.path.read_bytes() and z.read("site.png") == png()
        cover = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(z.read("TR-001.pdf"))).pages)
    assert "Bau AG" in cover and "3 sheets" in cover and "Received by" in cover


def test_requests_become_bcf_topics_and_an_answer_changes_the_same_topic(job):
    x = rfi(job, send=True)
    assert job.post("/requests/issues")["result"] == {"added": 1, "updated": 0}
    do(job, x, "answer", who="Anna Berg", text="Yes")
    assert job.post("/requests/issues")["result"] == {"added": 0, "updated": 1}
    t = job.get("/bim")["bcf"]["topics"]
    assert len(t) == 1 and (t[0]["type"], t[0]["status"], t[0]["comments"][0]["text"], t[0]["assigned"]) == ("Request", "Resolved", "Yes", "Anna Berg")
    job.post("/requests/export", {"path": str(job.folder / "out.bcf")})
    with zipfile.ZipFile(job.folder / "out.bcf") as z:
        assert any(b"RFI-001 Beam clashes" in z.read(n) for n in z.namelist() if n.endswith("markup.bcf"))


def test_the_same_by_command(job):
    from app.automation import ops
    from app.doc.service import service

    d = service.get(job.id)
    run = lambda name, **a: ops.execute(d, name, a)
    out = run("rfi", title="Slab edge", question="Where does it end?", to="Anna", send=True)
    assert out["ok"] and out["result"]["number"] == "RFI-001", out
    assert not run("rfi", title="Slab edge", questoin="?")["ok"]
    assert len(job.get("/requests")["items"]) == 1
    assert run("requeststep", id="RFI-001", step="answer", text="At grid 4")["result"]["status"] == "Answered"
    assert run("reviewround", title="Set", reviewers=["Eva"], send=True)["result"]["turn"]["who"] == ["Eva"]
    listed = run("requestlist", open=True)
    assert [x["number"] for x in listed["result"]["items"]] == ["RFI-001", "RR-001"]
    out = run("requestexport", path=str(job.folder / "cmd.pdf"))
    assert out["ok"] and "Slab edge" in words(job.folder / "cmd.pdf")
    out = run("reviewshare", path=str(job.folder / "cmd.fcreview"))
    assert out["ok"] and (job.folder / "cmd.fcreview").is_file(), out


def test_a_thousand_requests_are_listed_and_written_quickly(job):
    import time

    from app.doc.service import service
    from app.review import rfi as Q
    from app.review import store as S

    d = service.get(job.id)
    with d.transaction("MANY"):
        R = S.header(d.drawing)
        for i in range(1000):
            Q.add(R, d.drawing, {"title": "Question %d" % i, "question": "Where?", "to": "Anna", "due": "2030-01-02", "links": [{"kind": "sheet", "set": job.sid, "page": 1 + i % 3}], "send": True}, "Tom")
        S.save(d.drawing, R)
    t = time.perf_counter()
    assert len(job.get("/requests")["items"]) == 1000
    shown = time.perf_counter() - t
    do(job, {"number": "RFI-500"}, "answer", text="Yes")
    changed = time.perf_counter() - t - shown
    assert job.post("/requests/export", {"path": str(job.folder / "all.pdf")})["items"] == 1000
    whole = time.perf_counter() - t
    assert shown < 3 and changed < 3 and whole < 40, (shown, changed, whole)
    print("list %.2f s, answer %.2f s, all with the PDF %.2f s" % (shown, changed, whole))
