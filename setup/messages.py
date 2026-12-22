import ast
import glob
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "backend", "app")
I18N = os.path.join(ROOT, "frontend", "src", "ui", "i18n")
LISTS = os.path.join(I18N, "messages")
KEYS_FILES = [os.path.join(I18N, name) for name in ("keys.ts", "keys-more.ts")]
ENGINE = ("options", "prompts", "common", "rest")
GROUPS = ("ui",) + ENGINE
OUT_NAMES = {"ui.txt": ("ui",), "prompts.txt": ("prompts", "options"), "errors_common.txt": ("common",), "errors_rest.txt": ("rest",)}
FIXED = {"or": "between a prompt and its options"}
HEAD = "const T: Record<string, string> = {"
TAIL = ["};", "export default T;"]
ROW = re.compile(r'^  ([a-z][0-9a-z]+): ("(?:[^"\\]|\\.)*"),$')
MARK = re.compile(r"\{(\d+|[A-Za-z_][A-Za-z0-9_]*)\}")
BRACKET = re.compile(r"\[[^\]]*\]")
MOST_VARIANTS = 16
GAP = "\x00"

ERROR_NAME = re.compile(r"(Error|Exception|Refused|Unsupported|Warning|Lost|Cancelled|Undone|Skip|Usage|Stop|Trouble)$")
PROMPT_NAMES = {"point", "distance", "entity", "number", "angle", "keyword", "yesno", "text", "word", "select"}
MESSAGE_PARAMS = {"msg", "message", "why", "reason", "warning", "note", "problem", "error", "detail", "complaint", "sentence"}
LABEL_PARAMS = {"label", "title", "desc", "description", "hint", "help", "tip", "caption", "heading", "blurb"}
MESSAGE_KEYS = MESSAGE_PARAMS | {"text", "warnings", "notes", "errors", "advice", "refused", "problems", "summary", "status"}
LABEL_KEYS = LABEL_PARAMS
SAYING = {"say", "log", "warn", "note", "fail", "_fail", "bad", "refuse", "complain", "_note", "_warn", "step", "progress"}
GATHERING = {"append", "add", "insert", "extend", "setdefault", "get"}
SILENT = {"compile", "match", "search", "sub", "fullmatch", "finditer", "findall", "execute", "executemany", "executescript", "startswith", "endswith", "strptime", "strftime", "open", "encode", "replace", "split", "partition", "write", "writelines", "info", "debug", "exception", "getLogger", "warning", "print", "add_argument", "ArgumentParser", "_ann", "tool", "resource", "getenv", "find", "index", "count", "exec_module", "import_module", "getattr", "hasattr", "isinstance", "strip", "rstrip", "lstrip", "FastAPI", "APIRouter", "set_defaults", "add_parser", "create_string_buffer", "Header", "Query"}
QUIET_FILES = re.compile(r"^(automation/(mcp|cli|agent|guide|teach|views/)|sysvars/defs|interchange/xt/schema|demos/|main\.py|data/|lisp/(docs|help)|.*/selfcheck|flow/su2|building/ifc(text|write)|site/crsdata)")
EXPORTS = re.compile(r"^(interchange/(pdfout|dxfout|stepout|ifcout|dwgout)|ecadout/(gerber|drill|odb|ipc)|output/(ps|hpgl|pdf)writer|review/bcf_xml|routers/web)")

COMMON = re.compile(
    r"^(cmd/(runner|prompts|props_flow|layer_flow|hatch_support|grips|script|draw_support|dim_support|units)\.py"
    r"|cmd/commands/(arrays|blockout|blocks|boundary|dim_edit|dim_linear|dim_quick|dim_round|draw|draw_curves|draw_marks|draw_points|draw_shapes|drawviews|edit|filecmds|fileio|find|hatch|hatchedit"
    r"|inquiry|layer_tools|layouts|modify|modify_\w+|part|plot|props|props_style|rename|settings|solids|assembly|text_\w+|viewports|views|xref)\.py"
    r"|doc/(attribs|blockdefs|cornerops|layerops|layouts|props|recover|rename|service|viewops|viewports|xref|savecheck|store)\.py"
    r"|interchange/(files|whatis|dxf_read|dwg|dwgdoc|foreign)\.py|interchange/(solidworks|sketchup|revit|jt)/bring\.py"
    r"|output/(plot|request)\.py|param/ops\.py|part/(advice|features_(core|form|modify)|regions|sections|profile|service|refs)\.py"
    r"|solid/|services/(kernel|providers|jobs)\.py|assembly/model\.py|mates/pick\.py|main\.py)"
)


def called(node):
    f = node.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def join(parts):
    return re.sub("%s+" % GAP, GAP, "".join(parts))


def product(columns):
    out = [""]
    for column in columns:
        out = [a + b for a in out for b in column]
        if len(out) > MOST_VARIANTS:
            return None
    return [join(o) for o in out]


SPEC = re.compile(r"%(?:\((\w+)\))?[-+ #0]*(?:\*|\d+)?(?:\.(?:\*|\d+))?[hlL]?([diouxXeEfFgGcrsa%])")
BRACE = re.compile(r"\{\{|\}\}|\{([^{}:!]*)(?:![rsa])?(?::(?:[^{}]|\{[^{}]*\})*)?\}")


class Module:
    def __init__(self, path):
        self.path = path
        self.rel = os.path.relpath(path, APP).replace(os.sep, "/")
        self.name = "app." + self.rel[:-3].replace("/", ".")
        if self.name.endswith(".__init__"):
            self.name = self.name[:-9]
        self.tree = ast.parse(open(path, encoding="utf-8").read())
        self.consts = {}
        self.functions = {}
        self.imports = {}
        self.owner = {}
        self.parent = {}
        self.kids = {}
        self._link(self.tree, None)
        self.calls = [n for n in self.parent if isinstance(n, ast.Call)]
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                self.consts[node.targets[0].id] = node.value
        for node in self.parent:
            if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                for a in node.names:
                    self.imports[a.asname or a.name] = (node.module, a.name)
            elif isinstance(node, ast.Import):
                for a in node.names:
                    if a.asname:
                        self.imports[a.asname] = (a.name, None)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.functions.setdefault(node.name, node)
            elif isinstance(node, ast.ClassDef):
                self.functions.setdefault(node.name, node)

    def _link(self, node, function):
        kids = self.kids[node] = list(ast.iter_child_nodes(node))
        for child in kids:
            self.parent[child] = node
            self.owner[child] = function
            inner = child if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) else function
            self._link(child, inner)


def params_of(node):
    if isinstance(node, ast.ClassDef):
        for item in node.body:
            if isinstance(item, ast.FunctionDef) and item.name == "__init__":
                return params_of(item)
        return [i.target.id for i in node.body if isinstance(i, ast.AnnAssign) and isinstance(i.target, ast.Name)]
    names = [a.arg for a in node.args.posonlyargs + node.args.args]
    if names[:1] in (["self"], ["cls"]):
        names = names[1:]
    return names + [a.arg for a in node.args.kwonlyargs]


class Reader:
    def __init__(self, root=APP):
        self.modules = {}
        for path in sorted(glob.glob(os.path.join(root, "**", "*.py"), recursive=True)):
            m = Module(path)
            self.modules[m.name] = m
        self.sinks = {}
        self.locals = {}
        self.insets = {}
        self.found = {"prompts": {}, "options": {}, "labels": {}, "errors": {}, "notes": {}}
        self.unread = []
        self.errors = {"HTTPException"}
        self._error_classes()

    def _error_classes(self):
        for m in self.modules.values():
            for name, node in m.functions.items():
                if isinstance(node, ast.ClassDef) and any(ERROR_NAME.search(b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else "") for b in node.bases):
                    self.errors.add(name)

    def assigned(self, m, function, name):
        table = self.locals.get(function)
        if table is None:
            table = self.locals[function] = {}
            for node in ast.walk(function):
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            table.setdefault(t.id, []).append(node.value)
                elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                    table.setdefault(node.target.id, []).append(None)
                elif isinstance(node, (ast.For, ast.comprehension)) or isinstance(node, ast.withitem):
                    target = node.optional_vars if isinstance(node, ast.withitem) else node.target
                    rows = [] if isinstance(node, ast.withitem) else self.rows_of(m, node.iter)
                    for t in ast.walk(target) if target is not None else ():
                        if isinstance(t, ast.Name):
                            table.setdefault(t.id, []).extend(self.column(target, t, rows) or [None])
        return table.get(name)

    def rows_of(self, m, node):
        if isinstance(node, ast.Name):
            _, node = self.constant(m, node.id)
        return node.elts if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) <= 40 else []

    def column(self, target, name, rows):
        if target is name:
            return rows
        if isinstance(target, (ast.Tuple, ast.List)) and name in target.elts:
            at = target.elts.index(name)
            if all(isinstance(row, (ast.Tuple, ast.List)) and len(row.elts) > at for row in rows):
                return [row.elts[at] for row in rows]
        return []

    def constant(self, m, name):
        if name in m.consts:
            return m, m.consts[name]
        if name in m.imports:
            source, inner = m.imports[name]
            other = self.modules.get(source)
            if other and inner in other.consts:
                return other, other.consts[inner]
        return None, None

    def texts(self, m, node, depth=0):
        """Every text an expression can give, with GAP for what is put in, or None."""
        if node is None or depth > 6:
            return None
        if isinstance(node, ast.Constant):
            return [node.value] if isinstance(node.value, str) and GAP not in node.value else None
        if isinstance(node, ast.JoinedStr):
            columns = []
            for v in node.values:
                if isinstance(v, ast.Constant):
                    columns.append([v.value])
                else:
                    columns.append(self.piece(m, v.value, depth) if v.format_spec is None else [GAP])
            return self.combine(columns)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            left = self.texts(m, node.left, depth + 1)
            if left is None:
                return None
            out = []
            for text in left:
                got = self.percent(m, text, node.right, depth)
                if got is None:
                    return None
                out.extend(got)
            return out if len(out) <= MOST_VARIANTS * 3 else out[:MOST_VARIANTS * 3]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.texts(m, node.left, depth + 1), self.texts(m, node.right, depth + 1)
            if a is None and b is None:
                return None
            return self.combine([a or [GAP], b or [GAP]])
        if isinstance(node, ast.IfExp):
            a, b = self.texts(m, node.body, depth + 1), self.texts(m, node.orelse, depth + 1)
            return (a or []) + (b or []) or None
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or):
            out = [t for v in node.values for t in self.texts(m, v, depth + 1) or []]
            return out or None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "format":
                left = self.texts(m, node.func.value, depth + 1)
                return [t for text in left for t in self.braces(m, text, node, depth)] if left else None
            if node.func.attr == "replace" and len(node.args) == 2 and all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in node.args):
                left = self.texts(m, node.func.value, depth + 1)
                return [t.replace(node.args[0].value, node.args[1].value) for t in left] if left else None
            if node.func.attr in ("strip", "rstrip", "lstrip") and not node.args:
                return self.texts(m, node.func.value, depth + 1)
        if isinstance(node, ast.Call):
            return self.returned(m, node, depth)
        if isinstance(node, ast.Subscript):
            return self.table(m, node.value, depth)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in m.imports:
            source, inner = m.imports[node.value.id]
            other = self.modules.get(source + "." + inner if inner else source)
            return self.texts(other, other.consts.get(node.attr), depth + 1) if other else None
        if isinstance(node, ast.Name):
            function = m.owner.get(node)
            while function is not None:
                if isinstance(function, ast.Lambda):
                    function = m.owner.get(function)
                    continue
                values = self.assigned(m, function, node.id)
                if values:
                    if len(values) > 40:
                        return None
                    out = [t for v in values for t in self.texts(m, v, depth + 2) or []]
                    return out or None
                if node.id in params_of(function):
                    return None
                function = m.owner.get(function)
            other, value = self.constant(m, node.id)
            return self.texts(other, value, depth + 1) if other else None
        return None

    def returned(self, m, call, depth):
        other, function = self.target(m, call)
        if function is None and isinstance(call.func, ast.Attribute) and call.func.attr == "message":
            other, function = m, m.functions.get("message")
        if not isinstance(function, ast.FunctionDef) or depth > 3:
            return None
        rows = [n.value for n in ast.walk(function) if isinstance(n, ast.Return) and n.value is not None and other.owner.get(n) is function]
        got = [self.texts(other, v, depth + 2) for v in rows if not isinstance(v, ast.Constant) or isinstance(v.value, str) and v.value]
        return [t for g in got for t in g] if got and all(got) and len(got) <= 12 else None

    def table(self, m, node, depth):
        if isinstance(node, ast.Name):
            other, value = self.constant(m, node.id)
            if other is None:
                return None
            m, node = other, value
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in m.imports:
            source, inner = m.imports[node.value.id]
            m = self.modules.get(source + "." + inner if inner else source)
            node = m.consts.get(node.attr) if m else None
        if not isinstance(node, ast.Dict) or len(node.values) > 60:
            return None
        got = [self.texts(m, v, depth + 1) for v in node.values]
        return [t for g in got for t in g] if all(got) else None

    def combine(self, columns):
        got = product(columns)
        if got is None:
            got = product([c if len(c) == 1 else [GAP] for c in columns])
        return got

    def piece(self, m, node, depth):
        if isinstance(node, (ast.IfExp, ast.Constant)):
            got = self.texts(m, node, depth + 1)
            both = not isinstance(node, ast.IfExp) or (self.texts(m, node.body, depth + 1) and self.texts(m, node.orelse, depth + 1))
            if got and both:
                return got
        if isinstance(node, ast.Name):
            _, value = self.constant(m, node.id)
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                return [value.value]
        key = (id(m.owner.get(node)), node.id) if isinstance(node, ast.Name) else None
        return list(self.insets.get(key, ())) + [GAP] if key in self.insets else [GAP]

    def percent(self, m, text, right, depth):
        items = right.elts if isinstance(right, ast.Tuple) else [right]
        columns, at, i = [], 0, 0
        for hit in SPEC.finditer(text):
            columns.append([text[at:hit.start()]])
            at = hit.end()
            if hit.group(2) == "%":
                columns.append(["%"])
                continue
            i += "*" in hit.group(0)
            columns.append(self.piece(m, items[i], depth) if hit.group(2) == "s" and hit.group(1) is None and i < len(items) else [GAP])
            i += 1
        columns.append([text[at:]])
        return self.combine(columns)

    def braces(self, m, text, node, depth):
        columns, at, n = [], 0, 0
        for hit in BRACE.finditer(text):
            columns.append([text[at:hit.start()]])
            at = hit.end()
            if hit.group(0) in ("{{", "}}"):
                columns.append([hit.group(0)[0]])
                continue
            field = hit.group(1)
            value = None
            if field == "" or field.isdigit():
                k = int(field) if field else n
                n += 1
                value = node.args[k] if k < len(node.args) else None
            else:
                value = next((k.value for k in node.keywords if k.arg == field), None)
            columns.append(self.piece(m, value, depth) if value is not None else [GAP])
        columns.append([text[at:]])
        return self.combine(columns)

    def target(self, m, call):
        """The function or class of this project that a call reaches, when its name says so."""
        f = call.func
        if isinstance(f, ast.Name):
            if f.id in m.functions:
                return m, m.functions[f.id]
            source, inner = m.imports.get(f.id, (None, None))
            other = self.modules.get(source)
            if other and inner in other.functions:
                return other, other.functions[inner]
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            if f.value.id in ("self", "cls") and f.attr in m.functions:
                return m, m.functions[f.attr]
            source, inner = m.imports.get(f.value.id, (None, None))
            if source:
                other = self.modules.get(source + "." + inner if inner else source) or self.modules.get(source)
                if other and f.attr in other.functions:
                    return other, other.functions[f.attr]
        return None, None

    def slots(self, m, call):
        """(kind, argument) for each argument of a call that the person will read."""
        name = called(call)
        out = []
        args = list(call.args)
        named = {k.arg: k.value for k in call.keywords if k.arg}
        if name == "Prompt":
            out.append(("prompts", args[0] if args else named.get("message")))
            out.append(("options", args[2] if len(args) > 2 else named.get("options")))
            return out
        on_context = isinstance(call.func, ast.Attribute) and isinstance(call.func.value, (ast.Name, ast.Attribute)) and re.search(r"ctx|context$|^c$" if m.rel.startswith("cmd/") else r"ctx|context$", call.func.value.id if isinstance(call.func.value, ast.Name) else call.func.value.attr)
        if on_context and name in PROMPT_NAMES:
            out.append(("prompts", args[0] if args else named.get("msg")))
            if name not in ("yesno", "text", "select"):
                out.append(("options", args[1] if len(args) > 1 else named.get("options")))
            return out
        if name in self.errors or ERROR_NAME.search(name):
            return [("errors", a) for a in args + [v for k, v in named.items() if k in MESSAGE_KEYS]]
        owner, function = self.target(m, call)
        if function is not None:
            names = params_of(function)
            marked = self.sinks.get(function, {})
            pairs = list(zip(names, args)) + [(k, v) for k, v in named.items()]
            for p, a in pairs:
                kind = marked.get(p) or ("notes" if p in MESSAGE_PARAMS else "labels" if p in LABEL_PARAMS else None)
                if kind:
                    out.append((kind, a))
                    pairs = [x for x in pairs if x[1] is not a]
            if name in SAYING:
                out.extend(("notes", a) for p, a in pairs)
            return out
        if name in SAYING:
            out.extend(("notes", a) for a in args)
        out.extend(("labels" if k in LABEL_PARAMS else "notes", v) for k, v in named.items() if k in LABEL_PARAMS or k in MESSAGE_PARAMS)
        return out

    def infer(self):
        for _ in range(6):
            grew = False
            for m in self.modules.values():
                for call in m.calls:
                    function = m.owner.get(call)
                    if function is None or isinstance(function, ast.Lambda):
                        continue
                    names = params_of(function)
                    for kind, a in self.slots(m, call):
                        if isinstance(a, ast.Call) and called(a) in ("list", "tuple") and a.args:
                            a = a.args[0]
                        if isinstance(a, ast.Name) and a.id in names and a.id not in self.sinks.setdefault(function, {}):
                            self.sinks[function][a.id] = kind
                            grew = True
                        if kind == "errors" and isinstance(a, ast.BinOp) and isinstance(a.op, ast.Mod):
                            items = a.right.elts if isinstance(a.right, ast.Tuple) else [a.right]
                            for item in items:
                                if isinstance(item, ast.Name) and item.id in names and (id(function), item.id) not in self.insets:
                                    self.insets[(id(function), item.id)] = []
            if not grew:
                break
        for m in self.modules.values():
            for call in m.calls:
                _, function = self.target(m, call)
                names = params_of(function) if function is not None else []
                if not any((id(function), p) in self.insets for p in names):
                    continue
                for p, a in list(zip(names, call.args)) + [(k.arg, k.value) for k in call.keywords]:
                    bag = self.insets.get((id(function), p))
                    if bag is not None and isinstance(a, ast.Constant) and isinstance(a.value, str) and re.match("[A-Z][a-z]|[a-z]+ [a-z]", a.value) and a.value not in bag:
                        bag.append(a.value)
        self.insets = {k: v for k, v in self.insets.items() if 0 < len(v) <= 11}

    def options(self, m, node, depth=0):
        if node is None or depth > 4:
            return []
        if isinstance(node, (ast.List, ast.Tuple)):
            return [t for e in node.elts for t in (self.options(m, e.value, depth + 1) if isinstance(e, ast.Starred) else self.texts(m, e) or [])]
        if isinstance(node, ast.BinOp):
            return self.options(m, node.left, depth + 1) + self.options(m, node.right, depth + 1)
        if isinstance(node, ast.IfExp):
            return self.options(m, node.body, depth + 1) + self.options(m, node.orelse, depth + 1)
        if isinstance(node, ast.Call) and called(node) in ("list", "tuple") and node.args:
            return self.options(m, node.args[0], depth + 1)
        if isinstance(node, ast.Dict):
            return [k.value for k in node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)]
        if isinstance(node, ast.Name):
            function = m.owner.get(node)
            values = self.assigned(m, function, node.id) if function is not None and not isinstance(function, ast.Lambda) else None
            if values:
                return [t for v in values if v is not None for t in self.options(m, v, depth + 1)]
            other, value = self.constant(m, node.id)
            return self.options(other, value, depth + 1) if other else []
        return []

    def read(self):
        self.infer()
        for m in self.modules.values():
            if QUIET_FILES.search(m.rel) or EXPORTS.search(m.rel):
                continue
            taken = set()
            for call in m.calls:
                for kind, a in self.slots(m, call):
                    if a is None:
                        continue
                    if kind == "options":
                        for word in self.options(m, a):
                            self.put(kind, m, word, a)
                        self.cover(a, taken)
                        continue
                    if self.message(kind, m, a):
                        self.cover(a, taken)
            for function in m.functions.values():
                if isinstance(function, ast.FunctionDef):
                    last = function.args.args[len(function.args.args) - len(function.args.defaults):]
                    for a, value in zip(last, function.args.defaults):
                        if self.sinks.get(function, {}).get(a.arg) in ("errors", "notes", "prompts") and isinstance(value, ast.Constant) and isinstance(value.value, str):
                            self.put(self.sinks[function][a.arg], m, value.value, value)
            for node in m.parent:
                if isinstance(node, ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        key = k.value if isinstance(k, ast.Constant) else None
                        if v not in taken and (key in LABEL_KEYS or key in MESSAGE_KEYS):
                            texts = self.texts(m, v)
                            if texts:
                                for t in texts:
                                    self.put("labels" if key in LABEL_KEYS else "notes", m, t, v)
                                self.cover(v, taken)
            self.sentences(m, m.tree, taken)
        return self

    def cover(self, node, taken):
        for n in ast.walk(node):
            taken.add(n)

    def message(self, kind, m, node):
        texts = self.texts(m, node)
        if texts is None:
            if kind in ("prompts", "errors") and not self.passes_on(m, node, kind):
                self.unread.append((kind, m.rel, node.lineno, ast.unparse(node)[:110]))
            return False
        for t in texts:
            self.put(kind, m, t, node, said=True)
        return True

    def passes_on(self, m, node, kind):
        if isinstance(node, ast.Name):
            function = m.owner.get(node)
            while function is not None:
                if not isinstance(function, ast.Lambda) and node.id in self.sinks.get(function, {}):
                    return True
                function = m.owner.get(function)
        if isinstance(node, ast.Constant):
            return True
        source = ast.unparse(node)
        return bool(kind == "errors" and re.search(r"^(str\(\w+\)|\w+\.(message|args|text|detail|code|status_code)|\w+|\d+|.*\b(err|exc|e|error|ex)\b.*)$", source))

    def sentences(self, m, node, taken):
        for child in m.kids[node]:
            if child in taken or isinstance(child, (ast.Compare, ast.Import, ast.ImportFrom, ast.arguments)):
                continue
            if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant):
                continue
            if isinstance(child, ast.Call) and called(child) in SILENT:
                continue
            if isinstance(child, ast.Raise) and child.exc is None:
                continue
            text_like = isinstance(child, (ast.Constant, ast.JoinedStr)) or (isinstance(child, ast.BinOp) and isinstance(child.op, (ast.Mod, ast.Add))) or (isinstance(child, ast.Call) and called(child) == "format")
            texts = self.texts(m, child) if text_like else None
            if texts:
                good = [t for t in texts if sentence(t)]
                for t in good:
                    self.put("notes", m, t, child)
                if good:
                    continue
            self.sentences(m, child, taken)

    def put(self, kind, m, text, node, said=False):
        text = tidy(without_options(text) if kind == "prompts" else text)
        if text and (wanted(kind, text) or said and kind in ("errors", "notes") and re.match(r'^(\{1\} [a-z][a-z ]{3,}|[A-Z][a-z]{3,}[A-Za-z0-9 ]*:? "?\{1\}"?(:? "?\{2\}"?)?|[A-Z][a-z]{3,})\.?$', text)):
            self.found[kind].setdefault(text, []).append("%s:%d" % (m.rel, getattr(node, "lineno", 0)))


def without_options(text):
    """The message alone; the page puts options and default back by itself (Book.prompt in frontend/src/ui/i18n/match.ts)."""
    return re.sub(r"( or)?( \[[^\[\]]*\])?( <[^<>]*>)?:?$", "", text) or text


def tidy(text):
    text = text.strip().rstrip("\\").strip()
    text = re.sub(r"\s*%s\s*$" % GAP, lambda h: " " + GAP if h.group(0)[0].isspace() else GAP, text)
    n = 0

    def number(_):
        nonlocal n
        n += 1
        return "{%d}" % n

    if "{" in text and re.search(r"\{\d+\}", text):
        return ""
    return re.sub(GAP, number, text)


def sentence(text):
    bare = text.replace(GAP, " ")
    if not re.match(r"[A-Z%s\"']" % GAP, text) or re.search(r"[;{}<>|\\=]|https?://|\w\(\)|^\S+/\S+$|--", bare):
        return False
    words = re.findall(r"[A-Za-z][a-z']+", bare)
    small = [w for w in words if w[0].islower()]
    if text[0] == GAP and not text.rstrip().endswith("."):
        return False
    return len(small) >= 3 or (len(small) >= 2 and GAP in text and ": " in text) or (len(small) >= 2 and bare.rstrip().endswith("."))


def wanted(kind, text):
    bare = MARK.sub(" ", text)
    if not re.search(r"[A-Za-z]{2}", bare) or len(text) > 900 or "\n\n" in text:
        return False
    if kind == "options":
        return bool(re.match(r"^[A-Za-z][A-Za-z -]*$", text)) and len(text) > 2
    if kind == "labels":
        return bool(re.search(r"[A-Za-z]{3}", bare)) and not re.match(r"^[a-z0-9_.:/-]+$|^[A-Z0-9_.]+$", text)
    if kind == "prompts":
        return bool(re.search(r"[A-Za-z]{3}", bare))
    words = re.findall(r"[A-Za-z][a-z']+", bare)
    if re.search(r"^\s*(SELECT|INSERT|UPDATE|CREATE|DELETE) |^[a-z_]+=|^[\w.-]+/[\w.-]+$|^#", text):
        return False
    return len(words) >= 2 and sum(map(len, words)) >= 7


def key_of(text, length=6):
    n = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:10], "big")
    out = ""
    for _ in range(length):
        n, r = divmod(n, 36)
        out += "0123456789abcdefghijklmnopqrstuvwxyz"[r]
    return "m" + out


def read_keys():
    text = "".join(open(path, encoding="utf-8").read() for path in KEYS_FILES)
    return {json.loads(m.group(1)) for m in re.finditer(r'^  ("(?:[^"\\]|\\.)*"),$', text, re.M)}


def plain(text):
    return re.sub(r"(\.\.\.|:)$", "", text).strip()


def group_of(kind, places):
    if kind in ("prompts", "labels"):
        return "prompts"
    if kind == "options":
        return "options"
    rel = [p.rsplit(":", 1)[0] for p in places]
    return "common" if any(COMMON.search(r) for r in rel) else "rest"


def engine_lists(reader, known):
    """{group: {text: places}} in a settled order, without texts another list has."""
    out = {g: {} for g in ENGINE}
    seen = {plain(k) for k in known}
    seen_shape = {MARK.sub("{}", s) for s in seen}
    out["options"].update({t: ("options", ["cmd/prompts.py:0"]) for t in FIXED})
    for kind in ("prompts", "labels", "options", "errors", "notes"):
        for text in sorted(reader.found[kind]):
            base = plain(text) if kind in ("prompts", "labels") else option_plain(text) if kind == "options" else text
            shape = MARK.sub("{}", base)
            if not base or shape in seen_shape:
                continue
            seen_shape.add(shape)
            out[group_of(kind, reader.found[kind][text])][base] = (kind, reader.found[kind][text])
    return {g: dict(sorted(rows.items(), key=lambda r: (r[1][1][0].split(":")[0], r[0]))) for g, rows in out.items()}


def option_plain(word):
    """An option as an ordinary word: the engine marks its short form with capitals (eXit, moveUp, bottom Right)."""
    if re.match(r"^[A-Z0-9]+$", word):
        return word
    word = re.sub(r"^([a-z]{3,}|[A-Z][a-z]{2,})(?=[A-Z][a-z]+$)", r"\1 ", word)
    return word[:1].upper() + word[1:].lower()


def with_keys(texts, used):
    rows = {}
    for text in texts:
        length = 6
        while used.get(key_of(text, length), text) != text:
            length += 1
        used[key_of(text, length)] = text
        rows[key_of(text, length)] = text
    return rows


def file_text(rows):
    return "\n".join([HEAD] + ["  %s: %s," % (k, json.dumps(v, ensure_ascii=False)) for k, v in rows.items()] + TAIL) + "\n"


def read_rows(path, problems):
    lines = open(path, encoding="utf-8").read().rstrip("\n").split("\n")
    name = os.path.relpath(path, I18N)
    if lines[0] != HEAD or lines[-2:] != TAIL:
        problems.append("%s: not in the table format" % name)
        return {}
    rows = {}
    for n, line in enumerate(lines[1:-2], 2):
        hit = ROW.match(line)
        if not hit:
            problems.append("%s line %d: not a table row" % (name, n))
        elif hit.group(1) in rows:
            problems.append("%s line %d: %s is there twice" % (name, n, hit.group(1)))
        else:
            rows[hit.group(1)] = json.loads(hit.group(2))
    return rows


def list_path(group):
    return os.path.join(LISTS, group + ".ts")


def ui_texts():
    return list(read_rows(list_path("ui"), []).values()) if os.path.exists(list_path("ui")) else []


def current(reader):
    known = read_keys() | set(ui_texts())
    used = {}
    with_keys(ui_texts(), used)
    return {g: with_keys(rows, used) for g, rows in engine_lists(reader, known).items()}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def build():
    reader = Reader().read()
    for group, rows in current(reader).items():
        write(list_path(group), file_text(rows))
        print("%-8s %5d texts %7d characters" % (group, len(rows), sum(map(len, rows.values()))))
    print("%d places build a message in a way this script cannot read; see them with: python3 setup/messages.py unread" % len(reader.unread))
    return 0


def marks(text):
    return sorted(MARK.findall(text))


def row_problem(english, text):
    if not text.strip():
        return "empty"
    if marks(text) != marks(english):
        return "placeholders differ from the English"
    if BRACKET.findall(text) != BRACKET.findall(english):
        return "the words in square brackets must stay as they are"
    if "\u2014" in text:
        return "em dash"
    return ""


def table_files():
    return sorted(glob.glob(os.path.join(LISTS, "*", "*.ts")))


def check():
    problems = []
    lists = {g: read_rows(list_path(g), problems) if os.path.exists(list_path(g)) else {} for g in GROUPS}
    for group, rows in current(Reader().read()).items():
        have, want = set(lists[group].values()), set(rows.values())
        for text in sorted(want - have)[:20]:
            problems.append("%s: not in the list: %s" % (group, text))
        for text in sorted(have - want)[:20]:
            problems.append("%s: no longer in the engine: %s" % (group, text))
        if have == want and lists[group] != rows:
            problems.append("%s: a key does not belong to its text" % group)
    counts = {}
    for path in table_files():
        code, group = os.path.basename(os.path.dirname(path)), os.path.basename(path)[:-3]
        if group not in lists:
            problems.append("%s/%s.ts: there is no such list" % (code, group))
            continue
        for key, text in read_rows(path, problems).items():
            english = lists[group].get(key)
            why = row_problem(english, text) if english is not None else ""
            if why:
                problems.append("%s/%s.ts %s: %s" % (code, group, key, why))
            if english is None:
                print("  %s/%s.ts %s: its English text is gone, the row is not used" % (code, group, key))
            counts.setdefault(code, dict.fromkeys(GROUPS, 0))[group] += english is not None
    for group in GROUPS:
        print("%-8s %5d texts" % (group, len(lists[group])))
    for code, have in counts.items():
        print("%-8s %s" % (code, "  ".join("%s %d of %d" % (g, have[g], len(lists[g])) for g in GROUPS)))
    for p in problems[:80]:
        print("  " + p)
    print("%d problems.%s" % (len(problems), " Run python3 setup/messages.py build and look at the difference." if problems else ""))
    return 1 if problems else 0


def out(folder):
    os.makedirs(folder, exist_ok=True)
    for name, groups in OUT_NAMES.items():
        texts = [t for g in groups for t in read_rows(list_path(g), []).values()]
        write(os.path.join(folder, name), "".join("%d|%s\n" % (i, t.replace("\n", "\\n")) for i, t in enumerate(texts, 1)))
        print("%-18s %5d texts %7d characters" % (name, len(texts), sum(map(len, texts))))
    return 0


def answers(path, english, problems):
    """{English: translated} from one translators' file."""
    rows, seen = {}, set()
    for n, line in enumerate(open(path, encoding="utf-8-sig").read().splitlines(), 1):
        if not line.strip():
            continue
        number, bar, text = line.partition("|")
        number, text = number.strip(), text.strip().replace("\\n", "\n")
        why = "not number|text" if not bar or number not in english else "number is there twice" if number in seen else row_problem(english[number], text)
        if why:
            problems.append("%s line %d: %s" % (os.path.basename(path), n, why))
            continue
        seen.add(number)
        rows[english[number]] = text
    return rows


def take(folder, source):
    """<file>.<lang>.txt of the translators becomes messages/<lang>/<group>.ts. source holds the English files they worked from."""
    problems = []
    for name, groups in OUT_NAMES.items():
        stem, english = name[:-4], {}
        for line in open(os.path.join(source, name), encoding="utf-8").read().splitlines():
            number, _, text = line.partition("|")
            english[number] = text.replace("\\n", "\n")
        for path in sorted(glob.glob(os.path.join(folder, stem + ".*.txt"))):
            code = os.path.basename(path)[len(stem) + 1:-4]
            if not re.match(r"^[a-z]{2}(-[A-Za-z]+)?$", code):
                continue
            shown = answers(path, english, problems)
            for group in groups:
                listed = read_rows(list_path(group), [])
                rows = {k: shown[t] for k, t in listed.items() if t in shown}
                write(os.path.join(LISTS, code, group + ".ts"), file_text(rows))
                print("%-8s %-8s %5d of %d rows" % (code, group, len(rows), len(listed)))
    for p in problems:
        print("  " + p)
    print("%d lines left out." % len(problems))
    return 1 if problems else 0


def add_ui(path):
    """Lines of English interface texts, as setup/ui_texts.mjs plain prints them, join the list of the interface."""
    rows = read_rows(list_path("ui"), []) if os.path.exists(list_path("ui")) else {}
    seen = {MARK.sub("{}", plain(t)) for t in read_keys() | set(rows.values())}
    used = dict(rows)
    for text in open(path, encoding="utf-8").read().splitlines():
        shape = MARK.sub("{}", text.strip())
        if shape and shape not in seen:
            seen.add(shape)
            rows.update(with_keys([text.strip()], used))
    write(list_path("ui"), file_text(rows))
    print("ui %d texts, %d characters" % (len(rows), sum(map(len, rows.values()))))
    return 0


def unread():
    rows = Reader().read().unread
    for kind, rel, line, source in rows:
        print("%-8s %s:%d  %s" % (kind, rel, line, source))
    print("%d places." % len(rows))
    return 0


USAGE = """Usage: python3 setup/messages.py build           read backend/app and write the lists of engine messages
       python3 setup/messages.py check           fail when a list is out of date or a table is malformed
       python3 setup/messages.py unread          places whose message this script cannot read
       python3 setup/messages.py add-ui FILE     put interface texts, one a line, into the list of the interface
       python3 setup/messages.py out FOLDER      write number|English files for translators
       python3 setup/messages.py take FOLDER [ENGLISH_FOLDER]   turn <file>.<lang>.txt into tables"""


def main(args):
    if args == ["build"]:
        return build()
    if args == ["check"]:
        return check()
    if args == ["unread"]:
        return unread()
    if len(args) == 2 and args[0] == "add-ui":
        return add_ui(args[1])
    if len(args) == 2 and args[0] == "out":
        return out(args[1])
    if len(args) in (2, 3) and args[0] == "take":
        return take(args[1], args[-1])
    print(USAGE)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
