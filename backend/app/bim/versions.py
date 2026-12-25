import hashlib
import json
import os

import numpy as np

from app.bim import clash

LOOSE = 0.1
MOST = 20000
LENGTHS = ("Elevation", "OverallWidth", "OverallHeight")
IDLE = ("GlobalId", "OwnerHistory", "CompositionType", "RefLatitude", "RefLongitude")
PLACES = ("IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey")
WORDS = {"Name": "name", "Description": "description", "ObjectType": "object type", "Tag": "tag", "LongName": "long name", "PredefinedType": "predefined type", "Elevation": "elevation",
         "OverallWidth": "width", "OverallHeight": "height"}


def _num(v: float) -> str:
    s = "%.1f" % v
    return "0" if s in ("0.0", "-0.0") else s[:-2] if s.endswith(".0") else s


def _said(v) -> str:
    if v is None or v == "":
        return "empty"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return "%.6g" % v
    return str(v)[:80] if not isinstance(v, (list, dict)) else json.dumps(v)[:80]


def _measures(b) -> dict:
    tri = b.tri - b.lo
    x = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    size = np.linalg.norm(x, axis=1) / 2.0
    signed = np.einsum("ij,ij->i", tri[:, 0], x) / 6.0
    at = (tri.mean(axis=1) * size[:, None]).sum(axis=0) / size.sum()
    n = x / (2.0 * size[:, None])
    n = n * np.where(n[np.arange(len(n)), np.abs(n).argmax(axis=1)] < 0, -1.0, 1.0)[:, None]
    ways, back = np.unique(np.round(n, 4), axis=0, return_inverse=True)
    weight = np.bincount(back.reshape(-1), weights=size)
    u = ways[weight.argmax()] / np.linalg.norm(ways[weight.argmax()])
    side = np.abs(ways @ u) < 1e-3
    w = ways[side][weight[side].argmax()] if side.any() else np.cross(u, np.eye(3)[np.abs(u).argmin()])
    w = w - u * (w @ u)
    w = w / np.linalg.norm(w)
    p = tri.reshape(-1, 3) @ np.stack([u, w, np.cross(u, w)]).T
    return {"volume": abs(float(signed.sum())), "skin": float(size.sum()), "at": at + b.lo, "size": np.sort(p.max(axis=0) - p.min(axis=0))[::-1]}


def _rigid(a, b):
    """The turn and shift that carry the corners of one body onto the other's, or None."""
    p, q = a.v[a.t].reshape(-1, 3), b.v[b.t].reshape(-1, 3)
    if len(p) != len(q):
        return None
    cp, cq = p.mean(axis=0), q.mean(axis=0)
    p, q = p - cp, q - cq
    if np.abs(p - q).max() <= LOOSE:
        return np.eye(3), cq - cp
    u, _s, vt = np.linalg.svd(p.T @ q)
    r = vt.T @ np.diag([1.0, 1.0, np.sign(np.linalg.det(vt.T @ u.T))]) @ u.T
    return (r, cq - cp) if np.abs(p @ r.T - q).max() <= LOOSE else None


def _moved(d) -> str:
    flat = float(np.hypot(d[0], d[1]))
    parts = ["%s%s in %s" % ("+" if v > 0 else "-", _num(abs(v)), n) for v, n in zip(d, "xyz") if abs(v) > LOOSE]
    if flat <= LOOSE:
        return "moved %s mm %s" % (_num(abs(d[2])), "up" if d[2] > 0 else "down")
    return "moved %s mm (%s)" % (_num(float(np.linalg.norm(d))), ", ".join(parts))


def body(a, b) -> dict:
    """What happened to one body: words by kind, empty when nothing did."""
    fit = _rigid(a, b)
    if fit is None:
        x, y = _measures(a), _measures(b)
        far = np.abs(x["size"] - y["size"]).max()
        alike = far <= LOOSE and abs(x["volume"] - y["volume"]) <= 1e-5 * max(x["volume"], 1.0) and abs(x["skin"] - y["skin"]) <= 1e-5 * x["skin"]
        shift = (b.lo + b.hi - a.lo - a.hi) / 2.0
        if alike:
            if max(np.abs(a.lo - b.lo).max(), np.abs(a.hi - b.hi).max()) <= LOOSE:
                return {}
            turned = np.abs((a.hi - a.lo) - (b.hi - b.lo)).max() > LOOSE
            return {"place": ["turned"] if turned else [_moved(shift)]}
        words = []
        if far > LOOSE:
            words.append("size %s mm, was %s mm" % (" x ".join(_num(v) for v in y["size"]), " x ".join(_num(v) for v in x["size"])))
        if abs(x["volume"] - y["volume"]) > 1e-5 * max(x["volume"], 1.0):
            words.append("volume %.3f m3, was %.3f m3" % (y["volume"] / 1e9, x["volume"] / 1e9))
        out = {"geometry": words or ["shape changed at the same size and volume"]}
        same = np.minimum(np.abs(a.lo - b.lo), np.abs(a.hi - b.hi)) <= LOOSE
        if not same.all():
            out["place"] = [_moved(shift)]
        return out
    r, d = fit
    angle = float(np.degrees(np.arccos(np.clip((np.trace(r) - 1.0) / 2.0, -1.0, 1.0))))
    words = []
    if angle > 1e-3:
        axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
        level = np.hypot(axis[0], axis[1]) <= 1e-6 * max(1.0, abs(axis[2]))
        words.append("turned %s degrees%s" % (_num(angle), " in plan" if level else ""))
        d = (b.lo + b.hi - a.lo - a.hi) / 2.0
    if np.abs(d).max() > LOOSE:
        words.append(_moved(d))
    return {"place": words} if words else {}


def _alike(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.get("class") == b.get("class") and "ref" in a
    return a == b or (a in (None, "") and b in (None, ""))


def _sets(a: dict, b: dict) -> list:
    out = []
    for name in sorted({*a, *b}):
        one, two = a.get(name) or {}, b.get(name) or {}
        for k in [*one, *(k for k in two if k not in one)]:
            if k not in two:
                out.append("%s.%s was removed (it was %s)" % (name, k, _said(one[k])))
            elif k not in one:
                out.append("%s.%s is new: %s" % (name, k, _said(two[k])))
            elif not _alike(one[k], two[k]):
                out.append("%s.%s is %s, was %s" % (name, k, _said(two[k]), _said(one[k])))
    return out


def properties(p: dict, q: dict, shape: bool, mm=(1.0, 1.0)) -> list:
    out = []
    if p["class"] != q["class"]:
        out.append("is an %s now, was an %s" % (q["class"], p["class"]))
    a, b = ({x: round(v * f, 3) if x in LENGTHS and isinstance(v, (int, float)) else v for x, v in (r.get("attributes") or {}).items()} for r, f in zip((p, q), mm))
    for k in [*a, *(k for k in b if k not in a)]:
        if k not in IDLE and not _alike(a.get(k), b.get(k)):
            out.append("%s is %s, was %s" % (WORDS.get(k, k), _said(b.get(k)), _said(a.get(k))))
    for key, word in (("type", "type"), ("material", "material")):
        if key == "material" and not (key in p and key in q):
            continue
        x, y = p.get(key), q.get(key)
        x, y = (v.get("name") if isinstance(v, dict) else v for v in (x, y))
        if (x or "") != (y or ""):
            out.append("%s is %s, was %s" % (word, _said(y), _said(x)))
    out += _sets(p.get("psets") or {}, q.get("psets") or {})
    return out if shape else out + _sets(p.get("qtos") or {}, q.get("qtos") or {})


def _twins(M: list, P: list) -> dict:
    """Elements that came back under another GlobalId: same kind, place and shape. New id by old id."""
    (one, two), out = P, {}
    floors: dict = {}
    for m, p, other, at in ((M[0], one, two, 0), (M[1], two, one, 1)):
        for b in m.bodies:
            if b.guid in p and b.guid not in other:
                key = (b.cls.replace("StandardCase", ""),)
                floors.setdefault(key, ([], []))[at].append(b)
        for g, row in p.items():
            if g not in other and row["class"] in PLACES:
                out.setdefault((row["class"], row["name"]), {})[at] = g
    out = {v[0]: v[1] for v in out.values() if len(v) == 2}
    for gone, new in floors.values():
        if not gone or not new:
            continue
        lo, hi = np.stack([b.lo for b in new]), np.stack([b.hi for b in new])
        free = np.ones(len(new), bool)
        for a in gone:
            near = np.flatnonzero(free & (np.abs(lo - a.lo) <= 1.0).all(axis=1) & (np.abs(hi - a.hi) <= 1.0).all(axis=1))
            if len(near):
                name = one[a.guid]["name"]
                k = min(near.tolist(), key=lambda i: two[new[i].guid]["name"] != name)
                free[k] = False
                out[a.guid] = new[k].guid
    return out


def run(ask, scratch, old: str, new: str) -> dict:
    """Two issues of a model compared by GlobalId: what is new, what is gone and, in words, what changed."""
    held = []
    try:
        M, P = [], []
        for path in (old, new):
            handle = ask("open", {"path": path}, 900.0)["model"]
            held.append(handle)
            m = clash.Model(ask, handle, scratch)
            guids = [g for g, row in m.info.items() if not row["class"].startswith("IfcOpening")]
            guids += [b.guid for b in m.bodies if b.guid not in m.info and not b.cls.startswith("IfcOpening")]
            got = {}
            for i in range(0, len(guids), 200):
                for p in ask("props", {"model": handle, "ids": guids[i:i + 200]}, 600.0)["elements"]:
                    got[p["guid"]] = p
            M.append(m)
            P.append(got)
    finally:
        for handle in held:
            ask("close", {"model": handle}, 60.0)
    A, B = ({b.guid: b for b in m.bodies} for m in M)
    was, now = P
    twin = _twins(M, P)
    known = set(twin.values())
    added, deleted = sorted(g for g in now if g not in was and g not in known), sorted(g for g in was if g not in now and g not in twin)
    rows, changed = [], {}

    def row(change, g, p, m, what=(), text="", old=""):
        storey = m.storey(g) if p["class"] != "IfcBuildingStorey" else ""
        rows.append({"guid": g, "change": change, "class": p["class"], "name": p["name"], "storey": storey, "what": list(what), "text": text, "old": old or g})

    for g in added:
        row("added", g, now[g], M[1])
    for g in deleted:
        row("deleted", g, was[g], M[0])
    for g in was:
        h = twin.get(g, g)
        if h not in now:
            continue
        a, b = A.get(g), B.get(h)
        what = body(a, b) if a is not None and b is not None else {} if a is b else {"geometry": ["has a body now" if a is None else "lost its body"]}
        one, two = M[0].storey(g), M[1].storey(h)
        if one != two and was[g]["class"] != "IfcBuildingStorey":
            what.setdefault("place", []).append("on %s now, was on %s" % (two or "no storey", one or "no storey"))
        said = properties(was[g], now[h], "geometry" in what, (M[0].mm, M[1].mm))
        if said:
            what["properties"] = said
        if what:
            kinds = [k for k in ("geometry", "place", "properties") if k in what]
            changed[g] = kinds
            row("changed", h, now[h], M[1], kinds, "; ".join(x for k in kinds for x in what[k]), g)
    out = {"added": added, "deleted": deleted, "changed": changed}
    with open(_file(scratch, old, new), "w", encoding="utf-8") as fh:
        json.dump({"rows": rows[:MOST], "twins": sum(g in A for g in twin), "same": len(was) - len(deleted) - len(changed)}, fh)
    return out


def _file(scratch, old: str, new: str) -> str:
    sig = "|".join("%s:%s" % (p, os.stat(p).st_mtime_ns if os.path.isfile(p) else 0) for p in (old, new))
    return str(scratch / ("compare-%s.json" % hashlib.sha1(sig.encode()).hexdigest()[:20]))


def report(scratch, old: str, new: str) -> dict | None:
    try:
        with open(_file(scratch, old, new), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None
