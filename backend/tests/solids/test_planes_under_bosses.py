import math

import pytest

from tests.solids import kit
from tests.solids.test_reference_planes import plane, top_face

pytestmark = pytest.mark.kernel
DISC = math.pi * 100


@pytest.fixture()
def part(doc):
    kit.metric(doc)
    return doc


def level(part, name):
    row = next(r for r in part.get("/refgeo")["items"] if r["name"] == name)
    return row["status"], row["geometry"]["origin"][2]


def disc_on(part, name, **params):
    part.command("partsketch", plane=name, name="Disc")
    part.type("CIRCLE", "30,20", "10")
    part.type("PARTSKETCHDONE")
    out = part.command("featextrude", sketch="Disc", **params)["result"]
    assert out["state"]["status"] in ("ok", "warning"), out["state"]
    return out["id"]


@pytest.mark.parametrize("way", [{"params": {"end1": "next", "flip": True}}, {"depth1": 10, "flip": True}, {"depth1": 12, "flip": True}])
def test_a_plane_over_a_face_stays_with_it_when_a_boss_from_the_plane_covers_that_face(part, way):
    box = kit.box(part, 60, 40, 40)
    plane(part, "offset", name="Over", plane=top_face(part), distance=10)
    boss = disc_on(part, "Over", **way)
    for high in (50, 65, 30, 40):
        part.command("featedit", id=box, params={"depth1": high})
        assert level(part, "Over") == ("ok", pytest.approx(high + 10))
        assert kit.status(part, boss) == "ok"
        assert kit.volume(part) == pytest.approx(60 * 40 * high + DISC * 10, rel=1e-6)


def test_a_boss_as_wide_as_the_part_may_swallow_the_face_its_plane_stands_on(part, engine, tmp_path):
    box = kit.box(part, 60, 40, 40)
    plane(part, "offset", name="Over", plane=top_face(part), distance=10)
    plane(part, "offset", name="Higher", plane="Over", distance=5)
    part.command("partsketch", plane="Over", name="Lid")
    part.type("RECTANG", "0,0", "60,40")
    part.type("PARTSKETCHDONE")
    part.command("featextrude", sketch="Lid", depth1=10, flip=True)
    part.command("featedit", id=box, params={"depth1": 55})
    assert level(part, "Over") == ("ok", pytest.approx(65)) and level(part, "Higher") == ("ok", pytest.approx(70))
    assert kit.volume(part) == pytest.approx(60 * 40 * 65, rel=1e-6)
    path = tmp_path / "lid.fcad"
    part.save(str(path))
    engine.raw("POST", part.url("/close"), json={"force": True})
    again = engine.open_doc(path)
    try:
        again.command("featedit", id=box, params={"depth1": 70})
        assert level(again, "Over") == ("ok", pytest.approx(80))
        assert kit.volume(again) == pytest.approx(60 * 40 * 80, rel=1e-6)
    finally:
        engine.raw("POST", again.url("/close"), json={"force": True})
