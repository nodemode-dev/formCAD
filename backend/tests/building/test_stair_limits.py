import pytest

FLOOR = [[-1000, -3000], [9000, -3000], [9000, 3000], [-1000, 3000]]


def add(doc, **what):
    return doc.post("/building/elements", what)


def warned(doc, stair):
    return doc.get("/building/stairs/%s/check" % stair)["warnings"]


def test_a_steep_stair_is_made_but_named_everywhere(doc):
    got = add(doc, kind="stair", start=[0, 0], direction=0, risers=13)
    stair = got["result"]["id"]
    assert got["result"]["risers"] == 13 and "The risers are 230.8 mm, more than 190 mm." in got["notes"][0]
    assert warned(doc, stair) == ["The risers are 230.8 mm, more than 190 mm.", "Two risers and a going are 711.5 mm, more than 650 mm."]
    assert [p["id"] for p in doc.get("/building/check")["problems"] if p.get("stair")] == [stair, stair]
    assert "notes" not in doc.patch("/building/elements/%s" % stair, {"risers": 17})
    assert warned(doc, stair) == []


@pytest.mark.parametrize("rule, says", [("usual", []), ("din-home", []), ("din", ["The goings are 250 mm, less than 260 mm."]), ("uk", ["The risers are 176.5 mm, more than 170 mm."]),
                                        ("irc", ["The goings are 250 mm, less than 254 mm."]), ("ibc", ["The goings are 250 mm, less than 279.4 mm."])])
def test_the_limits_of_a_country_can_be_chosen(doc, rule, says):
    stair = add(doc, kind="stair", start=[0, 0], direction=0)["result"]["id"]
    doc.patch("/building/project", {"stair_rule": rule})
    assert warned(doc, stair) == says
    doc.undo()
    assert doc.get("/building/check")["stair_rule"] == "usual"


@pytest.mark.parametrize("turn", ("left", "right"))
@pytest.mark.parametrize("shape", ("straight", "u"))
def test_headroom_is_measured_to_the_slab_and_is_right_after_cutting_it(doc, shape, turn):
    upper = doc.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})["result"]["id"]
    stair = add(doc, kind="stair", start=[0, 0], direction=0, shape=shape, turn=turn)["result"]["id"]
    assert warned(doc, stair) == []
    add(doc, kind="slab", storey=upper, outline=FLOOR, thickness=200)
    assert any(w.startswith("The headroom is 0 mm") for w in warned(doc, stair))
    doc.post("/building/stair-opening", {"stair": stair, "headroom": 2000})
    assert warned(doc, stair) == []
    add(doc, kind="beam", start=[-500, -2000], end=[-500, 4000], z=1500, profile={"kind": "rect", "w": 1400, "d": 200})
    free = 1300 - 3000 / 17 * (1 if shape == "straight" else 1)
    assert any("The headroom is %g mm" % round(free, 1) in w for w in warned(doc, stair))


def test_a_last_riser_that_differs_is_named(doc):
    doc.post("/building/storeys", {"name": "Upper", "elevation": 3100, "height": 3000})
    stair = add(doc, kind="stair", start=[0, 0], direction=0, rise=3000)["result"]["id"]
    assert warned(doc, stair) == ["The risers are not equal: the last one to the floor above is 276.5 mm, the others 176.5 mm."]


def test_a_project_from_a_template_is_another_building(doc, tmp_path):
    from app.building import identity
    from app.doc import templates

    add(doc, kind="wall", start=[0, 0], end=[5000, 0])
    path = tmp_path / "house.fcad"
    doc.post("/save", {"path": str(path)})
    one, two = templates.load_file(str(path))[0], templates.load_file(str(path))[0]
    assert identity.of(one) == identity.of(two)
    identity.renew(two)
    assert identity.of(one) != identity.of(two) == two.header["BUILDING"]["uid"]
