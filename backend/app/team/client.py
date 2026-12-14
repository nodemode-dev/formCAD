import copy
import hashlib
import json
import os
import threading

import httpx

HEADER = "TEAM"
TIMEOUT = 8.0
ID_RANGE = 100000
_local = threading.local()


class TeamError(RuntimeError):
    def __init__(self, message: str, status: int = 502, detail=None):
        super().__init__(message)
        self.status = status
        self.detail = detail


_pins: dict = {}


def link(d) -> dict | None:
    t = d.header.get(HEADER)
    ok = isinstance(t, dict) and t.get("url") and t.get("uid")
    if ok and t.get("cert"):
        _pins[t["url"].rstrip("/")] = t["cert"]
    return t if ok else None


def _verify(url: str):
    if not url.startswith("https://"):
        return True
    pem = _pins.get(url.rstrip("/"))
    if not pem:
        raise TeamError("The team server's certificate is not known on this computer; join again with the fingerprint the host gave you.", 401)
    from app.team import tls

    return tls.context(pem)


def pin(url: str, fingerprint: str) -> str:
    from urllib.parse import urlsplit

    from app.team import tls

    u = urlsplit(url)
    want = fingerprint.replace(":", "").replace(" ", "").lower()
    if len(want) != 64 or any(c not in "0123456789abcdef" for c in want):
        raise TeamError("The fingerprint is the 64 hexadecimal characters the host's Team panel shows.", 400)
    try:
        pem = tls.fetch(u.hostname or "", u.port or 443)
    except OSError as err:
        raise TeamError("The team server at %s cannot be reached: %s" % (url, err.__class__.__name__), 503)
    if tls.fingerprint(pem) != want:
        raise TeamError("The server's certificate does not match the fingerprint you were given. Do not join; check the address and ask the host for the fingerprint again.", 409)
    _pins[url.rstrip("/")] = pem
    return pem


def _secret_name(url: str) -> str:
    return "team-" + hashlib.sha256(url.encode()).hexdigest()[:16]


def _token(url: str) -> str:
    from app.services import secrets

    tok = secrets.get(_secret_name(url))
    if not tok:
        raise TeamError("The project token for %s is not stored on this computer; join again." % url, 401)
    return tok


def _call(url: str, method: str, path: str, body=None, token: str | None = None, timeout: float = TIMEOUT) -> dict:
    tok = token or _token(url)
    try:
        r = httpx.request(method, url.rstrip("/") + path, json=body, headers={"Authorization": "Bearer " + tok}, timeout=timeout, trust_env=False, verify=_verify(url))
    except httpx.HTTPError as err:
        raise TeamError("The team server at %s cannot be reached: %s" % (url, err.__class__.__name__), 503)
    if r.status_code >= 400:
        try:
            det = r.json().get("detail")
        except (ValueError, json.JSONDecodeError):
            det = r.text[:200]
        msg = det.get("message") if isinstance(det, dict) else str(det)
        raise TeamError(msg or "The team server refused (%d)." % r.status_code, r.status_code, det)
    return r.json()


def join(d, url: str, token: str, user: str, fingerprint: str = "") -> dict:
    from urllib.parse import urlsplit

    from app.building import model as M
    from app.services import secrets

    if not url.startswith(("http://", "https://")):
        raise TeamError("The team server address starts with http:// or https://.", 400)
    url = url.rstrip("/")
    host = urlsplit(url).hostname or ""
    if url.startswith("http://") and host not in ("127.0.0.1", "::1", "localhost"):
        raise TeamError("A team server on another computer is joined over https with its fingerprint, so the project and the token are encrypted on the network.", 400)
    cert = pin(url, fingerprint) if url.startswith("https://") else None
    j = _call(url, "POST", "/join", {"user": user}, token=token)
    secrets.put(_secret_name(url), token)
    st = _call(url, "GET", "/state", token=token)
    h = M.ensure(d)
    if st["rev"] <= 1 and not st["elements"]:
        _call(url, "POST", "/push", {"uid": j["uid"], "base": st["rev"], "elements": h["elements"], "storeys": h["storeys"], "label": "first copy"}, token=token)
        st = _call(url, "GET", "/state", token=token)
        seeded = True
    else:
        h["elements"] = copy.deepcopy(st["elements"])
        if st["storeys"]:
            h["storeys"] = copy.deepcopy(st["storeys"])
        seeded = False
    h["next"] = max(h["next"] if seeded else 1, j["index"] * ID_RANGE + 1)
    M.save(d, h)
    from app.review import store as RS

    if not st.get("review"):
        mine = review_items(d)
        if mine:
            _call(url, "POST", "/push", {"uid": j["uid"], "base": st["rev"], "elements": {}, "storeys": None, "review": mine, "label": "first review copy"}, token=token)
            st = _call(url, "GET", "/state", token=token)
    else:
        apply_review(d, st["review"], True)
    R = RS.header(d)
    R["next"] = max(int(R.get("next") or 1), j["index"] * ID_RANGE + 1)
    RS.save(d, R)
    d.set_header(HEADER, {"url": url.rstrip("/"), "user": user, "uid": j["uid"], "rev": st["rev"], **({"cert": cert} if cert else {})})
    return {"url": url, "user": user, "rev": st["rev"], "elements": len(st["elements"]), "seeded": seeded}


def leave(d) -> dict:
    t = link(d)
    if not t:
        return {"linked": False}
    try:
        _call(t["url"], "POST", "/release", {"uid": t["uid"], "ids": []})
    except TeamError:
        pass
    d.set_header(HEADER, None)
    return {"linked": False}


def status(d) -> dict:
    t = link(d)
    if not t:
        return {"linked": False}
    st = _call(t["url"], "GET", "/state")
    mine = sorted(i for i, u in st["reservations"].items() if u == t["uid"])
    others = {i: st["users"].get(u, {}).get("name", "?") for i, u in st["reservations"].items() if u != t["uid"]}
    return {"linked": True, "url": t["url"], "user": t["user"], "rev": st["rev"], "local_rev": t.get("rev", 0), "users": [u["name"] for u in st["users"].values()],
            "mine": mine, "others": others}


def snapshot(d):
    if not link(d) or getattr(_local, "pulling", False):
        return None
    from app.building import model as M

    h = M.header(d)
    return {"elements": copy.deepcopy(h["elements"]), "storeys": copy.deepcopy(h["storeys"])}


def after_edit(d, before, h: dict, label: str) -> None:
    if before is None:
        return
    t = link(d)
    changed = {}
    for i, e in h["elements"].items():
        if before["elements"].get(i) != e:
            changed[i] = e
    for i in before["elements"]:
        if i not in h["elements"]:
            changed[i] = None
    storeys = h["storeys"] if h["storeys"] != before["storeys"] else None
    if not changed and storeys is None:
        return
    _call(t["url"], "POST", "/push", {"uid": t["uid"], "base": t.get("rev", 0), "elements": changed, "storeys": storeys, "label": label})


def review_items(d) -> dict:
    from app.bim import store as B
    from app.review import store as RS

    R = RS.header(d)
    out = {"mark:" + m["id"]: m for m in R["marks"]}
    out.update({"punch:" + p["id"]: p for p in R["punch"]})
    out.update({"set:" + sid: s for sid, s in R["sets"].items()})
    if B.is_bim(d):
        for t in (B.header(d).get("bcf") or {}).get("topics") or []:
            out["topic:" + t["guid"]] = t
    return out


def review_snapshot(d):
    if not link(d) or getattr(_local, "pulling", False):
        return None
    return copy.deepcopy(review_items(d))


def review_after(d, before, label: str) -> None:
    if before is None:
        return
    t = link(d)
    now = review_items(d)
    changed = {k: v for k, v in now.items() if before.get(k) != v}
    changed.update({k: None for k in before if k not in now})
    if not changed:
        return
    _call(t["url"], "POST", "/push", {"uid": t["uid"], "base": t.get("rev", 0), "elements": {}, "storeys": None, "review": changed, "label": label})


def apply_review(d, items: dict, whole: bool = False) -> int:
    from app.bim import store as B
    from app.review import store as RS

    if not items and not whole:
        return 0
    R = RS.header(d)
    h = B.header(d) if (B.is_bim(d) or any(k.startswith("topic:") for k in items)) else None
    if h is not None and not h.get("bcf"):
        h["bcf"] = {"path": "", "version": "3.0", "topics": []}
    lists = {"mark": (R["marks"], "id"), "punch": (R["punch"], "id")}
    if whole:
        R["marks"][:] = [v for k, v in items.items() if k.startswith("mark:") and v]
        R["punch"][:] = [v for k, v in items.items() if k.startswith("punch:") and v]
        R["sets"] = {k[4:]: copy.deepcopy(v) for k, v in items.items() if k.startswith("set:") and v}
        R["order"] = [sid for sid in R["order"] if sid in R["sets"]] + [sid for sid in R["sets"] if sid not in R["order"]]
        if h is not None:
            h["bcf"]["topics"] = [v for k, v in items.items() if k.startswith("topic:") and v]
    else:
        for key, v in items.items():
            kind, _, oid = key.partition(":")
            if kind == "set":
                if v is None:
                    R["sets"].pop(oid, None)
                    R["order"] = [x for x in R["order"] if x != oid]
                else:
                    local = (R["sets"].get(oid) or {}).get("path")
                    R["sets"][oid] = copy.deepcopy(v)
                    if local and os.path.isfile(local) and not os.path.isfile(v.get("path") or ""):
                        R["sets"][oid]["path"] = local
                    if oid not in R["order"]:
                        R["order"].append(oid)
                continue
            if kind == "topic":
                if h is None:
                    continue
                rows, idk = h["bcf"]["topics"], "guid"
            elif kind in lists:
                rows, idk = lists[kind]
            else:
                continue
            at = next((i for i, x in enumerate(rows) if x.get(idk) == oid), None)
            if v is None:
                if at is not None:
                    rows.pop(at)
            elif at is None:
                rows.append(copy.deepcopy(v))
            else:
                rows[at] = copy.deepcopy(v)
    RS.save(d, R)
    if h is not None:
        B.save(d, h)
    return len(items)


def reserve(d, ids: list, on: bool) -> dict:
    t = link(d)
    if not t:
        raise TeamError("This project is not shared.", 400)
    return _call(t["url"], "POST", "/reserve" if on else "/release", {"uid": t["uid"], "ids": [str(i) for i in ids]})


def pull(doc, wait: float = 0.0) -> dict:
    from app.building import model as M

    d = doc.drawing
    t = link(d)
    if not t:
        return {"linked": False}
    got = _call(t["url"], "GET", "/events?since=%d&wait=%s" % (int(t.get("rev", 0)), float(wait)), timeout=TIMEOUT + wait)
    theirs = [e for e in got["events"] if e["uid"] != t["uid"] and e["kind"] == "edit"]
    applied = 0
    with doc.lock:
        _local.pulling = True
        try:
            with doc.transaction("TEAMSYNC", undoable=False):
                h = M.ensure(d)
                rv, whole = {}, False
                if not got.get("complete", True):
                    st = _call(t["url"], "GET", "/state")
                    h["elements"] = copy.deepcopy(st["elements"])
                    if st["storeys"]:
                        h["storeys"] = copy.deepcopy(st["storeys"])
                    applied = len(st["elements"])
                    rv, whole = st.get("review") or {}, True
                else:
                    for ev in theirs:
                        for i, e in (ev.get("elements") or {}).items():
                            if e is None:
                                h["elements"].pop(i, None)
                            else:
                                h["elements"][i] = e
                            applied += 1
                        if ev.get("storeys"):
                            h["storeys"] = ev["storeys"]
                        rv.update(ev.get("review") or {})
                M.save(d, h)
                applied += apply_review(d, rv, whole)
                nt = dict(t)
                nt["rev"] = got["rev"]
                d.set_header(HEADER, nt)
        finally:
            _local.pulling = False
    return {"linked": True, "rev": got["rev"], "applied": applied, "from": sorted({e["user"] for e in theirs})}
