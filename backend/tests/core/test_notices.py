import json
import re
import sys
from pathlib import Path

from app.core import config

REPO = Path(__file__).resolve().parents[3]


def locked_versions() -> dict:
    found = {}
    for line in (REPO / "backend" / "requirements.lock").read_text(encoding="utf-8").splitlines():
        match = re.match(r"^([A-Za-z0-9._-]+)==([^\s;\\]+)", line)
        if match:
            found[re.sub(r"[-_.]+", "-", match.group(1)).lower()] = match.group(2)
    return found


def test_the_engine_serves_the_licence_text_of_every_locked_python_package(engine):
    reply = engine.raw("GET", "/api/notices")
    assert reply.status_code == 200 and reply.headers["content-type"].startswith("text/plain")
    for name, version in locked_versions().items():
        assert f"\npython: {name} {version}\n" in reply.text
    assert "Permission is hereby granted, free of charge" in reply.text
    record = json.loads((REPO / "backend" / "app" / "data" / "kernel-licence.json").read_text(encoding="utf-8"))
    assert f"\nbinary: formcad-kernel {record['release']}\n" in reply.text and "LGPL-2.1.txt" in reply.text


def test_the_notices_need_the_session_key_like_every_window_route(engine):
    assert engine.raw("GET", "/api/notices", token=None).status_code == 401


def test_a_frozen_engine_reads_the_notices_bundled_beside_its_own_files(engine, tmp_path, monkeypatch):
    (tmp_path / "THIRD-PARTY-NOTICES.txt").write_text("bundled notices\n", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    reply = engine.raw("GET", "/api/notices")
    assert reply.status_code == 200 and reply.text == "bundled notices\n"


def test_missing_notices_are_reported_not_invented(engine, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "notices_path", lambda: tmp_path / "none.txt")
    reply = engine.raw("GET", "/api/notices")
    assert reply.status_code == 404 and "not in this build" in reply.json()["detail"]
