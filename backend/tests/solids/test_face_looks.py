import json
import re
import shutil
import struct
import zlib

import pytest

from tests.solids.test_direct_modelling import block, face, ok, volumes

pytestmark = pytest.mark.kernel


def png(w: int, h: int) -> bytes:
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    rows = b"".join(b"\0" + bytes(v for x in range(w) for v in (x * 255 // w, y * 255 // h, 128)) for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def pictured(doc) -> dict:
    """For each body the size, turn and offset of its one picture, and the bytes the app serves for it."""
    out = {}
    for handle, rows in doc.get("/direct")["looks"].items():
        for r in rows:
            if r["picture"]:
                served = doc.engine.raw("GET", doc.url("/render/pictures/" + r["picture"]))
                out[int(handle)] = (r["set"]["size"], r["set"]["turn"], r["set"]["offset"], served.content)
    return out


def colours(doc) -> dict:
    return {h: {r["material"]["base_color"] for r in rows if not r["picture"]} for h, rows in doc.get("/direct")["looks"].items()}


def painted(doc, tmp_path) -> tuple:
    doc.set_var("INSUNITS", 4)
    data = png(16, 8)
    (tmp_path / "wood.png").write_bytes(data)
    h = block(doc, 0, 0, 100, 60, 40)
    ok(doc, "paintface", body=h, faces=[face(doc, h, [0, -1, 0])], path=str(tmp_path / "wood.png"), size=50)
    ok(doc, "paintface", body=h, faces=[face(doc, h, [1, 0, 0])], colour="#ff0000")
    return h, data


def test_a_picture_on_a_face_survives_edits_undo_saving_component_copies_and_the_way_into_another_document(doc, docs, engine, tmp_path):
    h, data = painted(doc, tmp_path)
    front = face(doc, h, [0, -1, 0])
    assert pictured(doc) == {h: ([50.0, 25.0], 0.0, [0.0, 0.0], data)}
    ok(doc, "paintface", body=h, faces=[front], turn=30, offset=[5, 2])
    turned = ([50.0, 25.0], 30.0, [5.0, 2.0], data)
    assert pictured(doc) == {h: turned}
    doc.undo()
    assert pictured(doc)[h][1] == 0.0
    doc.redo()
    ok(doc, "pushpull", body=h, faces=[face(doc, h, [0, 0, 1])], distance=20)
    assert volumes(doc)[h] == pytest.approx(100 * 60 * 60) and pictured(doc) == {h: turned}
    ok(doc, "shell", body=h, faces=[face(doc, h, [0, 0, 1])], thickness=2)
    assert volumes(doc)[h] == pytest.approx(100 * 60 * 60 - 96 * 56 * 58) and pictured(doc) == {h: turned}

    made = ok(doc, "component", handles=[h], name="Crate")
    ok(doc, "compplace", component=made["definition"], at=[300, 0, 0], degrees=90)
    assert list(pictured(doc).values()) == [turned, turned]
    copy = [i["id"] for i in doc.get("/direct")["items"] if i["kind"] != "body"][1]
    ok(doc, "compunique", instance=copy)
    assert list(pictured(doc).values()) == [turned, turned] and list(colours(doc).values()) == [{"#ff0000"}] * 2
    doc.undo()

    other = docs()
    other.set_var("INSUNITS", 5)
    doc.command("copyclip", handles=[h])
    other.command("pasteorig")
    [(size, turn, offset, served)] = pictured(other).values()
    assert (size, turn, offset, served) == (pytest.approx([5.0, 2.5]), 30.0, pytest.approx([0.5, 0.2]), data)

    doc.save(tmp_path / "crate.fcad")
    again = engine.open_doc(shutil.copy(tmp_path / "crate.fcad", tmp_path / "again.fcad"))
    assert list(pictured(again).values()) == [turned, turned]
    again.close()


def test_materials_and_pictures_of_faces_go_out_with_glb_obj_and_3mf_and_come_back(doc, docs, tmp_path):
    h, data = painted(doc, tmp_path)
    ok(doc, "paintface", body=h, faces=[face(doc, h, [0, 0, 1])], colour="#336699")
    said = doc.post("/interchange/export", {"path": str(tmp_path / "crate.step")})["notes"]
    colour = re.findall(r"COLOUR_RGB\('[^']*',([^)]*)\)", (tmp_path / "crate.step").read_text())
    assert [float(v) for v in colour[0].split(",")] == pytest.approx([0.2, 0.4, 0.6], abs=1e-3)
    assert any("holds no pictures" in w for w in said["warnings"])
    doc.undo()
    for ext in ("glb", "obj", "3mf"):
        path = tmp_path / ("crate." + ext)
        ok(doc, "export", path=str(path))
        back = docs()
        back.set_var("INSUNITS", 4)
        ok(back, "import", path=str(path))
        [(size, _turn, _offset, served)] = pictured(back).values()
        assert size == pytest.approx([50.0, 25.0], rel=1e-5) and served == data, ext
        assert "#ff0000" in list(colours(back).values())[0], ext
        [mesh] = [e for e in back.entities() if e["kind"] == "meshbody"]
        assert mesh["summary"]["closed"] and mesh["summary"]["volume"] == pytest.approx(240000, rel=1e-5), ext

    raw = (tmp_path / "crate.glb").read_bytes()
    size = struct.unpack("<I", raw[12:16])[0]
    says, body = json.loads(raw[20:20 + size]), raw[28 + size:]
    [prim] = [p for m in says["meshes"] for p in m["primitives"] if "baseColorTexture" in says["materials"][p["material"]]["pbrMetallicRoughness"]]
    at = says["accessors"][prim["attributes"]["TEXCOORD_0"]]
    start = says["bufferViews"][at["bufferView"]].get("byteOffset", 0) + at.get("byteOffset", 0)
    uv = struct.unpack("<%df" % (2 * at["count"]), body[start:start + 8 * at["count"]])
    assert (min(uv[0::2]), max(uv[0::2])) == pytest.approx((0.0, 100 / 50)) and (min(uv[1::2]), max(uv[1::2])) == pytest.approx((1 - 40 / 25, 1.0))
