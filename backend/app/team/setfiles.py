import hashlib
import os
import re
import secrets

from app.review import pages as P
from app.team import live, wire
from app.team.wire import TeamError

MOST = 32 * 1024 * 1024
SHA = re.compile(r"[0-9a-f]{64}\Z")


def folder() -> str:
    from app.core import config

    d = os.path.join(str(config.data_dir()), "team", "sheets")
    os.makedirs(d, exist_ok=True)
    return d


def _wire_name(sha: str) -> str:
    return "files/%s.bin" % sha


def send(doc, path: str) -> dict:
    s = live.need(doc)
    if s.role != "editor":
        raise TeamError("You joined as a viewer and cannot send files.", 403)
    if P.kind_of(path) != "pdf":
        raise TeamError("Only a PDF set can be sent through the team server.", 400)
    size = os.path.getsize(path)
    if size > MOST:
        raise TeamError("The PDF has %d MB; the team server takes sheets up to %d MB. Give the others the file another way." % (math_up(size), MOST // 1048576), 413)
    with open(path, "rb") as fh:
        data = fh.read(MOST + 1)
    if not data[:1024].lstrip().startswith(b"%PDF-") or len(data) > MOST:
        raise TeamError("The file is not a proper PDF.", 400)
    sha = hashlib.sha256(data).hexdigest()
    if wire.request(s.url, "POST", "/live/blobs/have", [_wire_name(sha)])["missing"]:
        wire.request(s.url, "PUT", "/live/blobs/" + _wire_name(sha), raw=data, timeout=300.0)
    return {"sha": sha, "bytes": size}


def math_up(size: int) -> int:
    return -(-size // 1048576)


def fetch(doc, sha: str, pages: int) -> str:
    if not isinstance(sha, str) or not SHA.match(sha):
        raise TeamError("The project does not say which file this is.", 400)
    path = os.path.join(folder(), sha + ".pdf")
    if os.path.isfile(path):
        with open(path, "rb") as fh:
            if hashlib.sha256(fh.read()).hexdigest() == sha:
                return path
    s = live.need(doc)
    data = wire.request(s.url, "GET", "/live/blobs/" + _wire_name(sha), binary=True, timeout=300.0)
    if len(data) > MOST or hashlib.sha256(data).hexdigest() != sha or not data[:1024].lstrip().startswith(b"%PDF-"):
        raise TeamError("The file arrived damaged and was not used.", 502)
    tmp = "%s.%s.part" % (path, secrets.token_hex(4))
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    if len(P.describe(path)["pages"]) != pages:
        os.unlink(path)
        raise TeamError("The file from the team server does not have the sheets of this set.", 409)
    return path
