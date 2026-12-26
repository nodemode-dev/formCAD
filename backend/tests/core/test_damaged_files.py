import random
import shutil
import zipfile

import pytest

from tests.support.engine import Doc


def drawing(docs, tmp_path, n=600):
    doc = docs()
    rng = random.Random(4)
    for _ in range(n // 100):
        doc.command("line", points=[[rng.uniform(0, 900), rng.uniform(0, 900)] for _ in range(100)])
    doc.command("circle", center=[10, 5], radius=1)
    path = tmp_path / "plate.fcad"
    doc.save(path)
    want = doc.entities()
    assert len(want) == n - n // 100 + 1
    doc.close()
    return path, want


def span(path, name="document.json"):
    """Where the packed content of one part lies in the file."""
    raw = path.read_bytes()
    with zipfile.ZipFile(path) as zf:
        info = zf.getinfo(name)
    start = info.header_offset + 30 + int.from_bytes(raw[info.header_offset + 26:info.header_offset + 28], "little") + int.from_bytes(raw[info.header_offset + 28:info.header_offset + 30], "little")
    return start, start + info.compress_size


def recovered(engine, docs, path):
    doc = docs()
    got = doc.command("recover", path=str(path))
    assert "result" in got, got
    got = got["result"]
    return Doc(engine, engine.get("/api/docs/%s" % engine.get("/api/docs")["active"])), got["notes"]


def same(got, want):
    by = {e["handle"]: e for e in want}
    return [e for e in got if by.get(e["handle"]) == e]


def cut(path, share):
    raw = path.read_bytes()
    a, b = span(path)
    path.write_bytes(raw[:int(a + (b - a) * share)])


def no_list(path):
    raw = path.read_bytes()
    path.write_bytes(raw[:raw.index(b"PK\x01\x02")])


def zero_front(path):
    raw = bytearray(path.read_bytes())
    raw[:40] = bytes(40)
    path.write_bytes(raw)


def hole(path):
    raw = bytearray(path.read_bytes())
    a, b = span(path)
    at = int(a + (b - a) * 0.7)
    raw[at:at + 512] = bytes(512)
    path.write_bytes(raw)


def zero_tail(path):
    raw = path.read_bytes()
    path.write_bytes(raw[:-4000] + bytes(4000))


@pytest.mark.parametrize("harm,least,all_back", [(no_list, 0, True), (zero_front, 0, True), (zero_tail, 400, False), (hole, 300, False), (lambda p: cut(p, 0.6), 250, False)], ids=["no list of parts", "front gone", "end gone", "a hole", "cut off"])
def test_what_is_left_of_a_damaged_file_comes_back_exactly_and_is_told(engine, docs, tmp_path, harm, least, all_back):
    path, want = drawing(docs, tmp_path)
    harm(path)
    assert engine.raw("POST", "/api/docs/open", json={"path": str(path)}).status_code == 400
    doc, notes = recovered(engine, docs, path)
    good = same(doc.entities(), want)
    assert len(good) == len(want) if all_back else least <= len(good) < len(want)
    assert len(doc.entities()) - len(good) <= 2
    assert any("objects came back" in n for n in notes), notes
    if not all_back:
        assert any("breaks off" in n or "skipped" in n for n in notes), notes
    doc.command("circle", center=[1, 2], radius=77)
    harmed = path.read_bytes()
    doc.save()
    doc.close()
    assert 77 in [e["radius"] for e in docs.open(path).entities("circle")]
    assert (tmp_path / "plate.fcad.damaged").read_bytes() == harmed


def test_a_file_with_nothing_left_gives_the_backup_of_the_last_save_and_says_so(engine, docs, tmp_path):
    path, want = drawing(docs, tmp_path)
    shutil.copy(path, str(path) + ".bak")
    path.write_bytes(bytes(5000))
    doc, notes = recovered(engine, docs, path)
    assert len(same(doc.entities(), want)) == len(want)
    assert any("backup copy" in n for n in notes), notes
    doc.close()
    (tmp_path / "plate.fcad.bak").unlink()
    other = docs()
    answer = engine.raw("POST", other.url("/command"), json={"command": "recover", "args": {"path": str(path)}})
    assert "damaged from the start" in answer.text


def test_solids_come_back_with_their_shapes(engine, docs, fixtures, tmp_path):
    source = next(p for p in fixtures.glob("**/assembly*.fcad"))
    path = tmp_path / "assembly.fcad"
    shutil.copy(source, path)
    no_list(path)
    from app.doc import container, recover

    whole, _m = container.load(str(source))
    back, _m, _n = recover.tolerant(str(path))
    assert back.blobs == whole.blobs and back.blobs
    assert {h: e.to_dict() for h, e in back.ents.items()} == {h: e.to_dict() for h, e in whole.ents.items()}
    assert back.reserved3d == whole.reserved3d
