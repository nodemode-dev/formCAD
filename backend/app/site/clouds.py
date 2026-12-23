import json
import math
import os
import struct
import xml.etree.ElementTree as ET

import numpy as np

from app.site.tin import SiteError

MAX_CLOUD = 30_000_000
ROOT_GRID = 128
LEVELS = 12
LEAF = 20_000
LAZ_CHUNK = 1_000_000


def _las_head(b: bytes) -> dict:
    if b[:4] != b"LASF" or len(b) < 227:
        raise SiteError("Not a LAS file.")
    h = {"minor": b[25], "head": struct.unpack_from("<H", b, 94)[0], "data": struct.unpack_from("<I", b, 96)[0], "vlrs": struct.unpack_from("<I", b, 100)[0], "format": b[104] & 0x3F, "packed": bool(b[104] & 0xC0), "size": struct.unpack_from("<H", b, 105)[0], "n": struct.unpack_from("<I", b, 107)[0]}
    if h["minor"] >= 4 and len(b) >= 255:
        h["n"] = struct.unpack_from("<Q", b, 247)[0] or h["n"]
    h["scale"], h["offset"] = np.array(struct.unpack_from("<3d", b, 131)), np.array(struct.unpack_from("<3d", b, 155))
    if h["format"] > 10 or h["size"] < 20 or not np.isfinite(h["scale"]).all() or not np.isfinite(h["offset"]).all():
        raise SiteError("The LAS file is damaged or uses an unknown point format.")
    return h


def read_las(path: str) -> np.ndarray:
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        h = _las_head(fh.read(375))
        if h["packed"] or path.lower().endswith(".laz"):
            return _read_laz(fh, h, size)
    n = h["n"]
    if h["data"] + n * h["size"] > size or n < 1:
        raise SiteError("The LAS file is cut short.")
    step = max(1, math.ceil(n / MAX_CLOUD))
    raw = np.memmap(path, np.uint8, "r", h["data"], (n, h["size"]))
    return _scaled(raw[::step, :12], h)


def _scaled(raw: np.ndarray, h: dict) -> np.ndarray:
    q = np.ascontiguousarray(raw).view("<i4").reshape(-1, 3)
    return (q * h["scale"] + h["offset"]) * 1000.0


def _read_laz(fh, h: dict, size: int) -> np.ndarray:
    try:
        import lazrs
    except ImportError:
        raise SiteError("This copy of FormCAD was built without the LAZ reader; save the cloud as LAS or E57.")
    fh.seek(h["head"])
    vlr = None
    for _ in range(min(h["vlrs"], 10000)):
        b = fh.read(54)
        if len(b) < 54:
            break
        user, rid, n = b[2:18].split(b"\0")[0], *struct.unpack_from("<HH", b, 18)
        body = fh.read(n)
        if user == b"laszip encoded" and rid == 22204:
            vlr = body
    if vlr is None or h["n"] < 1:
        raise SiteError("The LAZ file holds no packed points.")
    fh.seek(h["data"])
    step = max(1, math.ceil(h["n"] / MAX_CLOUD))
    out, at = [], 0
    try:
        d = lazrs.LasZipDecompressor(fh, vlr)
        while at < h["n"]:
            m = min(LAZ_CHUNK, h["n"] - at)
            buf = np.zeros(m * h["size"], np.uint8)
            d.decompress_many(buf)
            out.append(buf.reshape(m, h["size"])[(-at) % step::step, :12].copy())
            at += m
    except BaseException as err:
        if isinstance(err, (KeyboardInterrupt, SystemExit, MemoryError)):
            raise
        raise SiteError("The LAZ file is damaged or cut short.")
    return _scaled(np.vstack(out), h)


def _bits(buf: np.ndarray, bits: int, n: int) -> np.ndarray:
    if bits > 57:
        raise SiteError("The E57 file packs numbers in %d bits, which is not read." % bits)
    if (n * bits + 7) // 8 > len(buf):
        raise SiteError("The E57 file is cut short.")
    b = np.concatenate([buf, np.zeros(16, np.uint8)])
    out = np.empty(n, np.uint64)
    mask = np.uint64((1 << bits) - 1)
    for a in range(0, n, 2_000_000):
        i = np.arange(a, min(a + 2_000_000, n), dtype=np.int64) * bits
        k = i >> 3
        v = np.zeros(len(i), np.uint64)
        for j in range((bits + 7 + 7) // 8):
            v |= b[k + j].astype(np.uint64) << np.uint64(8 * j)
        out[a:a + len(i)] = (v >> (i & 7).astype(np.uint64)) & mask
    return out


def read_e57(path: str) -> np.ndarray:
    size = os.path.getsize(path)
    if size > 8 * 1024 ** 3:
        raise SiteError("An E57 file is at most 8 GB.")
    with open(path, "rb") as fh:
        head = fh.read(48)
    if head[:8] != b"ASTM-E57" or len(head) < 48:
        raise SiteError("Not an E57 file.")
    _, _, _, xml_at, xml_n, page = struct.unpack("<IIQQQQ", head[8:48])
    if page < 64 or page > 1 << 20 or size < page:
        raise SiteError("The E57 file is damaged.")
    pages = size // page
    data = np.memmap(path, np.uint8, "r", 0, (pages, page))

    def logical(at: int, n: int) -> np.ndarray:
        p, o = at // page, at % page
        q = -(-(o + n) // (page - 4)) + 1
        if at < 0 or p >= pages or n < 0:
            raise SiteError("The E57 file is cut short.")
        return np.asarray(data[p:p + q, :page - 4]).reshape(-1)[o:o + n]

    try:
        root = ET.fromstring(bytes(logical(xml_at, xml_n)))
    except ET.ParseError:
        raise SiteError("The E57 file is damaged: its description cannot be read.")
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    scans = root.find(ns + "data3D")
    total = sum(int((s.find(ns + "points").get("recordCount") or 0)) for s in scans if s.find(ns + "points") is not None) if scans is not None else 0
    if not total:
        raise SiteError("The E57 file holds no scans.")
    step = max(1, math.ceil(total / MAX_CLOUD))
    out = []
    for s in scans:
        v = s.find(ns + "points")
        if v is None or int(v.get("recordCount") or 0) < 1:
            continue
        p = _scan(v, ns, logical, page)
        p = p[::step]
        pose = s.find(ns + "pose")
        if pose is not None:
            g = lambda a, b, d: float((pose.find(ns + a).find(ns + b).text or d) if pose.find(ns + a) is not None and pose.find(ns + a).find(ns + b) is not None else d)
            w, x, y, z = g("rotation", "w", 1.0), g("rotation", "x", 0.0), g("rotation", "y", 0.0), g("rotation", "z", 0.0)
            R = np.array([[w * w + x * x - y * y - z * z, 2 * (x * y - w * z), 2 * (x * z + w * y)], [2 * (x * y + w * z), w * w + y * y - x * x - z * z, 2 * (y * z - w * x)], [2 * (x * z - w * y), 2 * (y * z + w * x), w * w + z * z - x * x - y * y]])
            p = p @ R.T + [g("translation", "x", 0.0), g("translation", "y", 0.0), g("translation", "z", 0.0)]
        out.append(p)
    if not out:
        raise SiteError("The E57 file holds no points with coordinates.")
    return np.vstack(out) * 1000.0


def _scan(v, ns: str, logical, page: int) -> np.ndarray:
    n = int(v.get("recordCount"))
    if n > 4_000_000_000:
        raise SiteError("The E57 file is damaged.")
    proto = v.find(ns + "prototype")
    names = [c.tag[len(ns):] for c in proto]
    spec = list(proto)
    want = [k for k in ("cartesianX", "cartesianY", "cartesianZ") if k in names]
    ball = [k for k in ("sphericalRange", "sphericalAzimuth", "sphericalElevation") if k in names]
    use = want if len(want) == 3 else ball
    if len(use) != 3:
        raise SiteError("A scan of the E57 file has no x, y and z.")
    use = use + [k for k in ("cartesianInvalidState", "sphericalInvalidState") if k in names]
    at = int(v.get("fileOffset"))
    h = logical(at, 32).tobytes()
    if h[0] != 1:
        raise SiteError("The E57 file is damaged.")
    length, first = struct.unpack("<QQ", h[8:24])
    base = lambda q: q - (q // page) * 4
    back = lambda q: q // (page - 4) * page + q % (page - 4)
    pos, end = base(first), base(at) + length
    pieces = {k: [] for k in use}
    idx = {k: names.index(k) for k in use}
    span = logical(back(pos), end - pos)
    i = 0
    while i + 6 <= len(span):
        kind = span[i]
        ln = int(span[i + 2]) + 256 * int(span[i + 3]) + 1
        if kind == 1:
            c = int(span[i + 4]) + 256 * int(span[i + 5])
            if c != len(names):
                raise SiteError("The E57 file is damaged.")
            sizes = span[i + 6:i + 6 + 2 * c].copy().view("<u2").astype(np.int64)
            off = i + 6 + 2 * c + np.r_[0, np.cumsum(sizes)]
            for k in use:
                pieces[k].append(span[off[idx[k]]:off[idx[k] + 1]])
        elif kind not in (0, 2):
            break
        i += ln
    cols = {}
    for k in use:
        e = spec[idx[k]]
        t = e.get("type")
        buf = np.concatenate(pieces[k]) if pieces[k] else np.zeros(0, np.uint8)
        if t == "Float":
            f = "<f4" if e.get("precision") == "single" else "<f8"
            w = 4 if f == "<f4" else 8
            if len(buf) < n * w:
                raise SiteError("The E57 file is cut short.")
            cols[k] = buf[:n * w].copy().view(f).astype(np.float64)
        elif t in ("ScaledInteger", "Integer"):
            lo, hi = int(e.get("minimum") or -(2 ** 63)), int(e.get("maximum") or 2 ** 63 - 1)
            b = (hi - lo).bit_length()
            r = (_bits(buf, b, n).astype(np.float64) if b else np.zeros(n)) + lo
            cols[k] = r * float(e.get("scale") or 1.0) + float(e.get("offset") or 0.0) if t == "ScaledInteger" else r
        else:
            raise SiteError("The E57 file stores its points in a way that is not read.")
    ok = np.ones(n, bool)
    for k in ("cartesianInvalidState", "sphericalInvalidState"):
        if k in cols:
            ok &= cols[k] == 0
    a, b, c = (cols[k][ok] for k in use[:3])
    if use[0] == "sphericalRange":
        a, b, c = a * np.cos(c) * np.cos(b), a * np.cos(c) * np.sin(b), a * np.sin(c)
    p = np.column_stack([a, b, c])
    return p[np.isfinite(p).all(axis=1)]


def build(p: np.ndarray, stem: str) -> dict:
    lo = p.min(axis=0)
    size = float(max(np.ptp(p, axis=0).max(), 1.0)) * 1.000001
    q = (p - lo).astype(np.float32)
    left = np.random.default_rng(1).permutation(len(q)).astype(np.int64)
    nodes, at = [], 0
    with open(stem + ".lod.part", "wb") as fh:
        for lv in range(LEVELS + 1):
            if not len(left):
                break
            r = q[left]
            if lv < LEVELS:
                g = np.minimum((r / (size / (1 << lv))).astype(np.int64), (1 << lv) - 1)
                _, inv, cnt = np.unique((g[:, 0] << 42) | (g[:, 1] << 21) | g[:, 2], return_inverse=True, return_counts=True)
                few = cnt[inv.reshape(-1)] <= LEAF
                big = np.nonzero(~few)[0]
                c = np.minimum((r[big] / (size / (ROOT_GRID << lv))).astype(np.int64), (ROOT_GRID << lv) - 1)
                _, first = np.unique((c[:, 0] << 42) | (c[:, 1] << 21) | c[:, 2], return_index=True)
                first = np.r_[np.nonzero(few)[0], big[first]]
            else:
                first = np.arange(len(left))
            pick = left[first]
            g = np.minimum((q[pick] / (size / (1 << lv))).astype(np.int64), (1 << lv) - 1)
            key = (g[:, 0] << 42) | (g[:, 1] << 21) | g[:, 2]
            o = np.argsort(key, kind="stable")
            ks = key[o]
            fh.write(q[pick[o]].astype("<f4").tobytes())
            starts = np.r_[0, np.nonzero(np.diff(ks))[0] + 1, len(ks)]
            for a, b in zip(starts, starts[1:]):
                k = int(ks[a])
                nodes.append([lv, k >> 42, (k >> 21) & 0x1FFFFF, k & 0x1FFFFF, at + int(a), int(b - a)])
            at += len(ks)
            rest = np.ones(len(left), bool)
            rest[first] = False
            left = left[rest]
    os.replace(stem + ".lod.part", stem + ".lod")
    idx = {"min": lo.tolist(), "size": size, "spacing": size / ROOT_GRID, "z": [float(p[:, 2].min()), float(p[:, 2].max())], "count": at, "nodes": nodes}
    with open(stem + ".lod.json", "w", encoding="utf-8") as fh:
        json.dump(idx, fh, separators=(",", ":"))
    return idx


def index(stem: str) -> dict:
    if not os.path.isfile(stem + ".lod.json"):
        raise KeyError("That point cloud has no levels of detail; add it again.")
    with open(stem + ".lod.json", encoding="utf-8") as fh:
        return json.load(fh)


def piece(stem: str, start: int, count: int) -> bytes:
    if start < 0 or not 0 < count <= 4_000_000 or not os.path.isfile(stem + ".lod"):
        raise KeyError("That part of the point cloud does not exist.")
    with open(stem + ".lod", "rb") as fh:
        fh.seek(start * 12)
        return fh.read(count * 12)
