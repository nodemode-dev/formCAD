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
sys.path.insert(0, str(REPO / "setup"))

import build_web  # noqa: E402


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
    repo = tmp_path / "repo"
    site = repo / "bim" / "venv" / "lib" / "python3.12" / "site-packages"
    (repo / "backend" / "app" / "data").mkdir(parents=True)
    (repo / "backend" / "app" / "data" / "bim-licence.json").write_text('{"licence": "GPL-3.0-or-later"}', encoding="utf-8")
    parts = {
        "bcf-client": "Classifier: License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
        "ifcdiff": "Classifier: License :: OSI Approved :: GNU Lesser General Public License v3 or later (LGPLv3+)",
        "pystache": "License: Copyright (C) 2012 Somebody\nClassifier: License :: OSI Approved :: MIT License",
    }

    def parts_list(**more):
        for name, licence in {**parts, **more}.items():
            folder = site / ("%s-1.0.dist-info" % name)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "METADATA").write_text("Name: %s\nVersion: 1.0\n%s\n\n" % (name, licence), encoding="utf-8")
        (repo / "bim" / "requirements_bim.txt").write_text("".join("%s==1.0\n" % name for name in {**parts, **more}), encoding="utf-8")
        return subprocess.run([sys.executable, "-I", str(REPO / "release" / "sbom" / "formcad_sbom.py"), "--repo", str(repo), "--out", str(tmp_path), "--version", "1", "--component", "bim"], capture_output=True, text=True, timeout=60)

    assert parts_list().returncode == 0
    made = json.loads((tmp_path / "formCAD-v1-bim.cdx.json").read_text(encoding="utf-8"))
    assert made["metadata"]["component"]["licenses"] == [{"license": {"id": "GPL-3.0-or-later"}}]
    found = {c["name"]: c["licenses"] for c in made["components"]}
    assert [found[name][0]["license"]["id"] for name in parts] == ["GPL-3.0-or-later", "LGPL-3.0-or-later", "MIT"]
    silent = parts_list(nobody="Summary: says nothing")
    assert silent.returncode == 1 and "nobody states no licence" in silent.stdout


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
