"""Nested sheets for a router and the order of the cuts, read back from the written program."""
import math

import pytest

from tests.manufacture.controls import read
from tests.manufacture.helpers import box_triangles, inside, open_mesh
from tests.manufacture.test_nesting import outlines

PARTS = [{"name": "side", "qty": 4, "loops": [{"pts": [[0, 0], [120, 0], [120, 60], [0, 60]]}, {"circle": {"c": [30, 30], "r": 12}, "outer": False}, {"pts": [[70, 20], [100, 20], [100, 40], [70, 40]], "outer": False}]},
         {"name": "foot", "qty": 6, "loops": [{"pts": [[0, 0], [50, 0], [25, 40]]}]}]


@pytest.fixture()
def sheet_doc(docs, tmp_path):
    return open_mesh(docs, tmp_path, box_triangles((0, 0, 0), (1, 1, 1)), "blank")


def nest(doc, **more):
    body = {"parts": PARTS, "sheets": [{"width": 400, "height": 300, "qty": 2}], "margin": 10.0, "clearance": 2.0, "kerf": 6.0, "seconds": 3.0, "restarts": 2, "seed": 3}
    return doc.post("/cam/nest", dict(body, **more))


@pytest.mark.parametrize("post", ["linuxcnc", "grbl", "mach3"])
def test_a_router_goes_down_in_steps_through_the_board_and_frees_a_part_last(sheet_doc, data_dir, post):
    res = nest(sheet_doc)
    assert res["unplaced"] == []
    proc = {"kind": "router", "kerf": 6.0, "feed": 2500.0, "pierce_feed": 600.0, "thickness": 18.0, "pass_depth": 5.0, "z_clearance": 10.0}
    files = sheet_doc.post("/cam/nests/%s/export" % res["id"], {"process": proc, "post": post, "path": str(data_dir / ("board-%s.nc" % post))})["files"]
    c = read(open(files[0]["path"]).read(), post)
    assert [f for f in c.faults if "without the tool length" not in f[1]] == []
    flat = [s for s in c.steps if s.kind in (1, 2, 3) and s.start[2] == s.end[2]]
    assert sorted({s.end[2] for s in flat}) == [-18.0, -13.5, -9.0, -4.5]
    assert all(s.end[2] <= s.start[2] or s.start[:2] == s.end[:2] for s in c.steps if None not in s.start)
    assert all(s.start[2] == 10.0 for s in c.steps if s.kind == 0 and None not in s.start and math.dist(s.start[:2], s.end[:2]) > 1e-6)
    _, polys = outlines(sheet_doc, res["id"], 1)
    last = {}
    for name, poly in polys:
        box = (min(p[0] for p in poly), min(p[1] for p in poly), max(p[0] for p in poly), max(p[1] for p in poly))
        within = [i for i, s in enumerate(flat) if inside(s.end, poly)]
        around = [i for i, s in enumerate(flat) if not inside(s.end, poly) and box[0] - 3.1 < s.end[0] < box[2] + 3.1 and box[1] - 3.1 < s.end[1] < box[3] + 3.1 and min(abs(s.end[0] - box[0]), abs(s.end[0] - box[2]), abs(s.end[1] - box[1]), abs(s.end[1] - box[3])) < 3.1]
        if name == "side":
            assert within and max(within) < max(around)
            last[box] = max(around)
    assert last


def test_a_part_with_grain_is_only_turned_by_half_and_bad_spots_stay_free(sheet_doc):
    knot = [[150, 100], [200, 100], [200, 150], [150, 150]]
    res = nest(sheet_doc, rotations=[0, 180], defects=[knot])
    placed = 0
    for sheet in range(1, res["sheet_count"] + 1):
        _, polys = outlines(sheet_doc, res["id"], sheet)
        for name, poly in polys:
            placed += 1
            if name == "side":
                assert max(p[0] for p in poly) - min(p[0] for p in poly) == pytest.approx(120.0, abs=0.01)
            if name == "foot":
                assert max(p[1] for p in poly) - min(p[1] for p in poly) == pytest.approx(40.0, abs=0.01)
            if sheet == 1:
                assert not any(inside(q, poly) for q in ([155, 105], [195, 105], [175, 125], [155, 145], [195, 145]))
                assert not any(150 < x < 200 and 100 < y < 150 for x, y in poly)
    assert placed == 10
