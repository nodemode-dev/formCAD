import copy
import hashlib
import json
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


def link(d) -> dict | None:
    t = d.header.get(HEADER)
    return t if isinstance(t, dict) and t.get("url") and t.get("uid") else None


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
        r = httpx.request(method, url.rstrip("/") + path, json=body, headers={"Authorization": "Bearer " + tok}, timeout=timeout, trust_env=False)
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


def join(d, url: str, token: str, user: str) -> dict:
    from app.building import model as M
    from app.services import secrets

    if not url.startswith(("http://", "https://")):
        raise TeamError("The team server address starts with http:// or https://.", 400)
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
    d.set_header(HEADER, {"url": url.rstrip("/"), "user": user, "uid": j["uid"], "rev": st["rev"]})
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
    out = _call(t["url"], "POST", "/push", {"uid": t["uid"], "base": t.get("rev", 0), "elements": changed, "storeys": storeys, "label": label})
    t = dict(t)
    t["rev"] = out["rev"]
    d.set_header(HEADER, t)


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
                if not got.get("complete", True):
                    st = _call(t["url"], "GET", "/state")
                    h["elements"] = copy.deepcopy(st["elements"])
                    if st["storeys"]:
                        h["storeys"] = copy.deepcopy(st["storeys"])
                    applied = len(st["elements"])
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
                M.save(d, h)
                nt = dict(t)
                nt["rev"] = got["rev"]
                d.set_header(HEADER, nt)
        finally:
            _local.pulling = False
    return {"linked": True, "rev": got["rev"], "applied": applied, "from": sorted({e["user"] for e in theirs})}
