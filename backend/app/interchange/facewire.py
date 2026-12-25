"""The edges of faces and meshes that are kept as the tags of a file: 3DFACE, polyface and polygon meshes, MESH. Their points are in
world coordinates, so moving them is a change of the tags."""

import math

TYPES = ("3DFACE", "POLYLINE", "MESH")
WAYS = {"TOLERANCE": (11,)}
MAX_EDGES = 200000


def _kind(tags) -> str:
    return str(tags[0][1]) if tags else ""


def _records(tags) -> list:
    out = []
    for c, v in tags:
        if int(c) == 0:
            out.append([])
        out[-1].append((int(c), v))
    return out


def _own(rec: list) -> list:
    """The tags of an entity without its extended data."""
    end = next((i for i, (c, _v) in enumerate(rec) if c >= 1000), len(rec))
    return rec[:end]


def _first(rec, code, default=0):
    return next((v for c, v in rec if c == code), default)


def _point(rec, code=10):
    return tuple(float(_first(rec, code + 10 * i, 0.0)) for i in range(3))


def _face(rec) -> list:
    pts = [_point(rec, 10 + i) for i in range(4)] if any(c == 13 for c, _v in rec) else [_point(rec, 10 + i) for i in (0, 1, 2, 2)]
    hidden = int(_first(rec, 70, 0) or 0)
    return [[pts[i], pts[(i + 1) % 4]] for i in range(4) if not hidden >> i & 1 and pts[i] != pts[(i + 1) % 4]]


def _polyline(recs) -> list:
    head, flags = recs[0], int(_first(recs[0], 70, 0) or 0)
    verts = [r for r in recs[1:] if r[0][1] == "VERTEX"]
    if flags & 64:
        pts, out = [], []
        for r in verts:
            if int(_first(r, 70, 0) or 0) & 64:
                pts.append(_point(r))
        for r in verts:
            if int(_first(r, 70, 0) or 0) & 64:
                continue
            idx = [i for i in (int(_first(r, c, 0) or 0) for c in (71, 72, 73, 74)) if i]
            out += [(a, abs(b)) for a, b in zip(idx, idx[1:] + idx[:1]) if a > 0]
        return _unique(pts, out, 1)
    if flags & 16:
        m, n = int(_first(head, 71, 0) or 0), int(_first(head, 72, 0) or 0)
        pts = [_point(r) for r in verts if not int(_first(r, 70, 0) or 0) & 16]
        if m < 1 or n < 1 or len(pts) != m * n:
            m, n = 1, len(pts)
        out = [(i * n + j, i * n + (j + 1) % n) for i in range(m) for j in range(n if flags & 32 else n - 1)]
        out += [(i * n + j, (i + 1) % m * n + j) for i in range(m if flags & 1 else m - 1) for j in range(n)]
        return _unique(pts, out, 0)
    return []


def _mesh(rec) -> list:
    at = next((i for i, (c, _v) in enumerate(rec) if c == 92), None)
    faces = next((i for i, (c, _v) in enumerate(rec) if c == 93), None)
    if at is None or faces is None:
        return []
    xyz = [[], [], []]
    for c, v in rec[at + 1:faces]:
        if c in (10, 20, 30):
            xyz[c // 10 - 1].append(float(v))
    size = int(rec[faces][1])
    nums = [int(v) for c, v in rec[faces + 1:faces + 1 + size] if c == 90]
    out, i = [], 0
    while i < len(nums) and nums[i] > 0:
        idx = nums[i + 1:i + 1 + nums[i]]
        out += list(zip(idx, idx[1:] + idx[:1]))
        i += 1 + nums[i]
    return _unique(list(zip(*xyz)), out, 0)


def _unique(pts, pairs, base) -> list:
    out, seen = [], set()
    for a, b in pairs:
        key = (min(a, b), max(a, b))
        if key in seen or not (base <= key[0] and key[1] < len(pts) + base) or a == b:
            continue
        seen.add(key)
        out.append([pts[a - base], pts[b - base]])
        if len(out) >= MAX_EDGES:
            break
    return out


def lines(raw: dict) -> list:
    """The visible edges as pairs of points."""
    tags = (raw or {}).get("dxf_tags")
    kind = _kind(tags)
    if kind not in TYPES:
        return []
    recs = _records(tags)
    try:
        rows = _face(_own(recs[0])) if kind == "3DFACE" else _mesh(_own(recs[0])) if kind == "MESH" else _polyline([_own(r) for r in recs])
    except (ValueError, TypeError, IndexError):
        return []
    return [[list(p) for p in row] for row in rows if all(math.isfinite(c) for p in row for c in p)]


def movable(raw: dict) -> bool:
    return _kind((raw or {}).get("dxf_tags")) in TYPES + tuple(WAYS)


def placed(raw: dict, m, off) -> dict:
    """The tags after a turn or scale `m` (three rows of three) and a move `off`."""
    out, inside, held = [], False, {}
    kind = _kind(raw["dxf_tags"])

    def flush():
        for code, spots in held.items():
            if len(spots) < 2:
                continue
            p = [float(out[spots[i]][1]) if i in spots else 0.0 for i in range(3)]
            shift = (0.0, 0.0, 0.0) if code in WAYS.get(kind, ()) else off
            q = [sum(m[i][j] * p[j] for j in range(3)) + shift[i] for i in range(3)]
            for i, at in spots.items():
                out[at] = [out[at][0], repr(float(q[i]))]
        held.clear()

    head = False
    for c, v in raw["dxf_tags"]:
        c = int(c)
        if c == 0:
            flush()
            inside, head = True, str(v) == "POLYLINE"
        elif c >= 1000:
            flush()
            inside = False
        base = c % 10 + 10 if 10 <= c < 40 else 0
        if inside and base and not head:
            if base in held and c < 20:
                flush()
            held.setdefault(base, {})[c // 10 - 1] = len(out)
        out.append([c, v])
    flush()
    return {**raw, "dxf_tags": out}
