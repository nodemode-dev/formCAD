import re
import sqlite3
import struct
import threading
import zipfile
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.team.livehost import MAX_SMALL, body_of, json_of
from app.vault import commit, history
from app.vault.base import MAX_DOCS, MAX_VERSIONS, STATES, VaultError, digest, now, ref_name
from app.vault.store import Vault

MAX_OBJECT = 64 * 1024 * 1024
MAX_PUSH = 64 * 1024 * 1024
MAX_ASK = 200000
MAX_NAMES = 16 * 1024 * 1024
DOC = re.compile(r"^D-[0-9a-f]{8}\Z")
HEX = re.compile(r"^[0-9a-f]{64}\Z")
KINDS = ("member", "chunk", "chunks", "recipe")
OBJECT_LIMIT = "One stored piece is larger than the team server accepts."


def bad(message: str, status: int = 400):
    return HTTPException(status, message)


def h(text) -> bytes:
    if type(text) is not str or not HEX.match(text):
        raise bad("A content name is 64 hexadecimal characters.")
    return bytes.fromhex(text)


def text(v, limit: int, what: str) -> str:
    if type(v) is not str or len(v) > limit or "\x00" in v:
        raise bad("%s is missing or too long." % what)
    return v


def number(v, what: str) -> int:
    if type(v) is not int or not 0 <= v < 1 << 53:
        raise bad("%s is not a proper number." % what)
    return v


def version_out(c, row) -> dict:
    parents = [bytes(p[0]).hex() for p in c.execute("SELECT parent FROM parent WHERE version=? ORDER BY ord", (row["hash"],)).fetchall()]
    state = c.execute("SELECT state, revision, ts, author, note FROM lifecycle WHERE version=?", (row["hash"],)).fetchone()
    return {"hash": bytes(row["hash"]).hex(), "root": bytes(row["root"]).hex(), "author": row["author"], "ts": row["ts"], "message": row["message"], "format": row["format"], "size": row["size"], "members": row["members"],
            "container": bytes(row["container"]).hex(), "sha256": row["sha256"], "recipe": bytes(row["recipe"]).hex(), "raw": bytes(row["raw"]).hex() if row["raw"] is not None else "", "parents": parents,
            "state": dict(state) if state else None}


def tree_out(v: Vault, c, root: bytes) -> list:
    return [[name, mode, child.hex()] for name, mode, child in v.tree(c, root)]


def objects_of(v: Vault, c, row, listings: bool = True) -> set:
    out = {bytes(row["recipe"]).hex()}
    chunked = [bytes(row["raw"])] if row["raw"] is not None else []
    for _name, mode, child in v.tree(c, bytes(row["root"])):
        if mode == 1:
            chunked.append(child)
        elif mode == 0:
            out.add(child.hex())
    for x in chunked:
        out.add(x.hex())
        if listings:
            out |= chunks_in(v, c, x)
    return out


def chunks_in(v: Vault, c, listing: bytes) -> set:
    import json

    return set(json.loads(v.get(c, listing))["chunks"])


def parents_first(rows: list) -> list:
    """The clocks of the computers differ, so the time says nothing about which version came first."""
    if any(type(r) is not dict or type(r.get("hash")) is not str or type(r.get("parents")) is not list for r in rows):
        return rows
    left = {r["hash"]: r for r in rows}
    out: list = []
    for r in rows:
        trail = [r["hash"]]
        while trail:
            at = left.get(trail[-1])
            if at is None:
                trail.pop()
                continue
            before = [p for p in at["parents"] if type(p) is str and p in left and p not in trail]
            if before:
                trail.append(before[0])
            else:
                out.append(left.pop(trail.pop()))
    return out


def add_versions(v: Vault, c, doc: str, rows: list, trees: dict) -> int:
    added = 0
    for r in parents_first(rows):
        if type(r) is not dict:
            raise bad("A version is not in the expected form.")
        vh = h(r.get("hash"))
        have = c.execute("SELECT doc FROM version WHERE hash=?", (vh,)).fetchone()
        if have:
            if have["doc"] != doc:
                raise bad("A version belongs to another document.")
            _state(c, vh, r.get("state"))
            continue
        root = h(r.get("root"))
        if not c.execute("SELECT 1 FROM tree WHERE hash=? LIMIT 1", (root,)).fetchone():
            entries = trees.get(r["root"])
            if type(entries) is not list or not 0 < len(entries) <= 20000:
                raise bad("A version has no list of its parts.")
            clean = []
            for e in entries:
                if type(e) is not list or len(e) != 3 or e[1] not in (0, 1, 2):
                    raise bad("A version's list of parts is not in the expected form.")
                clean.append((text(e[0], 4096, "A part name"), e[1], h(e[2])))
            if v.put_tree(c, clean) != root:
                raise bad("A version's list of parts does not match its name.")
        if c.execute("SELECT COUNT(*) FROM version").fetchone()[0] >= MAX_VERSIONS:
            raise bad("The vault holds the most versions it can.", 409)
        raw = h(r["raw"]) if r.get("raw") else None
        c.execute("INSERT INTO version(hash, doc, root, author, ts, message, format, size, members, container, sha256, recipe, raw) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (vh, doc, root, text(r.get("author"), 100, "The author"), number(r.get("ts"), "The time"), text(r.get("message"), 4000, "The message"), number(r.get("format"), "The format"), number(r.get("size"), "The size"),
                   number(r.get("members"), "The part count"), h(r.get("container")), text(r.get("sha256"), 64, "The checksum"), h(r.get("recipe")), raw))
        parents = r.get("parents")
        if type(parents) is not list or len(parents) > 8:
            raise bad("A version's parents are not in the expected form.")
        for i, p in enumerate(parents):
            ph = h(p)
            if not c.execute("SELECT 1 FROM version WHERE hash=?", (ph,)).fetchone():
                raise bad("Version %s came without the version before it." % r["hash"][:12], 409)
            c.execute("INSERT INTO parent(version, parent, ord) VALUES(?,?,?)", (vh, ph, i))
        _state(c, vh, r.get("state"))
        added += 1
    return added


def _state(c, vh: bytes, s) -> None:
    if type(s) is not dict:
        return
    if s.get("state") not in STATES:
        raise bad("A version has an unknown state.")
    ts = number(s.get("ts"), "The time")
    cur = c.execute("SELECT ts FROM lifecycle WHERE version=?", (vh,)).fetchone()
    if cur is None or cur["ts"] < ts:
        c.execute("INSERT INTO lifecycle(version, state, revision, ts, author, note) VALUES(?,?,?,?,?,?) ON CONFLICT(version) DO UPDATE SET state=excluded.state, revision=excluded.revision, ts=excluded.ts, author=excluded.author, note=excluded.note",
                  (vh, s["state"], text(s.get("revision"), 100, "The revision"), ts, text(s.get("author"), 100, "The author"), text(s.get("note"), 4000, "The note")))


def missing_objects(v: Vault, c, rows: list) -> list:
    out, seen = [], set()
    for r in rows:
        row = c.execute("SELECT * FROM version WHERE hash=?", (bytes.fromhex(r["hash"]),)).fetchone()
        for x in objects_of(v, c, row, False):
            if x not in seen:
                seen.add(x)
                if not c.execute("SELECT 1 FROM object WHERE hash=?", (bytes.fromhex(x),)).fetchone():
                    out.append(x)
        for _n, mode, child in v.tree(c, bytes(row["root"])):
            if mode == 1 and child.hex() not in out:
                for x in chunks_in(v, c, child):
                    if x not in seen:
                        seen.add(x)
                        if not c.execute("SELECT 1 FROM object WHERE hash=?", (bytes.fromhex(x),)).fetchone():
                            out.append(x)
    return out


def lock_out(c, doc: str) -> dict | None:
    r = c.execute("SELECT owner, since, note, machine FROM lock WHERE doc=?", (doc,)).fetchone()
    return {"owner": r["owner"], "since": r["since"], "note": r["note"], "uid": r["machine"]} if r else None


def doc_out(c, row) -> dict:
    refs = {r["name"]: bytes(r["version"]).hex() for r in c.execute("SELECT name, version FROM ref WHERE doc=?", (row["id"],)).fetchall()}
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "created": row["created"], "default_branch": row["default_branch"], "refs": refs, "lock": lock_out(c, row["id"])}


def mount(app: FastAPI, folder: Path, member, writer) -> None:
    state: dict = {"vault": None}
    gate = threading.Lock()

    def vault() -> Vault:
        with gate:
            if state["vault"] is None:
                state["vault"] = Vault(str(folder), True)
            return state["vault"]

    def guarded(fn):
        try:
            return fn()
        except VaultError as err:
            raise HTTPException(err.status if 400 <= err.status < 500 else 409, err.message)
        except (KeyError, ValueError, TypeError, AttributeError, IndexError, RecursionError, struct.error, zipfile.BadZipFile, sqlite3.IntegrityError):
            raise bad("The stored content is not in the expected form.", 409)

    @app.get("/vault/docs")
    def docs(who: dict = Depends(member)) -> dict:
        v = vault()
        with v.read() as c:
            return {"docs": [doc_out(c, r) for r in c.execute("SELECT * FROM doc ORDER BY name").fetchall()], "me": who["name"], "uid": who["uid"], "role": who["role"]}

    @app.get("/vault/docs/{doc}/versions")
    def versions(doc: str, who: dict = Depends(member)) -> dict:
        v = vault()

        def run():
            with v.read() as c:
                row = history.doc_row(c, doc)
                rows = c.execute("SELECT * FROM version WHERE doc=? ORDER BY ts, rowid", (doc,)).fetchall()
                return {**doc_out(c, row), "versions": [version_out(c, r) for r in rows]}

        return guarded(run)

    @app.post("/vault/trees")
    async def trees(request: Request, who: dict = Depends(member)) -> dict:
        names = await json_of(request, MAX_NAMES)
        if type(names) is not list or len(names) > 20000:
            raise bad("Give a list of names.")
        v = vault()

        def run():
            with v.read() as c:
                return {n: tree_out(v, c, h(n)) for n in names}

        return await run_in_threadpool(run)

    @app.post("/vault/have")
    async def have(request: Request, who: dict = Depends(member)) -> dict:
        names = await json_of(request, MAX_NAMES)
        if type(names) is not list or len(names) > MAX_ASK:
            raise bad("Give a list of names.")
        v = vault()

        def run():
            with v.read() as c:
                return {"missing": [n for n in names if not c.execute("SELECT 1 FROM object WHERE hash=?", (h(n),)).fetchone()]}

        return await run_in_threadpool(run)

    @app.get("/vault/objects/{name}")
    def get_object(name: str, who: dict = Depends(member)) -> Response:
        v = vault()

        def run():
            key = h(name)
            with v.read() as c:
                if not c.execute("SELECT 1 FROM object WHERE hash=?", (key,)).fetchone():
                    raise bad("The host does not have that content.", 404)
                return Response(v.get(c, key), media_type="application/octet-stream")

        return guarded(run)

    @app.put("/vault/objects/{name}")
    async def put_object(name: str, request: Request, kind: str = "member", who: dict = Depends(writer)) -> dict:
        key = h(name)
        if kind not in KINDS:
            raise bad("Unknown kind of content.")
        data = await body_of(request, MAX_OBJECT)

        def run():
            if digest(data) != key:
                raise bad("The content does not match its name; send it again.")
            v = vault()
            with v.write() as c:
                v.put(c, data, kind)
            return {"stored": True}

        return await run_in_threadpool(run)

    @app.post("/vault/docs/{doc}/push")
    async def push(doc: str, request: Request, who: dict = Depends(writer)) -> dict:
        body = await json_of(request, MAX_PUSH)
        if not DOC.match(doc) or type(body) is not dict or type(body.get("versions")) is not list or type(body.get("refs")) is not dict or type(body.get("trees")) is not dict or len(body["refs"]) > 2000:
            raise bad("The push is not in the expected form.")
        return await run_in_threadpool(guarded, lambda: _push(vault(), doc, body, who))

    def _push(v: Vault, doc: str, body: dict, who: dict) -> dict:
        moved, conflicts = [], []
        with v.write() as c:
            row = c.execute("SELECT * FROM doc WHERE id=?", (doc,)).fetchone()
            if row is None:
                if c.execute("SELECT COUNT(*) FROM doc").fetchone()[0] >= MAX_DOCS:
                    raise bad("The vault holds the most documents it can.", 409)
                info = body.get("doc") if type(body.get("doc")) is dict else {}
                c.execute("INSERT INTO doc(id, name, kind, created, default_branch) VALUES(?,?,?,?,?)", (doc, text(info.get("name"), 120, "The name"), text(info.get("kind"), 40, "The kind"), number(info.get("created"), "The time"), ref_name(info.get("default_branch"), "branch")))
            lock = lock_out(c, doc)
            if lock and lock["uid"] != who["uid"]:
                raise bad("%s holds the lock on this document since %s; ask them to push or release it." % (lock["owner"], _when(lock["since"])), 409)
            add_versions(v, c, doc, body["versions"], body["trees"])
            lost = missing_objects(v, c, body["versions"])
            if lost:
                raise HTTPException(409, {"message": "Some content did not arrive; push again to send the rest.", "missing": lost[:MAX_ASK]})
            for name, new in body["refs"].items():
                head, _, tail = name.partition("/")
                if head not in ("heads", "tags", "rev") or not tail:
                    raise bad("A branch or tag has an improper name.")
                ref_name(tail)
                want = h(new)
                got = c.execute("SELECT doc FROM version WHERE hash=?", (want,)).fetchone()
                if got is None or got["doc"] != doc:
                    raise bad("A branch points at a version that did not arrive.", 409)
                cur = c.execute("SELECT version FROM ref WHERE doc=? AND name=?", (doc, name)).fetchone()
                now_at = bytes(cur[0]) if cur else None
                if now_at == want:
                    continue
                if now_at is None or head == "heads" and now_at in history.ancestors(c, want):
                    if head == "heads":
                        _data, same = commit.container_of(v, c, want)
                        if not same:
                            raise bad("Version %s does not match its checksum; it was not taken." % new[:12], 409)
                    commit.set_ref(c, doc, name, want)
                    moved.append(name)
                elif head == "heads" and want in history.ancestors(c, now_at):
                    continue
                else:
                    conflicts.append({"ref": name, "theirs": now_at.hex(), "yours": new})
            v.audit(c, who["name"], who["uid"], doc, None, "push", {"moved": moved, "versions": len(body["versions"]), "conflicts": [x["ref"] for x in conflicts]})
        return {"moved": moved, "conflicts": conflicts}

    @app.post("/vault/docs/{doc}/lock")
    async def lock(doc: str, request: Request, who: dict = Depends(writer)) -> dict:
        body = await json_of(request, MAX_SMALL)
        on = bool(body.get("on", True)) if type(body) is dict else True
        note = str(body.get("note") or "")[:400] if type(body) is dict else ""
        force = bool(body.get("force")) if type(body) is dict else False

        def run():
            v = vault()
            with v.write() as c:
                row = history.doc_row(c, doc)
                cur = lock_out(c, doc)
                if cur and cur["uid"] != who["uid"] and not force:
                    raise bad("%s holds the lock on this document since %s." % (cur["owner"], _when(cur["since"])), 409)
                if not on or force:
                    c.execute("DELETE FROM lock WHERE doc=?", (doc,))
                if on:
                    head = history.head_of(c, doc, row["default_branch"])
                    c.execute("INSERT INTO lock(doc, owner, machine, since, base, path, note) VALUES(?,?,?,?,?,'',?) ON CONFLICT(doc) DO UPDATE SET note=excluded.note", (doc, who["name"], who["uid"], now(), head or b"", note))
                v.audit(c, who["name"], who["uid"], doc, None, "lock-break" if force and cur else "lock" if on else "unlock", {"note": note, "from": cur["owner"] if cur else ""})
                return {"lock": lock_out(c, doc)}

        return await run_in_threadpool(guarded, run)


def _when(ts) -> str:
    import datetime

    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%d %B %Y, %H:%M UTC")
