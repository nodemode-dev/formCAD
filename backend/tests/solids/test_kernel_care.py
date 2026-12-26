import hashlib
import io
import tarfile
import threading
import time

import pytest

from app.services import fetch
from app.services import kernel as service
from tests.solids import kit

FILES = {"README.md": b"a kernel for a test\n", service.EXE: b"not a program\n"}


@pytest.fixture()
def empty(tmp_path, monkeypatch, engine):
    """The engine with an empty folder for kernels and no other build in reach."""
    service.stop()
    root = tmp_path / "kernel"
    monkeypatch.delenv("FORMCAD_KERNEL", raising=False)
    monkeypatch.setattr(service, "kernel_root", lambda: root)
    monkeypatch.setattr(service, "script_command", lambda script: None)
    for name, value in (("_found", None), ("_failed_at", 0.0), ("_message", "No kernel is installed.")):
        monkeypatch.setattr(service, name, value)
    before = dict(service._install)
    service._install.update(installing=False, progress=0.0, message="")
    yield root
    service.stop()
    service._install.update(before)


def bundle(tmp_path):
    archive = tmp_path / "k.tar.gz"
    target, folder = service.triple(), "occt-lgpl-9.9.9-%s" % service.triple()
    with tarfile.open(archive, "w:gz") as out:
        for rel, data in FILES.items():
            info = tarfile.TarInfo("%s/%s" % (folder, rel))
            info.size = len(data)
            out.addfile(info, io.BytesIO(data))
    return archive, {"release": "9.9.9", "url": "https://example.invalid/{release}", "folder": "occt-lgpl-{release}-{triple}",
                     "files": [{"triple": target, "path": rel, "sha256": hashlib.sha256(data).hexdigest()} for rel, data in FILES.items()]}


@pytest.mark.kernel
def test_drawing_in_2d_starts_no_kernel_and_the_first_solid_does(engine, tmp_path, monkeypatch):
    service.stop()
    monkeypatch.setitem(service._install, "message", "")
    doc = engine.new_doc()
    try:
        doc.type("LINE", "0,0", "100,0", "")
        path = str(tmp_path / "flat.fcad")
        doc.post("/save", {"path": path})
        engine.raw("POST", doc.url("/close"), json={"force": True})
        doc = engine.open_doc(path)
        kernel = engine.get("/api/capabilities")["kernel"]
        said = engine.get("/api/kernel/status")
        assert service._worker is None
        assert kernel["available"] and said["available"] and not said["running"]
        assert "starts when it is first needed" in said["message"]
        kit.metric(doc)
        kit.box(doc, 10, 20, 30)
        assert service._worker is not None and engine.get("/api/kernel/status")["running"]
        assert kit.volume(doc) == pytest.approx(6000.0)
    finally:
        engine.raw("POST", doc.url("/close"), json={"force": True})


def test_a_download_can_be_cancelled_and_leaves_nothing(empty, engine, tmp_path, monkeypatch):
    _archive, rec = bundle(tmp_path)
    monkeypatch.setattr(service, "record", lambda: rec)
    going = threading.Event()

    def slow(url, target, cap, progress, too_large, partial=None):
        partial.write_bytes(b"x" * 1000)
        for done in range(1, 2000):
            progress(done, 2000)
            going.set()
            time.sleep(0.01)
        raise AssertionError("the download was not stopped")

    monkeypatch.setattr(fetch, "download", slow)
    (empty / ".p-left").mkdir(parents=True)
    first = engine.post("/api/kernel/install")
    assert first["installing"] and first["downloadMb"] >= 0
    assert going.wait(10)
    engine.post("/api/kernel/install/cancel")
    deadline = time.monotonic() + 10
    while engine.get("/api/kernel/status")["installing"] and time.monotonic() < deadline:
        time.sleep(0.02)
    said = engine.get("/api/kernel/status")
    assert not said["installing"] and not said["available"] and "cancelled" in said["message"]
    assert list(empty.iterdir()) == []


def test_an_installed_kernel_is_named_offered_an_update_and_removed(empty, engine, tmp_path, monkeypatch):
    _archive, rec = bundle(tmp_path)
    monkeypatch.setattr(service, "record", lambda: rec)
    old = empty / "8.0.1"
    old.mkdir(parents=True)
    (old / service.EXE).write_bytes(b"\0" * 2_000_000)
    said = engine.get("/api/kernel/status")
    assert said["available"] and said["removable"] and said["version"] == "8.0.1" and said["newer"] == "9.9.9"
    gone = engine.post("/api/kernel/remove")
    assert not gone["available"] and not gone["removable"] and "2 MB" in gone["message"]
    assert list(empty.iterdir()) == []
    assert engine.status_of("POST", "/api/kernel/remove", json={}) == 409


def test_a_build_that_does_not_start_says_so_and_can_be_installed_again(empty, engine):
    from app.solid import work

    broken = empty / "8.0.1"
    broken.mkdir(parents=True)
    (broken / service.EXE).write_bytes(b"not a program")
    (broken / service.EXE).chmod(0o755)
    assert engine.get("/api/kernel/status")["available"]
    with pytest.raises(work.SolidError):
        work.reset_if_restarted()
    said = engine.get("/api/kernel/status")
    assert not said["available"] and said["message"] and "first needed" not in said["message"]


def test_a_heavy_file_gets_more_time_than_a_small_one(tmp_path):
    path = tmp_path / "a.step"
    path.write_bytes(b"x" * 100)
    assert service.patience_for("xde_read", {"path": str(path)}, 300.0) == 300.0
    with path.open("r+b") as fh:
        fh.truncate(39_000_000)
    assert 900 < service.patience_for("xde_read", {"path": str(path)}, 300.0) <= 1800
    assert service.patience_for("boolean", {"path": str(path)}, 300.0) == 300.0
