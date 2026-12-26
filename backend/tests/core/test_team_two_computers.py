import os
import subprocess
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
    assert status["resyncs"] == 0 and not status["notes"]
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
