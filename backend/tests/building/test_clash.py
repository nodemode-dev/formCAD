import pytest

FACES = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))

pytestmark = pytest.mark.bim


def clashes(bim, *boxes) -> set:
    model = bim.call("create", {"schema": "IFC4"})["model"]
    try:
        for name, at, size in boxes:
            corners = [[at[0] + dx * size[0], at[1] + dy * size[1], at[2] + dz * size[2]] for dz in (0, 1) for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))]
            bim.call("add_proxy", {"model": model, "name": name, "mesh": {"verts": corners, "tris": [list(f) for f in FACES]}})
        found = bim.call("clash", {"models": [model], "mode": "intersection", "tolerance": 0.002})["clashes"]
        return {(*sorted((c["a_name"], c["b_name"])), round(c["distance"])) for c in found}
    finally:
        bim.call("close", {"model": model})


def test_boxes_that_share_space_clash_and_boxes_that_only_touch_do_not(bim):
    cube = (1000, 1000, 1000)
    assert clashes(bim, ("a", (0, 0, 0), cube), ("b", (500, 0, 0), cube)) == {("a", "b", 500)}
    assert clashes(bim, ("a", (0, 0, 0), cube), ("b", (0, 0, 0), cube)) == {("a", "b", 1000)}
    assert clashes(bim, ("wall", (0, 0, 0), (3000, 200, 2800)), ("post", (1000, 0, 0), (200, 200, 2800))) == {("post", "wall", 200)}
    assert clashes(bim, ("floor", (0, 0, -200), (3000, 3000, 200)), ("wall", (0, 0, 0), (3000, 200, 2800)), ("next", (0, 200, 0), (200, 2800, 2800)),
                   ("column", (3000, 3000, 0), (300, 300, 2800))) == set()
