import copy
import threading

from app.cmd import jig
from app.cmd.commands import modify
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import blockdefs, geom, groups
from app.doc.blockio import MERGED_TABLES
from app.doc.entities import entity_from_dict
from app.doc.kinds.drawannlink import LINK_FIELDS
from app.param.units import INSUNITS_MM, mm_per_unit
from app.doc.model import SPACE_MODEL, Drawing, block_space, layout_space
from app.render import looks
from app.solid import blobs, work

TIED = ("drawview",)
BODIES = ("solidbody", "meshbody")
SHEET_ONLY = ("viewport",)
_lock = threading.Lock()
_held: dict = {}


def _names(value, out) -> None:
    if isinstance(value, str):
        out.add(value.casefold())
    elif isinstance(value, dict):
        for v in value.values():
            _names(v, out)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _names(v, out)


def _mentions(e, layers, out) -> None:
    layers.add(e.layer.casefold())
    if e.kind == "line":
        out.add(str(e.linetype).casefold())
        return
    row = e.as_row()
    row.pop("kind", None)
    _names(row, out)
    for a in getattr(e, "attributes", None) or ():
        if isinstance(a, dict) and a.get("layer"):
            layers.add(str(a["layer"]).casefold())


def _blocks_of(d, entities) -> list:
    seen: dict = {}
    stack = [b for e in entities for b in blockdefs.used_blocks(e)]
    while stack:
        rec = d.table_get("blocks", stack.pop())
        if rec is None or rec["name"] in seen:
            continue
        seen[rec["name"]] = rec
        for child in d.entities(block_space(rec["name"])):
            stack.extend(blockdefs.used_blocks(child))
    return list(seen.values())


def _arrow_blocks(d, names) -> list:
    out = []
    for table in ("dimstyles", "mleaderstyles"):
        for rec in d.tables[table].values():
            if rec["name"].casefold() in names:
                used: set = set()
                _names(rec, used)
                out.extend(b for b in d.tables["blocks"].values() if b["name"].casefold() in used)
    return out


def gather(src, handles) -> Drawing:
    rows = [e for h in handles if (e := src.get(h)) is not None]
    place = {h: i for name in dict.fromkeys(e.owner for e in rows) for i, h in enumerate(src.spaces.get(name, ()))}
    rows.sort(key=lambda e: place.get(e.handle, 0))
    out = Drawing(src.metric)
    out.header = copy.deepcopy(src.header)
    layers: set = set()
    names: set = set()
    for e in rows:
        _mentions(e, layers, names)
        twin = e.copy_as_new()
        out.ents[e.handle] = twin
        twin.handle = e.handle
        twin.owner = SPACE_MODEL
        out._spaces.append(SPACE_MODEL, e.handle)
    solid = [e for e in rows if e.kind in BODIES]
    if solid:
        want = {(blobs.part_path(e.blob) if e.kind == "solidbody" else "%s%s.fmesh" % (blobs.MESH_DIR, e.blob)) for e in solid}
        want.update(blobs.PICTURE_DIR + n for n in looks.mentions([e.skin for e in solid]))
        out.blobs.update({n: src.blobs[n] for n in want if n in src.blobs})
    out.next_handle = max(src.next_handle, out.next_handle)
    blocks = {r["name"]: r for r in _blocks_of(src, rows)}
    for rec in _arrow_blocks(src, names):
        blocks.setdefault(rec["name"], rec)
    for name, rec in blocks.items():
        out.tables["blocks"].put(copy.deepcopy(rec))
        out.ensure_space(block_space(name))
        for child in src.entities(block_space(name)):
            _mentions(child, layers, names)
            out.add_entity(child.copy_as_new(), block_space(name))
    for name in layers:
        rec = src.layer(name)
        if rec is not None:
            _names({k: v for k, v in rec.items() if k != "name"}, names)
    for _pass in range(2):
        for table in MERGED_TABLES[1:]:
            for rec in src.tables[table].values():
                if rec["name"].casefold() in names:
                    _names(rec, names)
    for table in MERGED_TABLES:
        want = layers if table == "layers" else names
        out.tables[table].load_list([copy.deepcopy(r) for r in src.tables[table].values() if r["name"].casefold() in want])
    held = {e.handle for e in rows}
    for g in groups.all_groups(src):
        if len(g["members"]) and held.issuperset(g["members"]):
            out.table_set("groups", copy.deepcopy(g))
    return out


def _corner(d) -> list:
    box = d.extents(SPACE_MODEL)
    if box is None:
        for e in d.entities(SPACE_MODEL):
            box = e.bounds()
            if box is not None:
                break
    return [box[0], box[1], 0.0] if box else [0.0, 0.0, 0.0]


def hold(ctx, handles, base=None) -> int:
    d = gather(ctx.d, handles)
    count = len(d.spaces[SPACE_MODEL])
    if not count:
        raise CommandError("Select at least one object to copy.")
    with _lock:
        _held.clear()
        _held.update(drawing=d, base=geom.as_pt(base) if base is not None else _corner(d), doc=ctx.doc.id, metric=ctx.d.metric, units=ctx.d.header.get("INSUNITS", 0))
    return count


def held() -> dict:
    with _lock:
        clip = dict(_held)
    if not clip:
        raise CommandError("There is nothing to paste. Copy some objects first.")
    return clip


def _relink(e, twins) -> None:
    e.reactors = [{**r, "hatch": twins[r["hatch"]]} for r in e.reactors or () if isinstance(r, dict) and r.get("hatch") in twins]
    if e.kind == "hatch":
        sources = [s for loop in e.loops for s in loop.get("sources") or ()]
        whole = bool(sources) and all(s in twins for s in sources)
        for loop in e.loops:
            if loop.get("sources"):
                loop["sources"] = [twins[s] for s in loop["sources"]] if whole else []
        e.associative = e.associative and whole
    elif e.kind == "dimension":
        e.associativity = {k: {**v, "h": twins[v["h"]]} for k, v in (e.associativity or {}).items() if v.get("h") in twins}
    elif e.kind == "viewport":
        e.clip_source = twins.get(e.clip_source, 0)
    for name, _slot in LINK_FIELDS.get(e.kind, ()):
        link = getattr(e, name)
        setattr(e, name, {**link, "h": twins[link["h"]]} if link and link.get("h") in twins else {})


def _bring_tables(ctx, clip_d) -> dict:
    d = ctx.d
    for table in MERGED_TABLES:
        for rec in clip_d.tables[table].values():
            if not d.tables[table].has(rec["name"]):
                d.table_set(table, copy.deepcopy(rec))
    names: dict = {}
    fresh = []
    for rec in clip_d.tables["blocks"].values():
        name = rec["name"]
        if d.tables["blocks"].has(name):
            if not name.startswith("*"):
                names[name.casefold()] = d.table_get("blocks", name)["name"]
                continue
            name = d.tables["blocks"].first_free(name.rstrip("0123456789"))
        names[rec["name"].casefold()] = name
        fresh.append((rec, name))
        made = copy.deepcopy(rec)
        made["name"] = name
        d.table_set("blocks", made)
        d.ensure_space(block_space(name))
    for rec, name in fresh:
        for child in list(clip_d.entities(block_space(rec["name"]))):
            twin = entity_from_dict(child.to_dict())
            twin.handle = 0
            _rename_blocks(twin, names)
            _relink(twin, {})
            d.add_entity(twin, block_space(name))
    return names


def _rename_blocks(e, names) -> None:
    if e.kind in ("insert", "dimension", "mleader") and getattr(e, "block", ""):
        e.block = names.get(e.block.casefold(), e.block)
    if e.kind == "mleader":
        for part in e.more_blocks or ():
            if isinstance(part, dict) and part.get("block"):
                part["block"] = names.get(part["block"].casefold(), part["block"])


def _pastable(ctx, clip, space) -> tuple:
    rows = list(clip["drawing"].entities(SPACE_MODEL))
    away = clip["doc"] != ctx.doc.id
    on_sheet = space.startswith(layout_space(""))
    keep = [e for e in rows if not (away and (e.kind in TIED or e.kind in BODIES and space != SPACE_MODEL)) and (on_sheet or e.kind not in SHEET_ONLY)]
    return keep, len(rows) - len(keep)


def _settle_body(d, clip_d, e, twin) -> None:
    k = mm_per_unit(clip_d) / mm_per_unit(d)
    twin.offset = [float(v) * k for v in twin.offset]
    looks.moved_in(d, e, twin)
    looks.rescale(twin, k)
    twin.source = {"op": "copy", "from": e.name}
    twin.extent = work.extent_of(d, (twin.summary or {}).get("bbox"))


def place(ctx, clip, vec, space=None) -> dict:
    d = ctx.d
    space = space or ctx.doc.current_space
    rows, left = _pastable(ctx, clip, space)
    if not rows:
        raise CommandError("None of the copied objects can be pasted here.")
    if space.startswith(block_space("")):
        editing = space[len(block_space("")):].removeprefix("*BEDIT$")
        for e in rows:
            if any(blockdefs.reaches(clip["drawing"], b, editing) or b.casefold() == editing.casefold() for b in blockdefs.used_blocks(e)):
                raise CommandError('Block "%s" would contain itself.' % editing)
    kept = [n for n in (r["name"] for r in clip["drawing"].tables["blocks"].values()) if not n.startswith("*") and d.tables["blocks"].has(n)] if clip["doc"] != ctx.doc.id else []
    names = _bring_tables(ctx, clip["drawing"])
    twins: dict = {}
    made = []
    away = clip["doc"] != ctx.doc.id
    if away:
        for name, data in clip["drawing"].blobs.items():
            d.blobs.setdefault(name, data)
    for e in rows:
        twin = e.copy_as_new()
        if away and e.kind in BODIES:
            _settle_body(d, clip["drawing"], e, twin)
        twin.move_by(vec)
        _rename_blocks(twin, names)
        try:
            twins[e.handle] = d.add_entity(twin, space)
        except ValueError as err:
            raise CommandError(str(err))
        made.append(twin)
    for twin in made:
        _relink(twin, twins)
    for g in groups.all_groups(clip["drawing"]):
        members = [twins[h] for h in g["members"] if h in twins]
        if len(members) == len(g["members"]):
            groups.create(d, members, None, g.get("description", ""), g.get("selectable", True))
    out = {"created": [e.handle for e in made], "left_out": left, "kept_blocks": kept}
    if left:
        ctx.say("%d object(s) could not be pasted here." % left)
    if kept:
        ctx.say("This drawing already has %s; its own definition is used." % ", ".join(kept[:5]))
    if clip["units"] != d.header.get("INSUNITS", 0) and clip["doc"] != ctx.doc.id:
        ctx.say("The two drawings use different units. The objects keep their numbers.")
    return out


def _as_block(ctx, clip, at) -> dict:
    d = ctx.d
    space = ctx.doc.current_space
    base = clip["base"]
    name = d.tables["blocks"].first_free("Pasted")
    d.define_block(name, [0.0, 0.0, 0.0])
    if clip["units"]:
        d.modify_record("blocks", name)["insunits"] = clip["units"]
    try:
        out = place(ctx, clip, [-base[0], -base[1], 0.0], block_space(name))
    except CommandError:
        d.table_remove("blocks", name)
        raise
    scale = _unit_factor(clip["units"], d.header.get("INSUNITS", 0)) if clip["doc"] != ctx.doc.id else 1.0
    ins = blockdefs.new_insert(d, name, at, [scale, scale, scale])
    ctx.stamp(ins)
    h = d.add_entity(ins, space)
    return {"created": [h], "block": name, "scale": scale, "left_out": out["left_out"]}


def _unit_factor(a, b) -> float:
    return INSUNITS_MM[a] / INSUNITS_MM[b] if a in INSUNITS_MM and b in INSUNITS_MM else 1.0


def _picked(ctx):
    now = ctx.runner.current_selection()
    if now:
        return now
    s = yield ctx.select("Select objects")
    return list(s.value) if s.kind == "selection" else []


def _say_held(ctx, n) -> None:
    ctx.say("%d object%s copied to the clipboard." % (n, "" if n == 1 else "s"))


def _take(ctx, cut, ask) -> None:
    base = None
    if ask:
        p = yield ctx.point("Specify base point", default=[0.0, 0.0, 0.0])
        if p.kind not in ("point", "enter"):
            return
        base = p.value if p.kind == "point" else [0.0, 0.0, 0.0]
    handles = yield from _picked(ctx)
    if not handles:
        return
    _finish_take(ctx, handles, cut, base)


def _finish_take(ctx, handles, cut, base) -> dict:
    if cut:
        free = [e.handle for e in ctx.editable(handles)]
        if len(free) < len(handles):
            ctx.say("%d object(s) on a locked layer were not cut." % (len(handles) - len(free)))
        handles = free
    n = hold(ctx, handles, base)
    if cut:
        modify._erase(ctx, handles)
    _say_held(ctx, n)
    return {"copied": n, "base": held()["base"], "erased": n if cut else 0}


def _take_exec(ctx, args, cut) -> dict:
    return _finish_take(ctx, modify.targets(ctx, args), cut, args.get("base"))


@command("copyclip", group="edit", label="Copy", description="Copy the selected objects to the clipboard, ready to paste into this or another drawing.", menu="Edit > Copy", undoable=False)
def copyclip(ctx):
    yield from _take(ctx, False, False)


@executes("copyclip")
def copyclip_exec(ctx, args):
    return _take_exec(ctx, args, False)


@command("copybase", group="edit", label="Copy with Base Point", description="Copy objects to the clipboard with a base point you pick.", menu="Edit > Copy with Base Point", undoable=False)
def copybase(ctx):
    yield from _take(ctx, False, True)


@executes("copybase")
def copybase_exec(ctx, args):
    if args.get("base") is None:
        raise CommandError("Give base as [x, y].")
    return _take_exec(ctx, args, False)


@command("cutclip", group="edit", label="Cut", description="Move the selected objects to the clipboard.", menu="Edit > Cut")
def cutclip(ctx):
    yield from _take(ctx, True, False)


@executes("cutclip")
def cutclip_exec(ctx, args):
    return _take_exec(ctx, args, True)


@command("cutbase", group="edit", label="Cut with Base Point", description="Move objects to the clipboard with a base point you pick.", menu="Edit > Cut with Base Point")
def cutbase(ctx):
    yield from _take(ctx, True, True)


@executes("cutbase")
def cutbase_exec(ctx, args):
    if args.get("base") is None:
        raise CommandError("Give base as [x, y].")
    return _take_exec(ctx, args, True)


def _shift(clip, p) -> list:
    return [p[0] - clip["base"][0], p[1] - clip["base"][1], 0.0]


def _ghost(clip):
    d = clip["drawing"]
    handles = list(d.spaces[SPACE_MODEL])
    return lambda q: jig.moved_items(d, handles, _shift(clip, q))


@command("pasteclip", group="edit", label="Paste", description="Paste the objects on the clipboard at a point.", menu="Edit > Paste")
def pasteclip(ctx):
    clip = held()
    p = yield ctx.point("Specify insertion point", jig=_ghost(clip))
    if p.kind == "point":
        place(ctx, clip, _shift(clip, p.value))


@executes("pasteclip")
def pasteclip_exec(ctx, args):
    clip = held()
    at = geom.as_pt(args["point"]) if args.get("point") is not None else clip["base"]
    return place(ctx, clip, _shift(clip, at))


@command("pasteorig", group="edit", label="Paste to Original Coordinates", description="Paste the objects on the clipboard at the coordinates they were copied from.", menu="Edit > Paste to Original Coordinates")
def pasteorig(ctx):
    place(ctx, held(), [0.0, 0.0, 0.0])
    yield from ()


@executes("pasteorig")
def pasteorig_exec(ctx, args):
    return place(ctx, held(), [0.0, 0.0, 0.0])


@command("pasteblock", group="edit", label="Paste as Block", description="Paste the objects on the clipboard as one block, scaled to the units of this drawing.", menu="Edit > Paste as Block")
def pasteblock(ctx):
    clip = held()
    p = yield ctx.point("Specify insertion point", jig=_ghost(clip))
    if p.kind == "point":
        _as_block(ctx, clip, p.value)


@executes("pasteblock")
def pasteblock_exec(ctx, args):
    clip = held()
    return _as_block(ctx, clip, geom.as_pt(args["point"]) if args.get("point") is not None else clip["base"])
