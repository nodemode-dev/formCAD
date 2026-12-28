import math

import numpy as np
import pytest

from app.site import hydrograph as H


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def main(site, *sizes, head=60.0):
    ids = [site("water_node", kind="reservoir", at=[0, 0], z=0, head_m=head)["id"]]
    for i, d in enumerate(sizes, 1):
        ids.append(site("water_node", kind="junction", at=[i * 500e3, 0], z=0, demand_l_s=0)["id"])
        site("water_link", kind="pipe", **{"from": ids[i - 1], "to": ids[i]}, diameter=d, length_m=500, rough=130)
    return ids


def drop(q, d, length=500.0):
    return 10.6744 * length * q ** 1.852 / (130 ** 1.852 * (d / 1000) ** 4.871)


def test_a_main_gives_in_a_fire_what_its_friction_leaves(site):
    ids = main(site, 200)
    r = site("water_fire", residual_m=14.06, need_l_s=50)["nodes"][0]
    by_hand = 1000 * ((60 - 14.06) * 130 ** 1.852 * 0.2 ** 4.871 / (10.6744 * 500)) ** (1 / 1.852)
    assert r["id"] == ids[1] and r["available_l_s"] == pytest.approx(by_hand, rel=1e-4) and r["static_m"] == 60
    assert r["enough"] is (by_hand >= 50)


def test_a_fire_at_the_end_is_held_back_by_the_pressure_kept_elsewhere(site):
    ids = main(site, 200, 200, 100)
    alone = {n["id"]: n for n in site("water_fire", residual_m=5)["nodes"]}
    kept = {n["id"]: n for n in site("water_fire", residual_m=5, elsewhere_m=50)["nodes"]}
    q = alone[ids[2]]["available_l_s"] / 1000
    assert 60 - 2 * drop(q, 200) == pytest.approx(5, abs=0.01)
    q = kept[ids[2]]["available_l_s"] / 1000
    assert kept[ids[2]]["limit"] in (ids[1], ids[3]) and 60 - 2 * drop(q, 200) == pytest.approx(50, abs=0.01)
    assert alone[ids[3]]["available_l_s"] < alone[ids[2]]["available_l_s"] < alone[ids[1]]["available_l_s"]


def test_a_hydrant_test_is_carried_to_the_kept_pressure(site):
    r = site("hydrant_test", static_m=50, residual_m=40, flow_l_s=60, keep_m=14)
    assert r["available_l_s"] == pytest.approx(60 * 3.6 ** 0.54, abs=0.01)


def chain(site, falls=0.01, sizes=(450, 450), area=2.0, tc=10):
    ids = [site.doc.post("/site/structures", {"at": [i * 200e3, 0], "rim": 10000, "invert": 7000 - i * 200e3 * falls, "name": "MH%d" % i})["result"]["id"] for i in range(len(sizes) + 1)]
    for a, b, d in zip(ids, ids[1:], sizes):
        site.doc.post("/site/pipes", {"from": a, "to": b, "diameter": d})
    site("catchment", structure=ids[0], area_ha=area, c=0.6, tc_min=tc)
    return ids


def test_every_drop_of_a_storm_leaves_or_is_still_inside(site):
    ids = chain(site)
    r = site("storm_route", storm="even", intensity=40, minutes=60, step_min=0.5)
    want = 0.040 * 20000 * 0.6
    assert r["runoff_m3"] == pytest.approx(want, rel=1e-3) and r["leaves_m3"] + r["still_inside_m3"] == pytest.approx(r["runoff_m3"], abs=0.1)
    assert r["outfalls"][0]["structure"] == ids[2]
    steady = 0.6 * 40 * 2 / 360 * 1000
    assert r["outfalls"][0]["peak_l_s"] == pytest.approx(steady, rel=0.01)
    assert r["pipes"][0]["peak_out_min"] <= r["pipes"][1]["peak_out_min"] and r["notes"] == []


def test_a_pipe_that_is_too_small_holds_water_back_at_its_upper_end(site):
    chain(site, sizes=(225, 450), area=4.0)
    r = site("storm_route", storm="blocks", intensity=90, minutes=30, step_min=0.5, after_min=600)
    p = r["pipes"][0]
    full = 1 / 0.013 * (0.225 / 4) ** (2 / 3) * 0.1 * math.pi * 0.225 ** 2 / 4 * 1000
    assert p["capacity_l_s"] == pytest.approx(full, rel=2e-3) and p["peak_out_l_s"] == pytest.approx(full, rel=0.08)
    assert p["held_m3"] > 100 and r["notes"] and r["leaves_m3"] + r["still_inside_m3"] == pytest.approx(r["runoff_m3"], abs=0.2)


def test_a_pond_in_the_network_flattens_the_peak_and_keeps_the_volume(site):
    ids = chain(site)
    free = site("storm_route", storm="II", depth_mm=90, step_min=1)
    site("structure_pond", structure=ids[1], length_m=30, width_m=20, depth_m=2, side_slope=3, outlets=[{"type": "orifice", "diameter_mm": 200, "level_m": 0}])
    held = site("storm_route", storm="II", depth_mm=90, step_min=1, after_min=1500)
    assert held["outfalls"][0]["peak_l_s"] < 0.5 * free["outfalls"][0]["peak_l_s"]
    assert held["leaves_m3"] + held["still_inside_m3"] == pytest.approx(held["runoff_m3"], abs=0.2)
    pond = held["ponds"][0]
    assert pond["peak_out_l_s"] == pytest.approx(0.6 * math.pi * 0.01 * math.sqrt(2 * 9.81 * (pond["depth_m"] - 0.1)) * 1000, rel=0.01)


def test_the_unit_hydrograph_peaks_after_six_tenths_of_the_time_of_concentration():
    u = H.unit_hydrograph(30.0, 1.0)
    assert u.sum() == pytest.approx(1) and np.argmax(u) + 0.5 == pytest.approx(18.5, abs=1)
    assert u.max() == pytest.approx(0.75 / 18.5, rel=0.02)
    for name, rows in H.DAY.items():
        assert rows[-1] == (24, 1) and all(b[0] > a[0] and b[1] > a[1] for a, b in zip(rows, rows[1:])), name
