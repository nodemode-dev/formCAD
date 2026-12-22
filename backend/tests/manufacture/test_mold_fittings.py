import math

import pytest

from tests.support.engine import Refused

pytestmark = pytest.mark.kernel


def test_a_cooling_channel_takes_its_own_volume_out_of_the_core_and_one_through_the_part_is_refused(doc, kernel):
    doc.set_var("INSUNITS", 4)
    doc.command("box", corner=[-15, -10, -5], size=[30, 20, 10])
    doc.put("/mold/settings", {"margin": 20.0, "cavity_margin": 25.0, "core_margin": 25.0, "height": 0.0})
    before = doc.post("/mold/split", {})["pieces"]["core"]["volume"]
    row = {"kind": "channel", "side": "core", "points": [[-10, -25], [-10, 25]], "diameter": 8}
    after = doc.post("/mold/fittings", {**row, "level": 15})["split"]["pieces"]["core"]["volume"]
    assert before - after == pytest.approx(math.pi * 4**2 * 60, rel=1e-5)
    with pytest.raises(Refused) as err:
        doc.post("/mold/fittings", {**row, "level": 3})
    assert "through the part" in str(err.value)
