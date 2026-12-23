import base64
import json
import zlib

import numpy as np

STEP = 0.01


def _zip(b: bytes) -> str:
    return base64.b64encode(zlib.compress(b, 1)).decode("ascii")


def _unzip(s: str) -> bytes:
    return zlib.decompress(base64.b64decode(s))


def points(v) -> str:
    v = np.asarray(v, float).reshape(-1, 3)
    if not len(v):
        return "p0|0|0,0,0|"
    o = np.floor(v.min(axis=0))
    q = np.round((v - o) / STEP)
    wide = bool(q.max() > 2_000_000_000)
    q = q.astype("<i8" if wide else "<i4")
    d = np.diff(q, axis=0, prepend=np.zeros((1, 3), q.dtype))
    return "%s|%d|%s|%s" % ("p8" if wide else "p4", len(v), ",".join(repr(float(c)) for c in o), _zip(d.T.tobytes()))


def unpoints(s: str) -> np.ndarray:
    kind, n, o, body = s.split("|", 3)
    n = int(n)
    if not n:
        return np.zeros((0, 3))
    d = np.frombuffer(_unzip(body), "<i8" if kind == "p8" else "<i4").reshape(3, n).T
    return np.cumsum(d, axis=0, dtype=np.int64) * STEP + np.array([float(c) for c in o.split(",")])


def faces(t, of: str = "") -> str:
    """`of` is the packed corners the faces belong to: its mark makes both values change together, so two people's edits never mix."""
    t = np.asarray(t, np.int64).reshape(-1, 3)
    return "t4.%08x|%d|%s" % (zlib.crc32(of.encode("ascii")), len(t), _zip(t.astype("<i4").T.tobytes()))


def unfaces(s: str) -> np.ndarray:
    _, n, body = s.split("|", 2)
    return np.frombuffer(_unzip(body), "<i4").reshape(3, int(n)).T.astype(np.int64)


def count(s: str) -> int:
    return int(s.split("|", 2)[1])


def rows(x) -> str:
    return _zip(json.dumps(x, separators=(",", ":")).encode("utf-8"))


def unrows(s: str):
    return json.loads(_unzip(s))
