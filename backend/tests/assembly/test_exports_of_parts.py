import json
import struct

import ezdxf
import pytest

from tests.interchange import meshfiles
from tests.interchange.common import ok
from tests.solids.test_direct_modelling import face
from tests.solids.test_face_looks import png

pytestmark = pytest.mark.kernel


def test_the_shown_parts_of_an_assembly_go_out_in_place_with_their_pictures_or_their_loss_is_named(engine, doc, tmp_path):
    doc.set_var("INSUNITS", 4)
    ok(doc, "box", corner=[0, 0, 0], size=[100, 60, 40])
    solid = doc.only("solidbody")["handle"]
    (tmp_path / "wood.png").write_bytes(png(16, 8))
    ok(doc, "paintface", body=solid, faces=[face(doc, solid, [1, 0, 0])], path=str(tmp_path / "wood.png"), size=30)
    doc.save(tmp_path / "crate.fcad")
    a = engine.new_doc("", "assembly")
    try:
        part = str(tmp_path / "crate.fcad")
        a.post("/assembly/components", {"path": part, "transform": [0, -1, 0, 500, 1, 0, 0, 0, 0, 0, 1, 30, 0, 0, 0, 1]})
        a.post("/assembly/components", {"path": part, "visible": False})
        for ext in ("stl", "3mf", "ply", "obj"):
            a.post("/interchange/export", {"path": str(tmp_path / ("a." + ext))})
            got = meshfiles.read_any(tmp_path / ("a." + ext))
            assert got.bbox() == pytest.approx((440, 0, 30, 500, 100, 70), abs=1e-3), ext
            assert got.welded(3).signed_volume() == pytest.approx(240000, rel=1e-5), ext
        a.post("/interchange/export", {"path": str(tmp_path / "a.glb")})
        raw = (tmp_path / "a.glb").read_bytes()
        size = struct.unpack("<I", raw[12:16])[0]
        says, body = json.loads(raw[20:20 + size]), raw[28 + size:]
        [prim] = [p for m in says["meshes"] for p in m["primitives"] if "baseColorTexture" in says["materials"][p["material"]]["pbrMetallicRoughness"]]
        at = says["accessors"][prim["attributes"]["TEXCOORD_0"]]
        start = says["bufferViews"][at["bufferView"]].get("byteOffset", 0) + at.get("byteOffset", 0)
        uv = struct.unpack("<%df" % (2 * at["count"]), body[start:start + 8 * at["count"]])
        assert max(uv[0::2]) - min(uv[0::2]) == pytest.approx(60 / 30) and max(uv[1::2]) - min(uv[1::2]) == pytest.approx(40 / 15)
        notes = a.post("/interchange/export", {"path": str(tmp_path / "a.dxf")})["notes"]
        assert notes["dropped"] == {} and any("1 solid is in the file as its edges only" in w for w in notes["warnings"])
        there = ezdxf.readfile(tmp_path / "a.dxf").modelspace()
        lines = there.query("LINE")
        assert len(there.query("LINE POLYLINE")) == 12 and max(max(e.dxf.start.x, e.dxf.end.x) for e in lines) == pytest.approx(500) and min(min(e.dxf.start.z, e.dxf.end.z) for e in lines) == pytest.approx(30)
    finally:
        engine.raw("POST", a.url("/close"), json={"force": True})
