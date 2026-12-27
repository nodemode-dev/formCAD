import copy

from app.doc.kinds.solidbody import SolidBody
from app.part import components as CO
from app.part import names, store
from app.part.registry import PartError
from app.solid import ids, work

STEM = "Body"


def taken_sides(recs, active) -> set:
    out = set()
    for fid in active:
        rec = recs.get(fid) or {}
        side = (rec.get("params") or {}).get("side") if rec.get("type") == "base_body" else None
        if side and not rec.get("suppressed"):
            out.add("%s:%d" % (side.get("feature"), int(side.get("piece") or 0)))
    return out


def next_name(d) -> str:
    have = {(getattr(e, "name", "") or "").casefold() for e in d.ents.values() if e.kind == "solidbody"}
    n = 1
    while ("%s %d" % (STEM, n)).casefold() in have:
        n += 1
    return "%s %d" % (STEM, n)


def look_of(e) -> dict:
    out = {"name": e.name, "layer": e.layer, "rgb": list(e.rgb or []), "material": e.material}
    if getattr(e, "paint", None):
        out["paint"] = {k: list(v) for k, v in e.paint.items()}
    if getattr(e, "skin", None):
        out["skin"] = copy.deepcopy(e.skin)
    return out


def posed(rb, e, rows):
    if CO.is_unit(rows):
        return e.wid, e.summary
    mm = work.mm(rb.d)
    m = [v * mm if i % 4 == 3 else v for i, v in enumerate(rows)]
    key = (e.wid, tuple(round(v, 9) for v in m))
    pool = getattr(rb.cache, "posed", None)
    if pool is None:
        pool = rb.cache.posed = {}
    got = pool.get(key)
    if got is None:
        res = work.kcall("transform", {"id": e.wid, "matrix": m}, work.LONG)
        got = pool[key] = (res["id"], res["summary"])
    rb.used.add(key)
    return got


def apply(rb, t, recs) -> None:
    d = rb.d
    tips = {k: e for k, (e, _h) in rb.tips.items() if k and e.wid is not None}
    held = dict(t.get("lanes") or {})
    looks = dict(t.get("looks") or {})
    if not tips and not held:
        return
    C = CO.header(d)
    rb.used = set()
    wanted = {path: (lane, rows) for path, lane, rows in CO.leaves(C, list(tips))}
    seen = {}
    for path, h in held.items():
        e = d.get(h)
        if e is not None and e.kind == "solidbody":
            seen.setdefault(path.rpartition(":")[2], look_of(e))
    for path in [p for p in held if p not in wanted]:
        old = d.get(held.pop(path))
        rb.cache.sides.pop("L" + path, None)
        lane = path.rpartition(":")[2]
        if old is not None and old.kind == "solidbody":
            looks[lane] = look_of(old)
            d.erase_entity(old.handle)
    for path, (lane, rows) in wanted.items():
        e = tips[lane]
        body = d.get(held[path]) if path in held else None
        if body is not None and body.kind != "solidbody":
            body = None
        memo = (e.wid, tuple(rows) if rows else None, body.handle if body is not None else 0, body.blob if body is not None else "")
        if body is not None and body.blob and (rb.cache.sides.get("L" + path) == memo or rb.fitting):
            rb.cache.sides["L" + path] = memo
            if not CO.is_unit(rows) and not rb.fitting:
                posed(rb, e, rows)
            continue
        wid, summary = posed(rb, e, rows)
        blob = work.save_shape(d, wid)
        fids, flin = names.assign_pids(d, t, e.faces, "faces")
        eids, elin = names.assign_pids(d, t, e.edges, "edges")
        if body is None:
            look = seen.get(lane) or looks.get(lane) or {}
            body = SolidBody(name=look.get("name") or next_name(d), version=0, rgb=list(look.get("rgb") or []), material=look.get("material") or "", layer=look.get("layer") if d.layer(look.get("layer") or "") else "0")
            if look.get("paint"):
                body.paint = dict(look["paint"])
            if look.get("skin"):
                body.skin = copy.deepcopy(look["skin"])
            body.blob = blob
            fill(d, body, blob, fids, eids, {**flin, **elin}, summary, lane, path)
            held[path] = d.add_entity(body, "model")
            seen[lane] = look_of(body)
        elif body.blob != blob or body.face_ids != fids or body.edge_ids != eids or (body.source or {}).get("op") != "part-body":
            fill(d, d.modify(body.handle), blob, fids, eids, {**flin, **elin}, summary, lane, path)
        rb.cache.sides["L" + path] = (e.wid, tuple(rows) if rows else None, held[path], blob)
    live = {r for r in recs}
    looks = {k: v for k, v in looks.items() if k in live and k not in seen}
    for key, val in (("lanes", held), ("looks", looks)):
        if val:
            t[key] = val
        else:
            t.pop(key, None)
    pool = getattr(rb.cache, "posed", None) or {}
    if not rb.fitting:
        for key in [k for k in pool if k not in rb.used]:
            rb.cache.trash.append(pool.pop(key)[0])


def fill(d, body, blob, fids, eids, lineage, summary, lane, path) -> None:
    body.blob = blob
    body.version = int(body.version) + 1
    body.face_ids, body.edge_ids = fids, eids
    body.lineage = lineage
    body.summary = work.trim_summary(summary)
    body.source = {"op": "part-body", "feature": lane, "path": path}
    body.offset = [0.0, 0.0, 0.0]
    body.extent = work.extent_of(d, summary.get("bbox"))


def shows(d, t, handle, fids) -> bool:
    from app.part.rebuild import FEATURE_ID

    e = d.get(int(handle or 0))
    if e is None or e.kind != "solidbody":
        return False
    pids = set(e.face_ids)
    return any(pid in pids and set(FEATURE_ID.findall(key)) & fids for key, pid in t["names"].items())


def part_off(rb, t, recs, order, fid) -> None:
    from app.part.rebuild import flat_refs, parents_of

    d = rb.d
    lane = store.lane_of(recs[fid])
    at = order.index(fid)
    stay = {f for f in order[:at] if store.lane_of(recs[f]) == lane and recs[f]["type"] != "sketch"}
    gone = {fid}
    for f in order[at + 1:]:
        rec = recs[f]
        newer = int(f[1:]) > int(fid[1:])
        if store.lane_of(rec) != lane:
            for _slot, ref in flat_refs(rec) if newer else ():
                if ref.get("kind") == "body" and (ref.get("id") or "") == lane:
                    ref["id"] = fid
            continue
        if rec["type"] == "sketch" and not rec.get("refs"):
            continue
        ties = set(parents_of({**rec, "lane": ""}, recs))
        (gone if ties & gone or (newer and not ties & stay) else stay).add(f)
    for f in gone:
        recs[f]["lane"] = fid
    table = store.records(d)
    for f in order[at:]:
        if recs[f].get("lane") != table[f].get("lane") or recs[f].get("refs") != table[f].get("refs"):
            store.put(d, {**table[f], "lane": recs[f].get("lane") or "", "refs": recs[f].get("refs") or {}})
    C = CO.header(d)
    if lane in CO.owned(C):
        for df in C["defs"].values():
            if lane in df["lanes"]:
                df["lanes"].append(fid)
        CO.save(d, C)
    if not lane:
        if shows(d, t, t.get("body"), gone) and not shows(d, t, t.get("body"), stay):
            t.setdefault("lanes", {})[fid] = t["body"]
            t["body"] = 0
            rb.parted = True
        return
    held = t.get("lanes") or {}
    for path in [p for p in held if p.rpartition(":")[2] == lane]:
        if shows(d, t, held[path], gone) and not shows(d, t, held[path], stay):
            held[path[: len(path) - len(lane)] + fid] = held.pop(path)


def forget(doc, gone) -> None:
    d = doc.drawing
    t = store.tree(d)
    dead = set(gone)
    C = CO.header(d)
    if any(l in dead for df in C["defs"].values() for l in df["lanes"]):
        for df in C["defs"].values():
            df["lanes"] = [l for l in df["lanes"] if l not in dead]
        empty = True
        while empty:
            empty = [k for k, df in C["defs"].items() if not df["lanes"] and not df["kids"]]
            for k in empty:
                del C["defs"][k]
            for box in [C["placed"]] + [df["kids"] for df in C["defs"].values()]:
                for i in [i for i, p in box.items() if p["def"] not in C["defs"]]:
                    del box[i]
        CO.save(d, C)
    if t["order"]:
        return
    for h in [t.get("body")] + list((t.get("sides") or {}).values()) + list((t.get("lanes") or {}).values()):
        if h and d.get(h) is not None:
            d.erase_entity(h)
    t["body"] = 0
    for key in ("sides", "lanes", "looks"):
        t.pop(key, None)
    store.save_tree(d, t)


def path_of(d, handle, t=None) -> str | None:
    t = t or store.tree(d)
    h = int(handle)
    if h and h == int(t.get("body") or 0):
        return ""
    return next((p for p, v in (t.get("lanes") or {}).items() if v == h), None)


def adopt(doc, handle) -> str:
    from app.part import tree

    d = doc.drawing
    e = d.get(int(handle))
    if e is None or e.kind != "solidbody":
        raise PartError("Choose a solid body.")
    path = path_of(d, handle)
    if path is not None:
        return path
    if not e.summary.get("solids"):
        raise PartError("%s is a surface, not a solid; thicken it first." % (e.name or "This body"))
    t = store.tree(d)
    side = next((k for k, v in (t.get("sides") or {}).items() if v == e.handle), None)
    faces, edges = list(e.face_ids), list(e.edge_ids)
    if side:
        fid, _sep, piece = side.rpartition(":")
        params = {"side": {"feature": fid, "piece": int(piece)}}
    else:
        params = {"blob": e.blob, "offset": [float(v) for v in e.offset]}

    def look(t, fid):
        t.setdefault("lanes", {})[fid] = e.handle
        if side:
            t["sides"].pop(side, None)
        taken = set(t["names"].values())
        for key, rows in (("%s:b%d", faces), ("%s:eb%d", edges)):
            for i, pid in enumerate(rows):
                t["names"][key % (fid, i)] = ids.next_pid(d) if pid in taken else pid

    keep = store.tree(d)["workspace"]
    out = tree.add_feature(doc, "base_body", params, {}, None, tail(d), False, "new", look)
    if out["state"]["status"] == "error":
        raise PartError(out["state"]["message"])
    t = store.tree(d)
    if t["workspace"] != keep:
        t["workspace"] = keep
        store.save_tree(d, t)
    return out["id"]


def tail(d):
    t = store.tree(d)
    if t["rollback"] in t["order"]:
        return t["rollback"]
    return t["order"][-1] if t["order"] else ""


def demote(doc) -> str:
    d = doc.drawing
    t = store.tree(d)
    recs = store.records(d)
    mine = [f for f in t["order"] if f in recs and not store.lane_of(recs[f]) and (recs[f]["type"] != "sketch" or (recs[f].get("refs") or {}).get("face"))]
    base = next((f for f in mine if recs[f]["type"] != "sketch"), None)
    if base is None or not t.get("body"):
        raise PartError("The part has no body yet.")
    for f in mine:
        q = dict(recs[f])
        q["lane"] = base
        store.put(d, q)
    for f, rec in recs.items():
        hit = False
        refs = {}
        for slot, val in (rec.get("refs") or {}).items():
            items = val if isinstance(val, list) else [val]
            new = [{**r, "id": base} if isinstance(r, dict) and r.get("kind") == "body" and not r.get("id") else r for r in items]
            hit = hit or new != items
            refs[slot] = new if isinstance(val, list) else new[0]
        if hit:
            store.put(d, {**store.get(d, f), "refs": refs})
    t.setdefault("lanes", {})[base] = t["body"]
    t["body"] = 0
    store.save_tree(d, t)
    return base
