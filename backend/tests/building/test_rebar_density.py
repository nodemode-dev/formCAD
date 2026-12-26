"""The share of steel in concrete sections, worked out by hand from the bars that were asked for."""
import math

import pytest

from app.building import model as M
from app.building import rebar as RB
from app.building import steel as S
from app.building import steelhold

BAR = {d: math.pi * d * d / 4.0 for d in (8, 10, 12, 16, 20)}


def concrete_beam(h):
    return M.add(h, {"kind": "beam", "start": [0, 0], "end": [6000, 0], "z": 3000, "profile": {"kind": "rect", "w": 300, "d": 500}, "material": "Concrete"})["id"]


def lines(ys, zs, d, host, L=6000.0):
    return {"kind": "rebar", "host": host, "diameter": d, "cover": 30, "bars": [[[30, y, z], [L - 30, y, z]] for y in ys for z in zs]}


def test_the_bars_of_a_beam_are_a_few_percent_of_its_section_and_links_are_not_counted():
    h = M.blank()
    b = concrete_beam(h)
    M.add(h, lines((-90, -30, 30, 90), (2550,), 20, b))
    M.add(h, lines((-90, 90), (2950,), 12, b))
    link = [[-110, 2540], [110, 2540], [110, 2960], [-110, 2960], [-110, 2540]]
    s = M.add(h, {"kind": "rebar", "host": b, "diameter": 8, "cover": 30, "bars": [[[x, y, z] for y, z in link] for x in range(100, 5901, 200)]})["id"]
    want = (4 * BAR[20] + 2 * BAR[12]) / (300 * 500) * 100.0
    got = S.congestion(h)
    assert len(got) == 3
    assert got[s]["ratio_percent"] == pytest.approx(want, abs=0.001) and got[s]["level"] == "low"


def test_the_cage_the_app_places_in_a_beam_and_a_column_has_a_real_density():
    h = M.blank()
    b = concrete_beam(h)
    c = M.add(h, {"kind": "column", "at": [0, 5000], "height": 3000, "profile": {"kind": "rect", "w": 400, "d": 400}, "material": "Concrete"})["id"]
    for host in (b, c):
        RB.place(h, host, {"cover": 30})
    for r in S.congestion(h).values():
        assert 0.2 < r["ratio_percent"] < 4.0


def test_a_slab_counts_each_direction_against_its_own_section():
    h = M.blank()
    s = M.add(h, {"kind": "slab", "outline": [[0, 0], [10000, 0], [10000, 4000], [0, 4000]], "thickness": 200})["id"]
    made = S.mesh_for(h, s, 200, 12, 30)
    across_x = len(next(e for e in made if e["bars"][0][0][1] == e["bars"][0][1][1])["bars"])
    across_y = len(next(e for e in made if e["bars"][0][0][0] == e["bars"][0][1][0])["bars"])
    want = max(across_x * BAR[12] / (4000 * 200), across_y * BAR[12] / (10000 * 200)) * 100.0
    assert next(iter(S.congestion(h).values()))["ratio_percent"] == pytest.approx(want, abs=0.001)


def test_the_joints_of_a_frame_are_worked_out_once_for_a_list(monkeypatch):
    from app.building import detailing as DT
    from app.building import fabrication as F

    h = M.blank()
    for i in range(4):
        for j in range(3):
            M.add(h, {"kind": "column", "at": [i * 6000, j * 6000], "height": 4000, "profile": "HEB240"})
            if i < 3:
                M.add(h, {"kind": "beam", "start": [i * 6000, j * 6000], "end": [i * 6000 + 6000, j * 6000], "z": 4000, "profile": "IPE300"})
    DT.autopilot(h)
    seen = []
    whole = DT._all_parts
    monkeypatch.setattr(DT, "_all_parts", lambda m: seen.append(1) or whole(m))
    first = F.lists(h)
    assert len(seen) == 1 and first["totals"]["members"] == 21
    assert steelhold.of(h) is None
    beam = next(e for e in h["elements"].values() if e["kind"] == "beam")
    beam["profile"] = S.profile("IPE330")
    assert F.lists(h)["totals"]["members_kg"] == pytest.approx(first["totals"]["members_kg"] + (49.1 - 42.2) * (6.0 - 2 * (0.005 + 0.010)), abs=0.1)


def test_the_schedule_says_by_which_rule_a_link_is_measured():
    h = M.blank()
    b = concrete_beam(h)
    A, B, tail, d = 232, 432, 80, 8
    y, z = A / 2, B / 2
    link = [[0, -y, 2750 - z + tail], [0, -y, 2750 - z], [0, y, 2750 - z], [0, y, 2750 + z], [0, -y, 2750 + z], [0, -y, 2750 - z], [0, -y + tail, 2750 - z]]
    M.add(h, {"kind": "rebar", "host": b, "diameter": d, "cover": 30, "bars": [link]})
    plain = S.bending_schedule(h)
    assert plain["length_rule_id"] == "corners" and "nothing is taken off" in plain["length_rule"]
    assert plain["rows"][0]["length_m"] * 1000 == pytest.approx(2 * (A + B) + 2 * tail, abs=1)
    bs = S.bending_schedule(h, "bs-8666")
    out_a, out_b, c = 440, 240, 85
    exact = 2 * (out_a + out_b + c) - 2.5 * 16 - 5 * d
    assert bs["rows"][0]["shape"] == "51" and bs["length_rule_id"] == "bs8666"
    assert bs["rows"][0]["length_m"] * 1000 == pytest.approx(math.ceil(exact / 25) * 25, abs=1)
