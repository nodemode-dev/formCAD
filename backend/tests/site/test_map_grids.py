"""Grid coordinates in grid_points.json were worked out with PROJ 9.8.1, which shares no code with FormCAD."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from app.site import crstable, geodesy, gis

POINTS = json.loads((Path(__file__).parent / "grid_points.json").read_text())


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def test_grids_of_every_method_give_the_coordinates_another_program_gives():
    off = {}
    for code, lon, lat, east, north in POINTS:
        c = geodesy.lookup(code)
        e, n = geodesy.forward(c, lon, lat)
        x, y = geodesy.inverse(c, east, north)
        far = max(math.hypot(float(e) - east, float(n) - north) * c["unit"], math.hypot((float(x) - lon) * math.cos(math.radians(lat)), float(y) - lat) * 111320)
        if far > 0.0015:
            off[code] = far
    assert len(POINTS) > 60 and not off
    assert {geodesy.lookup(p[0])["method"] for p in POINTS} >= {"tm", "lcc1", "lcc2", "albers", "stereo", "polar_b", "hom_a", "hom_b", "laea", "krovak", "cassini", "polyconic", "nzmg", "urban"}


def test_every_grid_in_the_table_goes_there_and_back():
    t = crstable.table()
    assert len(t["grids"]) > 5500
    for r in t["grids"][::7]:
        s, n, w, e = t["areas"][r[7]][1:]
        lon, lat = w + ((e - w) % 360.0 or 360.0) * 0.4, s + (n - s) * 0.6
        c = geodesy.lookup(r[0])
        x, y = geodesy.inverse(c, *geodesy.forward(c, lon, lat))
        assert abs((float(x) - lon + 180) % 360 - 180) * math.cos(math.radians(lat)) < 1e-8 and abs(float(y) - lat) < 1e-8, r[:2]


@pytest.mark.parametrize("words, code", [("texas south central", "6587"), ("state plane ohio north", "6549"), ("RD New", "28992"), ("LV95", "2056"), ("epsg:2193", "2193")])
def test_a_grid_is_found_by_its_name_state_or_number(site, words, code):
    assert code in [c["code"] for c in site("geo_list", search=words)["systems"][:6]]


def test_grids_offered_for_a_place_cover_it(site):
    got = [c["code"] for c in site("geo_list", lon=-95.37, lat=29.76)["systems"]]
    assert "2278" in got and "32615" in got and "2263" not in got
    fiji = [c["name"] for c in site("geo_list", lon=179.5, lat=-17.8)["systems"]]
    assert any("Fiji" in n for n in fiji)


def test_an_old_american_grid_is_moved_to_the_world_datum_and_says_how_well(site):
    g = site("geo", crs="32040", origin=[3_000_000, 700_000, 0])
    plain = geodesy.inverse(geodesy.lookup("32040"), 3_000_000, 700_000)
    lon, lat = g["lonlat"]
    east = (lon - float(plain[0])) * 111320 * math.cos(math.radians(lat))
    assert -50 < east < -10 and 5 < (lat - float(plain[1])) * 110900 < 60
    assert any("good to about" in n for n in g["notes"])


def test_a_place_outside_the_area_of_its_grid_is_said(site):
    good = site("geo", crs="2226", origin=[6_700_000, 2_000_000, 0])
    assert good["notes"] == []
    bad = site("geo", crs="2226", origin=[700_000, 200_000, 0])
    assert "outside the area" in bad["notes"][0] and "California" in bad["notes"][0]


def test_two_australian_datums_differ_by_the_published_move():
    a, b = geodesy.lookup("28355"), geodesy.lookup("7855")
    e, n = geodesy.convert(a, b, 334000.0, 6250000.0)
    assert (float(e), float(n)) == pytest.approx((334000.5578, 6250001.4709), abs=0.0005)
    assert np.allclose(geodesy.convert(b, a, e, n), (334000.0, 6250000.0), atol=1e-4)


@pytest.mark.parametrize("code", [28992, 2056, 5514, 3035, 5070, 3031, 29873, 27200, 31370, 3438, 3857])
def test_the_projection_file_of_a_shapefile_is_read_back_without_its_number(code):
    c = geodesy.lookup(code)
    text = gis.wkt(c)
    back = gis._wkt(text.replace(',AUTHORITY["EPSG","%d"]' % code, ""))
    s, n, w, e = c["box"]
    at = (w + (e - w) * 0.3, max(min(s + (n - s) * 0.7, 80), -80))
    assert np.allclose(geodesy.forward(back, *at), geodesy.forward(c, *at), atol=1e-4)
