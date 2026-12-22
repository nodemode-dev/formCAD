import base64
import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx

FORMATS = ("images-edit", "json")
TIMEOUT = 180.0
MAX_IMAGE = 24 << 20
LOCAL = ("localhost", "127.0.0.1", "::1")


class VisualizerError(RuntimeError):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _file() -> Path:
    from app.core import config

    d = Path(str(config.data_dir()))
    d.mkdir(parents=True, exist_ok=True)
    return d / "visualizer.json"


def _secret(url: str) -> str:
    return "visualizer-" + hashlib.sha256(url.rstrip("/").encode()).hexdigest()[:16]


def settings() -> dict:
    from app.services import secrets

    try:
        s = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        s = {}
    s = {k: s.get(k, "") for k in ("url", "model", "format", "size")}
    s["format"] = s["format"] or "images-edit"
    s["has_key"] = bool(s["url"] and secrets.summary(_secret(s["url"]))[0])
    return s


def _check_url(url: str) -> str:
    u = urlparse(url.strip())
    if u.scheme not in ("https", "http") or not u.netloc:
        raise VisualizerError("Give the provider's full address, starting with https://.")
    if u.scheme == "http" and (u.hostname or "") not in LOCAL:
        raise VisualizerError("Plain http is only allowed for a server on this computer; use https.")
    return url.strip().rstrip("/")


def configure(raw: dict) -> dict:
    from app.services import secrets

    url = _check_url(str(raw.get("url") or ""))
    fmt = str(raw.get("format") or "images-edit")
    if fmt not in FORMATS:
        raise VisualizerError("The request format is images-edit or json.")
    s = {"url": url, "model": str(raw.get("model") or "")[:120], "format": fmt, "size": str(raw.get("size") or "")[:20]}
    _file().write_text(json.dumps(s), encoding="utf-8")
    key = str(raw.get("key") or "")
    if key:
        secrets.put(_secret(url), key)
    return settings()


def forget_key() -> dict:
    from app.services import secrets

    s = settings()
    if s["url"]:
        secrets.delete(_secret(s["url"]))
    return settings()


def _image_of(payload) -> bytes:
    if isinstance(payload, dict):
        rows = payload.get("data")
        if isinstance(rows, list) and rows:
            payload = rows[0]
        for k in ("b64_json", "image", "b64", "base64"):
            v = payload.get(k) if isinstance(payload, dict) else None
            if isinstance(v, str) and v:
                if v.startswith("data:"):
                    v = v.split(",", 1)[-1]
                try:
                    return base64.b64decode(v, validate=False)
                except ValueError:
                    break
        u = payload.get("url") if isinstance(payload, dict) else None
        if isinstance(u, str) and u.startswith("https://"):
            r = httpx.get(u, timeout=TIMEOUT, trust_env=False, follow_redirects=True)
            if r.status_code == 200 and len(r.content) <= MAX_IMAGE:
                return r.content
    raise VisualizerError("The provider's answer held no image.", 502)


def render(png: bytes, prompt: str) -> bytes:
    from app.services import secrets

    s = settings()
    if not s["url"]:
        raise VisualizerError("Set up a provider first: its address, model and key.", 409)
    if not prompt.strip():
        raise VisualizerError("Describe the look you want.")
    if not png.startswith(b"\x89PNG") or len(png) > MAX_IMAGE:
        raise VisualizerError("The view picture is not a PNG of at most 24 MB.")
    key = secrets.get(_secret(s["url"])) or ""
    head = {"Authorization": "Bearer " + key} if key else {}
    try:
        if s["format"] == "images-edit":
            data = {"prompt": prompt[:4000]}
            if s["model"]:
                data["model"] = s["model"]
            if s["size"]:
                data["size"] = s["size"]
            r = httpx.post(s["url"], data=data, files={"image": ("view.png", png, "image/png")}, headers=head, timeout=TIMEOUT, trust_env=False, follow_redirects=False)
        else:
            body = {"prompt": prompt[:4000], "image": "data:image/png;base64," + base64.b64encode(png).decode()}
            if s["model"]:
                body["model"] = s["model"]
            if s["size"]:
                body["size"] = s["size"]
            r = httpx.post(s["url"], json=body, headers=head, timeout=TIMEOUT, trust_env=False, follow_redirects=False)
    except httpx.HTTPError as err:
        raise VisualizerError("The provider at %s cannot be reached: %s" % (urlparse(s["url"]).netloc, err.__class__.__name__), 503)
    if r.status_code in (401, 403):
        raise VisualizerError("The provider refused the key (%d)." % r.status_code, 401)
    if r.status_code >= 400:
        raise VisualizerError("The provider answered %d: %s" % (r.status_code, r.text[:200]), 502)
    if r.headers.get("content-type", "").startswith("image/"):
        return r.content
    try:
        return _image_of(r.json())
    except ValueError:
        raise VisualizerError("The provider's answer was not JSON or an image.", 502)
