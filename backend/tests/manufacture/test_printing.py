import itertools
import json
import math
import struct
import sys
import zipfile
from xml.etree import ElementTree as ET

import manifold3d as mf
import numpy as np
import pytest

from app.meshes import closed as lib
from tests.manufacture.helpers import box_triangles, open_mesh, prism_triangles, stl_text

CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"


def result(doc, name, /, **args):
    out = doc.command(name, **args)
    assert not out.get("error"), out["error"]
    return out["result"]


def refused(doc, name, /, **args):
    return doc.command(name, **args).get("error") or ""


def read_3mf(path):
    """Written from the 3MF core specification: objects in mm at their places, with name and colours."""
    with zipfile.ZipFile(path) as zf:
        assert zf.testzip() is None
        root = ET.fromstring(zf.read("3D/3dmodel.model"))
    unit = {"millimeter": 1.0, "inch": 25.4, "centimeter": 10.0}[root.get("unit")]
    base = {m.get("id"): [b.get("displaycolor") for b in m] for m in root.iter(CORE + "basematerials")}
    objects = {}
    for o in root.iter(CORE + "object"):
        v = np.array([[float(p.get(k)) for k in "xyz"] for p in o.iter(CORE + "vertex")])
        rows = list(o.iter(CORE + "triangle"))
        t = np.array([[int(r.get(k)) for k in ("v1", "v2", "v3")] for r in rows])
        objects[o.get("id")] = {"name": o.get("name"), "v": v, "t": t, "color": base[o.get("pid")][int(o.get("pindex"))] if o.get("pid") else None}
    out = []
    for item in root.iter(CORE + "item"):
        o = objects[item.get("objectid")]
        m = np.array([float(x) for x in (item.get("transform") or "1 0 0 0 1 0 0 0 1 0 0 0").split()]).reshape(4, 3)
        out.append({**o, "v": (o["v"] @ m[:3] + m[3]) * unit, "object": item.get("objectid")})
    return out


def closed(t):
    seen = {}
    for a, b, c in t.tolist():
        for e in ((a, b), (b, c), (c, a)):
            seen[e] = seen.get(e, 0) + 1
    return all(n == 1 and seen.get((b, a)) == 1 for (a, b), n in seen.items())


def volume(v, t):
    p = v[t]
    return float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6.0)


def meshes(doc):
    from app.doc.service import service
    from app.meshes import store

    d = service.get(doc.id).drawing
    out = {}
    for e in d.ordered_entities():
        if e.kind == "meshbody":
            m = store.load(d, e)
            out[e.handle] = (e, m.v + np.array(e.offset), m.t)
    return out


def bring(doc, tmp_path, triangles, name, color=None):
    path = tmp_path / ("%s.stl" % name)
    path.write_text(stl_text(triangles, name))
    before = {e["handle"] for e in doc.entities()}
    result(doc, "import", path=str(path))
    handle = next(e["handle"] for e in doc.entities() if e["handle"] not in before)
    if color:
        from app.doc.service import service

        service.get(doc.id).drawing.get(handle).rgb = color
    return handle


def test_a_plate_in_3mf_keeps_names_colours_places_and_closed_bodies(docs, tmp_path, data_dir):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (30, 20, 10)), "red box")
    from app.doc.service import service

    red = doc.entities()[0]["handle"]
    service.get(doc.id).drawing.get(red).rgb = [1.0, 0.0, 0.0]
    bring(doc, tmp_path, box_triangles((50, 0, 0), (60, 10, 40)), "blue tower", [0.0, 0.0, 1.0])
    plate = result(doc, "printplace")["plate"]
    result(doc, "printcopies", body=red, count=3)
    for unit, name in (("mm", "a"), ("in", "b")):
        out = data_dir / ("%s.3mf" % name)
        got = result(doc, "additiveexport", plate=plate, file=str(out), unit=unit)
        assert got["warnings"] == []
        items = read_3mf(out)
        assert sorted((i["name"], i["color"][:7]) for i in items) == [("blue tower", "#0000FF")] + [("red box", "#FF0000")] * 3
        assert len({i["object"] for i in items}) == 2
        for i in items:
            assert closed(i["t"])
            assert volume(i["v"], i["t"]) == pytest.approx(6000.0 if i["name"] == "red box" else 4000.0, rel=1e-6)
            assert i["v"][:, 2].min() == pytest.approx(0.0, abs=1e-6)
            assert i["v"][:, :2].min() >= 0 and i["v"][:, :2].max() <= 220
        for a, b in itertools.combinations(items, 2):
            apart = np.maximum(a["v"][:, :2].min(0) - b["v"][:, :2].max(0), b["v"][:, :2].min(0) - a["v"][:, :2].max(0))
            assert apart.max() >= 4.0 - 0.6


def test_an_open_body_is_named_when_the_plate_is_written(docs, tmp_path, data_dir):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (30, 20, 10))[:-1], "torn")
    got = result(doc, "additiveexport", file=str(data_dir / "torn.3mf"))
    assert "torn is not a closed body" in got["warnings"][0]
    assert any("not a closed body" in line for line in result(doc, "printcheck")["advice"])


def tee():
    return prism_triangles([(10, 0), (20, 0), (20, 20), (30, 20), (30, 25), (0, 25), (0, 20), (10, 20)], 0.0, 12.0)


def test_the_overhang_of_a_t_is_measured_and_goes_away_in_the_best_position(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, tee(), "tee")
    before = result(doc, "printcheck")
    row = before["items"][0]
    assert row["overhang_area_mm2"] == pytest.approx(2 * 10 * 12, rel=1e-6)
    assert row["support_volume_mm3"] == pytest.approx(2 * 10 * 12 * 20, rel=0.02)
    assert row["bed_contact_mm2"] == pytest.approx(120, rel=1e-6)
    result(doc, "printplace")
    after = result(doc, "printcheck")["items"][0]
    assert after["overhang_area_mm2"] == 0.0
    assert after["bed_contact_mm2"] >= 350 - 1e-6
    doc.command("undo")
    assert result(doc, "printcheck")["items"][0]["overhang_area_mm2"] == pytest.approx(240, rel=1e-6)


def pyramid_on_its_tip():
    a, b, c, d, tip = (0, 0, 12), (40, 0, 12), (40, 40, 12), (0, 40, 12), (20, 20, 0)
    return [(a, b, c), (a, c, d), (b, a, tip), (c, b, tip), (d, c, tip), (a, d, tip)]


def triangles_of(solid):
    m = solid.to_mesh()
    return [tuple(map(tuple, m.vert_properties[t][:, :3].tolist())) for t in m.tri_verts]


def cup():
    return triangles_of(mf.Manifold.cube((40, 40, 30)) - mf.Manifold.cube((34, 34, 28)).translate((3, 3, -1)))


@pytest.mark.parametrize("shape,bed", [(pyramid_on_its_tip, 1600.0), (cup, 1600.0)], ids=["pyramid", "cup"])
def test_the_best_position_stands_on_the_broad_side_without_support(docs, tmp_path, shape, bed):
    doc = open_mesh(docs, tmp_path, shape(), "part")
    assert result(doc, "printcheck")["items"][0]["overhang_area_mm2"] > 100
    result(doc, "printplace")
    row = result(doc, "printcheck")["items"][0]
    assert row["overhang_area_mm2"] == 0.0
    assert row["bed_contact_mm2"] == pytest.approx(bed, rel=1e-6)


def test_a_thin_wall_is_found_with_its_area_and_thickness(docs, tmp_path):
    fin = triangles_of(mf.Manifold.cube((40, 30, 5)) + mf.Manifold.cube((0.6, 30, 21)).translate((10, 0, 4)))
    doc = open_mesh(docs, tmp_path, fin, "fin")
    row = result(doc, "printcheck", wall=0.8)["items"][0]
    assert row["thinnest_mm"] == pytest.approx(0.6, abs=0.002)
    assert row["thin_area_mm2"] == pytest.approx(2 * 20 * 30, rel=0.03)
    assert result(doc, "printcheck", wall=0.5)["items"][0]["thin_area_mm2"] == 0.0


def test_the_view_holds_every_triangle_with_its_kind(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, tee(), "tee")
    plate = result(doc, "printcheck")["plate"]
    raw = doc.get("/additive/plates/%s/look" % plate).content
    n = struct.unpack("<I", raw[:4])[0]
    rep, data = json.loads(raw[4:4 + n]), raw[4 + n:]
    assert data[:4] == b"FPV1"
    count, w, d = struct.unpack("<Iff", data[4:16])
    tri = np.frombuffer(data, "<f4", count * 9, 16).reshape(-1, 3, 3)
    kind = np.frombuffer(data, "<u1", count, 16 + count * 36)
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1) / 2
    assert (w, d) == (220, 220)
    assert area[kind == 2].sum() == pytest.approx(rep["overhang_area_mm2"], rel=1e-4)
    assert volume(tri.reshape(-1, 3).astype(float), np.arange(count * 3).reshape(-1, 3)) == pytest.approx((200 + 150) * 12, rel=1e-4)


def test_copies_that_find_no_room_go_on_a_second_plate(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (90, 90, 5)), "tile")
    body = doc.entities()[0]["handle"]
    out = result(doc, "printcopies", body=body, count=6)
    assert len(out["plates"]) == 2 and out["too_large"] == []
    plates = doc.get("/additive")["plates"]
    assert sorted(len(p["items"]) for p in plates) == [2, 4]
    for p in plates:
        rep = result(doc, "printcheck", plate=p["id"])
        assert rep["overlaps"] == [] and rep["on_plate"]


def test_a_new_part_is_taken_on_the_plate_and_a_deleted_one_goes_off(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (20, 20, 5)), "one")
    first = doc.entities()[0]["handle"]
    result(doc, "printcheck")
    second = bring(doc, tmp_path, box_triangles((30, 0, 0), (50, 20, 5)), "two")
    result(doc, "erase", handles=[first])
    out = result(doc, "printfill")
    assert (out["added"], out["removed"]) == (1, 1)
    assert [i["body"] for i in doc.get("/additive")["plates"][0]["items"]] == [second]


def test_a_part_larger_than_the_bed_is_split_into_closed_pieces_with_pins(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (500, 120, 40)), "beam")
    body = doc.entities()[0]["handle"]
    assert "too large" in " ".join(result(doc, "printcheck")["advice"])
    out = result(doc, "printsplit", body=body, gap=0.2)
    assert len(out["pieces"]) == 3 and len(out["pins"]) == 4 and out["cuts_without_pins"] == []
    held = meshes(doc)
    parts = [volume(held[h][1], held[h][2]) for h in out["pieces"]]
    assert all(closed(held[h][2]) for h in out["pieces"] + out["pins"])
    assert sum(parts) == pytest.approx(500 * 120 * 40 - 4 * math.pi * 2.7**2 * 16, rel=1e-5)
    pin = held[out["pins"][0]][1]
    assert np.ptp(pin[:, 0]) == pytest.approx(5.0, abs=1e-6)
    assert not next(e for e in doc.entities() if e["handle"] == body).get("visible", True)
    for p in doc.get("/additive")["plates"]:
        rep = result(doc, "printcheck", plate=p["id"])
        assert rep["fits"] and rep["on_plate"] and rep["overlaps"] == []
    doc.command("undo")
    assert [e["handle"] for e in doc.entities()] == [body]


def overlap_and_gap(a, b):
    x, y = lib.solid(*a), lib.solid(*b)
    return (x ^ y).volume(), x.min_gap(y, 5.0)


@pytest.mark.parametrize("gap", [0.1, 0.2])
def test_a_printed_nut_turns_on_its_screw_with_the_gap_that_was_set(docs, gap):
    doc = docs()
    out = result(doc, "printthread", kind="pair", size="M10", length=25, gap=gap)
    held = meshes(doc)
    (_e, sv, st), (_f, nv, nt) = (held[h] for h in out["handles"])
    assert closed(st) and closed(nt)
    pitch = out["pitch_mm"]
    assert pitch == 1.5
    head = 25.0
    top = sv[:, 2].max()
    base = top - head
    middle = (nv.min(axis=0) + nv.max(axis=0)) / 2
    high = np.ptp(nv[:, 2])
    nut = nv - [middle[0], middle[1], nv[:, 2].max()]
    for up in (high + 3.0, high + 6.4):
        turn = 2 * math.pi * up / pitch
        c, s = math.cos(turn), math.sin(turn)
        on = nut @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + [0, 0, base + up]
        shared, apart = overlap_and_gap((sv, st), (on, nt))
        assert shared == pytest.approx(0.0, abs=1e-6)
        assert apart == pytest.approx(gap, abs=0.012)
        wrong = nut @ np.array([[-c, -s, 0], [s, -c, 0], [0, 0, 1]]) + [0, 0, base + up]
        assert overlap_and_gap((sv, st), (wrong, nt))[0] > 1.0


def test_the_thread_has_the_volume_of_the_metric_profile(docs):
    doc = docs()
    result(doc, "printthread", kind="rod", diameter=20, pitch=2.5, length=50, gap=0)
    (_e, v, t), = meshes(doc).values()
    h = 2.5 * math.sqrt(3) / 2
    z = np.linspace(-1.25, 1.25, 200001)
    r = np.clip(10 - (np.abs(z) - 2.5 / 16) / math.tan(math.radians(30)), 10 - 0.625 * h, 10)
    whole = float(np.mean(math.pi * r**2) * 50)
    ends = whole - volume(v, t)
    assert closed(t)
    assert 0 < ends < 2 * math.pi * 20 * 1.8**2 / 2 * 1.3
    assert np.ptp(v[:, 0]) == pytest.approx(20, abs=0.02)


def test_a_threaded_hole_is_cut_into_a_part_and_takes_a_screw(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (30, 30, 12)), "block")
    body = doc.entities()[0]["handle"]
    out = result(doc, "printthread", kind="hole", body=body, size="M8", at=[15, 15, 12], gap=0.2)
    _e, v, t = meshes(doc)[body]
    assert closed(t)
    major, minor = 4.1**2 * math.pi * 12, (4.1 - 0.625 * 1.25 * math.sqrt(3) / 2) ** 2 * math.pi * 12
    assert minor < 30 * 30 * 12 - volume(v, t) == pytest.approx(out["removed_mm3"], abs=0.01) and out["removed_mm3"] < major * 1.1
    screw = result(doc, "printthread", kind="rod", size="M8", length=30, gap=0.2)["handles"][0]
    _s, sv, st = meshes(doc)[screw]
    found = []
    for turn in range(0, 360, 40):
        a = math.radians(turn)
        c, s = math.cos(a), math.sin(a)
        placed = sv @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) + [15, 15, -9]
        found.append((lib.solid(placed, st) ^ lib.solid(v, t)).volume())
    assert min(found) == pytest.approx(0.0, abs=1e-6) and max(found) > 1.0
    assert "does not meet" in refused(doc, "printthread", kind="hole", body=body, size="M8", at=[200, 15, 12], length=10)


def test_a_lid_is_cut_free_with_an_even_gap(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (40, 40, 20)), "block")
    outer = doc.entities()[0]["handle"]
    inner = bring(doc, tmp_path, box_triangles((10, 10, 5), (30, 30, 30)), "core")
    assert result(doc, "printgap", body=outer, other=inner)["overlap_mm3"] == pytest.approx(20 * 20 * 15, rel=1e-6)
    result(doc, "printplay", parts=0.25)
    out = result(doc, "printfit", body=outer, tool=inner)
    assert out["gap_mm"] == 0.25
    g = 0.25
    boxed = 20 * 20 * 15 + g * (20 * 20 + 4 * 20 * 15) + math.pi * g * g / 4 * (4 * 20 + 4 * 15) + math.pi * g**3 / 6 * 4
    assert out["removed_mm3"] == pytest.approx(boxed, rel=1e-3)
    assert result(doc, "printgap", body=outer, other=inner)["gap_mm"] == pytest.approx(0.25, abs=4e-3)
    path = tmp_path / "kept.fcad"
    result(doc, "saveas", path=str(path))
    again = docs.open(path)
    assert result(again, "printgap", body=outer, other=inner)["gap_mm"] == pytest.approx(0.25, abs=4e-3)
    assert again.get("/additive/setup")["play"]["parts"] == 0.25


@pytest.mark.skipif(sys.platform == "win32", reason="the stand-in slicer is a shell script")
def test_the_plate_is_opened_in_the_chosen_slicer(docs, tmp_path):
    doc = open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (30, 20, 10)), "box")
    seen = tmp_path / "seen.txt"
    tool = tmp_path / "my-slicer"
    tool.write_text('#!/bin/sh\nprintf "%%s" "$1" > "%s"\nsleep 2\n' % seen)
    assert "not a program" in doc.engine.raw("POST", doc.url("/additive/slicer"), json={"program": str(tool)}).text
    tool.chmod(0o755)
    assert doc.post("/additive/slicer", {"program": str(tool)})["ready"]
    out = result(doc, "sendtoslicer")
    assert out["program"] == "my-slicer"
    assert seen.read_text() == out["path"]
    assert volume(read_3mf(out["path"])[0]["v"], read_3mf(out["path"])[0]["t"]) == pytest.approx(6000, rel=1e-6)
    doc.post("/additive/slicer", {"program": ""})


def test_a_desktop_entry_is_read_as_the_system_reads_it():
    from app.additive import handoff

    assert handoff.words_of("/usr/bin/flatpak run --file-forwarding org.example.Slicer @@ %F @@", "/a b/p.3mf") == ["/usr/bin/flatpak", "run", "--file-forwarding", "org.example.Slicer", "/a b/p.3mf"]
    assert handoff.words_of('"/opt/My Slicer/run" --single-instance %f', "/p.3mf") == ["/opt/My Slicer/run", "--single-instance", "/p.3mf"]
    assert handoff.words_of("slicer", "/p.3mf") == ["slicer", "/p.3mf"]


def test_wrong_sizes_are_refused_in_plain_words(docs):
    doc = docs()
    assert "Give a size" in refused(doc, "printthread", kind="nut")
    assert "leaves too little" in refused(doc, "printthread", kind="nut", size="M3", gap=0.4)
    assert "between 0 and 2" in refused(doc, "printplay", parts=9)
    assert doc.entities() == []


@pytest.mark.kernel
def test_a_solid_gets_a_threaded_hole_as_a_mesh_in_its_place(docs, kernel, data_dir):
    doc = docs()
    result(doc, "setvar", name="INSUNITS", value=4)
    box = result(doc, "box", corner=[0, 0, 0], size=[30, 30, 12])["handle"]
    result(doc, "printcheck")
    out = result(doc, "printthread", kind="hole", body=box, size="M8", at=[15, 15, 12])
    assert out["replaced"] == box
    shown = {e["handle"]: e.get("visible", True) for e in doc.entities()}
    assert shown[box] is False and shown[out["handle"]] is True
    assert [i["body"] for i in doc.get("/additive")["plates"][0]["items"]] == [out["handle"]]
    result(doc, "additiveexport", file=str(data_dir / "hole.3mf"))
    item, = read_3mf(data_dir / "hole.3mf")
    assert closed(item["t"])
    assert volume(item["v"], item["t"]) == pytest.approx(30 * 30 * 12 - out["removed_mm3"], rel=1e-6)
    doc.command("undo")
    assert [(e["handle"], e.get("visible", True)) for e in doc.entities()] == [(box, True)]


@pytest.mark.kernel
def test_a_round_solid_is_written_closed_and_true_to_size(docs, kernel, data_dir):
    doc = docs()
    result(doc, "setvar", name="INSUNITS", value=4)
    result(doc, "cylinder", center=[0, 0, 0], radius=20, height=10)
    result(doc, "additiveexport", file=str(data_dir / "round.3mf"))
    item, = read_3mf(data_dir / "round.3mf")
    assert closed(item["t"])
    assert volume(item["v"], item["t"]) == pytest.approx(math.pi * 400 * 10, rel=2e-3)


def test_looking_at_a_plate_does_not_wait_for_another_job(docs, tmp_path):
    from app.additive import jobs

    doc = open_mesh(docs, tmp_path, tee(), "tee")
    result(doc, "printcheck")
    with jobs.activity(doc.id, "slice"):
        assert result(doc, "printcheck")["overhang_area_mm2"] == pytest.approx(240, rel=1e-6)
