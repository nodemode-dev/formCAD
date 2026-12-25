import io
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import threading
import time
import zipfile

import pytest

from app.core import runtime
from app.doc import autosave, container
from app.doc.autosave import AutoSaver
from app.doc.service import service
from tests.core.test_live_engine import Live


def saver():
    service.start()
    return service.saver


def live(doc):
    return service.docs[doc.id]


def written_by(pid, doc, title="", told=None, lock=None):
    """The copy an engine with that process number left in the autosave folder, with the lock it would have."""
    held = live(doc)
    inst = "%d-abc%d" % (pid, time.time_ns() % 100000)
    path = os.path.join(saver().folder(), "%s_%s_1.sv$" % (title or held.name, inst))
    data = container.encode(held.drawing, held.name, held.created, held.kind, True)
    container.atomic_write(path, autosave.with_about(data, {**autosave.about(held), **(told or {})}), 0o600)
    if lock is not None:
        with open(saver().lock_path(inst), "w") as fh:
            fh.write(lock if isinstance(lock, str) else json.dumps(lock))
    return os.path.basename(path)


def offered(engine):
    return {i["file"]: i for i in engine.get("/api/docs/recovery")["items"]}


@pytest.fixture()
def dead_pid():
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    return gone.pid


@pytest.fixture(autouse=True)
def clean_folder(engine):
    yield
    for name in list(offered(engine)):
        engine.post("/api/docs/recovery/discard", {"file": name})


def body(path):
    with zipfile.ZipFile(path) as zf:
        return json.loads(zf.read("document.json"))


def until(check, seconds=30.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = check()
        if got:
            return got
        time.sleep(0.2)
    raise AssertionError("not within %g s" % seconds)


@pytest.mark.live
def test_a_killed_engine_loses_only_seconds_and_the_next_start_offers_the_drawing_at_once_for_its_old_place(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    home = tmp_path / "House.fcad"
    folder = data / "Autosave"
    first = Live(data)
    try:
        _, doc = first.ask("POST", "/api/docs", {"name": "House"})
        type_in = lambda e, d, *lines: [e.ask("POST", "/api/docs/%s/input" % d["id"], {"text": x}) for x in lines]  # noqa: E731
        type_in(first, doc, "CIRCLE", "5,5", "2")
        assert first.ask("POST", "/api/docs/%s/save" % doc["id"], {"path": str(home)})[0] == 200
        type_in(first, doc, "LINE", "0,0", "30,40", "", "LINE", "7,7", "8,8")
        until(lambda: list(folder.glob("House_*.sv$")), 15)
    finally:
        first.kill()
    second = Live(data)
    try:
        item, = second.ask("GET", "/api/docs/recovery")[1]["items"]
        assert (item["title"], item["path"], item["changed"], item["damaged"]) == ("House", str(home), False, False)
        status, back = second.ask("POST", "/api/docs/recovery/open", {"file": item["file"]})
        assert status == 200 and back["dirty"] is True and back["path"] == str(home) and back["recovery_notes"] == []
        assert second.ask("GET", "/api/docs/recovery")[1]["items"] == []
        assert second.ask("POST", "/api/docs/%s/save" % back["id"])[1]["dirty"] is False
        assert sorted((e["kind"], tuple(e.get("end") or e["center"])) for e in body(home)["entities"]) == [("circle", (5.0, 5.0, 0.0)), ("line", (30.0, 40.0, 0.0))]
        assert not list(folder.glob("*.sv$"))
        type_in(second, back, "CIRCLE", "50,50", "9")
        told = os.name != "nt"  # Windows ends a program without telling it, so there the copy of the last seconds counts.
        if not told:
            until(lambda: list(folder.glob("House_*.sv$")), 15)
        second.proc.send_signal(signal.SIGTERM)
        second.proc.wait(timeout=60)
        left, = folder.glob("House_*.sv$")
        assert sorted(e["radius"] for e in body(left)["entities"] if e["kind"] == "circle") == [2.0, 9.0]
        assert not told or not list(folder.glob("%d-*.lock" % second.proc.pid))
    finally:
        second.stop()


def test_copies_of_ended_engines_are_offered_and_those_of_running_ones_are_not(engine, docs, dead_pid):
    doc = docs("Plan")
    doc.type("LINE", "0,0", "30,40", "")
    running = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        here, born = platform.node(), runtime.born(running.pid)
        assert born and born == runtime.born(running.pid) != runtime.born(os.getpid())
        gone = written_by(dead_pid, doc, "gone", lock={"pid": dead_pid, "host": here, "born": "1"})
        gone_old = written_by(dead_pid, doc, "gone-old", lock=str(dead_pid))
        reused = written_by(running.pid, doc, "reused", lock={"pid": running.pid, "host": here, "born": "1"})
        in_use = written_by(running.pid, doc, "in-use", lock={"pid": running.pid, "host": here, "born": born})
        in_use_old = written_by(running.pid, doc, "in-use-old", lock=str(running.pid))
        elsewhere = written_by(dead_pid, doc, "elsewhere", lock={"pid": dead_pid, "host": here + "-other", "born": "1"})
        for inst in (in_use, in_use_old, elsewhere):
            assert engine.raw("POST", "/api/docs/recovery/open", json={"file": inst}).status_code == 404
            assert engine.post("/api/docs/recovery/discard", {"file": inst}) == {"discarded": False}
        assert set(offered(engine)) == {gone, gone_old, reused}
    finally:
        running.kill()
        running.wait()
    assert set(offered(engine)) == {gone, gone_old, reused, in_use, in_use_old}
    stale = time.time() - 3600
    os.utime(saver().lock_path(autosave.PATTERN.match(elsewhere)["inst"]), (stale, stale))
    assert elsewhere in offered(engine)


def test_the_copy_is_written_soon_after_the_last_change_and_at_the_latest_after_the_longest_wait(docs, monkeypatch):
    doc = docs("Pause")
    doc.type("LINE", "0,0", "30,40", "")
    d, s = live(doc), AutoSaver(saver().folder_fn, lambda: [live(doc)], lambda: 10)
    now = time.time()
    assert s.run_once(now) == 0 and s.run_once(now + autosave.QUIET - 0.5) == 0
    assert s.run_once(now + autosave.QUIET) == 1 and d.autosaved_state == d.state_id
    for i in range(1, 100):
        doc.type("LINE", "0,0", "%d,1" % i, "")
        if s.run_once(now + i * 2):
            break
    assert autosave.LONGEST <= i * 2 <= autosave.LONGEST + 4
    doc.type("LINE", "0,0", "5,5", "")
    s.savetime_fn = lambda: 20
    since = d.dirty_since
    assert s.run_once(since + 20 * 60 - 1) == 0 and s.run_once(since + 20 * 60) == 1
    doc.type("LINE", "0,0", "5,6", "")
    s.savetime_fn = lambda: 0
    assert s.run_once(now + 9999) == 0


def test_undoing_back_to_the_saved_state_takes_the_copy_away(docs, tmp_path):
    doc = docs("Undone")
    doc.save(tmp_path / "Undone.fcad")
    doc.type("LINE", "0,0", "30,40", "")
    s = saver()
    assert s.write(live(doc)) and os.path.isfile(live(doc).autosave_file)
    path = live(doc).autosave_file
    doc.undo()
    s.run_once()
    assert not os.path.exists(path) and live(doc).autosave_file == ""


@pytest.mark.parametrize("gently", [False, True])
def test_a_command_still_running_does_not_hold_back_the_work_before_it(docs, monkeypatch, gently):
    monkeypatch.setattr(autosave, "MANY", 0 if gently else 2000)
    doc = docs("Busy")
    doc.type("LINE", "0,0", "30,40", "", "CIRCLE", "1,1", "3")
    line, circle = doc.handles()
    doc.type("LINE", "100,100", "200,200")
    assert not doc.idle()
    held = live(doc)
    held.drawing.modify(circle).radius = 77.0
    assert saver().write(held, gently=gently)
    found = {e["handle"]: e for e in body(held.autosave_file)["entities"]}
    assert set(found) == {line, circle} and found[circle]["radius"] == 3.0
    assert len(doc.entities()) >= 2 and held.drawing.ents[circle].radius == 77.0


@pytest.mark.parametrize("name", ["assembly", "form", "leaders-tables", "blocks", "drawing-views", "mechanism"])
def test_the_stepwise_copy_holds_the_same_as_the_whole_one(engine, fixtures, tmp_path, name):
    shutil.copy(fixtures / (name + ".fcad"), tmp_path / (name + ".fcad"))
    doc = engine.open_doc(tmp_path / (name + ".fcad"))
    try:
        held = live(doc)
        with zipfile.ZipFile(io.BytesIO(autosave.encode_in_steps(held))) as steps, zipfile.ZipFile(io.BytesIO(container.encode(held.drawing, held.name, held.created, held.kind, True))) as whole:
            assert json.loads(steps.read("document.json")) == json.loads(whole.read("document.json"))
            assert {n: steps.read(n) for n in steps.namelist() if n.endswith((".brep", ".fmesh"))} == {n: whole.read(n) for n in whole.namelist() if n.endswith((".brep", ".fmesh"))}
    finally:
        doc.close()


def test_a_large_drawing_stays_usable_while_it_is_copied_and_a_change_puts_the_copy_off(docs, monkeypatch):
    monkeypatch.setattr(autosave, "MANY", 0)
    monkeypatch.setattr(autosave, "CHUNK", 1)
    monkeypatch.setattr(autosave, "BREATH", 0.02)
    monkeypatch.setattr(autosave.encode_in_steps, "__defaults__", (0.02,))
    doc = docs("Large")
    for i in range(60):
        doc.type("CIRCLE", "%d,0" % i, "2")
    done = []
    work = threading.Thread(target=lambda: done.append(saver().write(live(doc), gently=True)))
    work.start()
    time.sleep(0.15)
    began = time.monotonic()
    doc.type("CIRCLE", "0,90", "4")
    waited = time.monotonic() - began
    work.join(20)
    assert done == [False] and waited < 1.0
    assert live(doc).autosaved_state != live(doc).state_id
    assert saver().write(live(doc), gently=True)
    assert len(body(live(doc).autosave_file)["entities"]) == 61


def test_a_copy_older_than_its_file_or_of_an_open_drawing_gets_no_place_to_overwrite(engine, docs, tmp_path, dead_pid):
    doc = docs("Site")
    doc.type("LINE", "0,0", "30,40", "")
    path = tmp_path / "Site.fcad"
    doc.save(path)
    beside, after = written_by(dead_pid, doc, "one"), written_by(dead_pid, doc, "two", {"file": {"stamp": [1, 1], "hash": "x"}})
    listed = offered(engine)
    assert not listed[beside]["changed"] and listed[after]["changed"]
    for name, why in ((beside, "is open already"), (after, "was changed after")):
        back = engine.post("/api/docs/recovery/open", {"file": name})
        assert back["path"] == "" and back["dirty"] and back["name"] == "Site (recovered)" and why in back["recovery_notes"][0]
        engine.post("/api/docs/%s/close" % back["id"], {"force": True})
    assert len(body(path)["entities"]) == 1


def test_a_damaged_copy_says_so_stays_and_gives_back_what_can_be_read(engine, docs, tmp_path, dead_pid):
    doc = docs("Hurt")
    doc.type("LINE", "0,0", "30,40", "", "CIRCLE", "5,5", "2")
    folder = saver().folder()
    dead = written_by(dead_pid, doc, "dead")
    with open(os.path.join(folder, dead), "r+b") as fh:
        fh.truncate(400)
    part = written_by(dead_pid, doc, "part")
    full = os.path.join(folder, part)
    inside = body(full)
    inside["entities"][0]["owner"] = 7
    with zipfile.ZipFile(full) as zf:
        rest = {n: zf.read(n) for n in zf.namelist() if n != "document.json"}
    with zipfile.ZipFile(full, "w") as zf:
        for n, raw in {**rest, "document.json": json.dumps(inside).encode()}.items():
            zf.writestr(n, raw)
    listed = offered(engine)
    assert listed[dead]["damaged"] and listed[dead]["title"] == "dead" and not listed[part]["damaged"]
    r = engine.raw("POST", "/api/docs/recovery/open", json={"file": dead})
    assert r.status_code == 400 and "damaged" in r.json()["detail"] and dead in r.json()["detail"]
    back = engine.post("/api/docs/recovery/open", {"file": part})
    assert back["entities"] == 1 and back["dirty"] and any("could not be read" in n for n in back["recovery_notes"])
    assert {dead, part} <= set(offered(engine))
    engine.post("/api/docs/%s/close" % back["id"], {"force": True})
    assert os.path.isfile(full)


def test_a_drawing_with_a_long_name_in_another_script_gets_a_copy(engine, docs):
    name = "建築設計図面第一号棟" * 9
    doc = docs(name)
    doc.type("LINE", "0,0", "30,40", "")
    assert saver().write(live(doc))
    assert autosave.read_about(live(doc).autosave_file)["title"] == name


def test_a_recovered_drawing_loads_the_drawings_it_refers_to(engine, docs, tmp_path, dead_pid):
    part = docs("Part")
    part.type("CIRCLE", "0,0", "4")
    part.save(tmp_path / "Part.fcad")
    host = docs("Host")
    host.save(tmp_path / "Host.fcad")
    host.command("xattach", path=str(tmp_path / "Part.fcad"), point=[10, 0])
    before = [r["name"] for r in live(host).drawing.tables["blocks"].values() if isinstance(r.get("xref"), dict) and r["xref"]["status"] == "loaded"]
    assert before
    name = written_by(dead_pid, host)
    host.close()
    back = engine.post("/api/docs/recovery/open", {"file": name})
    held = service.docs[back["id"]]
    assert held.path == str(tmp_path / "Host.fcad")
    assert [r["name"] for r in held.drawing.tables["blocks"].values() if isinstance(r.get("xref"), dict) and r["xref"]["status"] == "loaded"] == before
    engine.post("/api/docs/%s/close" % back["id"], {"force": True})


def test_an_autosave_that_cannot_be_written_is_told_once(docs, monkeypatch):
    from app.doc import events

    doc = docs("Full")
    doc.type("LINE", "0,0", "30,40", "")
    heard = []
    events.subscribe(heard.append)
    try:
        monkeypatch.setattr(container, "atomic_write", lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        live(doc).dirty_since = 1.0
        s = saver()
        assert not s.write(live(doc)) and not s.write(live(doc))
        assert not s.due(live(doc), time.time() + autosave.RETRY - 5) and s.due(live(doc), time.time() + 3 * autosave.RETRY)
    finally:
        events.unsubscribe(heard.append)
        monkeypatch.undo()
    said = [m for m in heard if m.get("reason") == "autosave-failed"]
    assert len(said) == 1 and said[0]["name"] == "Full" and "No space left" in said[0]["message"]
