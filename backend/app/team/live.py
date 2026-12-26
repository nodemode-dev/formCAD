import collections
import json
import os
import re
import secrets
import threading
import time

from app import __version__
from app.doc import events
from app.doc.service import DocumentFault, service
from app.doc.undo import UndoManager
from app.team import coedit, shared, wire
from app.team import ops as O
from app.team.livehost import BIG, MAX_MESSAGE, MAX_SNAPSHOT, PROTO, pack, unpack
from app.team.wire import TeamError

BACKOFF = (0.3, 8.0)
PRESENCE_EVERY = 0.06
CHECK_EVERY = 3.0
CHECK_MAX = 20000
PING_EVERY = 5.0
MAX_NOTES = 50
REOPENED = 256
VERSIONS = "%s runs %s and this computer FormCAD %s. Install the same version on both, or one of them may not know what the other draws."
SILENT = {"ping_interval": 5, "ping_timeout": 10}
MAX_SHOWN = 200
SOCKET_ERRORS = (OSError, TimeoutError, EOFError)
sessions: dict = {}
_lock = threading.RLock()


def link_of(d) -> dict | None:
    t = d.header.get(shared.LINK)
    if not isinstance(t, dict) or not t.get("url") or not t.get("doc") or not t.get("cid"):
        return None
    if t.get("cert"):
        wire.know(t["url"], t["cert"])
    now = wire.current(t["url"])
    return t if now == t["url"] else {**t, "url": now}


def rejoined(url: str) -> None:
    """After joining again: drawings shared under the server's old address go on at the new one, and those it had refused try again."""
    for s in list(sessions.values()):
        now = wire.current(s.url)
        if now != s.url:
            s.url = now
            with s.doc.lock:
                s.doc.drawing.header[shared.LINK] = s.plain()
        if s.url == url and s.state == "refused" and not s.stopped.is_set():
            s.again()


def _places_file() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "team", "places.json")


def _places() -> dict:
    try:
        with open(_places_file(), "r", encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _place(cid: str, path: str) -> None:
    from app.doc import container

    with _lock:
        rows = _places()
        if path:
            rows.pop(cid, None)
            rows[cid] = os.path.realpath(path)
        elif rows.pop(cid, None) is None:
            return
        while len(rows) > 2000:
            rows.pop(next(iter(rows)))
        os.makedirs(os.path.dirname(_places_file()), exist_ok=True)
        container.atomic_write(_places_file(), json.dumps(rows).encode("utf-8"), 0o600)


def of(doc):
    return sessions.get(doc.id)


def need(doc) -> "Session":
    s = of(doc)
    if s is None:
        raise TeamError("This drawing is not shared.", 400)
    return s


class Session:
    def __init__(self, doc, link: dict):
        self.doc = doc
        self.url, self.remote, self.name = link["url"], link["doc"], link.get("name", "")
        self.user, self.uid, self.cid = link.get("user", ""), link.get("uid", ""), link["cid"]
        self.cert = link.get("cert")
        self.role = link.get("role", "editor")
        co = coedit.Coedit(doc, self.cid, int(link.get("slot", 0)), int(link.get("origin", shared.SPAN)), self.uid, self.role != "editor")
        co.rev, co.seq = int(link.get("rev", 0)), int(link.get("seq", 0))
        co.pending = [coedit.Change.of(r) for r in link.get("queue") or []]
        for c in co.pending:
            co.clock += 1
            c.clock = co.clock
            co.seq = max(co.seq, c.seq)
        self.co = co
        self.state = "connecting"
        self.why = ""
        self.live = False
        self.stopped = threading.Event()
        self.ws = None
        self.peers: dict = {}
        self.seen: dict = {}
        self.notes: collections.deque = collections.deque(maxlen=MAX_NOTES)
        self.mine: dict = {}
        self.shown = None
        self.shown_at = 0.0
        self.beat = 0
        self.agent = None
        self.holding: list = []
        self.sure: set = set()
        self.asks: dict = {}
        self.fails = 0
        self.checked_rev = -1 if link.get("fresh") else None
        self.checked_at = 0.0
        self.sent_at: dict = {}
        self.lag = 0.0
        self.sent_bytes = 0
        self.sizes: collections.deque = collections.deque(maxlen=500)
        self.threads: list = []
        self.replaced: list = []
        self.reopened = not link.get("fresh") and bool(link.get("origin") and "queue" in link)
        self.heard: dict = {}
        self.met: set = set()
        self.host_app = __version__
        self.acked = 0

    def attach(self) -> None:
        d = self.doc.drawing
        d.header[shared.LINK] = self.plain()
        d.link = self
        self.doc.live = self.co
        self.doc.undo = UndoManager()
        shared.seat(d, self.co.slot, self.co.origin)
        if self.reopened:
            d.next_handle += REOPENED

    def plain(self) -> dict:
        return {"url": self.url, "doc": self.remote, "name": self.name, "user": self.user, "uid": self.uid, "cid": self.cid, "role": self.role, **({"cert": self.cert} if self.cert else {})}

    def pack(self) -> dict:
        co = self.co
        return {**self.plain(), "slot": co.slot, "origin": co.origin, "rev": co.rev, "seq": co.seq, "queue": [c.row() for c in co.pending]}

    def start(self) -> None:
        self.threads = [threading.Thread(target=self._reader, name="team-live-in", daemon=True), threading.Thread(target=self._writer, name="team-live-out", daemon=True), threading.Thread(target=self._beat, name="team-live-beat", daemon=True)]
        for t in self.threads:
            t.start()

    def again(self) -> None:
        if self.threads[0].is_alive():
            return
        self.replaced = []
        self._set("connecting")
        self.threads[0] = threading.Thread(target=self._reader, name="team-live-in", daemon=True)
        self.threads[0].start()

    def stop(self) -> None:
        self.stopped.set()
        self.co.wake.set()
        ws = self.ws
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        for t in self.threads:
            if t is not threading.current_thread():
                t.join(timeout=3)

    def tell(self, kind: str, **more) -> None:
        events.publish({"type": "live", "id": self.doc.id, "kind": kind, **more})

    def note(self, text: str, tone: str = "info") -> None:
        row = {"text": text, "tone": tone, "at": time.time()}
        self.notes.append(row)
        self.tell("note", **row)

    def _set(self, state: str, why: str = "") -> None:
        if (state, why) != (self.state, self.why):
            self.state, self.why = state, why
            self.tell("state", state=state, why=why, role=self.role, queued=len(self.co.pending))

    def _connect(self):
        from websockets.sync.client import connect

        ssl = wire.verify(self.url) if self.url.startswith("https://") else None
        address = "ws" + self.url[4:] + "/live/docs/" + self.remote + "/socket"
        kw = {**SILENT, **({"ssl": ssl} if ssl is not None else {})}
        return connect(address, additional_headers=wire.headers(self.url), open_timeout=8, close_timeout=2, max_size=8 * 1024 * 1024, proxy=None, **kw)

    def _reader(self) -> None:
        from websockets.exceptions import ConnectionClosed, InvalidHandshake

        wait = BACKOFF[0]
        while not self.stopped.is_set():
            try:
                ws = self._connect()
                self.ws = ws
                ws.send(json.dumps({"t": "hello", "proto": PROTO, "app": __version__, "cid": self.cid, "since": self.co.rev}))
                self._listen(ws)
            except ConnectionClosed as err:
                code = err.rcvd.code if err.rcvd is not None else 0
                if code in (4401, 4403, 4404, 4408, 4409, 4426):
                    self._offline()
                    said = err.rcvd.reason or "The host closed the connection."
                    if code == 4408:
                        now = time.monotonic()
                        self.replaced = [x for x in self.replaced if now - x < 60.0] + [now]
                        said = "This shared drawing is open in another window under the same place, so this one stopped sharing. Stop sharing here and open it again from the Team panel to edit in both." if len(self.replaced) > 5 else ""
                    if said:
                        self._set("refused", said)
                        return
                wait = BACKOFF[0] if self.state == "live" else wait
            except TeamError as err:
                self._offline()
                if err.status in (401, 403):
                    self._set("refused", str(err))
                    return
            except InvalidHandshake:
                said = self._turned_away()
                if said:
                    self._offline()
                    self._set("refused", said + " Your changes stay in this copy. Join the team server again to go on.")
                    return
            except SOCKET_ERRORS:
                pass
            except Exception as err:
                self.fails += 1
                self.note("The shared drawing had to be read again from the host (%s)." % (err or err.__class__.__name__), "warn")
                self.co.rev = -1
            if self.live:
                wait = BACKOFF[0]
            self._offline()
            if self.stopped.is_set():
                return
            self._set("offline", "The host cannot be reached. Your changes are kept and sent when it is back.")
            self.stopped.wait(wait)
            wait = min(BACKOFF[1], wait * 1.7)

    def _offline(self) -> None:
        self.live = False
        self.co.online = False
        ws, self.ws = self.ws, None
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        if self.peers:
            self.peers, self.seen = {}, {}
            self.tell("peers", peers=[])
        with self.doc.lock:
            self.co.holds = {}
            for c in self.co.pending:
                c.sent = False
                c.offline = True
        self.holding = []

    def _listen(self, ws) -> None:
        ws_recv = ws.recv
        while True:
            batch = [ws_recv()]
            while len(batch) < 400:
                try:
                    batch.append(ws_recv(timeout=0))
                except TimeoutError:
                    break
            rows, refused = [], []
            for text in batch:
                m = json.loads(text)
                kind = m["t"]
                if kind == "b":
                    rows.append(m["b"])
                elif kind == "ok":
                    rows.append({"own": True, "rev": m["rev"], "seq": m["seq"]})
                    at = self.sent_at.pop(m["seq"], None)
                    if at is not None:
                        self.lag = time.monotonic() - at
                elif kind == "more":
                    self._apply(rows, refused)
                    rows, refused = [], []
                    self._fetch_log()
                elif kind == "no":
                    refused.append(m)
                else:
                    if rows or refused:
                        self._apply(rows, refused)
                        rows, refused = [], []
                    self._control(kind, m)
            if rows or refused:
                self._apply(rows, refused)

    def _fetch_log(self) -> None:
        raw = wire.request(self.url, "GET", "/live/docs/%s/log?since=%d" % (self.remote, self.co.rev), binary=True, timeout=300.0)
        self._apply(json.loads(unpack(raw, 1 << 30)), [])

    def _apply(self, rows: list, refused: list) -> None:
        co = self.co
        items, at = [], co.rev
        for r in rows:
            if r["rev"] <= at:
                continue
            if r["rev"] != at + 1:
                self._receive(items, refused)
                self._fetch_log()
                return
            at = r["rev"]
            if r.get("own") or r.get("cid") == self.cid and self._still_waits(r):
                items.append({"own": True, "rev": r["rev"], "seq": r["seq"]})
            else:
                items.append({"rev": r["rev"], "who": r["who"] + ("'s agent" if r.get("agent") else ""), "ops": r["ops"]})
                if r.get("blobs"):
                    self._fetch_blobs(r["blobs"])
        self._receive(items, refused)

    def _still_waits(self, row: dict) -> bool:
        """Whether this copy still holds the change the host has from it. A file saved before the change was made, and opened after a crash, does not: it takes the change like anyone else's."""
        if not self.reopened:
            return True
        c = next((c for c in list(self.co.pending) if c.seq == row["seq"]), None)
        return c is not None and json.loads(shared.outward(c.text)) == row["ops"]

    def _renumber(self, acked: int) -> None:
        """Changes made in a reopened file count on from the last one the host has, also where that one is missing in the file."""
        co = self.co
        with self.doc.lock:
            top = max([co.seq, acked, *(c.seq for c in co.pending)])
            if any(c.seq <= acked for c in co.pending):
                for c in co.pending:
                    top += 1
                    c.seq = top
            co.seq = top
        self.reopened = False

    def _receive(self, items: list, refused: list) -> None:
        if not items and not refused:
            return
        out = self.co.receive(items, tuple(m["seq"] for m in refused))
        gone = out["refused"]
        if gone:
            why = {m["seq"]: m for m in refused}
            kept = ""
            if any(c.offline or why.get(c.seq, {}).get("why") in ("taken", "form") for c in gone):
                kept = self.rescue(gone)
            for c in gone[:5]:
                m = why.get(c.seq) or {}
                self.note("%s was taken back: %s%s" % (c.label or "A change", m.get("message") or "the host did not accept it.", kept), "warn")
        if out["replaced"]:
            who = sorted({w for _a, w in out["replaced"]})
            self.note("While you were away %s changed %d of the same things; your values were kept because they arrived last. Undo takes yours back." % (" and ".join(who), len(out["replaced"])), "warn")
        if gone or out["replaced"]:
            self.tell("state", state=self.state, why=self.why, role=self.role, queued=len(self.co.pending))

    def rescue(self, gone: list) -> str:
        try:
            with self.doc.lock:
                path = save_copy(self.doc, "%s (not accepted)" % self.doc.name, gone)
            return " A copy with it is under File, Recover: %s." % os.path.basename(path).split("_")[0]
        except Exception:
            return ""

    def _control(self, kind: str, m: dict) -> None:
        co = self.co
        if kind == "welcome":
            if m.get("proto") != PROTO:
                raise TeamError("The host runs another version of FormCAD.", 403)
            self.acked = int(m.get("acked") or 0)
            theirs = str(m.get("app") or "")[:20]
            if theirs != self.host_app and theirs != __version__:
                self.note(VERSIONS % ("The host", "FormCAD " + theirs if theirs else "an older FormCAD", __version__), "warn")
            self.host_app = theirs
            self.role = m["role"]
            co.viewer = m["role"] != "editor"
            self.name = m["name"]
            if m["slot"] != co.slot or m["origin"] != co.origin:
                with self.doc.lock:
                    co.slot, co.origin = m["slot"], m["origin"]
                    shared.seat(self.doc.drawing, co.slot, co.origin)
            co.holds = m["holds"]
            self.me = m["me"]
            self._peers(m["peers"])
            if m["resync"]:
                self.resync()
        elif kind == "live":
            self.live = True
            co.online = True
            self.sent_at.clear()
            self._renumber(self.acked)
            self._set("live")
            self.shown = None
            co.wake.set()
        elif kind == "peers":
            self._peers([p for p in m["peers"] if p["cid"] != self.cid])
        elif kind == "p":
            a = m["p"].get("agent")
            if a:
                was = self.heard.get(m["cid"])
                if was is None or was[0] != a["t"]:
                    was = self.heard[m["cid"]] = (a["t"], round(time.time(), 1))
                a["t"] = was[1]
            self.seen[m["cid"]] = m["p"]
            self.tell("p", cid=m["cid"], p=m["p"])
        elif kind == "holds":
            with self.doc.lock:
                for i in m["free"]:
                    co.holds.pop(i, None)
                co.holds.update(m["set"])
            self.tell("holds", holds=self.held())
        elif kind == "held":
            ask = self.asks.get(m.get("ask"))
            if ask is not None:
                ask["got"] = m
                ask["done"].set()
            elif m["taken"]:
                self.holding = [i for i in self.holding if i not in m["taken"]]
                self.note("%s is editing that; it is held until they finish." % next(iter(m["taken"].values())), "warn")
        elif kind == "checked":
            if not m["same"] and m["rev"] == co.rev and not co.pending:
                self.fails += 1
                self.note("This copy differed from the host's and was read again.%s" % self.rescue([]), "warn")
                self.resync()
            elif m["same"]:
                self.checked_rev = m["rev"]
        elif kind == "versions":
            self.tell("versions")

    def _peers(self, rows: list) -> None:
        for p in rows if self.host_app == __version__ else ():
            if p["cid"] not in self.met:
                self.met.add(p["cid"])
                if p.get("app") != __version__:
                    self.note(VERSIONS % (p["name"], "FormCAD " + p["app"] if p.get("app") else "an older FormCAD", __version__), "warn")
        self.peers = {p["cid"]: p for p in rows}
        self.seen = {k: v for k, v in self.seen.items() if k in self.peers}
        self.shown = None
        self.tell("peers", peers=self.people())
        self.co.wake.set()

    def people(self) -> list:
        return [{**p, "p": self.seen.get(cid)} for cid, p in self.peers.items()]

    def held(self) -> dict:
        return {k: {"name": v["name"], "mine": v["cid"] == self.cid or v["uid"] == self.uid, "keep": bool(v.get("keep"))} for k, v in list(self.co.holds.items())}

    def resync(self) -> None:
        r = wire.request(self.url, "GET", "/live/docs/%s/snapshot?cid=%s" % (self.remote, self.cid), whole=True, timeout=300.0)
        d = shared.build(json.loads(unpack(r.content, MAX_SNAPSHOT)))
        rev, acked = int(r.headers["X-Rev"]), int(r.headers["X-Acked"])
        d.blobs.update(self.doc.drawing.blobs)
        self._fetch_blobs(blob_names(d), d)
        if self.reopened:
            unsure = [c for c in self.co.pending if c.seq <= acked]
            if unsure:
                self.note("The host may have %d of your older changes already, so they are not sent again.%s" % (len(unsure), self.rescue([])), "warn")
        with self.doc.lock:
            self.co.pending = [c for c in self.co.pending if c.seq > acked]
            self.co.seq = max(self.co.seq, acked)
            for c in self.co.pending:
                c.sent = False
            self.co.reset(d, rev)
            d.header[shared.LINK] = self.plain()
            d.link = self
            self.doc.undo = UndoManager()
        self.checked_rev = None

    def _fetch_blobs(self, names, d=None) -> None:
        d = d or self.doc.drawing
        for name in names:
            if name in d.blobs or not isinstance(name, str):
                continue
            try:
                data = wire.request(self.url, "GET", "/live/blobs/" + name, binary=True, timeout=120.0)
            except TeamError as err:
                if err.status == 503:
                    raise
                self.note("A stored shape could not be read from the host: %s" % err, "warn")
                continue
            from app.solid import blobs

            if blobs.digest(data) != re.sub(r"^\w+/|\.\w+$", "", name):
                self.note("A stored shape arrived damaged and was not used.", "warn")
                continue
            d.blobs.setdefault(name, data)
            self.sure.add(name)

    def _put_blobs(self, names) -> None:
        names = [n for n in names if n not in self.sure]
        if not names:
            return
        for name in wire.request(self.url, "POST", "/live/blobs/have", names)["missing"]:
            data = self.doc.drawing.blobs.get(name)
            if data is not None:
                wire.request(self.url, "PUT", "/live/blobs/" + name, raw=data, timeout=120.0)
                self.sent_bytes += len(data)
        self.sure.update(names)

    def _writer(self) -> None:
        co = self.co
        while not self.stopped.is_set():
            co.wake.wait(0.05 if self.peers and self.live else 0.4)
            co.wake.clear()
            ws = self.ws
            if not self.live or ws is None:
                continue
            try:
                self._send_changes(ws)
                if self.peers:
                    self._send_presence(ws)
                    self._send_holds(ws)
                if not co.pending:
                    if co.mixed:
                        co.settle()
                    self._send_check(ws, time.monotonic())
            except TeamError as err:
                if err.status not in (409, 503):
                    self.note(str(err), "warn")
                self._drop(ws)
            except Exception:
                self._drop(ws)

    def _beat(self) -> None:
        """Goes on while a large change is on its way, so the host does not take this computer for gone."""
        while not self.stopped.wait(PING_EVERY):
            ws = self.ws
            if self.live and ws is not None:
                try:
                    ws.send('{"t":"ping"}')
                except Exception:
                    self._drop(ws)

    def _turned_away(self) -> str:
        """Why the host does not open the connection; nothing where it only cannot be reached."""
        try:
            rows = wire.request(self.url, "GET", "/live/docs")["docs"]
        except TeamError as err:
            return str(err) if err.status in (401, 403) else ""
        return "" if any(r["id"] == self.remote for r in rows) else "The host does not share this drawing any more."

    def _drop(self, ws) -> None:
        self.live = False
        try:
            ws.close()
        except Exception:
            pass

    def _send_changes(self, ws) -> None:
        with self.doc.lock:
            todo = [c for c in self.co.pending if not c.sent]
        for c in todo:
            if c.blobs:
                self._put_blobs(c.blobs)
            text = '{"t":"b","seq":%d,"label":%s,"agent":%s,"blobs":%s,"ops":%s}' % (c.seq, json.dumps(c.label), "true" if c.agent else "false", json.dumps(c.blobs), shared.outward(c.text))
            c.sent = True
            if len(self.sent_at) < 5000:
                self.sent_at[c.seq] = time.monotonic()
            self.sent_bytes += len(text)
            self.sizes.append(len(text))
            if len(text) > BIG:
                import zlib

                z = zlib.compressobj(4, zlib.DEFLATED, 31)
                wire.request(self.url, "POST", "/live/docs/%s/batch?cid=%s" % (self.remote, self.cid), raw=z.compress(text.encode("utf-8")) + z.flush(), gzipped=True, timeout=300.0)
            else:
                ws.send(text)
            if c.agent:
                self.agent = {"label": c.label, "t": round(time.time(), 1), **self._where(c)}

    def _where(self, c) -> dict:
        d = self.doc.drawing
        for op in c.fwd()[:50]:
            e = d.ents.get(op[1]) if op[0] in ("a", "m", "r") else None
            box = e.bounds() if e is not None else None
            if box:
                return {"at": [(box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0]}
        return {}

    def look(self, body: dict) -> None:
        self.mine = body
        self.co.wake.set()

    def _send_presence(self, ws) -> None:
        now = time.monotonic()
        if now - self.shown_at < PRESENCE_EVERY:
            return
        doc = self.doc
        p = {k: v for k, v in self.mine.items() if k in ("space", "at", "cam", "view", "edit", "mode") and v is not None}
        p["sel"] = [h for h in list(doc.selection)[:MAX_SHOWN] if type(h) is int]
        run = doc.runner.run if doc.runner is not None else None
        if run is not None:
            p["doing"] = run.spec.label
        if self.agent and time.time() - self.agent["t"] < 60.0:
            p["agent"] = self.agent
        if p != self.shown:
            self.shown, self.shown_at = p, now
            ws.send(json.dumps({"t": "p", "p": p}, separators=(",", ":")))

    def _editing(self) -> list:
        ids = {i for i in self.mine.get("edit") or [] if isinstance(i, str)}
        doc = self.doc
        run = doc.runner.run if doc.runner is not None else None
        tx = doc._tx
        if run is not None and tx is not None:
            try:
                ids |= {"e/%d" % k[1] for k in list(tx.before) if k[0] == "e" and dict.get(tx.before, k) is not None}
            except RuntimeError:
                pass
            sel = getattr(run, "sel", None)
            for h in list(getattr(sel, "selected", None) or [])[:500]:
                ids.add("e/%d" % h)
        return sorted(ids)[:1000]

    def _send_holds(self, ws) -> None:
        if self.co.viewer:
            return
        ids = self._editing()
        if ids == self.holding:
            return
        self.holding = ids
        ws.send(json.dumps({"t": "hold", "on": 1, "only": 1, "ids": ids} if ids else {"t": "hold", "on": 0, "ids": []}))

    def reserve(self, ids: list, on: bool) -> dict:
        if not self.live:
            raise TeamError("The host cannot be reached, so nothing can be held right now.", 503)
        if self.co.viewer:
            raise TeamError(coedit.VIEWER, 403)
        if not on:
            self.ws.send(json.dumps({"t": "hold", "on": 0, "keep": 1, "ids": ids}))
            return {"released": ids}
        ask = secrets.token_hex(4)
        row = self.asks[ask] = {"done": threading.Event(), "got": None}
        try:
            self.ws.send(json.dumps({"t": "hold", "on": 1, "keep": 1, "ids": ids, "ask": ask}))
            row["done"].wait(6.0)
        finally:
            self.asks.pop(ask, None)
        got = row["got"]
        if got is None:
            raise TeamError("The host did not answer.", 503)
        if got["taken"]:
            who = sorted(set(got["taken"].values()))
            raise TeamError("%s already held by %s." % (", ".join(i.rsplit("/", 1)[-1] for i in got["taken"]), ", ".join(who)), 409)
        return {"reserved": ids}

    def _send_check(self, ws, now: float) -> None:
        co = self.co
        first = self.checked_rev is None
        if self.checked_rev == co.rev or now - self.checked_at < (0.5 if first else CHECK_EVERY + len(self.doc.drawing.ents) / 300.0) or not first and len(self.doc.drawing.ents) > CHECK_MAX:
            return
        self.checked_at = now
        with self.doc.lock:
            if co.pending or self.doc.in_tx():
                return
            rev, total = co.rev, shared.digest(self.doc.drawing)
        self.checked_rev = rev
        ws.send(json.dumps({"t": "check", "rev": rev, "sum": total}))

    def status(self) -> dict:
        sizes = sorted(self.sizes)
        return {"linked": True, "url": self.url, "name": self.name, "user": self.user, "role": self.role, "state": self.state, "why": self.why, "rev": self.co.rev, "queued": len(self.co.pending), "people": self.people(),
                "holds": self.held(), "notes": list(self.notes)[-10:], "lag": round(self.lag * 1000.0, 1), "resyncs": self.fails, "secure": self.url.startswith("https://"), "color": getattr(self, "me", {}).get("color", 0),
                "sent": {"bytes": self.sent_bytes, "changes": len(sizes), "median": sizes[len(sizes) // 2] if sizes else 0, "largest": sizes[-1] if sizes else 0}}


def blob_names(d) -> list:
    from app.solid import blobs

    return [n for n in names_in(shared.dumps(shared.snapshot(d)), blobs)]


def names_in(text: str, blobs) -> list:
    from app.render import looks

    out = [blobs.PICTURE_DIR + n for n in looks.mentions(text)]
    kinds = {"solidbody": blobs.PART_DIR + "%s.brep", "meshbody": blobs.MESH_DIR + "%s.fmesh"}
    data = json.loads(text)
    for e in data["entities"]:
        if e.get("blob") and e["kind"] in kinds:
            out.append(kinds[e["kind"]] % e["blob"])
        cage = (e.get("source") or {}).get("cage") if isinstance(e.get("source"), dict) else None
        if isinstance(cage, dict) and cage.get("blob"):
            out.append(kinds["solidbody"] % cage["blob"])
    for r in data["tables"].get("components", []):
        out += [kinds["solidbody"] % b["blob"] for b in ((r.get("cache") or {}).get("bodies") or []) if b.get("blob")]
    for r in data["tables"].get("sim", []):
        for m in coedit.BLOB.finditer(json.dumps(r, separators=(",", ":"))):
            out.append(blobs.SIM_DIR + m.group(1) + ".npz")
    from app.building import forms
    from app.review import kept

    out += [kinds["meshbody"] % b for b in sorted(forms.blobs_of((data.get("header") or {}).get("BUILDING")))]
    out += sorted(kept.in_use(data.get("header") or {}))
    return list(dict.fromkeys(out))


def save_copy(doc, title: str, changes: list) -> str:
    from app.doc import container
    from app.doc.autosave import sanitize_title

    data = json.loads(shared.dumps(shared.snapshot(doc.drawing)))
    d = shared.build(data)
    for c in changes:
        O.apply(d, c.fwd())
    d.blobs.update(doc.drawing.blobs)
    folder = service.saver.folder()
    path = os.path.join(folder, "%s_0-%x_%d.sv$" % (sanitize_title(title), int(time.time() * 1000), len(changes)))
    container.atomic_write(path, container.encode(d, title, doc.created, doc.kind), 0o600)
    return path


def _begin(doc, link: dict) -> Session:
    s = Session(doc, link)
    with _lock:
        sessions[doc.id] = s
    s.attach()
    s.start()
    s.tell("state", state=s.state, why="", role=s.role, queued=len(s.co.pending))
    return s


def _idle(doc) -> None:
    if doc.get_runner().run is not None or doc.in_tx():
        raise TeamError("A command is running; finish it first.", 409)


def share(doc, url: str, name: str, kind: str = "") -> dict:
    url = wire.clean(url)
    if of(doc) is not None or link_of(doc.drawing) is not None:
        raise TeamError("This drawing is already shared.", 409)
    who = wire.person(url)
    with doc.lock:
        _idle(doc)
        d = doc.drawing
        d.header.pop(shared.LINK, None)
        shared.by_record(d)
        wire_blobs = [n for n in blob_names(d) if n in d.blobs]
        for i in range(0, len(wire_blobs), 2000):
            for n in wire.request(url, "POST", "/live/blobs/have", wire_blobs[i:i + 2000])["missing"]:
                wire.request(url, "PUT", "/live/blobs/" + n, raw=d.blobs[n], timeout=120.0)
        from urllib.parse import urlencode

        got = wire.request(url, "POST", "/live/docs?" + urlencode({"name": name or doc.name, "kind": kind or doc.kind}), raw=pack(shared.snapshot(d, False)), gzipped=True, timeout=300.0)
        s = _begin(doc, {"url": url, "doc": got["id"], "name": got["name"], "user": who.get("name", ""), "uid": who.get("uid", ""), "cid": secrets.token_hex(12), "rev": 0, "slot": 0, "origin": got["origin"], "cert": wire.pinned(url) or None})
        s.checked_rev = None
    doc.announce("team")
    return s.status()


def open_shared(url: str, remote: str) -> dict:
    from app.doc.document import Document

    url = wire.clean(url)
    if not re.match(r"^[0-9a-f]{12}$", remote):
        raise TeamError("Choose one of the project's shared drawings.", 400)
    for s in list(sessions.values()):
        if s.url == url and s.remote == remote:
            return s.doc.summary()
    who, cid = wire.person(url), secrets.token_hex(12)
    seat = wire.request(url, "POST", "/live/docs/%s/seat?cid=%s" % (remote, cid))
    r = wire.request(url, "GET", "/live/docs/%s/snapshot" % remote, whole=True, timeout=300.0)
    d = shared.build(json.loads(unpack(r.content, MAX_SNAPSHOT)))
    shared.forget_paths(d)
    rows = wire.request(url, "GET", "/live/docs")
    info = next((x for x in rows["docs"] if x["id"] == remote), {"name": "Shared", "kind": "drawing"})
    doc = Document(d, info["name"], "", info["kind"], d.metric)
    link = {"url": url, "doc": remote, "name": info["name"], "user": who.get("name", ""), "uid": who.get("uid", ""), "cid": cid, "rev": int(r.headers["X-Rev"]), "slot": seat["slot"], "origin": seat["origin"], "role": rows["role"],
            "cert": wire.pinned(url) or None, "fresh": True}
    s = Session(doc, link)
    s._fetch_blobs(blob_names(d))
    with _lock:
        sessions[doc.id] = s
    s.attach()
    service._register(doc)
    s.start()
    return doc.summary()


def resume(doc) -> None:
    link = link_of(doc.drawing)
    if link is None or of(doc) is not None:
        return
    with doc.lock:
        copy = doc.path and _places().get(link["cid"]) != os.path.realpath(doc.path)
        if copy or any(s.cid == link["cid"] for s in list(sessions.values())):
            doc.drawing.header.pop(shared.LINK, None)
            return
        _begin(doc, dict(link))


def leave(doc) -> dict:
    s = of(doc)
    d = doc.drawing
    if s is not None:
        queued = len(s.co.pending)
        s.stop()
        try:
            wire.request(s.url, "DELETE", "/live/docs/%s/seat?cid=%s" % (s.remote, s.cid))
        except TeamError:
            pass
        with _lock:
            sessions.pop(doc.id, None)
        _place(s.cid, "")
    else:
        queued = 0
    with doc.lock:
        doc.live = None
        d.link = None
        d.header.pop(shared.LINK, None)
        d.id_base = None
        d.name_tag = ""
        d.next_handle = max(d.ents, default=0x100) + 1
        d.tables["groups"].base = d.tables["blocks"].base = 0
        doc.undo = UndoManager()
        doc.state_id = next(doc._states)
    events.publish({"type": "live", "id": doc.id, "kind": "state", "state": "off", "why": "", "role": "", "queued": 0})
    return {"linked": False, "kept_back": queued}


def status(doc) -> dict:
    s = of(doc)
    if s is not None:
        return s.status()
    return {"linked": False}


def _on_event(message: dict) -> None:
    if message.get("type") != "docs":
        return
    if message.get("reason") == "open":
        doc = service.docs.get(message.get("id"))
        if doc is not None:
            resume(doc)
    elif message.get("reason") == "save":
        doc = service.docs.get(message.get("id"))
        s = of(doc) if doc is not None else None
        if s is not None and doc.path.lower().endswith(".fcad"):
            _place(s.cid, doc.path)
    elif message.get("reason") == "close":
        with _lock:
            s = sessions.pop(message.get("id"), None)
        if s is not None:
            threading.Thread(target=_put_away, args=(s,), name="team-close", daemon=True).start()


def _put_away(s: Session) -> None:
    end = time.monotonic() + 3.0
    while s.live and s.co.pending and time.monotonic() < end:
        time.sleep(0.02)
    s.stop()
    if s.co.pending:
        from app.doc import container
        from app.doc.autosave import sanitize_title

        path = os.path.join(service.saver.folder(), "%s_0-%x_%d.sv$" % (sanitize_title(s.doc.name + " (not sent yet)"), int(time.time() * 1000), len(s.co.pending)))
        try:
            container.atomic_write(path, container.encode(s.doc.drawing, s.doc.name, s.doc.created, s.doc.kind), 0o600)
        except (OSError, container.ContainerError):
            pass


def watch() -> None:
    events.subscribe(_on_event)


__all__ = ["DocumentFault", "MAX_MESSAGE", "Session", "TeamError", "leave", "link_of", "need", "of", "open_shared", "resume", "sessions", "share", "status", "watch"]
