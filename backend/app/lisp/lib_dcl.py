import json
import os

from app.cmd.prompts import Prompt
from app.lisp import dcl, reader, support
from app.lisp.registry import fn, integer, string
from app.lisp.types import LispError, T, is_num, sym

MAX_OPEN = 8


def _state(L):
    s = L.session
    if not hasattr(s, "dialogs"):
        s.dialogs = {"files": {}, "next": 1, "open": []}
    return s.dialogs


def _top(L):
    held = _state(L)["open"]
    return held[-1] if held else None


def _need(L):
    d = _top(L)
    if d is None:
        raise LispError("no dialog is open")
    return d


def _find(L, name: str):
    base = name if os.path.splitext(name.replace("\\", "/"))[1] else name + ".dcl"
    real = L.session.granted(base) or support.resolve_read(base)
    if real is None:
        stem = os.path.basename(base.replace("\\", "/"))
        for loaded in L.session.loaded:
            near = os.path.join(os.path.dirname(loaded), stem)
            if near.lower().endswith(".dcl") and os.path.isfile(near) and os.path.dirname(os.path.realpath(near)) == os.path.dirname(os.path.realpath(loaded)):
                return near
    return real


@fn("load_dialog", 1, 1)
def f_load_dialog(L, name):
    real = _find(L, string(name))
    text = support.read_text(real) if real else None
    if text is None:
        L.out.write('\nCannot find the dialog file "%s".\n' % name)
        return -1
    try:
        defs = dcl.parse(text, os.path.basename(real))
    except dcl.DclError as err:
        L.out.write("\n%s\n" % err.msg)
        return -1
    s = _state(L)
    n = s["next"]
    s["next"] = n + 1
    s["files"][n] = defs
    return n


@fn("unload_dialog", 1, 1)
def f_unload_dialog(L, n):
    _state(L)["files"].pop(integer(n), None)
    return None


@fn("new_dialog", 2, 4)
def f_new_dialog(L, name, n, action=None, where=None):
    s = _state(L)
    defs = s["files"].get(integer(n))
    if defs is None or len(s["open"]) >= MAX_OPEN:
        return None
    try:
        d = dcl.Dialog(defs, string(name))
    except dcl.DclError as err:
        L.out.write("\n%s\n" % err.msg)
        return None
    if type(action) is str and action:
        d.fallback = action
    s["open"].append(d)
    return T


def _run(L, d, key: str, value: str, reason: int) -> None:
    code = d.actions.get(key) or getattr(d, "fallback", "")
    if not code:
        if key == d.key_of("accept"):
            d.status = 1
        elif key == d.key_of("cancel"):
            d.status = 0
        return
    if callable(code):
        code()
        return
    given = {"$KEY": key, "$VALUE": value, "$REASON": reason, "$DATA": d.data.get(key)}
    held = {k: L.syms.get(sym(k)) for k in given}
    try:
        for k, v in given.items():
            L.syms[sym(k)] = v
        pos = 0
        while True:
            form, pos = reader.read_one(code, pos)
            if reader.is_eof(form):
                break
            L.ev(form)
    finally:
        for k, v in held.items():
            L.syms[sym(k)] = v


def _events(d, text: str) -> list:
    """What was done in the dialog: an object from the window, or typed words such as name=value, a key, or Enter for OK."""
    t = text.strip()
    if t.startswith("{"):
        try:
            got = json.loads(t)
        except ValueError:
            return []
        if not isinstance(got, dict) or got.get("round", d.round) != d.round:
            return []
        for k, v in (got.get("values") or {}).items():
            tile = d.tile(k)
            if tile is not None and tile["enabled"]:
                d.put(k, str(v))
        key = str(got.get("tile") or "")
        tile = d.tile(key)
        if tile is None or not tile["enabled"]:
            return []
        if "value" in got:
            d.put(key, str(got["value"]))
        return [(key, int(got.get("reason", 1)))]
    if t == "":
        return [(d.key_of("accept"), 1)]
    key, sep, value = t.partition("=")
    tile = d.tile(key.strip())
    if tile is None and not sep:
        tile = next((x for x in d.tiles.values() if x["type"] in dcl.ACTIVE and str(x["attrs"].get("label", "")).replace("&", "").strip().lower() == t.lower()), None)
        tile = tile or (d.tile(d.key_of("accept")) if t.lower() == "ok" else None)
    if tile is None or not tile["enabled"]:
        return []
    if sep:
        d.put(tile["key"], value.strip())
    elif tile["type"] == "toggle":
        d.put(tile["key"], "0" if tile["value"] == "1" else "1")
    elif tile["type"] == "radio_button":
        d.put(tile["key"], "1")
    return [(tile["key"], 1)]


@fn("start_dialog", 0, 0)
def f_start_dialog(L):
    d = _need(L)
    s = _state(L)
    try:
        while d.status is None:
            d.round += 1
            title = str(d.root["attrs"].get("label", "") or d.name)
            p = Prompt("%s (type name=value, a button, or Enter for OK)" % title, ("text",), [], None, "", None, free_text=True, hint="raw")
            p.dialog = d.picture()
            inp = L.ctx.ask(p)
            if inp is None:
                d.status = 0
                break
            text = "" if inp.kind == "enter" else str(inp.value if inp.kind == "text" else inp.text)
            did = _events(d, text)
            if not did and text.strip():
                L.out.write("\nThe dialog has no such part to use: %s\n" % text.strip()[:80])
            for key, reason in did:
                tile = d.tile(key)
                if tile is not None:
                    _run(L, d, key, tile["value"], reason)
    finally:
        if d in s["open"]:
            del s["open"][s["open"].index(d):]
    return d.status


@fn("done_dialog", 0, 1)
def f_done_dialog(L, status=None):
    d = _need(L)
    d.status = integer(status) if status is not None else (1 if L.syms.get(sym("$KEY")) == d.key_of("accept") else 0)
    from app.lisp.types import from_list

    return from_list([0, 0])


@fn("term_dialog", 0, 0)
def f_term_dialog(L):
    for d in _state(L)["open"]:
        d.status = 0
    return None


@fn("action_tile", 2, 2)
def f_action_tile(L, key, code):
    d = _need(L)
    if d.tile(string(key)) is None:
        return None
    d.actions[key] = string(code)
    return T


@fn("client_data_tile", 2, 2)
def f_client_data(L, key, data):
    d = _need(L)
    d.data[string(key)] = data
    return T if d.tile(key) else None


@fn("set_tile", 2, 2)
def f_set_tile(L, key, value):
    if value is None:
        return None
    return "" if _need(L).put(string(key), string(value)) else None


@fn("get_tile", 1, 1)
def f_get_tile(L, key):
    t = _need(L).tile(string(key))
    return t["value"] if t else None


@fn("get_attr", 2, 2)
def f_get_attr(L, key, name):
    t = _need(L).tile(string(key))
    if t is None:
        return None
    v = t["attrs"].get(string(name).lower(), "")
    return "true" if v is True else "false" if v is False else str(v)


@fn("mode_tile", 2, 2)
def f_mode_tile(L, key, mode):
    _need(L).mode(string(key), integer(mode))
    return None


@fn("start_list", 1, 3)
def f_start_list(L, key, how=None, index=None):
    d = _need(L)
    t = d.tile(string(key))
    if t is None:
        return None
    how = 3 if how is None else integer(how)
    if how == 3:
        t["list"] = []
    d.list_at = [t, integer(index) if how == 1 and index is not None else None]
    return key


@fn("add_list", 1, 1)
def f_add_list(L, text):
    d = _need(L)
    if d.list_at is None:
        return None
    t, at = d.list_at
    if at is not None:
        if 0 <= at < len(t["list"]):
            t["list"][at] = string(text)
        return text
    if len(t["list"]) < 100000:
        t["list"].append(string(text))
    return text


@fn("end_list", 0, 0)
def f_end_list(L):
    _need(L).list_at = None
    return None


def _picture(L, key=None):
    d = _need(L)
    if key is not None:
        d.image_at = d.tile(string(key))
    return d.image_at


@fn("dimx_tile", 1, 1)
def f_dimx(L, key):
    t = _need(L).tile(string(key))
    return dcl.size_of(t)[0] if t else 0


@fn("dimy_tile", 1, 1)
def f_dimy(L, key):
    t = _need(L).tile(string(key))
    return dcl.size_of(t)[1] if t else 0


@fn("start_image", 1, 1)
def f_start_image(L, key):
    return key if _picture(L, key) else None


@fn("end_image", 0, 0)
def f_end_image(L):
    _need(L).image_at = None
    return None


def _paint(L, name, nums) -> None:
    t = _picture(L)
    if t is None:
        return None
    if not all(is_num(v) for v in nums):
        raise LispError("bad argument type: numberp")
    if name == "fill" and nums[:2] == [0, 0] and (nums[2], nums[3]) == dcl.size_of(t):
        t["draw"] = []
    if len(t["draw"]) < 20000:
        t["draw"].append([name] + [int(v) for v in nums])
    return None


@fn("fill_image", 5, 5)
def f_fill_image(L, x, y, w, h, color):
    _paint(L, "fill", [x, y, w, h, color])
    return color


@fn("vector_image", 5, 5)
def f_vector_image(L, x1, y1, x2, y2, color):
    _paint(L, "line", [x1, y1, x2, y2, color])
    return color


@fn("slide_image", 5, 5)
def f_slide_image(L, x, y, w, h, name):
    L.out.write("\nSlide pictures are not shown.\n")
    return name
