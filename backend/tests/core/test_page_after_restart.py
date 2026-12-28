import pytest

from app.core import guard, window_key

GIVEN = 'name="formcad-token"'


@pytest.fixture()
def fresh(monkeypatch):
    monkeypatch.delenv(window_key.STDOUT_ENV, raising=False)
    monkeypatch.setattr(guard, "PAGE", {"given": False, "withheld": 0, "secret": "s" * 43, "cookie": guard.PAGE_COOKIE})
    monkeypatch.setattr(window_key, "STATE", {"claimed": False, "secondClaim": False})


def test_a_reload_before_the_window_is_there_gets_in_again_and_nobody_else_does(fresh):
    assert guard.page_token() == guard.TOKEN
    mine = guard.page_cookie().split(";")[0]
    assert "HttpOnly" in guard.page_cookie() and "SameSite=Strict" in guard.page_cookie()
    assert guard.page_token() is None and guard.page_token("formcad-page=guess") is None
    assert guard.page_token("theme=dark; " + mine) == guard.TOKEN
    window_key.STATE["claimed"] = True
    assert guard.page_token(mine) is None


def test_two_engines_in_one_browser_keep_their_own_cookies(fresh, tmp_path):
    names = set()
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        guard.write_token(tmp_path / folder)
        names.add(guard.page_cookie().split("=")[0])
    assert len(names) == 2


def test_the_browser_is_known_again_after_the_engine_started_anew(fresh, tmp_path):
    guard.write_token(tmp_path)
    mine = guard.page_cookie().split(";")[0]
    guard.PAGE.update(given=True, secret="another-" * 6)
    guard.write_token(tmp_path)
    assert guard.page_token(mine) == guard.TOKEN
