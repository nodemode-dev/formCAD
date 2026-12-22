import json
import threading

import pytest

from tests.automation.mcp_client import outside_agents, rpc


@pytest.fixture()
def asked(engine, tmp_path):
    """An open window, one granted folder, and a call that a person answers in that window."""
    outside_agents(engine, "ask")
    folder = tmp_path / "granted"
    folder.mkdir()
    engine.put("/api/automation/agents/folders", {"path": str(folder)})
    link = "/api/events?token=%s&key=%s" % (engine.token, engine.window)
    with engine.client.websocket_connect(link, headers={"host": "127.0.0.1:8290"}) as window:

        def next_question():
            while True:
                event = json.loads(window.receive_text())
                if event.get("type") == "consent" and event.get("event") == "asked":
                    return event["request"]

        def call(tool, args, answers=(), **headers):
            out = {}
            sent = {"x-formcad-agent-%s" % k if k != "agent" else "x-formcad-agent": v for k, v in headers.items()}
            work = threading.Thread(target=lambda: out.update(rpc(engine, "tools/call", {"name": tool, "arguments": args}, headers=sent)["result"]))
            work.start()
            questions = []
            for answer in answers:
                question = next_question()
                questions.append(question)
                engine.post("/api/automation/agents/consent/" + question["id"], {"answer": answer})
            work.join(20)
            assert not work.is_alive(), "the call still waits for an answer nobody was asked for"
            return not out.get("isError"), out["structuredContent"], questions

        call.folder = folder
        yield call
    engine.delete("/api/automation/agents/grants")
    engine.put("/api/automation/agents/folders", {"path": str(folder), "granted": False})
    outside_agents(engine, "ask")


def line(doc, x=0):
    return {"command": "line", "args": {"points": [[x, 0], [x, 10]]}, "document": doc.id}


def test_a_yes_to_drawing_changes_never_lets_an_agent_write_a_file(engine, doc, asked):
    robin = {"agent": "robin", "key": "robin-has-a-key-of-its-own"}
    target = asked.folder / "out.dxf"

    done, _, questions = asked("formcad_execute", line(doc), ["always"], **robin)
    assert done and questions[0]["level"] == "draw" and questions[0]["offers"] == ["deny", "once", "session", "always"]
    done, _, questions = asked("formcad_execute", line(doc, 5), **robin)
    assert done and not questions

    done, said, questions = asked("formcad_export", {"path": str(target), "document": doc.id}, ["deny"], **robin)
    assert not done and questions[0]["level"] == "files" and questions[0]["folder"] == str(asked.folder) and not target.exists()
    outside_agents(engine, "allowed")
    done, _, questions = asked("formcad_script", {"text": "SAVEAS\n%s\n" % target, "document": doc.id}, ["deny"], **robin)
    assert not done and questions[0]["level"] == "files" and not target.exists()
    outside_agents(engine, "ask")

    done, _, _ = asked("formcad_export", {"path": str(target), "document": doc.id}, ["session"], **robin)
    assert done and target.exists()
    elsewhere = asked.folder.parent / "elsewhere.dxf"
    done, said, questions = asked("formcad_export", {"path": str(elsewhere), "document": doc.id}, **robin)
    assert not done and not questions and "outside the folders" in said["error"] and not elsewhere.exists()


def test_a_lasting_permission_is_asked_again_for_another_key_a_tampered_file_and_after_it_was_taken_back(engine, doc, asked, data_dir):
    robin = {"agent": "robin", "key": "robin-has-a-key-of-its-own"}
    assert asked("formcad_execute", line(doc), ["always"], **robin)[0]

    assert not asked("formcad_execute", line(doc, 1), ["deny"], agent="robin")[0]
    assert not asked("formcad_execute", line(doc, 1), ["deny"], agent="robin", key="somebody-else-with-the-same-name")[0]
    done, _, questions = asked("formcad_execute", line(doc, 1), ["deny"])
    assert not done and questions[0]["offers"] == ["deny", "once"]

    stored = data_dir / "automation.json"
    before = stored.read_text()
    changed = json.loads(before)
    changed["agentGrants"]["filesAll"] = True
    stored.write_text(json.dumps(changed))
    view = engine.get("/api/automation/agents")
    assert view["filesAll"] is False and view["grants"] == [] and view["grantsChangedOutside"] is True
    assert not asked("formcad_execute", line(doc, 1), ["deny"], **robin)[0]
    stored.write_text(before)
    assert asked("formcad_execute", line(doc, 2), **robin)[0]

    grant = engine.get("/api/automation/agents")["grants"][0]
    assert grant["agent"] == "robin" and grant["since"] > 0
    engine.delete("/api/automation/agents/grants/" + grant["id"])
    assert not asked("formcad_execute", line(doc, 3), ["deny"], **robin)[0]
