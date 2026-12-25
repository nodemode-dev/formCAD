from app.doc import commit_hooks
from app.doc.undo import held

MEND = 55
RELATE = 90
SKIP = "sketch_free"


def say(doc, text: str) -> None:
    runner = getattr(doc, "runner", None)
    if runner is not None:
        runner.log(text)


def mend(doc, tx) -> None:
    from app.param import mend as M

    for text in M.mend(doc, tx):
        say(doc, text)


def tx_recut(tx, key, ent) -> bool:
    was = tx.before.trait(key, "vertices") if ent.kind == "lwpolyline" else None
    return was is not None and len(was) != len(ent.vertices)


def relate(doc, tx) -> None:
    from app.param import intent
    from app.param import store as S
    from app.param.mend import RESHAPES, give_sizes

    space = str(doc.current_space or "")
    label = str(tx.label or "").upper()
    d = doc.drawing
    started = label == "PARTSKETCH"
    if not space.startswith("sketch:") and not started and S.has_constraints(d):
        from app.param import mend as M

        count = M.joins(doc, tx)
        if count:
            say(doc, "%d relation(s) added." % count)
        return
    if not (space.startswith("sketch:") or started) or not S.sketches(d):
        return
    fresh, changed = [], []
    for key, was in list(held(tx.before)):
        ent = d.get(key[1]) if key[0] == "e" else None
        if ent is None or not str(ent.owner).startswith("sketch:") or not started and ent.owner != space:
            continue
        if was is None or started and tx.before.trait(key, "owner") != ent.owner:
            fresh.append(key[1])
        elif label.startswith(RESHAPES) or tx_recut(tx, key, ent):
            changed.append(key[1])
    if not fresh and not changed:
        return
    runner = getattr(doc, "runner", None)
    memory = runner.memory if runner is not None else {}
    free = memory.pop(SKIP, False) if fresh else False
    if free or not S.settings(d).get("sketch_infer", 1):
        return
    count = intent.relate(d, sorted(fresh + changed), label, origin=bool(fresh))
    if count:
        say(doc, "%d relation(s) added." % count)
    if label.startswith(("FILLET", "CHAMFER")):
        names = give_sizes(doc, tx)
        if names:
            say(doc, "Dimensions added: %s." % ", ".join(names))


commit_hooks.register(MEND, mend)
commit_hooks.register(RELATE, relate)
