import pytest


def test_a_typed_height_frees_a_wall_bound_to_a_storey_and_all_its_numbers_agree(doc):
    upper = doc.post("/building/storeys", {"name": "Upper", "elevation": 4000, "height": 3000})["result"]["id"]
    wall = doc.post("/building/elements", {"kind": "wall", "storey": "L0", "start": [0, 0], "end": [5000, 0], "thickness": 200, "top": {"storey": upper, "offset": 0}})["result"]["id"]

    def numbers():
        p = doc.post("/bim/models/B/props", {"ids": [wall]})["elements"][0]
        return p["psets"]["FormCAD_Parameters"]["height"], p["qtos"]["FormCAD_Wall"]["Height_mm"], p["qtos"]["FormCAD_Volume"]["Volume_m3"]

    assert numbers() == pytest.approx((4000, 4000, 5 * 0.2 * 4))
    doc.patch("/building/elements/%s" % wall, {"height": 6000})
    assert numbers() == pytest.approx((6000, 6000, 5 * 0.2 * 6))
    doc.undo()
    assert numbers() == pytest.approx((4000, 4000, 5 * 0.2 * 4))
