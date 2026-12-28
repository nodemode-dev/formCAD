import hashlib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HOME = REPO / "release" / "formCAD-binaries"
SBOM = REPO / "release" / "sbom" / "formcad_sbom.py"
LINUX, MAC = "x86_64-unknown-linux-gnu", "aarch64-apple-darwin"


def run(script, *args):
    return subprocess.run([sys.executable, "-I", str(script), *map(str, args)], capture_output=True, text=True, timeout=60)


@pytest.fixture(scope="module")
def lists(tmp_path_factory):
    out = tmp_path_factory.mktemp("lists")
    done = run(SBOM, "--out", out)
    assert done.returncode == 0, done.stdout + done.stderr
    return {p.name: json.loads(p.read_text(encoding="utf-8")) for p in out.glob("*.cdx.json")}


def published(name):
    return json.loads((REPO / "backend" / "app" / "data" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("worker", ["kernel", "mesher", "bim", "energyplus"])
def test_a_worker_list_has_the_number_and_licence_of_its_own_release_and_the_hashes_of_its_files(lists, worker):
    record = published("%s-licence.json" % worker)
    made = lists["%s-%s.cdx.json" % (record["program"], record["release"])]
    whole = made["metadata"]["component"]
    assert whole["version"] == record["release"]
    assert [e.get("expression") or e["license"]["id"] for e in whole["licenses"]] == [record["licence"]]
    shipped = {(row["path"], row["sha256"]) for row in record["files"]}
    named = {(f["name"], f["hashes"][0]["content"]) for c in made["components"] if not c["bom-ref"].endswith("/program") for f in c.get("components", [])}
    assert named and named <= shipped
    library = re.compile(r"\.(so|dylib|dll|pyd)(\.[0-9.]+)?$")
    assert {row for row in shipped if library.search(row[0])} <= named


def test_every_part_of_every_list_has_a_licence_and_every_package_a_hash(lists):
    assert len(lists) == 7
    for name, made in lists.items():
        assert made["components"], name
        for part in made["components"]:
            assert part.get("licenses") and part.get("version"), (name, part["name"])
            if part.get("purl"):
                assert all(re.fullmatch(r"[0-9a-f]{64}|[0-9a-f]{128}", h["content"]) for h in part["hashes"]) and part["hashes"], (name, part["name"])


def test_the_lists_name_the_libraries_that_decide_the_terms(lists):
    def licence(worker, start):
        made = next(v for k, v in lists.items() if worker in k)
        part = next(c for c in made["components"] if c["name"].startswith(start))
        entry = part["licenses"][0]
        return entry.get("expression") or entry["license"].get("id") or entry["license"]["name"]

    assert licence("formcad-bim", "GMP") == "LGPL-3.0-or-later OR GPL-2.0-or-later"
    assert licence("formcad-bim", "GEOS") == "LGPL-2.1-or-later"
    assert not [name for name, made in lists.items() for c in made["components"] if c["name"].startswith("GNU Readline")]
    assert licence("formcad-kernel", "FreeImage") == "LicenseRef-FreeImage-Public-License-1.0"
    assert licence("formcad-kernel", "LibRaw") == "LGPL-2.1-only OR CDDL-1.0"
    assert licence("formcad-kernel", "Python") == "PSF-2.0"
    assert licence("formcad-mesher", "Netgen") == "LGPL-2.1-only"
    assert licence("-shell", "serde") == "MIT OR Apache-2.0"


def test_a_package_the_table_does_not_know_and_a_foreign_lock_are_gaps(tmp_path):
    lock = tmp_path / "requirements.lock"
    lock.write_text((REPO / "mesher" / "requirements_mesher.lock").read_text(encoding="utf-8") + "nobody==1.0\n", encoding="utf-8")
    done = run(SBOM, "--out", tmp_path / "out", "--component", "mesher", "--lock", lock)
    assert done.returncode == 1
    assert "nobody 1.0 is not in release/sbom/python-packages.json" in done.stdout
    assert "nobody 1.0 states no licence" in done.stdout and "nobody 1.0 has no hash" in done.stdout
    assert "is not the lock of release" in done.stdout


def test_the_package_table_covers_exactly_the_four_locks():
    sys.path.insert(0, str(SBOM.parent))
    import pin_packages

    table = json.loads(pin_packages.OUT.read_text(encoding="utf-8"))
    for part, lock in pin_packages.LOCKS.items():
        assert {name: row["version"] for name, row in table[part].items()} == pin_packages.pins(REPO / lock), part
        assert all(row["files"] for row in table[part].values()), part


@pytest.mark.parametrize("kind", ["kernel", "mesher", "bim"])
def test_the_library_tables_name_the_versions_the_lock_pins(kind):
    pins = dict(re.findall(r"^([a-z0-9-]+)==(\S+)", (REPO / kind / ("requirements_%s.lock" % kind)).read_text(encoding="utf-8"), re.MULTILINE))
    table = json.loads((HOME / "templates" / ("libraries-%s.json" % kind)).read_text(encoding="utf-8"))
    checked = 0
    for row in table["parts"]:
        page = re.match(r"https://pypi\.org/project/([^/]+)/([^/]+)/", row["source"])
        if page:
            assert pins[page.group(1).lower()] == row["version"] == page.group(2), row["name"]
            checked += 1
    assert checked


@pytest.fixture
def release(tmp_path):
    """A small mesher release for two systems, made with the release tools the way the build jobs do."""
    tools, records, out = HOME / "tools", [], tmp_path / "dist"
    out.mkdir()
    lock = REPO / "mesher" / "requirements_mesher.lock"
    for triple in (LINUX, MAC):
        stage = tmp_path / "stage" / ("mesher-lgpl-9.9-%s" % triple)
        (stage / "_internal").mkdir(parents=True)
        (stage / "formcad-mesher").write_text(triple, encoding="utf-8")
        (stage / "_internal" / ("libngcore.dylib" if triple == MAC else "libngcore.so")).write_text(triple, encoding="utf-8")
        record = tmp_path / ("%s.record.json" % triple)
        for name, args in (
            ("stage_notices.py", ["--strict", "--kind", "mesher", "--stage", stage, "--release", "9.9", "--triple", triple]),
            ("update_record.py", ["--kind", "mesher", "--record", record, "--triple", triple, "--stage", stage, "--release", "9.9", "--lock", lock]),
            ("pack_release.py", ["pack", "--kind", "mesher", "--record", record, "--out", tmp_path / triple, "--stage-root", tmp_path / "stage", "--lock", lock]),
        ):
            done = run(tools / name, *args)
            assert done.returncode == 0, done.stdout + done.stderr
        shutil.copy(next((tmp_path / triple).glob("*.tar.gz")), out)
        records.append(record)
    listed = run(SBOM, "--out", out, "--component", "mesher", "--lock", lock, "--record", records[0])
    assert listed.returncode == 0, listed.stdout
    whole = out / "mesher-licence.json"
    assert run(tools / "merge_records.py", "--out", whole, *records).returncode == 0
    done = run(tools / "pack_release.py", "finalize", "--kind", "mesher", "--record", whole, "--out", out, "--lock", lock)
    assert done.returncode == 0, done.stdout + done.stderr

    def check():
        return run(tools / "pack_release.py", "check", "--kind", "mesher", "--record", whole, "--out", out)

    return out, check


def test_the_hash_list_covers_every_file_of_a_release_and_the_parts_list_every_system(release):
    out, check = release
    assert check().returncode == 0, check().stderr
    sums = dict(reversed(line.split("  ")) for line in (out / "SHA256SUMS").read_text(encoding="utf-8").splitlines())
    assert set(sums) == {p.name for p in out.iterdir() if p.is_file()} - {"SHA256SUMS", "RELEASE_NOTES.md"}
    assert {"formcad-mesher-9.9.cdx.json", "app-mesher-licence.json", "mesher-licence.json", "requirements.lock"} <= set(sums)
    assert all(hashlib.sha256((out / name).read_bytes()).hexdigest() == digest for name, digest in sums.items())
    made = json.loads((out / "formcad-mesher-9.9.cdx.json").read_text(encoding="utf-8"))
    netgen = next(c for c in made["components"] if c["name"] == "Netgen")
    assert {f["name"] for f in netgen["components"]} == {"_internal/libngcore.so", "_internal/libngcore.dylib"}
    notes = (out / "RELEASE_NOTES.md").read_text(encoding="utf-8")
    assert all(name in notes and digest in notes for name, digest in sums.items()) and "macOS on Apple silicon" in notes


@pytest.mark.parametrize("fault", ["extra", "changed", "missing", "licence"])
def test_a_release_with_a_gap_does_not_pass_the_check(release, fault):
    out, check = release
    if fault == "extra":
        (out / "later.txt").write_text("x", encoding="utf-8")
    elif fault == "changed":
        (out / "requirements.lock").write_text("x", encoding="utf-8")
    elif fault == "missing":
        (out / "app-mesher-licence.json").unlink()
    else:
        path = out / "formcad-mesher-9.9.cdx.json"
        made = json.loads(path.read_text(encoding="utf-8"))
        del made["components"][0]["licenses"]
        path.write_text(json.dumps(made), encoding="utf-8")
        sums = out / "SHA256SUMS"
        lines = [line for line in sums.read_text(encoding="utf-8").splitlines() if not line.endswith(path.name)]
        sums.write_text("\n".join([*lines, "%s  %s" % (hashlib.sha256(path.read_bytes()).hexdigest(), path.name)]) + "\n", encoding="utf-8")
    done = check()
    assert done.returncode != 0 and "check failed" in done.stderr
    assert {"extra": "later.txt is not in SHA256SUMS", "changed": "requirements.lock", "missing": "app-mesher-licence.json is listed and missing", "licence": "states no licence"}[fault] in done.stderr


def test_the_two_copies_of_the_release_folder_are_compared_file_by_file(tmp_path):
    copy = tmp_path / "formcad"
    shutil.copytree(HOME, copy, ignore=shutil.ignore_patterns("__pycache__"))
    preflight = HOME / "tools" / "preflight.py"
    data = REPO / "backend" / "app" / "data"
    same = run(preflight, "--app-data", data, "--mirror", copy)
    assert same.returncode == 0, same.stdout
    (copy / "SOURCES.md").write_text("changed", encoding="utf-8")
    (copy / "GPL-OFFER.txt").unlink()
    done = run(preflight, "--mirror", copy)
    assert done.returncode == 1 and "SOURCES.md differs" in done.stdout and "GPL-OFFER.txt is not in the other copy" in done.stdout
