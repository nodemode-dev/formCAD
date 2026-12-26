"""The scene of a large drawing travels as numbers. Read here with plain struct and json, it must hold what the JSON answer holds."""

import json
import math
import random
import struct

import pytest

from app.cmd.grips import grips_of
from app.display import shapes, state
from app.display.resolve import Context
from app.doc.service import service
from tests.support.engine import Doc

MEDIA = "application/x-formcad-scene"


def _dxf(n):
    rnd = random.Random(7)
    out = ["0", "SECTION", "2", "ENTITIES"]
    for i in range(n):
        x, y = rnd.uniform(-5e4, 5e4), rnd.uniform(-5e4, 5e4)
        lay = ["8", "L%d" % (i % 5), "62", str(1 + i % 7)]
        kind = i % 7
        if kind in (0, 1):
            out += ["0", "LINE", *lay, "10", repr(x), "20", repr(y), "11", repr(x + rnd.uniform(-9, 9)), "21", repr(y + rnd.uniform(-9, 9))]
        elif kind == 2:
            out += ["0", "CIRCLE", *lay, "10", repr(x), "20", repr(y), "40", repr(rnd.uniform(0.1, 30))]
        elif kind == 3:
            out += ["0", "ARC", *lay, "10", repr(x), "20", repr(y), "40", repr(rnd.uniform(0.1, 30)), "50", repr(rnd.uniform(0, 360)), "51", repr(rnd.uniform(0, 360))]
        elif kind in (4, 5):
            count = rnd.randint(2, 6)
            out += ["0", "LWPOLYLINE", *lay, "90", str(count), "70", str(rnd.randint(0, 1))]
            for _ in range(count):
                out += ["10", repr(x + rnd.uniform(-9, 9)), "20", repr(y + rnd.uniform(-9, 9))]
                if kind == 5:
                    out += ["42", repr(rnd.choice([0.0, rnd.uniform(-1.5, 1.5)]))]
        else:
            out += ["0", "TEXT", *lay, "10", repr(x), "20", repr(y), "40", "2.5", "1", "Room %d" % i]
    return "\n".join(out + ["0", "ENDSEC", "0", "EOF"]) + "\n"


@pytest.fixture()
def mixed(engine, tmp_path):
    path = tmp_path / "mixed.dxf"
    path.write_text(_dxf(2100), encoding="ascii")
    answer = engine.post("/api/interchange/open", {"path": str(path)})
    summary = answer.get("doc") or answer
    yield Doc(engine, summary)
    engine.raw("POST", "/api/docs/%s/close" % summary["id"], json={"force": True})


def _read(raw):
    """An independent reader: struct and json only."""
    assert raw[:4] == b"FCS1"
    size = struct.unpack_from("<I", raw, 4)[0]
    head = json.loads(raw[8:8 + size])
    at = 8 + size
    assert at % 8 == 0
    pack = head["pack"]
    cols = {}
    for name in ("line", "circle", "arc", "poly"):
        n = pack["cols"][name][1]
        cols[name] = list(struct.unpack_from("<%dd" % n, raw, at))
        at += 8 * n
    pool = list(struct.unpack_from("<%dd" % pack["pool"], raw, at))
    at += 8 * pack["pool"]
    styles = {}
    for name in ("line", "circle", "arc", "poly"):
        n = pack["cols"][name][0]
        styles[name] = list(struct.unpack_from("<%dI" % n, raw, at))
        at += 4 * n
    assert at == len(raw)
    got = {}
    for name, width in (("line", 6), ("circle", 5), ("arc", 11)):
        rows = [cols[name][i:i + width] for i in range(0, len(cols[name]), width)]
        for r, s in zip(rows, styles[name], strict=True):
            geom = {"line": lambda r: {"type": "line", "p1": r[2:4], "p2": r[4:6]}, "circle": lambda r: {"type": "circle", "c": r[2:4], "r": r[4]},
                    "arc": lambda r: {"type": "arc", "c": r[2:4], "r": r[4], "a0": r[5], "a1": r[6]}}[name](r)
            got[int(r[0])] = {"order": r[1], "geom": geom, "prims": [], **head["heads"][s]}
    p, i = cols["poly"], 0
    for s in styles["poly"]:
        n = int(p[i + 4])
        verts = [p[k:k + 3] + [0.0, 0.0] for k in range(i + 9, i + 9 + 3 * n, 3)]
        got[int(p[i])] = {"order": p[i + 1], "geom": {"type": "poly", "verts": verts, "closed": bool(p[i + 3]), "elev": p[i + 2]}, "prims": [], "bounds": p[i + 5:i + 9], **head["heads"][s]}
        i += 9 + 3 * n
    assert i == len(p)
    at = 0
    for item in head["items"]:
        prims = []
        for q in item["prims"]:
            if "n" not in q:
                prims.append(q)
                continue
            for _ in range(q.pop("k", 1)):
                prims.append({**{k: v for k, v in q.items() if k != "n"}, "pts": pool[at:at + q["n"]]})
                at += q["n"]
        got[item["h"]] = {**item, "prims": prims}
    assert at == len(pool)
    return head, got


def _get(doc, accept="application/json", **params):
    return doc.engine.raw("GET", doc.url("/display"), headers={"Accept": accept}, params=params)


def test_numbers_and_json_hold_the_same_scene(mixed):
    plain = _get(mixed)
    packed = _get(mixed, MEDIA)
    assert plain.headers["content-type"].startswith("application/json")
    assert packed.headers["content-type"] == MEDIA
    want = json.loads(plain.text)
    head, got = _read(packed.content)
    assert {k: head[k] for k in ("rev", "full", "space", "removed", "layers", "extents")} == {k: want[k] for k in ("rev", "full", "space", "removed", "layers", "extents")}
    assert len(got) == len(want["items"]) == 2100
    for item in want["items"]:
        mine = got[item["h"]]
        for key in ("order", "geom", "prims", "layer", "color", "color7", "lw", "lt", "tr", "plot"):
            assert mine[key] == item[key], (item["kind"], key)
        if "bounds" in mine:
            assert mine["bounds"] == item["bounds"]
    assert sum(head["pack"]["cols"][n][0] for n in ("line", "circle", "arc", "poly")) > 1600
    assert len(packed.content) < len(plain.content) * 0.6


def test_plain_objects_read_the_same_as_through_the_general_builders(mixed):
    doc = service.get(mixed.id)
    ctx = Context(doc, state.session_values())
    seen = {}
    for i, e in enumerate(doc.drawing.ents.values()):
        if e.kind not in ("line", "circle", "arc", "lwpolyline") or not e.owner == "model":
            continue
        entry = state.make_entry(e, ctx, 1024 * (i + 1), 3)
        item = json.loads(entry.js)
        geom, prims, _grips, box = shapes.build(e, ctx)
        assert item["geom"] == json.loads(json.dumps(geom))
        assert item["prims"] == json.loads(json.dumps(prims))
        assert item["grips"] == json.loads(json.dumps(grips_of(e)))
        assert item["bounds"] == list(box) == list(entry.bounds)
        assert (item["h"], item["kind"], item["order"], item["layer"]) == (e.handle, e.kind, 1024 * (i + 1), e.layer)
        assert entry.flat is not None
        seen[e.kind] = e
    assert set(seen) == {"line", "circle", "arc", "lwpolyline"}
    wide = seen["lwpolyline"]
    wide.const_width = 2.5
    entry = state.make_entry(wide, ctx, 1024, 3)
    assert entry.flat is None and json.loads(entry.js)["prims"][0]["t"] == "fill"


def test_only_what_changed_comes_after_an_edit_and_an_untouched_object_keeps_its_revision(mixed):
    before = json.loads(_get(mixed).text)
    circle = next(i for i in before["items"] if i["kind"] == "circle")
    mixed.type("MOVE")
    mixed.select(handles=[circle["h"]])
    mixed.type("", "0,0", "5,7")
    after = json.loads(_get(mixed, MEDIA, since=before["rev"]).text)
    assert not after["full"] and [i["h"] for i in after["items"]] == [circle["h"]]
    x, y = circle["geom"]["c"]
    assert after["items"][0]["geom"]["c"] == pytest.approx([x + 5, y + 7])
    assert math.isclose(after["items"][0]["bounds"][0], x + 5 - circle["geom"]["r"])
