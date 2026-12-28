"""Shop drawings of long members: numbers that can be read, true sizes, a whole section on a small sheet."""
import itertools
import math

import pytest

from app.building import detailing as DT
from app.building import drawings as D
from app.building import model as M
from app.building import sheets as SH
from app.building import steelset


def beam(L, profile="IPE300", rows=4):
    h = M.blank()
    for x in (0, L):
        M.add(h, {"kind": "column", "at": [x, 0], "height": 4000, "profile": "HEB300", "rotation": 90})
    b = M.add(h, {"kind": "beam", "start": [0, 0], "end": [L, 0], "z": 3500, "profile": profile})["id"]
    for i, end in enumerate(("start", "end")):
        M.add(h, {"kind": "connection", "type": "fin", "members": ["C%d" % (i + 1), b], "end": end, "bolts": {"rows": rows, "cols": 2, "d": 20, "pitch": 55, "gauge": 60}})
    return h, b


def boxes(prims, scale):
    out = []
    for q in prims:
        if q["k"] == "t" and q["L"] == "A-DIMS":
            w, h = len(q["s"]) * q["h"] * 0.78 * scale, q["h"] * scale
            x, y = q["p"][:2]
            if abs(q.get("rot", 0.0)) > 45:
                w, h = h, w
                x0, y0 = x - w if q["al"][0] == "b" else x - w / 2, y - {"l": 0.0, "c": 0.5, "r": 1.0}[q["al"][1]] * h
            else:
                x0, y0 = x - {"l": 0.0, "c": 0.5, "r": 1.0}[q["al"][1]] * w, y - {"b": 0.0, "m": 0.5, "t": 1.0}[q["al"][0]] * h
            out.append((x0, y0, x0 + w, y0 + h, q["s"]))
    return out


@pytest.mark.parametrize("scale", [5, 10, 20, 25, 50])
@pytest.mark.parametrize("L,profile", [(4881, "IPE200"), (6000, "IPE300"), (12000, "UB610X229X125")])
def test_no_two_numbers_lie_on_each_other(L, profile, scale):
    h, b = beam(L, profile, 3 if profile == "IPE200" else 4)
    found = boxes(D.member(h, b, scale), scale)
    clash = [(p[4], q[4]) for p, q in itertools.combinations(found, 2) if min(p[2], q[2]) - max(p[0], q[0]) > 0.1 * scale and min(p[3], q[3]) - max(p[1], q[1]) > 0.1 * scale]
    assert clash == []


@pytest.mark.parametrize("scale", [10, 50])
def test_the_numbers_are_the_true_places_of_the_holes(scale):
    h, b = beam(6000)
    L = round(math.dist(*DT.cut_axis(h, h["elements"][b])))
    said = [q["s"] for q in D.member(h, b, scale) if q["k"] == "t" and q["L"] == "A-DIMS"]
    high = [150 + (i - 1.5) * 55 for i in range(4)]
    assert str(L) in said
    if scale == 10:
        assert said.count("55") == 3 and "68" in said and said.count("60") == 2 and "40" in said
    else:
        assert {"%g" % v for v in high} <= set(said) and {"40", "100"} <= set(said)


def test_a_long_beam_fits_a_small_sheet_at_one_to_ten_and_shows_the_height_of_its_plates():
    h, b = beam(7000, "IPE450")
    s = M.add(h, {"kind": "beam", "start": [2500, 0], "end": [2500, 4000], "z": 3500, "profile": "IPE200"})["id"]
    cn = M.add(h, {"kind": "connection", "type": "fin", "members": [b, s], "bolts": {"rows": 2, "cols": 1, "d": 16, "pitch": 70}})
    S = SH.blank()
    sheet = steelset.one(h, S, b)
    view = S["views"][sheet["views"][0]["view"]]
    assert "A3" in sheet["paper"] and view["scale"] == 10
    pl = DT.parts(h, cn)["plates"][0]
    low = pl["c"][2] - pl["h"] / 2.0 - (3500 - 450)
    texts = [q["s"] for q in SH.view_prims(h, S, view) if q["k"] == "t"]
    assert "%g" % round(low, 1) in texts and any("y %g" % round(low, 1) in t and t.startswith(pl["name"]) for t in texts)
