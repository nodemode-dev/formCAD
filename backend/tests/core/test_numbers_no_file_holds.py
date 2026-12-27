import json
import os
import time

import pytest

from app.doc import container, service as docs_service
from app.doc.service import service


@pytest.fixture()
def broken(docs):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    doc.command("circle", center=[5, 5], radius=2)
    inner = service.docs[doc.id]
    bad = next(e for e in inner.drawing.ents.values() if e.kind == "circle")
    bad.radius = float("inf")
    return doc, inner, bad


@pytest.mark.parametrize("many", [False, True])
def test_the_recovery_copy_holds_everything_but_the_impossible_object(broken, many):
    doc, inner, bad = broken
    if many:
        doc.command("line", points=[[i, i % 7] for i in range(300)])
    assert service.saver.write(inner, 1.0)
    drawing, _ = container.load(inner.autosave_file)
    assert set(drawing.ents) == set(inner.drawing.ents) - {bad.handle}
    assert bad.handle in inner.drawing.ents


def test_a_save_that_cannot_hold_an_object_names_it_and_the_way_out(broken, engine, tmp_path):
    doc, inner, bad = broken
    answer = engine.raw("POST", doc.url("/save"), json={"path": str(tmp_path / "a.fcad")})
    said = json.loads(answer.text)["detail"]
    assert answer.status_code == 400 and "circle %X" % bad.handle in said and "AUDIT" in said
    doc.command("audit", fix=True)
    doc.save(tmp_path / "a.fcad")
    assert set(container.load(str(tmp_path / "a.fcad"))[0].ents) == {e["handle"] for e in doc.entities("line")}


def test_what_a_cut_off_save_left_beside_a_drawing_is_taken_away_later(docs, tmp_path):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    path = tmp_path / "a.fcad"
    doc.save(path)
    doc.close()
    for name, age in ((".fcad-old", 8000), (".fcad-new", 10), (".other", 8000)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.dxf").write_text("x")
        os.utime(tmp_path / name, (time.time() - age,) * 2)
    docs_service._sweep_beside(str(path))
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_dir()) == [".fcad-new", ".other"]
    os.utime(tmp_path / ".fcad-new", (time.time() - 8000,) * 2)
    docs.open(path)
    assert not (tmp_path / ".fcad-new").exists()
