import json
import math
import os
import re
import shutil
import time

from app.cmd import snaps, ucs
from app.cmd.prompts import Prompt
from app.lisp import lib_ent, support
from app.lisp.lib_misc import _sorted, file_arg
from app.lisp.registry import bad_type, bad_value, fn, integer, lst, string
from app.lisp.types import Cons, FileObj, LispAbort, T, from_list, is_num, mkpoint, point_of, sym, to_list

BOARD: dict = {}


def _in_support(L, path):
    return support.resolve_read(string(path))


@fn("vl-filename-mktemp", 0, 3)
def f_mktemp(L, pattern=None, folder=None, ext=None):
    stem, dot = os.path.splitext(os.path.basename(str(pattern or "temp").replace("\\", "/")))
    dot = str(ext) if ext else dot
    base = support.primary()
    for k in range(1, 10000):
        name = "%s%04d%s" % (re.sub(r"[^\w-]", "", stem)[:40] or "temp", k, dot if dot.startswith(".") or not dot else "." + dot)
        if not os.path.exists(os.path.join(base, name)):
            return os.path.join(base, name).replace("\\", "/")
    return None


@fn("vl-file-delete", 1, 1)
def f_file_delete(L, path):
    real = _in_support(L, path)
    if real is None:
        return None
    try:
        os.unlink(real)
        return T
    except OSError:
        return None


@fn("vl-file-size", 1, 1)
def f_file_size(L, path):
    real = _in_support(L, path)
    return os.path.getsize(real) if real else None


@fn("vl-file-directory-p", 1, 1)
def f_directory_p(L, path):
    return T if _folder(string(path)) else None


def _folder(path: str):
    p = path.replace("\\", "/")
    for d in support.folders():
        full = os.path.realpath(p if os.path.isabs(p) else os.path.join(d, p))
        if os.path.isdir(full) and support._inside(full, d):
            return full
    return None


@fn("vl-directory-files", 0, 3)
def f_directory_files(L, folder=None, pattern=None, kind=None):
    import fnmatch

    base = _folder(str(folder)) if folder else support.primary()
    if base is None or not os.path.isdir(base):
        return None
    out = []
    for n in sorted(os.listdir(base)):
        is_dir = os.path.isdir(os.path.join(base, n))
        if (kind in (None, 0) or (kind == 1 and not is_dir) or (kind == -1 and is_dir)) and fnmatch.fnmatch(n.lower(), str(pattern or "*").lower().replace("*.*", "*")):
            out.append(n)
    return from_list(out)


@fn("vl-file-copy", 2, 3)
def f_file_copy(L, a, b, append=None):
    src, dst = _in_support(L, a), support.resolve_write(string(b))
    if src is None or dst is None or (os.path.exists(dst) and append is None):
        return None
    try:
        with open(src, "rb") as fr, open(dst, "ab" if append is not None else "wb") as to:
            shutil.copyfileobj(fr, to)
        return os.path.getsize(src)
    except OSError:
        return None


@fn("vl-file-rename", 2, 2)
def f_file_rename(L, a, b):
    src, dst = _in_support(L, a), support.resolve_write(string(b))
    if src is None or dst is None or os.path.exists(dst):
        return None
    try:
        os.rename(src, dst)
        return T
    except OSError:
        return None


@fn("vl-file-systime", 1, 1)
def f_file_systime(L, path):
    real = _in_support(L, path)
    if real is None:
        return None
    t = time.localtime(os.path.getmtime(real))
    return from_list([t.tm_year, t.tm_mon, (t.tm_wday + 1) % 7, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec, 0])


@fn("vl-mkdir", 1, 1)
def f_mkdir(L, path):
    dst = support.resolve_write(string(path))
    if dst is None or os.path.exists(dst):
        return None
    try:
        os.mkdir(dst)
        return T
    except OSError:
        return None


@fn("write-char", 1, 2)
def f_write_char(L, n, f=None):
    from app.lisp.lib_misc import emit

    emit(L, chr(integer(n)), f)
    return n


@fn("read-char", 0, 1)
def f_read_char(L, f=None):
    if f is None:
        return None
    file_arg(f)
    if type(f) is not FileObj or f.mode != "r":
        raise bad_type("streamp", f)
    if f.pos >= len(f.lines):
        return None
    line = f.lines[f.pos]
    at = getattr(L, "char_at", {}).get(f.num, 0)
    L.__dict__.setdefault("char_at", {})
    if at < len(line):
        L.char_at[f.num] = at + 1
        return ord(line[at])
    L.char_at[f.num] = 0
    f.pos += 1
    return 10


def _env_path() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "lisp-values.json")


def _env() -> dict:
    try:
        with open(_env_path(), "r", encoding="utf-8") as fh:
            got = json.load(fh)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def _env_put(name: str, value: str) -> None:
    from app.doc import container

    data = _env()
    if len(data) < 5000 or name in data:
        data[name] = value[:32768]
        container.atomic_write(_env_path(), json.dumps(data).encode("utf-8"), 0o600)


@fn("getenv", 1, 1)
def f_getenv(L, name):
    """Values that routines kept with setenv. The environment of the computer is not shown."""
    if string(name).upper() == "ACAD":
        return ";".join(support.folders())
    return _env().get("env:" + name.upper())


@fn("setenv", 2, 2)
def f_setenv(L, name, value):
    _env_put("env:" + string(name).upper(), string(value))
    return value


@fn("getcfg", 1, 1)
def f_getcfg(L, name):
    return _env().get("cfg:" + string(name).upper())


@fn("setcfg", 2, 2)
def f_setcfg(L, name, value):
    _env_put("cfg:" + string(name).upper(), string(value))
    return value


@fn("vl-registry-read", 1, 2)
def f_registry_read(L, key, name=None):
    return _env().get("reg:%s|%s" % (string(key).upper(), str(name or "").upper()))


@fn("vl-registry-write", 1, 3)
def f_registry_write(L, key, name=None, value=None):
    v = value if type(value) is str else "" if value is None else str(value)
    _env_put("reg:%s|%s" % (string(key).upper(), str(name or "").upper()), v)
    return v


@fn("vl-bb-set", 2, 2)
def f_bb_set(L, name, value):
    BOARD[name] = value
    return value


@fn("vl-bb-ref", 1, 1)
def f_bb_ref(L, name):
    return BOARD.get(name)


@fn("vl-doc-set", 2, 2)
def f_doc_set(L, name, value):
    L.syms[name] = value
    return value


@fn("vl-doc-ref", 1, 1)
def f_doc_ref(L, name):
    return L.syms.get(name)


@fn("vl-propagate", 1, 1)
def f_propagate(L, name):
    BOARD[name] = L.syms.get(name)
    return None


@fn("vl-list*", 1)
def f_list_star(L, *items):
    out = items[-1]
    for v in reversed(items[:-1]):
        out = Cons(v, out)
    return out


@fn("vl-sort-i", 2, 2)
def f_sort_i(L, a, less):
    left = list(enumerate(to_list(lst(a))))
    out = []
    for v in _sorted(L, [v for _i, v in left], less):
        k = next(k for k, (_i, w) in enumerate(left) if w is v)
        out.append(left.pop(k)[0])
    return from_list(out)


@fn("vl-member-if-not", 2, 2)
def f_member_if_not(L, pred, a):
    while type(a) is Cons:
        if L.callback(pred, [a.a]) is None:
            return a
        a = a.d
    return None


@fn("vl-string-elt", 2, 2)
def f_string_elt(L, s, i):
    if not 0 <= integer(i) < len(string(s)):
        raise bad_value(i)
    return ord(s[i])


@fn("vl-string-position", 2, 4)
def f_string_position(L, code, s, start=None, back=None):
    c, a = chr(integer(code)), 0 if start is None else integer(start)
    k = string(s).rfind(c, a) if back is not None else s.find(c, a)
    return k if k >= 0 else None


@fn("vl-string-mismatch", 2, 5)
def f_string_mismatch(L, a, b, i=None, j=None, nocase=None):
    x, y = string(a)[i or 0:], string(b)[j or 0:]
    if nocase is not None:
        x, y = x.lower(), y.lower()
    n = 0
    while n < min(len(x), len(y)) and x[n] == y[n]:
        n += 1
    return n


@fn("vl-exit-with-error", 1, 1)
def f_exit_with_error(L, msg):
    raise LispAbort(string(msg), "quit")


@fn("snvalid", 1, 2)
def f_snvalid(L, name, flag=None):
    from app.doc import rename as R

    s = string(name)
    return T if s and (R.valid_name(s) or (flag == 1 and R.valid_name(s.replace("|", "_")))) else None


@fn("entmakex", 1, 1)
def f_entmakex(L, elist):
    from app.lisp.registry import BUILTIN

    made = lib_ent.f_entmake(L, elist)
    return L.apply(BUILTIN[sym("entlast")], []) if made is not None else None


@fn("regapp", 1, 1)
def f_regapp(L, name):
    return string(name)


@fn("xdroom", 1, 1)
def f_xdroom(L, e):
    return 16383


@fn("layoutlist", 0, 0)
def f_layoutlist(L):
    from app.doc import layouts

    return from_list(list(layouts.names(lib_ent.doc_of(L).drawing)))


for _n in ("textscr", "graphscr", "textpage", "grclear"):
    fn(_n, 0, 0)(lambda L: None)
for _n, _lo in (("grdraw", 3), ("grvecs", 1), ("grtext", 0), ("menucmd", 1), ("setfunhelp", 1), ("initdia", 0), ("trace", 0), ("untrace", 0)):
    fn(_n, _lo)(lambda L, *a: None)


@fn("startapp", 1, 2)
def f_startapp(L, name, arg=None):
    L.out.write("\nRoutines cannot start other programs here.\n")
    return None


@fn("help", 0, 3)
def f_help(L, *a):
    return ""


@fn("getfiled", 4, 4)
def f_getfiled(L, title, default, ext, flags):
    p = Prompt("%s (file name in the support folders)" % (string(title) or "Select a file"), ("text",), [], None, str(default or ""), None, free_text=True)
    p.default = str(default) if default else None
    inp = L.ctx.ask(p)
    if inp is None or inp.kind != "text" or not str(inp.value).strip():
        return None
    name = str(inp.value).strip()
    if not os.path.splitext(name)[1] and ext:
        name += "." + str(ext).split(";")[0]
    new = type(flags) is int and flags & 1
    got = support.resolve_write(name) if new else support.resolve_read(name)
    if got is None:
        L.out.write('\nCannot use the file "%s". Routines read and write in the support folders.\n' % name)
    return got.replace("\\", "/") if got else None


@fn("acad_colordlg", 1, 2)
def f_colordlg(L, start, flag=None):
    inp = L.ctx.ask(Prompt("Enter a colour number (0 ByBlock, 256 ByLayer)", ("int",), [], integer(start), str(start), None, integer=True, minimum=0, maximum=256))
    if inp is None or inp.kind != "number":
        return None
    return int(inp.value)


@fn("osnap", 2, 2)
def f_osnap(L, pt, modes):
    p = point_of(pt)
    if p is None:
        raise bad_type("2D/3D point", pt)
    doc = lib_ent.doc_of(L)
    plane = ucs.current(doc)
    at = plane.to_world(p)
    d = doc.drawing
    ents = [e for e in d.entities(doc.current_space) if d.visible(e)]
    reach = float(doc.view.get("height", 100.0)) * 0.02
    best = None
    for w in string(modes).replace("_", "").lower().split(","):
        mode = next((snaps.mode_of(k) for k in snaps.MODES if len(w.strip()) >= 3 and k.startswith(w.strip())), None)
        if not mode or mode in snaps.DEFERRABLE:
            continue
        got = snaps.search(ents, mode, at, reach)
        if got and (best is None or math.dist(got[0][:2], at[:2]) < math.dist(best[:2], at[:2])):
            best = got[0]
    return mkpoint(plane.from_world(best)) if best else None


@fn("textbox", 1, 1)
def f_textbox(L, elist):
    from app.display import shapes
    from app.display.resolve import Context
    from app.doc.entities import Text

    d = lib_ent.doc_of(L).drawing
    got = {}
    for item in to_list(elist):
        if type(item) is Cons and type(item.a) is int:
            got.setdefault(item.a, item.d)
    style = d.table_get("textstyles", str(got.get(7) or d.header.get("TEXTSTYLE", "Standard"))) or {}
    height = float(got.get(40) or style.get("height") or d.header.get("TEXTSIZE", 2.5))
    t = Text(position=[0.0, 0.0, 0.0], height=height, text=str(got.get(1) or ""), width_factor=float(got.get(41) or style.get("width_factor", 1.0)), style=style.get("name", "Standard"))
    box = shapes.build(t, Context(d))[3] or t.bounds()
    return from_list([mkpoint([box[0], box[1], 0.0]), mkpoint([box[2], box[3], 0.0])])


UNITS = {"inch": 0.0254, "in": 0.0254, "inches": 0.0254, "foot": 0.3048, "feet": 0.3048, "ft": 0.3048, "yard": 0.9144, "mile": 1609.344, "mm": 0.001, "millimeter": 0.001, "millimeters": 0.001, "cm": 0.01,
         "centimeter": 0.01, "centimeters": 0.01, "m": 1.0, "meter": 1.0, "meters": 1.0, "km": 1000.0, "kilometer": 1000.0, "kilometers": 1000.0}
TURNS = {"degree": math.pi / 180, "degrees": math.pi / 180, "radian": 1.0, "radians": 1.0, "grad": math.pi / 200, "grads": math.pi / 200}


@fn("cvunit", 3, 3)
def f_cvunit(L, v, a, b):
    for table in (UNITS, TURNS):
        x, y = table.get(string(a).lower()), table.get(string(b).lower())
        if x and y:
            if is_num(v):
                return float(v) * x / y
            p = point_of(v)
            return mkpoint([c * x / y for c in p]) if p else None
    return None


@fn("boole", 2)
def f_boole(L, op, *vals):
    f = integer(op)
    out = integer(vals[0]) if vals else 0
    for v in vals[1:]:
        r = 0
        for k in range(32):
            x, y = out >> k & 1, integer(v) >> k & 1
            if f >> {(1, 1): 0, (1, 0): 1, (0, 1): 2, (0, 0): 3}[(x, y)] & 1:
                r |= 1 << k
        out = r - (1 << 32) if r >> 31 else r
    return out


@fn("vports", 0, 0)
def f_vports(L):
    return from_list([from_list([2, from_list([0.0, 0.0]), from_list([1.0, 1.0])])])


@fn("vl-get-resource", 1, 1)
def f_get_resource(L, name):
    return None


@fn("nentselp", 0, 2)
def f_nentselp(L, msg=None, pt=None):
    from app.lisp.lib_input import f_entsel

    return f_entsel(L, msg if type(msg) is str else None)


@fn("setview", 1, 2)
def f_setview(L, view, vp=None):
    return view
