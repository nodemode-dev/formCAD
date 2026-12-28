import json
import os
import socket
import subprocess
import sys
import time

import pytest

from tests.automation.mcp_client import VERSION, message

pytestmark = pytest.mark.live
HELLO = message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}, 1)


def cli(repo, cwd, data, *words, text=None, port=None, **env):
    given = dict(os.environ, FORMCAD_DATA_DIR=str(data), **env)
    given.pop("FORMCAD_LOCKED", None)
    if port:
        given["FORMCAD_PORT"] = str(port)
    done = subprocess.run([sys.executable, str(repo / "backend" / "formcad_engine.py"), *words], input=text, capture_output=True, text=True, timeout=90, cwd=str(cwd), env=given)
    return done.returncode, done.stdout, done.stderr


def test_relative_names_are_read_and_written_where_the_shell_stands(repo, tmp_path):
    code, _, err = cli(repo, tmp_path, tmp_path / "d", "run", "--new", "--command", 'circle {"center":[0,0],"radius":5}', "--command", 'export {"path":"sub.dxf"}', "--save", "own.fcad")
    assert code == 0, err
    assert (tmp_path / "sub.dxf").is_file() and (tmp_path / "own.fcad").is_file()


def test_a_script_that_ends_inside_a_command_and_a_wrong_name_give_an_error_code(repo, tmp_path):
    code, _, err = cli(repo, tmp_path, tmp_path / "d", "run", "--new", "--command", 'circle {"center":[0,0],"radus":5}', "--save", "never.dxf")
    assert code == 1 and "radius" in err and not (tmp_path / "never.dxf").exists()
    code, out, err = cli(repo, tmp_path, tmp_path / "d", "tool", "nosuchcommand", "{}")
    assert code == 1 and "Unknown command" in err and json.loads(out)["ok"] is False


def test_a_cancelled_call_over_standard_input_changes_nothing_and_gets_no_answer(repo, tmp_path):
    steps = [{"command": "circle", "args": {"center": [k, 0], "radius": 1}} for k in range(200)]
    lines = [HELLO, message("tools/call", {"name": "formcad_new_document", "arguments": {}}, 2), message("tools/call", {"name": "formcad_steps", "arguments": {"steps": steps}}, 3),
             message("tools/call", {"name": "formcad_steps", "arguments": {"steps": steps}}, 4), message("notifications/cancelled", {"requestId": 4}, None),
             message("tools/call", {"name": "formcad_query_entities", "arguments": {"limit": 1}}, 5)]
    code, out, err = cli(repo, tmp_path, tmp_path / "d", "mcp", text="".join(json.dumps(m) + "\n" for m in lines))
    assert code == 0, err
    replies = {r["id"]: r for r in map(json.loads, out.splitlines())}
    assert sorted(replies) == [1, 2, 3, 5]
    assert replies[5]["result"]["structuredContent"]["total"] == 200


def test_a_read_only_server_lists_and_runs_no_change(repo, tmp_path):
    lines = [HELLO, message("tools/list", {}, 2), message("tools/call", {"name": "formcad_new_document", "arguments": {}}, 3), message("tools/call", {"name": "formcad_status", "arguments": {}}, 4)]
    code, out, err = cli(repo, tmp_path, tmp_path / "d", "mcp", "--read-only", text="".join(json.dumps(m) + "\n" for m in lines))
    assert code == 0, err
    replies = {r["id"]: r for r in map(json.loads, out.splitlines())}
    assert "formcad_new_document" not in {t["name"] for t in replies[2]["result"]["tools"]}
    assert "error" in replies[3] and replies[4]["result"]["structuredContent"]["documents"] == 0


def test_an_engine_started_from_a_checkout_is_found(repo, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = tmp_path / "d"
    env = dict(os.environ, FORMCAD_DATA_DIR=str(data))
    env.pop("FORMCAD_LOCKED", None)
    engine = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "error"], cwd=str(repo / "backend"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                assert engine.poll() is None
                time.sleep(0.1)
        assert not (data / "engine.port").exists()
        code, out, err = cli(repo, tmp_path, data, "tool", "formcad_status", "--connect", "auto", port=port)
        assert code == 0, err
        assert json.loads(out)["documents"] == 0
        code, _, err = cli(repo, tmp_path, data, "tool", "line", '{"points":[[0,0],[1,1]]}', "--connect", "auto", port=port)
        assert code == 1 and "window is not open" in err
    finally:
        engine.terminate()
        engine.wait(20)
