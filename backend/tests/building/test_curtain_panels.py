"""One panel of a curtain wall can be solid, open or of another glass, and the others stay as they are."""
import pytest

from app.building import curtainparts, geometry
from app.building import model as M
from tests.support.engine import Refused


@pytest.fixture()
def front(doc):
    from app.doc.service import service

    class Front:
        id = doc.post("/building/elements", {"kind": "curtain", "start": [0, 0], "end": [6000, 0], "height": 3000, "rows": 2, "cols": 3, "mullion": 60})["result"]["id"]

        @property
        def h(self):
            return M.header(service.get(doc.id).drawing)

        def change(self, **values):
            doc.patch("/building/elements/%s" % self.id, values)
            return self.h["elements"][self.id]

        def volume(self):
            return geometry._curtain(self.h, self.h["elements"][self.id]).volume()

    return Front()


def test_panels_are_changed_one_by_one(front):
    plain, clear = front.volume(), (2000 - 60) * (1500 - 60)
    assert front.change(panels={"2-3": "open"})["panels"] == {"2-3": {"kind": "open"}}
    assert front.volume() == pytest.approx(plain - clear * 24)
    e = front.change(panels={"1-1": {"kind": "solid", "material": "Steel"}})
    assert set(e["panels"]) == {"2-3", "1-1"} and e["panels"]["1-1"]["thickness"] == 60
    assert front.volume() == pytest.approx(plain - clear * 24 + clear * (60 - 24))
    assert sorted(p["id"].split(":")[1] for p in curtainparts.parts(front.h, e) if p["kind"] == "panel") == ["P1-1", "P1-2", "P1-3", "P2-1", "P2-2"]
    assert set(front.change(panels={"2-3": "glass"})["panels"]) == {"1-1"}
    assert "panels" not in front.change(panels=None)


def test_a_smaller_wall_drops_panels_and_a_wrong_one_is_named(front):
    front.change(panels=[{"row": 1, "col": 3, "kind": "solid"}, {"row": 1, "col": 1, "kind": "open"}])
    assert set(front.change(cols=2)["panels"]) == {"1-1"}
    for bad, words in (({"3-1": "solid"}, "2 rows and 2 columns"), ({"x": "solid"}, "names no panel"), ({"1-1": "wood"}, "glass, solid or open")):
        with pytest.raises(Refused, match=words):
            front.change(panels=bad)


def test_a_solid_panel_has_a_colour_of_its_own_in_the_view(front):
    front.change(panels={"1-2": "solid"})
    row, = geometry.build(front.h)
    assert len(row["paint"]) == 2 and sum(r[0] for r in row["paint"]) == len(row["verts"])
