import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HOME = REPO / "release" / "formCAD-binaries"
LINUX, MAC = "x86_64-unknown-linux-gnu", "aarch64-apple-darwin"
sys.path[:0] = [str(REPO / "setup"), str(REPO / "release" / "sbom")]

import build_web  # noqa: E402
import pin_packages  # noqa: E402


def tool(name, *args):
    out = subprocess.run([sys.executable, "-I", str(HOME / "tools" / name), *map(str, args)], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stdout + out.stderr
    return out.stdout


def test_a_rebuild_under_a_new_number_starts_from_an_empty_record_and_names_every_library(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({**json.loads((HOME / "records" / "bim-licence.json").read_text(encoding="utf-8")), "targets": {}}), encoding="utf-8")
    recorded = []
    for release in ("0.9.0", "0.9.0-2"):
        parts = []
        for triple in (MAC, LINUX):
            stage = tmp_path / ("bim-gpl-%s-%s" % (release, triple))
            (stage / "_internal").mkdir(parents=True)
            (stage / "formcad-bim").write_text(release, encoding="utf-8")
            (stage / "_internal" / "libgmp.so.10").write_text("x", encoding="utf-8")
            (stage / "_internal" / "libnobody.so").write_text("x", encoding="utf-8")
            assert "libnobody.so" in tool("stage_notices.py", "--kind", "bim", "--stage", stage, "--release", release, "--triple", triple)
            listed = (stage / "SHARED-LIBRARIES.txt").read_text(encoding="utf-8")
            assert "GMP, 6.3.0\n  licence: LGPL-3.0-or-later" in listed and "Not matched to a work yet\n  _internal/libnobody.so" in listed
            part = tmp_path / ("%s-%s.json" % (release, triple))
            shutil.copy(recorded[-1] if recorded else empty, part)
            tool("update_record.py", "--kind", "bim", "--record", part, "--triple", triple, "--stage", stage, "--release", release)
            parts.append(part)
        whole = tmp_path / ("%s.json" % release)
        tool("merge_records.py", "--out", whole, *parts)
        recorded.append(whole)
    merged = json.loads(recorded[-1].read_text(encoding="utf-8"))
    assert merged["release"] == "0.9.0-2" and sorted(merged["targets"]) == [MAC, LINUX]
    assert all(t["archive"] == "bim-gpl-0.9.0-2-%s.tar.gz" % name for name, t in merged["targets"].items())


def test_the_parts_list_of_a_worker_has_the_licence_of_its_archive_and_of_every_part(tmp_path):
    lock = REPO / "bim" / "requirements_bim.lock"

    def parts_list(lock):
        return subprocess.run([sys.executable, "-I", str(REPO / "release" / "sbom" / "formcad_sbom.py"), "--out", str(tmp_path), "--component", "bim", "--lock", str(lock)], capture_output=True, text=True, timeout=60)

    assert parts_list(lock).returncode == 0
    made = json.loads(next(tmp_path.glob("formcad-bim-*.cdx.json")).read_text(encoding="utf-8"))
    assert made["metadata"]["component"]["licenses"] == [{"license": {"id": "GPL-3.0-or-later"}}]
    found = {c["name"]: c["licenses"] for c in made["components"]}
    assert [found[name][0]["license"]["id"] for name in ("bcf-client", "ifcdiff", "pystache")] == ["GPL-3.0-or-later", "LGPL-3.0-or-later", "MIT"]
    more = tmp_path / "more.lock"
    more.write_text(lock.read_text(encoding="utf-8") + "nobody==1.0\n", encoding="utf-8")
    silent = parts_list(more)
    assert silent.returncode == 1 and "nobody 1.0 states no licence" in silent.stdout


def test_a_licence_is_read_from_the_package_page_and_never_guessed():
    def read(name="something", **info):
        return pin_packages.licence_of(name, info)

    classifier = "License :: OSI Approved :: "
    assert read(license="Copyright (C) 2012 Somebody", classifiers=[classifier + "MIT License"]) == "MIT"
    assert read(classifiers=[classifier + "GNU Lesser General Public License v3 or later (LGPLv3+)"]) == "LGPL-3.0-or-later"
    assert read(license_expression="Apache-2.0 OR BSD-2-Clause", license="MIT") == "Apache-2.0 OR BSD-2-Clause"
    assert read(classifiers=[classifier + "BSD License"]) is None and read(license="BSD") is None and read(license="UNKNOWN") is None
    assert read(classifiers=[classifier + "MIT License", classifier + "Apache Software License"]) is None


def test_the_browser_build_takes_its_bim_part_from_the_release_on_record_and_refuses_another_file(tmp_path, monkeypatch):
    part = tmp_path / "bim-web-7"
    (part / "wheels").mkdir(parents=True)
    (part / "bim").mkdir()
    (part / "wheels" / "ifcopenshell.whl").write_bytes(b"wheel")
    (part / "bim" / "bim_methods.py").write_text("RELEASED = True\n", encoding="utf-8")
    (part / "LGPL-3.0.txt").write_text("text", encoding="utf-8")
    with tarfile.open(tmp_path / "bim-web-7.tar.gz", "w:gz") as bundle:
        bundle.add(part, "bim-web-7")
    digest = hashlib.sha256((tmp_path / "bim-web-7.tar.gz").read_bytes()).hexdigest()
    record = tmp_path / "bim-licence.json"
    monkeypatch.setattr(build_web, "BIM_RECORD", record)

    def take(name, sha):
        record.write_text(json.dumps({"release": "7", "web": {"url": tmp_path.as_uri() + "/bim-web-{release}.tar.gz", "folder": "bim-web-7", "sha256": sha}}), encoding="utf-8")
        cache = tmp_path / name
        cache.mkdir()
        return build_web.bim_part(cache, cache / "ifc")

    files, origin = take("good", digest)
    assert origin == "release bim-7" and (files / "bim_methods.py").read_text(encoding="utf-8") == "RELEASED = True\n"
    assert (tmp_path / "good" / "ifc" / "ifcopenshell.whl").read_bytes() == b"wheel"
    with pytest.raises(SystemExit, match="checksum mismatch"):
        take("bad", "0" * 64)
