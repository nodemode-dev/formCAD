"""What a reviewer records or attaches is still there after the project was closed, moved or saved under another name."""

import base64
import shutil
import zipfile

import pytest
from pypdf import PdfReader

from tests.review import pdfs

SOUND = b"\x1aE\xdf\xa3" + bytes(range(256)) * 40


def voice(doc, vid):
    return doc.engine.raw("GET", doc.url("/review/voice/%s" % vid))


def test_a_voice_note_is_there_after_closing_and_under_another_name(engine, doc, tmp_path, data_dir):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    vid = doc.post("/review/voice", {"set": sid, "page": 1, "at": [50, 60], "mime": "audio/webm", "seconds": 2, "data": base64.b64encode(SOUND).decode()})["result"]["id"]
    assert voice(doc, vid).content == SOUND
    doc.save(tmp_path / "one.fcad")
    doc.save(tmp_path / "two.fcad")
    doc.close()
    shutil.rmtree(data_dir / "voice", ignore_errors=True)
    shutil.rmtree(data_dir / "review", ignore_errors=True)
    for name in ("one", "two"):
        shutil.move(str(tmp_path / (name + ".fcad")), str(tmp_path / (name + "-moved.fcad")))
        again = engine.open_doc(tmp_path / (name + "-moved.fcad"))
        r = voice(again, vid)
        assert r.status_code == 200 and r.content == SOUND
        again.save(tmp_path / "three.fcad")
        with zipfile.ZipFile(tmp_path / "three.fcad") as z:
            assert SOUND in [z.read(n) for n in z.namelist()]
        again.close()


def test_a_voice_note_of_an_earlier_version_is_found_by_its_time_and_kept(engine, doc, tmp_path, data_dir):
    src = tmp_path / "a.pdf"
    src.write_bytes(pdfs.sheets())
    sid = pdfs.add_set(doc, src)
    vid = doc.post("/review/voice", {"set": sid, "page": 1, "data": base64.b64encode(SOUND).decode()})["result"]["id"]
    doc.save(tmp_path / "one.fcad")
    doc.close()
    old = tmp_path / "old.fcad"
    with zipfile.ZipFile(tmp_path / "one.fcad") as z, zipfile.ZipFile(old, "w") as w:
        for n in z.namelist():
            if not n.startswith("review/"):
                w.writestr(n, z.read(n).replace(b'"kept"', b'"was"') if n.endswith(".json") else z.read(n))
    (data_dir / "voice" / "D-other").mkdir(parents=True, exist_ok=True)
    (data_dir / "voice" / "D-gone").mkdir(parents=True, exist_ok=True)
    other = data_dir / "voice" / "D-other" / (vid + ".webm")
    other.write_bytes(b"another project")
    import os

    os.utime(other, (1e9, 1e9))
    (data_dir / "voice" / "D-gone" / (vid + ".webm")).write_bytes(SOUND)
    shutil.rmtree(data_dir / "review", ignore_errors=True)
    again = engine.open_doc(old)
    assert voice(again, vid).content == SOUND
    again.close()


def test_a_picture_and_an_attached_file_stay_with_the_project_when_the_originals_are_gone(engine, doc, tmp_path, data_dir):
    from app.output import pngwrite
    import numpy as np

    src, pic, note = tmp_path / "a.pdf", tmp_path / "p.png", tmp_path / "calc.txt"
    src.write_bytes(pdfs.sheets())
    pic.write_bytes(pngwrite.encode(np.full((40, 60, 3), (250, 10, 120), np.uint8)))
    note.write_bytes(b"beam ok")
    sid = pdfs.add_set(doc, src)
    m = pdfs.mark(doc, sid, "image", [[50, 50], [110, 90]], image=str(pic), text="photo")
    f = pdfs.mark(doc, sid, "attachment", [[150, 50]], file=str(note))
    was = pic.read_bytes()
    doc.save(tmp_path / "one.fcad")
    doc.close()
    pic.unlink()
    note.unlink()
    shutil.rmtree(data_dir / "review", ignore_errors=True)
    again = engine.open_doc(tmp_path / "one.fcad")
    assert again.engine.raw("GET", again.url("/review/marks/%s/image" % m["id"])).content == was
    r = again.engine.raw("GET", again.url("/review/marks/%s/attachment" % f["id"]))
    assert r.content == b"beam ok" and "calc.txt" in r.headers["content-disposition"]
    out = tmp_path / "out.pdf"
    again.post("/review/sets/%s/annotated" % sid, {"path": str(out)})
    a = {str(x.get_object()["/Subtype"]): x.get_object() for x in PdfReader(str(out)).pages[0]["/Annots"]}
    assert a["/FileAttachment"]["/FS"]["/EF"]["/F"].get_object().get_data() == b"beam ok"
    assert a["/Stamp"]["/AP"]["/N"].get_object()["/Resources"]["/XObject"]["/Im"].get_object()["/Width"] == 60
    again.close()
    (tmp_path / "x").mkdir()
    fresh = engine.new_doc()
    second = pdfs.add_set(fresh, out)
    got = {x["kind"]: x for x in pdfs.marks(fresh, second)}
    assert got["attachment"]["name"] == "calc.txt"
    assert fresh.engine.raw("GET", fresh.url("/review/marks/%s/attachment" % got["attachment"]["id"])).content == b"beam ok"
    fresh.close()


@pytest.mark.parametrize("name", ["review/../x.webm", "review/" + "a" * 24 + ".exe/../b"])
def test_only_plain_names_are_taken_from_a_project_file(name):
    from app.solid import blobs

    assert not blobs.NAME.match(name)
