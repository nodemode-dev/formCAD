"""No message of a client ends the server that holds its unsaved drawing."""
import io
import json
import sys

import pytest

from app.automation import agents, stdio
from tests.automation.mcp_client import VERSION, message


def test_the_server_answers_after_every_message_that_goes_wrong(monkeypatch):
    lines = [json.dumps(message("initialize", {"protocolVersion": VERSION, "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}}, 1)),
             json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": ["odd"]}),
             "[" * 200000,
             json.dumps(message("tools/call", {"name": "formcad_new_document", "arguments": {}}, 2)),
             json.dumps(message("tools/call", {"name": "formcad_display_list", "arguments": {"include": True}}, 3)),
             json.dumps(message("ping", {}, 4))]
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdin", io.StringIO("\n".join(lines) + "\n"))
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setitem(agents.HEADLESS, "on", False)
    was = sys.stderr
    try:
        assert stdio.serve_headless("all") == 0
    finally:
        sys.stderr = was
    got = {r.get("id"): r for r in map(json.loads, out.getvalue().splitlines())}
    assert {1, 2, 3, 4} <= set(got)
    assert isinstance(got[3]["result"]["structuredContent"]["display"], str)
