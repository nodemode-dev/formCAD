import json
import os
import time
from pathlib import Path
from typing import Callable

CONNECT_TIMEOUT = 15.0
READ_TIMEOUT = 60.0
CHUNK = 1 << 20
STALLS = 3


class Refused(OSError):
    pass


class _Restart(Exception):
    pass


def _meta(partial: Path) -> Path:
    return partial.with_name(partial.name + ".json")


def discard(partial: Path) -> None:
    for path in (partial, _meta(partial)):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _resume_state(url: str, partial: Path) -> tuple[int, str]:
    try:
        meta = json.loads(_meta(partial).read_text(encoding="utf-8"))
        size = partial.stat().st_size
    except (OSError, ValueError):
        discard(partial)
        return 0, ""
    if meta.get("url") != url or not size:
        discard(partial)
        return 0, ""
    return size, str(meta.get("validator") or "")


def _validator(headers) -> str:
    tag = headers.get("etag") or ""
    if tag and not tag.startswith("W/"):
        return tag
    return headers.get("last-modified") or ""


def _total(response, have: int) -> int:
    if response.status_code == 206:
        whole = (response.headers.get("content-range") or "").rpartition("/")[2]
        return int(whole) if whole.isdigit() else 0
    return int(response.headers.get("content-length") or 0)


def _attempt(client, url: str, partial: Path, cap: int, progress, too_large: str) -> int:
    have, validator = _resume_state(url, partial)
    headers = {"Accept-Encoding": "identity"}
    if have:
        headers["Range"] = "bytes=%d-" % have
        if validator:
            headers["If-Range"] = validator
    with client.stream("GET", url, headers=headers) as response:
        if response.status_code == 416:
            discard(partial)
            raise _Restart()
        response.raise_for_status()
        if response.status_code == 206:
            start = (response.headers.get("content-range") or "").partition(" ")[2].partition("-")[0]
            if not have or start != str(have):
                discard(partial)
                raise _Restart()
        else:
            have = 0
        total = _total(response, have)
        if total and total > cap:
            raise Refused(too_large)
        partial.parent.mkdir(parents=True, exist_ok=True)
        _meta(partial).write_text(json.dumps({"url": url, "validator": _validator(response.headers), "total": total}), encoding="utf-8")
        done = have
        if progress is not None and done:
            progress(done, total)
        mark = done + CHUNK
        with partial.open("ab" if have else "wb") as handle:
            for chunk in response.iter_raw():
                handle.write(chunk)
                done += len(chunk)
                if done > cap:
                    raise Refused(too_large)
                if progress is not None and (done >= mark or done == total):
                    progress(done, total)
                    mark = done + CHUNK
        if total and done != total:
            if done > total:
                discard(partial)
                raise _Restart()
            raise OSError("the download ended after %d of %d bytes" % (done, total))
        return done


def download(url: str, target: Path, cap: int, progress: Callable[[int, int], None] | None = None,
             too_large: str = "", partial: Path | None = None) -> int:
    import httpx

    partial = partial or target.with_name(target.name + ".part")
    too_large = too_large or "the download is larger than %d MB" % (cap >> 20)
    stalls, restarts = 0, 0
    last = partial.stat().st_size if partial.exists() else 0
    timeout = httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT)
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout) as client:
            while True:
                try:
                    size = _attempt(client, url, partial, cap, progress, too_large)
                    break
                except _Restart:
                    restarts += 1
                    if restarts > STALLS:
                        raise OSError("the server sent the download in pieces that do not fit together")
                except (httpx.TransportError, OSError) as err:
                    if isinstance(err, Refused):
                        raise
                    now = partial.stat().st_size if partial.exists() else 0
                    stalls = 0 if now > last else stalls + 1
                    last = now
                    if stalls >= STALLS:
                        raise OSError(str(err) or type(err).__name__)
                    time.sleep(min(4.0, 0.5 * (1 << stalls)))
    except httpx.HTTPStatusError as err:
        if err.response.status_code < 500:
            discard(partial)
        raise
    except Refused:
        discard(partial)
        raise
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(partial, target)
    discard(partial)
    return size
