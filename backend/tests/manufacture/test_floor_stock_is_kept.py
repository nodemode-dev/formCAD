"""The stock to leave on floors holds on every flat face, also where a level falls between it and the stock on walls."""
import pytest

from app.cam3d import opkit


def test_no_level_lies_between_the_wall_stock_and_the_floor_stock():
    zs = opkit.with_flats([15.0, 10.5, 5.4, 0.7], [5.0], 0.7, 20.0, 0.7, 0.2, 5.0)
    assert not any(5.0 + 0.2 < z < 5.0 + 0.7 - 1e-9 for z in zs)
    assert any(abs(z - 5.701) < 1e-6 for z in zs)


def test_no_step_is_deeper_than_asked():
    zs = opkit.with_flats([15.0, 10.0, 5.4, 0.4], [5.0], 0.7, 20.0, 0.4, 0.2, 5.0)
    assert max(a - b for a, b in zip([20.0, *zs], zs)) <= 5.0 + 2 * opkit.LIFT + 1e-9


def test_without_flat_faces_the_levels_stay():
    assert opkit.with_flats([3.0, 2.0, 1.0], [], 0.5, 4.0, 1.0, 0.2, 1.0) == [3.0, 2.0, 1.0]


@pytest.mark.parametrize("name, made_up", [("1:2:3", True), ("Bracket", False)])
def test_a_number_of_the_kernel_is_no_name(name, made_up):
    from app.interchange import stepfacts

    text = "DATA;\n#1=PRODUCT('P1','Bracket','',(#9));\n#2=PRODUCT_DEFINITION_FORMATION('','',#1);\n#3=PRODUCT_DEFINITION('d','',#2,#9);\n#4=NEXT_ASSEMBLY_USAGE_OCCURRENCE('1','%s','',#8,#3,$);\nENDSEC;\n" % name
    out, count = stepfacts.Facts(text).named()
    assert (count == 1) is made_up and "'Bracket','',#8" in out
