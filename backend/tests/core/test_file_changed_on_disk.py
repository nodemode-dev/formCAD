import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import ezdxf
import pytest

BACKEND = Path(__file__).resolve().parents[2]
OTHER = """
import sys
from app.doc.service import service
from app.cmd import registry
doc = service.open(sys.argv[1])
doc.get_runner().run_command("circle", {"center": [70, 70], "radius": 7})
service.save(doc)
"""


def circles(path):
    if str(path).endswith(".dxf"):
        return sorted(e.dxf.radius for e in ezdxf.readfile(path).modelspace().query("CIRCLE"))
    with zipfile.ZipFile(path) as zf:
        return sorted(e["radius"] for e in json.loads(zf.read("document.json"))["entities"] if e["kind"] == "circle")


def refused(engine, doc, path=None):
    r = engine.raw("POST", doc.url("/save"), json={"path": str(path)} if path else {})
    assert r.status_code == 409, r.text
    return r.json()["detail"]


@pytest.fixture()
def plan(docs):
    def make(path):
        doc = docs("Plan")
        doc.command("circle", center=[0, 0], radius=1)
        doc.save(path)
        assert not doc.get("")["dirty"]
        return doc
    return make


@pytest.mark.parametrize("ext", [".fcad", ".dxf"])
def test_two_engines_on_one_file_do_not_overwrite_each_other_without_a_word(engine, plan, tmp_path, ext):
    path = tmp_path / ("Plan" + ext)
    doc = plan(path)
    env = {**os.environ, "FORMCAD_DATA_DIR": str(tmp_path / "other")}
    done = subprocess.run([sys.executable, "-c", OTHER, str(path)], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert circles(path) == [1.0, 7.0]
    kept = path.read_bytes()
    doc.command("circle", center=[9, 9], radius=3)
    for target in (None, path):
        assert "Plan%s was changed" % ext in refused(engine, doc, target)
    assert "was changed" in doc.command("save")["error"]
    assert path.read_bytes() == kept and doc.get("")["dirty"]
    found = doc.get("/save/disk")
    assert found["state"] == "changed" and found["name"] == path.name and found["modified"].startswith("20") and not found["agreed"]

    aside = tmp_path / ("Mine" + ext)
    doc.save(aside)
    assert circles(aside) == [1.0, 3.0] and path.read_bytes() == kept
    doc.save(path)
    assert circles(path) == [1.0, 3.0]


@pytest.mark.parametrize("ext", [".fcad", ".dxf", ".dwg"])
def test_replacing_is_agreed_to_for_what_is_there_now_and_not_for_a_later_change(engine, plan, tmp_path, ext):
    path = tmp_path / ("Plan" + ext)
    doc = plan(path)
    doc.command("circle", center=[9, 9], radius=3)
    path.write_bytes(path.read_bytes() + b"\n")
    refused(engine, doc)
    assert doc.post("/save/replace")["agreed"]
    path.write_bytes(path.read_bytes() + b"\n")
    refused(engine, doc)
    doc.post("/save/replace")
    doc.save()
    assert not doc.get("")["dirty"] and doc.get("/save/disk")["state"] == "same"
    assert len(engine.open_doc(shutil.copy(path, tmp_path / ("read" + ext))).entities("circle")) == 2
    doc.command("circle", center=[9, 9], radius=4)
    doc.save()


def test_a_file_only_touched_is_the_same_and_the_backup_does_not_count(plan, tmp_path):
    path = tmp_path / "Plan.fcad"
    doc = plan(path)
    for radius in (3, 4):
        doc.command("circle", center=[9, 9], radius=radius)
        os.utime(path, (1, radius))
        doc.save()
    assert circles(path) == [1.0, 3.0, 4.0] and circles(str(path) + ".bak") == [1.0, 3.0]


def test_a_file_that_disappeared_is_told_before_it_is_written_again(engine, plan, tmp_path):
    path = tmp_path / "Plan.fcad"
    doc = plan(path)
    path.rename(tmp_path / "Renamed.fcad")
    doc.command("circle", center=[9, 9], radius=3)
    assert "no longer in its folder" in refused(engine, doc) and not path.exists()
    assert doc.get("/save/disk")["state"] == "gone"
    doc.post("/save/replace")
    doc.save()
    assert circles(path) == [1.0, 3.0] and circles(tmp_path / "Renamed.fcad") == [1.0]
