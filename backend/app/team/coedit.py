import json
import re
import threading
import time

from app.doc.document import CommandFailed
from app.doc.model import MISSING
from app.doc.undo import Before, Tx, held
from app.team import ops as O
from app.team import shared

PART_TABLES = frozenset(("features", "sketches", "parameters", "constraints", "refgeo", "configs"))
MAX_MARKS = 200000
BLOB = re.compile(r'"(?:mesh_)?blob":(?:\["=",)?"([0-9a-f]{24})"')
VIEWER = "You joined as a viewer, so you can look but not change anything. Ask the host for the editor token to edit."
IN_PLACE = "Editing a reference in place is not available while the drawing is shared; edit the block with BEDIT."


class Change:
    __slots__ = ("seq", "label", "agent", "text", "inv", "local", "clock", "blobs", "part", "mixed", "sent", "offline", "files")

    def __init__(self, label: str):
        self.label = label
        self.seq = 0
        self.agent = False
        self.text = ""
        self.inv: list = []
        self.local: dict = {}
        self.clock = 0
        self.blobs: list = []
        self.files: list = []
        self.part = False
        self.mixed: set = set()
        self.sent = False
        self.offline = False

    def fwd(self) -> list:
        return json.loads(self.text)

    def row(self) -> dict:
        return {"seq": self.seq, "label": self.label, "agent": self.agent, "ops": self.text, "inv": shared.dumps(self.inv), "blobs": self.blobs, "part": self.part}

    @classmethod
    def of(cls, row: dict) -> "Change":
        c = cls(str(row.get("label") or ""))
        c.seq, c.agent, c.text, c.inv = int(row["seq"]), bool(row.get("agent")), row["ops"], json.loads(row["inv"])
        c.blobs, c.part, c.offline = list(row.get("blobs") or []), bool(row.get("part")), True
        return c


def _agent() -> bool:
    from app.core import guard

    return guard.CALLER.get() in ("agent", "macro")


def words(atom: tuple, d) -> str:
    if atom[0] == "e":
        e = d.ents.get(atom[1])
        return "%s %X" % (e.kind if e is not None else "object", atom[1])
    if atom[0] == "t":
        rec = d.tables[atom[1]]._items.get(atom[2]) or {}
        return "%s %s" % ({"features": "feature", "layers": "layer"}.get(atom[1], atom[1]), rec.get("label") or rec.get("name") or atom[2])
    return " ".join(str(x) for x in atom[1:4])


def hold_of(atom: tuple, holds: dict):
    path = str(atom[0])
    for x in atom[1:]:
        path = "%s/%s" % (path, x)
        got = holds.get(path)
        if got is not None:
            return got
    return None


def mend_order(d) -> None:
    from app.part import rebuild, store

    t = store.tree(d)
    recs = store.records(d)
    todo = [f for f in dict.fromkeys(t["order"]) if f in recs]
    parents = {f: {p for p in rebuild.parents_of(recs[f], recs) if p in recs and p != f} for f in todo}
    done, order = set(), []

    def place(f, trail=()):
        if f in done or f in trail or f not in parents:
            return
        for p in sorted(parents[f], key=todo.index):
            place(p, trail + (f,))
        done.add(f)
        order.append(f)

    for f in todo:
        place(f)
    if order != t["order"] or t["rollback"] and t["rollback"] not in recs:
        t["order"] = order
        if t["rollback"] not in recs:
            t["rollback"] = None
        store.save_tree(d, t)


class Coedit:
    def __init__(self, doc, cid: str, slot: int, origin: int, uid: str = "", viewer: bool = False):
        self.doc, self.cid, self.slot, self.origin, self.uid, self.viewer = doc, cid, slot, origin, uid, viewer
        self.rev = 0
        self.seq = 0
        self.clock = 0
        self.pending: list = []
        self.marks: dict = {}
        self.marked = 0
        self.holds: dict = {}
        self.online = False
        self.staged = None
        self.mixed: set = set()
        self.wake = threading.Event()

    def wanted(self) -> None:
        self.wake.set()

    def held_by_others(self) -> dict:
        return {k: v for k, v in self.holds.items() if v.get("cid") != self.cid and v.get("uid") != self.uid} if self.holds else {}

    def stage(self, tx, deltas) -> str:
        d = self.doc.drawing
        keys = list(tx.before)
        a, b = O.Side(d, tx.before, deltas, False), O.Side(d, tx.before, deltas, True)
        try:
            fwd = O.build(a, b, keys, deltas)
            text = shared.dumps(fwd) if fwd else ""
        except (TypeError, ValueError) as err:
            return "This change cannot be shared: %s." % err
        c = Change(tx.label)
        if fwd:
            if self.viewer:
                return VIEWER
            if ("t", "blocks", "*refedit") in tx.before:
                return IN_PLACE
            atoms = O.atoms(fwd)
            others = self.held_by_others()
            if others:
                for atom in atoms:
                    got = hold_of(atom, others)
                    if got is not None and not O.derived(d, atom):
                        return "%s is held by %s, who is editing it. Try again when it is free." % (words(atom, d).capitalize(), got.get("name", "someone"))
            c.part = any(x[0] == "t" and x[1] in PART_TABLES or x[0] == "h" and x[1] == "PARTTREE" for x in atoms)
            c.inv = O.build(b, a, keys, deltas)
        c.text = text
        for key in keys:
            if self._own(key, a, b):
                c.local[key] = dict.get(tx.before, key)
        c.agent = _agent()
        self.staged = c
        return ""

    @staticmethod
    def _own(key, a, b) -> bool:
        if key[0] == "h":
            return key[1] in shared.PERSONAL
        if key[0] == "t":
            return a.loc.record(key[1], key[2]) or b.loc.record(key[1], key[2])
        if key[0] == "s":
            return a.loc.space(key[1]) or b.loc.space(key[1])
        if key[0] == "e":
            x, y = a.ent(key[1]), b.ent(key[1])
            return (x is None or a.loc.space(x.owner)) and (y is None or b.loc.space(y.owner))
        return False

    def committed(self, step) -> None:
        c, self.staged = self.staged, None
        step.shared = [c]
        step.before = Before({k: None for k in step.before})
        self.clock += 1
        c.clock = self.clock
        if not c.text:
            return
        self.seq += 1
        c.seq = self.seq
        c.offline = not self.online
        c.blobs = self._blobs(c)
        self.pending.append(c)
        d = self.doc.drawing
        for key in step.before:
            if key[0] == "h" and key[1] in shared.COUNTERS:
                shared.seat_header(d, key[1], self.slot)
        self.wanted()

    def _blobs(self, c) -> list:
        d = self.doc.drawing
        if not d.blobs or not ('"blob"' in c.text or '"mesh_blob"' in c.text or '"pic"' in c.text):
            return []
        from app.render import looks
        from app.solid import blobs

        out = [p for p in (blobs.PICTURE_DIR + n for n in looks.mentions(c.text)) if p in d.blobs]
        for m in BLOB.finditer(c.text):
            for path in (blobs.PART_DIR + m.group(1) + ".brep", blobs.MESH_DIR + m.group(1) + ".fmesh", blobs.SIM_DIR + m.group(1) + ".npz"):
                if path in d.blobs and path not in out:
                    out.append(path)
        return out

    def conflict(self, c):
        d = self.doc.drawing
        part, found = False, None
        if not self.marks:
            return None, False
        for atom in O.atoms(c.inv):
            rows = self.marks.get(atom[:2])
            if not rows:
                continue
            for other, clock, who in rows:
                if clock <= c.clock:
                    continue
                n = min(len(atom), len(other))
                if atom[:n] == other[:n]:
                    if O.derived(d, atom) or O.derived(d, other):
                        part = True
                    else:
                        found = (atom, who)
                        break
            if found:
                break
        if c.part and not part:
            part = any(clock > c.clock for key, rows in self.marks.items() if key[0] == "t" and key[1] in PART_TABLES or key == ("h", "PARTTREE") for _a, clock, _w in rows)
        return found, part

    def swap(self, step) -> None:
        doc, d = self.doc, self.doc.drawing
        part = False
        for c in reversed(step.shared):
            clash, dirty = self.conflict(c)
            part = part or dirty
            if clash:
                atom, who = clash
                self._forget(step, True)
                raise CommandFailed("%s was left as it is: %s changed %s after you, and taking your change back would undo theirs. Undo again for the step before." % (step.label, who, words(atom, d)))
        doc.begin(step.label)
        tx = doc._tx
        tx.replay = True
        try:
            for c in reversed(step.shared):
                for key, value in c.local.items():
                    self._record(key)
                    d.apply_key(key, value)
                inv = c.inv
                if part:
                    inv = self._inputs(inv)
                O.apply(d, inv)
            if part:
                self.rebuild()
            new = doc.commit(False)
        except BaseException as err:
            if doc._tx is tx:
                doc.rollback()
            self._forget(step, False)
            if isinstance(err, (CommandFailed, KeyError, ValueError)):
                raise CommandFailed(str(err))
            raise
        step.shared = new.shared if new is not None else []
        doc.selection = []
        doc.subselection = {"faces": [], "edges": [], "owners": []}
        from app.doc import editstate

        editstate.reconcile(doc)

    def _record(self, key) -> None:
        d = self.doc.drawing
        if key[0] == "e":
            d._rec_entity(key[1])
        elif key[0] == "s":
            d._rec_space(key[1])
        elif key[0] == "t":
            d._rec_table(key[1], key[2])
        elif key[0] == "h":
            d._rec_header(key[1])

    def _inputs(self, inv: list) -> list:
        d = self.doc.drawing
        out = []
        for op in inv:
            if op[0] in ("a", "m", "x", "r") and O.derived(d, ("e", op[1])):
                continue
            if op[0] == "t" and op[1] == "features" and op[3][0] == "{" and "state" in op[3][1]:
                op = [op[0], op[1], op[2], ["{", {k: v for k, v in op[3][1].items() if k != "state"}]]
            if op[0] == "h" and op[1] == "PARTTREE" and op[2][0] == "{":
                op = [op[0], op[1], ["{", {k: v for k, v in op[2][1].items() if k not in ("names", "built", "body", "sides", "lanes", "looks")}]]
            out.append(op)
        return out

    def rebuild(self) -> None:
        from app.part import rebuild, store, tree
        from app.part.registry import PartError
        from app.solid.work import SolidError

        if not store.has_part(self.doc.drawing):
            return
        mend_order(self.doc.drawing)
        if not store.tree(self.doc.drawing)["auto"]:
            tree.mark_stale(self.doc)
            return
        try:
            rebuild.rebuild(self.doc, settle=True)
        except (PartError, SolidError):
            tree.mark_stale(self.doc)

    def _forget(self, step, drop: bool) -> None:
        um = self.doc.undo
        for here, there in ((um.redo_stack, um.steps), (um.steps, um.redo_stack)):
            for i in range(len(here) - 1, -1, -1):
                if here[i] is step:
                    late = here[i:]
                    del here[i:]
                    there.extend(reversed(late[1:] if drop else late))
                    return

    def mark(self, ops: list, who: str) -> None:
        self.clock += 1
        for atom in O.atoms(ops):
            rows = self.marks.setdefault(atom[:2], [])
            if len(rows) > 64:
                del rows[:32]
                self.marked -= 32
            rows.append((atom, self.clock, who))
            self.marked += 1
        if self.marked > MAX_MARKS:
            self._trim()

    def _trim(self) -> None:
        um = self.doc.undo
        floor = min([c.clock for s in um.steps + um.redo_stack for c in s.shared] or [self.clock])
        self.marks = {k: r for k, r in ((k, [x for x in rows if x[1] > floor]) for k, rows in self.marks.items()) if r}
        self.marked = sum(len(r) for r in self.marks.values())
        if self.marked > MAX_MARKS:
            um.steps[:] = um.steps[-(len(um.steps) // 2):] if len(um.steps) > 1 else []
            um.marks = []
            um.redo_stack.clear()

    def _lift(self):
        doc, d = self.doc, self.doc.drawing
        tx = doc._tx
        if tx is None or not tx.before:
            return None
        a, b = O.Side(d, tx.before, None, False), O.Side(d, tx.before, None, True)
        keys = list(tx.before)
        ops = O.build(a, b, keys, None)
        own = {k: dict.get(tx.before, k) for k in keys if self._own(k, a, b)}
        lives = {k[1]: d.ents[k[1]] for k in keys if k[0] == "e" and k not in own and k[1] in d.ents}
        counters = {}
        for k in keys:
            v = d.header.get(k[1]) if k[0] == "h" else None
            if type(v) is dict and k not in own:
                counters[k[1]] = {n: x for n, x in v.items() if shared.is_counter(n, x)}
        d.recorder = None
        d.restore(Before({k: v for k, v in held(tx.before) if k not in own}))
        return tx, ops, own, lives, counters

    def _lower(self, state) -> None:
        d = self.doc.drawing
        tx, ops, own, lives, counters = state
        tx.before.clear()
        for k, v in own.items():
            tx.before[k] = v
        d.recorder = tx
        O.apply(d, ops)
        for h, live in lives.items():
            now = d.ents.get(h)
            if now is None or now is live:
                continue
            if type(now) is type(live):
                live.__dict__.clear()
                live.__dict__.update(now.__dict__)
                d.ents[h] = live
        for name, rows in counters.items():
            v = d.header.get(name)
            if type(v) is dict:
                for n, x in rows.items():
                    v[n] = max(x, v.get(n, 0) if type(v.get(n)) is int else 0)

    def _replay(self, c) -> None:
        d = self.doc.drawing
        rec = Tx("")
        d.recorder = rec
        try:
            O.apply(d, c.fwd())
        finally:
            d.recorder = None
        a, b = O.Side(d, rec.before, None, False), O.Side(d, rec.before, None, True)
        c.inv = json.loads(shared.dumps(O.build(b, a, list(rec.before), None)))
        self.clock += 1
        c.clock = self.clock

    def receive(self, items: list, refused: tuple = ()) -> dict:
        doc = self.doc
        with doc.lock:
            d = doc.drawing
            foreign = [it for it in items if not it.get("own")]
            out = {"applied": len(foreign), "replaced": [], "refused": []}
            if not foreign and not refused:
                for it in items:
                    self.rev = it["rev"]
                    if self.pending and self.pending[0].seq < it["seq"]:
                        return self.receive(items, tuple(c.seq for c in self.pending if c.seq < it["seq"]))
                    if self.pending and self.pending[0].seq == it["seq"]:
                        self._acked(self.pending.pop(0))
                return out
            lifted = self._lift()
            touched = set()
            try:
                for c in reversed(self.pending):
                    if c.seq in refused or not foreign:
                        touched |= O.apply(d, c.inv)
                    else:
                        O.apply(d, c.inv)
                if refused:
                    gone = [c for c in self.pending if c.seq in refused]
                    self.pending = [c for c in self.pending if c.seq not in refused]
                    self._erase_steps(gone)
                    out["refused"] = gone
                mine = {}
                if foreign:
                    for c in self.pending:
                        if c.offline:
                            for atom in O.atoms(c.inv):
                                if len(atom) > 2:
                                    mine[atom] = c
                for it in items:
                    self.rev = it["rev"]
                    if it.get("own"):
                        while self.pending and self.pending[0].seq < it["seq"]:
                            lost = self.pending.pop(0)
                            self._erase_steps([lost])
                            out["refused"].append(lost)
                        if self.pending and self.pending[0].seq == it["seq"]:
                            c = self.pending.pop(0)
                            self._replay(c)
                            self._acked(c)
                        continue
                    touched |= O.apply(d, it["ops"])
                    self.mark(it["ops"], it.get("who", "someone"))
                    atoms = O.atoms(it["ops"])
                    for atom in atoms:
                        if atom in mine and not O.derived(d, atom):
                            out["replaced"].append((atom, it.get("who", "someone")))
                    keys = {x[:3] if x[0] == "t" else x[:2] for x in atoms}
                    for c in self.pending:
                        c.mixed |= keys
                for c in self.pending:
                    self._replay(c)
                for name in shared.COUNTERS:
                    if name in d.header:
                        shared.seat_header(d, name, self.slot)
            finally:
                d.recorder = None
                if lifted is not None:
                    self._lower(lifted)
            shared.settle_current(d)
            self._show(touched)
            return out

    def _acked(self, c) -> None:
        if c.mixed:
            self.mixed |= c.mixed
            if c.part:
                self.mixed.add(("part",))
        c.mixed = set()

    def _erase_steps(self, gone: list) -> None:
        um = self.doc.undo
        for stack in (um.steps, um.redo_stack):
            for s in list(stack):
                if any(c in gone for c in s.shared):
                    s.shared = [c for c in s.shared if c not in gone]
                    if not s.shared:
                        stack.remove(s)
        um.marks = [m for m in um.marks if m <= len(um.steps)]

    def _show(self, touched: set) -> None:
        doc, d = self.doc, self.doc.drawing
        if not touched:
            return
        doc.rev += 1
        doc._touch(touched, doc.rev)
        doc.state_id = next(doc._states)
        if not doc.dirty_since:
            doc.dirty_since = time.time()
        gone = {k[1] for k in touched if k[0] == "e" and k[1] not in d.ents}
        if gone:
            doc.selection = [h for h in doc.selection if h not in gone]
            doc.prev_selection = [h for h in doc.prev_selection if h not in gone]
        if doc.current_space not in d.spaces:
            doc.current_space = "model"
        doc.announce("team")

    def settle(self) -> bool:
        doc = self.doc
        with doc.lock:
            if not self.mixed or self.pending or doc.in_tx() or self.viewer:
                return False
            runner = doc.runner
            if runner is not None and runner.run is not None:
                return False
            keys, self.mixed = self.mixed, set()
            foreign_part = any(k[0] == "t" and k[1] in PART_TABLES or k == ("h", "PARTTREE") for k in keys)
            hooks = {k[1] for k in keys if k[0] == "e"}
            try:
                if ("part",) in keys and foreign_part:
                    with doc.transaction("TEAMREBUILD", undoable=False) as tx:
                        tx.replay = True
                        self.rebuild()
                elif hooks:
                    with doc.transaction("TEAMSETTLE", undoable=False):
                        for h in hooks:
                            if h in doc.drawing.ents:
                                doc.drawing.modify(h)
            except CommandFailed:
                return False
            return True

    def reset(self, drawing, rev: int) -> None:
        doc = self.doc
        with doc.lock:
            lifted_tx = doc._tx
            if lifted_tx is not None:
                runner = doc.runner
                if runner is not None and runner.run is not None:
                    runner.cancel_run(quiet=True)
                if doc._tx is not None:
                    doc._tx_depth = 1
                    doc.rollback()
            old = doc.drawing
            shared.adopt(drawing, old)
            doc.drawing = drawing
            self.rev = rev
            for c in self.pending:
                self._replay(c)
            shared.seat(drawing, self.slot, self.origin)
            shared.keep_seat(drawing, old, self.slot, self.origin)
            shared.settle_current(drawing)
            keys = {("e", h) for h in old.ents} | {("e", h) for h in drawing.ents} | {("s", s) for s in {*old.spaces.keys(), *drawing.spaces.keys()}}
            keys |= {("t", n, "") for n in drawing.tables} | {("h", "")}
            doc.part_cache = None
            self._show(keys)
