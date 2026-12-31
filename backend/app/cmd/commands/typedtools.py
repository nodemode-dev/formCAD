import copy
import json
import math
import os

from app.cmd import ucs
from app.cmd.context import CommandError
from app.cmd.registry import COMMANDS, command, executes, resolve
from app.core import textfile
from app.doc import find as F
from app.doc import layerops as LO
from app.doc import qselect as Q
from app.doc import spelling as S

FILTER_OPTIONS = ["Add", "Or", "Not", "List", "Clear", "Save", "Restore", "Delete", "From selected", "Apply"]
FILTER_STORE = "OBJECTFILTERS"
JOINS = {"Add": "and", "Or": "or", "Not": "not"}
NUMERIC_OPS = ["=", "<>", ">", "<", "*"]


def many(n: int, word: str) -> str:
    return "%d %s" % (n, word if n == 1 else word + "s")


def guard(fn):
    def run(ctx, args):
        try:
            return fn(ctx, args)
        except (LO.LayerError, S.SpellingError, Q.QSelectError) as err:
            raise CommandError(str(err))

    run.__name__ = fn.__name__
    return run


# FILTER


def _condition(raw) -> dict:
    if not isinstance(raw, dict):
        raise CommandError("A condition has a kind, a property, an operator and a value.")
    kind = str(raw.get("kind") or "").strip().lower()
    prop = str(raw.get("property") or "").strip().lower().replace(" ", "_")
    op = str(raw.get("operator") or "=")
    if not kind and not prop:
        raise CommandError("A condition needs a kind or a property.")
    if prop and not any(p[0] == prop for p in Q.props_for(kind or None)):
        if not kind and any(p[0] == prop for rows in Q.BY_KIND.values() for p in rows):
            pass
        else:
            raise CommandError("Unknown property %s. Use one of %s." % (prop, ", ".join(p[0] for p in Q.props_for(kind or None))))
    if op not in Q.OPERATORS:
        raise CommandError("The operator must be =, <>, >, < or *.")
    join = str(raw.get("join") or "and").lower()
    if join not in ("and", "or", "not"):
        raise CommandError("Conditions are joined by and, or or not.")
    return {"kind": kind, "property": prop, "operator": op, "value": str(raw.get("value", "")), "join": join}


def _holds(ent, c) -> bool:
    if c["kind"] and ent.kind != c["kind"]:
        return False
    if not c["property"]:
        return True
    prop = next((p for p in Q.props_for(ent.kind) if p[0] == c["property"]), None)
    return prop is not None and Q.matches(prop[2](ent), c["operator"], c["value"].strip())


def _passes(ent, conditions) -> bool:
    ok = None
    for c in conditions:
        hit = _holds(ent, c)
        if ok is None:
            ok = not hit if c["join"] == "not" else hit
        elif c["join"] == "or":
            ok = ok or hit
        elif c["join"] == "not":
            ok = ok and not hit
        else:
            ok = ok and hit
    return bool(ok)


def _in_words(c, first) -> str:
    lead = {"and": "" if first else "and ", "or": "" if first else "or ", "not": "not " if first else "and not "}[c["join"]]
    test = "%s %s %s" % (c["property"], c["operator"], c["value"]) if c["property"] else "any"
    return "%s%s: %s" % (lead, c["kind"] or "object", test)


def _stored(ctx) -> dict:
    try:
        got = json.loads(str(ctx.d.header.get(FILTER_STORE) or "{}"))
        return got if isinstance(got, dict) else {}
    except ValueError:
        return {}


def _find_stored(ctx, name) -> str:
    key = next((k for k in _stored(ctx) if k.casefold() == str(name).strip().casefold()), "")
    if not key:
        raise CommandError('Cannot find the filter "%s".' % str(name).strip())
    return key


def _apply_filter(ctx, conditions, scope="all", append=False) -> dict:
    if not conditions:
        raise CommandError("The filter has no condition yet. Use Add.")
    held = set(ctx.doc.selection)
    pool = [e for e in ctx.visible_entities() if scope != "selection" or e.handle in held]
    found = [e.handle for e in pool if _passes(e, conditions)]
    if append:
        found = list(dict.fromkeys(list(ctx.doc.selection) + found))
    ctx.doc.selection = found
    ctx.doc.announce("selection")
    ctx.say("%s selected." % many(len(found), "object"))
    return {"handles": found, "count": len(found)}


def _from_object(ent) -> list:
    out = [{"kind": ent.kind, "property": "", "operator": "=", "value": "", "join": "and"}]
    keep = {"layer", "color", "linetype", "height", "style", "block", "pattern", "radius"}
    for pid, _label, get, _src in Q.props_for(ent.kind):
        v = get(ent) if pid in keep else None
        if v not in (None, ""):
            out.append({"kind": "", "property": pid, "operator": "=", "value": "%.12g" % v if isinstance(v, float) else str(v), "join": "and"})
    return out


@command("filter", aliases=("fi",), group="edit", label="Filter", description="Select objects by several conditions joined with and, or and not. Filters can be saved by name.", menu="Edit > Filter", undoable=True, repeatable=True)
def filter_cmd(ctx):
    conditions = ctx.mem.setdefault("filter", [])
    while True:
        if conditions:
            ctx.say("; ".join(_in_words(c, i == 0) for i, c in enumerate(conditions)))
        r = yield ctx.keyword("Enter a filter option", FILTER_OPTIONS, "Apply" if conditions else "Add")
        if r.kind != "keyword":
            return
        k = r.value
        try:
            if k in JOINS:
                kind = yield ctx.word("Enter object type, such as line, text or insert", ["Any"], "Any")
                kind_text = "" if kind.kind != "text" or str(kind.value).lower() == "any" else str(kind.value)
                names = [p[0] for p in Q.props_for(kind_text.lower() or None)]
                prop = yield ctx.word("Enter property (%s)" % ", ".join(names), ["None"], "None" if kind_text else "layer")
                pid = "" if prop.kind != "text" or str(prop.value).lower() == "none" else str(prop.value)
                op = value = ""
                if pid:
                    o = yield ctx.keyword("Enter operator", NUMERIC_OPS, "=")
                    op = str(o.value) if o.kind == "keyword" else "="
                    v = yield ctx.text("Enter value")
                    value = str(v.value) if v.kind == "text" else ""
                conditions.append(_condition({"kind": kind_text, "property": pid, "operator": op, "value": value, "join": JOINS[k]}))
            elif k == "List":
                for name, rows in sorted(_stored(ctx).items()):
                    ctx.say("%s: %s" % (name, "; ".join(_in_words(c, i == 0) for i, c in enumerate(rows))))
                ctx.say("%s saved." % many(len(_stored(ctx)), "filter"))
            elif k == "Clear":
                conditions.clear()
            elif k == "From selected":
                s = yield ctx.entity("Select an object to take the conditions from")
                e = ctx.d.get(int(s.value["handle"])) if s.kind == "entity" else None
                if e is not None:
                    conditions[:] = _from_object(e)
            elif k in ("Save", "Restore", "Delete"):
                n = yield ctx.text("Enter filter name")
                if n.kind != "text":
                    continue
                if k == "Save":
                    _save_filter(ctx, n.value, conditions)
                elif k == "Restore":
                    conditions[:] = copy.deepcopy(_stored(ctx)[_find_stored(ctx, n.value)])
                else:
                    _drop_filter(ctx, n.value)
            else:
                s = yield ctx.select("Select objects to filter, or press Enter for the whole drawing")
                if s.kind == "selection" and s.value:
                    ctx.doc.selection = list(s.value)
                    _apply_filter(ctx, conditions, "selection")
                else:
                    _apply_filter(ctx, conditions)
                return
        except CommandError as err:
            ctx.say(str(err))


def _save_filter(ctx, name, conditions) -> None:
    n = str(name).strip()
    if not n or not conditions:
        raise CommandError("A saved filter needs a name and at least one condition.")
    store = _stored(ctx)
    store[next((k for k in store if k.casefold() == n.casefold()), n)] = copy.deepcopy(conditions)
    ctx.d.set_header(FILTER_STORE, json.dumps(store))
    ctx.say('Filter "%s" saved.' % n)


def _drop_filter(ctx, name) -> None:
    store = _stored(ctx)
    del store[_find_stored(ctx, name)]
    ctx.d.set_header(FILTER_STORE, json.dumps(store))


@executes("filter")
@guard
def filter_exec(ctx, args):
    act = str(args.get("action", "apply")).lower()
    if act == "list":
        return {"filters": _stored(ctx)}
    if act == "delete":
        _drop_filter(ctx, args.get("name", ""))
        return {"filters": sorted(_stored(ctx))}
    if args.get("conditions"):
        conditions = [_condition(c) for c in args["conditions"]]
        if args.get("name"):
            _save_filter(ctx, args["name"], conditions)
    elif args.get("name"):
        conditions = _stored(ctx)[_find_stored(ctx, args["name"])]
    else:
        raise CommandError("Give conditions, or the name of a saved filter.")
    if act == "save":
        return {"filters": sorted(_stored(ctx))}
    return _apply_filter(ctx, conditions, str(args.get("scope", "all")), bool(args.get("append")))


# SPELL


def _spots(ctx, handles, dic, own) -> list:
    out = []
    ents = [ctx.d.get(h) for h in handles] if handles else list(ctx.visible_entities())
    for e in ents:
        if e is None or ctx.locked(e):
            continue
        for i, (get, _put) in enumerate(F.slots(e)):
            for a, b, w in S.spans(get()):
                if S.wrong(dic, w, own):
                    out.append({"handle": e.handle, "slot": i, "start": a, "end": b, "word": w})
    return out


def _put_word(ctx, spot, new) -> bool:
    e = ctx.d.modify(spot["handle"])
    get, put = F.slots(e)[spot["slot"]]
    text = get()
    if text[spot["start"]:spot["end"]] != spot["word"]:
        return False
    put(text[: spot["start"]] + new + text[spot["end"]:])
    return True


def _shift(spots, done, new) -> None:
    by = len(new) - len(done["word"])
    for s in spots:
        if s["handle"] == done["handle"] and s["slot"] == done["slot"] and s["start"] > done["start"]:
            s["start"] += by
            s["end"] += by


@command("spell", aliases=("sp", "checkspelling"), group="edit", label="Check Spelling", description="Check the words of texts, tables, attributes and dimensions, one at a time, with suggestions.", menu="Tools > Check Spelling")
def spell_cmd(ctx):
    s = yield ctx.select("Select objects to check, or press Enter for the whole drawing")
    handles = list(s.value) if s.kind == "selection" else []
    try:
        dic = S.load(ctx.mem.get("spell_language", ""))
    except S.SpellingError as err:
        raise CommandError(str(err))
    if dic.simple:
        ctx.say("No dictionary was found on this computer. A short English word list is used, so some right words will be shown.")
    own = S.own_words()
    spots = _spots(ctx, handles, dic, own)
    changes: dict = {}
    skipped = set()
    changed = 0
    left = 0
    while spots:
        at = spots.pop(0)
        w = at["word"]
        if w.casefold() in skipped or w.casefold() in own:
            continue
        if w in changes:
            if _put_word(ctx, at, changes[w]):
                _shift(spots, at, changes[w])
                changed += 1
            continue
        near = dic.suggest(w)
        ctx.say('Not in the dictionary: "%s"%s' % (w, ". Suggestions: " + ", ".join("%d %s" % (i + 1, x) for i, x in enumerate(near)) if near else ""))
        r = yield ctx.word("Type the right word or the number of a suggestion", ["Ignore", "iGnore all", "All", "Learn", "eXit"], "1" if near else "Ignore")
        if r.kind == "keyword":
            if r.value == "eXit":
                left = len(spots) + 1
                break
            if r.value == "Ignore":
                continue
            if r.value == "iGnore all":
                skipped.add(w.casefold())
                continue
            if r.value == "Learn":
                S.add_own_word(w)
                own.add(w.casefold())
                continue
            t = yield ctx.word("Change every one to", [], near[0] if near else None)
            if t.kind != "text":
                continue
            new = _choice(str(t.value), near)
            changes[w] = new
        elif r.kind == "text":
            new = _choice(str(r.value), near)
        else:
            continue
        if new != w and _put_word(ctx, at, new):
            _shift(spots, at, new)
            changed += 1
    ctx.say("Spelling check complete. %s changed%s." % (many(changed, "word"), ", %d left" % left if left else ""))


def _choice(text: str, near: list) -> str:
    t = text.strip()
    return near[int(t) - 1] if t.isdigit() and 0 < int(t) <= len(near) else t


@executes("spell")
@guard
def spell_exec(ctx, args):
    act = str(args.get("action", "check")).lower()
    if act == "languages":
        return {"languages": sorted(S.available()), "folder": S.own_folder()}
    if act == "learn":
        for w in args.get("words") or [args.get("word", "")]:
            if str(w).strip():
                S.add_own_word(str(w))
        return {"learned": sorted(S.own_words())}
    lang = str(args.get("language", ""))
    dic = S.load(lang)
    ctx.mem["spell_language"] = lang
    spots = _spots(ctx, [int(h) for h in args.get("handles") or []], dic, S.own_words())
    if act == "replace":
        table = {str(k): str(v) for k, v in (args.get("changes") or {}).items()}
        n = 0
        while spots:
            at = spots.pop(0)
            new = table.get(at["word"])
            if new is not None and _put_word(ctx, at, new):
                _shift(spots, at, new)
                n += 1
        return {"changed": n}
    if act != "check":
        raise CommandError("Use check, replace, learn or languages.")
    words: dict = {}
    for s in spots:
        row = words.setdefault(s["word"], {"word": s["word"], "count": 0, "handles": []})
        row["count"] += 1
        if s["handle"] not in row["handles"]:
            row["handles"].append(s["handle"])
    for row in list(words.values())[:200]:
        row["suggestions"] = dic.suggest(row["word"])
    ctx.say("%s not in the dictionary." % many(len(words), "word"))
    return {"dictionary": dic.name, "short": dic.simple, "words": list(words.values())}


# LAYTRANS


def _targets(ctx, path) -> list:
    from app.cmd import barred
    from app.doc import container
    from app.interchange import dxfcommon, files

    why = barred.open_refusal(path)
    if why:
        raise CommandError(why)
    try:
        if str(path).lower().endswith(".fcad"):
            d = container.load(os.path.realpath(os.path.expanduser(str(path))))[0]
        else:
            d = files.read_any(str(path))[0]
    except (container.ContainerError, dxfcommon.InterchangeError, OSError) as err:
        raise CommandError("Cannot read the layers of %s: %s" % (path, err))
    return [copy.deepcopy(r) for r in d.tables["layers"].values()]


def _translate(ctx, mapping, targets, by_layer=False) -> dict:
    d = ctx.d
    known = {r["name"].casefold(): r for r in targets}
    moved, renamed, made = 0, [], []
    for old, new in mapping.items():
        src = d.tables["layers"].get(str(old))
        if src is None:
            raise CommandError('Cannot find layer "%s".' % old)
        new = str(new).strip()
        want = known.get(new.casefold())
        if src["name"].casefold() == new.casefold():
            want = want or src
        elif d.tables["layers"].get(new) is not None:
            moved += LO.merge_layers(d, [src["name"]], new)["moved"]
        elif src["name"] == "0":
            LO.create_layer(d, new)
            made.append(new)
            moved += LO.move_objects(d, [h for h, e in list(d.ents.items()) if (e.layer or "0") == "0"], new).get("moved", 0)
        else:
            LO.rename_layer(d, src["name"], new)
        renamed.append([str(old), new])
        if want is not None:
            _take_look(d, new, want)
        if by_layer:
            for h in [h for h, e in d.ents.items() if (e.layer or "0").casefold() == new.casefold() and (e.color != 256 or e.linetype.lower() != "bylayer" or e.lineweight != -1)]:
                e = d.modify(h)
                e.color, e.linetype, e.lineweight = 256, "ByLayer", -1
    ctx.say("%s translated." % many(len(renamed), "layer"))
    return {"translated": renamed, "moved": moved}


def _take_look(d, name, want) -> None:
    rec = d.modify_record("layers", d.layer(name)["name"])
    for key in ("color", "lineweight", "transparency", "plot", "description", "plot_style"):
        if key in want:
            rec[key] = want[key]
    if d.tables["linetypes"].get(str(want.get("linetype"))) is not None:
        rec["linetype"] = want["linetype"]


def _same_names(ctx, targets, mapping) -> int:
    names = {r["name"].casefold(): r["name"] for r in targets}
    n = 0
    for r in ctx.d.tables["layers"].values():
        if r["name"].casefold() in names and r["name"] not in mapping:
            mapping[r["name"]] = names[r["name"].casefold()]
            n += 1
    return n


def _read_map(path) -> dict:
    from app.cmd import barred

    why = barred.open_refusal(path)
    if why:
        raise CommandError(why)
    out = {}
    try:
        with open(path, "r", encoding=textfile.encoding_of(path)) as fh:
            for line in fh.read(4_000_000).splitlines():
                a, sep, b = line.partition(";" if ";" in line else ",")
                if sep and a.strip() and b.strip():
                    out[a.strip().strip('"')] = b.strip().strip('"')
    except (OSError, UnicodeDecodeError) as err:
        raise CommandError("Cannot read the list: %s" % err)
    return out


def _write_map(path, mapping) -> str:
    from app.core import outputs
    from app.doc import container

    try:
        full = outputs.checked(path if str(path).lower().endswith(".csv") else str(path) + ".csv", (".csv",))
        container.atomic_write(full, ("".join('"%s","%s"\n' % kv for kv in mapping.items())).encode("utf-8"), 0o644)
    except (outputs.OutputRefused, OSError) as err:
        raise CommandError(str(err))
    return full


def _expand(ctx, spec, target, mapping) -> int:
    names = LO.match_names(ctx.d, spec) if any(c in spec for c in "*?,") else [r["name"] for r in [ctx.d.tables["layers"].get(spec.strip())] if r]
    if not names:
        raise CommandError('Cannot find layer "%s".' % spec.strip())
    for n in names:
        mapping[n] = target
    return len(names)


@command("laytrans", group="format", label="Layer Translator", description="Turn the layers of this drawing into the layers of another drawing or of a list.", menu="Tools > CAD Standards > Layer Translator")
def laytrans_cmd(ctx):
    mapping: dict = {}
    targets: list = []
    while True:
        r = yield ctx.keyword("Enter an option", ["Load", "Map", "SAme names", "List", "Read list", "Write list", "Translate"], "Translate" if mapping else "Load")
        if r.kind != "keyword":
            return
        k = r.value
        try:
            if k == "Load":
                t = yield ctx.text("Enter name of the drawing file with the layers to use")
                if t.kind == "text":
                    targets = _targets(ctx, str(t.value).strip())
                    ctx.say("%s read: %s" % (many(len(targets), "layer"), ", ".join(x["name"] for x in targets[:30])))
            elif k == "Map":
                a = yield ctx.text("Enter layer name(s) of this drawing")
                if a.kind != "text":
                    continue
                b = yield ctx.text("Enter new layer name")
                if b.kind == "text":
                    ctx.say("%s mapped." % many(_expand(ctx, str(a.value), str(b.value).strip(), mapping), "layer"))
            elif k == "SAme names":
                ctx.say("%s mapped." % many(_same_names(ctx, targets, mapping), "layer"))
            elif k == "List":
                for a, b in mapping.items():
                    ctx.say("%s = %s" % (a, b))
                ctx.say("Not mapped: %s" % (", ".join(r["name"] for r in ctx.d.tables["layers"].values() if r["name"] not in mapping) or "none"))
            elif k == "Read list":
                t = yield ctx.text("Enter name of the list file")
                if t.kind == "text":
                    for a, b in _read_map(str(t.value).strip()).items():
                        if ctx.d.tables["layers"].get(a) is not None:
                            mapping[a] = b
            elif k == "Write list":
                t = yield ctx.text("Enter name of the list file")
                if t.kind == "text":
                    ctx.say("Saved to %s." % _write_map(str(t.value).strip(), mapping))
            else:
                if not mapping:
                    ctx.say("Map at least one layer first.")
                    continue
                y = yield ctx.yesno("Set the objects to the colour, linetype and lineweight of their layer?", "No")
                _translate(ctx, mapping, targets, y.kind == "keyword" and y.value == "Yes")
                return
        except (CommandError, LO.LayerError) as err:
            ctx.say(str(err))


@executes("laytrans")
@guard
def laytrans_exec(ctx, args):
    targets = _targets(ctx, args["file"]) if args.get("file") else []
    mapping: dict = {}
    if args.get("list_file"):
        mapping.update({a: b for a, b in _read_map(args["list_file"]).items() if ctx.d.tables["layers"].get(a) is not None})
    for a, b in (args.get("mapping") or {}).items():
        _expand(ctx, str(a), str(b), mapping)
    if args.get("same_names"):
        _same_names(ctx, targets, mapping)
    if not mapping:
        raise CommandError("Give mapping (old name to new name), or a file with same_names.")
    return _translate(ctx, mapping, targets, bool(args.get("by_layer")))


# SETBYLAYER, TCASE, TEXTALIGN, MINSERT, DBLIST, ELEV, zoom and repeat


def set_by_layer(ctx, handles, inner=True) -> dict:
    n = 0
    names = set()
    for e in ctx.editable(handles):
        n += _plain_look(ctx.d, e.handle)
        if e.kind == "insert":
            names.add(e.block)
    if inner:
        done = set()
        while names:
            name = names.pop()
            rec = ctx.d.tables["blocks"].get(name)
            if rec is None or name.casefold() in done:
                continue
            done.add(name.casefold())
            for e in list(ctx.d.entities("block:" + rec["name"])):
                n += _plain_look(ctx.d, e.handle)
                if e.kind == "insert":
                    names.add(e.block)
    ctx.say("%s changed." % many(n, "object"))
    return {"changed": n}


def _plain_look(d, h) -> int:
    e = d.get(h)
    if e.color == 256 and str(e.linetype).lower() == "bylayer" and e.lineweight == -1 and e.transparency in (None, -1, 0, "ByLayer"):
        return 0
    e = d.modify(h)
    e.color, e.linetype, e.lineweight = 256, "ByLayer", -1
    return 1


@command("setbylayer", group="modify", label="Change to ByLayer", description="Give objects the colour, linetype and lineweight of their layer.", menu="Modify > Change to ByLayer")
def setbylayer_cmd(ctx):
    s = yield ctx.select("Select objects")
    if s.kind != "selection" or not s.value:
        return
    y = yield ctx.yesno("Include the objects inside blocks?", "Yes")
    set_by_layer(ctx, s.value, y.kind == "keyword" and y.value == "Yes")


@executes("setbylayer")
def setbylayer_exec(ctx, args):
    return set_by_layer(ctx, [int(h) for h in args.get("handles") or ctx.doc.selection], bool(args.get("blocks", True)))


CASES = ["Sentence", "Lower", "Upper", "Title", "tOggle"]


def _cased(text: str, how: str) -> str:
    keep = [m.span() for m in S.CODES.finditer(text)]
    out = []
    start = True
    word = True
    i = 0
    while i < len(text):
        hit = next((s for s in keep if s[0] == i), None)
        if hit:
            out.append(text[hit[0]:hit[1]])
            start = start or text[hit[0]:hit[1]] in ("\\P", "\\X")
            word = True
            i = hit[1]
            continue
        c = text[i]
        if how == "upper":
            c = c.upper()
        elif how == "lower":
            c = c.lower()
        elif how == "toggle":
            c = c.lower() if c.isupper() else c.upper()
        elif how == "title":
            c = c.upper() if word else c.lower()
        elif c.isalpha():
            c = c.upper() if start else c.lower()
        if text[i].isalnum():
            start = word = False
        elif text[i] in ".!?" and (i + 1 >= len(text) or text[i + 1].isspace()):
            start = word = True
        elif text[i] != "'":
            word = True
        out.append(c)
        i += 1
    return "".join(out)


def change_case(ctx, handles, how) -> dict:
    n = 0
    for e in ctx.editable(handles):
        if not F.slots(e):
            continue
        e = ctx.d.modify(e.handle)
        for get, put in F.slots(e):
            put(_cased(get(), how))
        n += 1
    ctx.say("%s changed." % many(n, "text"))
    return {"changed": n}


@command("tcase", group="modify", label="Change Text Case", description="Change texts to capitals, small letters, sentence or title case.", menu="Modify > Object > Text > Change Case")
def tcase_cmd(ctx):
    s = yield ctx.select("Select text objects")
    if s.kind != "selection" or not s.value:
        return
    r = yield ctx.keyword("Select case", CASES, "Upper")
    if r.kind == "keyword":
        change_case(ctx, s.value, r.value.lower())


@executes("tcase")
def tcase_exec(ctx, args):
    how = str(args.get("case", "upper")).lower()
    if how not in [c.lower() for c in CASES]:
        raise CommandError("Use sentence, lower, upper, title or toggle.")
    return change_case(ctx, [int(h) for h in args.get("handles") or ctx.doc.selection], how)


ALIGNS = ["Left", "Center", "Right", "Top", "Middle", "Bottom"]


def align_texts(ctx, handles, how, point=None, spacing=None) -> dict:
    ents = [e for e in ctx.editable(handles) if e.kind in ("text", "mtext", "attdef")]
    if len(ents) < (1 if point else 2):
        raise CommandError("Select at least two texts.")
    plane = ucs.current(ctx.doc)

    def box(e):
        from app.cmd.commands import text_common as tc

        shape = tc.shape_of(ctx, e)
        b = (shape[3] if shape else None) or e.bounds()
        pts = [plane.from_world([x, y]) for x in (b[0], b[2]) for y in (b[1], b[3])]
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    boxes = {e.handle: box(e) for e in ents}
    across = how in ("left", "center", "right")
    pick = {"left": lambda b: b[0], "center": lambda b: (b[0] + b[2]) / 2, "right": lambda b: b[2], "top": lambda b: b[3], "middle": lambda b: (b[1] + b[3]) / 2, "bottom": lambda b: b[1]}[how]
    goal = plane.from_world(point)[0 if across else 1] if point else pick(boxes[ents[0].handle])
    order = sorted(ents, key=lambda e: -boxes[e.handle][3] if across else boxes[e.handle][0])
    at = None
    for e in order:
        b = boxes[e.handle]
        move = [goal - pick(b), 0.0] if across else [0.0, goal - pick(b)]
        if spacing is not None:
            if at is not None:
                if across:
                    move[1] = at - spacing - b[3]
                else:
                    move[0] = at + spacing - b[0]
            at = b[1] + move[1] if across else b[2] + move[0]
        ctx.d.modify(e.handle).move_by(plane.turn(move))
    ctx.say("%s aligned." % many(len(ents), "text"))
    return {"aligned": len(ents)}


@command("textalign", aliases=("ta",), group="modify", label="Align Text", description="Line up texts by their left, centre, right, top, middle or bottom, with even gaps when wanted.", menu="Modify > Object > Text > Align")
def textalign_cmd(ctx):
    s = yield ctx.select("Select text objects to align")
    if s.kind != "selection" or not s.value:
        return
    r = yield ctx.keyword("Align texts by", ALIGNS, "Left")
    if r.kind != "keyword":
        return
    p = yield ctx.point("Specify the line to align to", ["Spacing"], default_text="first text")
    gap = None
    if p.kind == "keyword":
        g = yield ctx.distance("Specify the gap between texts", default=0.0, nonneg=True)
        gap = float(g.value) if g.kind == "number" else 0.0
        p = yield ctx.point("Specify the line to align to", default_text="first text")
    align_texts(ctx, s.value, r.value.lower(), p.value if p.kind == "point" else None, gap)


@executes("textalign")
def textalign_exec(ctx, args):
    how = str(args.get("by", "left")).lower()
    if how not in [a.lower() for a in ALIGNS]:
        raise CommandError("Use left, center, right, top, middle or bottom.")
    gap = args.get("spacing")
    return align_texts(ctx, [int(h) for h in args.get("handles") or ctx.doc.selection], how, args.get("point"), None if gap is None else float(gap))


def _many_inserts(ctx, name, at, scale, rot, rows, cols, dy, dx) -> dict:
    from app.doc.entities import Insert

    rec = ctx.d.table_get("blocks", name)
    if rec is None or rec["name"].startswith("*"):
        raise CommandError('Block "%s" not found.' % name)
    if not (1 <= rows <= 32767 and 1 <= cols <= 32767) or rows * cols > 1_000_000:
        raise CommandError("Too many rows and columns.")
    if (rows > 1 and dy == 0) or (cols > 1 and dx == 0):
        raise CommandError("The distance between rows and columns cannot be zero.")
    e = Insert(block=rec["name"], position=[at[0], at[1], 0.0], scale=[scale, scale, scale], rotation=rot)
    if rows * cols > 1:
        e.array = {"rows": rows, "cols": cols, "row_spacing": dy, "col_spacing": dx}
    h = ctx.add(e)
    return {"handle": h, "rows": rows, "columns": cols}


@command("minsert", group="draw", label="Insert Block in Rows", description="Insert a block once as rows and columns that stay one object.", menu="Insert > Block in Rows")
def minsert_cmd(ctx):
    n = yield ctx.word("Enter block name")
    if n.kind != "text":
        return
    p = yield ctx.point("Specify insertion point")
    if p.kind != "point":
        return
    s = yield ctx.number("Enter scale factor", default=1.0)
    a = yield ctx.angle("Specify rotation angle", default=ucs.current(ctx.doc).angle)
    rows = yield ctx.number("Enter number of rows (---)", default=1, integer=True, minimum=1)
    cols = yield ctx.number("Enter number of columns (|||)", default=1, integer=True, minimum=1)
    r, c = (int(v.value) if v.kind == "number" else 1 for v in (rows, cols))
    dy = dx = 0.0
    if r > 1:
        v = yield ctx.distance("Enter distance between rows")
        dy = float(v.value) if v.kind == "number" else 0.0
    if c > 1:
        v = yield ctx.distance("Specify distance between columns")
        dx = float(v.value) if v.kind == "number" else 0.0
    _many_inserts(ctx, str(n.value).strip(), p.value, float(s.value) if s.kind == "number" and s.value else 1.0, float(a.value) if a.kind == "number" else 0.0, r, c, dy, dx)


@executes("minsert")
def minsert_exec(ctx, args):
    return _many_inserts(ctx, str(args.get("name", "")), args.get("position") or [0.0, 0.0], float(args.get("scale", 1.0)), math.radians(float(args.get("rotation", 0.0))), int(args.get("rows", 1)), int(args.get("columns", 1)), float(args.get("row_spacing", 0.0)), float(args.get("column_spacing", 0.0)))


@command("dblist", group="inquiry", label="List All Objects", description="List the properties of every object in the current space.", menu="", undoable=False, repeatable=False)
def dblist_cmd(ctx):
    from app.cmd.commands.inquire import describe

    n = 0
    for e in ctx.visible_entities():
        n += 1
        if n > 500:
            continue
        for line in describe(ctx, e):
            ctx.say(line)
    ctx.say("%s%s" % (many(n, "object"), ", the first 500 listed." if n > 500 else "."))


@command("elev", group="settings", label="Elevation", description="Set the elevation and thickness of new objects.", menu="", undoable=False)
def elev_cmd(ctx):
    e = yield ctx.distance("Specify new default elevation", default=float(ctx.var("ELEVATION")))
    if e.kind == "number":
        ctx.setvar("ELEVATION", float(e.value))
    t = yield ctx.distance("Specify new default thickness", default=float(ctx.d.header.get("THICKNESS", 0.0)))
    if t.kind == "number":
        ctx.setvar("THICKNESS", float(t.value))


@executes("elev")
def elev_exec(ctx, args):
    for key, var in (("elevation", "ELEVATION"), ("thickness", "THICKNESS")):
        if key in args:
            ctx.setvar(var, float(args[key]))
    return {"elevation": ctx.var("ELEVATION"), "thickness": float(ctx.d.header.get("THICKNESS", 0.0))}


@command("fill", group="settings", label="Fill", description="Show hatches, wide lines and solids filled or as outlines.", menu="", undoable=False)
def fill_cmd(ctx):
    r = yield ctx.keyword("Enter mode", ["ON", "OFF"], "ON" if ctx.var("FILLMODE") else "OFF")
    if r.kind == "keyword":
        ctx.setvar("FILLMODE", 1 if r.value == "ON" else 0)
        ctx.doc.bump("regen")


def _zoom_word(name, how, text, aliases=()):
    def run(ctx):
        COMMANDS["zoom"].execute(ctx, {"mode": how})
        yield from ()

    run.__name__ = name
    command(name, aliases=aliases, group="view", label=text, description=text + ".", menu="", transparent=True, undoable=False, repeatable=False)(run)
    executes(name)(lambda ctx, args: COMMANDS["zoom"].execute(ctx, {"mode": how}))


_zoom_word("zoomextents", "extents", "Zoom to all objects", ("ze",))
_zoom_word("zoomprevious", "previous", "Zoom to the view before", ("zp",))
_zoom_word("zoomall", "all", "Zoom to all objects and the limits", ("za",))


@command("multiple", group="settings", label="Repeat a Command", description="Run a command again and again until Esc.", menu="", undoable=False, repeatable=False)
def multiple_cmd(ctx):
    r = yield ctx.word("Enter command name to repeat")
    if r.kind != "text":
        return
    spec = resolve(str(r.value))
    if spec is None:
        raise CommandError("Unknown command: %s" % str(r.value).upper())
    ctx.runner.repeating = spec.name
    ctx.runner.later.append(lambda: ctx.runner._launch(spec.name, [], False))


@command("model", group="layout", label="Model Tab", description="Go to the Model tab.", menu="", undoable=False, repeatable=False)
def model_cmd(ctx):
    COMMANDS["layout.set"].execute(ctx, {"name": "Model"})
    yield from ()


@executes("model")
def model_exec(ctx, args):
    return COMMANDS["layout.set"].execute(ctx, {"name": "Model"})
