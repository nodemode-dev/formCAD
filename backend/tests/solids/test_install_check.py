import hashlib
import io
import json
import shutil
import sys
import tarfile
import time

import pytest

RELEASE = "9.9.9"
FILES = {
    "README.md": b"formCAD kernel test release\n",
    "LGPL-2.1.txt": b"licence text stand-in\n",
    "lib/libshapes.so": bytes(range(256)) * 8,
}


@pytest.fixture()
def release(tmp_path, monkeypatch):
    from app.services import kernel as service

    target = service.triple()
    root = tmp_path / "installed"
    monkeypatch.setattr(service, "kernel_root", lambda: root)
    monkeypatch.setitem(service._install, "message", "")
    monkeypatch.setitem(service._install, "progress", 0.0)
    monkeypatch.setitem(service._install, "installing", False)

    def make(files=FILES, record_files=FILES, extra_members=()):
        archive = tmp_path / "release.tar.gz"
        folder = "occt-lgpl-%s-%s" % (RELEASE, target)
        with tarfile.open(archive, "w:gz") as bundle:
            for rel, data in list(files.items()) + list(extra_members):
                info = tarfile.TarInfo(rel if rel.startswith("..") else "%s/%s" % (folder, rel))
                info.size = len(data)
                bundle.addfile(info, io.BytesIO(data))
        monkeypatch.setattr(service, "download", lambda url, dest: shutil.copyfile(archive, dest))
        rec = {
            "release": RELEASE,
            "url": "https://example.invalid/{release}/{triple}.tar.gz",
            "folder": "occt-lgpl-{release}-{triple}",
            "files": [{"triple": target, "path": rel, "sha256": hashlib.sha256(data).hexdigest()} for rel, data in record_files.items()],
        }
        service.run_install(rec, RELEASE, target)
        return root / RELEASE, service.status()["message"]

    return make


@pytest.mark.kernel
def test_a_release_whose_every_file_matches_the_record_is_installed(release):
    folder, message = release()
    assert message == "Kernel installed."
    assert {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()} == FILES


@pytest.mark.parametrize("case, named", [
    ("changed", "lib/libshapes.so does not match the recorded SHA-256"),
    ("missing", "LGPL-2.1.txt is missing"),
    ("unrecorded", "notes.txt is not in the shipped record"),
])
def test_a_release_with_a_changed_missing_or_unrecorded_file_is_refused_and_nothing_is_installed(release, case, named):
    files = dict(FILES)
    if case == "changed":
        files["lib/libshapes.so"] = FILES["lib/libshapes.so"][:-1] + b"\x00"
    elif case == "missing":
        del files["LGPL-2.1.txt"]
    else:
        files["notes.txt"] = b"not shipped\n"
    folder, message = release(files=files)
    assert named in message and message.endswith("Nothing was installed.")
    assert not folder.exists()


def test_a_refused_release_leaves_the_kernel_already_installed_untouched(release):
    from app.services import kernel as service

    earlier = service.kernel_root() / RELEASE
    earlier.mkdir(parents=True)
    (earlier / "README.md").write_bytes(b"the earlier good install\n")
    files = dict(FILES)
    files["README.md"] = b"tampered\n"
    folder, message = release(files=files)
    assert "README.md does not match" in message
    assert sorted(p.name for p in folder.iterdir()) == ["README.md"]
    assert (folder / "README.md").read_bytes() == b"the earlier good install\n"


def test_a_release_with_a_member_that_escapes_the_folder_is_refused(release, tmp_path):
    folder, message = release(extra_members=[("../../escaped.txt", b"outside\n")])
    assert "Nothing was installed." in message
    assert not folder.exists()
    assert not list(tmp_path.parent.rglob("escaped.txt"))


STAND_IN = """#!%s
import json, sys
for line in sys.stdin:
    ask = json.loads(line)
    print(json.dumps({"id": ask["id"], "result": {"occt": "%s"}}), flush=True)
    if ask["method"] == "shutdown":
        break
"""


@pytest.mark.skipif(sys.platform.startswith("win"), reason="the stand-in worker is a script with a first line that names its program")
def test_a_newer_kernel_is_offered_and_replaces_the_old_one_only_when_asked_and_only_when_it_runs(engine, tmp_path, monkeypatch):
    from app.services import kernel as service

    root, target = tmp_path / "kernels", service.triple()
    monkeypatch.setattr(service, "kernel_root", lambda: root)
    monkeypatch.setattr(service, "RECORD", tmp_path / "record.json")
    monkeypatch.delenv("FORMCAD_KERNEL", raising=False)
    monkeypatch.delenv("FORMCAD_KERNEL_RELEASE", raising=False)
    for key, value in (("message", ""), ("progress", 0.0), ("installing", False)):
        monkeypatch.setitem(service._install, key, value)

    def publish(release, program):
        archive = tmp_path / ("%s.tar.gz" % release)
        with tarfile.open(archive, "w:gz") as bundle:
            info = tarfile.TarInfo("k-%s/%s" % (release, service.EXE))
            info.size = len(program)
            bundle.addfile(info, io.BytesIO(program))
        files = [{"triple": target, "path": service.EXE, "sha256": hashlib.sha256(program).hexdigest()}]
        service.RECORD.write_text(json.dumps({"release": release, "url": "https://example.invalid/", "folder": "k-{release}", "files": files}), encoding="utf-8")
        monkeypatch.setattr(service, "download", lambda url, dest: shutil.copyfile(archive, dest))

    def install():
        engine.post("/api/kernel/install")
        deadline = time.monotonic() + 30.0
        while engine.get("/api/kernel/status")["installing"] and time.monotonic() < deadline:
            time.sleep(0.05)
        return engine.get("/api/kernel/status")

    old = root / "8.0.1-9" / service.EXE
    old.parent.mkdir(parents=True)
    old.write_text(STAND_IN % (sys.executable, "old"), encoding="utf-8")
    old.chmod(0o755)
    try:
        service.refresh()
        publish("8.0.1-10", b"#!/bin/sh\nexit 1\n")
        seen = engine.get("/api/kernel/status")
        assert (seen["version"], seen["newer"], seen["installing"]) == ("old", "8.0.1-10", False)
        after = install()
        assert (after["available"], after["version"], after["newer"]) == (True, "old", "8.0.1-10") and "is back" in after["message"]
        publish("8.0.1-10", (STAND_IN % (sys.executable, "new")).encode("utf-8"))
        after = install()
        assert (after["available"], after["version"], after["newer"]) == (True, "new", "")
        assert [p.name for p in root.iterdir()] == ["8.0.1-10"]
    finally:
        service.stop()
