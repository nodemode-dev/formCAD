import json
import os
import subprocess

import pytest

from tests.automation.mcp_client import VERSION, message

pytestmark = pytest.mark.live


def serve(repo, tmp_path, lines: list, *extra) -> tuple[int, list, str]:
    env = dict(os.environ, FORMCAD_DATA_DIR=str(tmp_path))
    env.pop("FORMCAD_LOCKED", None)
    text = "".join(json.dumps(m) + "\n" for m in lines)
    done = subprocess.run([str(repo / ("formCAD.bat" if os.name == "nt" else "formCAD")), "mcp", "--settings-dir", str(tmp_path), *extra], input=text, capture_output=True, text=True, timeout=90, cwd=str(repo), env=env)
    replies = [json.loads(line) for line in done.stdout.splitlines() if line.strip()]
    return done.returncode, replies, done.stderr


def test_the_stdio_server_answers_initialize_and_tools_list_and_exits_cleanly_when_input_ends(repo, tmp_path):
    code, replies, err = serve(repo, tmp_path, [
        message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "lane11", "version": "1"}}, 1),
        message("notifications/initialized", None, None),
        message("tools/list", {}, 2),
    ])
    assert code == 0, err
    assert [r["id"] for r in replies] == [1, 2]
    assert all(r["jsonrpc"] == "2.0" for r in replies)
    assert replies[0]["result"]["protocolVersion"] == VERSION
    names = {t["name"] for t in replies[1]["result"]["tools"]}
    assert {"formcad_execute", "formcad_status", "formcad_search", "formcad_steps"} <= names
    assert len(names) <= 16 and not [n for n in names if n.startswith("cmd_")]


def test_the_input_is_utf_8_whatever_the_computer_uses_and_a_wrong_byte_does_not_end_the_server(repo, tmp_path):
    word = "Größe 橋 kůň"
    lines = [message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "lane11", "version": "1"}}, 1), message("tools/call", {"name": "formcad_new_document", "arguments": {}}, 2),
             message("tools/call", {"name": "cmd_text", "arguments": {"point": [0, 0], "height": 5, "text": word}}, 3), message("tools/call", {"name": "formcad_query_entities", "arguments": {"kind": "text"}}, 4)]
    sent = b"".join(json.dumps(m, ensure_ascii=False).encode("utf-8") + b"\n" for m in lines[:3]) + b'{"jsonrpc":"2.0","id":9,"method":"ping","params":{"x":"\xff\xe4"}}\n' + json.dumps(lines[3]).encode() + b"\n"
    env = dict(os.environ, FORMCAD_DATA_DIR=str(tmp_path), PYTHONIOENCODING="cp1252:strict")
    env.pop("FORMCAD_LOCKED", None)
    done = subprocess.run([str(repo / ("formCAD.bat" if os.name == "nt" else "formCAD")), "mcp"], input=sent, capture_output=True, timeout=90, cwd=str(repo), env=env)
    by_id = {r["id"]: r for r in map(json.loads, done.stdout.splitlines())}
    assert done.returncode == 0 and set(by_id) == {1, 2, 3, 4, 9}, done.stderr
    assert by_id[4]["result"]["structuredContent"]["entities"][0]["text"] == word


def test_no_broken_message_ends_the_way_to_an_open_window(monkeypatch):
    import io
    import sys

    from app.automation import stdio

    odd = ["[" * 100000, '{"id":1,"method":"initialize","params":{"protocolVersion":"a\\nb: c","clientInfo":{"name":"x\\ny"}}}', '{"id":2,"method":"ping"}', '{"id":3,"method":"tools/list","params":"\\ud800"}', "null", "7", '{"id":{"a":[]},"method":4}', '{"id":5,"method":"ping"}']
    seen = []

    def forward(url, token, text, version="", *more):
        seen.append(version)
        if '"id":3' in text:
            raise ValueError("odd header")
        return '{"jsonrpc":"2.0","id":%s,"result":{}}' % json.loads(text)["id"] if isinstance(json.loads(text), dict) and isinstance(json.loads(text).get("id"), int) else None, True

    out = io.StringIO()
    monkeypatch.setattr(stdio, "discover_engine", lambda connect="": ("http://127.0.0.1:1", "t"))
    monkeypatch.setattr(stdio, "forward", forward)
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(odd) + "\n"))
    monkeypatch.setattr(sys, "stdout", out)
    assert stdio.serve_bridge("auto") == 0
    rows = [json.loads(x) for x in out.getvalue().splitlines()]
    assert {r["id"] for r in rows if isinstance(r["id"], int)} == {1, 2, 3, 5} and rows[0]["error"]["code"] == -32700
    assert "ValueError" in next(r for r in rows if r["id"] == 3)["error"]["message"] and set(seen) == {""}


def test_the_stdio_server_draws_in_its_own_document_and_reports_it_back(repo, tmp_path):
    code, replies, err = serve(repo, tmp_path, [
        message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "lane11", "version": "1"}}, 1),
        message("tools/call", {"name": "formcad_new_document", "arguments": {}}, 2),
        message("tools/call", {"name": "cmd_line", "arguments": {"points": [[0, 0], [3, 4]]}}, 3),
        message("tools/call", {"name": "formcad_no_such_tool", "arguments": {}}, 4),
        message("tools/call", {"name": "formcad_query_entities", "arguments": {"kind": "line"}}, 5),
    ])
    assert code == 0, err
    by_id = {r["id"]: r for r in replies}
    assert by_id[4]["error"]["code"] == -32602
    found = by_id[5]["result"]["structuredContent"]
    assert found["total"] == 1
    line = found["entities"][0]
    assert line["start"][:2] == pytest.approx([0, 0], abs=1e-9) and line["end"][:2] == pytest.approx([3, 4], abs=1e-9)


@pytest.mark.slow
def test_the_stdio_server_with_all_tools_lists_more_command_tools_than_the_default(repo, tmp_path):
    hello = message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "lane11", "version": "1"}}, 1)
    listing = message("tools/list", {}, 2)
    _, core, _ = serve(repo, tmp_path, [hello, listing])
    code, every, err = serve(repo, tmp_path, [hello, listing], "--tools", "all")
    assert code == 0, err
    core_names = {t["name"] for t in core[1]["result"]["tools"]}
    all_names = {t["name"] for t in every[1]["result"]["tools"]}
    assert core_names < all_names and "cmd_vaultlog" in all_names
