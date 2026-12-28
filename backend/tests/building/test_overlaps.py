"""The building check names what stands in something else, and leaves a right building alone."""
import pytest


@pytest.fixture()
def house(engine):
    doc = engine.new_doc(template="bim")

    def add(**what):
        return doc.post("/building/elements", {"storey": "L0", **what})["result"]["id"]

    doc.add = add
    ring = [[0, 0], [8000, 0], [8000, 6000], [0, 6000]]
    doc.sides = [add(kind="wall", start=a, end=b, thickness=300, height=3000) for a, b in zip(ring, ring[1:] + ring[:1])]
    add(kind="wall", start=[4000, 0], end=[4000, 6000], thickness=100, height=3000)
    add(kind="slab", outline=ring, thickness=200)
    add(kind="column", at=[2000, 2000], height=3000)
    add(kind="door", host=doc.sides[0], at=1500)
    add(kind="window", host=doc.sides[0], at=6000)
    add(kind="space", name="Hall", outline=[[150, 150], [3950, 150], [3950, 5850], [150, 5850]])
    add(kind="space", name="Bath", outline=[[4050, 150], [7850, 150], [7850, 5850], [4050, 5850]])
    return doc


def told(doc) -> set:
    return {(p["id"], p["other"], p["problem"]) for p in doc.get("/building/check")["problems"] if p.get("overlap")}


def test_a_right_building_has_no_overlaps(house):
    assert told(house) == set()


@pytest.mark.parametrize("what, said", [
    (dict(kind="wall", start=[1000, 0], end=[7000, 0], thickness=300, height=3000), "stands in another wall"),
    (dict(kind="wall", start=[8000, 0], end=[0, 0], thickness=300, height=3000), "stands in another wall"),
    (dict(kind="column", at=[2010, 2000], height=3000), "stands in another column"),
    (dict(kind="slab", outline=[[1000, 1000], [9000, 1000], [9000, 5000], [1000, 5000]], thickness=200), "lies in another floor"),
    (dict(kind="space", name="Closet", outline=[[1000, 1000], [2000, 1000], [2000, 2000], [1000, 2000]]), "overlaps another room"),
])
def test_what_stands_in_something_is_named(house, what, said):
    new = house.add(**what)
    assert {(i, p) for i, _o, p in told(house)} == {(new, said)}


HEB, HEA = dict(profile="HEB300"), dict(profile="HEA200")


@pytest.mark.parametrize("one, other, said", [
    (dict(kind="wall", start=[0, 9000], end=[6000, 9000], thickness=300), dict(kind="wall", start=[0, 9300], end=[6000, 9300], thickness=400), "stands in another wall"),
    (dict(kind="wall", start=[0, 9000], end=[6000, 9000], thickness=300), dict(kind="wall", start=[0, 9350], end=[6000, 9350], thickness=400), ""),
    (dict(kind="wall", start=[0, 9000], end=[4000, 9000], thickness=300), dict(kind="wall", start=[3900, 9000], end=[8000, 9000], thickness=300), ""),
    (dict(kind="column", at=[0, 9000], **HEB), dict(kind="column", at=[160, 9000], **HEB), "stands in another column"),
    (dict(kind="column", at=[0, 9000], **HEB), dict(kind="column", at=[290, 9000], **HEB), ""),
    (dict(kind="beam", start=[0, 9000], end=[6000, 9000], **HEA), dict(kind="beam", start=[1000, 9000], end=[7000, 9000], **HEA), "lies in another beam"),
    (dict(kind="beam", start=[0, 9000], end=[6000, 9000], **HEA), dict(kind="beam", start=[5900, 9000], end=[12000, 9000], **HEA), ""),
    (dict(kind="beam", start=[0, 9000], end=[6000, 9000], **HEA), dict(kind="beam", start=[0, 9200], end=[6000, 9200], **HEA), ""),
])
def test_side_by_side_is_told_from_partly_in_each_other(house, one, other, said):
    house.add(**one)
    new = house.add(**other)
    assert {(i, p) for i, _o, p in told(house)} == ({(new, said)} if said else set())


def test_the_same_object_twice_at_one_place_is_named(house):
    first = house.add(kind="object", definition="table", at=[6000, 3000])
    second = house.add(kind="object", definition="table", at=[6000, 3000])
    house.add(kind="object", definition="chair", at=[6000, 3000])
    assert {frozenset((i, o)) for i, o, _p in told(house)} == {frozenset((first, second))}


def test_openings_over_each_other(house):
    door = house.add(kind="door", host=house.sides[0], at=1500)
    window = house.add(kind="window", host=house.sides[0], at=2000)
    assert {i for i, _o, p in told(house) if p == "overlaps another opening in its wall"} == {door, window}
    assert not [i for i, _o, p in told(house) if p != "overlaps another opening in its wall"]


def test_one_storey_over_the_other_is_no_overlap(house):
    up = house.post("/building/storeys", {"name": "Upper", "elevation": 3000, "height": 3000})["result"]["id"]
    house.add(kind="wall", storey=up, start=[0, 0], end=[8000, 0], thickness=300, height=3000)
    house.add(kind="column", storey=up, at=[2000, 2000], height=3000)
    assert told(house) == set()
