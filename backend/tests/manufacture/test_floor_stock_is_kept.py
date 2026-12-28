"""The stock to leave on floors holds on every flat face, and the material beside it still goes in steps no deeper than asked."""
import math

import numpy as np
import pytest

from app.cam3d import opkit
from tests.manufacture.helpers import sample_points
from tests.manufacture.test_levels_on_flat_faces import WIDE, lowest_over, roughed, step_part

THREE = [(0.0, 0.0), (60.0, 0.0), (60.0, 5.0), (40.0, 5.0), (40.0, 11.0), (20.0, 11.0), (20.0, 15.0), (0.0, 15.0)]


@pytest.mark.parametrize("down, wall, floor", [(1.0, 0.5, 3.0), (2.0, 0.2, 2.5), (1.5, 2.0, 0.4)])
def test_the_floor_keeps_its_stock_and_no_pass_beside_it_is_deeper_than_asked(docs, tmp_path, down, wall, floor):
    m = step_part(docs, tmp_path, 10.0)
    program, state = roughed(m, {"stepdown": down, "stock_to_leave": wall, "stock_to_leave_floor": floor})
    assert state["warnings"] == []
    leave = wall + floor
    assert lowest_over(program, 0, 30, 5) == pytest.approx(15.0 + leave, abs=0.01)
    assert lowest_over(program, 30, 60, 5) == pytest.approx(5.0 + leave, abs=0.01)


def deepest_cut(program, diameter, top, cell=0.5):
    """The most that any pass takes off at once, over patches wider than two cells, from a height map of the stock."""
    n, k = int(60 / cell), int(WIDE / cell)
    x, y = np.meshgrid((np.arange(n) + 0.5) * cell, (np.arange(k) + 0.5) * cell, indexing="ij")
    left = np.full((n, k), top)
    worst = np.zeros((n, k))
    r = diameter / 2.0
    for px, py, z in sample_points(program.cutting(), seg=cell):
        i0, i1 = max(0, math.floor((px - r) / cell)), min(n, math.ceil((px + r) / cell) + 1)
        j0, j1 = max(0, math.floor((py - r) / cell)), min(k, math.ceil((py + r) / cell) + 1)
        if i0 >= i1 or j0 >= j1:
            continue
        part = (slice(i0, i1), slice(j0, j1))
        under = (x[part] - px) ** 2 + (y[part] - py) ** 2 <= r * r
        took = np.where(under, left[part] - z, 0.0)
        worst[part] = np.maximum(worst[part], took)
        left[part] = np.where(under, np.minimum(left[part], z), left[part])
    inner = np.minimum.reduce([worst[a:n - 2 + a, b:k - 2 + b] for a in range(3) for b in range(3)])
    return float(inner.max())


@pytest.mark.parametrize("down, wall, floor", [(1.0, 0.5, 3.0), (2.0, 0.5, 1.0)])
def test_the_height_map_of_the_cut_shows_no_pass_deeper_than_the_step(docs, tmp_path, down, wall, floor):
    m = step_part(docs, tmp_path, 10.0, THREE, 5.0)
    program, _state = roughed(m, {"stepdown": down, "stock_to_leave": wall, "stock_to_leave_floor": floor})
    assert deepest_cut(program, 10.0, 20.0) <= down + 2 * opkit.LIFT + 0.01


def test_without_flat_faces_the_levels_stay():
    assert opkit.with_flats([3.0, 2.0, 1.0], [], 0.5, 4.0, 1.0, 0.2) == [3.0, 2.0, 1.0]


@pytest.mark.parametrize("name, made_up", [("0:1:3", True), ("=>[0:1:1:2]", True), ("Bracket", False)])
def test_a_number_of_the_kernel_is_no_name(name, made_up):
    from app.interchange import stepfacts

    text = "DATA;\n#1=PRODUCT('P1','Bracket','',(#9));\n#2=PRODUCT_DEFINITION_FORMATION('','',#1);\n#3=PRODUCT_DEFINITION('d','',#2,#9);\n#4=NEXT_ASSEMBLY_USAGE_OCCURRENCE('1','%s','',#8,#3,$);\nENDSEC;\n" % name
    out, count = stepfacts.Facts(text).named()
    assert not stepfacts.auto("1:20")
    assert (count == 1) is made_up and "'Bracket','',#8" in out
