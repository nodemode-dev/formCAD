import math

import pytest

from tests.solids import kit

pytestmark = pytest.mark.kernel


def removed(doc, params):
    kit.metric(doc)
    kit.box(doc, 40, 40, 20)
    before = kit.volume(doc)
    kit.sketch(doc, "XY", ("POINT", "20,20"), offset=20)
    sketch = kit.tree(doc)["features"][-1]["id"]
    kit.add(doc, "hole", params, {"sketch": {"kind": "sketch", "id": sketch}})
    return before - kit.volume(doc)


def test_an_m6_counterbore_and_a_one_to_sixteen_taper_remove_the_volumes_of_their_printed_sizes(docs, kernel):
    through, head, deep = 6.6, 11.0, 6.8
    bore = math.pi / 4 * (through**2 * 20 + (head**2 - through**2) * deep)
    assert removed(docs(), {"kind": "counterbore", "size": "M6", "end": "through"}) == pytest.approx(bore, rel=1e-6)

    wide, length = 5.0, 12.0
    narrow = wide - length / 32
    cone = math.pi * length / 3 * (wide**2 + wide * narrow + narrow**2)
    assert removed(docs(), {"kind": "tapered", "diameter": 10, "depth": 12}) == pytest.approx(cone, rel=1e-6)
