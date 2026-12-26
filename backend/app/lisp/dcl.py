"""Reads dialog descriptions (DCL) and holds the state of an open dialog."""

import re

from app.lisp.types import LispError

MAX_TEXT = 2_000_000
MAX_DEPTH = 40
MAX_TILES = 2000
TOKEN = re.compile(r'\s+|//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\])*"|[A-Za-z_][\w$#-]*|[+-]?(?:\d+\.?\d*|\.\d+)|[:;{}=,]|[@#]\s*include\s+"[^"]*"|.', re.S)
BASE = ("dialog", "row", "column", "boxed_row", "boxed_column", "radio_row", "radio_column", "boxed_radio_row", "boxed_radio_column", "concatenation", "paragraph", "button", "edit_box", "text", "text_part",
        "toggle", "radio_button", "list_box", "popup_list", "slider", "image", "image_button", "spacer", "spacer_0", "spacer_1", "tile", "cluster", "default_dcl_settings", "errtile")
CLUSTERS = {"dialog", "row", "column", "boxed_row", "boxed_column", "radio_row", "radio_column", "boxed_radio_row", "boxed_radio_column", "concatenation", "paragraph", "cluster"}
RADIOS = {"radio_row", "radio_column", "boxed_radio_row", "boxed_radio_column"}
ACTIVE = {"button", "edit_box", "toggle", "radio_button", "list_box", "popup_list", "slider", "image_button"}
STANDARD = r'''
ok_button : button { label = "OK"; key = "accept"; is_default = true; width = 10; fixed_width = true; }
cancel_button : button { label = "Cancel"; key = "cancel"; is_cancel = true; width = 10; fixed_width = true; }
help_button : button { label = "Help"; key = "help"; is_help = true; width = 10; fixed_width = true; }
info_button : button { label = "Info..."; key = "info"; width = 10; fixed_width = true; }
retirement_button : button { fixed_width = true; width = 10; alignment = centered; }
ok_only : row { alignment = centered; fixed_width = true; ok_button; }
ok_cancel : row { alignment = centered; fixed_width = true; ok_button; cancel_button; }
ok_cancel_help : row { alignment = centered; fixed_width = true; ok_button; cancel_button; help_button; }
ok_cancel_help_info : row { alignment = centered; fixed_width = true; ok_button; cancel_button; help_button; info_button; }
ok_cancel_err : column { ok_cancel; errtile; }
ok_cancel_help_errtile : column { ok_cancel_help; errtile; }
errtile : text { key = "error"; width = 35; is_error_tile = true; value = ""; }
'''


class DclError(LispError):
    pass


def _unescape(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": ""}.get(m.group(1), m.group(1)), s[1:-1], flags=re.S)


def _tokens(text: str) -> list:
    if len(text) > MAX_TEXT:
        raise DclError("The dialog file is too large.")
    out = []
    line = 1
    for m in TOKEN.finditer(text):
        t = m.group(0)
        if not (t.isspace() or t.startswith(("//", "/*", "@", "#"))):
            out.append((t, line))
        line += t.count("\n")
    return out


class Reader:
    def __init__(self, text: str, name: str = ""):
        self.toks = _tokens(text)
        self.i = 0
        self.name = name

    def peek(self) -> str:
        return self.toks[self.i][0] if self.i < len(self.toks) else ""

    def fail(self, what: str):
        line = self.toks[min(self.i, len(self.toks) - 1)][1] if self.toks else 1
        raise DclError("%s line %d: %s" % (self.name or "Dialog", line, what))

    def take(self, want: str = "") -> str:
        t = self.peek()
        if not t:
            self.fail("the file ends too early")
        if want and t != want:
            self.fail('expected "%s" but found "%s"' % (want, t))
        self.i += 1
        return t

    def word(self) -> str:
        t = self.take()
        if not re.match(r"[A-Za-z_]", t):
            self.i -= 1
            self.fail('a name is expected before "%s"' % t)
        return t

    def value(self):
        t = self.take()
        if t.startswith('"'):
            s = _unescape(t)
            while self.peek().startswith('"'):
                s += _unescape(self.take())
            return s
        if t in ";{}":
            self.i -= 1
            self.fail("a value is missing")
        if t.lower() in ("true", "false"):
            return t.lower() == "true"
        try:
            return float(t) if "." in t else int(t)
        except ValueError:
            return t

    def body(self, node: dict, depth: int) -> dict:
        if depth > MAX_DEPTH:
            self.fail("the tiles are nested too deeply")
        self.take("{")
        while self.peek() != "}":
            if self.peek() == ";":
                self.take()
                continue
            if self.peek() == ":":
                self.take()
                kid = {"proto": self.word().lower(), "attrs": {}, "kids": []}
                node["kids"].append(self.body(kid, depth + 1) if self.peek() == "{" else kid)
                continue
            w = self.word()
            if self.peek() == "=":
                self.take()
                node["attrs"][w.lower()] = self.value()
                self.take(";")
            else:
                node["kids"].append({"proto": w.lower(), "attrs": {}, "kids": []})
                if self.peek() == ";":
                    self.take()
        self.take("}")
        if self.peek() == ";":
            self.take()
        return node

    def file(self) -> dict:
        out = {}
        while self.i < len(self.toks):
            name = self.word()
            self.take(":")
            proto = self.word().lower()
            out[name.lower()] = self.body({"proto": proto, "attrs": {}, "kids": [], "name": name}, 0)
        return out


LIBRARY = Reader(STANDARD).file()


def parse(text: str, name: str = "") -> dict:
    return Reader(text, name).file()


class Dialog:
    def __init__(self, defs: dict, name: str):
        self.defs = defs
        top = defs.get(name.lower())
        if top is None:
            raise DclError('There is no dialog "%s".' % name)
        self.name = name
        self.count = 0
        self.tiles: dict = {}
        self.parent: dict = {}
        self.actions: dict = {}
        self.data: dict = {}
        self.root = self._build(top, 0, None)
        if self.root["type"] != "dialog":
            raise DclError('"%s" is not a dialog.' % name)
        self.status = None
        self.focus = str(self.root["attrs"].get("initial_focus", ""))
        self.list_at = None
        self.image_at = None
        self.round = 0
        for t in self.tiles.values():
            if t["type"] == "radio_button" and t["value"] == "1":
                self._choose(t)

    def _expand(self, node: dict, depth: int) -> dict:
        """The node with everything its prototype gives it, down to one of the basic kinds."""
        if depth > MAX_DEPTH:
            raise DclError("A tile is defined by itself.")
        proto = node["proto"]
        src = self.defs.get(proto) or LIBRARY.get(proto)
        if src is None or src is node:
            if proto not in BASE:
                raise DclError('Unknown tile "%s".' % proto)
            return {"type": proto, "attrs": dict(node["attrs"]), "kids": list(node["kids"])}
        base = self._expand(src, depth + 1)
        base["attrs"].update(node["attrs"])
        base["kids"] += node["kids"]
        return base

    def _build(self, node: dict, depth: int, parent) -> dict:
        n = self._expand(node, 0)
        self.count += 1
        if self.count > MAX_TILES or depth > MAX_DEPTH:
            raise DclError("The dialog has too many tiles.")
        attrs = n["attrs"]
        kind = "text" if n["type"] in ("text_part", "errtile") else "spacer" if n["type"].startswith("spacer") else n["type"]
        key = str(attrs.get("key", "") or "")
        tile = {"id": self.count, "type": kind, "key": key or "#%d" % self.count, "named": bool(key), "attrs": attrs, "value": self._start_value(kind, attrs), "enabled": attrs.get("is_enabled", True) is not False,
                "list": [x for x in str(attrs.get("list", "")).split("\n") if x or kind != "popup_list"] if attrs.get("list") else [], "draw": [], "parent": parent, "kids": []}
        self.tiles.setdefault(tile["key"], tile)
        if attrs.get("action"):
            self.actions[tile["key"]] = str(attrs["action"])
        tile["kids"] = [self._build(k, depth + 1, tile) for k in n["kids"]]
        return tile

    @staticmethod
    def _start_value(kind: str, attrs: dict) -> str:
        v = attrs.get("value")
        if v is None:
            return {"toggle": "0", "radio_button": "0", "slider": str(attrs.get("min_value", 0)), "popup_list": "0", "text": str(attrs.get("label", ""))}.get(kind, "")
        return "1" if v is True else "0" if v is False else str(v)

    def tile(self, key: str):
        return self.tiles.get(str(key))

    def _group(self, tile: dict):
        p = tile["parent"]
        while p is not None and p["type"] not in RADIOS:
            if p["type"] == "dialog":
                return None
            p = p["parent"]
        return p

    def _choose(self, tile: dict) -> None:
        group = self._group(tile)
        if group is None:
            group = tile["parent"]
        for t in self.tiles.values():
            if t["type"] == "radio_button" and (self._group(t) or t["parent"]) is group:
                t["value"] = "1" if t is tile else "0"
        if group is not None:
            group["value"] = tile["key"]

    def put(self, key: str, value: str) -> bool:
        t = self.tile(key)
        if t is None:
            return False
        v = str(value)
        if t["type"] in RADIOS:
            hit = self.tile(v)
            if hit is not None and hit["type"] == "radio_button":
                self._choose(hit)
                return True
            return False
        if t["type"] == "radio_button":
            if v == "1":
                self._choose(t)
            else:
                t["value"] = "0"
            return True
        t["value"] = v
        return True

    def mode(self, key: str, n: int) -> bool:
        t = self.tile(key)
        if t is None:
            return False
        if n in (0, 1):
            stack = [t]
            while stack:
                x = stack.pop()
                x["enabled"] = n == 0
                stack += x["kids"]
        elif n in (2, 3):
            self.focus = t["key"]
        return True

    def key_of(self, kind: str) -> str:
        attr = {"accept": "is_default", "cancel": "is_cancel"}[kind]
        named = self.tile(kind)
        hit = next((t for t in self.tiles.values() if t["attrs"].get(attr) is True), named)
        return hit["key"] if hit else ""

    def picture(self) -> dict:
        def show(t):
            a = t["attrs"]
            keep = {k: a[k] for k in ("width", "height", "edit_width", "edit_limit", "fixed_width", "fixed_height", "alignment", "children_alignment", "layout", "min_value", "max_value", "small_increment", "big_increment",
                                      "multiple_select", "password_char", "color", "aspect_ratio", "is_default", "is_cancel", "is_bold", "allow_accept", "tabs") if k in a}
            return {"id": t["id"], "type": t["type"], "key": t["key"], "label": str(a.get("label", "")), "value": t["value"], "enabled": t["enabled"], "list": t["list"], "draw": t["draw"], "attrs": keep, "tiles": [show(k) for k in t["kids"]]}

        return {"name": self.name, "round": self.round, "focus": self.focus, "root": show(self.root)}


def size_of(tile: dict) -> tuple:
    """Width and height of a picture tile in the points a routine draws with."""
    a = tile["attrs"]
    w = float(a.get("width", 20) or 20)
    h = float(a.get("height", 0) or 0)
    if not h and a.get("aspect_ratio"):
        h = w * 0.5 / float(a["aspect_ratio"])
    return int(round(w * 7.5)), int(round((h or 5) * 15.0))

