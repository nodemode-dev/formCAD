import time

from app.interchange import stepedges


def test_an_odd_quote_mark_does_not_hold_up_the_reader():
    text = "DATA;\n#1=PRODUCT('it''s','a;b',$);\n#2=NAME('" + "''" * 4000 + "x);\n#3=PLANE('',#1);\n"
    t = time.monotonic()
    got = stepedges.File(text)
    assert time.monotonic() - t < 2.0
    assert got.at[1].group(2) == "PRODUCT('it''s','a;b',$)"
