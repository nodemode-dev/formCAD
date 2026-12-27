"""Bars that follow their concrete, and cutting lengths worked out by hand from the bend geometry."""
import math

import numpy as np
import pytest

from app.building import authoring
from app.building import model as M
from app.building import rebar as RB
from app.building import rebaredit
from app.building import rebarfollow as RF
from app.building import steel as S


def concrete(w=300, d=500, L=6000):
    h = M.blank()
    b = M.add(h, {"kind": "beam", "start": [0, 0], "end": [L, 0], "z": 3000, "material": "Concrete", "profile": {"kind": "rect", "w": w, "d": d}})["id"]
    return h, b


def box(h, name, host):
    e = next(x for x in h["elements"].values() if x["kind"] == "rebar" and x["host"] == host and x["fab"]["set"] == name)
    p = np.concatenate([np.asarray(b, float) for b in e["bars"]])
    r = e["diameter"] / 2.0
    return e, p.min(axis=0) - r, p.max(axis=0) + r


def test_the_cage_of_a_beam_follows_a_longer_and_deeper_beam_and_keeps_its_cover():
    h, b = concrete()
    RB.place(h, b, {"cover": 35, "bottom": 4, "bottom_d": 20, "spacing": 150})
    M.edit(h, b, {"end": [8000, 500], "profile": {"kind": "rect", "w": 350, "d": 700}})
    assert S.bending_schedule(h)["stale"] == [] and RB.cover_check(h) == []
    a, t, side, up = S.frame(h, h["elements"][b])
    length = math.hypot(8000, 500)
    low = box(h, "B", b)[0]
    assert len(low["bars"]) == 4
    for bar in low["bars"]:
        p = (np.asarray(bar) - a) @ np.column_stack([t, side, up])
        assert p[:, 0].min() - 10 == pytest.approx(35.0, abs=0.1) and length - p[:, 0].max() - 10 == pytest.approx(35.0, abs=0.1)
        assert p[:, 2].min() == pytest.approx(-350 + 35 + 8 + 10, abs=0.1)
    links = box(h, "L", b)[0]
    assert len(links["bars"]) == int((length - 70 - 16) // 150) + 1


def test_a_wall_a_slab_and_a_column_take_their_bars_along_and_a_hand_made_set_is_reported():
    h = M.blank()
    slab = M.add(h, {"kind": "slab", "outline": [[0, 0], [4000, 0], [4000, 3000], [0, 3000]], "thickness": 300})["id"]
    wall = M.add(h, {"kind": "wall", "start": [0, 6000], "end": [5000, 6000], "thickness": 250, "height": 3000})["id"]
    col = M.add(h, {"kind": "column", "at": [9000, 0], "height": 3000, "material": "Concrete", "profile": {"kind": "rect", "w": 400, "d": 400}})["id"]
    S.mesh_for(h, slab, 200, 12, 40)
    RB.place(h, wall, {})
    RB.place(h, col, {"starters": False})
    M.edit(h, slab, {"outline": [[0, 0], [6000, 0], [6000, 3000], [0, 3000]], "thickness": 400})
    M.edit(h, wall, {"end": [7000, 6000], "thickness": 300})
    M.edit(h, col, {"at": [9500, 200], "height": 3600})
    _e, lo, hi = box(h, "BX", slab)
    assert (lo[0], hi[0]) == (pytest.approx(34.0), pytest.approx(5966.0)) and lo[2] == pytest.approx(-400 + 40)
    _e, lo, hi = box(h, "H", wall)
    assert hi[0] > 6900 and hi[1] == pytest.approx(6000 + 150 - 30, abs=0.1)
    _e, lo, hi = box(h, "V", col)
    assert ((lo + hi) / 2.0)[:2] == pytest.approx([9500.0, 200.0], abs=0.1) and hi[2] > 3500
    assert RB.cover_check(h) == []

    mesh = box(h, "BX", slab)[0]["id"]
    rebaredit.change(h, mesh, 250)
    M.edit(h, slab, {"thickness": 500})
    assert S.bending_schedule(h)["stale"] == [mesh] and RF.follow(h)["left"] == [mesh]


def test_a_storey_moved_up_is_seen_and_the_bars_are_brought_after_it():
    h, b = concrete()
    M.add_storey(h, "Up", 3000.0, 3000.0)
    RB.place(h, b, {})
    made = authoring.copy_to_storeys(h, [b], ["L1"])["made"]
    twin = next(i for i in made if h["elements"][i]["kind"] == "beam")
    _e, lo, _hi = box(h, "B", twin)
    assert lo[2] == pytest.approx(3000 + 3000 - 500 + 30 + 8, abs=0.1)
    h["storeys"][1]["elevation"] = 3500.0
    assert len(S.bending_schedule(h)["stale"]) == 3 and len(RF.follow(h)["sets"]) == 3
    assert box(h, "B", twin)[1][2] == pytest.approx(5538 + 500, abs=0.1) and S.bending_schedule(h)["stale"] == []


def arcs(legs, turns, R):
    return sum(legs) - sum(2 * R * math.tan(math.radians(a) / 2) - R * math.radians(a) for a in turns)


def test_links_and_bars_are_cut_to_the_length_of_the_bent_bar():
    h, b = concrete()
    RB.set_rules(h, {"hook": 135, "hook_ext": 10})
    RB.place(h, b, {"link_d": 10, "bottom_d": 25, "bottom": 2})
    wide, deep, tail = 300 - 60 - 10, 500 - 60 - 10, 100
    rows = {(r["size"], r["mark"][-1]): r for r in S.bending_schedule(h, "bs-8666")["rows"]}
    link = rows[(10, "L")]
    R = 20 + 5
    straight = 2 * (wide - 2 * R) + 2 * (deep - 2 * R) + 2 * tail
    want = straight + R * math.radians(3 * 90 + 2 * 135)
    assert want == pytest.approx(1555.6, abs=0.1)
    assert link["shape"] == "99" and link["length_m"] * 1000 == math.ceil((want + 0.1) / 25) * 25
    assert (link["dims"]["A"], link["dims"]["B"]) == (440, 240)

    RB.place(h, b, {"link_d": 10, "bottom_d": 25.4, "bottom": 2})
    us = {(r["size"], r["mark"][-1]): r for r in S.bending_schedule(h, "aci-318")["rows"]}
    main = us[(25.4, "B")]
    assert main["size_name"] == "#8"
    s = [S.bar_length(q) for q in [next(x for x in h["elements"].values() if x["kind"] == "rebar" and x["diameter"] == 25.4)["bars"][0]]][0]
    assert main["length_m"] * 1000 == pytest.approx(math.ceil(arcs([s], [90, 90], 3 * 25.4 + 12.7) / 25.4) * 25.4, abs=1.0)


def test_one_wide_bend_has_the_length_of_its_legs():
    bar = [[0, 0, 0], [1000, 0, 0], [1000 + 600 * math.cos(math.radians(30)), 600 * math.sin(math.radians(30)), 0]]
    t = S.shape_tables()["bs-8666"]
    assert S.shape_code(bar, t=t) == "15"
    from app.building import shapecodes

    assert shapecodes.bs8666("15", bar, 12.0) == {"dims": {"A": 1000, "C": 600, "r": 24}, "cut": 1600.0}


def test_bars_move_and_are_copied_with_their_beam_and_a_set_moved_by_hand_rides_along():
    from app.building import moving

    h, b = concrete()
    RB.place(h, b, {})
    top = box(h, "T", b)[0]["id"]
    moving.move(h, [top], 0, 20)
    lows = [box(h, n, b)[1] for n in ("B", "T")]
    moving.move(h, [b], 1000, 2000)
    for n, lo in zip(("B", "T"), lows):
        assert box(h, n, b)[1] - lo == pytest.approx([1000, 2000, 0], abs=0.01)
    twin = next(i for i in moving.move(h, [b], 0, 5000, copy=True)["made"] if h["elements"][i]["kind"] == "beam")
    assert box(h, "B", twin)[1] - lows[0] == pytest.approx([1000, 7000, 0], abs=0.01)
    M.edit(h, twin, {"profile": {"kind": "rect", "w": 300, "d": 650}})
    assert box(h, "B", twin)[1][2] == pytest.approx(3000 - 650 + 38, abs=0.1)
    assert S.bending_schedule(h)["stale"] == [box(h, "T", twin)[0]["id"]]
