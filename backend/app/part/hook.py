from app.doc import commit_hooks
from app.param import store as S
from app.part import profile, rebuild, store

PRIORITY = 80
WATCHED_TABLES = ("parameters", "sketches", "constraints")
MAX_PASSES = 4


def watched_handles(d) -> set:
    out = set()
    for rec in store.records(d).values():
        if rec["type"] == "sketch":
            sk = S.get_sketch(d, rec["params"].get("sketch") or "")
            if sk is not None:
                out.update(int(h) for h in sk["entities"])
                out.update(profile.texts_of(d, sk))
        for h in (rec.get("params") or {}).get("tools") or []:
            try:
                out.add(int(h))
            except (TypeError, ValueError):
                continue
    return out


def follow(doc, tx) -> None:
    if getattr(tx, "part_done", False):
        return
    d = doc.drawing
    if not store.has_part(d):
        return
    keys = list(tx.before)
    made = set((store.tree(d).get("lanes") or {}).values())
    lost = [k[1] for k in keys if k[0] == "e" and k[1] in made and k[1] not in d.ents]
    if lost:
        from app.part import direct

        direct.erased(doc, lost)
        return
    handles = watched_handles(d)
    hit = any((k[0] == "e" and k[1] in handles) or (k[0] == "t" and k[1] in WATCHED_TABLES) for k in keys)
    if not hit:
        return
    t = store.tree(d)
    if t["auto"]:
        rebuild.rebuild(doc)
    else:
        from app.part import tree

        tree.mark_stale(doc)


def placed(d) -> dict:
    from app.bodies import refgeo

    return {r["name"]: (r["geometry"], r["status"]) for r in refgeo.records(d)}


def follow_planes(doc, tx) -> None:
    """Reference geometry moves with the body it was taken from, and the sketches on it move along."""
    from app.bodies import planehistory, refgeo

    d = doc.drawing
    if not any(k[0] == "e" or (k[0] == "t" and k[1] in ("features", "parameters", refgeo.TABLE)) for k in list(tx.before)) or not refgeo.records(d):
        return
    moved = any(k[0] == "t" and k[1] == refgeo.TABLE for k in list(tx.before))
    used = refgeo.feature_users(d) if store.has_part(d) else {}
    for _pass in range(MAX_PASSES):
        was = placed(d)
        refgeo.rebuild(d, lambda rec: planehistory.rescue(doc, rec))
        now = placed(d)
        if not moved and now == was:
            return
        if not used or not store.tree(d)["auto"]:
            return
        rebuild.rebuild(doc)
        moved = False


commit_hooks.register(PRIORITY, follow)
commit_hooks.register(PRIORITY + 1, follow_planes)
