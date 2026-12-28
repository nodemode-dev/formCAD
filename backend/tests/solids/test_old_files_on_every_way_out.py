import re
import shutil

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel
RIGHT, WRONG = 60 * 40 * 50.0, 60 * 40 * 25.0


@pytest.fixture(scope="module")
def stale(engine, tmp_path_factory):
    return old_file(engine, tmp_path_factory.mktemp("stale") / "stale.fcad")


def old_file(engine, path, more=lambda doc: None):
    """A file as 0.86.0 could leave it: the feature says 50, the solid is still 25 high, and nothing marks it."""
    from app.doc.service import service
    from app.part import store

    doc = kit.metric(engine.new_doc("", "part"))
    fid = kit.box(doc, 60, 40, 25)
    live = service.get(doc.id)
    d = live.drawing
    body = d.get(store.tree(d)["body"])
    old = body.blob, dict(body.summary), body.extent
    doc.patch("/part/features/%s" % fid, {"params": {"depth1": 50}})
    more(doc)
    with live.lock, live.transaction("FAULT"):
        b = d.modify(body.handle)
        b.blob, b.summary, b.extent = old
        t = store.tree(d)
        t["built"] = t["built"].partition(".")[0]
        store.save_tree(d, t)
    doc.save(str(path))
    engine.raw("POST", doc.url("/close"), json={"force": True})
    return path


@pytest.fixture()
def opened(engine, stale, tmp_path):
    path = tmp_path / "old.fcad"
    shutil.copy(stale, path)
    reply = engine.post("/api/docs/open", {"path": str(path)})
    from tests.support.engine import Doc

    doc = Doc(engine, reply)
    doc.reply, doc.path = reply, path
    yield doc
    engine.raw("POST", doc.url("/close"), json={"force": True})


def mesh_volume(path):
    import numpy as np
    import trimesh

    got = trimesh.load(str(path), force="mesh")
    return abs(float(np.asarray(got.volume)))


def test_the_mass_is_right_at_once_the_answer_says_so_and_the_file_asks_to_be_saved(opened):
    assert "built again" in opened.reply["notice"] and opened.reply["dirty"]
    assert kit.volume(opened) == pytest.approx(RIGHT, rel=1e-9)
    assert "notice" not in opened.get("")
    opened.save(str(opened.path))
    engine = opened.engine
    engine.raw("POST", opened.url("/close"), json={"force": True})
    again = engine.post("/api/docs/open", {"path": str(opened.path)})
    assert "notice" not in again and not again["dirty"]
    engine.raw("POST", "/api/docs/%s/close" % again["id"], json={"force": True})


def stl_volume(path):
    import struct

    raw = path.read_bytes()
    count = struct.unpack_from("<I", raw, 80)[0]
    assert len(raw) == 84 + 50 * count
    total = 0.0
    for i in range(count):
        a, b, c = (struct.unpack_from("<3f", raw, 84 + 50 * i + 12 + 12 * k) for k in range(3))
        total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
    return abs(total)


def heights(path):
    """Every height in a text DXF: the third coordinate of its points."""
    rows = path.read_text(errors="replace").split("\n")
    return [float(v) for code, v in zip(rows[0::2], rows[1::2]) if re.fullmatch(r"\s*3[01]\s*", code)]


def test_step_and_stl_written_as_the_first_thing_hold_the_right_solid(opened, engine, tmp_path):
    for name in ("a.stl", "a.step", "a.3mf"):
        opened.post("/automation/export", {"path": str(tmp_path / name)})
    assert stl_volume(tmp_path / "a.stl") == pytest.approx(RIGHT, rel=1e-6)
    step = engine.open_doc(tmp_path / "a.step")
    try:
        assert kit.volume(step) == pytest.approx(RIGHT, rel=1e-6)
    finally:
        engine.raw("POST", step.url("/close"), json={"force": True})
    import zipfile

    model = next(zipfile.ZipFile(tmp_path / "a.3mf").read(n).decode() for n in zipfile.ZipFile(tmp_path / "a.3mf").namelist() if n.endswith(".model"))
    assert max(float(z) for z in re.findall(r'<vertex[^>]* z="([-\d.eE+]+)"', model)) - min(float(z) for z in re.findall(r'<vertex[^>]* z="([-\d.eE+]+)"', model)) == pytest.approx(50, abs=1e-4)


def test_dxf_written_as_the_first_thing_holds_the_right_solid(opened, tmp_path):
    opened.post("/interchange/export", {"path": str(tmp_path / "a.dxf")})
    assert 50.0 in [round(z, 4) for z in heights(tmp_path / "a.dxf")]


def test_a_view_placed_as_the_first_thing_is_as_high_as_the_part(opened):
    made = opened.post("/drawviews", {"type": "base", "layout": "Layout1", "direction": "front", "scale": "1:1", "position": [120, 100]})
    row = next(v for v in opened.get("/drawviews")["views"] if v["handle"] == made["handle"])
    assert row["bounds"][3] - row["bounds"][1] == pytest.approx(50, abs=1e-3)


def test_the_stock_for_a_toolpath_set_up_as_the_first_thing_is_as_high_as_the_part(opened):
    setup = opened.post("/cam/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 0, 0], "slot": 1}, "stock": {"kind": "from_model"}, "safe": {"clearance": 15, "retract": 5, "feed": 2}})["id"]
    from app.cam import model
    from app.doc.service import service

    live = service.get(opened.id)
    box = model.stock_box(live, model.get_setup(live.drawing, setup))
    assert box["max"][2] - box["min"][2] == pytest.approx(50, abs=1e-6)


def test_an_assembly_and_a_view_of_the_file_get_the_right_solid_without_opening_it(engine, stale, tmp_path):
    from tests.assembly.helpers import flat, pose

    path = tmp_path / "old.fcad"
    shutil.copy(stale, path)
    top = kit.metric(engine.new_doc("", "assembly"))
    try:
        top.post("/assembly/components", {"path": str(path), "transform": flat(pose(None, (0, 0, 0))), "fixed": True})
        top.post("/automation/export", {"path": str(tmp_path / "asm.stl")})
        assert stl_volume(tmp_path / "asm.stl") == pytest.approx(RIGHT, rel=1e-6)
    finally:
        engine.raw("POST", top.url("/close"), json={"force": True})
    from app.doc import container

    assert path.read_bytes() == stale.read_bytes()
    assert container.load(str(path))[0].mended


@pytest.mark.parametrize("ending", ["stl", "step"])
def test_the_export_window_and_a_print_as_the_first_thing_use_the_right_solid(opened, engine, tmp_path, ending):
    opened.post("/interchange/export", {"path": str(tmp_path / ("w." + ending))})
    if ending == "stl":
        assert stl_volume(tmp_path / "w.stl") == pytest.approx(RIGHT, rel=1e-6)
        return
    again = engine.open_doc(tmp_path / "w.step")
    assert kit.volume(again) == pytest.approx(RIGHT, rel=1e-6)
    engine.raw("POST", again.url("/close"), json={"force": True})


def test_the_window_is_told_once_with_its_feature_list(opened):
    assert "built again" in opened.get("/part")["notice"]
    assert "notice" not in opened.get("/part")


def test_the_command_line_and_agents_that_open_and_export_write_the_right_solid(stale, tmp_path, monkeypatch):
    from app.automation import cli

    path = tmp_path / "old.fcad"
    shutil.copy(stale, path)
    assert cli.main(["convert", str(path), str(tmp_path / "c.stl")]) == 0
    assert stl_volume(tmp_path / "c.stl") == pytest.approx(RIGHT, rel=1e-6)


def test_a_drawing_without_a_part_does_not_wake_the_kernel_or_ask_about_it(engine, tmp_path, monkeypatch):
    from app.part import fits
    from app.services import kernel

    d = engine.new_doc()
    d.type("LINE", "0,0", "30,40", "")
    d.save(str(tmp_path / "flat.fcad"))
    engine.raw("POST", d.url("/close"), json={"force": True})
    monkeypatch.setattr(kernel, "resolve", lambda: pytest.fail("the kernel was looked for"))
    monkeypatch.setattr(fits, "put_right", lambda *a: pytest.fail("a drawing without a part was measured"))
    from app.doc import container

    assert not getattr(container.load(str(tmp_path / "flat.fcad"))[0], "mended", "")


def test_a_file_that_0_86_0_really_wrote_with_an_old_solid_comes_out_right(engine, fixtures, tmp_path):
    path = tmp_path / "real.fcad"
    shutil.copy(fixtures / "old-solid-0.86.0.fcad", path)
    doc = engine.open_doc(path)
    try:
        doc.post("/automation/export", {"path": str(tmp_path / "r.stl")})
        assert stl_volume(tmp_path / "r.stl") == pytest.approx(120000, rel=1e-6)
    finally:
        engine.raw("POST", doc.url("/close"), json={"force": True})


def test_a_view_and_a_toolpath_that_the_old_file_holds_follow_the_solid(engine, tmp_path):
    made = {}

    def more(doc):
        made["view"] = doc.post("/drawviews", {"type": "base", "layout": "Layout1", "direction": "front", "scale": "1:1", "position": [120, 100]})["handle"]
        setup = doc.post("/cam/setups", {"machine": "mill3", "wcs": {"origin_on": "custom", "origin": [0, 0, 0], "slot": 1}, "stock": {"kind": "from_model"}, "safe": {"clearance": 15, "retract": 5, "feed": 2}})["id"]
        doc.post("/cam/tools", {"tool": {"kind": "flat", "diameter": 8, "number": 50}})
        made["op"] = doc.post("/cam/ops", {"type": "face", "setup": setup, "tool": 50, "geometry": {}, "params": {}, "feeds": {"rpm": 6000, "vf_cut": 600, "vf_plunge": 200}})["id"]
        assert doc.post("/cam/generate", {"setup": setup, "wait": True})["results"][made["op"]]["status"] == "ok"

    path = old_file(engine, tmp_path / "old.fcad", more)
    doc = engine.open_doc(path)
    try:
        row = next(v for v in doc.get("/drawviews")["views"] if v["handle"] == made["view"])
        assert row["bounds"][3] - row["bounds"][1] == pytest.approx(50, abs=1e-3)
        path = doc.get("/cam/ops/%s/toolpath" % made["op"])
        assert path["summary"]["z_min"] == pytest.approx(49.5) and path["summary"]["max"][2] == pytest.approx(65)
    finally:
        engine.raw("POST", doc.url("/close"), json={"force": True})


def test_a_file_that_could_not_be_measured_says_so(engine, stale, tmp_path, monkeypatch):
    from app.part import rebuild

    def broken(*_a, **_k):
        raise RuntimeError("the worker went away")

    path = tmp_path / "old.fcad"
    shutil.copy(stale, path)
    monkeypatch.setattr(rebuild, "rebuild", broken)
    reply = engine.post("/api/docs/open", {"path": str(path)})
    monkeypatch.undo()
    assert "could not be compared" in reply["notice"] and not reply["dirty"]
    assert "built again" in engine.get("/api/docs/%s/part" % reply["id"])["notice"], "the feature list tries again"
    engine.raw("POST", "/api/docs/%s/close" % reply["id"], json={"force": True})


def test_the_command_line_started_afresh_knows_the_features_and_writes_the_right_solid(stale, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    path = tmp_path / "old.fcad"
    shutil.copy(stale, path)
    run = subprocess.run([sys.executable, "-c", "import sys\nfrom app.automation import cli\nsys.exit(cli.main(sys.argv[1:]))", "convert", str(path), str(tmp_path / "c.stl")], cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    assert stl_volume(tmp_path / "c.stl") == pytest.approx(RIGHT, rel=1e-6)
    assert "built again" in run.stderr + run.stdout
