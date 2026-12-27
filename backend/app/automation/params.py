"""What each command takes: the names of its parameters, found by reading its code, with the kind, the unit and a few words for each."""

import dis
import re
import types
from typing import NamedTuple

from app.automation import paramtexts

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
    "name": ("text", "", "What it is called."),
    "new_name": ("text", "", "What it is called from now on."),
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
    "direction": ("[x, y, z]", "", "Which way it goes, as a vector."),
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
    "text": ("text", "", "The words to write or to look for."),
    "contents": ("text", "", "The words, or the lines of a definition."),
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
    "value": ("value", "", "What it is set to or compared with."),
    "values": ("list or object", "", "What is set, by name or in order."),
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
EXTRA = {"plot": ("layout", "path", "paper", "scale", "area", "window", "landscape", "dpi", "style_table")}
EXTRA["mleader"] = ("content_type",)
EXTRA["revedit"] = ("description", "date", "approved")
PLOT_WORDS = {"style": "style_table", "ctb": "style_table", "file": "path", "orientation": "landscape", "size": "paper", "resolution": "dpi", "plot_style": "style_table", "format": "output"}
EXACT = {"bstatus": ("ids", "status")}
ELEMENTS = {
    "bview": ("type", "scale", "detail", "renovation", "phase", "phase_filter", "cut", "dims", "grids", "p0", "p1", "depth", "label", "side", "element", "piece", "azimuth", "altitude", "of", "schedule",
              "hide", "without", "tags", "marks", "mark", "template", "crop", "fill", "look", "parent", "page"),
    "bwall": ("start", "end", "height", "thickness", "layers", "external", "bulge", "type", "material"),
    "bslab": ("outline", "thickness", "layers", "type", "material", "offset"),
    "broof": ("outline", "roof", "slope", "edge", "thickness", "layers", "type", "material"),
    "bcolumn": ("at", "grid", "profile", "height", "rotation", "material"),
    "bbeam": ("start", "end", "profile", "z", "z2", "material"),
    "bstair": ("start", "direction", "shape", "width", "rise", "risers", "going", "turn"),
    "brailing": ("path", "height", "host", "side", "spacing", "infill", "material"),
    "bcurtain": ("start", "end", "height", "cols", "rows", "mullion"),
    "bdoor": ("host", "at", "width", "height", "swing", "type"),
    "bwindow": ("host", "at", "width", "height", "sill", "type"),
    "bramp": ("start", "direction", "width", "rise", "slope", "shape", "turn", "flight", "landing", "thickness", "material"),
    "bseparator": ("start", "end"),
    "bobject": ("definition", "at", "rotation", "params", "ifc_class"),
    "bspace": ("outline", "number", "height", "finishes", "department", "occupancy", "follow", "room_type", "holes"),
    "bconnect": ("type", "members", "end", "bolts", "plate", "weld", "forces", "edge", "gap", "slot", "grout", "rise", "angle", "stiffeners", "field"),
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


class Op(NamedTuple):
    opname: str
    argval: object


SILENT = {"NOP", "CACHE", "RESUME", "PRECALL", "PUSH_NULL", "EXTENDED_ARG", "NOT_TAKEN"}
PAIR = re.compile(r"(LOAD|STORE)_FAST(?:_BORROW)?_(LOAD|STORE)_FAST(?:_BORROW)?$")


def _plain(code) -> list:
    """The instructions of a function without those that only make it faster, which differ from one Python to the next."""
    out = []
    for op in dis.get_instructions(code):
        two = PAIR.match(op.opname)
        if two and isinstance(op.argval, tuple):
            out += [Op("%s_FAST" % kind, held) for kind, held in zip(two.groups(), op.argval)]
        elif op.opname not in SILENT:
            out.append(Op({"LOAD_FAST_BORROW": "LOAD_FAST", "LOAD_SMALL_INT": "LOAD_CONST"}.get(op.opname, op.opname), op.argval))
    return out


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


class Found(set):
    """Names read by a command. sure holds those it asks for by name, hints what each is turned into, such as a number or a point."""

    def __init__(self):
        super().__init__()
        self.sure: set = set()
        self.hints: dict = {}

    def named(self, name: str, family: str) -> None:
        self.add(name)
        self.sure.add(name)
        if family:
            self.hints.setdefault(name, []).append(family)


CASTS = {
    "bool": "yes", "flag": "yes", "_flag": "yes", "_boolean": "yes", "float": "number", "num": "number", "number": "number", "positive": "number", "_num": "number", "int": "number",
    "str": "text", "clean_label": "text", "as_pt": "point", "_pt": "point", "pt": "point", "point": "point", "_point": "point", "three": "point", "vec": "point", "mm3": "point",
    "handles_of": "handles", "clean_handles": "handles", "list": "list", "tuple": "list", "dict": "object",
}


def _family(ins, i: int) -> str:
    """What the value read at instruction i is turned into, or else what stands for it when it is left out."""
    before = ins[i - 1] if i else None
    if before is not None and before.opname in ("LOAD_GLOBAL", "LOAD_ATTR", "LOAD_METHOD") and before.argval in CASTS:
        return CASTS[before.argval]
    default = ins[i + 3] if i + 3 < len(ins) and ins[i + 1].opname in ("LOAD_ATTR", "LOAD_METHOD") else None
    if default is not None and default.opname == "LOAD_CONST" and default.argval not in (None, "", 0):
        value = default.argval
        return "yes" if isinstance(value, bool) else "number" if isinstance(value, (int, float)) else "text" if isinstance(value, str) else ""
    return ""


def _read(code, held: set, env: dict, cells: dict, found: set, depth: int, seen: set) -> None:
    ins = _plain(code)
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
                        found.named(a.argval, _family(ins, i))
            elif a.opname in ("LOAD_ATTR", "LOAD_METHOD") and a.argval in ("get", "pop", "setdefault") and len(following) > 1:
                b = following[1]
                if b.opname == "LOAD_CONST" and isinstance(b.argval, str) and WORD.match(b.argval):
                    found.named(b.argval, _family(ins, i))
                else:
                    by_name = True
            elif a.opname.startswith("LOAD_FAST") and len(following) > 1 and following[1].opname.startswith("BINARY_SUBSCR") or a.opname == "CONTAINS_OP" and i and ins[i - 1].opname.startswith("LOAD_FAST"):
                by_name = True
        if op.opname == "LOAD_CONST" and isinstance(op.argval, str) and WORD.match(op.argval) and len(following) > 1 and _loads(following[0], held) and following[1].opname == "CONTAINS_OP":
            found.named(op.argval, "")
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
    if not names & {"sketch_feature", "add_from", "sheet_feature"}:
        return None
    for const in fn.__code__.co_consts:
        if isinstance(const, str) and const in registry.TYPES:
            return registry.TYPES[const]
    return None


_cache: dict = {}


def _extra(command: str) -> tuple:
    if command.startswith("layer."):
        from app.cmd.commands import layer_tools

        return layer_tools.TAKES.get(command[6:], ())
    return EXTRA.get(command, ())


def names_of(spec) -> list:
    if spec.execute is None:
        return []
    hit = _cache.get(spec.name)
    if hit is None or hit[0] is not spec.execute:
        from app.automation import forms

        curated = forms.CURATED.get(spec.name)
        read = Found()
        fn = _function(spec.execute)
        if fn is not None:
            _enter(fn, {"args"}, read, 0, set())
        found = set(read)
        kind = feature_type(spec)
        found |= {n for n in forms._args_of(spec.execute) if n != spec.name and n not in _shapes()}
        if kind is not None:
            found -= {kind.type, "kind", "cut", "path", "sections", "type", "angle", "depth", "sketch"}
            found |= {p.name for p in kind.params} | {s.name for s in kind.refs}
        wide = set(found)
        element = ELEMENTS.get(spec.name)
        if element:
            found = set(element) | {"storey", "name"}
        found = set(EXACT.get(spec.name, found))
        extra = set(_extra(spec.name))
        found = set() if extra and spec.name.startswith("layer.") else found
        found |=extra | set(curated[0] if curated else ())
        if fn is not None and fn.__module__.endswith(".direct"):
            found |= {n + "s" for n in ("face", "edge") if n in found and n not in read.sure and "picked" in fn.__code__.co_names}
        found -= {"document", "inputs"}
        hit = _cache[spec.name] = (spec.execute, sorted(found), wide | found | {n[:-1] for n in found if n.endswith("1")} | {"document", "inputs"}, read.hints, read.sure | extra)
    return hit[1]


def sure_of(spec) -> set:
    """The names a command asks for one by one, without those that may only be words of a table."""
    names = names_of(spec)
    return _cache[spec.name][4].intersection(names) if names else set()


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


RATIOS = frozenset({"k_factor", "backup_k", "relief_width_ratio", "tip_ratio"})
REFS = {"sketch": "The sketch's id or name.", "path": "The sketch or edges it runs along.", "guide": "The sketch that steers it.", "sections": "The sketches in order."}


def _own(spec) -> dict:
    kind = feature_type(spec)
    if kind is None:
        return {}
    out = {}
    for p in kind.params:
        unit = "times" if p.name in RATIOS or p.unit == "x" else p.unit or {"length": LENGTH, "angle": ANGLE}.get(p.kind, "")
        text = p.label or p.name
        if p.choices:
            text += "; one of %s" % ", ".join(str(c) for c in p.choices)
        if p.default not in (None, "", [], {}):
            text += "; %s when left out" % p.default
        out[p.name] = (p.kind, unit, text + ".")
    for s in kind.refs:
        given = REFS.get(s.name) or ("The %s of the body, as {pid} from formcad_topology." % s.name if s.name.startswith(("face", "edge")) else "")
        out[s.name] = ("list of references" if s.multi else "reference", "", ("%s%s. %s" % (s.label or s.name, "" if s.required else ", if any", given)).strip())
    return out


SORTS = (("point", ("point", "[dx", "[x, y", "three points", "two points")), ("handles", ("list of handles",)), ("list", ("list", "[", "two or three points")), ("yes", (YES, "bool")), ("object", ("object",)), ("number", ("number", "whole number", "handle", "int", "length", "angle", "0 to")))
CLOSE = {frozenset(x) for x in (("handles", "list"), ("point", "list"), ("handles", "number"))}


def sort_of(kind: str) -> str:
    """The family of a kind, as the scanner names it: number, text, yes, point, handles, list or object."""
    return next((family for family, starts in SORTS if kind.startswith(starts)), "text")


def fits(kind: str, seen) -> bool:
    """Whether a kind goes with what the code turns the value into."""
    mine = sort_of(kind)
    either = kind in ("value", "colour", "axis", "list or object", "number or text", "name or object", "number or expression")
    return not seen or either or any(mine == s or frozenset((mine, s)) in CLOSE for s in seen)


def about(name: str, command: str = "", own: dict | None = None) -> tuple:
    """(kind, unit, words) for one parameter; all empty when nothing is known about it."""
    if name in OVERRIDES.get(command, {}):
        return OVERRIDES[command][name]
    found = paramtexts.of(command).get(name)
    if own and name in own and not (found and found[2]):
        return own[name]
    if found:
        return found
    hit = _cache.get(command)
    found = GLOSSARY.get(name) or paramtexts.GENERAL.get(name)
    return found if found and fits(found[0], hit[3].get(name) if hit else ()) else ("", "", "")


def told(kind: str, unit: str, words: str, unit_name: str = "") -> str:
    if unit == LENGTH:
        unit = "in %s" % (unit_name or "document units")
    elif unit:
        unit = "in %s" % unit
    kind = {"bool": YES, "enum": "one word", "length": "number", "angle": "number", "int": "whole number", "json": "list or object", "vector": "[x, y, z]"}.get(kind, kind)
    head = ", ".join(x for x in (kind, unit) if x)
    return ("%s. %s" % (head[:1].upper() + head[1:], words)).strip() if head else words


def described(spec, unit_name: str = "") -> dict:
    own = _own(spec)
    if spec.name in ELEMENTS:
        unit_name = "mm"
    rows = {name: about(name, spec.name, own) for name in names_of(spec)}
    return {name: told(*row, unit_name) for name, row in rows.items() if row[2]}


def shown(spec) -> list:
    """The names to tell a reader: those with a text and those the command surely asks for, not every word found in its tables."""
    own, sure, mine = _own(spec), sure_of(spec), paramtexts.of(spec.name)
    return [name for name in names_of(spec) if about(name, spec.name, own)[2] or name in sure and name not in mine]


def unsaid(spec) -> list:
    """The names a command takes that have no text yet."""
    own = _own(spec)
    return [name for name in names_of(spec) if not about(name, spec.name, own)[2]]


def needed(spec) -> list:
    from app.automation import forms

    curated = forms.CURATED.get(spec.name)
    if curated:
        return list(curated[1])
    kind = feature_type(spec)
    return [s.name for s in kind.refs if s.required] if kind is not None else []
