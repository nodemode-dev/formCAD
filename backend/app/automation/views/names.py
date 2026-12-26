"""Names in values that no part of the engine knows: they are refused before anything is changed."""

import contextvars
import difflib
import re
import types

from app.automation import honest

VALUES: contextvars.ContextVar = contextvars.ContextVar("formcad_agent_values", default=None)
FREE = frozenset({"psets", "params", "values", "fields", "rows", "settings", "k", "demand", "properties", "attributes", "members", "graph", "inputs"})
SKIP = frozenset({"document", "source"})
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
        if isinstance(c, str) and 1 < len(c) < 40 and re.match(r"[A-Za-z_]\w*\Z", c):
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


def _reach(fn, out: set, seen: set, depth: int) -> None:
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    code = getattr(fn, "__code__", None)
    if code is None or code in seen or depth > 4 or not str(getattr(fn, "__module__", "")).startswith("app."):
        return
    seen.add(code)
    _consts(code, out)
    env = fn.__globals__
    names = _names(code)
    modules = [env[n] for n in names if isinstance(env.get(n), types.ModuleType) and env[n].__name__.startswith("app.")]
    for n in names:
        v = env.get(n)
        if isinstance(v, types.FunctionType):
            _reach(v, out, seen, depth + 1)
        elif isinstance(v, (tuple, list, dict, set, frozenset)) and len(v) < 200:
            out.update(x for x in v if isinstance(x, str))
        for m in modules:
            w = getattr(m, n, None)
            if isinstance(w, types.FunctionType):
                _reach(w, out, seen, depth + 1)
            elif n.isupper() and isinstance(w, (tuple, list, dict, set, frozenset)) and len(w) < 200:
                out.update(x for x in w if isinstance(x, str))


def _fields(route):
    """(the names a route takes, whether that list is complete)"""
    fn = route.endpoint
    if fn in _known:
        return _known[fn]
    model = None
    field = getattr(route, "body_field", None)
    if field is not None:
        found = getattr(field, "type_", None) or getattr(getattr(field, "field_info", None), "annotation", None)
        model = found if hasattr(found, "model_fields") else None
    if model is not None and (model.model_config or {}).get("extra") != "allow" and model.model_fields:
        names = set(model.model_fields) | {f.alias for f in model.model_fields.values() if f.alias}
        got = (names, True)
    else:
        names = set(model.model_fields) if model is not None else set()
        _reach(fn, names, set(), 0)
        got = (names, False)
    _known[fn] = got
    return got


def _odd(body: dict, names: set, full: bool) -> list:
    out = []
    for key, value in body.items():
        if key in names or key in SKIP:
            if key in ("elements", "items") and isinstance(value, list):
                for row in value[:50]:
                    if isinstance(row, dict) and not full:
                        out += _odd(row, names, False)
            continue
        near = difflib.get_close_matches(key, [n for n in names if len(n) > 2], 1, 0.6 if full else 0.8)
        if full or near and len(key) > 3:
            out.append((key, near[0] if near else ""))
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
    if not names:
        return ""
    odd = _odd({k: dict.get(body, k) for k in dict.keys(body)}, names, full)
    return _say(odd, names, full) if odd else ""
