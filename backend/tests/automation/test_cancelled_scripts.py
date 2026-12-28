"""A cancelled script leaves nothing in the drawing, and LISP is the person's alone, whatever door an agent takes."""
import threading
import time

import pytest

from app.automation import mcp, ops


@pytest.fixture()
def server(engine, monkeypatch):
    from app.automation import agents

    monkeypatch.setitem(agents.HEADLESS, "on", True)
    s = mcp.Server("all", "full", "tester")
    s.legacy = True
    return s


def call(server, name, args, ident=1):
    return server.handle({"jsonrpc": "2.0", "id": ident, "method": "tools/call", "params": {"name": name, "arguments": args}})["result"]


def test_a_cancelled_script_takes_back_what_it_drew(server, doc):
    doc.command("circle", center=[0, 0], radius=5)
    lines = "\n".join("LINE 0,%d 10,%d \nDELAY 40" % (i, i) for i in range(200))
    got = {}
    work = threading.Thread(target=lambda: got.update(call(server, "formcad_script", {"text": lines, "document": doc.id}, 7)))
    work.start()
    end = time.monotonic() + 15
    while len(doc.entities()) < 4 and time.monotonic() < end:
        time.sleep(0.02)
    assert len(doc.entities()) >= 4
    server.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
    work.join(10)
    assert not work.is_alive() and got["isError"]
    time.sleep(0.3)
    assert [e["kind"] for e in doc.entities()] == ["circle"]


@pytest.mark.parametrize("name", ["formcad_script", "formcad_execute", "formcad_command_line"])
def test_a_long_script_is_taken_back_whole_whatever_started_it(server, doc, tmp_path, monkeypatch, name):
    from app.automation import macros

    monkeypatch.setattr(macros, "load_settings", lambda: {"agentFolders": [str(tmp_path)]})
    text = "\n".join("CIRCLE %d,0 4" % i for i in range(15000)) + "\n"
    path = tmp_path / "long.scr"
    path.write_text(text, encoding="utf-8")
    args = {"formcad_script": {"text": text}, "formcad_execute": {"command": "script", "args": {"data": text}}, "formcad_command_line": {"text": "SCRIPT %s" % path}}[name]
    doc.command("circle", center=[0, 0], radius=5)
    got = {}
    work = threading.Thread(target=lambda: got.update(call(server, name, {**args, "document": doc.id}, 8)))
    work.start()
    held = ops.document(doc.id)
    end = time.monotonic() + 60
    while len(held.drawing.ents) < 2500 and time.monotonic() < end:
        time.sleep(0.01)
    server.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 8}})
    work.join(30)
    assert not work.is_alive() and got["isError"] and "more commands than undo keeps" not in str(got)
    assert len(doc.entities()) == 1 and held.get_runner().script is None and len(held.undo.steps) == 1


def test_a_script_that_is_not_cancelled_keeps_its_lines(server, doc):
    out = call(server, "formcad_script", {"text": "LINE 0,0 10,0 \n", "document": doc.id})
    assert not out.get("isError") and len(doc.entities("line")) == 1


@pytest.mark.parametrize("name,args", [("formcad_execute", {"command": "lisp", "args": {"code": "(+ 1 2)"}}), ("formcad_steps", {"steps": [{"command": "lisp", "args": {"code": "(command \"_.CIRCLE\" \"0,0\" 5)"}}]}),
                                       ("formcad_script", {"text": "(command \"_.CIRCLE\" \"0,0\" 5)\n"}), ("formcad_script", {"text": "CIRCLE 0,0 (+ 1 2)\n"})])
def test_an_agent_is_sent_to_the_tools_it_has_instead_of_lisp(server, doc, name, args):
    out = call(server, name, {**args, "document": doc.id})
    said = str(out)
    assert "LISP is not available to outside agents" in said and "formcad_steps" in said and "formcad_script" in said
    assert doc.entities() == [], said


@pytest.mark.parametrize("name,args", [("formcad_execute", {"command": "lisp", "args": {"inputs": ["command \"_.CIRCLE\" \"0,0\" 5"]}}), ("formcad_script", {"text": "LISP\ncommand \"_.CIRCLE\" \"0,0\" 5\n"}),
                                       ("formcad_command_line", {"text": "LISP"}), ("formcad_command_line", {"text": "MULTIPLE LISP"}), ("formcad_command_line", {"text": "APPLOAD"})])
def test_the_prompt_of_lisp_is_closed_to_an_agent(server, doc, name, args):
    out = call(server, name, {**args, "document": doc.id})
    call(server, "formcad_command_line", {"text": 'command "_.CIRCLE" "0,0" 5', "document": doc.id})
    assert "LISP is not available to outside agents" in str(out) and doc.entities() == []


def test_an_agent_cannot_answer_a_prompt_of_lisp_that_a_person_opened(server, doc, tmp_path, monkeypatch):
    from app.automation import macros

    path = tmp_path / "ring.lsp"
    path.write_text('(command "_.CIRCLE" "0,0" 5)', encoding="utf-8")
    monkeypatch.setattr(macros, "load_settings", lambda: {"agentFolders": [str(tmp_path)]})
    for word, answer in (("LISP", 'command "_.CIRCLE" "0,0" 5'), ("APPLOAD", str(path))):
        doc.type(word)
        out = call(server, "formcad_command_line", {"text": answer, "document": doc.id})
        assert "LISP is not available to outside agents" in str(out) and doc.entities() == []


def test_a_person_still_runs_lisp(doc):
    assert doc.command("lisp", code="(+ 1 2)")["result"]["value"] == "3"
    doc.type('(command "_.CIRCLE" "0,0" 5)')
    assert len(doc.entities("circle")) == 1
