import math

import pytest

FT = 0.3048
GIVEN = {"1": (1000.0, 2000.0, 50.0), "2": (1000.0, 2100.0, 52.0)}
NEW = {"3": (1060.0, 2080.0, 48.5, "EP1 B"), "4": (930.0, 2010.0, 57.25, "TREE")}
FROM_3 = {"5": (1100.0, 2100.0, 47.0, "GS")}
HI, HR = 1.55, 1.8


@pytest.fixture
def site(doc):
    def do(op, **values):
        return doc.post("/site/do/" + op, values)["result"]

    do.doc = doc
    return do


def sight(a, b, hi=HI, hr=HR):
    """Azimuth, zenith angle and slope distance as an instrument at a reads them to a prism at b."""
    e, n = b[0] - a[0], b[1] - a[1]
    run = math.hypot(e, n)
    up = b[2] + hr - a[2] - hi - 0.87 * run * run / 2 / 6371000.0
    return math.degrees(math.atan2(e, n)) % 360, math.degrees(math.atan2(run, up)), math.hypot(run, up)


def dms(a, places=3):
    t = round((a % 360) * 3600 * 10 ** places)
    s, m = t / 10 ** places % 60, int(t / 10 ** places // 60)
    return "%d.%02d%s" % (m // 60, m % 60, ("%0*.*f" % (3 + places, places, s)).replace(".", ""))


def shots(circle):
    for name, p in NEW.items():
        az, z, d = sight(GIVEN["1"], p)
        yield "1", name, (az + circle) % 360, z, d, p[3]


def rw5():
    out = ["JB,NMTEST,DT12-26-2026,TM10:00:00", "MO,AD0,UN0,SF1.00000000,EC0,EO0.0,AU0"]
    out += ["SP,PN%s,N %.6f,E %.6f,EL%.6f,--CP" % (k, n / FT, e / FT, z / FT) for k, (e, n, z) in GIVEN.items()]
    out += ["OC,OP1,N %.6f,E %.6f,EL%.6f,--CP" % (2000 / FT, 1000 / FT, 50 / FT), "LS,HI%.6f,HR%.6f" % (HI / FT, HR / FT), "BK,OP1,BP2,BS0.0000,BC0.0000"]
    out += ["SS,OP1,FP%s,AR%s,ZE%s,SD%.6f,--%s" % (b, dms(h), dms(z), d / FT, c) for _, b, h, z, d, c in shots(0.0)]
    back = sight(NEW["3"], GIVEN["1"])[0]
    az, z, d = sight(NEW["3"], FROM_3["5"])
    return "\n".join(out + ["BK,OP3,BP1,BS%s,BC0.0000" % dms(back), "SS,OP3,FP5,AR%s,ZE%s,SD%.6f,--GS" % (dms(az - back), dms(z), d / FT)])


def fbk():
    out = ["UNIT METER DMS"] + ['NEZ %s %.4f %.4f %.4f "CP"' % (k, n, e, z) for k, (e, n, z) in GIVEN.items()] + ["STN 1 %.3f" % HI, "BS 2 10.0000", "PRISM %.3f" % HR]
    return "\n".join(out + ['F1 VA %s %s %.5f %s "%s"' % (b, dms(h), d, dms(z), c) for _, b, h, z, d, c in shots(10.0)])


def sdr():
    pad = lambda *v: "".join(str(x).ljust(16) for x in v)
    out = ["00NMSDR33 V04-04.02     01-Jan-20 00:00 111111", "10NMTEST", "08KI" + pad("2", "2100", "1000", "52", "CP"), "02TP" + pad("1", "2000", "1000", "50", HI, "CP"), "07TP" + pad("1", "2", "0", "33.5"), "03NM" + pad(HR)]
    return "\n".join(out + ["09F1" + pad(a, b, "%.6f" % d, "%.8f" % z, "%.8f" % h, c) for a, b, h, z, d, c in shots(33.5)])


def gsi():
    out = ["*110001+0000000000000001 " + " ".join(["84..10+%016d" % 1000000, "85..10+%016d" % 2000000, "86..10+%016d" % 50000, "88..10+%016d" % 1550])]
    for i, (_, b, h, z, d, c) in enumerate(shots(0.0), 2):
        out.append("*11%04d+%016d 21.323+%016d 22.323+%016d 31..08+%016d 87..10+%016d 71....+%s" % (i, int(b), round(h * 1e5), round(z * 1e5), round(d * 1e5), 1800, c.split()[0].rjust(16, "0")))
    return "\n".join(out)


@pytest.mark.parametrize("kind, text", [("rw5", rw5), ("fbk", fbk), ("sdr", sdr), ("gsi", gsi)])
def test_angles_and_distances_of_a_field_book_become_the_points_they_were_taken_to(site, tmp_path, kind, text):
    path = tmp_path / ("job." + kind)
    path.write_text(text(), encoding="utf-8")
    r = site("survey_import", path=str(path))
    assert r["order"] == "fieldbook" and r["book"]["notes"] == [] and r["book"]["shots"] == (3 if kind == "rw5" else 2)
    got = {p["name"]: p for p in site.doc.get("/site")["points"]}
    want = {**NEW, **(FROM_3 if kind == "rw5" else {})}
    grid = (site.doc.get("/site").get("geo") or {}).get("origin") or [0, 0, 0]
    for name, (e, n, z, code) in want.items():
        p = got[name]
        k = FT if kind == "rw5" else 1.0
        assert (p["x"] / 1000 + grid[0] * k, p["y"] / 1000 + grid[1] * k, p["z"] / 1000) == pytest.approx((e, n, z), abs=0.002), name
        assert p["code"].split()[0] == code.split()[0]


def test_a_point_measured_in_both_faces_is_the_mean_and_a_bad_repeat_is_named(site, tmp_path):
    text = fbk().splitlines()
    az, z, d = sight(GIVEN["1"], NEW["3"])
    path = tmp_path / "faces.fbk"
    path.write_text("\n".join(text + ['F2 VA 3 %s %.5f %s "EP1"' % (dms(az + 190), d, dms(360 - z)), 'F1 VA 4 %s %.5f %s "TREE"' % (dms(sight(GIVEN["1"], NEW["4"])[0] + 10), sight(GIVEN["1"], NEW["4"])[2] + 0.2, dms(90))]))
    r = site("survey_import", path=str(path))
    assert len(r["book"]["notes"]) == 1 and r["book"]["notes"][0].startswith("4 was measured 2 times")
    p = next(p for p in site.doc.get("/site")["points"] if p["name"] == "3")
    assert (p["x"], p["y"], p["z"]) == pytest.approx((1060000, 2080000, 48500), abs=2)


def test_a_field_book_without_a_place_for_its_station_says_so(site, tmp_path):
    path = tmp_path / "lost.fbk"
    path.write_text("UNIT METER DMS\nSTN 7 1.5\nBS 8 0.0000\nF1 VA 9 10.0000 20.0 90.0000")
    with pytest.raises(AssertionError, match="station 7"):
        site("survey_import", path=str(path))


def test_points_of_a_job_xml_file_come_in_with_their_codes(site, tmp_path):
    path = tmp_path / "job.jxl"
    path.write_text('<?xml version="1.0"?><JOBFile><Reductions>%s</Reductions></JOBFile>' % "".join("<Point><Name>%s</Name><Code>%s</Code><Grid><North>%r</North><East>%r</East><Elevation>%r</Elevation></Grid></Point>" % (k, p[3], p[1], p[0], p[2]) for k, p in NEW.items()))
    site("survey_import", path=str(path))
    p = {p["name"]: p for p in site.doc.get("/site")["points"]}["4"]
    assert (p["x"], p["y"], p["z"], p["code"]) == (930000, 2010000, 57250, "TREE")


def test_the_closure_follows_what_is_typed_and_names_the_line_it_cannot_read(site):
    square = "N 0 E 100\nN 90 E 80\nS 0 E 100"
    r = site("closure_live", courses=square + "\nN 4")
    assert r["courses"] == 3 and [b["line"] for b in r["bad"]] == [4]
    assert r["closure"]["misclosure"] == pytest.approx(80) and r["back"].endswith("80.000") and "W" in r["back"]
    r = site("closure_live", courses=square + "\nS 90 W 80")
    assert r["bad"] == [] and r["back"] == "" and r["closure"]["area"] == pytest.approx(8000)
    assert r["points"][2] == pytest.approx([80, 100])
