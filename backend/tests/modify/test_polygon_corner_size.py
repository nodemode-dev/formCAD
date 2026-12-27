"""A chamfer or a round corner on a polygon in a sketch keeps the size that was asked for, and the other sides stay."""
import math

import pytest

from tests.solids.test_sketch_keeps_shape import ent, segments


@pytest.mark.parametrize("kind, what", [("chamfer", {"d1": 5, "d2": 5}), ("fillet", {"radius": 5})])
def test_cutting_a_corner_of_a_hexagon_in_a_sketch(doc, kind, what):
    doc.type("PARTSKETCH", "XY")
    doc.type("POLYGON", "6", "0,0", "I", "30")
    h = doc.handles()[-1]
    was = [s[0] for s in segments(ent(doc, h))]
    a, b, c = was[0], was[1], was[2]
    close = lambda p, q: [(p[k] * 3 + q[k]) / 4 for k in (0, 1)]
    out = doc.command(kind, first={"handle": h, "point": close(b, a)}, second={"handle": h, "point": close(b, c)}, **what)
    assert not out["error"], out["error"]
    now = [s[0] for s in segments(ent(doc, h))]
    assert len(now) == 7
    for p in was:
        if p is not b:
            assert min(math.dist(p, q) for q in now) < 1e-6
    back = 5 if kind == "chamfer" else 5 * math.tan(math.radians(30))
    assert sorted(math.dist(b, q) for q in now)[:2] == pytest.approx([back, back], abs=1e-6)
