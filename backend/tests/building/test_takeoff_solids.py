import csv
import math
import re

import pytest

from tests.building.test_elements import add, cubic

RING = [[0, 0], [10000, 0], [10000, 8000], [0, 8000]]
PITCHED = 80.0 / math.cos(math.radians(30))


@pytest.fixture()
def house(doc):
    """One of each element whose sizes are not plan times thickness, with its volume and net area by hand."""
    up = doc.post("/building/storeys", {"name": "Upper", "elevation": 3600, "height": 3000})["result"]["id"]
    out = {}
    for kind in ("single", "gable", "hip"):
        out[add(doc, kind="roof", outline=RING, roof=kind, slope=30, thickness=200, storey=up)] = (PITCHED * 0.2, PITCHED)
    cut = add(doc, kind="roof", outline=RING, roof="gable", slope=30, thickness=200, storey=up)
    add(doc, kind="opening", host=cut, outline=[[2000, 1000], [3000, 1000], [3000, 2000], [2000, 2000]])
    out[cut] = (PITCHED / 80.0 * 79.0 * 0.2, PITCHED / 80.0 * 79.0)
    slab = add(doc, kind="slab", outline=RING, thickness=250)
    add(doc, kind="opening", host=slab, outline=[[1000, 1000], [4000, 1000], [4000, 2200], [1000, 2200]])
    out[slab] = (76.4 * 0.25, 76.4)
    wall = add(doc, kind="wall", start=[0, 20000], end=[6000, 20000], thickness=200, height=3000)
    add(doc, kind="door", host=wall, at=2000, width=900, height=2100)
    add(doc, kind="opening", host=wall, at=4500, width=1000, height=1000, sill=500)
    out[wall] = ((18.0 - 1.89 - 1.0) * 0.2, 18.0 - 1.89 - 1.0)
    bound = add(doc, kind="wall", start=[0, 30000], end=[6000, 30000], thickness=200, height=3000, top={"storey": up, "offset": -100})
    out[bound] = (6.0 * 3.5 * 0.2, 6.0 * 3.5)
    arc = add(doc, kind="wall", start=[0, 40000], end=[6000, 40000], thickness=200, height=3000, bulge=0.5)
    sweep = 4.0 * math.atan(0.5)
    out[arc] = (3.0 / math.sin(sweep / 2.0) * sweep * 3.0 * 0.2, 3.0 / math.sin(sweep / 2.0) * sweep * 3.0)
    lean = add(doc, kind="wall", start=[0, 50000], end=[6000, 50000], thickness=200, height=3000, shape=[[0, 0], [6000, 0], [6000, 2000], [0, 4000]])
    out[lean] = (18.0 * 0.2, 18.0)
    out[add(doc, kind="beam", start=[0, 60000], end=[4000, 60000], z=3000, z2=6000)] = (5.0 * 0.2 * 0.4, 0.0)
    for i, (volume, _area) in out.items():
        assert cubic(doc, i) == pytest.approx(volume, rel=2e-3), i
    return out


def test_schedules_list_the_volume_and_the_area_of_the_solid(doc, house, tmp_path):
    seen = {}
    for source in ("roof", "slab", "wall", "beam"):
        keys = ("id", "volume_m3", *(() if source == "beam" else ("area_m2",)))
        sid = doc.post("/building/designer", {"name": source, "source": source, "fields": [{"key": k} for k in keys]})["result"]["id"]
        path = tmp_path / (source + ".csv")
        doc.post("/building/designer/%s/export" % sid, {"path": str(path)})
        for r in list(csv.reader(path.read_text(encoding="utf-8").splitlines()))[1:]:
            seen[r[0]] = r[1:]
    for i, (volume, area) in house.items():
        assert float(seen[i][0]) == pytest.approx(volume, rel=5e-3)
        assert area == 0 or float(seen[i][1]) == pytest.approx(area, rel=5e-3)


def test_the_takeoff_of_the_building_has_the_same_amounts(doc, house):
    doc.post("/review/takeoff/model")
    rows = doc.get("/review")["takeoff"]["items"]
    roofs = next(r for r in rows if r["name"].startswith("Roofs"))
    volume, area = (sum(v[k] for v in list(house.values())[:4]) for k in (0, 1))
    assert roofs["quantity"] == pytest.approx(area, rel=1e-3)
    doc.patch("/review/takeoff/items/%s" % roofs["id"], {"gives": "volume", "unit_cost": 100})
    row = next(r for r in doc.get("/review")["takeoff"]["items"] if r["id"] == roofs["id"])
    assert (row["quantity"], row["unit"], row["total"]) == (pytest.approx(volume, rel=1e-3), "m3", pytest.approx(volume * 100, rel=1e-3))


def test_the_life_cycle_amounts_are_those_of_the_solids(doc, house):
    steel = add(doc, kind="beam", start=[0, 61000], end=[4000, 61000], z=3000, profile={"name": "HEA300"})
    rows = {r["id"]: r for r in doc.get("/perform/quantities")["rows"]}
    for i, (volume, area) in house.items():
        assert rows[i]["volume_m3"] == pytest.approx(volume, rel=2e-3)
        assert rows[i]["area_m2"] == pytest.approx(area, rel=2e-3)
    assert rows[steel]["volume_m3"] == pytest.approx(0.01125 * 4, rel=0.02)


@pytest.mark.bim
def test_the_ifc_file_carries_the_same_amounts_as_quantity_sets(doc, house, tmp_path):
    path = tmp_path / "house.ifc"
    doc.post("/building/export", {"path": str(path), "schema_name": "IFC4"})
    lines = dict(re.findall(r"^(#\d+)=(.*);\s*$", path.read_text(encoding="utf-8"), re.M))

    def sets(name, quantity):
        out = []
        for body in lines.values():
            m = re.match(r"IFCELEMENTQUANTITY\('[^']+',[^,]*,'Qto_%sBaseQuantities',.*\((#[\d,#]+)\)\)$" % name, body)
            for ref in m.group(1).split(",") if m else []:
                q = re.match(r"IFCQUANTITY\w+\('(\w+)',[^,]*,[^,]*,([-\d.E+]+)", lines[ref])
                if q.group(1) == quantity:
                    out.append(float(q.group(2)))
        return sorted(out)

    by = list(house.values())
    for name, quantity, k, part in (("Roof", "NetArea", 1, by[:4]), ("Slab", "NetVolume", 0, by[4:5]), ("Wall", "NetSideArea", 1, by[5:9]), ("Wall", "NetVolume", 0, by[5:9]), ("Beam", "NetVolume", 0, by[9:])):
        assert sets(name, quantity) == pytest.approx(sorted(v[k] for v in part), rel=5e-3)
