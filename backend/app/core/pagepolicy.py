"""The content security policy of the engine's page: it runs its own scripts and talks to this engine, nothing else."""

import base64
import hashlib
import re

INLINE = re.compile(r"<script(?![^>]*\bsrc\b)[^>]*>(.*?)</script>", re.S | re.I)
HOST = re.compile(r"(?:[a-z0-9.-]+|\[[0-9a-f:]+\])(?::\d{1,5})?", re.I)
SHELL = "ipc: http://ipc.localhost"


def _hashes(html: str) -> str:
    return " ".join("'sha256-%s'" % base64.b64encode(hashlib.sha256(m.encode("utf-8")).digest()).decode() for m in INLINE.findall(html))


def policy(html: str, host: str) -> str:
    sockets = "ws://%s wss://%s" % (host, host) if HOST.fullmatch(host or "") else ""
    return "; ".join([
        "default-src 'none'",
        ("script-src 'self' " + _hashes(html)).strip(),
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' blob: data:",
        "font-src 'self' data:",
        "media-src 'self' blob:",
        "worker-src 'self'",
        ("connect-src 'self' blob: data: %s %s" % (SHELL, sockets)).strip(),
        "manifest-src 'self'",
        "base-uri 'none'",
        "form-action 'none'",
        "frame-ancestors 'none'",
    ])
