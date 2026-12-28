from contextlib import contextmanager

from app.doc.entities import Entity, field_names
from app.doc.fastcopy import identical

BLANKS = (list, dict, tuple)
MAX_STEPS = 2000
MAX_CALL = 50000
MAX_MARKS = 1000


def _row(value):
    return value.as_row() if isinstance(value, Entity) else value


class Before(dict):
    def __getitem__(self, key):
        return _row(dict.__getitem__(self, key))

    def __iter__(self):
        return dict.__iter__(self)

    def get(self, key, default=None):
        return _row(dict.get(self, key, default))

    def pop(self, key, *default):
        return _row(dict.pop(self, key, *default))

    def values(self):
        return [_row(v) for v in dict.values(self)]

    def trait(self, key, name, default=None):
        value = dict.get(self, key)
        if isinstance(value, Entity):
            return getattr(value, name, default)
        return value.get(name, default) if isinstance(value, dict) else default

    def items(self):
        return [(k, _row(v)) for k, v in dict.items(self)]


    def absorb(self, later: dict) -> None:
        for key, value in dict.items(later):
            if key not in self:
                self[key] = value
                continue
            mine = dict.__getitem__(self, key)
            if type(mine) is Delta:
                if type(value) is Delta:
                    for name, old in value.items():
                        mine.setdefault(name, old)
                elif isinstance(value, Entity):
                    value.__dict__.update(mine)
                    self[key] = value


def held(before: dict):
    return dict.items(before)


class Delta(dict):
    __slots__ = ()

    def swap(self, live: Entity) -> None:
        have = live.__dict__
        names = field_names(type(live))
        if len(have) != len(names):
            for name in [n for n in have if n not in names]:
                del have[name]
        for name, old in self.items():
            self[name] = have[name]
            have[name] = old


def changes(before: dict, ents: dict) -> dict:
    out = {}
    for key, was in dict.items(before):
        if key[0] != "e" or not isinstance(was, Entity):
            continue
        live = ents.get(key[1])
        if live is None or type(live) is not type(was):
            continue
        now = live.__dict__
        delta = out[key] = Delta()
        for name, old in was.__dict__.items():
            new = now[name]
            if old is new or not old and not new and type(old) is type(new) and type(old) in BLANKS:
                continue
            if type(old) not in BLANKS or not identical(old, new):
                delta[name] = old
    return out


class Tx:
    def __init__(self, label: str):
        self.label = label
        self.before = Before()
        self.live = False
        self.replay = False

    def note(self, key, reader) -> None:
        if key not in self.before:
            self.before[key] = reader()


class Step:
    def __init__(self, label: str, before: dict, state_before: int, state_after: int):
        self.label = label
        self.before = before
        self.state_before = state_before
        self.state_after = state_after
        self.shared: list = []


class UndoManager:
    def __init__(self):
        self.steps: list = []
        self.redo_stack: list = []
        self.marks: list = []
        self.control = "all"
        self.group = None
        self.auto = True
        self.combine_view = True
        self.combine_layer = True
        self.most = MAX_STEPS

    @contextmanager
    def room(self):
        """Keeps many more steps while a call of an agent works that may have to be taken back whole."""
        was, self.most = self.most, MAX_CALL
        try:
            yield
        finally:
            self.most = was
            self._trim()

    def _trim(self) -> None:
        drop = len(self.steps) - self.most
        if drop > 0:
            del self.steps[:drop]
            self.marks = [m - drop for m in self.marks if m - drop >= 0]

    def bits(self) -> int:
        b = 0
        if self.control != "none":
            b |= 1
        if self.control == "one":
            b |= 2
        if self.auto:
            b |= 4
        if self.group is not None:
            b |= 8
        if self.combine_view:
            b |= 16
        if self.combine_layer:
            b |= 32
        return b

    def reachable_marks(self) -> int:
        return len([m for m in self.marks if m <= len(self.steps)])

    def record(self, step: Step) -> None:
        if self.control == "none":
            return
        if self.group is not None:
            self.group.before.absorb(step.before)
            self.group.shared += step.shared
            if self.group.state_before is None:
                self.group.state_before = step.state_before
            self.group.state_after = step.state_after
            self.redo_stack.clear()
            return
        self.redo_stack.clear()
        self.marks = [m for m in self.marks if m <= len(self.steps)]
        self.steps.append(step)
        if self.control == "one":
            self.steps = [step]
            self.marks = []
        self._trim()

    def begin_group(self) -> None:
        if self.group is not None:
            self.end_group()
        self.group = Step("Group", Before(), None, None)

    def end_group(self) -> bool:
        g = self.group
        if g is None:
            return False
        self.group = None
        if g.before:
            self.marks = [m for m in self.marks if m <= len(self.steps)]
            self.steps.append(g)
            self._trim()
        return True

    def add_mark(self) -> bool:
        if len(self.marks) >= MAX_MARKS:
            return False
        self.marks.append(len(self.steps))
        return True

    def set_control(self, mode: str) -> None:
        if mode != "all":
            self.group = None
            self.marks = []
            self.redo_stack.clear()
        self.control = mode
        if mode == "none":
            self.steps.clear()
        elif mode == "one" and len(self.steps) > 1:
            self.steps = self.steps[-1:]

    def pop_undo(self, n: int) -> list:
        self.end_group()
        out = []
        for _ in range(max(n, 0)):
            if not self.steps:
                break
            s = self.steps.pop()
            self.redo_stack.append(s)
            out.append(s)
        return out

    def pop_redo(self, n: int) -> list:
        out = []
        for _ in range(max(n, 0)):
            if not self.redo_stack:
                break
            s = self.redo_stack.pop()
            self.steps.append(s)
            out.append(s)
        return out

    def undo_to_mark(self):
        valid = [m for m in self.marks if m <= len(self.steps)]
        if not valid:
            return None
        target = valid[-1]
        self.marks = [m for m in self.marks if m < target]
        return len(self.steps) - target
