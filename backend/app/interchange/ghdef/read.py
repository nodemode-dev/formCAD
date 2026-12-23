import os
import re

from app.interchange.errors import InterchangeError
from app.interchange.ghdef import archive
from app.interchange.ghdef.equals import CHAINS, HOLDERS, KNOWN, ROWS

MAX_NODES = 10_000
MAX_TEXT = 200_000
ZERO = "00000000-0000-0000-0000-000000000000"
PLAIN_WORDS = {"sqrt", "abs", "min", "max", "round", "exp", "ln"}


def path_of(text):
    return tuple(int(x) for x in re.findall(r"-?\d+", text or "")) or (0,)


def stored_value(item):
    """One value kept inside a parameter, as the graph's own value, or None when it is geometry or something else."""
    from app.graph import values as V

    rows = {k: next(iter(v.values())) for k, v in item.items.items() if k not in ("TypeName", "null_string")}
    if set(rows) == {"Plane", "Radius"} and rows["Radius"] > 0:
        return V.Circle3(plane_of(rows["Plane"]), float(rows["Radius"]))
    if len(rows) != 1:
        return None
    name, v = next(iter(rows.items()))
    if isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return v if name.lower() in ("string", "text") else None
    if isinstance(v, tuple) and all(isinstance(x, (int, float)) for x in v):
        if len(v) == 3:
            return V.Vector3(*map(float, v)) if name.lower() == "vector" else V.Point3(*map(float, v))
        if len(v) == 9:
            return plane_of(v)
        if len(v) == 2:
            return V.Domain(float(v[0]), float(v[1]))
        if len(v) == 4 and name.lower() in ("color", "colour"):
            return colour(v)
    return None


def plane_of(v):
    from app.graph import values as V

    x, y = (V.Vector3(*map(float, v[k : k + 3])) for k in (3, 6))
    return V.PlaneF(V.Point3(*map(float, v[:3])), x, y, V.Vector3(x.y * y.z - x.z * y.y, x.z * y.x - x.x * y.z, x.x * y.y - x.y * y.x))


def colour(v):
    from app.graph import values as V

    a, r, g, b = (min(255, max(0, int(x))) for x in v)
    return V.Colour.from_hex("#%02x%02x%02x%02x" % (r, g, b, a) if a != 255 else "#%02x%02x%02x" % (r, g, b))


def stored_tree(chunk):
    """The data kept inside a parameter: a data tree and whether any of it could not be read."""
    from app.graph import tree as T

    data = chunk.child("PersistentData") if chunk is not None else None
    if data is None:
        return None, False
    rows, lost = [], False
    for b in data.all("Branch"):
        items = []
        for it in b.all("Item"):
            v = stored_value(it) if it.items else None
            if v is None and it.items:
                lost = True
            items.append(v)
        rows.append((path_of(b.get("Path")), items))
    if not rows or lost:
        return None, lost
    return T.DataTree(rows), False


class Side:
    """One input or output of a component."""

    __slots__ = ("id", "name", "nick", "access", "sources", "chunk", "mods", "script")

    def __init__(self, chunk):
        self.chunk = chunk
        self.id = chunk.get("InstanceGuid") or ""
        self.name = chunk.get("Name") or ""
        self.nick = chunk.get("NickName") or self.name
        a = chunk.get("Access", 0)
        self.access = ("item", "list", "tree")[a] if a in (0, 1, 2) else "item"
        self.sources = [s for s in (chunk.items.get("Source") or {}).values() if isinstance(s, str)]
        m = {}
        if chunk.get("Mapping") == 1:
            m["flatten"] = True
        elif chunk.get("Mapping") == 2:
            m["graft"] = True
        if chunk.get("ReverseData"):
            m["reverse"] = True
        if chunk.get("SimplifyData"):
            m["simplify"] = True
        self.mods = m
        self.script = chunk.get("InternalExpression") or ""


def sides(con):
    ins, outs = [], []
    data = con.child("ParameterData")
    for c in (data.chunks if data is not None else con.chunks):
        if c.name in ("InputParam", "param_input"):
            ins.append(Side(c))
        elif c.name in ("OutputParam", "param_output"):
            outs.append(Side(c))
    return ins, outs


class Builder:
    def __init__(self, report):
        self.report = report
        self.nodes, self.wires, self.groups, self.notes = [], [], [], []
        self.out_of, self.into = {}, []
        self.of = {}
        self.wired = set()
        self.kept = {}
        self.texts = {}

    def node(self, type_id, x, y, nick="", **extra):
        n = {"id": "n%d" % (len(self.nodes) + 1), "type": type_id, "x": x, "y": y, "nickname": nick, "ports": {"in": [], "out": []}, "settings": {}}
        n.update(extra)
        self.nodes.append(n)
        return n

    def port(self, n, side, name, **extra):
        p = next((p for p in n["ports"][side] if p["name"] == name), None)
        if p is None:
            p = {"id": "%s.%s.%d" % (n["id"], side, len(n["ports"][side])), "name": name}
            n["ports"][side].append(p)
        for k, v in extra.items():
            if v:
                p[k] = v
        return p

    def store(self, p, tree, kind="any"):
        from app.graph import solver

        p["persistent"] = solver.encode_persistent(tree, kind)

    def take(self, side, n, name, **extra):
        """Gives an input of a component to a port: its wires, its stored data and its switches."""
        p = self.port(n, "in", name, mods=side.mods, **extra)
        for s in side.sources:
            self.into.append((s, p["id"]))
        tree, lost = stored_tree(side.chunk)
        if tree is not None and not side.sources:
            self.store(p, tree)
        if lost and not side.sources:
            self.report.drop("geometry stored inside a Grasshopper input")
        if side.script:
            self.report.drop("expression on a Grasshopper port")
        return p

    def give(self, side, n, name):
        self.out_of[side.id] = self.port(n, "out", name, mods=side.mods)["id"]

    def object(self, obj):
        con = obj.child("Container")
        name = KNOWN.get(obj.get("GUID")) or obj.get("Name") or "Component"
        if con is None:
            return
        att = con.child("Attributes")
        spot = (att.get("Pivot") or (att.get("Bounds") or (0, 0))[:2]) if att is not None else (0, 0)
        x, y = float(spot[0]), float(spot[1])
        guid = con.get("InstanceGuid") or ""
        nick = con.get("NickName") or ""
        nick = "" if nick == name else nick[:200]
        if name == "Group":
            ids = [v for v in (con.items.get("ID") or {}).values() if isinstance(v, str)]
            self.groups.append({"id": "g%d" % (len(self.groups) + 1), "name": nick, "colour": hexed(con.get("Colour")), "of": ids})
            return
        if name in ("Scribble", "Sketch"):
            if con.get("Text"):
                at = con.get("Ca") or (x, y)
                self.notes.append({"id": "t%d" % (len(self.notes) + 1), "text": str(con.get("Text"))[:4000], "x": float(at[0]), "y": float(at[1])})
            else:
                self.report.drop("freehand sketch on the Grasshopper canvas")
            return
        ins, outs = sides(con)
        first = len(self.nodes)
        if not ins and not outs:
            self.holder(name, con, guid, obj.get("GUID") or ZERO, nick, x, y)
        elif not self.equal(name, con, ins, outs, nick, x, y):
            self.placeholder(name, con, ins, outs, obj.get("GUID") or ZERO, nick, x, y)
        for n in self.nodes[first:]:
            if con.get("Enabled") is False or con.get("Locked"):
                n["enabled"] = False
            if con.get("Hidden"):
                n["preview"] = False
        self.of[guid] = [n["id"] for n in self.nodes[first:]]

    def holder(self, name, con, guid, type_guid, nick, x, y):
        """Sliders, switches, panels, lists and the boxes that only hold data."""
        from app.graph import tree as T

        side = Side(con)
        if name == "Number Slider":
            s = con.child("Slider") or con
            digits = int(s.get("Digits") or 0)
            whole = s.get("Interval") in (1, 2, 3)
            lo, hi, v = (float(s.get(k) or 0.0) for k in ("Min", "Max", "Value"))
            n = self.node("input.slider", x, y, nick)
            n["settings"] = {"min": min(lo, hi), "max": max(lo, hi), "step": 2.0 if s.get("Interval") in (2, 3) else 0.0, "decimals": 0 if whole else min(12, max(0, digits)), "integer": whole}
            self.store(self.port(n, "in", "value"), T.DataTree.from_item(v), "number")
            out = "value"
        elif name == "Boolean Toggle":
            n = self.node("input.toggle", x, y, nick)
            self.store(self.port(n, "in", "value"), T.DataTree.from_item(bool(con.get("ToggleValue"))), "boolean")
            out = "value"
        elif name == "Button":
            n, out = self.node("input.button", x, y, nick), "pressed"
        elif name == "Panel":
            n, out = self.node("input.panel", x, y, nick), "text"
            p = self.port(n, "in", "text", mods=side.mods)
            for s in side.sources:
                self.into.append((s, p["id"]))
            text = con.get("UserText")
            if isinstance(text, str) and not side.sources:
                many = con.child("PanelProperties")
                rows = [text] if many is None or many.get("Multiline", True) else text.replace("\r", "").split("\n")
                self.store(p, T.DataTree.from_items([r[:MAX_TEXT] for r in rows]))
        elif name == "Value List" and con.all("ListItem"):
            n, out = self.node("input.value_list", x, y, nick), "value"
            rows = con.all("ListItem")
            n["settings"] = {"items": [{"name": str(r.get("Name") or ""), "value": literal(r.get("Expression"))} for r in rows], "selected": next((i for i, r in enumerate(rows) if r.get("Selected")), 0)}
        elif name in HOLDERS:
            kind = HOLDERS[name]
            n, out = self.node("param." + kind, x, y, nick), "value"
            p = self.take(side, n, "value")
            p.pop("mods", None)
            if name == "Colour Swatch" and con.get("SwatchColor"):
                self.store(p, T.DataTree.from_item(colour(con.get("SwatchColor"))), "colour")
        else:
            n, out = self.node(slug(name), x, y, nick, type_name=name, guid=type_guid, library="Grasshopper"), "Value"
            self.take(side, n, "Value", access="tree")
            keep(n, con)
            self.kept[name] = self.kept.get(name, 0) + 1
        self.out_of[guid] = self.port(n, "out", out, mods=side.mods)["id"]

    def equal(self, name, con, ins, outs, nick, x, y):
        used = lambda s: s.id in self.wired
        busy = [s for s in ins if s.sources or stored_tree(s.chunk) != (None, False)]
        if any(s.script for s in ins + outs):
            return False
        if name in CHAINS and (len(ins) > 2 or name == "Merge"):
            return self.chain(CHAINS[name], [s for s in ins if s in busy], outs, nick, x, y)
        make = getattr(self, "do_" + re.sub(r"\W", "_", name.lower()), None)
        if make is not None:
            return make(con, ins, outs, nick, x, y)
        row = ROWS.get(name)
        if row is None:
            return False
        type_id, a, b = row
        want_in, want_out = a.split(), b.split()
        if len(ins) > len(want_in) or any(used(s) and (i >= len(want_out) or want_out[i] == "-") for i, s in enumerate(outs)):
            return False
        for i, s in enumerate(ins):
            w = want_in[i]
            if w[0] == "~" and (s.sources or not neutral(s, w[1:])):
                return False
            if w == "*" and s.sources:
                return False
        if type_id == "curve.rectangle" and not self.spans(ins[1:3]):
            return False
        n = self.node(type_id, x, y, nick)
        for i, s in enumerate(ins):
            if want_in[i][0] not in "~*":
                self.take(s, n, want_in[i])
        for i, s in enumerate(outs):
            if i < len(want_out) and want_out[i] != "-":
                self.give(s, n, want_out[i])
        return True

    def spans(self, rows):
        """Sizes given as an interval from zero become the number they end at."""
        from app.graph import tree as T
        from app.graph import values as V

        for s in rows:
            tree, lost = stored_tree(s.chunk)
            if s.sources or tree is None:
                if lost:
                    return False
                continue
            if any(not isinstance(v, (int, float)) and not (isinstance(v, V.Domain) and v.t0 == 0) for _p, items in tree.items() for v in items):
                return False
            flat = [(p, [v.t1 if isinstance(v, V.Domain) else v for v in items]) for p, items in tree.items()]
            data = s.chunk.child("PersistentData")
            for (_p, items), b in zip(flat, data.all("Branch")):
                for v, it in zip(items, b.all("Item")):
                    it.items = {"number": {-1: float(v)}}
            assert isinstance(tree, T.DataTree)
        return True

    def chain(self, row, ins, outs, nick, x, y):
        """Components that take any number of inputs, as a row of nodes."""
        type_id, a, b = row
        names = a.split()
        rows, last, step = list(ins), None, 0
        while rows or last is None:
            n = self.node(type_id, x + 60 * step, y, nick if step == 0 else "")
            free = list(names)
            if last is not None:
                p = self.port(n, "in", free.pop(0))
                self.wires.append((last, p["id"]))
            while free and rows:
                self.take(rows.pop(0), n, free.pop(0))
            last = self.port(n, "out", b)["id"]
            step += 1
        p = next(p for p in self.nodes[-1]["ports"]["out"] if p["id"] == last)
        if outs[0].mods:
            p["mods"] = outs[0].mods
        self.out_of[outs[0].id] = last
        return True

    def link(self, a, out, b, into):
        self.wires.append((self.port(a, "out", out)["id"], self.port(b, "in", into)["id"]))

    def moved(self, kind, port, amount, geometry, outs, nick, x, y):
        t = self.node(kind, x - 40, y + 40)
        g = self.node("transform.apply_to", x + 40, y, nick)
        self.take(amount, t, port)
        self.take(geometry, g, "geometry")
        self.link(t, "transform", g, "transform")
        self.give(outs[0], g, "geometry")
        if len(outs) > 1:
            self.give(outs[1], g, "transform")
        return t

    def do_move(self, con, ins, outs, nick, x, y):
        if len(ins) != 2:
            return False
        self.moved("xform.translation", "vector", ins[1], ins[0], outs, nick, x, y)
        return True

    def do_mirror(self, con, ins, outs, nick, x, y):
        if len(ins) != 2:
            return False
        self.moved("xform.mirror", "plane", ins[1], ins[0], outs, nick, x, y)
        return True

    def do_scale(self, con, ins, outs, nick, x, y):
        if len(ins) != 3:
            return False
        t = self.moved("xform.scale", "factor", ins[2], ins[0], outs, nick, x, y)
        self.take(ins[1], t, "centre")
        return True

    def do_rotate(self, con, ins, outs, nick, x, y):
        if len(ins) != 3 or ins[1].chunk.get("UseDegrees"):
            return False
        t = self.moved("xform.rotation", "angle", ins[1], ins[0], outs, nick, x, y)
        p = self.node("vector.plane_parts", x - 120, y + 60)
        self.take(ins[2], p, "plane")
        self.link(p, "z", t, "axis")
        self.link(p, "origin", t, "centre")
        return True

    def do_end_points(self, con, ins, outs, nick, x, y):
        from app.graph import tree as T

        if len(ins) != 1 or len(outs) != 2:
            return False
        for s, t, dy in zip(outs, (0.0, 1.0), (0, 30)):
            n = self.node("curve.evaluate", x, y + dy, nick)
            self.take(ins[0], n, "curve")
            self.store(self.port(n, "in", "t"), T.DataTree.from_item(t), "number")
            self.give(s, n, "point")
        return True

    def do_box_2pt(self, con, ins, outs, nick, x, y):
        """A box between two corners in the world's directions: the smallest corner and the three sizes."""
        if len(ins) != 3 or ins[2].sources:
            return False
        tree, lost = stored_tree(ins[2].chunk)
        flat = [v for _p, items in tree.items() for v in items] if tree is not None else []
        if lost or any((v.x.x, v.y.y) != (1.0, 1.0) for v in flat):
            return False
        a, b = (self.node("vector.point_parts", x - 240, y + dy) for dy in (0, 60))
        self.take(ins[0], a, "point")
        self.take(ins[1], b, "point")
        corner, plane = self.node("vector.point", x - 80, y), self.node("vector.plane_xy", x - 40, y)
        box = self.node("brep.box", x, y, nick)
        for i, c in enumerate("xyz"):
            low, size, plain = (self.node(k, x - 160 + dx, y + 30 * i) for k, dx in (("math.min", 0), ("math.subtract", 0), ("math.abs", 40)))
            for n in (low, size):
                self.link(a, c, n, "a")
                self.link(b, c, n, "b")
            self.link(size, "result", plain, "value")
            self.link(low, "result", corner, c)
            self.link(plain, "result", box, c)
        self.link(corner, "point", plane, "origin")
        self.link(plane, "plane", box, "plane")
        self.give(outs[0], box, "box")
        return True

    def do_expression(self, con, ins, outs, nick, x, y):
        text = con.get("Expression")
        return self.formula(text, ins, outs, nick, x, y) if isinstance(text, str) else False

    def do_evaluate(self, con, ins, outs, nick, x, y):
        if not ins:
            return False
        if ins[0].sources:
            text = self.texts.get(ins[0].sources[0]) if len(ins[0].sources) == 1 else None
        else:
            tree, _lost = stored_tree(ins[0].chunk)
            text = next((v for _p, items in tree.items() for v in items), None) if tree is not None else None
        return self.formula(text, ins[1:], outs, nick, x, y, ins[0]) if isinstance(text, str) else False

    def formula(self, text, ins, outs, nick, x, y, source=None):
        from app.graph import tree as T

        if len(ins) > 4 or not re.fullmatch(r"[\w\s+\-*/^().,]*", text, re.A):
            return False
        names = {s.nick.lower(): "xyzw"[i] for i, s in enumerate(ins)}
        words = {w.lower() for w in re.findall(r"[A-Za-z_]\w*", text)}
        if words - set(names) - PLAIN_WORDS:
            return False
        plain = text
        text = re.sub(r"[A-Za-z_]\w*", lambda m: names.get(m.group().lower(), m.group().lower()), text)
        n = self.node("math.expression", x, y, nick)
        for i, s in enumerate(ins):
            self.take(s, n, "xyzw"[i])
        if source is not None and source.sources and text == plain:
            self.take(source, n, "expression")
        else:
            self.store(self.port(n, "in", "expression"), T.DataTree.from_item(text.strip()), "text")
        self.give(outs[-1], n, "result")
        return True

    def placeholder(self, name, con, ins, outs, guid, nick, x, y):
        n = self.node(slug(name), x, y, nick, type_name=name, guid=guid, library="Grasshopper")
        for side, rows in (("in", ins), ("out", outs)):
            seen = set()
            for s in rows:
                label = s.name or s.nick or "Port"
                k, base = 2, label
                while label in seen:
                    label, k = "%s %d" % (base, k), k + 1
                seen.add(label)
                if side == "in":
                    self.take(s, n, label, access=s.access)
                else:
                    self.give(s, n, label)
        keep(n, con)
        self.kept[name] = self.kept.get(name, 0) + 1

    def finish(self, name):
        rows, lost = [], 0
        for i, (a, b) in enumerate(self.wires):
            rows.append({"id": "w%d" % (len(rows) + 1), "from": a, "to": b, "order": i})
        for src, dst in self.into:
            a = self.out_of.get(src)
            if a is None:
                lost += 1
                continue
            rows.append({"id": "w%d" % (len(rows) + 1), "from": a, "to": dst, "order": len(rows)})
        if lost:
            self.report.drop("wire that leads to nothing in the file", lost)
        self.vectors(rows)
        groups = []
        for g in self.groups:
            members = [i for k in g.pop("of") for i in self.of.get(k, [])]
            if members:
                groups.append({**g, "members": members})
        return {"format": "formcad.graph", "name": name, "nodes": self.nodes, "wires": rows, "groups": groups, "notes": self.notes}


    def vectors(self, wires):
        """Sums of points and vectors use the vector nodes: the other program has one component for both."""
        from app.graph import registry

        swap = {"math.add": "vector.add", "math.subtract": "vector.subtract", "math.multiply": "vector.multiply", "math.negate": "vector.negate"}
        node_of = {p["id"]: (n, p) for n in self.nodes for s in ("in", "out") for p in n["ports"][s]}
        feeds = {}
        for w in wires:
            feeds.setdefault(w["to"], []).append(w["from"])

        def kind(pid, depth=0):
            n, p = node_of[pid]
            t = registry.get(n["type"])
            if t is None:
                return ""
            if n["type"] in ("param.any", "io.output", "list.item", "tree.merge", "tree.graft", "list.dispatch") and depth < 12:
                return next((k for q in n["ports"]["in"] for f in feeds.get(q["id"], []) for k in [kind(f, depth + 1)] if k), "")
            return next((d.kind for d in t.outputs if d.name == p["name"]), "")

        for _ in range(12):
            changed = False
            for n in self.nodes:
                if n["type"] not in swap:
                    continue
                into = [(p, [kind(f) for f in feeds.get(p["id"], [])]) for p in n["ports"]["in"]]
                if not any(k in ("point", "vector") for _p, ks in into for k in ks):
                    continue
                first = n["type"] == "math.multiply" and any(k in ("point", "vector") for k in into[0][1])
                n["type"] = swap[n["type"]]
                for i, (p, _k) in enumerate(into):
                    if n["type"] == "vector.multiply":
                        p["name"] = "vector" if (i == 0) == first else "factor"
                    elif n["type"] == "vector.negate":
                        p["name"] = "vector"
                for p in n["ports"]["out"]:
                    p["name"] = "vector"
                changed = True
            if not changed:
                break


def neutral(side, want):
    tree, lost = stored_tree(side.chunk)
    if lost:
        return False
    rows = [v for _p, items in tree.items() for v in items] if tree is not None else []
    return all(str(v) == want or (want == "0" and v in (0, 0.0, False)) for v in rows)


def literal(text):
    s = str(text or "").strip()
    if len(s) > 1 and s[0] == s[-1] == '"':
        return s[1:-1]
    if s.lower() in ("true", "false"):
        return s.lower() == "true"
    try:
        return int(s)
    except ValueError:
        try:
            return float(s)
        except ValueError:
            return s


def hexed(c):
    return "#%02x%02x%02x" % tuple(min(255, max(0, int(v))) for v in c[1:4]) if c else "#8a8f98"


def slug(name):
    return "gh.%s" % (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "component")


def keep(n, con):
    """Text a component carries, scripts above all, is kept to read. FormCAD never runs it."""
    kept = {k: str(next(iter(v.values())))[:MAX_TEXT] for k, v in con.items.items() if k in ("CodeInput", "ScriptSource", "AdditionalSource", "UsingCode", "Script", "Code", "Expression", "HopsEndpoint", "RemoteDefinitionLocation") and isinstance(next(iter(v.values())), str)}
    for c in con.chunks:
        if c.name in ("Script", "ScriptSource"):
            kept.update({k: str(next(iter(v.values())))[:MAX_TEXT] for k, v in c.items.items() if isinstance(next(iter(v.values())), str) and k in ("Text", "ScriptSource", "Code")})
    if kept:
        n["settings"]["text"] = kept


def definition(path, report):
    root = archive.load(path)
    doc = root.child("Definition")
    objects = doc.child("DefinitionObjects") if doc is not None else None
    if objects is None:
        raise InterchangeError("The file holds no Grasshopper definition.", "empty")
    rows = objects.all("Object")
    if len(rows) > MAX_NODES:
        raise InterchangeError("The definition has %d objects; at most %d are read." % (len(rows), MAX_NODES), "toobig")
    b = Builder(report)

    def gather(c, depth=0):
        for v in (c.items.get("Source") or {}).values():
            b.wired.add(v)
        if depth < 8:
            for k in c.chunks:
                gather(k, depth + 1)

    for o in rows:
        gather(o)
        con = o.child("Container")
        if con is not None and con.child("PanelProperties") is not None and not con.items.get("Source") and isinstance(con.get("UserText"), str):
            b.texts[con.get("InstanceGuid")] = con.get("UserText")
        elif con is not None and con.child("PersistentData") is not None and not con.items.get("Source"):
            tree, _lost = stored_tree(con)
            held = [v for _p, items in tree.items() for v in items] if tree is not None else []
            if len(held) == 1 and isinstance(held[0], str):
                b.texts[con.get("InstanceGuid")] = held[0]
    for o in rows:
        b.object(o)
    head = doc.child("DefinitionProperties")
    name = os.path.splitext(os.path.basename(path))[0]
    out = b.finish(name)
    if head is not None and isinstance(head.get("Description"), str) and head.get("Description"):
        out["meta"] = {"description": head.get("Description")[:2000]}
    return out, b, len(rows)


def drawing(path, report, target=None, options=None):
    from app.doc.model import Drawing
    from app.graph import model, registry, store

    registry.ensure_loaded()
    defn, b, total = definition(path, report)
    d = Drawing(True if target is None else target.metric)
    if target is not None:
        d.header["INSUNITS"] = target.header.get("INSUNITS", 4)
    try:
        rec = store.create(d, defn["name"], defn)
    except (model.GraphError, store.StoreError, ValueError) as err:
        raise InterchangeError("The definition cannot be kept as a graph: %s" % err, "damaged")
    nodes = rec["definition"]["nodes"]
    away = sum(b.kept.values())
    report.note('"%s" is a graph now, with %d nodes, %d wires, %d groups and %d notes. Open the Graph window to see it.' % (rec["label"], len(nodes), len(rec["definition"]["wires"]), len(rec["definition"]["groups"]), len(b.notes)))
    if away:
        names = sorted(b.kept.items(), key=lambda kv: (-kv[1], kv[0]))
        report.warn("%d component%s no equal in FormCAD and stay%s as placeholders with their wires: %s%s." % (away, " has" if away == 1 else "s have", "s" if away == 1 else "", ", ".join("%s%s" % (k, " (%d)" % v if v > 1 else "") for k, v in names[:12]), " and %d more kinds" % (len(names) - 12) if len(names) > 12 else ""))
    if any(n["settings"].get("text") for n in b.nodes):
        report.note("Scripts inside components are kept as text to read. FormCAD does not run them.")
    report.count("nodes", len(nodes))
    report.count("wires", len(rec["definition"]["wires"]))
    report.count("placeholders", away)
    report.extra["graph"] = {"id": rec["id"], "nodes": len(nodes), "placeholders": b.kept}
    return d
