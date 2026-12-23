import logging

import pytest

from app.core import guard, logsafe, window_key

ORIGIN = {"origin": "http://127.0.0.1:8290"}


@pytest.fixture()
def claimed(monkeypatch):
    monkeypatch.delenv(window_key.STDOUT_ENV, raising=False)
    monkeypatch.setattr(window_key, "KEY", window_key.KEY)
    monkeypatch.setattr(window_key, "STATE", {"claimed": True, "secondClaim": False})
    monkeypatch.setattr(window_key, "_HAND", {"over": "secret-left-by-the-last-tab"})
    monkeypatch.setattr(window_key, "_ALIVE", {"sockets": 0, "seen": 0.0})


def ask(engine, handover=None, path="/api/window/key", method="POST"):
    headers = dict(ORIGIN, **({window_key.HANDOVER_HEADER: handover} if handover else {}))
    return engine.raw(method, path, token=None, window=False, headers=headers)


def test_a_page_without_the_session_key_gets_the_window_only_with_the_secret_of_the_last_tab(engine, claimed):
    assert ask(engine).status_code == 401
    assert ask(engine, "a guess").status_code == 401
    assert ask(engine, "secret-left-by-the-last-tab", path="/api/docs", method="GET").status_code == 401
    window_key._ALIVE["sockets"] = 1
    busy = ask(engine, "secret-left-by-the-last-tab")
    assert busy.status_code == 409 and busy.json()["wait"] == 0 and "token" not in busy.json()
    window_key._ALIVE["sockets"] = 0
    given = ask(engine, "secret-left-by-the-last-tab").json()
    assert given["token"] == guard.TOKEN and given["key"] == window_key.KEY
    assert ask(engine, "secret-left-by-the-last-tab").status_code == 401


def test_the_log_of_the_server_never_holds_the_keys_of_a_socket_address(engine, caplog):
    logsafe.install()
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        logging.getLogger("uvicorn.error").addHandler(caplog.handler)
        logging.getLogger("uvicorn.error").info('%s - "WebSocket %s" [accepted]', "127.0.0.1:1", "/api/events?token=abc-DEF_123&key=ghi-456&doc=7")
        logging.getLogger("uvicorn.error").removeHandler(caplog.handler)
    assert "abc-DEF" not in caplog.text and "ghi-456" not in caplog.text and "doc=7" in caplog.text
