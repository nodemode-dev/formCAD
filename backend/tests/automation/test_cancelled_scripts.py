"""A cancelled script leaves nothing in the drawing, and LISP is the person's alone, whatever door an agent takes."""
import threading
import time

import pytest

from app.automation import mcp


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


def test_a_person_still_runs_lisp(doc):
    assert doc.command("lisp", code="(+ 1 2)")["result"]["value"] == "3"
    doc.type('(command "_.CIRCLE" "0,0" 5)')
    assert len(doc.entities("circle")) == 1
