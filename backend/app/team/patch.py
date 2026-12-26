import math

ATOMS = (int, float, str, bool, type(None))
KEYS = ("id", "guid")
HANDLE_LISTS = frozenset(("entities", "members", "handles", "order", "items"))
LONG = 48
MAX_DEPTH = 40
START, AFTER, END = 0, 1, 2


class PatchError(ValueError):
    pass


def same(a, b) -> bool:
    if a is b:
        return True
    t, u = type(a), type(b)
    if t in ATOMS or u in ATOMS:
        if t is not u or a != b:
            return False
        return t is not float or a != 0.0 or math.copysign(1.0, a) == math.copysign(1.0, b)
    if t is tuple or t is list:
        if u is not list and u is not tuple or len(a) != len(b):
            return False
        return all(x is y or same(x, y) for x, y in zip(a, b))
    if t is dict:
        if u is not dict or len(a) != len(b):
            return False
        for k, x in a.items():
            if k not in b:
                return False
            y = b[k]
            if x is not y and not same(x, y):
                return False
        return True
    return t is u and a == b


def sequence(a: list, b: list):
    n = len(a)
    if len(b) >= n and b[:n] == a:
        return [[], [[END, None, b[n:]]]] if len(b) > n else None
    inb = set(b)
    gone = [x for x in a if x not in inb]
    ina = set(a)
    old = [x for x in a if x in inb]
    kept = [x for x in b if x in ina]
    if old != kept:
        at = {x: i for i, x in enumerate(old)}
        stay = _longest([at[x] for x in kept])
        stay = {old[i] for i in stay}
        moved = [x for x in old if x not in stay]
        gone += moved
        old = [x for x in old if x in stay]
    rest = set(old)
    ins, run, last = [], [], None
    tail = 0
    for i in range(len(b) - 1, -1, -1):
        if b[i] in rest:
            tail = i + 1
            break
    for x in b[:tail]:
        if x in rest:
            if run:
                ins.append([START, None, run] if last is None else [AFTER, last, run])
                run = []
            last = x
        else:
            run.append(x)
    if tail < len(b):
        ins.append([END, None, b[tail:]])
    return [gone, ins] if gone or ins else None


def _longest(seq: list) -> set:
    from bisect import bisect_left

    tops, at, back = [], [], [0] * len(seq)
    for i, v in enumerate(seq):
        k = bisect_left(tops, v)
        if k == len(tops):
            tops.append(v)
            at.append(i)
        else:
            tops[k] = v
            at[k] = i
        back[i] = at[k - 1] if k else -1
    out, i = set(), at[-1] if at else -1
    while i >= 0:
        out.add(seq[i])
        i = back[i]
    return out


def arrange(a: list, p) -> list:
    gone, ins = p
    out = a
    if gone or ins:
        drop = set(gone)
        have = set(a) if ins else ()
        for _m, _x, items in ins:
            for x in items:
                if x in have:
                    drop.add(x)
        out = [x for x in a if x not in drop] if drop else list(a)
    for mode, anchor, items in ins:
        if mode == START:
            out[0:0] = items
        elif mode == AFTER:
            try:
                i = out.index(anchor) + 1
            except ValueError:
                i = len(out)
            out[i:i] = items
        else:
            out.extend(items)
    return out


def _seq_like(a, b, name) -> bool:
    kinds = {type(x) for x in a} | {type(x) for x in b}
    if kinds != {str} and not (kinds == {int} and name in HANDLE_LISTS):
        return False
    return len(set(a)) == len(a) and len(set(b)) == len(b)


def _key_of(a, b):
    for key in KEYS:
        ok = True
        for side in (a, b):
            seen = set()
            for x in side:
                v = x.get(key) if type(x) is dict else None
                if type(v) not in (str, int) or v in seen:
                    ok = False
                    break
                seen.add(v)
            if not ok:
                break
        if ok:
            return key
    return None


def diff(a, b, name: str = ""):
    if same(a, b):
        return None
    if type(a) is dict and type(b) is dict:
        if any(type(k) is not str for k in b) or any(type(k) is not str for k in a):
            return ["=", b]
        out = {}
        for k, y in b.items():
            if k not in a:
                out[k] = ["+", y]
            else:
                x = a[k]
                if x is not y:
                    p = diff(x, y, k)
                    if p is not None:
                        out[k] = p
        for k in a:
            if k not in b:
                out[k] = ["-"]
        return ["{", out]
    if type(a) in (list, tuple) and type(b) in (list, tuple):
        a, b = list(a), list(b)
        if (a or b) and _seq_like(a, b, name):
            p = sequence(a, b)
            return ["[", p[0], p[1]] if p else None
        key = _key_of(a, b) if a or b else None
        if key:
            olds = {x[key]: x for x in a}
            news = {x[key]: x for x in b}
            sub = []
            for i, y in news.items():
                if i in olds:
                    p = diff(olds[i], y)
                    if p is not None:
                        sub.append([i, p])
            order = sequence(list(olds), list(news)) or [[], []]
            return ["#", key, sub, order[0], order[1], [y for i, y in news.items() if i not in olds]]
        if len(a) >= LONG and b:
            m = min(len(a), len(b))
            i = 0
            while i < m and same(a[i], b[i]):
                i += 1
            j = 0
            while j < m - i and same(a[-1 - j], b[-1 - j]):
                j += 1
            if i + j > len(b) // 2:
                return ["~", len(a), i, len(a) - i - j, b[i:len(b) - j]]
    return ["=", b]


def apply(a, p, join=None):
    op = p[0]
    if op == "=" or op == "+":
        return p[1]
    if op == "{":
        if type(a) is not dict:
            return a
        out = dict(a)
        for k, q in p[1].items():
            if q[0] == "-":
                out.pop(k, None)
            elif q[0] == "+":
                out[k] = join(out[k], q[1]) if join and k in out else q[1]
            elif k in out:
                out[k] = apply(out[k], q, join)
        return out
    if type(a) not in (list, tuple):
        return a
    if op == "[":
        try:
            return arrange(list(a), (p[1], p[2]))
        except TypeError:
            return a
    if op == "#":
        key = p[1]
        rows = {}
        for x in a:
            v = x.get(key) if type(x) is dict else None
            if type(v) not in (str, int) or v in rows:
                return a
            rows[v] = x
        order = arrange(list(rows), (p[3], p[4]))
        for i, q in p[2]:
            if i in rows:
                rows[i] = apply(rows[i], q)
        for x in p[5]:
            rows[x[key]] = x
        return [rows[i] for i in order if i in rows]
    if op == "~":
        if len(a) != p[1]:
            return a
        out = list(a)
        out[p[2]:p[2] + p[3]] = p[4]
        return out
    raise PatchError("Unknown change.")


def atoms(p, at: tuple):
    op = p[0]
    if op == "{":
        for k, q in p[1].items():
            yield from atoms(q, at + (k,))
    elif op == "#":
        for i, q in p[2]:
            yield from atoms(q, at + (i,))
        for i in p[3]:
            yield at + (i,)
        for _m, _x, items in p[4]:
            for i in items:
                yield at + (i,)
    elif op == "[":
        for i in p[1]:
            yield at + (i,)
        for _m, _x, items in p[2]:
            for i in items:
                yield at + (i,)
    else:
        yield at


def _seq_ok(gone, ins) -> bool:
    if type(gone) is not list or type(ins) is not list or any(type(x) not in (str, int) for x in gone):
        return False
    for run in ins:
        if type(run) is not list or len(run) != 3 or run[0] not in (START, AFTER, END) or type(run[2]) is not list:
            return False
        if run[1] is not None and type(run[1]) not in (str, int) or any(type(x) not in (str, int) for x in run[2]):
            return False
    return True


def check(p, depth: int = 0, child: bool = False) -> None:
    if type(p) is not list or not p or depth > MAX_DEPTH:
        raise PatchError("A change is not in the expected form.")
    op = p[0]
    if op == "=" and len(p) == 2:
        return
    if child and (op == "+" and len(p) == 2 or op == "-" and len(p) == 1):
        return
    if op == "{" and len(p) == 2 and type(p[1]) is dict:
        for q in p[1].values():
            check(q, depth + 1, True)
        return
    if op == "[" and len(p) == 3 and _seq_ok(p[1], p[2]):
        return
    if op == "#" and len(p) == 6 and p[1] in KEYS and type(p[2]) is list and type(p[5]) is list and _seq_ok(p[3], p[4]):
        for row in p[2]:
            if type(row) is not list or len(row) != 2 or type(row[0]) not in (str, int):
                raise PatchError("A change is not in the expected form.")
            check(row[1], depth + 1)
        for x in p[5]:
            if type(x) is not dict or type(x.get(p[1])) not in (str, int):
                raise PatchError("A change is not in the expected form.")
        return
    if op == "~" and len(p) == 5 and all(type(x) is int and x >= 0 for x in p[1:4]) and type(p[4]) is list and p[2] + p[3] <= p[1]:
        return
    raise PatchError("A change is not in the expected form.")
