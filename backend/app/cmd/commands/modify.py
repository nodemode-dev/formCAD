from app.bodies import multibody
from app.cmd import jig
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import geom
from app.doc.entities import entity_from_dict
from app.part import lanes, store


NEIGHBOURS = 64
LOCKED_MSG = "The object is on a locked layer."


def targets(ctx, args) -> list:
    if "handles" in args:
        raw = args["handles"]
    elif "handle" in args:
        raw = [args["handle"]]
    else:
        raw = ctx.runner.current_selection()
    out = []
    for h in raw:
        try:
            v = int(h)
        except (TypeError, ValueError):
            raise CommandError("Invalid handle.")
        out.append(v)
    return list(dict.fromkeys(out))


def _erase(ctx, handles):
    d = ctx.d
    rows = list({e.handle: e for e in ctx.editable(handles)}.values())
    if not rows:
        return 0
    owners = dict.fromkeys(e.owner for e in rows)
    order = {name: list(d.spaces.get(name, ())) for name in owners}
    place = {name: {h: i for i, h in enumerate(order[name])} for name in owners}
    ctx.doc.last_erased = [
        {"data": e.to_dict(), "index": place[e.owner].get(e.handle, -1), "order": order[e.owner]} for e in rows
    ]
    for name in owners:
        d._rec_space(name)
    for e in rows:
        d._rec_entity(e.handle)
        del d.ents[e.handle]
    for name in owners:
        if name in d.spaces:
            d.spaces[name] = [h for h in d.spaces[name] if h in d.ents]
    return len(rows)


@command("erase", aliases=("e", "delete"), group="modify", label="Erase", description="Delete selected objects (remembered for OOPS).", menu="Modify > Erase")
def erase(ctx):
    s = yield ctx.select("Select objects")
    if s.kind != "selection" or not s.value:
        return
    n = _erase(ctx, s.value)
    if n:
        ctx.say("%d erased." % n)
    else:
        ctx.say(LOCKED_MSG)


@executes("erase")
def erase_exec(ctx, args):
    if args.get("all"):
        handles = [e.handle for e in ctx.visible_entities()]
    else:
        handles = targets(ctx, args)
    return {"erased": _erase(ctx, handles)}


class _Chain:
    def __init__(self, handles):
        ring = [None, *handles, None]
        self.after = dict(zip(ring[:-1], ring[1:]))
        self.before = dict(zip(ring[1:], ring[:-1]))

    def __contains__(self, h) -> bool:
        return h is not None and h in self.after

    def insert(self, h, prev) -> None:
        nxt = self.after[prev]
        self.after[prev] = self.before[nxt] = h
        self.after[h], self.before[h] = nxt, prev

    def handles(self) -> list:
        out, h = [], self.after[None]
        while h is not None:
            out.append(h)
            h = self.after[h]
        return out


def _spot(chain, row):
    order, i = row["order"], row["index"]
    if i < 0:
        return chain.before[None]
    for h in reversed(order[max(i - NEIGHBOURS, 0) : i]):
        if h in chain:
            return h
    for h in order[i + 1 : i + 1 + NEIGHBOURS]:
        if h in chain:
            return chain.before[h]
    return chain.before[None]


def _oops(ctx) -> int:
    d = ctx.d
    chains: dict = {}
    n = 0
    for row in sorted(ctx.doc.last_erased, key=lambda r: r["index"]):
        ent = entity_from_dict(row["data"])
        if ent.handle in d.ents or ent.owner not in d.spaces or ent.handle >= d.next_handle or d.layer(ent.layer) is None:
            continue
        if ent.owner not in chains:
            chains[ent.owner] = _Chain(d.spaces[ent.owner])
        if not d.restore_entity(ent):
            continue
        chains[ent.owner].insert(ent.handle, _spot(chains[ent.owner], row))
        n += 1
    for name, chain in chains.items():
        d.spaces[name] = chain.handles()
    return n


@command("oops", group="modify", label="Oops", description="Restore the objects removed by the last erase.", menu="")
def oops(ctx):
    n = _oops(ctx)
    ctx.say("%d object(s) restored." % n)
    yield from ()


@executes("oops")
def oops_exec(ctx, args):
    return {"restored": _oops(ctx)}


def _displace(ctx, handles, vec, up=0.0):
    """Moves objects in the plane; up is the height a person gave, which only bodies follow."""
    rows = ctx.editable(handles)
    held = _of_tree(ctx, rows)
    if held and any(abs(v) > 1e-12 for v in (*vec, up)):
        try:
            multibody.move(ctx.d, held, {"translate": [vec[0], vec[1], vec[2] + up]})
        except multibody.BodyError as err:
            raise CommandError(str(err))
    for e in rows:
        if e.handle not in held:
            ctx.d.modify(e.handle).move_by([vec[0], vec[1], vec[2] + up] if e.kind == "solidbody" else vec)
    return len(rows)


def _of_tree(ctx, rows) -> list:
    """The bodies that the feature tree makes: they move as a feature, because every change of the tree makes them anew."""
    if not store.has_part(ctx.d):
        return []
    return [e.handle for e in rows if e.kind == "solidbody" and lanes.path_of(ctx.d, e.handle) is not None]


def _vec(a, b):
    return [b[0] - a[0], b[1] - a[1], 0.0]


def _up(a, b=None) -> float:
    z = [p[2] if p is not None and len(p) > 2 else 0.0 for p in (a, b)]
    return z[1] - z[0] if b is not None else z[0]


@command("move", aliases=("m",), group="modify", label="Move", description="Translate objects by base and second point or displacement.", menu="Modify > Move")
def move(ctx):
    s = yield ctx.select("Select objects")
    if s.kind != "selection" or not s.value:
        return
    b = yield ctx.point("Specify base point", ["Displacement"])
    if b.kind == "enter" or (b.kind == "keyword"):
        d = yield ctx.point("Specify displacement", default=[0.0, 0.0, 0.0], jig=lambda q: jig.moved_items(ctx.d, s.value, [q[0], q[1], 0.0]))
        if d.kind != "point":
            return
        vec, up = [d.value[0], d.value[1], 0.0], _up(d.value)
    elif b.kind == "point":
        p = yield ctx.point("Specify second point or", base=b.value, default_text="use first point as displacement", jig=lambda q: jig.moved_items(ctx.d, s.value, _vec(b.value, q)))
        if p.kind == "point":
            vec, up = _vec(b.value, p.value), _up(b.value, p.value)
        elif p.kind == "enter":
            vec, up = [b.value[0], b.value[1], 0.0], _up(b.value)
        else:
            return
    else:
        return
    _displace(ctx, s.value, vec, up)


@executes("move")
def move_exec(ctx, args):
    handles = targets(ctx, args)
    if "delta" in args:
        vec = geom.as_pt(args["delta"])
    elif "from" in args and "to" in args:
        vec = _vec(geom.as_pt(args["from"]), geom.as_pt(args["to"]))
    else:
        raise CommandError("Give delta or from and to.")
    return {"moved": _displace(ctx, handles, vec)}


def _copies(ctx, handles, vec, count=1):
    made = []
    for k in range(1, count + 1):
        shift = [vec[0] * k, vec[1] * k, 0.0]
        for h in handles:
            e = ctx.d.get(h)
            if e is None:
                continue
            clone = e.copy_as_new()
            clone.move_by(shift)
            made.append(ctx.d.add_entity(clone, e.owner))
    return made


def _array_jig(ctx, handles, base, cursor, count, fit):
    v = _vec(base, cursor)
    if fit:
        v = [v[0] / (count - 1), v[1] / (count - 1), 0.0]
    out = []
    for k in range(1, min(count, 200)):
        out.extend(jig.moved_items(ctx.d, handles, [v[0] * k, v[1] * k, 0.0]))
    return out


@command("copy", aliases=("co", "cp"), group="modify", label="Copy", description="Copy objects repeatedly by displacement.", menu="Modify > Copy")
def copy(ctx):
    s = yield ctx.select("Select objects")
    if s.kind != "selection" or not s.value:
        return
    handles = list(s.value)
    b = yield ctx.point("Specify base point", ["Displacement"])
    if b.kind == "enter" or b.kind == "keyword":
        d = yield ctx.point("Specify displacement", default=[0.0, 0.0, 0.0], jig=lambda q: jig.moved_items(ctx.d, handles, [q[0], q[1], 0.0]))
        if d.kind != "point":
            return
        _copies(ctx, handles, [d.value[0], d.value[1], 0.0])
        return
    if b.kind != "point":
        return
    base = b.value
    batches = []
    while True:
        p = yield ctx.point("Specify second point", ["Array", "Exit", "Undo"], base=base, default="Exit", default_text="Exit", jig=lambda q: jig.moved_items(ctx.d, handles, _vec(base, q)))
        if p.kind == "enter" or (p.kind == "keyword" and p.value == "Exit"):
            return
        if p.kind == "keyword" and p.value == "Undo":
            if batches:
                for h in batches.pop():
                    ctx.d.erase_entity(h)
            else:
                ctx.say("Nothing to undo.")
            continue
        if p.kind == "keyword" and p.value == "Array":
            n = yield ctx.number("Enter number of items to array", default=2, integer=True, minimum=2, maximum=10000)
            if n.kind != "number":
                continue
            q = yield ctx.point("Specify second point", ["Fit"], base=base, jig=lambda c, cnt=n.value: _array_jig(ctx, handles, base, c, cnt, False))
            if q.kind == "keyword":
                q = yield ctx.point("Specify second point to fit array", base=base, jig=lambda c, cnt=n.value: _array_jig(ctx, handles, base, c, cnt, True))
                if q.kind != "point":
                    continue
                v = _vec(base, q.value)
                v = [v[0] / (n.value - 1), v[1] / (n.value - 1), 0.0]
            elif q.kind == "point":
                v = _vec(base, q.value)
            else:
                continue
            batches.append(_copies(ctx, handles, v, n.value - 1))
            continue
        if p.kind == "point":
            batches.append(_copies(ctx, handles, _vec(base, p.value)))
            continue
        return


@executes("copy")
def copy_exec(ctx, args):
    handles = targets(ctx, args)
    count = int(args.get("count", 1))
    if not 1 <= count <= 10000:
        raise CommandError("count must be 1 to 10000.")
    if "delta" in args:
        vec = geom.as_pt(args["delta"])
    elif "from" in args and "to" in args:
        vec = _vec(geom.as_pt(args["from"]), geom.as_pt(args["to"]))
    else:
        raise CommandError("Give delta or from and to.")
    return {"created": _copies(ctx, handles, vec, count)}


@command("select", group="modify", label="Select", description="Build a selection (window, crossing, handle, all).", menu="", undoable=False, repeatable=False)
def select(ctx):
    s = yield ctx.select("Select objects")
    if s.kind == "selection":
        ctx.doc.selection = list(s.value)
        ctx.doc.announce("selection")
        ctx.say("%d selected" % len(s.value))


@command("selectall", aliases=("ai_selall",), group="modify", label="Select All", description="Select every visible object of the editing space.", menu="Edit > Select All", undoable=False, repeatable=False)
def selectall(ctx):
    ctx.doc.selection = [e.handle for e in ctx.visible_entities()]
    ctx.doc.announce("selection")
    ctx.say("%d selected" % len(ctx.doc.selection))
    yield from ()
