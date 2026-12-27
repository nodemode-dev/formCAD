from app.sim import materials


def test_the_library_holds_sound_values_for_everyday_materials():
    rows = {m["id"]: m for m in materials.library()["materials"]}
    assert len(rows) == len(materials.raw()["materials"]) >= 60
    for m in rows.values():
        if m["E"] is None:
            continue
        assert 1e8 <= m["E"] <= 2.2e11 and 0.2 <= m["nu"] < 0.5 and 300 <= m["rho"] <= 9000, m["id"]
        assert 0.1 <= m["k"] <= 400 and (m["id"] == "mdf" or 4e-6 <= m["alpha"] <= 2e-4), m["id"]
        assert 350 <= m["cp"] <= 2000, m["id"]
        assert m["sigma_y"] is None or m["sigma_u"] is None or m["sigma_y"] <= m["sigma_u"], m["id"]
        assert m["sources"], m["id"]
    assert rows["s355"]["sigma_y"] == 355e6 and rows["gjl-250"]["sigma_y"] is None
    assert rows["steel-1045"]["rho"] == 7850 and rows["pa66"]["E"] == 3.2e9


def test_a_material_of_a_part_finds_its_simulation_values():
    for part, sim in (("al6061", "al6061-t6"), ("ti6al4v", "ti6al4v-annealed"), ("s235", "s235")):
        assert materials.find(part)["id"] == sim
    assert materials.find("no such") is None
