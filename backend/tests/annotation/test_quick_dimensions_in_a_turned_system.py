"""Quick dimensions follow the current coordinate system, like single ones do."""
import math

import pytest

TURN = math.radians(30)


def at(x, y):
    return [x * math.cos(TURN) - y * math.sin(TURN), x * math.sin(TURN) + y * math.cos(TURN)]


@pytest.fixture()
def turned(doc):
    handles = [doc.command("line", points=[at(x, 0), at(x, 20)])["result"]["handles"][0] for x in (0, 30, 70)]
    doc.type("UCS", "Z", "30")
    return doc, handles


def test_a_row_of_sizes_runs_along_the_turned_axis(turned):
    doc, handles = turned
    doc.command("qdim", handles=handles, mode="continuous", position=at(30, -10), orientation="h")
    dims = doc.entities("dimension")
    assert sorted(d["measurement"] for d in dims) == pytest.approx([30, 40])
    for d in dims:
        assert math.degrees(d["rotation"]) % 180 == pytest.approx(30)


def test_ordinates_count_from_the_origin_of_the_turned_system(turned):
    doc, handles = turned
    doc.command("qdim", handles=handles, mode="ordinate", position=at(30, -10), orientation="h")
    assert sorted(d["measurement"] for d in doc.entities("dimension")) == pytest.approx([0, 30, 70], abs=1e-9)


def test_in_the_world_nothing_changes(doc):
    handles = [doc.command("line", points=[[x, 0], [x, 20]])["result"]["handles"][0] for x in (0, 30)]
    doc.command("qdim", handles=handles, mode="continuous", position=[15, -10])
    d = doc.entities("dimension")[0]
    assert d["measurement"] == pytest.approx(30) and d["rotation"] == 0
