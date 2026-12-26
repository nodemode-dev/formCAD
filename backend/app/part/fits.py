"""Whether the solids in a file are the ones its features make."""
import hashlib

import numpy as np

from app.part import store
from app.solid import work
from app.solid.work import SolidError

CLOSE = 1e-6
SAID = "The solid in this file did not have the size its features give. It was built again from them; save the file to keep that."


def made(d, t) -> dict:
    """The bodies the tree looks after, by where the tree keeps them."""
    rows = {"": t.get("body")}
    rows.update({"L" + k: h for k, h in (t.get("lanes") or {}).items()})
    rows.update({"S" + k: h for k, h in (t.get("sides") or {}).items()})
    return {k: e for k, e in ((k, d.get(int(h or 0))) for k, h in rows.items()) if e is not None and e.kind == "solidbody"}


def mark(d, t) -> str:
    return hashlib.sha1("|".join("%s=%s" % (k, e.blob) for k, e in sorted(made(d, t).items())).encode()).hexdigest()[:12]


def holds(rb, t, kept, last) -> bool:
    """A file with a mark is compared by it. An older file is measured: volume and area of its solids beside those just built."""
    d = rb.d
    bodies = made(d, t)
    if any(not str((e.source or {}).get("op") or "part").startswith("part") for e in bodies.values()):
        return True
    if kept:
        return kept == mark(d, t)
    want = {"": (last.wid, 1.0)} if last is not None and last.wid is not None else {}
    rows = {path: row for path, _lane, row in lane_rows(rb)}
    for key, e in bodies.items():
        if key.startswith("L"):
            tip = rb.tips.get(key[1:].rpartition(":")[2])
            if tip is not None and tip[0].wid is not None:
                want[key] = (tip[0].wid, grown(rows.get(key[1:])))
    for key, body in bodies.items():
        if key in want and not same(d, body, *want[key]):
            return False
    return True


def lane_rows(rb) -> list:
    from app.part import components as CO

    return CO.leaves(CO.header(rb.d), [k for k, (e, _h) in rb.tips.items() if k and e.wid is not None])


def grown(rows) -> float:
    if not rows:
        return 1.0
    return abs(float(np.linalg.det(np.asarray(rows, dtype=float).reshape(-1, 4)[:3, :3])))


def same(d, body, wid, k) -> bool:
    if not body.blob:
        return False
    try:
        have = work.kcall("body_props", {"id": work.worker_id(d, body), "eps": 1e-9}, work.SHORT)
        want = work.kcall("body_props", {"id": wid, "eps": 1e-9}, work.SHORT)
    except SolidError:
        return True
    pairs = [(have.get("volume"), want.get("volume"), k)] + ([(have.get("area"), want.get("area"), 1.0)] if abs(k - 1.0) < 1e-12 else [])
    return all(a is None or b is None or abs(a - b * f) <= CLOSE * max(abs(a), 1.0) for a, b, f in pairs)


def tell(doc) -> None:
    runner = getattr(doc, "runner", None)
    if runner is not None:
        runner.log(SAID)


def check_once(doc) -> None:
    """Files saved before the mark existed are looked at when their features are first asked for."""
    from app.part import rebuild
    from app.part.registry import PartError
    from app.services import kernel

    d = doc.drawing
    if getattr(doc, "part_checked", False) or not store.has_part(d):
        return
    if doc.get_runner().run is not None:
        return
    doc.part_checked = True
    built = store.tree(d)["built"]
    if not built or "." in built or rebuild.cache_of(doc).entries or kernel.resolve() is None:
        return
    try:
        with doc.transaction("REBUILD"):
            rebuild.ensure_built(doc)
    except (PartError, SolidError):
        return
