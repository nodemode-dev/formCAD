import json
import os
import random
import socket
import sys
import threading
import time


class Cable:
    def __init__(self, port: int):
        self.target = ("127.0.0.1", port)
        self.down = False
        self.pairs: set = set()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            here, _ = self.listener.accept()
            if self.down:
                here.close()
                continue
            try:
                there = socket.create_connection(self.target)
            except OSError:
                here.close()
                continue
            for s in (here, there):
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            pair = (here, there)
            self.pairs.add(pair)
            for a, b in (pair, pair[::-1]):
                threading.Thread(target=self._pump, args=(a, b, pair), daemon=True).start()

    def _pump(self, a, b, pair):
        try:
            while True:
                data = a.recv(65536)
                if not data:
                    break
                b.sendall(data)
        except OSError:
            pass
        self._shut(pair)

    def _shut(self, pair):
        self.pairs.discard(pair)
        for s in pair:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def cut(self):
        self.down = True
        for pair in list(self.pairs):
            self._shut(pair)

    def mend(self):
        self.down = False


def main():
    cfg = json.loads(sys.argv[1])
    os.environ["FORMCAD_DATA_DIR"] = cfg["data"]
    os.environ["HOME"] = cfg["data"]
    from app.core import config

    config.data_dir()
    from app.doc.service import service
    from app.team import live, shared, wire
    from tests.support.coedit import Editor
    from app.routers import part  # noqa: F401
    from app.services import secrets

    secrets.keyring = None
    cable = Cable(cfg["port"])
    url = "http://127.0.0.1:%d" % cable.port
    wire.enter(url, cfg["token"], cfg["name"])
    rng = random.Random(cfg["seed"])
    rows = []
    for remote, is_part in cfg["docs"]:
        doc = service.docs[live.open_shared(url, remote)["id"]]
        rows.append((doc, live.of(doc), Editor(doc, random.Random(rng.random()), is_part)))
    print("READY", flush=True)
    sys.stdin.readline()
    drops, start = 0, time.monotonic()
    mend_at = 0.0
    lags = []
    for n in range(cfg["steps"]):
        doc, s, ed = rows[0] if len(rows) == 1 or rng.random() >= cfg["part_share"] else rows[1]
        ed.step()
        if cfg["pace"]:
            time.sleep(rng.random() * cfg["pace"])
        if s.lag and rng.random() < 0.2:
            lags.append(s.lag)
        now = time.monotonic()
        if cable.down and now >= mend_at:
            cable.mend()
        elif not cable.down and rng.random() < cfg["drop"]:
            cable.cut()
            drops += 1
            mend_at = now + rng.random() * cfg["away"]
    cable.mend()
    print("DONE " + json.dumps({"seconds": time.monotonic() - start, "drops": drops, "lags": sorted(lags)[:: max(1, len(lags) // 200)], "errors": [e.errors for _d, _s, e in rows]}), flush=True)
    while True:
        line = sys.stdin.readline().strip()
        if line == "HASH":
            out = []
            for doc, s, _e in rows:
                with doc.lock:
                    quiet = s.live and not s.co.pending and not s.co.mixed and s.checked_rev == s.co.rev
                    out.append({"rev": s.co.rev, "quiet": quiet, "state": s.state, "why": s.why, "pending": len(s.co.pending), "digest": shared.digest(doc.drawing), "resyncs": s.fails, "notes": [x["text"] for x in s.notes][-6:], "entities": len(doc.drawing.ents), "sent": s.status()["sent"], "undo": len(doc.undo.steps)})
            print("HASH " + json.dumps(out), flush=True)
        elif line == "SAVE":
            for i, (doc, _s, _e) in enumerate(rows):
                service.save(doc, os.path.join(cfg["data"], "copy%d.fcad" % i))
            print("SAVED", flush=True)
        else:
            break
    os._exit(0)


if __name__ == "__main__":
    main()
