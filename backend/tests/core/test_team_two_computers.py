import sys
import time
from pathlib import Path

import pytest

from app.team import live, tls, vaulthost
from tests.core.test_teamwork import Other, sent, share, team, until  # noqa: F401

BACKEND = Path(__file__).resolve().parents[2]


def test_a_certificate_from_a_clock_hours_ahead_or_long_expired_is_trusted_and_another_one_never(tmp_path):
    import datetime
    import socket
    import ssl
    import threading

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization

    made = tls.ensure(tmp_path / "a", "192.168.7.9")
    key = serialization.load_pem_private_key(Path(made["key"]).read_bytes(), None)
    now = datetime.datetime.now(datetime.timezone.utc)

    def certificate(first: int, last: int) -> str:
        name = x509.Name([])
        made_now = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
        made_now = made_now.not_valid_before(now + datetime.timedelta(days=first)).not_valid_after(now + datetime.timedelta(days=last))
        return made_now.add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()

    def met(served: str, trusted: str) -> bool:
        (tmp_path / "c.pem").write_text(served)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(tmp_path / "c.pem", made["key"])
        a, b = socket.socketpair()

        def serve() -> None:
            try:
                ctx.wrap_socket(a, server_side=True).close()
            except OSError:
                a.close()

        t = threading.Thread(target=serve)
        t.start()
        try:
            tls.context(trusted).wrap_socket(b, server_hostname="10.0.0.5").close()
            return True
        except ssl.SSLError:
            return False
        finally:
            b.close()
            t.join()

    early, late = certificate(1, 700), certificate(-700, -1)
    assert met(early, early) and met(late, late)
    other = tls.ensure(tmp_path / "b", "192.168.7.9")["pem"]
    assert not met(early, other)


def test_a_copy_saved_before_the_last_change_takes_that_change_back_after_a_crash_and_goes_on(team, docs, engine, tmp_path):
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    share(doc, team, "crash")
    doc.command("circle", center=[1, 1], radius=1)
    until(lambda: sent(doc))
    doc.save(tmp_path / "crash.fcad")
    early = (tmp_path / "crash.fcad").read_bytes()
    for r in (2, 3):
        doc.command("circle", center=[9, 9], radius=r)
    until(lambda: sent(doc))
    doc.close()
    (tmp_path / "crash.fcad").write_bytes(early)
    ben = Other(team, doc)
    again = docs.open(tmp_path / "crash.fcad")
    again.command("circle", center=[5, 5], radius=4)
    until(lambda: sent(again))
    until(lambda: sorted(e["radius"] for e in again.entities("circle")) == [1, 2, 3, 4])
    seen = ben.wait("b", lambda m: any(op[0] == "a" and op[2].get("radius") == 4 for op in m["b"]["ops"]))
    assert seen["b"]["who"] == "Ana"
    time.sleep(1.2)
    status = again.get("/team")
    assert status["resyncs"] == 0 and not any("read again" in n["text"] or "taken back" in n["text"] for n in status["notes"])
    assert len({e["handle"] for e in again.entities()}) == 5


def test_a_changed_reopened_file_never_takes_its_own_new_change_for_one_the_host_has(team, docs, tmp_path):
    doc = docs()
    share(doc, team, "clash")
    doc.save(tmp_path / "clash.fcad")
    early = (tmp_path / "clash.fcad").read_bytes()
    doc.command("circle", center=[9, 9], radius=2)
    until(lambda: sent(doc))
    doc.close()
    (tmp_path / "clash.fcad").write_bytes(early)
    info = team
    port = int(info["url"].rsplit(":", 1)[1])
    doc.engine.delete("/api/team/host")
    again = docs.open(tmp_path / "clash.fcad")
    again.command("circle", center=[5, 5], radius=4)
    assert again.get("/team")["queued"] == 1
    doc.engine.post("/api/team/host", {"project": "t%d" % port, "port": port})
    until(lambda: sent(again), 15)
    until(lambda: sorted(e["radius"] for e in again.entities("circle")) == [2, 4])
    time.sleep(1.2)
    assert again.get("/team")["resyncs"] == 0


def test_an_agent_on_a_computer_with_another_clock_is_shown_when_it_works(team, doc):
    share(doc, team, "clock")
    ben = Other(team, doc)
    import json

    ben.ws.send(json.dumps({"t": "p", "p": {"space": "model", "agent": {"label": "LINE", "t": time.time() - 11000, "at": [1, 2]}}}))
    row = until(lambda: next((p for p in doc.get("/team")["people"] if p["p"]), None))
    assert abs(row["p"]["agent"]["t"] - time.time()) < 5


def test_a_colleague_with_another_version_is_told_once(team, doc):
    share(doc, team, "versions")
    Other(team, doc)
    until(lambda: any("Ben runs an older FormCAD" in n["text"] for n in doc.get("/team")["notes"]))
    Other(team, doc, "Cem")
    until(lambda: any("Cem runs" in n["text"] for n in doc.get("/team")["notes"]))
    assert sum("Ben runs" in n["text"] for n in doc.get("/team")["notes"]) == 1


def test_versions_are_taken_parents_first_whatever_the_clocks_said():
    rows = [{"hash": "c", "parents": ["b"]}, {"hash": "a", "parents": ["x"]}, {"hash": "d", "parents": ["b", "c"]}, {"hash": "b", "parents": ["a"]}]
    assert [r["hash"] for r in vaulthost.parents_first(rows)] == ["a", "b", "c", "d"]


def test_a_version_and_a_release_are_never_older_than_what_they_follow(docs, engine, tmp_path, monkeypatch):
    from app.vault import base, commit, pdm

    vault = "/api/vault/" + engine.post("/api/vault", {"name": "Clock"})["id"]
    doc = docs()
    doc.command("line", points=[[0, 0], [30, 40]])
    doc.save(tmp_path / "a.fcad")
    ahead = base.now() + 9000
    monkeypatch.setattr(commit, "now", lambda: ahead)
    monkeypatch.setattr(pdm, "now", lambda: ahead)
    first = engine.post(vault + "/checkin", {"doc_session": doc.id, "name": "Plate", "message": "one"})
    monkeypatch.undo()
    doc.command("circle", center=[0, 0], radius=5)
    doc.save()
    engine.post(vault + "/checkin", {"doc_session": doc.id, "message": "two"})
    rows = engine.get("%s/docs/%s/log" % (vault, first["doc"]))
    rows = rows.get("versions") or rows.get("log") or rows
    assert [r["message"] for r in rows] == ["two", "one"]


def test_the_first_mark_of_two_people_at_the_same_moment_keeps_both(team, docs, tmp_path):
    from tests.review import pdfs

    doc = docs()
    (tmp_path / "p.pdf").write_bytes(pdfs.sheets(1))
    sid = pdfs.add_set(doc, tmp_path / "p.pdf")
    share(doc, team, "marks")
    ben = Other(team, doc)
    pdfs.mark(doc, sid, "rect", [[10, 10], [50, 50]])
    theirs = ben.wait("b", lambda m: "marks" in str(m["b"]["ops"]))["b"]["ops"]
    row = next(op for op in theirs if op[1] == "REVIEW")[2][1]["marks"]
    assert row[0] == "#", "the whole list was sent, which would take away what someone else adds at the same time"
    ben.change(["h", "REVIEW", ["{", {"marks": ["#", "id", [], [], [[2, None, ["K100001"]]], [{**row[5][0], "id": "K100001"}]]}]])
    until(lambda: len(pdfs.marks(doc)) == 2)


def test_an_invitation_is_all_that_is_needed_and_a_cut_one_says_so(engine):
    from app.team import invite

    from tests.core.test_teamwork import free_port

    info = engine.post("/api/team/host", {"project": "invited", "port": free_port(), "tls": True})
    try:
        assert engine.post("/api/team/host", {"project": "invited"})["invite"] == info["invite"]
        got = engine.post("/api/team/join", {"url": " %s \n%s" % (info["viewer_invite"][:40], info["viewer_invite"][40:]), "user": "Vera"})
        assert (got["url"], got["role"], got["name"]) == (info["url"], "viewer", "Vera")
        assert invite.read(info["invite"])["token"] == info["token"]
        answer = engine.raw("POST", "/api/team/join", json={"url": info["invite"][:-9], "user": "Vera"})
        assert answer.status_code == 400 and "not complete" in answer.text
        state = engine.get("/api/team/host")
        assert state["hosting"] and state["last"]["project"] == "invited" and "token" not in str(state)
    finally:
        engine.delete("/api/team/host")
    assert not engine.get("/api/team/host")["hosting"]


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux answers on every 127.x address")
def test_a_host_at_another_address_is_known_by_its_certificate_and_work_goes_on(engine, docs):
    from tests.core.test_teamwork import free_port

    port = free_port()
    place = lambda ip, **kw: engine.post("/api/team/host", {"project": "moving", "host": ip, "port": port, "tls": True, **kw})
    first = place("127.0.0.2")
    try:
        engine.post("/api/team/join", {"url": first["invite"], "user": "Ana"})
        doc = docs()
        share(doc, first, "moving")
        engine.delete("/api/team/host")
        second = place("127.0.0.3")
        assert second["fingerprint"] == first["fingerprint"]
        doc.command("circle", center=[5, 5], radius=4)
        engine.post("/api/team/join", {"url": second["url"], "user": "Ana"})
        until(lambda: sent(doc), 15)
        assert doc.get("/team")["url"] == second["url"]
        assert [s["url"] for s in engine.get("/api/team/servers")["servers"] if s["url"] in (first["url"], second["url"])] == [second["url"]]
        engine.delete("/api/team/host")
        third = place("127.0.0.3", renew=True)
        until(lambda: doc.get("/team")["state"] == "refused", 15)
        assert "token" in doc.get("/team")["why"]
        doc.command("circle", center=[5, 5], radius=6)
        engine.post("/api/team/join", {"url": third["invite"], "user": "Ana"})
        until(lambda: sent(doc), 15)
    finally:
        engine.delete("/api/team/host")


def test_someone_whose_computer_went_silent_is_let_go_and_an_older_version_is_not(monkeypatch):
    import types

    from app.team import livehost

    d = livehost.LiveDoc(Path("."), {"id": "x", "holds": {}})
    loop = types.SimpleNamespace(call_soon_threadsafe=lambda fn: fn())
    for cid, beats in (("a", True), ("b", True), ("c", False)):
        p = d.peers[cid] = livehost.Peer({"uid": cid, "name": cid, "color": 0}, "editor", cid, loop)
        p.beats = beats
        p.heard -= 60 if cid != "b" else 0
    d.sweep()
    assert sorted(d.peers) == ["b", "c"]
