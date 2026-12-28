import pytest

from app.review import money


@pytest.mark.parametrize("cur, v, said, plain", [("JPY", 1234567.4, "1,234,567", "1234567"), ("EUR", 1234.5, "1,234.50", "1234.50"), ("KRW", 0.6, "1", "1")])
def test_currencies_without_a_small_coin_have_no_decimals(cur, v, said, plain):
    assert (money.written(cur)(v), money.written(cur, True)(v)) == (said, plain)
