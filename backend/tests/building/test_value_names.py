import pytest

from tests.support.engine import Refused


class Watched(dict):
    """A record that remembers which names were asked for."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.asked = set()

    def get(self, k, d=None):
        self.asked.add(k)
        return super().get(k, d)

    def __getitem__(self, k):
        self.asked.add(k)
        return super().__getitem__(k)


WALL = {"kind": "wall", "start": [0, 0], "end": [5000, 0]}


@pytest.mark.parametrize("raw, bad, meant", [
    ({**WALL, "hieght": 2500}, "hieght", "height"), ({**WALL, "thicknes": 100}, "thicknes", "thickness"), ({**WALL, "level": "L0"}, "level", "storey"),
    ({"kind": "slab", "outline": [[0, 0], [1000, 0], [1000, 1000]], "thikness": 100}, "thikness", "thickness"), ({"kind": "stair", "start": [0, 0], "goings": 250}, "goings", "going"),
])
def test_a_misspelt_value_is_refused_with_the_name_that_was_meant_and_nothing_is_made(doc, raw, bad, meant):
    with pytest.raises(Refused) as err:
        doc.post("/building/elements", raw)
    assert "%s is not a value of a %s. Did you mean %s?" % (bad, raw["kind"], meant) in str(err.value)
    with pytest.raises(Refused):
        doc.post("/building/elements/batch", {"elements": [WALL, raw]})
    assert doc.get("/building")["elements"] == []


def test_a_misspelt_value_is_refused_in_an_edit_a_type_and_a_command(doc):
    w = doc.post("/building/elements", WALL)["result"]["id"]
    with pytest.raises(Refused) as err:
        doc.patch("/building/elements/%s" % w, {"hieght": 2500})
    assert "Did you mean height?" in str(err.value)
    with pytest.raises(Refused) as err:
        doc.post("/building/types", {"kind": "wall", "name": "Thin", "tickness": 90})
    assert "Did you mean thickness?" in str(err.value)
    try:
        said = doc.command("bwall", start=[0, 0], end=[0, 4000], hieght=2500)["error"]
    except Refused as err2:
        said = str(err2)
    assert "Did you mean height?" in said
    assert [e["id"] for e in doc.get("/building")["elements"]] == [w]


def test_every_value_an_element_reads_is_in_its_list_of_names():
    from app.building import model as M
    from app.building import params

    h = M.blank()
    ring = [[0, 0], [9000, 0], [9000, 9000], [0, 9000]]
    wall = M.add(h, {**WALL, "end": [9000, 0]})["id"]
    roof = M.add(h, {"kind": "roof", "outline": ring, "roof": "gable", "slope": 40})["id"]
    given = {
        "slab": {"outline": ring}, "roof": {"outline": ring}, "ceiling": {"outline": ring}, "space": {"outline": ring, "name": "A"}, "mass": {"outline": ring}, "column": {"at": [0, 0]}, "beam": {"start": [0, 0], "end": [1, 1000]},
        "wall": WALL, "curtain": WALL, "separator": WALL, "stair": {"start": [0, 0], "shape": "spiral"}, "ramp": {"start": [0, 0]}, "railing": {"path": [[0, 0], [1000, 0]]}, "door": {"host": wall}, "window": {"host": wall},
        "opening": {"host": wall}, "dormer": {"host": roof, "at": [4500, 1500]}, "object": {"definition": "table", "at": [0, 0]}, "freeform": {"mesh": {"verts": [[0, 0, 0], [1, 0, 0], [0, 1, 0]], "tris": [[0, 1, 2]]}},
    }
    assert set(given) == set(params.OWN)
    for kind, raw in given.items():
        seen = Watched(raw, kind=kind)
        M.normalise(h, seen)
        assert seen.asked - set(params.of(kind)) - {"without", *(("type",) if kind not in M.TYPED else ()), *(("side",) if kind == "window" else ())} == set(), kind
