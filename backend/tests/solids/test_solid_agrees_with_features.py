import threading
import time

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def kill_worker(kernel):
    pid = kernel._worker.process
    pid.kill()
    pid.wait(timeout=10)


def height(doc, fid, value):
    out = doc.patch("/part/features/%s" % fid, {"params": {"depth1": value}})
    assert out["state"]["status"] == "ok"


def saved_volume(engine, doc, path):
    doc.save(str(path))
    engine.raw("POST", doc.url("/close"), json={"force": True})
    again = engine.open_doc(path)
    try:
        return kit.volume(again)
    finally:
        engine.raw("POST", again.url("/close"), json={"force": True})


def test_the_first_change_after_the_worker_died_reaches_the_solid_and_the_file(doc, engine, kernel, tmp_path):
    kit.metric(doc)
    fid = kit.box(doc, 60, 40, 20)
    kill_worker(kernel)
    height(doc, fid, 35)
    assert kit.volume(doc) == pytest.approx(60 * 40 * 35, rel=1e-9)
    assert saved_volume(engine, doc, tmp_path / "part.fcad") == pytest.approx(60 * 40 * 35, rel=1e-9)


def test_every_body_and_side_piece_follows_after_the_worker_died(doc, kernel):
    kit.metric(doc)
    first = kit.box(doc, 60, 40, 20)
    doc.command("weldframe", lines=[[[200, 0, 0], [200, 0, 500]]], profile={"shape": "rect_tube", "w": 40, "h": 40, "t": 3})
    frame = kit.tree(doc)["features"][-1]["id"]
    kill_worker(kernel)
    doc.patch("/part/features/%s" % frame, {"params": {"members": [{"a": [200, 0, 0], "b": [200, 0, 300], "profile": {"shape": "rect_tube", "w": 40, "h": 40, "t": 3}}]}})
    kill_worker(kernel)
    height(doc, first, 30)
    assert sorted(b["volume"] for b in kit.mass(doc)["bodies"]) == pytest.approx(sorted([(1600 - 34 * 34) * 300, 72000]), rel=1e-6)


def test_the_first_change_after_stop_reaches_the_solid(doc, engine, kernel):
    from app.doc.service import service

    kit.metric(doc)
    fid = kit.box(doc, 60, 40, 20)
    live = service.get(doc.id)
    before = kernel.serial()
    ended = []

    def busy():
        try:
            with live.lock, live.transaction("FILLET"):
                while True:
                    kernel.call("hello", {}, 10.0)
        except Exception as err:
            ended.append(str(err))

    work = threading.Thread(target=busy, daemon=True)
    work.start()
    limit = time.monotonic() + 30
    while not ended and time.monotonic() < limit:
        engine.post("/api/busy/%s/stop" % doc.id)
        work.join(0.05)
    assert ended
    if kernel.serial() == before:
        kill_worker(kernel)
    height(doc, fid, 35)
    assert kit.volume(doc) == pytest.approx(60 * 40 * 35, rel=1e-9)


def test_a_change_that_is_undone_and_made_again_reaches_the_solid(doc):
    kit.metric(doc)
    fid = kit.box(doc, 60, 40, 20)
    height(doc, fid, 35)
    doc.type("UNDO", "1")
    assert kit.volume(doc) == pytest.approx(48000, rel=1e-9)
    height(doc, fid, 35)
    assert kit.volume(doc) == pytest.approx(84000, rel=1e-9)


def test_a_file_whose_solid_was_saved_at_its_old_size_is_put_right_at_opening(doc, engine, tmp_path):
    from app.doc.service import service
    from app.part import store

    kit.metric(doc)
    fid = kit.box(doc, 60, 40, 20)
    kit.sketch(doc, "XY", ("POINT", "10,10"), offset=20)
    hole = kit.add(doc, "hole", {"diameter": 6, "end": "through"}, {"sketch": {"id": kit.tree(doc)["features"][-1]["id"]}})["id"]
    inner = service.get(doc.id)
    d = inner.drawing
    body = d.get(store.tree(d)["body"])
    old = (body.blob, dict(body.summary), list(body.extent or []))
    doc.patch("/part/features/%s" % hole, {"params": {"diameter": 9}})
    with inner.lock, inner.transaction("FAULT"):
        b = d.modify(body.handle)
        b.blob, b.summary, b.extent = old
        t = store.tree(d)
        t["built"] = t["built"].partition(".")[0]
        store.save_tree(d, t)
    path = tmp_path / "faulty.fcad"
    doc.save(str(path))
    engine.raw("POST", doc.url("/close"), json={"force": True})
    again = engine.open_doc(path)
    try:
        assert kit.tree(again)["features"][0]["type"] == "sketch"
        assert kit.volume(again) == pytest.approx(48000 - 3.141592653589793 * 4.5 ** 2 * 20, rel=1e-6)
        assert kit.feature(again, fid)["state"]["status"] == "ok"
    finally:
        engine.raw("POST", again.url("/close"), json={"force": True})


def test_opening_a_sound_file_changes_nothing(doc, engine, tmp_path):
    kit.metric(doc)
    kit.box(doc, 60, 40, 20)
    path = tmp_path / "sound.fcad"
    doc.save(str(path))
    engine.raw("POST", doc.url("/close"), json={"force": True})
    again = engine.open_doc(path)
    try:
        before = again.state()["rev"]
        kit.tree(again)
        assert again.state()["rev"] == before
        assert not again.get("")["dirty"]
    finally:
        engine.raw("POST", again.url("/close"), json={"force": True})


def test_a_sound_file_of_an_older_version_is_measured_and_left_as_it_is(doc, engine, tmp_path):
    from app.doc.service import service
    from app.part import store

    kit.metric(doc)
    kit.box(doc, 60, 40, 20)
    live = service.get(doc.id)
    with live.lock, live.transaction("OLDER"):
        t = store.tree(live.drawing)
        t["built"] = t["built"].partition(".")[0]
        store.save_tree(live.drawing, t)
    path = tmp_path / "older.fcad"
    doc.save(str(path))
    engine.raw("POST", doc.url("/close"), json={"force": True})
    again = engine.open_doc(path)
    try:
        before = again.state()["rev"]
        kit.tree(again)
        assert again.state()["rev"] == before
    finally:
        engine.raw("POST", again.url("/close"), json={"force": True})


def test_a_configuration_and_a_named_size_reach_the_solid_after_the_worker_died(doc, kernel):
    kit.metric(doc)
    doc.post("/parameters", {"name": "h", "expr": "20"})
    kit.extrude(doc, kit.rectangle(doc, 0, 0, 60, 40), "h")
    doc.post("/configs", {"name": "Tall", "values": {"h": "35"}})
    kill_worker(kernel)
    doc.post("/configs/Tall/activate")
    assert kit.volume(doc) == pytest.approx(84000, rel=1e-9)
    kill_worker(kernel)
    doc.put("/parameters/h", {"expr": "50"})
    assert kit.volume(doc) == pytest.approx(120000, rel=1e-9)


def test_a_loose_solid_that_is_pulled_reaches_its_new_size_after_the_worker_died(doc, kernel):
    kit.metric(doc)
    doc.type("BOX", "0,0,0", "60,40,0", "20")
    body = kit.bodies(doc)[0]["handle"]
    top = next(f for f in range(1, 7) if doc.engine.raw("GET", doc.url("/direct/face/%d/%d" % (body, f))).json().get("normal", [0, 0, 0])[2] > 0.9)
    doc.command("presspull", body=body, face=top, distance=5)
    assert not doc.error(), doc.error()
    was = kit.volume(doc)
    kill_worker(kernel)
    fid = kit.tree(doc)["features"][-1]["id"]
    doc.patch("/part/features/%s" % fid, {"params": {"distance": 15}})
    assert (was, kit.volume(doc)) == pytest.approx((60000, 84000), rel=1e-9)
