import threading
from collections import OrderedDict

import numpy as np

from app.mates import rig

RANK_TOL = 1e-6
ABSOLUTE = ("gear", "rackpinion", "screw", "joint", "jointlink")
ONE_SIDED = ("limitdistance", "limitangle", "slot", "joint", "jointlink")
GROUND = ""
FEW = 60
KEEP_BLOCKS = 4000
KEEP_ROWS = 20000
_lock = threading.Lock()
_blocks: OrderedDict = OrderedDict()
_rows: OrderedDict = OrderedDict()


class Unsure(Exception):
    pass


def recall(store: OrderedDict, key):
    with _lock:
        got = store.get(key)
        if got is not None:
            store.move_to_end(key)
        return got


def keep(store: OrderedDict, key, value, most: int) -> None:
    with _lock:
        store[key] = value
        while len(store) > most:
            store.popitem(last=False)


def freeze(v):
    if isinstance(v, dict):
        return tuple((k, freeze(x)) for k, x in sorted(v.items(), key=lambda kv: str(kv[0])))
    if isinstance(v, (list, tuple)):
        return tuple(freeze(x) for x in v)
    if isinstance(v, np.ndarray):
        return v.tobytes()
    return v


def stamp(m) -> tuple:
    got = getattr(m, "stamp", None)
    if got is None or got[0] is not m.value or got[1] != len(m.opt):
        sides = tuple((s.comp, s.k, s.p.tobytes(), s.d.tobytes(), s.r, None if s.pts is None else s.pts.tobytes(), s.closed) for s in m.sides)
        got = (m.value, len(m.opt), (m.kind, m.value, sides))
        m.stamp = got
    return got[2]


def rows_key(net, m) -> tuple:
    poses = []
    for c in dict.fromkeys(m.comps()):
        b = net.bodies[c]
        poses.append((c, b.fixed, b.R.tobytes(), b.t.tobytes()))
    return stamp(m), freeze(m.opt), tuple(poses), net.L


def rows_of(net, m):
    key = rows_key(net, m)
    got = recall(_rows, key)
    if got is None:
        f0 = net.mate_res(m)
        blocks = net.jac_mate(m, f0, True)
        ids = list(blocks)
        mat = np.concatenate([blocks[c] for c in ids], axis=1) if ids else np.zeros((f0.size, 0))
        norms = np.linalg.norm(mat, axis=1) if ids else np.zeros(f0.size)
        live = norms > 1e-9
        unit = mat.copy()
        unit[live] = mat[live] / norms[live][:, None]
        got = (key, ids, unit, live, f0)
        keep(_rows, key, got, KEEP_ROWS)
    return got


def ends_of(net, m) -> list:
    out = []
    for s in m.sides:
        b = net.bodies.get(s.comp) if s.comp is not None else None
        v = GROUND if b is None or b.fixed else s.comp
        if v not in out:
            out.append(v)
    if m.kind in ABSOLUTE and GROUND not in out:
        out.append(GROUND)
    return out


def islands(net, mates) -> list:
    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    ends = []
    for m in mates:
        e = [v for v in ends_of(net, m) if v != GROUND]
        ends.append(e)
        for v in e:
            parent.setdefault(v, v)
        for v in e[1:]:
            parent[find(v)] = find(e[0])
    out, order = {}, []
    held = []
    for m, e in zip(mates, ends):
        if not e:
            held.append(m)
            continue
        r = find(e[0])
        if r not in out:
            out[r] = []
            order.append(r)
        out[r].append(m)
    return ([held] if held else []) + [out[r] for r in order]


def biconnected(net, mates) -> list:
    adj: dict = {}
    links = []
    for i, m in enumerate(mates):
        e = ends_of(net, m)
        if len(e) == 1:
            links.append((i, e[0], e[0]))
            continue
        for v in e[1:]:
            links.append((i, e[0], v))
        if len(e) > 2:
            links.append((i, e[-1], e[1]))
    loops: dict = {}
    for k, (i, a, b) in enumerate(links):
        if a == b:
            loops.setdefault(a, []).append(i)
            continue
        adj.setdefault(a, []).append((b, k))
        adj.setdefault(b, []).append((a, k))
    depth, low = {}, {}
    out = []
    clock = 0
    for root in list(adj):
        if root in depth:
            continue
        depth[root] = low[root] = clock
        clock += 1
        stack = [(root, -1, iter(adj[root]))]
        pile = []
        while stack:
            v, via, it = stack[-1]
            step = next(it, None)
            if step is None:
                stack.pop()
                if stack:
                    p = stack[-1][0]
                    low[p] = min(low[p], low[v])
                    if low[v] >= depth[p]:
                        got = []
                        while pile:
                            k = pile.pop()
                            got.append(k)
                            if k == via:
                                break
                        out.append(sorted({links[k][0] for k in got}))
                continue
            w, k = step
            if k == via:
                continue
            if w not in depth:
                depth[w] = low[w] = clock
                clock += 1
                pile.append(k)
                stack.append((w, k, iter(adj[w])))
            elif depth[w] < depth[v]:
                pile.append(k)
                low[v] = min(low[v], depth[w])
    out.extend([i] for held in loops.values() for i in held)
    return merge_shared(out)


def merge_shared(blocks: list) -> list:
    owner: dict = {}
    groups = [set(b) for b in blocks]
    for gi, g in enumerate(groups):
        for i in list(g):
            if i in owner and owner[i] != gi:
                o = owner[i]
                groups[gi] |= groups[o]
                for j in groups[o]:
                    owner[j] = gi
                groups[o] = set()
            owner[i] = gi
    return [sorted(g) for g in groups if g]


def block_ranks(net, mates, idx) -> list:
    rows = [rows_of(net, mates[i]) for i in idx]
    key = tuple(r[0] for r in rows)
    got = recall(_blocks, key)
    if got is not None:
        return got
    cols: dict = {}
    for _k, ids, _u, _l, _f in rows:
        for c in ids:
            cols.setdefault(c, len(cols))
    n = 6 * len(cols)
    q = np.zeros((min(n, sum(int(r[3].sum()) for r in rows)), n))
    rank = 0
    out = []
    for _k, ids, unit, live, _f in rows:
        blk = unit[live]
        if blk.size == 0:
            out.append((0, 0, False))
            continue
        own = int(np.sum(np.linalg.svd(blk, compute_uv=False) > RANK_TOL))
        if rank >= n:
            out.append((own, 0, True))
            continue
        at = np.concatenate([np.arange(6 * cols[c], 6 * cols[c] + 6) for c in ids])
        rest = np.zeros((blk.shape[0], n))
        rest[:, at] = blk
        if rank:
            rest -= (blk @ q[:rank, at].T) @ q[:rank]
            rest -= (rest @ q[:rank].T) @ q[:rank]
        _u, s, vt = np.linalg.svd(rest, full_matrices=False)
        add = min(int(np.sum(s > RANK_TOL)), q.shape[0] - rank)
        q[rank:rank + add] = vt[:add]
        rank += add
        out.append((own, add, True))
    keep(_blocks, key, out, KEEP_BLOCKS)
    return out


def ranks(net, mates) -> dict:
    out = {}
    for idx in biconnected(net, mates):
        for i, got in zip(idx, block_ranks(net, mates, idx)):
            out[i] = got
    return out


def nullspace(net, mates, free) -> np.ndarray:
    place = {c: i for i, c in enumerate(free)}
    fronts: dict = {}
    holders: dict = {c: set() for c in free}
    near: dict = {c: set() for c in free}
    count = 0

    def hold(ids, mat):
        nonlocal count
        fronts[count] = (ids, mat)
        for c in ids:
            holders[c].add(count)
        count += 1

    for m in mates:
        _k, ids, unit, live, _f = rows_of(net, m)
        if ids and live.any():
            hold(tuple(ids), unit[live])
            for c in ids:
                near[c].update(ids)
    for c in free:
        near[c].discard(c)
    left = set(free)
    steps = []
    while left:
        c = min(left, key=lambda x: (len(near[x]), place[x]))
        left.discard(c)
        others = [x for x in near[c]]
        spot = {x: 6 * (i + 1) for i, x in enumerate(others)}
        spot[c] = 0
        blocks = [fronts.pop(k) for k in sorted(holders[c])]
        for x in others:
            holders[x] -= holders[c]
        width = 6 * (len(others) + 1)
        total = sum(b[1].shape[0] for b in blocks)
        mat = np.zeros((total, width))
        r = 0
        for ids, b in blocks:
            for i, x in enumerate(ids):
                mat[r:r + b.shape[0], spot[x]:spot[x] + 6] = b[:, 6 * i:6 * i + 6]
            r += b.shape[0]
        if total > width:
            mat = np.linalg.qr(mat, mode="r")
        if total:
            u, s, vt = np.linalg.svd(mat[:, :6], full_matrices=True)
            rk = int(np.sum(s > RANK_TOL))
        else:
            u, s, vt, rk = np.zeros((0, 0)), np.zeros(0), np.eye(6), 0
        turned = u.T @ mat[:, 6:] if total else np.zeros((0, width - 6))
        lead = vt[:rk].T @ (turned[:rk] / s[:rk, None]) if rk else np.zeros((6, width - 6))
        steps.append((c, others, lead, vt[rk:].T))
        rest = turned[rk:]
        if others and rest.shape[0]:
            rest = rest[np.linalg.norm(rest, axis=1) > RANK_TOL]
            if rest.shape[0]:
                hold(tuple(others), rest)
        for x in others:
            near[x].discard(c)
            near[x].update(others)
            near[x].discard(x)
    k = sum(st[3].shape[1] for st in steps)
    out = np.zeros((6 * len(free), k))
    at = 0
    for c, others, lead, own in reversed(steps):
        row = 6 * place[c]
        if others:
            idx = np.concatenate([np.arange(6 * place[x], 6 * place[x] + 6) for x in others])
            out[row:row + 6] = -lead @ out[idx]
        out[row:row + 6, at:at + own.shape[1]] += own
        at += own.shape[1]
    return out


def whole_ranks(net, mates) -> dict:
    spot = {id(m): i for i, m in enumerate(mates)}
    out = {}
    for part in islands(net, mates):
        idx = [spot[id(m)] for m in part]
        out.update(zip(idx, block_ranks(net, mates, idx)))
    return out


def analyse(net, mates, whole=False) -> dict:
    free = net.free_ids(mates)
    unmated = [c for c, b in net.bodies.items() if not b.fixed and c not in set(free)]
    found = whole_ranks(net, mates) if whole else ranks(net, mates)
    worst = 0.0
    rank = 0
    rows = []
    for i, m in enumerate(mates):
        _k, _ids, _unit, live, f0 = rows_of(net, m)
        if f0.size:
            worst = max(worst, float(np.max(np.abs(f0))))
        own, added, active = found.get(i, (0, 0, False))
        rank += added
        if not active:
            rows.append({"id": m.id, "rows": int(f0.size), "removes": 0, "added": 0, "state": "inactive" if m.kind.startswith("limit") else "empty", "redundant": False})
            continue
        rows.append({"id": m.id, "rows": int(f0.size), "removes": own, "added": added, "state": "active", "redundant": added == 0 and own > 0, "overlap": own - added})
    out = {"rank": rank, "nullity": 6 * len(free), "mates": rows, "components": {}, "groups": [], "dof": 0, "residual": worst}
    groups = net.groups(mates)
    member = {c: gi for gi, g in enumerate(groups) for c in g["bodies"]}
    of_group: dict = {}
    for m in mates:
        for c in m.comps():
            if c in member:
                of_group.setdefault(member[c], []).append(m)
                break
    is_free = set(free)
    total = 0
    seen = 0
    for gi, g in enumerate(groups):
        ids = [c for c in g["bodies"] if c in is_free]
        if not ids:
            g.update(nullity=0, internal=0)
            continue
        basis = nullspace(net, of_group.get(gi, []), ids)
        seen += basis.shape[1]
        g["nullity"] = basis.shape[1]
        if basis.shape[1]:
            basis, _r = np.linalg.qr(basis)
        if not g["grounded"]:
            basis = net.complement(basis, net.rigid_modes(ids))
        g["internal"] = basis.shape[1]
        total += g["internal"]
        g["null"] = (ids, basis)
    if 6 * len(free) - rank != seen:
        if not whole:
            return analyse(net, mates, True)
        if len(mates) <= FEW:
            raise Unsure
    for c in unmated:
        total += 6
        groups.append({"bodies": [c], "grounded": False, "internal": 6, "nullity": 6, "free": True, "null": None})
    out["dof"] = total
    for g in groups:
        nb = g.pop("null", None)
        spot = {c: i for i, c in enumerate(nb[0])} if nb else {}
        for c in g["bodies"]:
            b = net.bodies[c]
            if b.fixed:
                out["components"][c] = {"dof": 0, "state": "fixed", "modes": []}
            elif nb is None:
                out["components"][c] = {"dof": 6, "state": "free", "modes": net.free_modes(b)}
            else:
                blk = nb[1][6 * spot[c]:6 * spot[c] + 6]
                d, modes = 0, []
                if blk.size:
                    u, s, _vt = np.linalg.svd(blk, full_matrices=False)
                    d = int(np.sum(s > 1e-7))
                    modes = [net.twist(b, u[:, j]) for j in range(d)]
                out["components"][c] = {"dof": d, "state": "fully" if d == 0 else "under", "modes": modes}
    out["groups"] = groups
    return out


def still(net) -> set:
    mates = [m for m in net.active() if m.kind not in ONE_SIDED]
    free = net.free_ids(mates)
    held = set()
    for part in islands(net, mates):
        ids = net.free_ids(part)
        if not ids:
            continue
        basis = nullspace(net, part, ids)
        if basis.shape[1]:
            basis, _r = np.linalg.qr(basis)
        for i, c in enumerate(ids):
            if not basis.shape[1] or float(np.linalg.norm(basis[6 * i:6 * i + 6])) < 1e-6:
                held.add(c)
    return held & set(free)


def spread(net, mates, seed, most=None) -> list:
    near: dict = {}
    for m in mates:
        e = [v for v in ends_of(net, m) if v != GROUND]
        for v in e:
            near.setdefault(v, []).extend(x for x in e if x != v)
    out, edge = list(dict.fromkeys(seed)), list(dict.fromkeys(seed))
    known = set(out)
    while edge and (most is None or most > 0):
        nxt = []
        for v in edge:
            for x in near.get(v, []):
                if x not in known:
                    known.add(x)
                    nxt.append(x)
        out += nxt
        edge = nxt
        most = None if most is None else most - 1
    return out


def carry(net, ids, c, before) -> None:
    r0, t0 = before
    b = net.bodies[c]
    turn = b.R @ r0.T
    for x in ids:
        if x == c:
            continue
        o = net.bodies[x]
        o.R = rig.orthonormal(turn @ o.R)
        o.t = b.t + turn @ (o.t - t0)
