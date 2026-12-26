import hashlib
import json
import threading
from urllib.parse import urlsplit

import httpx

TIMEOUT = 10.0
_pins: dict = {}
_open: dict = {}
_lock = threading.Lock()


class TeamError(RuntimeError):
    def __init__(self, message: str, status: int = 502, detail=None):
        super().__init__(message)
        self.status = status
        self.detail = detail


def clean(url: str) -> str:
    url = str(url or "").strip().rstrip("/")
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.query or u.fragment or u.path:
        raise TeamError("The team server address looks like https://192.168.1.20:8295, with nothing after the port.", 400)
    if u.scheme == "http" and u.hostname not in ("127.0.0.1", "::1", "localhost"):
        raise TeamError("A team server on another computer is joined over https with its fingerprint, so the project and the token are encrypted on the network.", 400)
    return url


def know(url: str, pem: str) -> None:
    _pins[url] = pem


def pinned(url: str) -> str:
    return _pins.get(url, "")


def pin(url: str, fingerprint: str) -> str:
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
    _pins[url] = pem
    return pem


def verify(url: str):
    if not url.startswith("https://"):
        return True
    if url not in _pins:
        servers()
    pem = _pins.get(url)
    if not pem:
        raise TeamError("The team server's certificate is not known on this computer; join again with the fingerprint the host gave you.", 401)
    from app.team import tls

    return tls.context(pem)


def _name(kind: str, url: str) -> str:
    return "team-%s%s" % (kind, hashlib.sha256(url.encode()).hexdigest()[:16])


def _servers_file():
    from app.core import config

    return config.data_dir() / "team" / "servers.json"


def servers() -> list:
    try:
        rows = json.loads(_servers_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("url"), str)] if isinstance(rows, list) else []
    for r in rows:
        if r.get("cert") and r["url"] not in _pins:
            _pins[r["url"]] = r["cert"]
    return rows


def _remember(row: dict, moved: list) -> None:
    from app.doc import container

    rows = [row] + [{**r, "was": [x for x in r.get("was") or [] if x != row["url"]]} for r in servers() if r["url"] not in (row["url"], *moved)]
    path = _servers_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    container.atomic_write(str(path), json.dumps(rows[:20]).encode("utf-8"), 0o600)


def token(url: str) -> str:
    from app.services import secrets

    got = secrets.get(_name("", url))
    if not got:
        raise TeamError("The project token for %s is not stored on this computer; join again." % url, 401)
    return got


def person(url: str) -> dict:
    from app.services import secrets

    raw = secrets.get(_name("member-", url))
    try:
        got = json.loads(raw) if raw else {}
    except ValueError:
        got = {}
    return got if isinstance(got, dict) else {}


def headers(url: str) -> dict:
    who = person(url)
    return {"Authorization": "Bearer " + token(url), "X-Team-Member": "%s:%s" % (who.get("uid", ""), who.get("key", ""))}


def _client(url: str) -> httpx.Client:
    if url.startswith("https://") and url not in _pins:
        servers()
    pem = _pins.get(url, "")
    with _lock:
        got = _open.get(url)
        if got is None or got[0] != pem:
            if got is not None:
                got[1].close()
            got = _open[url] = (pem, httpx.Client(trust_env=False, verify=verify(url), follow_redirects=False))
        return got[1]


def request(url: str, method: str, path: str, body=None, raw: bytes | None = None, gzipped: bool = False, binary: bool = False, whole: bool = False, timeout: float = TIMEOUT, heads: dict | None = None):
    h = dict(heads if heads is not None else headers(url))
    if gzipped:
        h["Content-Encoding"] = "gzip"
    if body is not None:
        raw = json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        h["Content-Type"] = "application/json"
    try:
        r = _client(url).request(method, url + path, content=raw, headers=h, timeout=httpx.Timeout(timeout, connect=6.0))
    except httpx.HTTPError as err:
        raise TeamError("The team server at %s cannot be reached: %s" % (url, err.__class__.__name__), 503)
    if r.status_code >= 400:
        try:
            det = r.json().get("detail")
        except (ValueError, AttributeError):
            det = ""
        msg = det.get("message") if isinstance(det, dict) else str(det)
        raise TeamError(msg or "The team server refused (%d)." % r.status_code, r.status_code, det)
    if whole:
        return r
    return r.content if binary else r.json()


def current(url: str) -> str:
    """Where a server is reached now: the host's computer may have got another address since."""
    for r in servers():
        if url in (r.get("was") or []):
            return r["url"]
    return url


def _known_before(url: str, cert: str | None) -> list:
    return [r["url"] for r in servers() if cert and r.get("cert") == cert and r["url"] != url]


def _pin_known(url: str) -> str:
    """The same server at another address shows the certificate this computer trusts already, so nobody has to type its fingerprint again."""
    from app.team import tls

    u = urlsplit(url)
    trusted = {r["cert"] for r in servers() if r.get("cert")}
    if trusted:
        try:
            pem = tls.fetch(u.hostname or "", u.port or 443)
        except OSError as err:
            raise TeamError("The team server at %s cannot be reached: %s" % (url, err.__class__.__name__), 503)
        if pem in trusted:
            _pins[url] = pem
            return pem
    return pin(url, "")


def enter(url: str, tok: str, user: str, fingerprint: str = "") -> dict:
    from app.services import secrets
    from app.team import invite

    try:
        asked = invite.read(url)
    except ValueError as err:
        raise TeamError(str(err), 400)
    if asked is not None:
        url, tok, fingerprint = asked["url"], asked["token"], asked["fingerprint"]
    url = clean(url)
    user = str(user or "").strip()
    if not user:
        raise TeamError("Give your name, so the others see who you are.", 400)
    cert = None
    if url.startswith("https://"):
        servers()
        cert = pin(url, fingerprint) if fingerprint.strip() else _pins.get(url) or _pin_known(url)
    before = _known_before(url, cert)
    known = person(url)
    if not known:
        known = next((p for p in map(person, before) if p.get("uid")), {})
    tok = str(tok or "").strip()
    if not tok:
        for place in [*before, url]:
            try:
                tok = token(place)
                break
            except TeamError:
                if place == url:
                    raise
    got = request(url, "POST", "/live/join", {"user": user, "uid": known.get("uid", ""), "key": known.get("key", "")}, heads={"Authorization": "Bearer " + tok})
    secrets.put(_name("", url), tok)
    secrets.put(_name("member-", url), json.dumps({"uid": got["uid"], "key": got["key"], "name": got["name"]}))
    moved = [x for x in before if person(x).get("uid") == got["uid"]]
    was = [x for r in servers() if r["url"] in (url, *moved) for x in [*(r.get("was") or []), r["url"]] if x != url]
    _remember({"url": url, "user": got["name"], "role": got["role"], "was": list(dict.fromkeys(was))[-20:], **({"cert": cert} if cert else {})}, moved)
    return {"url": url, "uid": got["uid"], "name": got["name"], "color": got["color"], "role": got["role"], **({"cert": cert} if cert else {})}
