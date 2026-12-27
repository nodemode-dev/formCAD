import pytest

from app.bodies import materials
from tests.solids import kit

SOUND = {
    "Structural steel": (7800, 7900, 195, 215), "Carbon and alloy steel": (7650, 7900, 195, 215), "Cast iron": (7000, 7300, 80, 180),
    "Stainless steel": (7650, 8050, 190, 215), "Aluminium alloy": (2600, 2850, 65, 75), "Copper alloy": (7500, 8960, 90, 130), "Plastic": (850, 2250, 0.01, 12), "Wood": (350, 1100, 2, 20),
}


def test_every_family_of_everyday_material_is_there_with_values_in_its_physical_range():
    rows = materials.library()["materials"]
    assert len({r["id"] for r in rows}) == len({r["name"] for r in rows}) == len(rows) > 70
    for family, (light, heavy, soft, stiff) in SOUND.items():
        mine = [r for r in rows if r["category"] == family]
        assert len(mine) >= 4, family
        for r in mine:
            assert light <= r["density"] <= heavy and soft <= r["youngs_modulus"] <= stiff and 0.2 <= r["poissons_ratio"] < 0.5, r["name"]
            assert r["provenance"]


@pytest.mark.parametrize("asked, name", [("S235", "Structural steel S235"), ("1.4301", "Stainless steel 304"), ("c45", "Carbon steel 1045"), ("GG25", "Grey cast iron GJL-250"), ("316L", "Stainless steel 316L"), ("steel-4140", "Alloy steel 4140")])
def test_a_material_is_found_by_its_grade_its_number_or_its_id(asked, name):
    assert materials.find(asked)["name"] == name


@pytest.mark.kernel
def test_a_steel_plate_weighs_what_its_volume_and_density_give(doc):
    kit.metric(doc)
    kit.box(doc, 200, 100, 10)
    body = kit.bodies(doc)[0]["handle"]
    assert doc.command("material", handles=[body], material="S355")["result"]["assigned"][0]["material"] == "Structural steel S355"
    assert kit.mass(doc)["mass"] == pytest.approx(0.2 * 0.1 * 0.01 * 7850, rel=1e-9)


def test_an_own_material_keeps_its_value_when_the_library_later_brings_one_of_the_same_name(engine):
    d = engine.new_doc()
    own = materials.clean_row({"name": "Oak", "density": 650, "youngs_modulus": 11, "poissons_ratio": 0.3})
    materials.write_user([own])
    try:
        assert [r["density"] for r in materials.library()["materials"] if r["name"] == "Oak"] == [650.0]
    finally:
        materials.user_path().unlink()
        engine.raw("POST", d.url("/close"), json={"force": True})
