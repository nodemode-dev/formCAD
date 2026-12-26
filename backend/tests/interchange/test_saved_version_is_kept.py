"""The version somebody asked for in a save-as is the version of the file at every plain save after it."""

import pytest

from tests.interchange.common import ACADVER, ok


def tag(path):
    raw = path.read_bytes()
    if path.suffix == ".dwg":
        return raw[:6].decode()
    lines = raw[:4000].decode("utf-8", "replace").split("\n")
    return lines[next(i for i, x in enumerate(lines) if x.strip() == "$ACADVER") + 2].strip()


def save(doc, path, version=""):
    ok(doc, "line", points=[[0, 0], [9, 1]])
    doc.post("/interchange/saveas", {"path": str(path), "version": version})
    return tag(path)


@pytest.mark.parametrize("name, version", [(n, v) for n in ("a.dwg", "a.dxf") for v in ACADVER if (n, v) != ("a.dwg", "R12")])
def test_a_plain_save_keeps_the_version_that_was_asked_for(docs, tmp_path, name, version):
    doc, path = docs(), tmp_path / name
    assert [save(doc, path, version), save(doc, path), save(doc, path)] == [ACADVER[version]] * 3
    ok(doc, "line", points=[[0, 0], [3, 1]])
    doc.post("/save", {})
    assert tag(path) == ACADVER[version]


def test_a_new_choice_replaces_the_old_one_and_the_other_format_is_not_touched(docs, tmp_path):
    doc = docs()
    save(doc, tmp_path / "a.dwg", "R2004")
    assert save(doc, tmp_path / "a.dwg", "R2010") == "AC1024" and save(doc, tmp_path / "a.dwg") == "AC1024"
    assert save(doc, tmp_path / "b.dxf") == "AC1032"
    old = docs.open(tmp_path / "a.dwg")
    assert save(old, tmp_path / "a.dwg", "R2013") == "AC1027" and save(old, tmp_path / "a.dwg") == "AC1027"


def test_a_save_that_fails_leaves_the_choice_as_it_was(engine, docs, tmp_path):
    doc = docs()
    save(doc, tmp_path / "a.dwg", "R2004")
    r = engine.raw("POST", doc.url("/interchange/saveas"), json={"path": str(tmp_path / "a.dwg"), "version": "R1999"})
    assert r.status_code == 400 and save(doc, tmp_path / "a.dwg") == "AC1018"


def test_an_export_in_another_version_does_not_change_the_drawing(docs, tmp_path):
    doc = docs()
    save(doc, tmp_path / "a.dwg", "R2007")
    doc.post("/interchange/export", {"path": str(tmp_path / "x.dwg"), "version": "R2000"})
    assert tag(tmp_path / "x.dwg") == "AC1015" and save(doc, tmp_path / "a.dwg") == "AC1021"
