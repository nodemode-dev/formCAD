import math
import re

from app.doc import tables as T
from app.doc.entities import KINDS, Entity, entity_from_dict, field_names, field_specs
from app.doc.fastcopy import clone
from app.doc.model import MISSING, SPACE_MODEL, block_space, layout_space
from app.doc.undo import Delta, held
from app.team import patch as P
from app.team import shared

MAX_OPS = 400000
MAX_HANDLE = 1 << 48
MAX_NEST = 100
NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_.:-]{0,63}$")
MAX_NAME = 512
FORBIDDEN_FIELDS = frozenset(("handle", "kind"))
DROPPED_OK = frozenset(("layers", "linetypes", "textstyles", "dimstyles", "mleaderstyles", "tablestyles", "mlinestyles", "scales", "plotstyles", "materials", "views", "ucs"))


class OpsError(ValueError):
    pass


class Taken(OpsError):
    pass


class Side:
    def __init__(self, d, before, deltas, now: bool):
        self.d, self.before, self.deltas, self.now = d, before, deltas, now
        blocks = d.tables["blocks"]._items
        if not now:
            got = {k[2]: v for k, v in held(before) if k[0] == "t" and k[1] == "blocks"}
            if got:
                blocks = {**blocks, **got}
        self.loc = shared.Locals(blocks)

    def ent(self, h):
        if not self.now:
            was = dict.get(self.before, ("e", h), MISSING)
            if was is not MISSING:
                return was
        return self.d.ents.get(h)

    def space(self, name):
        if not self.now and ("s", name) in self.before:
            return dict.get(self.before, ("s", name))
        return self.d.spaces.get(name)

    def rec(self, table, key):
        if not self.now and ("t", table, key) in self.before:
            return dict.get(self.before, ("t", table, key))
        return self.d.tables[table]._items.get(key)

    def order(self, table):
        if not self.now:
            got = dict.get(self.before, ("o", table))
            if got is not None:
                return got
            return [k for k in self.d.tables[table]._items if dict.get(self.before, ("t", table, k), MISSING) is not None]
        return list(self.d.tables[table]._items)

    def header(self, name):
        if not self.now and ("h", name) in self.before:
            return dict.get(self.before, ("h", name))
        return self.d.header.get(name, MISSING)


def slim(ent: Entity) -> dict:
    have = ent.__dict__
    out = {"kind": ent.kind}
    for name, default, make in field_specs(type(ent)):
        if name == "handle":
            continue
        v = have[name]
        if make is None:
            if type(v) is type(default) and v == default and type(v) is not float:
                continue
            if type(v) is float and type(default) is float and P.same(v, default):
                continue
        elif not v and P.same(v, make()) or v and P.same(v, make()):
            continue
        out[name] = v
    return out


def _table_order(a, b, table, gone, added):
    drop = set(gone)
    want = [k for k in a.order(table) if k not in drop] + added
    have = b.order(table)
    if want == have:
        return None
    local = {k for k in set(want) | set(have) if a.loc.record(table, k) or b.loc.record(table, k)}
    return P.sequence([k for k in want if k not in local], [k for k in have if k not in local])


def build(a: Side, b: Side, keys, deltas) -> list:
    head, ents, moved, tail, orders, last = [], [], [], [], [], []
    leave, enter = {}, {}
    spaces = {k[1] for k in keys if k[0] == "s"}
    tables = {}
    for key in keys:
        kind = key[0]
        if kind == "e":
            h = key[1]
            x, y = a.ent(h), b.ent(h)
            if x is not None and a.loc.space(x.owner):
                x = None
            if y is not None and b.loc.space(y.owner):
                y = None
            if x is y:
                continue
            if y is None:
                ents.append(["x", h])
                leave.setdefault(x.owner, set()).add(h)
            elif x is None:
                enter.setdefault(y.owner, []).append((h, ["a", h, slim(y)]))
            elif type(x) is Delta or type(y) is Delta or type(x) is type(y):
                p = {}
                delta = deltas.get(key) if deltas else None
                for name in delta if delta is not None else field_names(type(y)):
                    if name == "handle":
                        continue
                    q = P.diff(getattr(x, name), getattr(y, name), name)
                    if q is not None:
                        p[name] = q
                if x.owner != y.owner:
                    leave.setdefault(x.owner, set()).add(h)
                    enter.setdefault(y.owner, []).append((h, ["m", h, p]))
                elif p:
                    ents.append(["m", h, p])
            else:
                ents.append(["r", h, slim(y)])
                if x.owner != y.owner:
                    leave.setdefault(x.owner, set()).add(h)
                    enter.setdefault(y.owner, []).append((h, None))
        elif kind == "t":
            table, k = key[1], key[2]
            x = None if a.loc.record(table, k) else shared.record(table, a.rec(table, k))
            y = None if b.loc.record(table, k) else shared.record(table, b.rec(table, k))
            gone, added = tables.setdefault(table, ([], []))
            if x is None and y is None:
                continue
            if y is None:
                last.append(["t", table, k, ["-"]])
                gone.append(k)
            elif x is None:
                added.append((k, y))
            else:
                p = P.diff(x, y)
                if p is not None:
                    head.append(["t", table, k, p])
        elif kind == "o":
            tables.setdefault(key[1], ([], []))
        elif kind == "h":
            name = key[1]
            x, y = shared.header(name, a.header(name)), shared.header(name, b.header(name))
            if x is y:
                continue
            if y is MISSING:
                tail.append(["h", name, ["-"]])
            elif x is MISSING:
                tail.append(["h", name, ["+", y]])
            else:
                p = shared.prune(name, P.diff(x, y, name))
                if p is not None:
                    tail.append(["h", name, p])
    for table, (gone, added) in tables.items():
        if table in shared.OWN_TABLES:
            continue
        if len(added) > 1:
            at = {k: i for i, k in enumerate(b.order(table))}
            added.sort(key=lambda row: at.get(row[0], 0))
        head += [["t", table, k, ["+", y]] for k, y in added]
        if gone or added or ("o", table) in keys:
            p = _table_order(a, b, table, gone, [k for k, _y in added])
            if p is not None:
                orders.append(["o", table, p[0], p[1]])
    for name in sorted(spaces | set(enter) | set(leave)):
        x = None if a.loc.space(name) else a.space(name)
        y = None if b.loc.space(name) else b.space(name)
        if x is None and y is not None:
            head.append(["S", name, 1])
        if y is None:
            if x is not None:
                last.append(["S", name, 0])
            continue
        drop, rows = leave.get(name), enter.get(name, [])
        base = [h for h in x or () if h not in drop] if drop else list(x or ())
        if len(rows) > 1:
            n = len(base)
            tip = y[n:] if len(y) == n + len(rows) and y[:n] == base else y
            at = {h: i for i, h in enumerate(tip)}
            rows.sort(key=lambda row: at.get(row[0], 0))
        moved += [op for _h, op in rows if op is not None]
        want = base + [h for h, _op in rows]
        if want != y:
            p = P.sequence(want, list(y))
            if p is not None:
                orders.append(["s", name, p[0], p[1]])
    return head + ents + moved + tail + orders + last


def in_use(d, table: str, key: str) -> bool:
    if table == "layers":
        return any(e.layer.casefold() == key for e in d.ents.values())
    if table == "blocks":
        rec = d.tables["blocks"]._items.get(key)
        if rec is not None and d.spaces.get(block_space(rec["name"])):
            return True
        return any(e.kind == "insert" and str(e.block).casefold() == key for e in d.ents.values())
    if table == "layouts":
        rec = d.tables["layouts"]._items.get(key)
        return rec is not None and bool(d.spaces.get(layout_space(rec["name"])))
    return False


def _join(cur, new):
    if type(cur) is dict and type(new) is dict:
        return {**cur, **{k: _join(cur[k], v) if k in cur else v for k, v in new.items()}}
    if type(cur) is list and type(new) is list:
        kinds = {type(x) for x in cur + new}
        if kinds == {str}:
            return cur + [x for x in new if x not in cur]
        if kinds == {dict} and all("id" in x for x in cur + new):
            seen = {x["id"] for x in new}
            return [x for x in cur if x["id"] not in seen] + new
    return new


def _layer(d, name: str, touched: set) -> None:
    key = str(name).casefold()
    if key not in d.tables["layers"]._items:
        d._rec_table("layers", name)
        d.tables["layers"]._items[key] = T.new_layer(name)
        touched.add(("t", "layers", key))


def apply(d, ops: list, strict: bool = False) -> set:
    touched = set()
    sp = d._spaces
    for op in ops:
        k = op[0]
        if k == "a":
            h, row = op[1], op[2]
            if h in d.ents:
                if strict:
                    raise Taken("Object %d is already there." % h)
                continue
            owner = row.get("owner", SPACE_MODEL)
            if owner not in sp:
                continue
            ent = entity_from_dict({**row, "handle": h})
            _layer(d, ent.layer, touched)
            d._rec_entity(h)
            d._rec_space(owner)
            d.ents[h] = ent
            sp.append(owner, h)
            touched.add(("e", h))
            touched.add(("s", owner))
        elif k == "m":
            ent = d.ents.get(op[1])
            if ent is None:
                continue
            h = op[1]
            names = field_names(type(ent))
            d._rec_entity(h)
            have = ent.__dict__
            for f, p in op[2].items():
                if f not in names or f in FORBIDDEN_FIELDS:
                    continue
                v = P.apply(have[f], p)
                if f == "owner":
                    if v == ent.owner or v not in sp:
                        continue
                    d._rec_space(ent.owner)
                    d._rec_space(v)
                    sp.discard(ent.owner, h)
                    touched.add(("s", ent.owner))
                    sp.append(v, h)
                    touched.add(("s", v))
                have[f] = clone(v)
                if f == "layer":
                    _layer(d, v, touched)
            touched.add(("e", h))
        elif k == "x":
            h = op[1]
            ent = d.ents.get(h)
            if ent is None:
                continue
            d._rec_entity(h)
            d._rec_space(ent.owner)
            del d.ents[h]
            sp.discard(ent.owner, h)
            touched.add(("e", h))
            touched.add(("s", ent.owner))
        elif k == "r":
            h = op[1]
            old = d.ents.get(h)
            if old is None:
                continue
            ent = entity_from_dict({**op[2], "handle": h})
            if ent.owner not in sp:
                ent.owner = old.owner
            _layer(d, ent.layer, touched)
            d._rec_entity(h)
            if ent.owner != old.owner:
                d._rec_space(old.owner)
                d._rec_space(ent.owner)
                sp.discard(old.owner, h)
                sp.append(ent.owner, h)
                touched.add(("s", old.owner))
                touched.add(("s", ent.owner))
            d.ents[h] = ent
            touched.add(("e", h))
        elif k == "t":
            table, key, p = op[1], op[2], op[3]
            items = d.tables[table]._items
            cur = items.get(key)
            if p[0] == "-":
                if cur is None or in_use(d, table, key):
                    continue
                if d.recorder is not None and ("o", table) not in d.recorder.before:
                    d.recorder.before[("o", table)] = list(items)
                d._rec_table(table, key)
                d.tables[table].drop_key(key)
            elif p[0] == "+":
                if cur is not None and strict and table not in DROPPED_OK:
                    raise Taken('"%s" was made by someone else at the same time.' % p[1].get("name", key))
                d._rec_table(table, key)
                new = clone(p[1])
                if table == "blocks" and cur is not None and isinstance(cur.get("xref"), dict) and isinstance(new.get("xref"), dict):
                    new["xref"] = {**{n: cur["xref"][n] for n in shared.XREF_OWN if n in cur["xref"]}, **new["xref"]}
                items[key] = new
            elif cur is not None:
                d._rec_table(table, key)
                items[key] = clone(P.apply(cur, p))
            else:
                continue
            touched.add(("t", table, key))
        elif k == "o":
            tbl = d.tables[op[1]]
            keys = list(tbl._items)
            have = set(keys)
            ins = [[m, x, [i for i in run if i in have]] for m, x, run in op[3]]
            new = P.arrange(keys, ([], ins))
            if new != keys:
                if d.recorder is not None and ("o", op[1]) not in d.recorder.before:
                    d.recorder.before[("o", op[1])] = keys
                tbl.arrange(new)
                touched.add(("o", op[1]))
        elif k == "s":
            name = op[1]
            if name not in sp:
                continue
            cur = sp[name]
            have = set(cur)
            ins = [[m, x, [i for i in run if i in have]] for m, x, run in op[3]]
            new = P.arrange(cur, ([], ins))
            if new != cur:
                d._rec_space(name)
                sp[name] = list(new)
                touched.add(("s", name))
        elif k == "S":
            name = op[1]
            if op[2]:
                if name not in sp:
                    d._rec_space(name)
                    sp[name] = []
                    touched.add(("s", name))
            elif name in sp and name != SPACE_MODEL and not sp[name]:
                d._rec_space(name)
                sp.pop(name)
                touched.add(("s", name))
        elif k == "h":
            name, p = op[1], op[2]
            cur = d.header.get(name, MISSING)
            d._rec_header(name)
            if p[0] == "-":
                d.header.pop(name, None)
            elif p[0] == "+" or p[0] == "=":
                new = clone(p[1])
                if type(new) is dict and type(cur) is dict:
                    if p[0] == "+":
                        new = _join(cur, new)
                    else:
                        new.update({x: v for x, v in cur.items() if shared.is_counter(x, v)})
                d.header[name] = new
            elif cur is not MISSING:
                d.header[name] = clone(P.apply(cur, p, _join))
            touched.add(("h", name))
    return touched


def atoms(ops: list) -> set:
    out = set()
    for op in ops:
        k = op[0]
        if k in ("a", "x", "r"):
            out.add(("e", op[1]))
        elif k == "m":
            for f, p in op[2].items():
                out.add(("e", op[1], f))
        elif k == "t":
            p = op[3]
            if p[0] in ("+", "-"):
                out.add(("t", op[1], op[2]))
            else:
                out.update(P.atoms(p, ("t", op[1], op[2])))
        elif k == "h":
            p = op[2]
            if p[0] == "+" and type(p[1]) is dict:
                for x, v in p[1].items():
                    if type(v) is dict and v:
                        out.update(("h", op[1], x, y) for y in v)
                    else:
                        out.add(("h", op[1], x))
            else:
                out.update(P.atoms(p, ("h", op[1])))
    return out


def derived(d, atom: tuple) -> bool:
    if atom[0] == "t":
        return atom[1] == "features" and len(atom) > 3 and atom[3] == "state"
    tree = d.header.get("PARTTREE")
    if type(tree) is not dict:
        return False
    if atom[0] == "h":
        return atom[1] == "PARTTREE" and len(atom) > 2 and atom[2] in ("names", "built", "body", "sides", "lanes", "looks")
    if atom[0] == "e":
        return atom[1] == tree.get("body") or atom[1] in (tree.get("sides") or {}).values() or atom[1] in (tree.get("lanes") or {}).values()
    return False


def _name(v) -> bool:
    return type(v) is str and 0 < len(v) <= MAX_NAME


def _row(row) -> None:
    if type(row) is not dict or row.get("kind") not in KINDS:
        raise OpsError("An object has a kind this FormCAD does not know.")
    if "owner" in row and not _name(row["owner"]) or "layer" in row and not _name(row["layer"]):
        raise OpsError("An object has no proper owner or layer.")


def too_deep(value, limit: int = MAX_NEST) -> bool:
    level = [value]
    for _ in range(limit):
        level = [c for x in level for c in (x.values() if type(x) is dict else x) if type(c) is dict or type(c) is list]
        if not level:
            return False
    return True


def check(ops) -> None:
    if type(ops) is not list or len(ops) > MAX_OPS:
        raise OpsError("A change holds a list of at most %d operations." % MAX_OPS)
    if too_deep(ops):
        raise OpsError("A change holds values nested more than %d deep." % MAX_NEST)
    bad = OpsError("An operation is not in the expected form.")
    for op in ops:
        if type(op) is not list or not op:
            raise bad
        k = op[0]
        n = len(op)
        if k in ("a", "r", "x", "m"):
            if n < 2 or type(op[1]) is not int or not 0 < op[1] < MAX_HANDLE:
                raise bad
        if k in ("a", "r") and n == 3:
            _row(op[2])
            if op[2].get("owner", SPACE_MODEL).startswith("block:" + "*BEDIT$"):
                raise bad
        elif k == "x" and n == 2:
            pass
        elif k == "m" and n == 3 and type(op[2]) is dict:
            for f, p in op[2].items():
                P.check(p)
                if f in FORBIDDEN_FIELDS or f in ("owner", "layer") and not (p[0] == "=" and _name(p[1])):
                    raise bad
        elif k == "t" and n == 4 and op[1] in T.TABLE_NAMES and op[1] not in shared.OWN_TABLES and _name(op[2]):
            P.check(op[3], 0, True)
            if op[3][0] == "+" and (type(op[3][1]) is not dict or T.Table.key(op[3][1].get("name", "")) != op[2]) or op[3][0] == "=":
                raise bad
            if op[3][0] == "{" and "name" in op[3][1] and not (op[3][1]["name"][0] == "=" and T.Table.key(op[3][1]["name"][1]) == op[2]):
                raise bad
        elif k == "o" and n == 4 and op[1] in T.TABLE_NAMES and P._seq_ok(op[2], op[3]):
            pass
        elif k == "s" and n == 4 and _name(op[1]) and P._seq_ok(op[2], op[3]):
            pass
        elif k == "S" and n == 3 and _name(op[1]) and op[2] in (0, 1):
            pass
        elif k == "h" and n == 3 and type(op[1]) is str and NAME.match(op[1]) and op[1] not in shared.PERSONAL:
            P.check(op[2], 0, True)
        else:
            raise bad


def _alike(v, w) -> bool:
    if type(v) in (list, tuple):
        return type(w) in (list, tuple)
    if type(v) in (int, float) and type(w) in (int, float):
        return True
    return type(v) is type(w)


def sound(d, touched: set) -> str:
    for key in touched:
        if key[0] != "e":
            continue
        e = d.ents.get(key[1])
        if e is None:
            continue
        for name, default, make in field_specs(type(e)):
            v = e.__dict__[name]
            w = default if make is None else make()
            if w is not None and v is not None and name not in ("color", "transparency") and not _alike(w, v):
                return "Object %d has a %s of the wrong type." % (key[1], name)
        try:
            if not e.valid():
                return "Object %d has no valid shape." % key[1]
            box = e.bounds()
        except Exception:
            return "Object %d cannot be measured." % key[1]
        if box and any(type(x) not in (int, float) or not math.isfinite(x) for x in box):
            return "Object %d has numbers that are not finite." % key[1]
    return ""
