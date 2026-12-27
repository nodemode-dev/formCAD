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


@pytest.mark.parametrize("hook,shape,ordered", [(135, "99", 1575), (90, "51", 1525)])
def test_a_link_is_cut_long_enough_for_ten_diameters_of_straight_tail(hook, shape, ordered):
    """H10 in 300 x 500 with 30 cover: sides 230 and 430 on the centre line, bends at 25, tails of 100 behind the bend."""
    h = M.blank()
    b = concrete_beam(h)
    RB.set_rules(h, {"hook": hook, "hook_ext": 10})
    RB.place(h, b, {"link_d": 10, "cover": 30})
    link = lambda table: next(r for r in S.bending_schedule(h, table)["rows"] if r["size"] == 10)
    centre = 2 * (230 - 50) + 2 * (430 - 50) + 2 * 100 + 25 * math.radians(3 * 90 + 2 * hook)
    plain = link("formcad")
    assert plain["length_m"] * 1000 == pytest.approx(centre, abs=1.0)
    assert S.bending_schedule(h)["length_rule_id"] == "bent" and "straight behind the bend" in S.bending_schedule(h)["length_rule"]
    bs = link("bs-8666")
    assert (bs["shape"], bs["length_m"] * 1000) == (shape, pytest.approx(ordered))
    assert (bs["dims"]["A"], bs["dims"]["B"], bs["dims"]["C"]) == (440, 240, 130)


def test_the_twelve_metre_bar_and_the_short_one_beside_it_have_their_own_marks():
    h = M.blank()
    b = concrete_beam(h)
    RB.place(h, b, {"cover": 30})
    rows = S.bending_schedule(h)["rows"]
    assert len({r["mark"] for r in rows}) == len(rows)
    RB.auto_marks(h)
    other = M.add(h, {"kind": "beam", "start": [0, 5000], "end": [6000, 5000], "z": 3000, "profile": {"kind": "rect", "w": 300, "d": 500}, "material": "Concrete"})["id"]
    RB.place(h, other, {"cover": 30})
    RB.auto_marks(h)
    was = {r["mark"]: r["length_m"] for r in S.bending_schedule(h)["rows"]}
    M.edit(h, b, {"end": [14000, 0]})
    from app.building import rebarfollow

    rebarfollow.follow(h)
    now: dict = {}
    for r in S.bending_schedule(h)["rows"]:
        now.setdefault(r["mark"], set()).add((r["size"], r["length_m"], r["shape"]))
    assert all(len(v) == 1 for v in now.values())
    assert max(v for q in now.values() for _d, v, _s in q) <= 12.0
    assert all(next(iter(now[m]))[1] == L for m, L in was.items() if m in now)
