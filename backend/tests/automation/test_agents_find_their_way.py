"""Small things that stopped agents: a slow start, a given port, a missing version header, a question for only looking, scales in words, and the nearest edge."""
import pytest

from tests.automation.mcp_client import message, outside_agents, rpc, tool, tools
from tests.review import pdfs


def sheet(doc, folder) -> str:
    path = folder / "a.pdf"
    path.write_bytes(pdfs.sheets())
    return pdfs.add_set(doc, path)


def scale(doc) -> float:
    return doc.get("/review")["sets"][0]["pages"][0]["scale"]


def test_the_first_list_and_a_single_command_come_without_describing_every_command(engine, monkeypatch):
    from app.automation import forms, mcp

    def slow():
        raise AssertionError("every command was described")

    monkeypatch.setattr(forms, "command_tools", slow)
    monkeypatch.setattr(mcp, "_tools_cache", None)
    assert {t["name"] for t in tools(engine)} >= {"formcad_execute", "formcad_search"}
    assert mcp.find_tool("cmd_line")["name"] == "cmd_line" and mcp.find_tool("cmd_nothing") is None and mcp.find_tool("nothing") is None


def test_one_command_is_described_as_in_the_whole_list(engine):
    from app.automation import mcp

    every = {t["name"]: t for t in mcp.tool_list("all")}
    assert all(mcp.find_tool(n) == every[n] for n in ("cmd_line", "cmd_massprop", "formcad_status"))


def test_connecting_to_a_port_needs_no_key_by_hand_but_stays_on_this_computer(monkeypatch, tmp_path):
    from app.automation import stdio
    from app.core import config

    for name in ("FORMCAD_URL", "FORMCAD_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    (tmp_path / stdio.TOKEN_FILE).write_text("the-key\n", encoding="utf-8")
    assert stdio.discover_engine("127.0.0.1:8397") == ("http://127.0.0.1:8397", "the-key")
    with pytest.raises(RuntimeError, match="never sent elsewhere"):
        stdio.discover_engine("example.com:8397")


def test_the_key_is_not_sent_to_another_program(monkeypatch, tmp_path):
    import http.server
    import threading

    from app.automation import stdio
    from app.core import config

    seen = []

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(dict(self.headers))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"hello")

        def log_message(self, *a):
            pass

    for name in ("FORMCAD_URL", "FORMCAD_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    (tmp_path / stdio.TOKEN_FILE).write_text("the-key\n", encoding="utf-8")
    other = http.server.HTTPServer(("127.0.0.1", 0), Other)
    threading.Thread(target=other.serve_forever, daemon=True).start()
    try:
        with pytest.raises(RuntimeError, match="not FormCAD"):
            stdio.discover_engine("127.0.0.1:%d" % other.server_port)
    finally:
        other.shutdown()
        other.server_close()
    assert seen and "the-key" not in str(seen)


def test_a_client_that_sends_no_version_header_is_answered_as_in_march_2025(engine):
    outside_agents(engine, "allowed")
    r = engine.raw("POST", "/mcp", json=message("tools/list", {}))
    assert r.status_code == 200 and r.json()["result"]["tools"]
    r = engine.raw("POST", "/mcp", json=message("tools/call", {"name": "formcad_status", "arguments": {}}))
    assert r.status_code == 200 and "error" not in r.json(), r.text


def test_looking_at_a_review_asks_nobody_and_changing_it_does(engine, tmp_path):
    doc = engine.new_doc(template="bim")
    sid = sheet(doc, tmp_path)
    was = scale(doc)
    outside_agents(engine, "ask")
    look = tool(engine, "review_edit", {"what": "list", "document": doc.id})["result"]
    assert not look.get("isError"), look
    change = tool(engine, "review_edit", {"what": "calibrate", "values": {"set": sid, "page": 1, "scale": 100}, "document": doc.id})["result"]
    assert change.get("isError") and scale(doc) == was


@pytest.mark.parametrize("said, number", [("1:100", 100), ("1/50", 50), (20, 20), ("2:1", 0.5)])
def test_a_scale_may_be_written_as_on_a_drawing(doc, tmp_path, said, number):
    sid = sheet(doc, tmp_path)
    doc.post("/review/sets/%s/pages/1/calibrate" % sid, {"scale": said})
    assert scale(doc) == pytest.approx(number)


@pytest.mark.kernel
def test_the_edge_a_point_lies_on_comes_first_also_when_it_is_a_circle(doc):
    from app.automation import ops
    from app.automation.views import topology

    h = doc.command("cylinder", center=[0, 0, 0], radius=20, height=5)["result"]["handle"]
    first = topology.topology(ops.document(doc.id), h, what="edges", near=[0, 20, 5])["edges"][0]
    assert first["curve"] == "circle" and first["start"][2] == pytest.approx(5) and first["distance"] < 0.2
