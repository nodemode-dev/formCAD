import hashlib
import struct
import zlib

import numpy as np

from app.display.shapes import builder
from app.interchange import acis

BODY_MAGIC = 0x4D424346
BODY_HEADER = 96
SNAP = np.dtype([("p", "<f4", 3), ("kind", "<u4"), ("owner", "<u4"), ("n", "<f4", 3)])


def is_acis(e):
    return getattr(e, "kind", "") == "unknown" and getattr(e, "type_name", "") in acis.TYPES and bool((getattr(e, "raw", None) or {}).get("acis"))


def mesh_of(e, surfaces=True):
    data = acis.raw_data(e.raw)
    if data is None:
        return None
    return acis.cached(data, surfaces=surfaces)


def _part(pts, closed):
    return {"type": "poly", "verts": [[float(p[0]), float(p[1]), 0.0, 0.0, 0.0] for p in pts], "closed": closed, "elev": 0.0}


@builder("unknown")
def unknown(e, ctx):
    if not is_acis(e):
        return None
    res = mesh_of(e, e.type_name == "REGION")
    if res is None or (not len(res.vertices) and not res.edges):
        return None
    parts = []
    lo = [float("inf"), float("inf")]
    hi = [float("-inf"), float("-inf")]
    for pl in res.edges:
        if len(pl) < 2:
            continue
        closed = len(pl) > 2 and float(np.abs(pl[0] - pl[-1]).max()) < 1e-12
        parts.append(_part(pl[:-1] if closed else pl, closed))
        lo = [min(lo[0], float(pl[:, 0].min())), min(lo[1], float(pl[:, 1].min()))]
        hi = [max(hi[0], float(pl[:, 0].max())), max(hi[1], float(pl[:, 1].max()))]
    if len(res.vertices):
        lo = [min(lo[0], float(res.vertices[:, 0].min())), min(lo[1], float(res.vertices[:, 1].min()))]
        hi = [max(hi[0], float(res.vertices[:, 0].max())), max(hi[1], float(res.vertices[:, 1].max()))]
    prims = []
    if e.type_name == "REGION" and ctx.fillmode and len(res.triangles):
        xy = res.vertices[res.triangles][:, :, :2].reshape(-1)
        prims.append({"t": "tri", "pts": [round(float(v), 9) for v in xy]})
    if lo[0] == float("inf"):
        return None
    return {"type": "compound", "parts": parts}, prims, [], [lo[0], lo[1], hi[0], hi[1]]


def bounds_of(e):
    if not is_acis(e):
        return None
    res = mesh_of(e, e.type_name == "REGION")
    if res is None:
        return None
    pts = [pl for pl in res.edges if len(pl)]
    if len(res.vertices):
        pts.append(res.vertices)
    if not pts:
        return None
    a = np.concatenate(pts)
    return [float(a[:, 0].min()), float(a[:, 1].min()), float(a[:, 0].max()), float(a[:, 1].max())]


def centre_of(e):
    if not is_acis(e):
        return None
    res = mesh_of(e, e.type_name == "REGION")
    if res is None:
        return None
    pts = [pl for pl in res.edges if len(pl)]
    if len(res.vertices):
        pts.append(res.vertices)
    if not pts:
        return None
    a = np.concatenate(pts)
    return [float(x) for x in (a.min(axis=0) + a.max(axis=0)) / 2.0]


def snaps_of(e):
    data = acis.raw_data(e.raw) if is_acis(e) else None
    if data is None:
        return []
    return acis.snaps(data)


class AcisBody:
    kind = "acisbody"

    def __init__(self, e):
        self.handle = e.handle
        self.layer = e.layer
        self.color = e.color
        self.visible = e.visible
        self.owner = e.owner
        self.rgb = []
        self.name = e.type_name
        self.source = {"op": "acis"}
        self.offset = [0.0, 0.0, 0.0]
        self.face_ids = []
        self.edge_ids = []
        self.data = acis.raw_data(e.raw)
        key = self.data if isinstance(self.data, (bytes, bytearray)) else str(self.data or "").encode("utf-8", "replace")
        self.version = int.from_bytes(hashlib.sha1(key).digest()[:4], "little") & 0x7FFFFFFF
        self._res = None

    @property
    def res(self):
        if self._res is None and self.data is not None:
            self._res = acis.cached(self.data)
        return self._res

    @property
    def summary(self):
        res = self.res
        return {"closed": bool(res.closed) if res is not None else False, "triangles": int(len(res.triangles)) if res is not None else 0}


def as_body(e):
    return AcisBody(e) if is_acis(e) else e


def _pad4(buf):
    while len(buf) % 4:
        buf.append(0)


def scene_bytes(d, body, scale):
    res = body.res
    s = float(scale or 1.0)
    if res is None or not len(res.triangles):
        pos = np.zeros((0, 3), dtype="<f4")
        nor = np.zeros((0, 3), dtype="<f4")
        idx = np.zeros(0, dtype="<u4")
    else:
        v = res.vertices * s
        t = res.triangles
        fid = res.tri_face if len(res.tri_face) == len(t) else np.zeros(len(t), dtype=np.int64)
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        fn = np.cross(b - a, c - a)
        key = fid.repeat(3) * (len(v) + 1) + t.reshape(-1)
        uniq, inv = np.unique(key, return_inverse=True)
        src = uniq % (len(v) + 1)
        acc = np.zeros((len(uniq), 3))
        np.add.at(acc, inv, np.repeat(fn, 3, axis=0))
        ln = np.linalg.norm(acc, axis=1)
        ln[ln == 0] = 1.0
        pos = v[src].astype("<f4")
        nor = (acc / ln[:, None]).astype("<f4")
        idx = inv.astype("<u4")
    nt = len(idx) // 3
    epos, erows = [], []
    for pl in res.edges if res is not None else []:
        if len(pl) >= 2:
            erows.append((0, len(epos), len(pl), 8))
            epos.extend((pl * s).tolist())
    epos_arr = np.array(epos, dtype="<f4").reshape(-1, 3)
    faces = np.array([[0, 0, nt, 10]], dtype="<u4")
    edges = np.array(erows, dtype="<u4").reshape(-1, 4)
    tri_face = np.zeros(nt, dtype="<u4")
    sp = res.snap_p if res is not None else np.zeros((0, 3))
    snaps = np.zeros(len(sp), dtype=SNAP)
    if len(sp):
        snaps["p"] = sp * s
        snaps["kind"] = np.clip(res.snap_k, 0, 2)
    out = bytearray()
    offsets = {}
    for name, arr in (("pos", pos), ("nor", nor), ("idx", idx), ("tri_face", tri_face), ("faces", faces), ("edges", edges), ("epos", epos_arr), ("snaps", snaps)):
        _pad4(out)
        offsets[name] = BODY_HEADER + len(out)
        out.extend(np.ascontiguousarray(arr).tobytes())
    _pad4(out)
    if len(pos):
        box = [float(x) for x in (*pos.min(axis=0), *pos.max(axis=0))]
    else:
        box = [0.0] * 6
    total = BODY_HEADER + len(out)
    crc = zlib.crc32(bytes(out)) & 0xFFFFFFFF
    head = struct.pack("<16I6f", BODY_MAGIC, 1, len(pos), nt, 1, len(edges), len(epos_arr), len(snaps), offsets["pos"], offsets["nor"], offsets["idx"], offsets["tri_face"], offsets["faces"], offsets["edges"], offsets["epos"], offsets["snaps"], *box)
    head = head[:64] + struct.pack("<2I", total, crc) + head[64:]
    return head + bytes(out)
