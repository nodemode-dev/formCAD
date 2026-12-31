"""Whether a newer FormCAD is out. The window asks, at the start only when the person turned that on; the reading route never goes online."""
import json
import re
import threading

from app.core import config

REPOSITORY = "https://github.com/nodemode-dev/formCAD"
CARD = REPOSITORY + "/releases/latest/download/form-app.json"
NUMBER = re.compile(r"(\d{1,6})\.(\d{1,6})\.(\d{1,6})")
MOST = 1 << 20
AWAY = "GitHub could not be reached, so FormCAD does not know whether there is a newer version. Try again later."
STRANGE = "The answer from GitHub could not be read. Try again later."

_lock = threading.Lock()
_last = {"latest": ""}


class UpdateError(RuntimeError):
    pass


def _order(version: str) -> tuple:
    found = NUMBER.fullmatch(version)
    return tuple(int(n) for n in found.groups()) if found else ()


def _get(url: str) -> bytes:
    import httpx

    with httpx.Client(timeout=15.0, follow_redirects=True) as client, client.stream("GET", url) as answer:
        answer.raise_for_status()
        if answer.url.scheme != "https":
            raise ValueError
        got = b""
        for part in answer.iter_bytes():
            got += part
            if len(got) > MOST:
                raise ValueError
    return got


def _version(card: bytes) -> str:
    try:
        said = json.loads(card)
        if said["format"] == "form-app" and said["id"] == "formcad" and _order(str(said["version"])):
            return str(said["version"])
    except (ValueError, KeyError, TypeError):
        pass
    raise UpdateError(STRANGE)


def state() -> dict:
    latest = _last["latest"]
    newer = bool(latest) and _order(latest) > _order(config.VERSION)
    return {"have": config.VERSION, "latest": latest, "newer": newer, "page": "%s/releases/tag/v%s" % (REPOSITORY, latest) if latest else REPOSITORY + "/releases"}


def check() -> dict:
    import httpx

    with _lock:
        try:
            card = _get(CARD)
        except (httpx.HTTPError, OSError, ValueError) as err:
            raise UpdateError(AWAY) from err
        _last["latest"] = _version(card)
    return state()
