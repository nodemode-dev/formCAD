"""The section tables against figures printed in the standards: weight of every row by its own geometry, inertia of a sample of every family."""
import pytest

from app.building import steel as S
from app.building import steelsections
from app.structure import design

IN4 = 25.4 ** 4
US = {"W14X90": (999, 362), "W12X26": (204, 17.3), "W36X150": (9040, 270), "W14X730": (14300, 4720), "W44X335": (31100, 1200), "S12X31.8": (217, 9.33), "HP12X53": (393, 127), "C10X20": (78.9, 2.8), "C15X50": (404, 11.0),
      "L4X4X1/2": (5.52, 5.52), "L6X4X1/2": (17.3, 6.22), "HSS6X6X3/8": (39.5, 39.5), "HSS8X4X1/4": (42.5, 14.4), "WT6X13": (11.7, 8.66), "PIPE4STD": (6.82, 6.82)}
EU = {"IPE300": (8356, 604), "IPEA300": (7173, 519), "IPEO300": (9994, 746), "HEA200": (3692, 1336), "HEAA300": (13800, 4734), "HEB300": (25170, 8563), "HEM1000": (722300, 18460), "UB457X191X67": (29400, 1450), "UC203X203X46": (4570, 1550),
      "UPN200": (1910, 148), "UPN400": (20350, 846), "PFC200X90X30": (2520, 314), "L100X10": (177, 177), "L150X75X10": (501, 85.6), "SHS100X5": (279, 279), "RHS200X100X8": (2230, 739), "CHS168.3X8": (1297, 1297), "RHS500X300X16": (81800, 36800)}


@pytest.mark.parametrize("table,unit", [(US, IN4), (EU, 1e4)])
def test_the_inertia_of_every_family_is_the_printed_one(table, unit):
    for name, (iy, iz) in table.items():
        P = design.props(S.profile(name))
        assert P["Iy"] / unit == pytest.approx(iy, rel=0.015), name
        assert P["Iz"] / unit == pytest.approx(iz, rel=0.04 if name[0] == "S" and name[1] != "H" else 0.02), name


def test_the_tables_are_whole_and_every_row_weighs_what_it_should():
    rows = steelsections.sections()
    for name, v in rows.items():
        assert S.area(v) * 7.85e-3 == pytest.approx(v["listed"], rel=0.016), name
    cat = S.catalogue()
    count: dict = {}
    for name in cat:
        fam = steelsections.family(name)
        assert fam != "Other sizes", name
        count[fam] = count.get(fam, 0) + 1
    assert len(cat) > 1900 and count["W shapes (US)"] >= 270 and count["Hollow sections (US)"] >= 350 and count["UB beams (UK)"] >= 80 and count["Angles"] >= 220
    for name, kg in {"HSS8X8X5/8": 59.32 * 1.488164, "HSS20X12X5/8": 127.37 * 1.488164, "PIPE12XS": 65.42 * 1.488164, "SHS200X10": 58.8, "CHS508X10": 122.8}.items():
        assert cat[name]["mass"] == pytest.approx(kg, rel=0.002), name


def test_every_strength_check_names_its_clause():
    from app.building import detailing as DT
    from app.building import model as M
    from app.building import strength

    h = M.blank()
    c = M.add(h, {"kind": "column", "at": [0, 0], "height": 8000, "profile": "W14X90"})["id"]
    b = M.add(h, {"kind": "beam", "start": [0, 0], "end": [0, 6000], "z": 4000, "profile": "W18X35"})["id"]
    a = M.add(h, {"kind": "beam", "start": [0, 0], "end": [4000, 3000], "z": 1000, "z2": 4000, "profile": "L4X4X1/2"})["id"]
    load = {"V": 80, "N": 40, "M": 30}
    for t in ("fin", "clip", "endplate", "moment"):
        M.add(h, {"kind": "connection", "type": t, "members": [c, b], "forces": load})
    M.add(h, {"kind": "connection", "type": "baseplate", "members": [c], "forces": {**load, "N": -400}})
    M.add(h, {"kind": "connection", "type": "cap", "members": [c], "forces": load})
    M.add(h, {"kind": "connection", "type": "gusset", "members": [c, a], "forces": {"N": 60}})
    rows = strength.all_rows(h)
    assert len({r["check"] for r in rows}) > 25 and DT.checks(h)
    assert [r["check"] for r in rows if not r["clause"].startswith("EN 1993-1-")] == []
