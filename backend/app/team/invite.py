"""One line of text that holds everything another computer needs to join: address, fingerprint and token."""
import base64
import json
import socket

PREFIX = "formcad-team:"
MAX = 2000


def make(url: str, fingerprint: str, token: str, project: str) -> str:
    text = json.dumps({"u": url, "f": fingerprint, "t": token, "p": project}, separators=(",", ":"))
    return PREFIX + base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def read(text: str) -> dict | None:
    """None where the text is no invitation; ValueError where it is one that got damaged on the way."""
    text = "".join(str(text or "").split())
    if not text.lower().startswith(PREFIX):
        return None
    body = text[len(PREFIX):]
    try:
        if len(body) > MAX:
            raise ValueError
        got = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        out = {"url": got["u"], "fingerprint": got["f"], "token": got["t"], "project": got["p"]}
        if not all(isinstance(v, str) for v in out.values()):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise ValueError("This invitation is not complete. Copy all of it, from formcad-team: to the end.")
    return out


def addresses() -> list:
    """This computer's own addresses on its networks, the one that other computers most likely reach first."""
    found = []
    for family, probe in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        try:
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))
                found.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        found += [a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None) if a[0] in (socket.AF_INET, socket.AF_INET6)]
    except OSError:
        pass
    found += _interfaces()
    return [a for a in dict.fromkeys(found) if not a.startswith(("127.", "169.254.", "fe80", "::1", "0.")) and "%" not in a]


def _interfaces() -> list:
    try:
        import fcntl
        import struct

        out = []
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            for _i, name in socket.if_nameindex():
                try:
                    row = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", name.encode()[:15]))
                    out.append(socket.inet_ntoa(row[20:24]))
                except OSError:
                    continue
        return out
    except (ImportError, OSError, AttributeError):
        return []
