import numpy as np

from app.mates.boxtree import BoxTree, turned
from app.services import kernel
from app.solid import work

BATCH_ITEMS = 300
BATCH_PAIRS = 120
KEEP = 20000
ROUND = 1e-7


class Memory:
    def __init__(self):
        self.serial = None
        self.boxes = {}
        self.pairs = {}


def memory(doc) -> Memory:
    m = getattr(doc, "clash_memory", None)
    if m is None:
        m = doc.clash_memory = Memory()
    serial = kernel.serial()
    if m.serial != serial or len(m.pairs) > KEEP:
        m.serial, m.boxes, m.pairs = serial, {}, {}
    return m


def box_of(mem: Memory, wid) -> tuple:
    got = mem.boxes.get(wid)
    if got is None:
        bb = work.kcall("bounds", {"id": wid}, work.SHORT)
        got = mem.boxes[wid] = (np.array(bb["min"], dtype=float), np.array(bb["max"], dtype=float))
    return got


def full(matrix) -> np.ndarray:
    m = np.eye(4)
    m[:3] = np.asarray(matrix, dtype=float).reshape(3, 4)
    return m


def moved(m, p) -> list:
    return [float(v) for v in m[:3, :3] @ np.asarray(p, dtype=float) + m[:3, 3]]


def world_boxes(mem, items) -> tuple:
    lo, hi = np.zeros((len(items), 3)), np.zeros((len(items), 3))
    for i, it in enumerate(items):
        lo[i], hi[i] = turned(*box_of(mem, it["id"]), full(it["matrix"]))
    return lo, hi


def chunks(jobs):
    out, ids = [], set()
    for job in jobs:
        a, b = job[0], job[1]
        if out and (len(out) >= BATCH_PAIRS or len(ids | {a, b}) > BATCH_ITEMS):
            yield out
            out, ids = [], set()
        out.append(job)
        ids |= {a, b}
    if out:
        yield out


def exact(items, near, mem, base, linear) -> tuple:
    mats = [full(it["matrix"]) for it in items]
    want, places = {}, []
    for a, b in near:
        if items[b]["id"] < items[a]["id"]:
            a, b = b, a
        rel = np.linalg.inv(mats[a]) @ mats[b]
        key = (items[a]["id"], items[b]["id"], tuple(np.round(rel[:3].reshape(-1) / ROUND).astype(np.int64).tolist()), base["fuzzy"], base["min_volume"], base.get("clearance"), linear)
        places.append((a, b, key))
        if key not in mem.pairs and key not in want:
            want[key] = (a, b, key)
    runs = distances = 0
    for job in chunks(sorted(want.values(), key=lambda j: j[:2])):
        used = sorted({i for a, b, _k in job for i in (a, b)})
        ask = {**base, "linear": linear, "items": [items[i] for i in used], "pairs": [[items[a]["key"], items[b]["key"]] for a, b, _k in job]}
        res = work.kcall("asm_interference", ask, work.LONG)
        runs += res["stats"]["common_runs"]
        distances += res["stats"]["distance_runs"]
        rows = {}
        for kind in ("interferences", "clearances", "errors"):
            for r in res[kind]:
                rows[frozenset((r["a"], r["b"]))] = (kind, r)
        for a, b, key in job:
            kind, r = rows.get(frozenset((items[a]["key"], items[b]["key"])), ("", None))
            back = np.linalg.inv(mats[a])
            if kind == "interferences":
                mem.pairs[key] = (kind, r["volume"], moved(back, r["centre"]))
            elif kind == "clearances":
                ends = (r["point_a"], r["point_b"]) if r["a"] == items[a]["key"] else (r["point_b"], r["point_a"])
                mem.pairs[key] = (kind, r["distance"], moved(back, ends[0]), moved(back, ends[1]), r["contact"])
            elif kind == "errors":
                mem.pairs[key] = (kind, r["message"])
            else:
                mem.pairs[key] = ("",)
    return [(a, b, mats[a], mem.pairs[key]) for a, b, key in places], {"exact_pairs": len(want), "common_runs": runs, "distance_runs": distances}


def find(doc, items, base, clearance, ignore, pairs) -> tuple:
    mem = memory(doc)
    lo, hi = world_boxes(mem, items)
    tree = BoxTree(lo, hi)
    skip = {frozenset(p) for p in ignore or []}
    only = {frozenset(p) for p in pairs} if pairs else None
    near = []
    for a, b in tree.pairs(max(base["fuzzy"], clearance or 0.0)).tolist():
        name = frozenset((items[a]["key"], items[b]["key"]))
        if name not in skip and (only is None or name in only):
            near.append((a, b))
    linear = max((float(np.max(hi - lo)) if items else 1.0) * 0.002, 0.01)
    found, stats = exact(items, near, mem, base, linear)
    out = {"interferences": [], "clearances": [], "errors": []}
    for a, b, m, got in found:
        row = {"a": items[a]["key"], "b": items[b]["key"]}
        if got[0] == "interferences":
            row.update(volume=got[1], centre=moved(m, got[2]), box=[np.maximum(lo[a], lo[b]).tolist(), np.minimum(hi[a], hi[b]).tolist()])
        elif got[0] == "clearances":
            row.update(distance=got[1], point_a=moved(m, got[2]), point_b=moved(m, got[3]), contact=got[4])
        elif got[0] == "errors":
            row.update(message=got[1])
        else:
            continue
        out[got[0]].append(row)
    out["interferences"].sort(key=lambda r: -r["volume"])
    out["clearances"].sort(key=lambda r: r["distance"])
    count = len(items)
    out["stats"] = {"pairs": count * (count - 1) // 2, "box_tests": tree.tests, "box_hits": len(near), **stats}
    out["linear"] = linear
    return out


def grouped(rows, meta) -> list:
    out = {}
    for i, r in enumerate(rows):
        a, b = sorted(((meta[r[k]]["kind"], r["label_" + k].split("<")[0]) for k in ("a", "b")))
        key = (a[0], b[0], "%.4g" % r["volume"])
        g = out.get(key)
        if g is None:
            g = out[key] = {"names": [a[1], b[1]], "volume": r["volume"], "count": 0, "rows": []}
        g["count"] += 1
        g["rows"].append(i)
    return list(out.values())
