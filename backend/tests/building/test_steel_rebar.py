import csv
import json
import math
import zipfile

import pytest

STEEL = "/building/steel/"


def add(doc, **what):
    return doc.post("/building/elements", what)["result"]["id"]


def joint(doc, **what):
    return doc.post(STEEL + "connections", what)["result"]["id"]


def frame(doc, beam_end=(0, 6000)):
    column = add(doc, kind="column", at=[0, 0], profile="HEB300", height=6000, grade="S275")
    beam = add(doc, kind="beam", start=[0, 0], end=list(beam_end), z=4000, profile="IPE500", grade="S275")
    return column, beam


def test_a_fin_plate_has_the_resistances_of_the_published_design_example(doc):
    column, beam = frame(doc)
    joint(doc, type="fin", members=[column, beam], forces={"V": 350}, bolts={"rows": 5, "cols": 2, "d": 20, "pitch": 70, "gauge": 60}, plate={"t": 10, "h": 360, "grade": "S275"}, edge=40, gap=10, weld=8)

    def rows():
        got = doc.get(STEEL + "strength")
        return {r["check"]: r["resistance"] for r in got["rows"]}

    fv = 0.6 * 800.0 * 245.0 / 1.25 / 1000.0
    gross = 360.0 * 10.0 / 1.27 * 275.0 / math.sqrt(3.0) / 1000.0
    net = 10.0 * (360.0 - 5 * 22.0) * 430.0 / (math.sqrt(3.0) * 1.25) / 1000.0
    first = rows()
    assert first["bolt shear (most loaded bolt)"] == pytest.approx(fv, abs=0.1)
    assert first["plate shear (gross and net)"] == pytest.approx(min(gross, net), abs=0.5)

    doc.engine.put("/api/steel/connection-factors", {"name": "Annex", "values": {"gM2": 1.35}})
    doc.post(STEEL + "factors", {"name": "Annex"})
    assert rows()["bolt shear (most loaded bolt)"] == pytest.approx(fv * 1.25 / 1.35, abs=0.1)


def blocks(path):
    out, name = {}, ""
    for line in open(path, encoding="ascii"):
        if line[:2].strip():
            name = line[:2]
            out.setdefault(name, [])
        elif line.strip():
            out[name].append(line.split())
    return out


def test_nc1_files_carry_tolerance_camber_marking_and_the_fold_of_a_bent_plate(doc, tmp_path):
    column, beam = frame(doc, (6000, 3000))
    plate = joint(doc, type="bent", members=[column, beam], bolts={"rows": 3, "cols": 1, "d": 20, "pitch": 70})
    doc.post(STEEL + "fabrication", {"tol_minus": 3, "tol_plus": 1.5, "mark": "none"})
    doc.post(STEEL + "fabrication", {"ids": [beam], "camber": 18})
    doc.post(STEEL + "nc1", {"folder": str(tmp_path / "nc")})

    member = blocks(tmp_path / "nc" / (beam + ".nc1"))
    length = float(member["ST"][8][0])
    assert [float(v) for v in member["TO"][0]] == [-3.0, 1.5]
    face, x, y = member["UE"][0]
    assert (face, float(x), float(y)) == ("v", pytest.approx(length / 2.0, abs=0.02), 18.0)
    fold = [float(v) for v in blocks(tmp_path / "nc" / (plate + "-P1.nc1"))["KA"][0]]
    assert fold[0] == fold[2] and fold[1] == 0.0
    assert fold[4] == pytest.approx(math.degrees(math.atan2(6000, 3000)), abs=0.01)


def bar_sets(node):
    if isinstance(node, dict):
        if node.get("kind") == "rebar" and "bars" in node:
            return [node]
        return [x for v in node.values() for x in bar_sets(v)]
    if isinstance(node, list):
        return [x for v in node for x in bar_sets(v)]
    return []


def test_the_bar_list_adds_up_to_the_bars_that_are_drawn(doc, tmp_path):
    long = add(doc, kind="slab", outline=[[0, 0], [30000, 0], [30000, 3000], [0, 3000]], thickness=250)
    doc.post(STEEL + "mesh", {"slab": long, "spacing": 200, "diameter": 12, "cover": 30})
    stair = add(doc, kind="stair", start=[0, 9000], direction=0, width=1200, rise=3000, risers=17, going=280)
    doc.post(STEEL + "rebar/place", {"host": stair})
    column = add(doc, kind="column", at=[9000, 20000], profile={"kind": "rect", "w": 400, "d": 400}, height=3000, material="Concrete")
    doc.post(STEEL + "rebar/place", {"host": column, "what": "corbel", "load": 300})
    out = tmp_path / "bars.csv"
    doc.post(STEEL + "schedule/export", {"path": str(out)})

    doc.post("/save", {"path": str(tmp_path / "saved.fcad")})
    drawn, by_size = 0.0, {}
    for e in bar_sets(json.loads(zipfile.ZipFile(tmp_path / "saved.fcad").read("document.json"))):
        for bar in e["bars"]:
            run = sum(math.dist(p, q) for p, q in zip(bar, bar[1:]))
            assert run <= 12000.5
            by_size[e["diameter"]] = by_size.get(e["diameter"], 0.0) + run
            drawn += run
    rows = list(csv.reader(open(out, encoding="utf-8-sig")))
    total = next(r for r in rows if r[1] == "Total")
    count = sum(int(r[3]) for r in rows[1:] if r[0])
    assert float(total[6]) == pytest.approx(drawn / 1000.0, abs=count * 0.0005)
    steel = sum(v / 1000.0 * math.pi * (d / 1000.0) ** 2 / 4.0 * 7850.0 for d, v in by_size.items())
    assert float(total[7]) == pytest.approx(steel, rel=0.002)
