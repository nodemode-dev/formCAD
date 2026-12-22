import math
import struct
import zlib

import numpy as np
import pytest

pytestmark = pytest.mark.kernel
CLOSE = dict(rel=1e-7, abs=1e-6)
GROUND = {"origin": [0, 0, 0], "normal": [0, 0, 1], "x": [1, 0, 0]}


def ok(doc, name, /, **args):
    out = doc.command(name, **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def volumes(doc) -> dict:
    return {b["handle"]: doc.get("/solids/%d/massprops" % b["handle"])["volume"] for b in doc.get("/solids")["bodies"]}


def block(doc, x, y, dx, dy, dz) -> int:
    ring = [[x, y, 0], [x + dx, y, 0], [x + dx, y + dy, 0], [x, y + dy, 0]]
    return ok(doc, "facedraw", plane=GROUND, shapes=[{"type": "poly", "points": ring}], pull=dz)["handle"]


def face(doc, handle, direction) -> int:
    best = None
    pid = 0
    while pid < 60:
        pid += 1
        r = doc.engine.raw("GET", doc.url("/direct/face/%d/%d" % (handle, pid)))
        if r.status_code != 200:
            continue
        f = r.json()
        if f.get("normal") and sum(a * b for a, b in zip(f["normal"], direction)) > 0.999:
            reach = sum(a * b for a, b in zip(f["center"], direction))
            if best is None or reach > best[0]:
                best = (reach, pid)
    return best[1]


def labels(doc) -> list:
    return [f["label"] for f in doc.get("/part")["features"]]


def test_pulling_a_face_of_an_imported_solid_adds_the_area_times_the_distance_and_undo_takes_it_back(doc, docs, tmp_path):
    doc.set_var("INSUNITS", 4)
    block(doc, 0, 0, 40, 30, 20)
    path = str(tmp_path / "block.step")
    ok(doc, "export", path=path)
    other = docs()
    other.set_var("INSUNITS", 4)
    ok(other, "import", path=path)
    [handle] = volumes(other)
    ok(other, "pushpull", body=handle, faces=[face(other, handle, [1, 0, 0])], distance=5)
    assert volumes(other)[handle] == pytest.approx(45 * 30 * 20, **CLOSE)
    ok(other, "pushpull", body=handle, faces=[face(other, handle, [0, 0, 1])], distance=-8)
    assert volumes(other)[handle] == pytest.approx(45 * 30 * 12, **CLOSE)
    other.undo()
    other.undo()
    assert volumes(other)[handle] == pytest.approx(40 * 30 * 20, **CLOSE)


def test_a_line_across_a_face_gives_two_areas_and_pulling_one_raises_only_that_part(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    drawn = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[{"type": "line", "a": [12, 0, 20], "b": [12, 30, 20]}])
    [drawing] = doc.get("/direct")["drawings"]
    assert sorted(r["area"] for r in drawing["regions"]) == pytest.approx([12 * 30, 28 * 30], **CLOSE)
    ok(doc, "facepull", sketch=drawn["id"], at=[5, 5, 20], distance=10)
    assert volumes(doc)[h] == pytest.approx(40 * 30 * 20 + 12 * 30 * 10, **CLOSE)


def test_every_copy_of_a_component_follows_an_edit_but_a_unique_one_does_not_and_a_saved_file_keeps_that(doc, engine, tmp_path):
    h = block(doc, 0, 0, 10, 10, 10)
    made = ok(doc, "component", handles=[h], name="Post")
    for x in (50, 90):
        ok(doc, "compplace", component=made["definition"], at=[x, 5, 0], degrees=90)
    ids = [n["id"] for n in doc.get("/direct")["items"]]
    ok(doc, "compunique", instance=ids[2])
    ok(doc, "pushpull", body=h, faces=[face(doc, h, [0, 0, 1])], distance=6)
    assert sorted(volumes(doc).values()) == pytest.approx([1000, 1600, 1600], **CLOSE)
    path = str(tmp_path / "posts.fcad")
    doc.post("/save", {"path": path})
    again = engine.open_doc(path)
    first = again.get("/direct")["items"][0]["kids"][0]["handle"]
    ok(again, "pushpull", body=first, faces=[face(again, first, [0, 0, 1])], distance=-11)
    assert sorted(volumes(again).values()) == pytest.approx([500, 500, 1000], **CLOSE)


def test_trying_a_change_out_many_times_leaves_the_model_alone_and_the_real_change_still_works(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    top = face(doc, h, [0, 0, 1])
    ring = [[5, 5, 20], [15, 5, 20], [15, 15, 20], [5, 15, 20]]
    drawn = ok(doc, "facedraw", body=h, face=top, shapes=[{"type": "poly", "points": ring}])
    before = labels(doc)
    for depth in (-4, -4.5, -20, -7):
        r = doc.engine.raw("POST", doc.url("/direct/preview"), json={"what": "pull", "args": {"sketch": drawn["id"], "at": [10, 10, 20], "distance": depth}})
        assert r.status_code == 200 and len(r.content) > 1000
    assert volumes(doc)[h] == pytest.approx(24000, **CLOSE) and labels(doc) == before
    ok(doc, "facepull", sketch=drawn["id"], at=[10, 10, 20], distance=-7)
    assert volumes(doc)[h] == pytest.approx(24000 - 700, **CLOSE)


def test_a_group_of_two_bodies_moves_once_and_its_copy_is_one_group(doc):
    pair = [block(doc, 0, 0, 10, 10, 10), block(doc, 20, 0, 10, 10, 10)]
    ok(doc, "bodygroup", handles=pair)
    doc.post("/gumball/apply", {"op": {"type": "move", "vector": [0, 30, 0]}, "handles": pair})
    low = [doc.get("/solids/%d/massprops" % h)["centroid"] for h in pair]
    assert [c[1] for c in low] == pytest.approx([35, 35], **CLOSE)
    doc.post("/gumball/apply", {"op": {"type": "move", "vector": [0, 30, 0]}, "handles": pair, "copy": True})
    assert [len(n["kids"]) for n in doc.get("/direct")["items"]] == [2, 2]


def test_a_cut_that_stops_a_hair_before_the_far_side_goes_right_through(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    ring = [[5, 5, 20], [15, 5, 20], [15, 15, 20], [5, 15, 20]]
    drawn = ok(doc, "facedraw", body=h, face=face(doc, h, [0, 0, 1]), shapes=[{"type": "poly", "points": ring}])
    ok(doc, "facepull", sketch=drawn["id"], at=[10, 10, 20], distance=-19.99999)
    walls = doc.get("/solids/%d/massprops" % h)["area"]
    assert walls == pytest.approx(2 * (40 * 30 - 100) + 2 * (40 + 30) * 20 + 40 * 20, **CLOSE)


def test_a_rounding_that_cannot_be_built_says_so_and_leaves_no_feature_behind(doc):
    h = block(doc, 0, 0, 40, 30, 20)
    edge = next(e for e in range(1, 40) if doc.engine.raw("POST", doc.url("/direct/edges"), json={"body": h, "edges": [e]}).status_code == 200)
    out = doc.command("roundedge", body=h, edges=[edge], size=500)
    assert out.get("error")
    assert volumes(doc)[h] == pytest.approx(24000, **CLOSE) and labels(doc) == ["Sketch1", "Extruded boss1"]


def png(width, height) -> bytes:
    def part(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\x80" * width for _ in range(height))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b"")


def test_matching_a_photo_finds_where_the_camera_stood_and_its_angle_of_view(doc, tmp_path):
    width, height, focal = 1200, 800, 1000.0
    stood, looked = np.array([5000.0, -7000.0, 2500.0]), np.array([-2500.0, 1500.0, 1500.0])
    back = (stood - looked) / np.linalg.norm(stood - looked)
    right = np.cross([0, 0, 1], back) / np.linalg.norm(np.cross([0, 0, 1], back))
    up = np.cross(back, right)

    def seen(x, y, z):
        v = np.array([x, y, z], float) - stood
        depth = -float(v @ back)
        return [width / 2 + focal * float(v @ right) / depth, height / 2 - focal * float(v @ up) / depth]

    path = tmp_path / "site.png"
    path.write_bytes(png(width, height))
    out = ok(doc, "photomatch", path=str(path), length=3000, axis="z", origin=seen(0, 0, 0), end=seen(0, 0, 3000),
             x_lines=[[seen(-4000, 0, 0), seen(0, 0, 0)], [seen(-4000, 0, 3000), seen(0, 0, 3000)]],
             y_lines=[[seen(0, 0, 0), seen(0, 5000, 0)], [seen(0, 0, 3000), seen(0, 5000, 3000)]])
    assert out["camera"]["position"] == pytest.approx(stood.tolist(), abs=0.01)
    assert out["camera"]["fov"] == pytest.approx(math.degrees(2 * math.atan(height / 2 / focal)), abs=1e-6)
