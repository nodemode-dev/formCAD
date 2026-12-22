import json
import os
import re
import shutil
import time

import pytest
from starlette.websockets import WebSocketDisconnect

from app.doc.service import service
from app.main import app
from tests.core import agent

NO_KEY = "A valid X-FormCAD-Token is required"
TAB_ONLY = "good only for its own routes"
OUTSIDE = "outside the folders granted to this agent"
LOCAL = {"host": "127.0.0.1:8290"}


def _routes():
    out = []
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            out.append((method.upper(), path, re.sub(r"{\w+}", "x", path)))
    return out


def test_every_api_route_except_health_refuses_a_missing_or_wrong_session_key(engine):
    wrong = []
    checked = 0
    for method, path, url in _routes():
        if path == "/api/health":
            continue
        for token in (None, "not-the-session-key"):
            reply = engine.raw(method, url, token=token)
            checked += 1
            if reply.status_code != 401 or NO_KEY not in reply.text:
                wrong.append((method, path, token, reply.status_code))
    assert checked > 1000
    assert wrong == []


def test_health_answers_without_a_session_key(engine):
    reply = engine.raw("GET", "/api/health", token=None)
    assert reply.status_code == 200 and reply.json()["ok"] is True


def test_the_session_key_written_to_the_data_folder_reaches_mcp_but_no_window_route(engine, data_dir, doc):
    key = (data_dir / "session.token").read_text(encoding="utf-8").strip()
    reply = engine.raw("GET", doc.url("/state"), token=key)
    assert reply.status_code == 403 and "/mcp" in reply.json()["detail"]
    reply = engine.raw("POST", "/api/docs", token=key, json={"name": "outside"})
    assert reply.status_code == 403
    reply = engine.raw("POST", "/mcp", token=key, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert reply.status_code == 200


def test_the_window_key_opens_window_routes(engine, doc):
    reply = engine.raw("GET", doc.url("/state"))
    assert reply.status_code == 200 and reply.json()["prompt"] == "Command:"


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8290", "192.168.1.20:8290", "localhost.evil.example", "127.0.0.1.evil.example"])
def test_a_request_whose_host_is_not_loopback_is_refused_even_with_the_key(engine, doc, host):
    for path in ("/api/health", doc.url("/snapshot")):
        reply = engine.raw("GET", path, headers={"host": host})
        assert reply.status_code == 403 and "own window" in reply.json()["detail"]


@pytest.mark.parametrize("host", ["127.0.0.1:8290", "localhost:8290", "[::1]:8290", "localhost"])
def test_a_request_whose_host_is_loopback_is_answered(engine, host):
    reply = engine.raw("GET", "/api/health", headers={"host": host})
    assert reply.status_code == 200 and reply.json()["ok"] is True


@pytest.mark.parametrize("headers", [
    {"origin": "http://evil.example"},
    {"origin": "https://localhost.evil.example"},
    {"origin": "null"},
    {"origin": "http://127.0.0.1:9999"},
    {"sec-fetch-site": "cross-site"},
])
def test_a_cross_site_request_is_refused_even_with_the_key(engine, doc, headers):
    reply = engine.raw("GET", doc.url("/snapshot"), headers=headers)
    assert reply.status_code == 403 and "own window" in reply.json()["detail"]


@pytest.mark.parametrize("origin", ["http://localhost:5290", "http://127.0.0.1:5290", "tauri://localhost"])
def test_the_interface_origins_are_answered(engine, doc, origin):
    reply = engine.raw("GET", doc.url("/state"), headers={"origin": origin})
    assert reply.status_code == 200 and reply.json()["prompt"] == "Command:"


def test_an_agent_tab_key_reaches_mcp_but_every_window_route_answers_403(engine, doc):
    with agent.tab_token() as token:
        listed, failed = agent.call(engine, token, "formcad_list_documents")
        assert not failed and doc.id in [d["id"] for d in listed["documents"]]
        wrong = []
        for method, path, url in _routes():
            if path in ("/api/health", "/mcp"):
                continue
            url = url.replace("/x", "/" + doc.id, 1) if "{doc_id}" in path else url
            reply = engine.raw(method, url, token=token)
            if reply.status_code != 403 or TAB_ONLY not in reply.text:
                wrong.append((method, path, reply.status_code))
        assert wrong == []
    assert doc.entities() == []


def test_an_agent_tab_key_stops_working_when_the_tab_closes(engine):
    with agent.tab_token() as token:
        _, failed = agent.call(engine, token, "formcad_list_documents")
        assert not failed
    reply = engine.raw("POST", "/mcp", token=token, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert reply.status_code == 401


def test_an_agent_cannot_open_a_file_outside_the_granted_folders(engine, fixtures):
    before = [d["id"] for d in engine.docs()]
    with agent.tab_token() as token:
        out, failed = agent.call(engine, token, "formcad_open_document", {"path": str(fixtures / "doc-basic.fcad")})
    assert failed and OUTSIDE in out["error"]
    assert [d["id"] for d in engine.docs()] == before


def test_an_agent_cannot_save_to_a_path_outside_the_granted_folders(engine, doc, tmp_path, data_dir):
    doc.type("LINE", "0,0", "10,0", "")
    granted = tmp_path / "granted"
    granted.mkdir()
    target = tmp_path / "elsewhere.fcad"
    with agent.granted_folders(data_dir, [granted]), agent.tab_token() as token:
        out, failed = agent.call(engine, token, "formcad_save_document", {"document": doc.id, "path": str(target)})
        sneaky, sneaky_failed = agent.call(engine, token, "formcad_save_document", {"document": doc.id, "path": str(granted / ".." / "sneaky.fcad")})
    assert failed and OUTSIDE in out["error"] and not target.exists()
    assert sneaky_failed and OUTSIDE in sneaky["error"] and not (tmp_path / "sneaky.fcad").exists()


def test_an_agent_opens_and_saves_inside_a_granted_folder(engine, docs, fixtures, tmp_path, data_dir):
    source = tmp_path / "basic.fcad"
    shutil.copy(fixtures / "doc-basic.fcad", source)
    target = tmp_path / "copy.fcad"
    with agent.granted_folders(data_dir, [tmp_path]), agent.tab_token() as token:
        opened, failed = agent.call(engine, token, "formcad_open_document", {"path": str(source)})
        assert not failed and opened["entities"] == 11
        try:
            saved, save_failed = agent.call(engine, token, "formcad_save_document", {"document": opened["id"], "path": str(target)})
            assert not save_failed
        finally:
            engine.raw("POST", "/api/docs/%s/close" % opened["id"], json={"force": True})
    assert docs.open(target).summary["entities"] == 11


def test_the_event_stream_refuses_a_socket_without_the_key(engine):
    with pytest.raises(WebSocketDisconnect) as refused:
        with engine.client.websocket_connect("/api/events", headers=LOCAL) as socket:
            socket.receive_text()
    assert refused.value.code == 4401


def test_the_event_stream_with_the_key_announces_a_new_document(engine, docs):
    with engine.client.websocket_connect("/api/events?token=" + engine.token + "&key=" + engine.window, headers=LOCAL) as socket:
        made = docs()
        for _ in range(20):
            message = socket.receive_json()
            if message.get("type") == "docs" and message.get("id") == made.id:
                break
        assert message["reason"] == "open" and message["id"] == made.id


def test_an_agent_cannot_start_a_drawing_from_a_template_outside_the_granted_folders(engine, doc, fixtures, tmp_path, data_dir):
    before = [d["id"] for d in engine.docs()]
    template = str(fixtures / "doc-basic.fcad")
    with agent.granted_folders(data_dir, [tmp_path]), agent.tab_token() as token:
        made, failed = agent.call(engine, token, "formcad_new_document", {"template": template})
        ran, ran_failed = agent.call(engine, token, "formcad_execute", {"command": "new", "document": doc.id, "args": {"template": template}})
    assert failed and OUTSIDE in made["error"]
    assert ran_failed and OUTSIDE in json.dumps(ran)
    assert [d["id"] for d in engine.docs()] == before


def test_an_agent_starts_a_drawing_from_a_built_in_template_or_one_in_a_granted_folder(engine, fixtures, tmp_path, data_dir):
    source = tmp_path / "basic.fcad"
    shutil.copy(fixtures / "doc-basic.fcad", source)
    with agent.granted_folders(data_dir, [tmp_path]), agent.tab_token() as token:
        plain, plain_failed = agent.call(engine, token, "formcad_new_document", {"template": "part"})
        copied, copied_failed = agent.call(engine, token, "formcad_new_document", {"template": str(source)})
    try:
        assert not plain_failed and plain["kind"] == "part"
        assert not copied_failed and copied["entities"] == 11
    finally:
        for made in (plain, copied):
            if "id" in made:
                engine.raw("POST", "/api/docs/%s/close" % made["id"], json={"force": True})


@pytest.mark.parametrize("name", ["SAVEFILEPATH", "QNEWTEMPLATE"])
def test_an_agent_cannot_point_a_file_variable_outside_the_granted_folders(engine, doc, fixtures, tmp_path, data_dir, name):
    granted = tmp_path / "granted"
    granted.mkdir()
    outside = str(tmp_path / "elsewhere") if name == "SAVEFILEPATH" else str(fixtures / "doc-basic.fcad")
    before = engine.get("/api/sysvars/%s" % name)["value"]
    with agent.granted_folders(data_dir, [granted]), agent.tab_token() as token:
        out, failed = agent.call(engine, token, "formcad_set_variable", {"document": doc.id, "name": name, "value": outside})
    assert failed and OUTSIDE in out["error"]
    assert engine.get("/api/sysvars/%s" % name)["value"] == before


def test_an_agent_points_the_autosave_folder_inside_a_granted_folder(engine, doc, tmp_path, data_dir):
    inside = str(tmp_path / "autosave")
    before = engine.get("/api/sysvars/SAVEFILEPATH")["value"]
    try:
        with agent.granted_folders(data_dir, [tmp_path]), agent.tab_token() as token:
            out, failed = agent.call(engine, token, "formcad_set_variable", {"document": doc.id, "name": "SAVEFILEPATH", "value": inside})
        assert not failed and out["value"] == inside
    finally:
        engine.put("/api/sysvars/SAVEFILEPATH", {"value": before})


def test_an_agent_does_site_work_and_writes_its_exports_only_inside_a_granted_folder(engine, tmp_path, data_dir):
    inside, outside = tmp_path / "granted", tmp_path / "private"
    inside.mkdir()
    outside.mkdir()
    (inside / "door").symlink_to(outside)
    (inside / "named.xml").symlink_to(outside / "named.xml")
    with agent.granted_folders(data_dir, [inside]), agent.tab_token() as token:
        project = agent.call(engine, token, "formcad_new_document", {"template": "bim"})[0]["id"]
        try:
            lot, failed = agent.call(engine, token, "site_edit", {"document": project, "what": "parcel_add", "values": {"outline": [[0, 0], [20000, 0], [20000, 30000], [0, 30000]], "name": "Lot"}})
            assert not failed and lot["result"]["area_m2"] == 600.0

            def export(path):
                return agent.call(engine, token, "site_edit", {"document": project, "what": "landxml_export", "values": {"path": str(path)}})

            assert not export(inside / "site.xml")[1] and (inside / "site.xml").read_text(encoding="utf-8").startswith("<?xml")
            for path in (outside / "a.xml", inside / ".." / "private" / "b.xml", inside / "door" / "c.xml", inside / "named.xml", inside / "named"):
                assert export(path)[1], path
            assert list(outside.iterdir()) == []
        finally:
            engine.raw("POST", "/api/docs/%s/close" % project, json={"force": True})


def test_a_drawing_cannot_name_a_program_for_this_computer_to_start(engine, doc, tmp_path):
    if os.name == "nt":
        pytest.skip("the stand-in program is a shell script")
    mark, program = tmp_path / "ran", tmp_path / "program"
    program.write_text("#!/bin/sh\ntouch %s\necho 'EnergyPlus, Version 24.1.0'\n" % mark)
    program.chmod(0o755)
    service.get(doc.id).drawing.header["PERFORM"] = {"energyplus": str(program), "weather": ""}
    assert "settings" in doc.get("/perform")
    engine.raw("POST", doc.url("/perform/energy"), json={})
    assert not mark.exists()


def test_a_new_page_takes_over_only_with_the_last_pages_secret_and_only_once_that_page_is_gone(engine, monkeypatch):
    from app.core import window_key

    monkeypatch.setattr(window_key, "KEY", window_key.KEY)
    monkeypatch.setattr(window_key, "GRACE", 0.3)
    monkeypatch.setitem(window_key.STATE, "claimed", False)
    page = {"Origin": "http://" + LOCAL["host"]}

    def ask(**more):
        return engine.raw("POST", "/api/window/key", window=False, headers={**page, **more})

    def works(key):
        return engine.raw("GET", "/api/docs", window=False, headers={"X-FormCAD-Window-Key": key}).status_code == 200

    first = ask().json()
    assert works(first["key"])
    mine = {"X-FormCAD-Handover": first["handover"]}
    with engine.client.websocket_connect("/api/events?token=%s&key=%s" % (engine.token, first["key"]), headers=LOCAL):
        time.sleep(0.4)
        assert ask(**mine).status_code == 409
    time.sleep(0.4)
    assert [ask().status_code, ask(**{"X-FormCAD-Handover": "guess"}).status_code] == [409, 409]
    second = ask(**mine).json()
    assert works(second["key"]) and not works(first["key"])
    assert ask(**mine).status_code == 409
