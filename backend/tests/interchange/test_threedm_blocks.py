from collections import Counter

import pytest

pytestmark = pytest.mark.kernel

BOLT = 2.0 * 2.0 * 10.0
PLATE = 50.0 * 50.0 * 5.0


def test_nested_mirrored_and_stretched_blocks_come_in_whole_and_a_missing_one_is_named(engine, fixtures):
    done = engine.post("/api/interchange/open", {"path": str(fixtures / "interchange/blocks-nested.3dm")})
    solids = engine.get("/api/docs/%s/bodies" % done["id"])["bodies"]
    boxes = [b["summary"]["bbox"] for b in solids]
    volumes = Counter(round((b[3] - b[0]) * (b[4] - b[1]) * (b[5] - b[2]), 1) for b in boxes)
    assert volumes == {BOLT: 7, PLATE: 3, 2 * BOLT: 3, 2 * PLATE: 1}
    assert Counter(e["kind"] for e in engine.get("/api/docs/%s/snapshot" % done["id"])["entities"])["line"] == 10
    assert done["notes"]["counts"]["block placements"] == 5
    assert sum(done["notes"]["converted"].values()) == 4
    assert any("not in the file" in w for w in done["notes"]["warnings"])
