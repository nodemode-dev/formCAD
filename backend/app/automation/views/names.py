"""Names in values that no part of the engine knows: they are refused before anything is changed."""

import contextvars
import difflib
import dis
import functools
import importlib
import re
import sys
import types

from app.automation import honest, params

VALUES: contextvars.ContextVar = contextvars.ContextVar("formcad_agent_values", default=None)
FREE = frozenset({"psets", "params", "values", "fields", "rows", "settings", "k", "demand", "properties", "attributes", "members", "graph", "inputs"})
SKIP = frozenset({"document", "source"})
MOST = 600
_known: dict = {}


def values(args: dict) -> honest.Given:
    """The values of a call, which remember what was looked at."""
    given = honest.Given(args.get("values") or {})
    VALUES.set(given)
    return given


def _endpoint(app, method: str, path: str):
    """The route that will answer, also inside included routers, which newer versions of the web framework keep as one entry."""

    def look(routes):
        for r in routes:
            inside = getattr(r, "effective_candidates", None)
            if inside is None and getattr(r, "endpoint", None) is None:
                inside = getattr(r, "routes", None)
            if inside is not None:
                got = look((inside() if callable(inside) else inside) or [])
                if got is not None:
                    return got
                continue
            shape = getattr(r, "path_regex", None)
            if shape is not None and shape.match(path) and method in (getattr(r, "methods", None) or ()):
                return r
        return None

    return look(app.router.routes)


def _consts(code, out: set) -> None:
    for c in code.co_consts:
        if isinstance(c, str) and 0 < len(c) < 40 and re.match(r"[A-Za-z_]\w*\Z", c):
            out.add(c)
        elif isinstance(c, (tuple, frozenset)):
            out.update(x for x in c if isinstance(x, str))
        elif isinstance(c, types.CodeType):
            _consts(c, out)


def _names(code) -> set:
    out = set(code.co_names)
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out |= _names(c)
    return out


def _brought(code) -> list:
    """The modules and functions that a function imports inside itself."""
    out, module = [], None
    for op in dis.get_instructions(code):
        if op.opname == "IMPORT_NAME":
            module = importlib.import_module(op.argval) if str(op.argval).split(".")[0] == "app" else None
            out += [module] if module is not None else []
        elif op.opname == "IMPORT_FROM" and module is not None:
            found = getattr(module, op.argval, None) or sys.modules.get("%s.%s" % (module.__name__, op.argval))
            out += [found] if found is not None else []
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out += _brought(c)
    return out


def _callables(table):
    """The functions kept in a table, from which one is picked while the program runs."""
    for value in table.values() if isinstance(table, dict) else table:
        for job in value if isinstance(value, (tuple, list)) else (value,):
            if isinstance(job, (types.FunctionType, functools.partial)):
                yield job


def _next(fn, code, tables: bool, out: set) -> list:
    """What a function may call: by name, through a module, out of a table, or from its closure. Names in tables go to out."""
    env, words = fn.__globals__, _names(code)
    found = [env[n] for n in words if n in env] + _brought(code)
    found += [getattr(m, n) for m in found if isinstance(m, types.ModuleType) and m.__name__.startswith("app.") for n in words if hasattr(m, n)]
    for cell in fn.__closure__ or ():
        try:
            found.append(cell.cell_contents)
        except ValueError:
            continue
    calls = []
    for v in found:
        if isinstance(v, (types.FunctionType, functools.partial)) or hasattr(v, "__wrapped__"):
            calls.append(v)
        elif isinstance(v, (tuple, list, dict, set, frozenset)) and len(v) < 200:
            out.update(x for x in v if isinstance(x, str))
            calls += _callables(v) if tables else []
    return calls


def _reach(fn, out: set) -> None:
    """All the names that a function and what it calls could read from what it is given; nearest first, up to a limit."""
    row, seen = [(fn, 0)], set()
    while row and len(seen) < MOST:
        fn, depth = row.pop(0)
        while hasattr(fn, "__wrapped__") or isinstance(fn, functools.partial):
            fn = fn.func if isinstance(fn, functools.partial) else fn.__wrapped__
        code = getattr(fn, "__code__", None)
        if code is None or code in seen or not str(getattr(fn, "__module__", "")).startswith("app."):
            continue
        seen.add(code)
        _consts(code, out)
        row += [(f, depth + 1) for f in _next(fn, code, depth > 0, out)]


def _fields(route):
    """(the names a route takes, whether that list is complete)"""
    fn = route.endpoint
    if fn in _known:
        return _known[fn]
    model = None
    field = getattr(route, "body_field", None)
    if field is not None:
        found = getattr(field, "type_", None) or getattr(getattr(field, "field_info", None), "annotation", None)
        model = next((m for m in (found, *getattr(found, "__args__", ())) if hasattr(m, "model_fields")), None)
    if model is not None and (model.model_config or {}).get("extra") != "allow" and model.model_fields:
        names = set(model.model_fields) | {f.alias for f in model.model_fields.values() if f.alias}
        got = (names, True)
    else:
        names = set(model.model_fields) if model is not None else set()
        _reach(fn, names)
        got = (names, False)
    _known[fn] = got
    return got


def _job(route, path: str) -> set:
    """The names one job of a route takes, where the last part of the address picks a function from a table, such as site/do/parcel."""
    fn, word = route.endpoint, path.rsplit("/", 1)[-1]
    key = (fn, word)
    if key not in _known:
        out: set = set()
        for n in _names(fn.__code__):
            table = fn.__globals__.get(n)
            if isinstance(table, dict) and word in table:
                for job in table[word] if isinstance(table[word], (tuple, list)) else (table[word],):
                    if callable(job):
                        _reach(job, out)
        _known[key] = out
    return _known[key]


def _odd(body: dict, names: set, full: bool) -> list:
    out = []
    for key, value in body.items():
        if key in names or key in SKIP:
            if key in ("elements", "items") and isinstance(value, list):
                for row in value[:50]:
                    if isinstance(row, dict) and not full:
                        out += _odd(row, names, False)
            continue
        out.append((key, next(iter(difflib.get_close_matches(key, list(names), 1, 0.6)), "") if full else params.slip(key, sorted(names, key=lambda n: (not n.islower(), n)))))
    return list(dict.fromkeys(out))


def _say(odd: list, names, listed: bool) -> str:
    text = " ".join("%s is not known here%s" % (k, "; did you mean %s?" % near if near else ".") for k, near in odd)
    return text + (" It takes %s." % ", ".join(sorted(names)) if listed else "") + " Nothing was changed."


def refusal(app, method: str, path: str, body) -> str:
    given = VALUES.get()
    whole = isinstance(body, dict) and given is not None and (body is given or len(body) >= len(given) and all(k in dict.keys(body) for k in dict.keys(given)))
    if given is not None and not whole:
        unread = [k for k in dict.keys(given) if k not in given.read and k not in SKIP and dict.get(given, k) not in (None, "", [], {})]
        if unread:
            seen = sorted(given.read)
            return _say([(k, next(iter(difflib.get_close_matches(k, seen, 1, 0.6)), "")) for k in unread], seen, bool(seen))
    if not isinstance(body, dict) or method in ("GET", "DELETE"):
        return ""
    route = _endpoint(app, method, path.split("?", 1)[0])
    if route is None:
        return ""
    names, full = _fields(route)
    names = names if full else names | _job(route, path.split("?", 1)[0])
    if not names:
        return ""
    odd = _odd({k: dict.get(body, k) for k in dict.keys(body)}, names, full)
    return _say(odd, names, full) if odd else ""


def not_seen(values, answer) -> list:
    """Names that were given but that the thing just made does not carry. They may have been used in another way, so this is a hint only."""
    made = answer.get("result") if isinstance(answer, dict) and isinstance(answer.get("result"), dict) else answer
    if not isinstance(values, dict) or not isinstance(made, dict) or not made.get("id") or not set(values) & set(made):
        return []
    return sorted(k for k, v in dict.items(values) if k not in made and v not in (None, "", [], {}) and k not in ("id", "document"))
