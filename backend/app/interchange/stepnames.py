"""Letters such as o with dots or a crossed O in the names of a STEP file: the kernel writes each byte of them as a letter of its own."""

import os
import re
import tempfile

# The kernel breaks a long name over several lines, also inside a letter. No name goes past the end of an entry, so an odd quote mark spoils one entry at most.
_LINE = rb"|''|(?<!;)(?<!;\r)\n)*"
TEXT = re.compile(rb"(?<!')'(?:[^'\n\x80-\xff]" + _LINE + rb"[\x80-\xff](?:[^'\n]" + _LINE + rb"'")


def whole(name: str) -> str:
    """A name whose letters were taken apart into bytes, once or twice, put together again; any other name as it is."""
    for _turn in range(2):
        if not name or name.isascii():
            break
        try:
            name = name.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            break
    return name


def coded(name: str) -> str:
    """The name in plain ASCII, as ISO 10303-21 writes other letters."""
    out, run = [], []
    for c in name + "\0":
        if ord(c) > 126:
            run.append(c)
            continue
        if run:
            word = "".join(run)
            wide = any(ord(x) > 0xFFFF for x in run)
            out.append("\\X%d\\%s\\X0\\" % (4 if wide else 2, word.encode("utf-32-be" if wide else "utf-16-be").hex().upper()))
            run = []
        out.append(c)
    return "".join(out[:-1])


def _one(m) -> bytes:
    raw = m.group(0)
    try:
        return coded(whole(raw.replace(b"\r", b"").replace(b"\n", b"").decode("utf-8"))).encode("ascii")
    except UnicodeError:
        return raw


def mend(path: str) -> bool:
    """Writes the names of a STEP file so that every program reads them. The file is replaced only when something changed."""
    with open(path, "rb") as fh:
        text = fh.read()
    if text.isascii():
        return False
    new = TEXT.sub(_one, text)
    if new == text:
        return False
    fd, at = tempfile.mkstemp(prefix=".step", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(new)
        os.chmod(at, os.stat(path).st_mode)
        os.replace(at, path)
    except BaseException:
        if os.path.exists(at):
            os.unlink(at)
        raise
    return True
