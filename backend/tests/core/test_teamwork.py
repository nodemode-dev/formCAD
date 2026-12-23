import gzip
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from app.team import shared

BACKEND = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(check, seconds: float = 8.0, what: str = "that did not happen in time"):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = check()
        if got:
            return got
        time.sleep(0.02)
    raise AssertionError(what)


@pytest.fixture()
def team(engine):
    port = free_port()
    info = engine.post("/api/team/host", {"project": "t%d" % port, "port": port})
    engine.post("/api/team/join", {"url": info["url"], "token": info["token"], "user": "Ana"})
    yield info
    for ws in info.get("open", []):
        ws.close()
    engine.delete("/api/team/host")


class Other:
    def __init__(self, info: dict, doc, name: str = "Ben", token: str = "token"):
        self.url = info["url"]
        auth = {"Authorization": "Bearer " + info[token]}
        who = httpx.post(self.url + "/live/join", json={"user": name}, headers=auth).json()
        self.headers = {**auth, "X-Team-Member": "%s:%s" % (who["uid"], who["key"])}
        self.remote = httpx.get(self.url + "/live/docs", headers=self.headers).json()["docs"][-1]["id"]
        self.ws = connect("ws" + self.url[4:] + "/live/docs/%s/socket" % self.remote, additional_headers=self.headers, proxy=None).__enter__()
        info.setdefault("open", []).append(self.ws)
        self.ws.send(json.dumps({"t": "hello", "proto": 1, "cid": os.urandom(12).hex(), "since": 0}))
        self.seen: list = []
        self.wait("live")
        self.seq = 0

    def wait(self, kind: str, test=lambda m: True) -> dict:
        end = time.monotonic() + 8
        while time.monotonic() < end:
            m = json.loads(self.ws.recv(timeout=8))
            self.seen.append(m)
            if m["t"] == kind and test(m):
                return m
        raise AssertionError("no %s arrived" % kind)

    def change(self, *ops) -> dict:
        self.seq += 1
        self.ws.send(json.dumps({"t": "b", "seq": self.seq, "label": "BY HAND", "ops": list(ops)}))
        return self.wait("ok", lambda m: m["seq"] == self.seq)

    def refused(self, *ops) -> str:
        self.seq += 1
        self.ws.send(json.dumps({"t": "b", "seq": self.seq, "label": "BY HAND", "ops": list(ops)}))
        return self.wait("no", lambda m: m["seq"] == self.seq)["message"]


def share(doc, info: dict, name: str) -> None:
    doc.post("/team/share", {"url": info["url"], "name": name})
    until(lambda: doc.get("/team")["state"] == "live")


def sent(doc) -> bool:
    s = doc.get("/team")
    return s["state"] == "live" and not s["queued"]


def test_undo_takes_back_your_own_change_and_never_someone_elses(team, doc):
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "undo")
    ben = Other(team, doc)
    doc.command("circle", center=[5, 5], radius=2)
    ben.wait("b")
    ben.change(["a", 900000001, {"kind": "circle", "center": [50.0, 50.0, 0.0], "radius": 7.0}])
    until(lambda: doc.kinds() == {"line": 1, "circle": 2})
    doc.undo()
    assert [e["radius"] for e in doc.entities("circle")] == [7.0]
    doc.redo()
    mine = next(e for e in doc.entities("circle") if e["radius"] == 2)
    until(lambda: sent(doc))
    ben.change(["m", mine["handle"], {"color": ["=", 3]}])
    until(lambda: any(e["handle"] == mine["handle"] and e["color"] == 3 for e in doc.entities("circle")))
    answer = doc.engine.raw("POST", doc.url("/undo"), json={"steps": 1})
    assert answer.status_code == 409 and "Ben" in answer.text
    assert doc.kinds() == {"line": 1, "circle": 2}


def test_a_colleague_gets_the_plans_i_send_and_never_the_place_of_a_file_on_my_computer(team, doc, tmp_path):
    from pypdf import PdfWriter

    def plans(n: int) -> Path:
        w = PdfWriter()
        for _ in range(n):
            w.add_blank_page(842, 595)
        w.write(tmp_path / ("plans%d.pdf" % n))
        return tmp_path / ("plans%d.pdf" % n)

    doc.post("/review/sets", {"path": str(plans(2))})
    share(doc, team, "house")
    ben = Other(team, doc)
    sid = doc.post("/review/sets", {"path": str(plans(3))})["result"]["id"]
    assert "plans3.pdf" in json.dumps(ben.wait("b"))
    whole = httpx.get(ben.url + "/live/docs/%s/snapshot" % ben.remote, headers=ben.headers).content
    told = gzip.decompress(whole).decode("utf-8")
    assert "plans2.pdf" in told and str(tmp_path) not in told + json.dumps(ben.seen)
    sent_as = doc.post("/review/sets/%s/send" % sid)["result"]["sha"]
    got = httpx.get(ben.url + "/live/blobs/files/%s.bin" % sent_as, headers=ben.headers)
    assert got.content == plans(3).read_bytes()


def test_a_viewer_a_held_object_and_a_broken_message_change_nothing(team, doc):
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "guard")
    line = doc.only("line")
    viewer = Other(team, doc, "Vera", "viewer_token")
    assert "viewer" in viewer.refused(["x", line["handle"]])
    ben = Other(team, doc)
    doc.post("/team/reserve", {"ids": [str(line["handle"])]})
    assert "Ana" in ben.refused(["x", line["handle"]])
    doc.post("/team/release", {"ids": [str(line["handle"])]})
    ben.refused(["m", line["handle"], {"start": ["=", "not a point"]}])
    ben.refused(["a", 900000002, {"kind": "circle", "center": [0.0, 0.0, 0.0], "radius": -1.0}])
    ben.refused(["h", "TEAM", ["+", {"url": "http://example.invalid"}]])
    assert doc.only() == line
    with pytest.raises(ConnectionClosed):
        ben.ws.send("x" * (3 * 1024 * 1024))
        while True:
            ben.ws.recv(timeout=8)
    assert httpx.get(team["url"] + "/live/docs", headers={"Authorization": "Bearer nothing"}).status_code == 401


def test_a_viewer_leaves_every_place_to_the_editors_and_a_change_too_deep_to_store_is_refused(team, doc, monkeypatch):
    monkeypatch.setattr(shared, "MAX_SLOT", 3)
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "places")
    viewer = Other(team, doc, "Vera", "viewer_token")
    for _ in range(6):
        assert httpx.post(viewer.url + "/live/docs/%s/seat" % viewer.remote, params={"cid": os.urandom(12).hex()}, headers=viewer.headers).status_code == 200
    ben = Other(team, doc)
    ben.change(["a", 900000001, {"kind": "circle", "center": [1.0, 2.0, 0.0], "radius": 3.0}])
    deep = 1
    for _ in range(500):
        deep = [deep]
    assert "nested" in ben.refused(["h", "ZZ", ["+", {"v": deep}]])
    until(lambda: doc.kinds() == {"line": 1, "circle": 1})


def test_a_file_closed_while_others_work_catches_up_and_a_named_version_comes_back(team, docs, engine, tmp_path):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "return")
    first = doc.post("/team/versions", {"name": "Before"})
    path = tmp_path / "shared.fcad"
    doc.save(path)
    ben = Other(team, doc)
    doc.close()
    ben.change(["a", 900000003, {"kind": "circle", "center": [1.0, 2.0, 0.0], "radius": 3.0}])
    back = docs.open(path)
    until(lambda: back.kinds() == {"line": 1, "circle": 1})
    rows = back.get("/team/history")["rows"]
    assert rows[0]["who"] == "Ben" and rows[0]["label"] == "BY HAND"
    assert back.get("/team/compare", older=first["rev"])["counts"]["added"] == 1
    back.post("/team/restore", {"rev": first["rev"]})
    assert back.kinds() == {"line": 1}
    back.undo()
    assert back.kinds() == {"line": 1, "circle": 1}


def test_site_and_concept_work_travels_like_the_drawing_does(team, docs):
    doc = docs()
    doc.engine.post("/api/docs/%s/building/storeys" % doc.id, {"name": "Level 1", "height": 3000})
    share(doc, team, "campus")
    ben = Other(team, doc)
    doc.post("/site/structures", {"at": [1000, 2000], "rim": 5000})
    got = ben.wait("b", lambda m: any(op[0] == "h" and op[1] == "SITE" for op in m["b"]["ops"]))
    name, change = next((op[1], op[2]) for op in got["b"]["ops"] if op[1] == "SITE")
    held = change[1]["structures"]
    assert name == "SITE" and [s["rim"] for s in (held if change[0] == "+" else held[1]).values()] == [5000.0]
    ben.change(["h", "SITE", ["{", {"structures": ["{", {"MH77": ["+", {"id": "MH77", "name": "Ben", "at": [0.0, 0.0], "rim": 100.0, "invert": -900.0, "diameter": 1200.0, "network": "storm"}]}]}]])
    until(lambda: len(doc.get("/site")["structures"]) == 2)


def test_survey_points_two_people_add_at_the_same_moment_are_both_kept(team, docs):
    doc = docs()
    share(doc, team, "survey")
    ben = Other(team, doc)
    point = lambda key: {"id": key, "name": key, "code": "GS", "x": 0.0, "y": 9000.0, "z": 5.0}
    names = lambda: sorted(p["name"] for p in doc.get("/site")["points"])
    doc.post("/site/points", {"points": [{"x": 1, "y": 2, "z": 3, "name": "a1"}]})
    until(lambda: sent(doc))
    ben.change(["h", "SITE", ["+", {"points": {"CPA1": point("CPA1")}}]])
    until(lambda: names() == ["CPA1", "a1"])
    doc.post("/site/points", {"points": [{"x": 4, "y": 5, "z": 6, "name": "a2"}]})
    until(lambda: sent(doc))
    ben.change(["h", "SITE", ["{", {"points": ["{", {"CPA2": ["+", point("CPA2")]}]}]])
    until(lambda: names() == ["CPA1", "CPA2", "a1", "a2"])


def test_two_vaults_meet_on_the_team_server_and_show_a_conflict(team, docs, engine, tmp_path):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    doc.save(tmp_path / "a.fcad")
    vault = "/api/vault/default"
    number = engine.post(vault + "/checkin", {"doc_session": doc.id, "name": "Plate", "message": "one"})["doc"]
    engine.post(vault + "/remote", {"url": team["url"], "user": "Ana"})
    assert engine.post(vault + "/remote/push", {"doc": number})["moved"] == ["heads/main"]
    other = "/api/vault/" + engine.post("/api/vault", {"name": "Second"})["id"]
    engine.post(other + "/remote", {"url": team["url"], "user": "Ana"})
    assert engine.post(other + "/remote/pull", {"doc": number})["versions"] == 1
    engine.post("%s/docs/%s/checkout" % (other, number), {"path": str(tmp_path / "b.fcad")})
    copy = docs.open(tmp_path / "b.fcad")
    assert copy.kinds() == {"line": 1}
    for d, where, r in ((doc, vault, 5), (copy, other, 6)):
        d.command("circle", center=[0, 0], radius=r)
        d.save()
        engine.post(where + "/checkin", {"doc_session": d.id, "message": "circle"})
    assert not engine.post(vault + "/remote/push", {"doc": number})["conflicts"]
    assert engine.post(other + "/remote/push", {"doc": number})["conflicts"][0]["ref"] == "heads/main"
    assert engine.post(other + "/remote/pull", {"doc": number})["conflicts"][0]["branch"].startswith("main~")


@pytest.mark.live
def test_three_computers_editing_one_drawing_with_dropped_connections_end_identical(team, engine, docs, tmp_path):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "soak")
    remote = httpx.get(team["url"] + "/live/docs", headers=Other(team, doc, "Eve").headers).json()["docs"][-1]["id"]
    people = []
    try:
        for i in range(3):
            (tmp_path / str(i)).mkdir()
            cfg = {"data": str(tmp_path / str(i)), "port": int(team["url"].rsplit(":", 1)[1]), "token": team["token"], "name": "Person %d" % i, "seed": 40 + i, "docs": [[remote, False]], "steps": 45, "drop": 0.06, "away": 0.2, "part_share": 0.0, "pace": 0.0}
            people.append(subprocess.Popen([sys.executable, "-m", "tests.support.coedit_client", json.dumps(cfg)], cwd=BACKEND, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))

        def ask(word: str, answer: str) -> list:
            for p in people:
                p.stdin.write(word + "\n")
                p.stdin.flush()
            out = []
            for p in people:
                line = p.stdout.readline()
                while line and not line.startswith(answer):
                    line = p.stdout.readline()
                assert line, "a person's program ended early"
                out.append(line[len(answer):].strip())
            return out

        for p in people:
            assert p.stdout.readline().startswith("READY")
        assert sum(json.loads(x)["drops"] for x in ask("GO", "DONE")) >= 2

        def settled():
            rows = [json.loads(x)[0] for x in ask("HASH", "HASH")]
            return rows if all(r["quiet"] for r in rows) and len({r["rev"] for r in rows}) == 1 else None

        rows = until(settled, 40, "the three copies did not come to rest")
        assert len({r["digest"] for r in rows}) == 1
        assert rows[0]["rev"] > 80 and rows[0]["resyncs"] == 0
        until(lambda: doc.get("/team")["rev"] == rows[0]["rev"])
        assert len(doc.handles()) == rows[0]["entities"]
    finally:
        for p in people:
            p.kill()
