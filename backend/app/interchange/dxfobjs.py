import io
import re

from app.interchange import dwgkept

KEY = "objects"
LINK = "dxfobj"
LINK_ATTRS = ("material_handle", "visualstyle_handle", "visual_style_handle", "sun_handle", "history_handle", "background_handle", "shade_plot_handle", "underlay_def_handle")
OWNED = ("xdict", "sun_handle", "history_handle")
SKIP_NOD = {"EZDXF_META", "FORMCAD_DATA", "ACAD_LAYOUT", "ACAD_IMAGE_DICT", "ACAD_PDFDEFINITIONS"}
FILTERED = {"ACAD_MLINESTYLE": "mlinestyles", "ACAD_MLEADERSTYLE": "mleaderstyles"}
REPLACE = {"MATERIAL", "VISUALSTYLE", "MLEADERSTYLE", "TABLESTYLE", "SCALE"}
DICTS = {"DICTIONARY", "ACDBDICTIONARYWDFLT"}
TABLES = (("layers", "layers"), ("linetypes", "linetypes"), ("styles", "styles"), ("dimstyles", "dimstyles"), ("views", "views"), ("ucs", "ucs"), ("appids", "appids"), ("vports", "viewports"), ("block_records", "block_records"))
HEADER_HANDLES = ("$CMATERIAL", "$INTERFEREOBJVS", "$INTERFEREVPVS", "$DRAGVS")
SUBCLASS = re.compile(r"\n *100\r?\n")
SECTION = re.compile(rb"(^|\n)[ \t]*0\r?\n[ \t]*SECTION\r?\n[ \t]*2\r?\n[ \t]*OBJECTS\r?\n")


def is_ptr(c: int) -> bool:
    return 320 <= c <= 369 or 390 <= c <= 399 or c in (480, 481)


def parse(text: str) -> list:
    lines = text.split("\n")
    return [(int(lines[i]), lines[i + 1][:-1] if lines[i + 1].endswith("\r") else lines[i + 1]) for i in range(0, len(lines) - 1, 2)]


def join(pairs) -> str:
    return "\n".join("%d\n%s" % (c, v) for c, v in pairs)


def _hx(v) -> str:
    s = str(v if v is not None else "").strip().upper()
    return s if s and s != "0" else ""


def _head(pairs):
    h = own = ""
    app = False
    for c, v in pairs[1:]:
        if c == 102:
            app = v.startswith("{")
        elif c == 5 and not h:
            h = _hx(v)
        elif c == 330 and not app and not own:
            own = _hx(v) or "0"
        elif c == 100:
            break
    return h, own


def _esc(v: str) -> str:
    return "".join("^ " if ch == "^" else ("^" + chr(ord(ch) + 64) if ch < " " else ch) for ch in v)


def _collect(o, ver: str) -> list:
    from ezdxf.lldxf.tagwriter import TagCollector

    tc = TagCollector(dxfversion=ver)
    o.export_dxf(tc)
    out = []
    for t in tc.tags:
        v = t.value
        if hasattr(v, "x") or isinstance(v, (tuple, list)):
            out.extend((t.code + 10 * i, repr(float(x))) for i, x in enumerate(v))
        elif isinstance(v, (bytes, bytearray)):
            out.append((t.code, bytes(v).hex().upper()))
        elif isinstance(v, float):
            out.append((t.code, repr(v)))
        else:
            out.append((t.code, _esc(str(v))))
    return out


def _raw(path: str, encoding: str) -> dict:
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return {}
    if data.startswith(b"AutoCAD Binary DXF"):
        return {}
    m, at = None, data.rfind(b"OBJECTS")
    while at >= 0:
        m = SECTION.search(data, max(0, at - 64), at + 16)
        at = data.rfind(b"OBJECTS", 0, at) if m is None else -1
    if not m:
        return {}
    end = re.compile(rb"\n[ \t]*0\r?\n[ \t]*ENDSEC\r?\n").search(data, m.end())
    chunk = data[m.end():end.start() + 1 if end else len(data)]
    try:
        text = chunk.decode(encoding or "utf8", errors="replace")
    except LookupError:
        text = chunk.decode("cp1252", errors="replace")
    lines = text.split("\n")
    n = len(lines) // 2
    starts = [i for i in range(n) if lines[2 * i].strip() == "0"] + [n]
    out = {}
    for a, b in zip(starts, starts[1:]):
        if b - a < 2 or lines[2 * a + 2].strip() != "5":
            continue
        out[_hx(lines[2 * a + 3])] = "\n".join(lines[2 * a:2 * b])
    return out


def capture(doc, path: str = "") -> dict | None:
    if doc.dxfversion < "AC1015":
        return None
    raw = _raw(path, "utf8" if doc.dxfversion >= "AC1021" else getattr(doc, "encoding", "cp1252")) if path else {}
    items = {}
    for o in doc.objects:
        try:
            h = _hx(o.dxf.handle)
            text = raw.get(h) or join(_collect(o, doc.dxfversion))
            cut = SUBCLASS.search(text)
            pairs = parse(text[:cut.start()] if cut else text)
        except Exception:
            continue
        if not h or len(pairs) < 2:
            continue
        _h, own = _head(pairs)
        items[h] = [str(pairs[0][1]).strip().upper(), own or "0", text]
    if not items:
        return None
    st = {"v": 1, "ver": doc.dxfversion, "root": _hx(doc.rootdict.dxf.handle), "items": items, "classes": [], "owners": {}}
    try:
        for c in doc.classes.classes.values():
            x = c.dxf
            st["classes"].append([str(x.name), str(x.cpp_class_name), str(x.app_name), int(x.get("flags", 0)), int(x.get("was_a_proxy", 0)), int(x.get("is_an_entity", 0))])
    except Exception:
        pass
    owners = st["owners"]
    for key, attr in TABLES:
        try:
            tbl = getattr(doc, attr)
        except Exception:
            continue
        recs = {}
        for e in tbl:
            name = str(e.dxf.get("name", "") or "").upper()
            if not name or name in recs:
                continue
            rec = {"h": _hx(e.dxf.handle), "n": str(e.dxf.name)}
            rec.update(links(e, items))
            recs[name] = rec
        owners[key] = recs
        try:
            head = tbl.head
            rec = {"h": _hx(head.dxf.handle)}
            rec.update(links(head, items))
            owners.setdefault("heads", {})[key] = rec
        except Exception:
            pass
    lays = {}
    for lay in doc.layouts:
        try:
            obj = lay.dxf_layout
            rec = {"h": _hx(obj.dxf.handle), "br": _hx(lay.layout_key)}
            rec.update(links(obj, items))
            lays[str(lay.name).upper()] = rec
        except Exception:
            continue
    owners["layouts"] = lays
    return st


def links(e, items: dict) -> dict:
    out = {}
    try:
        if e.has_extension_dict:
            xd = e.extension_dict._xdict
            h = _hx(xd if isinstance(xd, str) else xd.dxf.handle)
            if h in items:
                out["xdict"] = h
    except Exception:
        pass
    ns = vars(e.dxf)
    try:
        rs = [x for x in (_hx(r) for r in e.get_reactors()) if x in items] if e.reactors is not None else []
    except Exception:
        rs = []
    if rs:
        out["reactors"] = rs
        out["of"] = _hx(ns.get("handle"))
    for a in LINK_ATTRS:
        v = ns.get(a)
        if v is not None:
            h = _hx(v)
            if h in items:
                out[a] = h
    return out


def _key(odict, name: str):
    if name in odict:
        return name
    up = name.upper()
    return next((k for k in odict.keys() if str(k).upper() == up), None)


def max_handle(st) -> int:
    if not isinstance(st, dict):
        return 0
    top = 0
    for h in st.get("items", {}):
        try:
            top = max(top, int(h, 16))
        except ValueError:
            continue
    return top


class Merge:
    def __init__(self, writer, st: dict):
        self.w = writer
        self.doc = writer.doc
        self.db = writer.doc.entitydb
        self.st = st
        self.items = st.get("items") or {}
        self.M = {}
        self.keep = {}
        self.roots = {}
        self.adds = []
        self.replaced = {}
        self.clones = []
        self.resolved = {}
        self.loaded = []
        self.kids = {}
        for h, it in self.items.items():
            self.kids.setdefault(it[1], []).append(h)
        self.dropped = 0
        self.pairs = []
        self.owned_targets = []

    def run(self, linked: list) -> None:
        self.appids()
        self.managed()
        self.nod()
        self.owner_links()
        self.entity_links(linked)
        self.adopt()
        self.histories()
        self.assign()
        self.emit()
        self.apply(linked)
        self.classes()
        self.header()
        n = len(self.keep) + sum(len(c[0]) for c in self.clones)
        self.dropped = len(self.items) - len(self.keep)
        if n:
            self.w.r.note("%d non-graphical objects of the source drawing were kept." % n)

    def lookup(self, key: str, name: str):
        doc = self.doc
        try:
            if key == "block_records":
                return doc.block_records.get(name)
            if key == "vports":
                got = doc.viewports.get(name)
                return got[0] if isinstance(got, list) and got else got
            tbl = getattr(doc, dict(TABLES)[key])
            return tbl.get(name) if name in tbl else None
        except Exception:
            return None

    def appids(self) -> None:
        doc = self.doc
        for name, rec in ((self.st.get("owners") or {}).get("appids") or {}).items():
            if (rec.get("xdict") or self.kids.get(rec.get("h", ""))) and name not in doc.appids:
                try:
                    doc.appids.new(rec.get("n") or name)
                except Exception:
                    continue

    def histories(self) -> None:
        for h, it in self.items.items():
            if it[0] != "ACSH_HISTORY_CLASS" or h in self.keep:
                continue
            ent = self.db.get(it[1])
            if ent is None or ent.dxftype() != "3DSOLID":
                continue
            if self.claim(h, it[1]):
                self.owned_targets.append((ent, {"history_handle": h}))
                self.resolved[(id(ent), "history_handle")] = ("id", h)

    def managed(self) -> None:
        doc = self.doc
        root = self.st.get("root")
        if root:
            self.M[root] = _hx(doc.rootdict.dxf.handle)
        owners = self.st.get("owners") or {}
        for key, _a in TABLES:
            for name, rec in (owners.get(key) or {}).items():
                out = self.lookup(key, name)
                if out is not None and rec.get("h"):
                    self.M[rec["h"]] = _hx(out.dxf.handle)
        for key, rec in (owners.get("heads") or {}).items():
            try:
                head = getattr(doc, dict(TABLES)[key]).head
                self.M[rec["h"]] = _hx(head.dxf.handle)
            except Exception:
                continue
        for name, rec in (owners.get("layouts") or {}).items():
            lay = self.layout(name)
            if lay is None:
                continue
            self.M[rec["h"]] = _hx(lay.dxf_layout.dxf.handle)
            if rec.get("br"):
                self.M[rec["br"]] = _hx(lay.layout_key)

    def layout(self, name: str):
        for lay in self.doc.layouts:
            if str(lay.name).upper() == name:
                return lay
        return None

    def entries(self, h: str) -> list:
        it = self.items.get(h)
        if it is None or it[0] not in DICTS:
            return []
        out = []
        pairs = parse(it[2])
        sub = False
        name = None
        for c, v in pairs:
            if c == 100 and v.strip() == "AcDbDictionary":
                sub = True
            elif sub and c == 3:
                name = v
            elif sub and c in (350, 360) and name is not None:
                out.append((name, _hx(v)))
                name = None
        return out

    def subtree(self, h: str) -> list:
        out, seen, todo = [], set(), [h]
        while todo:
            x = todo.pop()
            if x in seen or x not in self.items:
                continue
            seen.add(x)
            out.append(x)
            todo.extend(reversed(self.kids.get(x, ())))
        return out

    def claim(self, h: str, owner: str, add_to=None) -> bool:
        if h not in self.items or h in self.keep:
            return False
        for x in self.subtree(h):
            if x not in self.keep:
                self.keep[x] = True
        self.roots[h] = owner
        if add_to is not None:
            self.adds.append((add_to[0], add_to[1], h))
        return True

    def xdict_of(self, h: str) -> str:
        it = self.items.get(h)
        if it is None:
            return ""
        app = False
        for c, v in parse(it[2]):
            if c == 102:
                app = v.strip().upper() == "{ACAD_XDICTIONARY"
            elif c == 360 and app:
                return _hx(v)
            elif c == 100:
                break
        return ""

    def pair(self, s: str, o) -> None:
        self.pairs.append((s, o))

    def adopt(self) -> None:
        for s, o in self.pairs:
            try:
                oh = _hx(o.dxf.handle)
            except Exception:
                continue
            inside = {c for _n, c in self.entries(s)}
            x = self.xdict_of(s)
            if not x or x in inside or x in self.keep or x not in self.kids.get(s, ()):
                continue
            if o.extension_dict is None and self.claim(x, oh):
                self.owned_targets.append((o, {"xdict": x}))
                self.resolved[(id(o), "xdict")] = ("id", x)

    def nod(self) -> None:
        doc = self.doc
        root = doc.rootdict
        self.pair(self.st.get("root", ""), root)
        for name, s in self.entries(self.st.get("root", "")):
            if not s:
                continue
            key = _key(root, name)
            o = root.get(key) if key is not None else None
            if name.upper() in SKIP_NOD:
                if o is not None and hasattr(o, "dxf"):
                    self.M[s] = _hx(o.dxf.handle)
                    if name.upper() not in ("EZDXF_META", "FORMCAD_DATA"):
                        self.pair(s, o)
                continue
            if o is None:
                self.claim(s, _hx(root.dxf.handle), (root, name))
                continue
            if not hasattr(o, "dxf"):
                continue
            self.M[s] = _hx(o.dxf.handle)
            self.pair(s, o)
            if self.items.get(s, ["", ""])[0] in DICTS and o.dxftype() in DICTS:
                self.merge(s, o, FILTERED.get(name.upper()))

    def merge(self, s: str, odict, filt) -> None:
        allowed = None
        if filt and filt in self.w.d.tables and len(self.w.d.tables[filt]):
            allowed = {str(r["name"]).upper() for r in self.w.d.tables[filt].values()}
        gone = set(self.st.get("groups") or ()) if odict is self.doc.groups.object_dict else ()
        for name, c in self.entries(s):
            if not c or c not in self.items:
                continue
            if name.upper() in gone and _key(odict, name) is None:
                continue
            if allowed is not None and name.upper() not in allowed:
                continue
            key = _key(odict, name)
            oc = odict.get(key) if key is not None else None
            if oc is None or not hasattr(oc, "dxf"):
                self.claim(c, _hx(odict.dxf.handle), (odict, name))
                continue
            och = _hx(oc.dxf.handle)
            self.M[c] = och
            if self.items[c][0] in REPLACE and oc.dxftype() == self.items[c][0] and "\nformCAD" not in self.items[c][2]:
                if self.claim(c, _hx(odict.dxf.handle), (odict, key)):
                    self.replaced[c] = oc
            else:
                self.pair(c, oc)

    def owner_links(self) -> None:
        owners = self.st.get("owners") or {}
        for key, _a in TABLES:
            for name, rec in (owners.get(key) or {}).items():
                out = self.lookup(key, name)
                if out is not None:
                    self.owned_targets.append((out, rec))
        for key, rec in (owners.get("heads") or {}).items():
            try:
                self.owned_targets.append((getattr(self.doc, dict(TABLES)[key]).head, rec))
            except Exception:
                continue
        for name, rec in (owners.get("layouts") or {}).items():
            lay = self.layout(name)
            if lay is not None:
                self.owned_targets.append((lay.dxf_layout, rec))
        for out, rec in self.owned_targets:
            oh = _hx(out.dxf.handle)
            for a in OWNED:
                t = rec.get(a)
                if t and self.claim(t, oh):
                    self.resolved[(id(out), a)] = ("id", t)
            for k in self.kids.get(rec.get("h", ""), ()):
                self.claim(k, oh)

    def entity_links(self, linked: list) -> None:
        later = []
        for ent, e in linked:
            lk = e.extra.get(LINK) or {}
            eh = _hx(ent.dxf.handle)
            for a in OWNED:
                t = lk.get(a)
                if not t or t not in self.items:
                    continue
                if self.items[t][1] == eh and self.claim(t, eh):
                    self.resolved[(id(ent), a)] = ("id", t)
                else:
                    later.append((ent, a, t, eh))
        for ent, a, t, eh in later:
            if self.claim(t, eh):
                self.resolved[(id(ent), a)] = ("id", t)
                continue
            sub = self.subtree(t)
            self.clones.append((sub, t, eh, self.items[t][1]))
            self.resolved[(id(ent), a)] = ("clone", len(self.clones) - 1)

    def assign(self) -> None:
        db = self.db
        for h in self.keep:
            if h in self.replaced:
                self.M[h] = _hx(self.replaced[h].dxf.handle)
            elif h in db:
                self.M[h] = _hx(db.next_handle())
            else:
                self.M[h] = h
        self.cmaps = []
        for sub, t, eh, src_owner in self.clones:
            local = {x: _hx(db.next_handle()) for x in sub}
            if src_owner and src_owner != "0":
                local.setdefault(src_owner, eh)
            self.cmaps.append(local)

    def mapf(self, v: str, local=None):
        h = _hx(v)
        if not h:
            return "0"
        if local and h in local:
            return local[h]
        if h in self.M:
            return self.M[h]
        if h in self.items:
            return None
        if h in self.db:
            return h
        return None

    def rewrite(self, h: str, local=None, owner=None) -> list:
        typ, _own, text = self.items[h]
        pairs = parse(text)
        out = []
        app = None
        start = 0
        drop_group = False
        own_done = self_done = False
        sub_seen = False
        skip_next5 = False
        for c, v in pairs:
            if c == 102:
                if v.startswith("{"):
                    app, start, drop_group = v.strip().upper(), len(out), False
                    out.append((c, v))
                else:
                    if drop_group:
                        del out[start:]
                    else:
                        out.append((c, v))
                    app = None
                continue
            if c == 100:
                sub_seen = True
            if c == 5 and not self_done:
                self_done = True
                out.append((5, (local or {}).get(h) or self.M.get(h, h)))
                continue
            if c == 5 and skip_next5:
                skip_next5 = False
                continue
            if c == 330 and app is None and not own_done and not sub_seen:
                own_done = True
                if owner is not None:
                    out.append((330, owner))
                else:
                    m = self.mapf(v, local)
                    out.append((330, m or "0"))
                continue
            if c == 1005:
                m = self.mapf(v, local)
                out.append((c, m if m else v))
                continue
            if not is_ptr(c):
                out.append((c, v))
                continue
            m = self.mapf(v, local)
            if m is not None:
                out.append((c, m))
                continue
            if app == "{ACAD_REACTORS":
                continue
            if app == "{ACAD_XDICTIONARY":
                drop_group = True
                continue
            if typ in DICTS and c in (350, 360) and out and out[-1][0] == 3:
                out.pop()
                continue
            if typ == "GROUP" and c == 340:
                continue
            if typ == "SORTENTSTABLE" and c == 331:
                skip_next5 = True
                continue
            out.append((c, "0"))
        return out

    def load(self, pairs, typ: str):
        from ezdxf.entities import factory
        from ezdxf.entities.dxfentity import DXFTagStorage
        from ezdxf.lldxf.extendedtags import ExtendedTags
        from ezdxf.lldxf.tagger import ascii_tags_loader, tag_compiler
        from ezdxf.lldxf.tags import Tags

        if typ not in DICTS and not any(c >= 1000 for c, _v in pairs):
            from ezdxf.lldxf.types import DXFTag

            tags = Tags(DXFTag(c, v) for c, v in pairs)
        else:
            text = "".join("%d\n%s\n" % (c, v) for c, v in pairs) + "0\nEOF\n"
            tags = Tags(tag_compiler(iter(ascii_tags_loader(io.StringIO(text)))))
            if tags and tags[-1] == (0, "EOF"):
                del tags[-1]
        xt = ExtendedTags(tags)
        if typ in DICTS:
            o = factory.load(xt, self.doc)
        else:
            o = DXFTagStorage.load(xt, self.doc)
        self.db.add(o)
        self.doc.objects.add_object(o)
        self.loaded.append(o)
        return o

    def emit(self) -> None:
        made = {}
        for h, oc in self.replaced.items():
            try:
                self.doc.objects.delete_entity(oc)
            except Exception:
                pass
        for h in self.items:
            if h not in self.keep:
                continue
            try:
                o = self.load(self.rewrite(h, None, self.roots.get(h)), self.items[h][0])
            except Exception as err:
                self.w.r.warn("A kept %s object could not be written: %s" % (self.items[h][0], err))
                continue
            made[h] = o
        for odict, name, h in self.adds:
            o = made.get(h)
            if o is not None:
                try:
                    odict.add(name, o)
                except Exception:
                    pass
        self.made = made
        for i, (sub, t, eh, _so) in enumerate(self.clones):
            local = self.cmaps[i]
            for x in sub:
                try:
                    self.load(self.rewrite(x, local, eh if x == t else None), self.items[x][0])
                except Exception as err:
                    self.w.r.warn("A copied %s object could not be written: %s" % (self.items[x][0], err))
        for o in self.loaded:
            try:
                fn = o.post_load_hook(self.doc)
                if callable(fn):
                    fn()
            except Exception:
                continue

    def target(self, ent, a: str, t: str):
        r = self.resolved.get((id(ent), a))
        if r is None:
            return self.mapf(t) if t in self.items and t in self.M else None
        if r[0] == "id":
            return self.M.get(r[1])
        return self.cmaps[r[1]].get(self.clones[r[1]][1])

    def put(self, ent, lk: dict) -> None:
        from ezdxf.entities.xdict import ExtensionDict

        t = lk.get("xdict")
        out = self.target(ent, "xdict", t) if t else None
        xd = self.db.get(out) if out else None
        try:
            if xd is not None and xd.dxftype() in DICTS:
                ent.extension_dict = ExtensionDict(xd)
            elif ent.extension_dict is not None:
                cur = ent.extension_dict._xdict
                ch = _hx(cur if isinstance(cur, str) else getattr(getattr(cur, "dxf", None), "handle", ""))
                if not ch or ch not in self.db:
                    ent.extension_dict = None
        except Exception:
            pass
        for a in LINK_ATTRS:
            t = lk.get(a)
            x = ent.dxf
            try:
                if not x.is_supported(a):
                    continue
                out = self.target(ent, a, t) if t else None
                if out and out in self.db:
                    x.set(a, out)
                elif x.hasattr(a) and _hx(x.get(a)) not in self.db:
                    x.discard(a)
            except Exception:
                continue
        if lk.get("reactors") and lk.get("of") == _hx(ent.dxf.handle):
            for t in lk["reactors"]:
                out = self.M.get(t)
                if out and out in self.db:
                    try:
                        ent.append_reactor_handle(out)
                    except Exception:
                        continue

    def apply(self, linked: list) -> None:
        for ent, e in linked:
            self.put(ent, e.extra.get(LINK) or {})
        for out, rec in getattr(self, "owned_targets", []):
            self.put(out, rec)

    def classes(self) -> None:
        add_classes(self.doc, self.st.get("classes") or ())

    def header(self) -> None:
        hd = self.doc.header
        for var in HEADER_HANDLES:
            try:
                if var not in hd:
                    continue
                v = _hx(hd[var])
                if not v or v in self.db:
                    continue
                m = self.M.get(v)
                if m and m in self.db:
                    hd[var] = m
            except Exception:
                continue


def add_classes(doc, rows=()) -> None:
    from ezdxf.entities.dxfclass import DXFClass
    from ezdxf.sections.classes import CLASS_DEFINITIONS

    from app.interchange.dwgcodec.fromdoc import CLASSES

    try:
        have = {str(c.dxf.name).upper() for c in doc.classes.classes.values()}
        used = set(doc.entitydb.dxf_types_in_use())
    except Exception:
        return
    known = {str(r[0]).upper(): r for r in rows}
    known[CARRY_TYPE] = CARRY_CLASS
    known[dwgkept.TYPE] = dwgkept.CLASS
    for name in sorted(used):
        if name in have:
            continue
        if name in CLASS_DEFINITIONS:
            try:
                doc.classes.add_class(name)
            except Exception:
                pass
            continue
        row = known.get(name)
        if row is None and name in CLASSES:
            cpp, app, flags, ent, _dv, _mt = CLASSES[name]
            row = [name, cpp, app, flags, 0, 1 if ent else 0]
        if row is None:
            continue
        try:
            cls = DXFClass.new(doc=doc)
            cls.update_dxf_attribs({"name": row[0], "cpp_class_name": row[1], "app_name": row[2], "flags": int(row[3]), "was_a_proxy": int(row[4]), "is_an_entity": int(row[5])})
            doc.classes.register(cls)
            have.add(name)
        except Exception:
            continue


CARRY = "AcDbFormcadRecord"
CARRY_TYPE = "FORMCAD_DWGRECORD"
CARRY_CLASS = [CARRY_TYPE, CARRY, "formCAD", 1153, 0, 0]
BASE_KEYS = {"type", "handle", "eed", "size_bits", "reactors", "xdic_missing", "owner", "reactor_handles", "xdic"}
PTR_OF = {2: 350, 3: 360, 4: 330, 5: 340}


def _is_ref(x) -> bool:
    return isinstance(x, dict) and "code" in x and "ref" in x and set(x) <= {"code", "ref", "n"} and isinstance(x["ref"], int)


def carriable(rec: dict) -> bool:
    return not rec.get("_entity") and not any(rec.get(k) for k in ("_raw", "_error", "_mtail", "_stail", "_htail"))


def pack(rec: dict, cpp: str, hx, ver: int = 0, name: str = "") -> list:
    import json

    refs = []

    def enc(x):
        if _is_ref(x):
            refs.append((PTR_OF.get(int(x["code"]), 340), hx(x)))
            return {"__h": len(refs) - 1, "code": int(x["code"])}
        if isinstance(x, dict):
            return {str(k): enc(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [enc(v) for v in x]
        if isinstance(x, (bytes, bytearray)):
            return {"__b": bytes(x).hex()}
        return x

    body = enc({k: v for k, v in rec.items() if k not in BASE_KEYS and not str(k).startswith("_")})
    text = json.dumps({"type": name, "cpp": cpp, "ver": int(ver), "rec": body}, separators=(",", ":")).replace("^", "\\u005e")
    tags = [(100, CARRY), (90, len(refs))]
    tags += [(1, text[i:i + 250]) for i in range(0, len(text), 250)] or [(1, "")]
    tags += [(c, h or "0") for c, h in refs]
    return tags


def unpack(o):
    import json

    subs = getattr(getattr(o, "xtags", None), "subclasses", None) or []
    sub = next((s for s in subs if len(s) and s[0].code == 100 and s[0].value == CARRY), None)
    if sub is None:
        return None
    text = "".join(str(t.value) for t in sub if t.code == 1)
    hs = [str(t.value) for t in sub if is_ptr(t.code)]
    data = json.loads(text)

    def dec(x):
        if isinstance(x, dict):
            if "__h" in x:
                i = int(x["__h"])
                return {"code": int(x.get("code", 4)), "ref": int(hs[i], 16) if i < len(hs) and hs[i] else 0}
            if "__b" in x and len(x) == 1:
                return bytes.fromhex(x["__b"])
            return {k: dec(v) for k, v in x.items()}
        if isinstance(x, list):
            return [dec(v) for v in x]
        return x

    return dec(data.get("rec") or {}), str(data.get("cpp") or ""), int(data.get("ver") or 0), str(data.get("type") or o.dxftype())


def strip(payload):
    if isinstance(payload, dict) and isinstance(payload.get(LINK), dict):
        return {k: v for k, v in payload.items() if k != LINK}
    return payload
