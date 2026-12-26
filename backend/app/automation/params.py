"""What each command takes: the names of its parameters, found by reading its code, with the kind, the unit and a few words for each."""

import dis
import re
import types

DICTISH = ("args", "a", "raw", "vals", "values", "v", "body", "given", "req", "p", "data", "spec", "opts", "kw", "ask", "item", "o", "params", "options")
DEPTH = 5
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_\-]{0,40}\Z")

LENGTH, ANGLE = "length", "degrees"
POINT = "point [x, y] or [x, y, z]"
HANDLE, HANDLES = "handle (whole number)", "list of handles"
YES = "true or false"

GLOSSARY = {
    "handle": (HANDLE, "", "The object to work on."),
    "handles": (HANDLES, "", "The objects to work on; the selection when left out."),
    "ids": ("list", "", "The ids to work on."),
    "id": ("text", "", "The id of the thing to work on."),
    "name": ("text", "", "A name."),
    "new_name": ("text", "", "The new name."),
    "label": ("text", "", "The name shown in the tree or list."),
    "path": ("file path", "", "A file in a granted folder."),
    "file": ("file path", "", "A file in a granted folder."),
    "files": ("list of file paths", "", "Files in granted folders."),
    "folder": ("folder path", "", "A granted folder."),
    "pdf": ("file path", "", "The PDF file to write."),
    "out": ("file path", "", "The file to write."),
    "point": (POINT, LENGTH, "Where to put it."),
    "position": (POINT, LENGTH, "Where to put it."),
    "at": (POINT, LENGTH, "Where to put it."),
    "location": (POINT, LENGTH, "Where the dimension line or note goes."),
    "points": ("list of points", LENGTH, "The points, in order."),
    "vertices": ("list of points", LENGTH, "The corners, in order."),
    "center": (POINT, LENGTH, "The centre."),
    "centre": (POINT, LENGTH, "The centre."),
    "base": (POINT, LENGTH, "The base point that stays where it is."),
    "origin": (POINT, LENGTH, "The origin."),
    "from": (POINT, LENGTH, "The first point."),
    "to": (POINT, LENGTH, "The second point."),
    "p1": (POINT, LENGTH, "The first point or corner."),
    "p2": (POINT, LENGTH, "The second point or opposite corner."),
    "p3": (POINT, LENGTH, "The third point."),
    "p13": (POINT, LENGTH, "The first point measured."),
    "p14": (POINT, LENGTH, "The second point measured."),
    "def_point": (POINT, LENGTH, "Where the dimension line goes."),
    "start": (POINT, LENGTH, "The start point."),
    "end": (POINT, LENGTH, "The end point."),
    "through": (POINT, LENGTH, "A point it passes through."),
    "pick": (POINT, LENGTH, "A point on or in the object, as a click would give."),
    "corner": (POINT, LENGTH, "A corner."),
    "delta": ("[dx, dy] or [dx, dy, dz]", LENGTH, "How far to move."),
    "translate": ("[dx, dy, dz]", LENGTH, "How far to move."),
    "window": ("[x1, y1, x2, y2]", LENGTH, "The area, by two corners."),
    "direction": ("[x, y, z]", "", "The direction."),
    "normal": ("[x, y, z]", "", "The direction the plane faces."),
    "axis": ("axis", "", "The axis, as x, y, z or a direction."),
    "xdir": ("[x, y, z]", "", "The direction of the sketch's x axis."),
    "radius": ("number", LENGTH, "The radius."),
    "size": ("number", LENGTH, "The size."),
    "radius2": ("number", LENGTH, "The second radius."),
    "radii": ("list of numbers", LENGTH, "The radii."),
    "diameter": ("number", LENGTH, "The diameter."),
    "height": ("number", LENGTH, "The height."),
    "width": ("number", LENGTH, "The width."),
    "length": ("number", LENGTH, "The length."),
    "depth": ("number", LENGTH, "The depth."),
    "thickness": ("number", LENGTH, "The thickness."),
    "distance": ("number", LENGTH, "The distance."),
    "distance2": ("number", LENGTH, "The second distance."),
    "d1": ("number", LENGTH, "The first distance."),
    "d2": ("number", LENGTH, "The second distance."),
    "offset": ("number", LENGTH, "The offset."),
    "gap": ("number", LENGTH, "The gap."),
    "spacing": ("number", LENGTH, "The spacing."),
    "row_spacing": ("number", LENGTH, "The distance between rows."),
    "column_spacing": ("number", LENGTH, "The distance between columns."),
    "elevation": ("number", LENGTH, "The height above zero."),
    "clearance": ("number", LENGTH, "The free space to keep."),
    "tolerance": ("number", LENGTH, "How exact the result has to be."),
    "arc_length": ("number", LENGTH, "The length along the arc."),
    "angle": ("number", ANGLE, "The angle, counter-clockwise."),
    "rotation": ("number", ANGLE, "The turn, counter-clockwise."),
    "text_angle": ("number", ANGLE, "The turn of the text."),
    "start_angle": ("number", ANGLE, "The angle it starts at."),
    "end_angle": ("number", ANGLE, "The angle it ends at."),
    "scale": ("number", "times", "The scale; 1 keeps the size."),
    "factor": ("number", "times", "The factor; 1 keeps the size."),
    "count": ("whole number", "", "How many."),
    "rows": ("whole number", "", "How many rows."),
    "columns": ("whole number", "", "How many columns."),
    "sides": ("whole number", "", "How many sides."),
    "segments": ("whole number", "", "How many pieces."),
    "index": ("whole number", "", "The number of the item, counted from 0."),
    "index2": ("whole number", "", "The number of the second item, counted from 0."),
    "limit": ("whole number", "", "The most rows to return."),
    "degree": ("whole number", "", "The degree of the curve or surface."),
    "transparency": ("0 to 90", "percent", "How much shows through."),
    "density": ("number", "kg/m3", "The density."),
    "text": ("text", "", "The text."),
    "contents": ("text", "", "The text."),
    "description": ("text", "", "A few words about it."),
    "message": ("text", "", "A few words about the change."),
    "layer": ("text", "", "The layer's name."),
    "style": ("text", "", "The style's name."),
    "pattern": ("text", "", "The pattern's name, such as ANSI31 or SOLID."),
    "pattern_name": ("text", "", "The pattern's name, such as ANSI31 or SOLID."),
    "color": ("colour", "", "A colour number from 1 to 255, a name or [r, g, b]."),
    "colour": ("colour", "", "A colour number from 1 to 255, a name or [r, g, b]."),
    "rgb": ("[r, g, b]", "", "The colour, 0 to 255 each."),
    "lineweight": ("number", "1/100 mm", "The line weight."),
    "justify": ("text", "", "The side of the text the point is on, such as MC for middle centre."),
    "unit": ("mm, cm, m, in or ft", "", "The unit of the file."),
    "units": ("mm, cm, m, in or ft", "", "The unit of every length."),
    "version": ("text", "", "The file version, such as R2018."),
    "layout": ("text", "", "The layout's name; Model for model space."),
    "paper": ("text", "", "The paper's name, such as A3."),
    "dpi": ("number", "dots per inch", "How fine the picture is."),
    "sketch": ("text", "", "The sketch's id or name."),
    "feature": ("text", "", "The feature's id or name."),
    "body": (HANDLE, "", "The body, by its handle."),
    "bodies": (HANDLES, "", "The bodies, by their handles."),
    "face": ("whole number", "", "The face, by the pid that formcad_topology gives it."),
    "faces": ("list of whole numbers", "", "The faces, by the pids that formcad_topology gives them."),
    "edge": ("whole number", "", "The edge, by the pid that formcad_topology gives it."),
    "edges": ("list of whole numbers", "", "The edges, by the pids that formcad_topology gives them."),
    "plane": ("XY, XZ, YZ or a plane's name", "", "The plane to draw on."),
    "params": ("object", "", "The feature's parameters by name; they may also be given beside it."),
    "refs": ("object", "", "The faces, edges and sketches the feature uses."),
    "after": ("text", "", "The feature to insert it behind."),
    "suppressed": (YES, "", "Whether the feature is left out."),
    "closed": (YES, "", "Whether the last point joins the first."),
    "copy": (YES, "", "Whether the original stays."),
    "erase": (YES, "", "Whether the original goes."),
    "keep": (YES, "", "Whether the original stays."),
    "keep_tools": (YES, "", "Whether the cutting bodies stay."),
    "keep_inputs": (YES, "", "Whether the curves it is made from stay."),
    "merge": (YES, "", "Whether the result joins the body it touches."),
    "all": (YES, "", "Whether to take everything."),
    "force": (YES, "", "Whether to go on although something would be lost."),
    "redefine": (YES, "", "Whether an existing definition is replaced."),
    "replace": (YES, "", "Whether what is there is replaced."),
    "visible": (YES, "", "Whether it shows."),
    "associative": (YES, "", "Whether it follows the objects it was made from."),
    "annotative": (YES, "", "Whether its size follows the annotation scale."),
    "binary": (YES, "", "Whether the file is written in binary form."),
    "explode": (YES, "", "Whether it is broken into its parts."),
    "cascade": (YES, "", "Whether everything that depends on it goes too."),
    "expr": ("number or expression", "", "The value, or an expression with parameter names."),
    "value": ("value", "", "The value."),
    "values": ("list or object", "", "The values."),
    "tools": (HANDLES, "", "The bodies that cut or join."),
    "targets": (HANDLES, "", "The bodies that are changed."),
    "kind": ("text", "", "Which kind to make."),
    "type": ("text", "", "Which type to make."),
    "mode": ("text", "", "How it works; a wrong word is answered with the right ones."),
    "action": ("text", "", "What to do; a wrong word is answered with the right ones."),
    "option": ("text", "", "What to do; a wrong word is answered with the right ones."),
    "op": ("text", "", "What to do; a wrong word is answered with the right ones."),
    "method": ("text", "", "How it is made; a wrong word is answered with the right ones."),
    "outline": ("list of points", "mm", "The outline, in order."),
    "storey": ("text", "", "The storey's id, such as L0."),
    "host": ("text", "", "The element that carries it, such as the wall of a door."),
    "sill": ("number", "mm", "The height above the floor."),
    "slope": ("number", ANGLE, "The slope."),
    "profile": ("name or object", "", "A section name such as IPE300, or {kind: rect, w, d} in mm."),
    "roof": ("flat, single, hip or gable", "", "The shape of the roof."),
    "rise": ("number", "mm", "The height climbed."),
    "going": ("number", "mm", "The depth of one tread."),
    "risers": ("whole number", "", "How many steps up."),
    "z": ("number", "mm", "The height above the storey."),
    "external": (YES, "", "Whether it stands outside."),
    "layers": ("list", "", "The layers from outside to inside, each with material and thickness in mm."),
}

OVERRIDES = {
    "arc": {"points": ("three points", LENGTH, "The start, a point on the arc and the end.")},
    "circle": {"points": ("two or three points", LENGTH, "The ends of a diameter, or three points on the circle.")},
    "rectang": {"center": (YES, "", "Whether p1 is the centre."), "dimensions": ("[width, height]", LENGTH, "The size, instead of p2."), "fillet": ("number", LENGTH, "The radius of the corners.")},
    "polygon": {"inscribed": (YES, "", "Whether the corners, and not the sides, touch the circle."), "edge": ("two points", LENGTH, "One side, instead of centre and radius.")},
    "text": {"height": ("number", LENGTH, "The height of the letters.")},
    "zoom": {"mode": ("extents, all, window, previous or scale", "", "What to show."), "factor": ("number", "times", "The zoom factor.")},
    "setvar": {"name": ("text", "", "The system variable's name.")},
    "offset": {"side": (POINT, LENGTH, "A point on the side the copy goes to."), "handle": (HANDLE, "", "The curve to offset.")},
    "pushpull": {"distance": ("number", LENGTH, "How far the face moves, out of the body when positive."), "radius": ("number", LENGTH, "The new radius of a round face.")},
    "extrude": {"height": ("number", LENGTH, "How far it goes up, or down when negative.")},
    "hatch": {"points": ("list of points", LENGTH, "Points inside the areas to fill."), "scale": ("number", "times", "The scale of the pattern.")},
    "insert": {"name": ("text", "", "The block's name."), "scale": ("number or [x, y, z]", "times", "The scale.")},
    "export": {"path": ("file path", "", "The file to write; its extension decides the format.")},
    "fillet": {"radius": ("number", LENGTH, "The radius of the rounding.")},
}
LAYER_ROW = ("name", "color", "linetype", "lineweight", "transparency", "description", "on", "frozen", "locked", "plot")
EXTRA = {
    "layer.new": LAYER_ROW, "layer.set": LAYER_ROW, "layer.rename": ("name", "to"), "layer.delete": ("name",), "layer.current": ("name",), "layer.merge": ("names", "into"),
    "plot": ("layout", "path", "paper", "scale", "area", "window", "landscape", "dpi", "style"),
}
ELEMENTS = {
    "bwall": ("start", "end", "points", "height", "thickness", "layers", "external", "bulge", "type", "material"),
    "bslab": ("outline", "thickness", "layers", "type", "material", "offset"),
    "broof": ("outline", "roof", "slope", "edge", "thickness", "layers", "type", "material"),
    "bcolumn": ("at", "grid", "profile", "height", "rotation", "material"),
    "bbeam": ("start", "end", "profile", "z", "z2", "material"),
    "bstair": ("start", "direction", "shape", "width", "rise", "risers", "going", "turn"),
    "brailing": ("points", "height", "host"),
    "bcurtain": ("start", "end", "height", "cols", "rows", "mullion"),
    "bdoor": ("host", "at", "width", "height", "swing", "type"),
    "bwindow": ("host", "at", "width", "height", "sill", "type"),
}
GLOSSARY.update({
    "linetype": ("text", "", "The linetype's name, such as CENTER."), "on": (YES, "", "Whether the layer shows."), "frozen": (YES, "", "Whether the layer is frozen."),
    "locked": (YES, "", "Whether the layer is locked."), "plot": (YES, "", "Whether the layer is printed."), "into": ("text", "", "The one that stays."),
    "area": ("extents, limits, window or layout", "", "What to print."), "landscape": (YES, "", "Whether the sheet lies on its long side."),
})


def _function(value):
    seen = 0
    while hasattr(value, "__wrapped__") and seen < 5:
        value, seen = value.__wrapped__, seen + 1
    return value if isinstance(value, types.FunctionType) else None


def _words(value, out: set) -> None:
    """The names in a constant table, such as ("name", "color") or (("name", "Name"), ...)."""
    if isinstance(value, dict):
        value = tuple(value)
    if not isinstance(value, (tuple, list, frozenset, set)) or len(value) > 80:
        return
    for item in value:
        first = item[0] if isinstance(item, (tuple, list)) and item else item
        if isinstance(first, str) and WORD.match(first) and not first.isupper():
            out.add(first)


def _loads(op, held: set) -> bool:
    if not op.opname.startswith(("LOAD_FAST", "LOAD_DEREF", "LOAD_CLOSURE")):
        return False
    names = op.argval if isinstance(op.argval, tuple) else (op.argval,)
    return bool(held.intersection(names))


def _target(ins, i: int, env: dict, cells: dict):
    """The function that instruction i loads, also through a module such as ops.new_balloon."""
    op = ins[i]
    if op.opname in ("LOAD_GLOBAL", "LOAD_NAME"):
        value = env.get(op.argval)
    elif op.opname == "LOAD_DEREF":
        value = cells.get(op.argval)
    else:
        return None
    if isinstance(value, types.ModuleType) and i + 1 < len(ins) and ins[i + 1].opname in ("LOAD_ATTR", "LOAD_METHOD"):
        value = getattr(value, str(ins[i + 1].argval), None)
    return _function(value)


def _read(code, held: set, env: dict, cells: dict, found: set, depth: int, seen: set) -> None:
    ins = [op for op in dis.get_instructions(code) if op.opname not in ("NOP", "CACHE", "RESUME", "PRECALL", "PUSH_NULL", "EXTENDED_ARG")]
    held = set(held)
    tables: set = set()
    by_name = False
    for i, op in enumerate(ins):
        following = ins[i + 1 : i + 5]
        if op.opname == "LOAD_GLOBAL" and op.argval == "dict" or op.opname.startswith("LOAD_FAST") and _loads(op, held):
            for later in ins[i + 1 : i + 14]:
                if later.opname == "STORE_FAST":
                    if op.opname == "LOAD_GLOBAL" and any(_loads(x, held) for x in ins[i + 1 : i + 5]) or (following and following[0].opname in ("LOAD_ATTR", "LOAD_METHOD") and following[0].argval in ("copy", "model_dump")):
                        held.add(later.argval)
                    break
                if later.opname.startswith(("POP_JUMP", "RETURN", "FOR_ITER")):
                    break
        if _loads(op, held) and following:
            a = following[0]
            if a.opname == "LOAD_CONST" and isinstance(a.argval, str) and WORD.match(a.argval):
                if len(following) > 1 and (following[1].opname.startswith("BINARY_SUBSCR") or following[1].opname.startswith("STORE_SUBSCR") or following[1].opname == "BINARY_OP"):
                    if not following[1].opname.startswith("STORE_SUBSCR"):
                        found.add(a.argval)
            elif a.opname in ("LOAD_ATTR", "LOAD_METHOD") and a.argval in ("get", "pop", "setdefault") and len(following) > 1:
                b = following[1]
                if b.opname == "LOAD_CONST" and isinstance(b.argval, str) and WORD.match(b.argval):
                    found.add(b.argval)
                else:
                    by_name = True
            elif a.opname.startswith("LOAD_FAST") and len(following) > 1 and following[1].opname.startswith("BINARY_SUBSCR") or a.opname == "CONTAINS_OP" and i and ins[i - 1].opname.startswith("LOAD_FAST"):
                by_name = True
        if op.opname == "LOAD_CONST" and isinstance(op.argval, str) and WORD.match(op.argval) and len(following) > 1 and _loads(following[0], held) and following[1].opname == "CONTAINS_OP":
            found.add(op.argval)
        if op.opname == "LOAD_CONST":
            _words(op.argval, tables)
        elif op.opname == "LOAD_GLOBAL" and str(op.argval).isupper():
            _words(env.get(op.argval), tables)
        helper = _target(ins, i, env, cells) if depth < DEPTH else None
        if helper is not None and str(helper.__module__).startswith("app."):
            hands = False
            for later in ins[i + 1 : i + 24]:
                if _loads(later, held):
                    hands = True
                    break
                if later.opname in ("POP_TOP", "RETURN_VALUE"):
                    break
            if hands:
                _enter(helper, held, found, depth + 1, seen)
    if by_name:
        found |= tables
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            inner = held | {n for n in const.co_varnames[: const.co_argcount] if n in ("args", "a", "vals")}
            _read(const, inner, env, cells, found, depth, seen)


def _enter(fn, held: set, found: set, depth: int, seen: set) -> None:
    if fn.__code__ in seen:
        return
    seen.add(fn.__code__)
    code = fn.__code__
    names = code.co_varnames[: code.co_argcount + code.co_kwonlyargcount]
    mine = {n for n in names if n in DICTISH or n in held}
    cells = {}
    for name, cell in zip(code.co_freevars, fn.__closure__ or ()):
        try:
            cells[name] = cell.cell_contents
        except ValueError:
            pass
    if mine:
        _read(code, mine, fn.__globals__, cells, found, depth, seen)


def feature_type(spec):
    """The feature a command adds, when it is one that adds a feature."""
    fn = _function(spec.execute)
    if fn is None or not fn.__module__.startswith("app.cmd.commands."):
        return None
    from app.part import registry

    names = set(fn.__code__.co_names)
    if not names & {"sketch_feature", "add_from"}:
        return None
    for const in fn.__code__.co_consts:
        if isinstance(const, str) and const in registry.TYPES:
            return registry.TYPES[const]
    return None


_cache: dict = {}


def names_of(spec) -> list:
    if spec.execute is None:
        return []
    hit = _cache.get(spec.name)
    if hit is None or hit[0] is not spec.execute:
        from app.automation import forms

        curated = forms.CURATED.get(spec.name)
        found: set = set()
        fn = _function(spec.execute)
        if fn is not None:
            _enter(fn, {"args"}, found, 0, set())
        kind = feature_type(spec)
        found |= {n for n in forms._args_of(spec.execute) if n != spec.name and n not in _shapes()}
        if kind is not None:
            found -= {kind.type, "kind", "cut", "path", "sections", "type", "angle", "depth"}
            found |= {p.name for p in kind.params} | {s.name for s in kind.refs}
        wide = set(found)
        element = ELEMENTS.get(spec.name)
        if element:
            found = set(element) | {"storey", "name"}
        found |= set(EXTRA.get(spec.name, ())) | set(curated[0] if curated else ())
        if fn is not None and fn.__module__.endswith(".direct"):
            found |= {n + "s" for n in ("face", "edge") if n in found}
        found -= {"document", "inputs"}
        hit = _cache[spec.name] = (spec.execute, sorted(found), wide | found | {n[:-1] for n in found if n.endswith("1")} | {"document", "inputs"})
    return hit[1]


def slip(given: str, names) -> str:
    """The name that was meant when a word is one slip of the keyboard away from it: a letter missing, added, wrong or swapped. Singular and plural are not slips."""

    def one_off(a: str, b: str) -> bool:
        if a == b or abs(len(a) - len(b)) > 1:
            return False
        i = 0
        while i < min(len(a), len(b)) and a[i] == b[i]:
            i += 1
        if len(a) == len(b):
            return a[i + 1 :] == b[i + 1 :] or a[i : i + 2] == b[i : i + 2][::-1] and a[i + 2 :] == b[i + 2 :]
        short, long = (a, b) if len(a) < len(b) else (b, a)
        return short[i:] == long[i + 1 :] and not (long == short + "s" and not short.endswith("s"))

    word = str(given).lower()
    return next((n for n in names if len(n) > 3 and one_off(word, n.lower())), "") if len(word) > 3 else ""


def misspelt(spec, given) -> list:
    """The names that are no parameter of the command but close to one: (given, meant)."""
    names = names_of(spec)
    if not names:
        return []
    wide = _cache[spec.name][2]
    out = []
    for key in given:
        near = slip(key, names) if key not in wide else ""
        if near:
            out.append((str(key), near))
    return out


def _shapes() -> set:
    from app.part import registry

    return {t for t in registry.TYPES if "_" in t}


def _own(spec) -> dict:
    kind = feature_type(spec)
    if kind is None:
        return {}
    out = {}
    for p in kind.params:
        unit = {"length": LENGTH, "angle": ANGLE}.get(p.kind, p.unit or "")
        text = p.label or p.name
        if p.choices:
            text += "; one of %s" % ", ".join(str(c) for c in p.choices)
        if p.default not in (None, "", [], {}):
            text += "; %s when left out" % p.default
        out[p.name] = (p.kind, unit, text + ".")
    for s in kind.refs:
        out[s.name] = ("list of references" if s.multi else "reference", "", "%s%s." % (s.label or s.name, "" if s.required else ", if any"))
    return out


def plain(name: str) -> str:
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").replace("-", " ").strip().lower()
    return text[:1].upper() + text[1:] + "."


def about(name: str, command: str = "", own: dict | None = None) -> tuple:
    """(kind, unit, words) for one parameter; the kind is empty when nothing is known about it."""
    if own and name in own:
        return own[name]
    if name in OVERRIDES.get(command, {}):
        return OVERRIDES[command][name]
    return GLOSSARY.get(name) or ("", "", plain(name))


def told(kind: str, unit: str, words: str, unit_name: str = "") -> str:
    if unit == LENGTH:
        unit = "in %s" % (unit_name or "document units")
    elif unit:
        unit = "in %s" % unit
    kind = {"bool": YES, "enum": "one word", "length": "number", "angle": "number", "int": "whole number"}.get(kind, kind)
    head = ", ".join(x for x in (kind, unit) if x)
    return "%s. %s" % (head[:1].upper() + head[1:], words) if head else words


def described(spec, unit_name: str = "") -> dict:
    own = _own(spec)
    if spec.name in ELEMENTS:
        unit_name = "mm"
    return {name: told(*about(name, spec.name, own), unit_name) for name in names_of(spec)}


def needed(spec) -> list:
    from app.automation import forms

    curated = forms.CURATED.get(spec.name)
    if curated:
        return list(curated[1])
    kind = feature_type(spec)
    return [s.name for s in kind.refs if s.required] if kind is not None else []
