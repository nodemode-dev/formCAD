import json

from app.team import vaulthost as H
from app.team import wire as T
from app.vault import commit, history
from app.vault.base import VaultError, now
from app.vault.store import Vault, hexrow

LINK = "remote"


def link(v: Vault) -> dict | None:
    raw = v.meta(LINK)
    try:
        got = json.loads(raw) if raw else None
    except ValueError:
        return None
    if not isinstance(got, dict) or not got.get("url"):
        return None
    if got.get("cert"):
        T.know(got["url"], got["cert"])
    return {**got, "url": T.current(got["url"])}


def _need(v: Vault) -> dict:
    got = link(v)
    if got is None:
        raise VaultError("This vault is not connected to a team server yet.", 409)
    return got


def _call(url: str, method: str, path: str, body=None, **kw):
    try:
        return T.request(url, method, path, body, **kw)
    except T.TeamError as err:
        e = VaultError(str(err), err.status)
        e.detail = err.detail
        raise e


def connect(v: Vault, url: str, token: str, user: str, fingerprint: str = "") -> dict:
    try:
        got = T.enter(url, token, user, fingerprint)
    except T.TeamError as err:
        raise VaultError(str(err), err.status)
    v.set_meta(LINK, json.dumps({"url": got["url"], "user": got["name"], "uid": got["uid"], "role": got["role"], **({"cert": got["cert"]} if got.get("cert") else {})}))
    return status(v)


def disconnect(v: Vault) -> dict:
    v.set_meta(LINK, "")
    return {"connected": False}


def _heads(c, doc: str) -> dict:
    return {r["name"]: bytes(r["version"]).hex() for r in c.execute("SELECT name, version FROM ref WHERE doc=?", (doc,)).fetchall()}


def _compare(c, doc: str, mine: dict, theirs: dict) -> dict:
    out = {"ahead": [], "behind": [], "diverged": []}
    for name in sorted(set(mine) | set(theirs)):
        if "~" in name:
            continue
        a, b = mine.get(name), theirs.get(name)
        if a == b:
            continue
        if b is None:
            out["ahead"].append(name)
        elif a is None:
            out["behind"].append(name)
        else:
            known = c.execute("SELECT 1 FROM version WHERE hash=?", (bytes.fromhex(b),)).fetchone()
            if known and bytes.fromhex(b) in history.ancestors(c, bytes.fromhex(a)):
                out["ahead"].append(name)
            elif not known or bytes.fromhex(a) in history.ancestors(c, bytes.fromhex(b)):
                out["behind"].append(name)
            else:
                out["diverged"].append(name)
    return out


def status(v: Vault) -> dict:
    got = link(v)
    if got is None:
        return {"connected": False}
    out = {"connected": True, "url": got["url"], "user": got["user"], "role": got.get("role", "editor"), "docs": []}
    try:
        there = {d["id"]: d for d in _call(got["url"], "GET", "/vault/docs")["docs"]}
    except VaultError as err:
        return {**out, "error": err.message}
    with v.read() as c:
        here = {r["id"]: r for r in c.execute("SELECT * FROM doc").fetchall()}
        for doc in sorted(set(here) | set(there)):
            mine = _heads(c, doc) if doc in here else {}
            r = there.get(doc)
            cmp = _compare(c, doc, mine, r["refs"] if r else {})
            place = "both" if doc in here and r else "here" if doc in here else "server"
            state = "diverged" if cmp["diverged"] else "both changed" if cmp["ahead"] and cmp["behind"] else "to push" if cmp["ahead"] else "to pull" if cmp["behind"] else "same"
            lock = r["lock"] if r else None
            out["docs"].append({"id": doc, "name": here[doc]["name"] if doc in here else r["name"], "where": place, "state": state, **cmp, "lock": {**lock, "mine": lock["uid"] == got["uid"]} if lock else None})
    return out


def _rows(v: Vault, c, doc: str, known: set) -> tuple:
    rows, trees = [], {}
    for r in c.execute("SELECT * FROM version WHERE doc=? ORDER BY ts, rowid", (doc,)).fetchall():
        if bytes(r["hash"]).hex() in known:
            continue
        rows.append(r)
    done, ordered = set(known), []
    pending = {bytes(r["hash"]).hex(): r for r in rows}
    parents = {x: [bytes(p[0]).hex() for p in c.execute("SELECT parent FROM parent WHERE version=?", (bytes.fromhex(x),)).fetchall()] for x in pending}
    while pending:
        ready = [x for x in pending if all(p in done or p not in pending for p in parents[x])]
        if not ready:
            raise VaultError("The vault's history has a loop.", 500)
        for x in ready:
            r = pending.pop(x)
            done.add(x)
            ordered.append(H.version_out(c, r))
            root = bytes(r["root"])
            trees[root.hex()] = H.tree_out(v, c, root)
    return ordered, trees


def push(v: Vault, doc: str) -> dict:
    got = _need(v)
    url = got["url"]
    with v.read() as c:
        d = history.doc_row(c, doc)
        try:
            there = _call(url, "GET", "/vault/docs/%s/versions" % doc)
        except VaultError as err:
            if err.status != 404:
                raise
            there = {"versions": [], "refs": {}}
        known = {x["hash"] for x in there["versions"]}
        rows, trees = _rows(v, c, doc, known)
        states = [H.version_out(c, r) for r in c.execute("SELECT version.* FROM version JOIN lifecycle ON lifecycle.version=version.hash WHERE version.doc=?", (doc,)).fetchall() if bytes(r["hash"]).hex() in known]
        need, kinds = set(), {}
        for r in rows:
            row = c.execute("SELECT * FROM version WHERE hash=?", (bytes.fromhex(r["hash"]),)).fetchone()
            need |= H.objects_of(v, c, row)
        need = sorted(need)
        missing = []
        for i in range(0, len(need), 50000):
            missing += _call(url, "POST", "/vault/have", need[i:i + 50000])["missing"]
        for x in missing:
            kinds[x] = c.execute("SELECT kind FROM object WHERE hash=?", (bytes.fromhex(x),)).fetchone()[0]
        sent = 0
        for x in sorted(missing, key=lambda k: kinds[k] == "chunks"):
            data = v.get(c, bytes.fromhex(x))
            _call(url, "PUT", "/vault/objects/%s?kind=%s" % (x, kinds[x] if kinds[x] in H.KINDS else "member"), raw=data, timeout=120.0)
            sent += len(data)
        refs = {n: x for n, x in _heads(c, doc).items() if "~" not in n}
        info = {"name": d["name"], "kind": d["kind"], "created": d["created"], "default_branch": d["default_branch"]}
    res = _call(url, "POST", "/vault/docs/%s/push" % doc, {"doc": info, "versions": rows + states, "trees": trees, "refs": refs}, timeout=300.0)
    out = {"doc": doc, "versions": len(rows), "objects": len(missing), "bytes": sent, "moved": res["moved"], "conflicts": res["conflicts"]}
    if res["conflicts"]:
        out["message"] = "Someone pushed other changes to %s first. Pull, merge their branch, then push again." % ", ".join(x["ref"].split("/", 1)[1] for x in res["conflicts"])
    return out


def pull(v: Vault, doc: str) -> dict:
    got = _need(v)
    url = got["url"]
    there = _call(url, "GET", "/vault/docs/%s/versions" % doc)
    with v.read() as c:
        have = {bytes(r[0]).hex() for r in c.execute("SELECT hash FROM version WHERE doc=?", (doc,)).fetchall()}
        rows = [r for r in there["versions"] if r["hash"] not in have]
        roots = sorted({r["root"] for r in rows if not c.execute("SELECT 1 FROM tree WHERE hash=? LIMIT 1", (H.h(r["root"]),)).fetchone()})
    trees = {}
    for i in range(0, len(roots), 500):
        trees.update(_call(url, "POST", "/vault/trees", roots[i:i + 500]))
    direct, lists = set(), set()
    for r in rows:
        direct.add(r["recipe"])
        if r["raw"]:
            lists.add(r["raw"])
        entries = trees.get(r["root"])
        if entries is None:
            with v.read() as c:
                entries = H.tree_out(v, c, bytes.fromhex(r["root"]))
        for _n, mode, child in entries:
            if mode == 0:
                direct.add(child)
            elif mode == 1:
                lists.add(child)
    count = [0, 0]

    def fetch(names, kind):
        with v.read() as c:
            want = [x for x in sorted(names) if not c.execute("SELECT 1 FROM object WHERE hash=?", (H.h(x),)).fetchone()]
        for x in want:
            data = _call(url, "GET", "/vault/objects/" + x, binary=True, timeout=120.0)
            if H.digest(data).hex() != x:
                raise VaultError("Content that arrived does not match its checksum; pull again.", 502)
            with v.write() as c:
                v.put(c, data, kind)
            count[0] += 1
            count[1] += len(data)

    fetch(lists, "chunks")
    chunks = set()
    with v.read() as c:
        for x in lists:
            chunks |= H.chunks_in(v, c, bytes.fromhex(x))
    fetch(chunks, "chunk")
    fetch(direct, "member")
    moved, conflicts = [], []
    try:
        with v.write() as c:
            if not c.execute("SELECT 1 FROM doc WHERE id=?", (doc,)).fetchone():
                c.execute("INSERT INTO doc(id, name, kind, created, default_branch) VALUES(?,?,?,?,?)", (doc, there["name"], there["kind"], there["created"], there["default_branch"]))
            H.add_versions(v, c, doc, there["versions"], trees)
            for name, theirs in there["refs"].items():
                want = H.h(theirs)
                cur = c.execute("SELECT version FROM ref WHERE doc=? AND name=?", (doc, name)).fetchone()
                mine = bytes(cur[0]) if cur else None
                if mine == want:
                    continue
                if mine is None or name.startswith("heads/") and mine in history.ancestors(c, want):
                    if name.startswith("heads/") and not commit.container_of(v, c, want)[1]:
                        raise VaultError("Version %s does not match its checksum; it was not taken." % theirs[:12], 502)
                    commit.set_ref(c, doc, name, want)
                    moved.append(name)
                elif name.startswith("heads/") and want not in history.ancestors(c, mine):
                    side = "%s~%s" % (name[6:], theirs[:6])
                    commit.set_ref(c, doc, "heads/" + side, want)
                    conflicts.append({"ref": name, "branch": side, "yours": hexrow(mine), "theirs": theirs})
            v.audit(c, got["user"], "team", doc, None, "pull", {"moved": moved, "versions": len(rows), "conflicts": [x["branch"] for x in conflicts], "at": now()})
    except H.HTTPException as err:
        raise VaultError(str(err.detail), err.status_code)
    out = {"doc": doc, "versions": len(rows), "objects": count[0], "bytes": count[1], "moved": moved, "conflicts": conflicts}
    if conflicts:
        out["message"] = "Both sides changed %s. Their work is on the branch %s: merge it, then push." % (conflicts[0]["ref"][6:], conflicts[0]["branch"])
    return out


def lock(v: Vault, doc: str, on: bool, note: str = "", force: bool = False) -> dict:
    got = _need(v)
    return _call(got["url"], "POST", "/vault/docs/%s/lock" % doc, {"on": on, "note": note, "force": force})
