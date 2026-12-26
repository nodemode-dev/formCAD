import asyncio
import collections
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import zlib
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from starlette.requests import ClientDisconnect

from app import __version__
from app.core.plaintext import clean_deep
from app.doc.model import Drawing
from app.doc.undo import Tx
from app.team import ops as O
from app.team import patch as P
from app.team import shared
from app.team.coedit import hold_of

PROTO = 1
MAX_MESSAGE = 2 * 1024 * 1024
BIG = 512 * 1024
MAX_BATCH = 256 * 1024 * 1024
MAX_SNAPSHOT = 512 * 1024 * 1024
MAX_SMALL = 64 * 1024
MAX_BLOB = 256 * 1024 * 1024
MAX_PICTURE = 16 * 1024 * 1024
MAX_STORE = 32 * 1024 * 1024 * 1024
MAX_DOCS = 200
MAX_PEERS = 64
MAX_MEMBERS = 500
MAX_HOLDS = 2000
MAX_QUEUE = 4000
MAX_WAITING = 64 * 1024 * 1024
VIEWER_PEERS = 48
VIEWER_MEMBERS = 400
MAX_VERSIONS = 1000
KEEP_TAIL = 4000
KEEP_BYTES = 32 * 1024 * 1024
CATCH_UP = 8 * 1024 * 1024
CHECKPOINT_EVERY = 2000
GRACE = 8.0
SILENCE = 16.0
RATE = 600
NAME = re.compile(r"^[^\x00-\x1f\x7f/\\<>:\"|?*]{1,80}$")
USER = re.compile(r"^[^\W_][\w .'-]{0,59}$")
CID = re.compile(r"^[0-9a-f]{16,40}\Z")
DOC_ID = re.compile(r"^[0-9a-f]{12}$")
BLOB = re.compile(r"^(?:parts/([0-9a-f]{24})\.brep|meshes/([0-9a-f]{24})\.fmesh|sim/([0-9a-f]{24})\.npz|pictures/([0-9a-f]{24})\.(?:png|jpg|webp|uv)|review/([0-9a-f]{24})\.[a-z0-9]{1,8}|files/([0-9a-f]{64})\.bin)\Z")
HOLD = re.compile(r"^[eth]/[^\x00-\x1f]{1,250}$")


class Refused(Exception):
    def __init__(self, why: str, message: str, by: str = ""):
        super().__init__(message)
        self.why, self.message, self.by = why, message, by


def write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".part")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def pack(value) -> bytes:
    text = json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    c = zlib.compressobj(4, zlib.DEFLATED, 31)
    return c.compress(text) + c.flush()


def unpack(data: bytes, limit: int):
    z = zlib.decompressobj(31)
    out = z.decompress(data, limit + 1)
    if len(out) > limit or z.unconsumed_tail:
        raise HTTPException(413, "The content is larger than the team server accepts.")
    return out


def _reject(name):
    raise ValueError(name)


def parse(raw):
    v = json.loads(raw, parse_constant=_reject)
    return clean_deep(v) if "\\ud" in (raw if isinstance(raw, str) else raw.decode("utf-8", "replace")).lower() else v


class Peer:
    def __init__(self, member: dict, role: str, cid: str, loop):
        self.uid, self.name, self.color = member["uid"], member["name"], member["color"]
        self.role, self.cid, self.loop = role, cid, loop
        self.queue: collections.deque = collections.deque()
        self.ready = asyncio.Event()
        self.presence = None
        self.dead = False
        self.replaced = False
        self.agent = 0.0
        self.heard = time.monotonic()
        self.beats = False
        self.app = ""

    def info(self) -> dict:
        return {"cid": self.cid, "uid": self.uid, "name": self.name, "color": self.color, "role": self.role, "agent": self.agent, "app": self.app}

    def send(self, text: str) -> None:
        if self.dead:
            return
        waiting = len(self.queue)
        if waiting > MAX_QUEUE or waiting > 64 and len(text) > 4096 and sum(map(len, self.queue.copy())) > MAX_WAITING:
            self.dead = True
        self.queue.append(text)
        self.loop.call_soon_threadsafe(self.ready.set)


class LiveDoc:
    def __init__(self, folder: Path, meta: dict):
        self.folder, self.meta = folder, meta
        self.id = meta["id"]
        self.lock = threading.RLock()
        self.drawing: Drawing | None = None
        self.rev = 0
        self.index: list = []
        self.tail: collections.deque = collections.deque()
        self.tail_bytes = 0
        self.log = None
        self.peers: dict = {}
        self.holds: dict = dict(meta.get("holds") or {})
        self.left: dict = {}
        self.snap = None
        self.sum = (-1, "")
        self.since_checkpoint = 0

    @classmethod
    def create(cls, folder: Path, name: str, kind: str, data: dict, who: str) -> "LiveDoc":
        if type(data) is not dict or O.too_deep(data):
            raise HTTPException(400, "The drawing could not be shared: it is not in the expected form.")
        d = shared.build(data)
        folder.mkdir(parents=True)
        meta = {"id": folder.name, "name": name, "kind": kind, "by": who, "created": time.time(), "origin": shared.origin_of(d), "seats": {}, "versions": [], "holds": {}}
        doc = cls(folder, meta)
        write_atomic(folder / "state-0.json.gz", pack(shared.snapshot(d)))
        doc.drawing = d
        (folder / "log.jsonl").touch()
        doc.save_meta()
        return doc

    def save_meta(self) -> None:
        write_atomic(self.folder / "meta.json", json.dumps(self.meta).encode("utf-8"))

    def checkpoints(self) -> list:
        out = []
        for p in self.folder.glob("state-*.json.gz"):
            n = p.name[6:-8]
            if n.isdigit():
                out.append(int(n))
        return sorted(out)

    def _state(self, rev: int) -> Drawing:
        raw = unpack((self.folder / ("state-%d.json.gz" % rev)).read_bytes(), MAX_SNAPSHOT)
        return shared.build(json.loads(raw))

    def open(self) -> None:
        with self.lock:
            if self.drawing is None:
                self._load()

    def _load(self) -> None:
        path = self.folder / "log.jsonl"
        good = 0
        with open(path, "rb") as fh:
            for line in fh:
                try:
                    row = json.loads(line) if line.endswith(b"\n") else {}
                except ValueError:
                    row = {}
                if row.get("rev") != len(self.index) + 1:
                    break
                self._note(row, good, len(line))
                good += len(line)
        if good != path.stat().st_size:
            with open(path, "r+b") as fh:
                fh.truncate(good)
        self.rev = self.index[-1][0] if self.index else 0
        for row in self.index:
            seat = self.meta["seats"].get(row[7])
            if seat is not None and row[8] > seat.get("seq", 0):
                seat["seq"] = row[8]
        marks = [c for c in self.checkpoints() if c <= self.rev]
        start = marks[-1] if marks else 0
        self.drawing = self._state(start)
        for row in self.read(start):
            O.apply(self.drawing, row["ops"])
        self.since_checkpoint = self.rev - start

    def _note(self, row: dict, offset: int, size: int) -> None:
        self.index.append((row["rev"], offset, size, row["who"], bool(row.get("agent")), row["at"], row["label"], row["cid"], row["seq"], len(row["ops"]), row.get("kind", "")))

    def read(self, since: int, until: int | None = None):
        if since >= self.rev:
            return
        with open(self.folder / "log.jsonl", "rb") as fh:
            at = self.index[since][1]
            fh.seek(at)
            for row in self.index[since:until]:
                yield json.loads(fh.read(row[2]))

    def seat(self, cid: str, uid: str, role: str = "editor") -> dict:
        seats = self.meta["seats"]
        got = seats.get(cid)
        if got is not None and got["uid"] == uid:
            return got
        if got is not None:
            raise Refused("cid", "This copy of the drawing belongs to another person; join again.")
        if role != "editor":
            return {"uid": uid, "slot": shared.MAX_SLOT, "seq": 0}
        used = {s["slot"] for s in seats.values()}
        slot = next((n for n in range(shared.MAX_SLOT) if n not in used), None)
        if slot is None:
            raise Refused("full", "The shared drawing has no free place for another computer.")
        got = seats[cid] = {"uid": uid, "slot": slot, "seq": 0}
        self.save_meta()
        return got

    def free_seat(self, cid: str) -> None:
        with self.lock:
            if self.meta["seats"].pop(cid, None) is not None:
                self.save_meta()

    def accept(self, peer: Peer, msg: dict) -> None:
        seq = msg.get("seq")
        try:
            if type(seq) is not int or not 0 < seq < 1 << 40:
                seq = 0
                raise Refused("form", "A change has no proper number.")
            row, touched = self._accept(peer, msg, seq)
        except Refused as err:
            peer.send(json.dumps({"t": "no", "seq": seq, "why": err.why, "message": err.message, "by": err.by}))
            return
        if row is None:
            return

    def _accept(self, peer: Peer, msg: dict, seq: int):
        if peer.role != "editor":
            raise Refused("role", "You joined as a viewer and cannot change anything.")
        ops = msg.get("ops")
        try:
            O.check(ops)
        except (O.OpsError, P.PatchError, RecursionError) as err:
            raise Refused("form", str(err))
        label = str(msg.get("label") or "")[:60]
        with self.lock:
            seat = self.meta["seats"].get(peer.cid)
            if seat is None or seat["uid"] != peer.uid:
                raise Refused("cid", "This copy of the drawing is not known here; join again.")
            if seq <= seat["seq"]:
                return None, None
            others = {k: v for k, v in self.holds.items() if v["cid"] != peer.cid and v["uid"] != peer.uid}
            d = self.drawing
            if others:
                for atom in O.atoms(ops):
                    got = hold_of(atom, others)
                    if got is not None and not O.derived(d, atom):
                        raise Refused("held", "%s is editing that right now." % got["name"], got["name"])
            named = msg.get("blobs") or []
            if type(named) is not list or any(type(n) is not str or not BLOB.match(n) for n in named):
                raise Refused("form", "A change names stored content in the wrong form.")
            rec = Tx("")
            d.recorder = rec
            try:
                touched = O.apply(d, ops, True)
                bad = O.sound(d, touched)
                if bad:
                    raise O.OpsError(bad)
            except Exception as err:
                d.recorder = None
                d.restore(rec.before)
                if isinstance(err, O.Taken):
                    raise Refused("taken", str(err))
                if isinstance(err, O.OpsError):
                    raise Refused("form", str(err))
                raise Refused("form", "The change does not fit the drawing (%s)." % err.__class__.__name__)
            d.recorder = None
            self.rev += 1
            row = {"rev": self.rev, "uid": peer.uid, "who": peer.name, "agent": bool(msg.get("agent")), "cid": peer.cid, "seq": seq, "at": round(time.time(), 3), "label": label, "ops": ops}
            if msg.get("blobs"):
                row["blobs"] = msg["blobs"]
            text = json.dumps(row, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            line = (text + "\n").encode("utf-8")
            if self.log is None:
                self.log = open(self.folder / "log.jsonl", "ab")
            offset = self.index[-1][1] + self.index[-1][2] if self.index else 0
            try:
                self.log.write(line)
                self.log.flush()
                os.fsync(self.log.fileno())
            except OSError:
                self.rev -= 1
                d.restore(rec.before)
                raise Refused("disk", "The host could not store the change; its disk may be full.")
            seat["seq"] = seq
            self._note(row, offset, len(line))
            self.tail.append((self.rev, text))
            self.tail_bytes += len(text)
            while len(self.tail) > KEEP_TAIL or self.tail_bytes > KEEP_BYTES:
                self.tail_bytes -= len(self.tail.popleft()[1])
            if row["agent"]:
                peer.agent = row["at"]
            self.snap = None
            big = len(text) > BIG
            other = '{"t":"more","rev":%d}' % self.rev if big else '{"t":"b","b":' + text + "}"
            for p in list(self.peers.values()):
                p.send(json.dumps({"t": "ok", "seq": seq, "rev": self.rev, "at": row["at"]}) if p is peer else other)
            if peer.cid not in self.peers:
                peer.send(json.dumps({"t": "ok", "seq": seq, "rev": self.rev, "at": row["at"]}))
            self.since_checkpoint += 1
            if self.since_checkpoint >= CHECKPOINT_EVERY:
                self.checkpoint()
            return row, touched

    def checkpoint(self) -> int:
        with self.lock:
            path = self.folder / ("state-%d.json.gz" % self.rev)
            if not path.exists():
                write_atomic(path, self.packed()[1])
            self.since_checkpoint = 0
            return self.rev

    def packed(self) -> tuple:
        with self.lock:
            if self.snap is None:
                self.snap = (self.rev, pack(shared.snapshot(self.drawing)))
            return self.snap

    def at(self, rev: int) -> bytes:
        with self.lock:
            if not 0 <= rev <= self.rev:
                raise HTTPException(404, "There is no such revision.")
            if rev == self.rev:
                return self.packed()[1]
            path = self.folder / ("state-%d.json.gz" % rev)
            if path.exists():
                return path.read_bytes()
            start = [c for c in self.checkpoints() if c <= rev][-1]
        d = self._state(start)
        for row in self.read(start, rev):
            O.apply(d, row["ops"])
        return pack(shared.snapshot(d))

    def since(self, rev: int):
        with self.lock:
            if rev > self.rev or rev < 0:
                return None
            if rev == self.rev:
                return []
            size = self.index[-1][1] + self.index[-1][2] - self.index[rev][1]
            if size > CATCH_UP:
                return None
            if self.tail and self.tail[0][0] <= rev + 1:
                return [t for r, t in self.tail if r > rev]
            return [json.dumps(row, separators=(",", ":"), ensure_ascii=False) for row in self.read(rev)]

    def broadcast(self, msg: dict, but: str = "") -> None:
        text = json.dumps(msg, ensure_ascii=False)
        for cid, p in list(self.peers.items()):
            if cid != but:
                p.send(text)

    def roster(self) -> list:
        return [p.info() for p in self.peers.values()]

    def arrive(self, peer: Peer, hello: dict) -> None:
        self.sweep()
        with self.lock:
            if len(self.peers) >= MAX_PEERS:
                raise Refused("full", "Too many people have this drawing open.")
            if peer.role != "editor" and sum(1 for p in self.peers.values() if p.role != "editor") >= VIEWER_PEERS:
                raise Refused("full", "Too many viewers have this drawing open.")
            seat = self.seat(peer.cid, peer.uid, peer.role)
            old = self.peers.pop(peer.cid, None)
            if old is not None:
                old.dead = old.replaced = True
                old.loop.call_soon_threadsafe(old.ready.set)
            self.left.pop(peer.cid, None)
            self.peers[peer.cid] = peer
            rows = self.since(hello["since"]) if type(hello.get("since")) is int else None
            peer.send(json.dumps({"t": "welcome", "proto": PROTO, "app": __version__, "rev": self.rev, "slot": seat["slot"], "origin": self.meta["origin"], "acked": seat["seq"], "role": peer.role, "resync": rows is None,
                                  "name": self.meta["name"], "me": peer.info(), "peers": [p for p in self.roster() if p["cid"] != peer.cid], "holds": self.holds}, ensure_ascii=False))
            for text in rows or []:
                peer.send('{"t":"b","b":' + text + "}" if len(text) <= BIG else '{"t":"more","rev":%d}' % self.rev)
            peer.send('{"t":"live"}')
            for p in self.peers.values():
                if p is not peer and p.presence is not None:
                    peer.send(json.dumps({"t": "p", "cid": p.cid, "p": p.presence}, ensure_ascii=False))
            self.broadcast({"t": "peers", "peers": self.roster()})

    def depart(self, peer: Peer) -> None:
        with self.lock:
            if self.peers.get(peer.cid) is peer:
                del self.peers[peer.cid]
                self.left[peer.cid] = time.time()
                self.broadcast({"t": "peers", "peers": self.roster()})

    def sweep(self) -> None:
        """Lets go of people whose computer went silent, and of what those held who left a while ago."""
        with self.lock:
            for p in [p for p in self.peers.values() if p.beats and time.monotonic() - p.heard > SILENCE]:
                p.dead = True
                p.loop.call_soon_threadsafe(p.ready.set)
                self.depart(p)
            now = time.time()
            for cid, at in list(self.left.items()):
                if now - at > GRACE:
                    del self.left[cid]
                    self.drop_holds([k for k, v in self.holds.items() if v["cid"] == cid and not v.get("keep")])

    def drop_holds(self, ids: list) -> None:
        if not ids:
            return
        kept = False
        for i in ids:
            kept = bool(self.holds.pop(i, {}).get("keep")) or kept
        self.broadcast({"t": "holds", "set": {}, "free": ids})
        if kept:
            self._keep()

    def _keep(self) -> None:
        self.meta["holds"] = {k: v for k, v in self.holds.items() if v.get("keep")}
        self.save_meta()

    def hold(self, peer: Peer, msg: dict) -> None:
        ids = msg.get("ids")
        if type(ids) is not list or len(ids) > MAX_HOLDS or any(type(i) is not str or not HOLD.match(i) for i in ids):
            return
        keep = bool(msg.get("keep"))
        with self.lock:
            mine = [k for k, v in self.holds.items() if v["cid"] == peer.cid or v["uid"] == peer.uid and v.get("keep")]
            if not msg.get("on"):
                gone = [k for k in mine if bool(self.holds[k].get("keep")) == keep and (not ids or k in ids)]
                self.drop_holds(gone)
                return
            if peer.role != "editor":
                return
            if msg.get("only"):
                self.drop_holds([k for k in mine if not self.holds[k].get("keep") and k not in ids])
            new, taken = {}, {}
            for i in ids:
                cur = self.holds.get(i)
                if cur is not None and cur["cid"] != peer.cid and cur["uid"] != peer.uid:
                    taken[i] = cur["name"]
                elif cur is None or keep and not cur.get("keep"):
                    if len(mine) + len(new) >= MAX_HOLDS:
                        break
                    new[i] = {"cid": peer.cid, "uid": peer.uid, "name": peer.name, "at": round(time.time(), 1), **({"keep": True} if keep else {})}
            if new:
                self.holds.update(new)
                self.broadcast({"t": "holds", "set": new, "free": []})
                if keep:
                    self._keep()
            if taken or msg.get("ask"):
                peer.send(json.dumps({"t": "held", "ask": msg.get("ask"), "taken": taken, "ids": list(new)}, ensure_ascii=False))

    def history(self, before: int, limit: int) -> list:
        with self.lock:
            hi = len(self.index) if before <= 0 else min(before - 1, len(self.index))
            rows = self.index[max(0, hi - limit):hi]
        return [{"rev": r[0], "who": r[3], "agent": r[4], "at": r[5], "label": r[6], "count": r[9]} for r in reversed(rows)]

    def add_version(self, name: str, note: str, who: str) -> dict:
        with self.lock:
            if len(self.meta["versions"]) >= MAX_VERSIONS:
                raise HTTPException(409, "The drawing holds the most named versions it can.")
            if any(v["name"].casefold() == name.casefold() for v in self.meta["versions"]):
                raise HTTPException(409, 'There is already a version named "%s".' % name)
            rev = self.checkpoint()
            v = {"id": secrets.token_hex(6), "name": name, "note": note[:500], "rev": rev, "who": who, "at": round(time.time(), 1)}
            self.meta["versions"].append(v)
            self.save_meta()
            self.broadcast({"t": "versions"})
            return v

    def close(self) -> None:
        with self.lock:
            if self.log is not None:
                self.log.close()
                self.log = None
            if self.drawing is not None and self.since_checkpoint > 200:
                self.checkpoint()
            self.save_meta()


class LiveProject:
    def __init__(self, folder: Path, legacy: Path | None = None):
        self.folder = folder
        self.lock = threading.RLock()
        self.docs: dict = {}
        self.members: dict = {}
        self.blob_bytes = 0
        (folder / "docs").mkdir(parents=True, exist_ok=True)
        path = folder / "members.json"
        if path.is_file():
            self.members = json.loads(path.read_text(encoding="utf-8"))
        for p in sorted((folder / "docs").iterdir()):
            if DOC_ID.match(p.name) and (p / "meta.json").is_file():
                self.docs[p.name] = LiveDoc(p, json.loads((p / "meta.json").read_text(encoding="utf-8")))
        for root, _dirs, names in os.walk(folder / "blobs"):
            for n in names:
                self.blob_bytes += os.path.getsize(os.path.join(root, n))
        if legacy is not None and legacy.is_file() and not self.docs:
            self._adopt(legacy)

    def _adopt(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        if type(data) is not dict or not data.get("elements") and not data.get("review"):
            return
        from app.bim import store as B
        from app.building import model as M
        from app.review import store as RS

        d = Drawing(True)
        h = M.ensure(d)
        h["elements"] = data["elements"]
        if data.get("storeys"):
            h["storeys"] = data["storeys"]
        M.save(d, h)
        B.ensure(d)
        rows = data.get("review") or {}
        R = RS.header(d)
        R["marks"] = [v for k, v in rows.items() if k.startswith("mark:") and v]
        R["punch"] = [v for k, v in rows.items() if k.startswith("punch:") and v]
        R["sets"] = {k[4:]: v for k, v in rows.items() if k.startswith("set:") and v}
        R["order"] = list(R["sets"])
        RS.save(d, R)
        topics = [v for k, v in rows.items() if k.startswith("topic:") and v]
        if topics:
            b = B.header(d)
            b["bcf"] = {"path": "", "version": "3.0", "topics": topics}
            B.save(d, b)
        self.create(path.stem[:80], "bim", json.loads(shared.dumps(shared.snapshot(d))), "host")

    def save_members(self) -> None:
        write_atomic(self.folder / "members.json", json.dumps(self.members).encode("utf-8"))

    def join(self, name: str, uid: str, key: str, most: int = MAX_MEMBERS) -> dict:
        if not USER.match(name):
            raise HTTPException(400, "A user name is 1 to 60 letters, digits, spaces, dots, dashes or apostrophes, and starts with a letter or digit.")
        with self.lock:
            m = self.members.get(uid)
            if m is not None and hmac.compare_digest(m["key"], hashlib.sha256(key.encode()).hexdigest()):
                if m["name"] != name:
                    self._free_name(name, uid)
                    m["name"] = name
                    self.save_members()
                return {"uid": uid, "key": key, "name": name, "color": m["color"], "index": m["index"]}
            self._free_name(name, "")
            if len(self.members) >= most:
                raise HTTPException(409, "The project has the most members it can.")
            uid, key = secrets.token_hex(6), secrets.token_urlsafe(24)
            index = len(self.members) + 1
            self.members[uid] = {"name": name, "key": hashlib.sha256(key.encode()).hexdigest(), "color": (index - 1) % 8, "index": index, "at": time.time()}
            self.save_members()
            return {"uid": uid, "key": key, "name": name, "color": (index - 1) % 8, "index": index}

    def _free_name(self, name: str, uid: str) -> None:
        if any(m["name"].casefold() == name.casefold() for u, m in self.members.items() if u != uid):
            raise HTTPException(409, 'Someone in this project is already called "%s". Add something to your name, for example "%s 2".' % (name, name))

    def member(self, given: str) -> dict:
        uid, _, key = given.partition(":")
        m = self.members.get(uid)
        if m is None or not key or not hmac.compare_digest(m["key"], hashlib.sha256(key.encode()).hexdigest()):
            raise HTTPException(403, "Join the project first.")
        return {"uid": uid, "name": m["name"], "color": m["color"]}

    def doc(self, doc_id: str) -> LiveDoc:
        got = self.docs.get(doc_id)
        if got is None:
            raise HTTPException(404, "The project has no such shared drawing.")
        got.open()
        return got

    def create(self, name: str, kind: str, data: dict, who: str) -> LiveDoc:
        if not NAME.match(name):
            raise HTTPException(400, "A name is 1 to 80 characters without / \\ < > : \" | ? *.")
        with self.lock:
            if len(self.docs) >= MAX_DOCS:
                raise HTTPException(409, "The project shares the most drawings it can.")
            if any(x.meta["name"].casefold() == name.casefold() for x in self.docs.values()):
                raise HTTPException(409, 'The project already shares "%s". Open that one, or share this under another name.' % name)
            doc_id = secrets.token_hex(6)
            try:
                doc = LiveDoc.create(self.folder / "docs" / doc_id, name, kind if re.match(r"^[a-z]{1,20}$", kind) else "drawing", data, who)
            except HTTPException:
                raise
            except Exception as err:
                shutil.rmtree(self.folder / "docs" / doc_id, ignore_errors=True)
                raise HTTPException(400, "The drawing could not be shared: %s" % (getattr(err, "message", "") or err))
            self.docs[doc_id] = doc
            return doc

    def blob_path(self, name: str) -> Path:
        m = BLOB.match(name)
        if not m:
            raise HTTPException(400, "Not a name of stored content.")
        return self.folder / "blobs" / name

    def close(self) -> None:
        for d in list(self.docs.values()):
            d.close()


async def body_of(request: Request, limit: int) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, "The content is larger than the team server accepts.")
    parts, size = [], 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise HTTPException(413, "The content is larger than the team server accepts.")
            parts.append(chunk)
    except ClientDisconnect:
        raise HTTPException(400, "The connection ended early.")
    return b"".join(parts)


async def json_of(request: Request, limit: int):
    raw = await body_of(request, limit)

    def work():
        text = unpack(raw, limit) if request.headers.get("content-encoding") == "gzip" else raw
        try:
            return parse(text)
        except (ValueError, RecursionError):
            raise HTTPException(400, "The content is not proper JSON.")

    try:
        return await run_in_threadpool(work)
    except zlib.error:
        raise HTTPException(400, "The content is not compressed properly.")


def presence_of(p) -> dict | None:
    if type(p) is not dict or len(p) > 12:
        return None
    out = {}
    for k in ("space", "doing", "mode"):
        if type(p.get(k)) is str:
            out[k] = p[k][:120]
    for k, n in (("at", 3), ("cam", 10), ("view", 3)):
        v = p.get(k)
        if type(v) is list and len(v) <= n and all(type(x) in (int, float) and -1e15 < x < 1e15 for x in v):
            out[k] = v
    if type(p.get("sel")) is list and len(p["sel"]) <= 200 and all(type(x) is int for x in p["sel"]):
        out["sel"] = p["sel"]
    if type(p.get("edit")) is list and len(p["edit"]) <= 50 and all(type(x) is str and len(x) <= 200 for x in p["edit"]):
        out["edit"] = p["edit"]
    if type(p.get("n")) is int:
        out["n"] = p["n"]
    a = p.get("agent")
    if type(a) is dict and type(a.get("label")) is str and type(a.get("t")) in (int, float):
        out["agent"] = {"label": a["label"][:60], "t": a["t"], **({"at": a["at"]} if type(a.get("at")) is list and len(a["at"]) in (2, 3) and all(type(x) in (int, float) for x in a["at"]) else {})}
    return out


def mount(app: FastAPI, project: LiveProject, editor: str, viewer: str) -> tuple:
    def role_of(authorization: str) -> str:
        given = authorization[7:].encode() if authorization.startswith("Bearer ") else b""
        as_editor = hmac.compare_digest(given, editor.encode())
        as_viewer = bool(viewer) and hmac.compare_digest(given, viewer.encode())
        if not given or not (as_editor or as_viewer):
            raise HTTPException(401, "The project token is wrong.")
        return "editor" if as_editor else "viewer"

    def role(authorization: str = Header(default="")) -> str:
        return role_of(authorization)

    def member(_role: str = Depends(role), x_team_member: str = Header(default="")) -> dict:
        return {**project.member(x_team_member), "role": _role}

    def writer(who: dict = Depends(member)) -> dict:
        if who["role"] != "editor":
            raise HTTPException(403, "You joined as a viewer and cannot change anything.")
        return who

    @app.post("/live/join")
    async def live_join(request: Request, who: str = Depends(role)) -> dict:
        body = await json_of(request, MAX_SMALL)
        if type(body) is not dict or type(body.get("user")) is not str:
            raise HTTPException(400, "Give a user name.")
        got = project.join(body["user"].strip(), str(body.get("uid") or ""), str(body.get("key") or ""), MAX_MEMBERS if who == "editor" else VIEWER_MEMBERS)
        return {**got, "role": who, "proto": PROTO}

    @app.get("/live/docs")
    def live_docs(who: dict = Depends(member)) -> dict:
        rows = []
        for d in project.docs.values():
            rows.append({"id": d.id, "name": d.meta["name"], "kind": d.meta["kind"], "by": d.meta["by"], "created": d.meta["created"], "people": [p["name"] for p in d.roster()]})
        return {"docs": rows, "role": who["role"], "name": who["name"], "members": [m["name"] for m in project.members.values()]}

    @app.post("/live/docs")
    async def live_create(request: Request, name: str = "", kind: str = "drawing", who: dict = Depends(writer)) -> dict:
        data = await json_of(request, MAX_SNAPSHOT)
        doc = await run_in_threadpool(project.create, name.strip(), kind, data, who["name"])
        return {"id": doc.id, "rev": 0, "name": doc.meta["name"], "origin": doc.meta["origin"]}

    @app.get("/live/docs/{doc_id}/snapshot")
    def live_snapshot(doc_id: str, cid: str = "", rev: int = -1, who: dict = Depends(member)) -> Response:
        doc = project.doc(doc_id)
        with doc.lock:
            got = (rev, None) if rev >= 0 else doc.packed()
            seat = doc.meta["seats"].get(cid) or {}
        data = got[1] if got[1] is not None else doc.at(rev)
        return Response(data, media_type="application/gzip", headers={"X-Rev": str(got[0]), "X-Acked": str(seat.get("seq", 0)), "X-Kind": doc.meta["kind"]})

    @app.get("/live/docs/{doc_id}/log")
    def live_log(doc_id: str, since: int, who: dict = Depends(member)) -> Response:
        doc = project.doc(doc_id)
        with doc.lock:
            if not 0 <= since <= doc.rev:
                raise HTTPException(409, "The host's copy is older than yours.")
            rows = list(doc.read(since))
        return Response(pack(rows), media_type="application/gzip")

    @app.post("/live/docs/{doc_id}/batch")
    async def live_batch(doc_id: str, request: Request, cid: str = "", who: dict = Depends(writer)) -> dict:
        doc = await run_in_threadpool(project.doc, doc_id)
        msg = await json_of(request, MAX_BATCH)
        peer = doc.peers.get(cid)
        if peer is None or peer.uid != who["uid"] or type(msg) is not dict:
            raise HTTPException(409, "Connect to the drawing first.")
        await run_in_threadpool(doc.accept, peer, msg)
        return {"rev": doc.rev}

    @app.post("/live/docs/{doc_id}/seat")
    def live_seat(doc_id: str, cid: str, who: dict = Depends(member)) -> dict:
        if not CID.match(cid):
            raise HTTPException(400, "Not a proper name for a copy.")
        doc = project.doc(doc_id)
        try:
            with doc.lock:
                return {"slot": doc.seat(cid, who["uid"], who["role"])["slot"], "origin": doc.meta["origin"]}
        except Refused as err:
            raise HTTPException(409, err.message)

    @app.delete("/live/docs/{doc_id}/seat")
    def live_leave(doc_id: str, cid: str, who: dict = Depends(member)) -> dict:
        doc = project.doc(doc_id)
        with doc.lock:
            seat = doc.meta["seats"].get(cid)
            if seat and seat["uid"] == who["uid"]:
                doc.drop_holds([k for k, v in doc.holds.items() if v["cid"] == cid])
                doc.free_seat(cid)
        return {"left": True}

    @app.get("/live/docs/{doc_id}/history")
    def live_history(doc_id: str, before: int = 0, limit: int = 200, who: dict = Depends(member)) -> dict:
        doc = project.doc(doc_id)
        return {"rev": doc.rev, "rows": doc.history(before, max(1, min(limit, 1000))), "versions": list(reversed(doc.meta["versions"]))}

    @app.post("/live/docs/{doc_id}/versions")
    async def live_version(doc_id: str, request: Request, who: dict = Depends(writer)) -> dict:
        body = await json_of(request, MAX_SMALL)
        name = str((body or {}).get("name") or "").strip() if type(body) is dict else ""
        if not 1 <= len(name) <= 80 or any(ord(c) < 32 for c in name):
            raise HTTPException(400, "A version name is 1 to 80 characters on one line.")
        doc = await run_in_threadpool(project.doc, doc_id)
        return await run_in_threadpool(doc.add_version, name, str(body.get("note") or ""), who["name"])

    @app.post("/live/blobs/have")
    async def live_have(request: Request, who: dict = Depends(member)) -> dict:
        names = await json_of(request, MAX_MESSAGE)
        if type(names) is not list or len(names) > 20000 or any(type(n) is not str for n in names):
            raise HTTPException(400, "Give a list of names.")
        return {"missing": [n for n in names if BLOB.match(n) and not project.blob_path(n).is_file()]}

    @app.get("/live/blobs/{folder}/{name}")
    def live_blob(folder: str, name: str, who: dict = Depends(member)) -> Response:
        path = project.blob_path("%s/%s" % (folder, name))
        if not path.is_file():
            raise HTTPException(404, "The host does not have that content.")
        return FileResponse(path, media_type="application/octet-stream")

    @app.put("/live/blobs/{folder}/{name}")
    async def live_put(folder: str, name: str, request: Request, who: dict = Depends(writer)) -> dict:
        path = project.blob_path("%s/%s" % (folder, name))
        if path.is_file():
            return {"stored": True}
        if project.blob_bytes > MAX_STORE:
            raise HTTPException(507, "The host keeps the most content it is set to.")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name("%s.%s.part" % (path.name, secrets.token_hex(4)))
        sha, size = hashlib.sha256(), 0
        want = name.split(".")[0]
        most = MAX_PICTURE if folder == "pictures" and not name.endswith(".uv") else MAX_BLOB
        try:
            with open(tmp, "wb") as fh:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > most:
                        raise HTTPException(413, "The content is larger than the team server accepts.")
                    sha.update(chunk)
                    fh.write(chunk)
            if sha.hexdigest()[:len(want)] != want:
                raise HTTPException(400, "The content does not match its name; send it again.")
            os.replace(tmp, path)
            project.blob_bytes += size
        except ClientDisconnect:
            raise HTTPException(400, "The connection ended early.")
        finally:
            if tmp.exists():
                tmp.unlink()
        return {"stored": True}

    @app.websocket("/live/docs/{doc_id}/socket")
    async def live_socket(ws: WebSocket, doc_id: str) -> None:
        try:
            who = role_of(ws.headers.get("authorization", ""))
            person = project.member(ws.headers.get("x-team-member", ""))
            doc = await run_in_threadpool(project.doc, doc_id)
        except HTTPException as err:
            await ws.close(4400 + err.status_code % 100, str(err.detail)[:100])
            return
        await ws.accept()
        peer = None
        writer_task = None
        try:
            try:
                hello = parse(await asyncio.wait_for(ws.receive_text(), 15))
            except (ValueError, KeyError, RecursionError):
                hello = None
            if type(hello) is not dict or hello.get("t") != "hello" or type(hello.get("cid")) is not str or not CID.match(hello["cid"]):
                await ws.close(4400, "Say hello first.")
                return
            if hello.get("proto") != PROTO:
                await ws.close(4426, "The host runs another version of FormCAD; use the same version on every computer.")
                return
            peer = Peer(person, who, hello["cid"], asyncio.get_running_loop())
            peer.beats = type(hello.get("app")) is str
            peer.app = hello["app"][:20] if peer.beats else ""
            writer_task = asyncio.create_task(_pump(ws, peer))
            try:
                await run_in_threadpool(doc.arrive, peer, hello)
            except Refused as err:
                await ws.close(4409, err.message[:100])
                return
            left, clock = RATE, time.monotonic()
            while not peer.dead:
                try:
                    raw = await ws.receive_text()
                except KeyError:
                    await ws.close(4400, "Send text.")
                    return
                now = peer.heard = time.monotonic()
                left = min(RATE, left + (now - clock) * RATE)
                clock = now
                left -= 1
                if left < 0:
                    await ws.close(4429, "Too many messages.")
                    return
                try:
                    msg = parse(raw)
                except (ValueError, RecursionError):
                    await ws.close(4400, "Not proper JSON.")
                    return
                kind = msg.get("t") if type(msg) is dict else None
                if kind == "b":
                    await run_in_threadpool(doc.accept, peer, msg)
                elif kind == "p":
                    p = presence_of(msg.get("p"))
                    if p is not None and len(raw) <= MAX_SMALL:
                        peer.presence = p
                        doc.broadcast({"t": "p", "cid": peer.cid, "p": p}, peer.cid)
                elif kind == "hold":
                    await run_in_threadpool(doc.hold, peer, msg)
                elif kind == "check":
                    await run_in_threadpool(_check, doc, peer, msg)
                elif kind == "ping":
                    peer.send('{"t":"pong"}')
                    doc.sweep()
                else:
                    await ws.close(4400, "Unknown message.")
                    return
        except (WebSocketDisconnect, asyncio.TimeoutError, RuntimeError):
            pass
        finally:
            if peer is not None:
                peer.dead = True
                peer.ready.set()
                await run_in_threadpool(doc.depart, peer)
            if writer_task is not None:
                writer_task.cancel()

    return member, writer


def _check(doc: LiveDoc, peer: Peer, msg: dict) -> None:
    with doc.lock:
        if msg.get("rev") != doc.rev:
            return
        if doc.sum[0] != doc.rev:
            doc.sum = (doc.rev, shared.digest(doc.drawing))
        same = msg.get("sum") == doc.sum[1]
    peer.send(json.dumps({"t": "checked", "rev": msg["rev"], "same": same}))


async def _pump(ws: WebSocket, peer: Peer) -> None:
    try:
        while True:
            await peer.ready.wait()
            peer.ready.clear()
            while peer.queue:
                text = peer.queue.popleft()
                if text:
                    await ws.send_text(text)
            if peer.dead:
                await ws.close(4408 if peer.replaced else 4410, "Opened again elsewhere." if peer.replaced else "Fell too far behind.")
                return
    except (WebSocketDisconnect, RuntimeError):
        pass
