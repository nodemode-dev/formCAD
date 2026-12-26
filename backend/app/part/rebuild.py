import copy
import hashlib
import json
import re
import time

from app.doc.kinds.solidbody import SolidBody
from app.param import expr as X
from app.param import store as S
from app.param import units as U
from app.part import advice, batch, fits, lanes, losses, names, profile, registry, store
from app.part.registry import PartError, RefLost
from app.services import kernel
from app.solid import work
from app.solid.work import SolidError

FEATURE_ID = re.compile(r"F\d+(?=:)")


def deferred(name):
    held = "_" + name

    def read(self):
        return getattr(self.later.shape(), name) if self.later is not None else getattr(self, held)

    def write(self, value):
        self.later = None
        setattr(self, held, value)

    return property(read, write)


class Entry:
    wid = deferred("wid")
    faces = deferred("faces")
    edges = deferred("edges")
    summary = deferred("summary")
    adjacency = deferred("adjacency")

    def __init__(self):
        self.later = None
        self._wid = None
        self._faces = []
        self._edges = []
        self._summary = None
        self._adjacency = None
        self._tool = None
        self.seed = None
        self.hash = ""
        self.owns = False
        self.profile = None
        self.error = False
        self.message = ""
        self.warnings = []
        self.notes = []
        self.failed = {}
        self.ms = 0.0
        self.status = "ok"
        self.extras = []

    @property
    def tool(self):
        if self._tool is None and self.seed is not None:
            self._tool = self.seed.seed()
        return self._tool

    @tool.setter
    def tool(self, value):
        self._tool = value

    def share(self, prev) -> None:
        self.later = None
        if prev is None:
            self._wid, self._faces, self._edges, self._summary, self._adjacency = None, [], [], None, None
        elif prev.later is not None:
            self.later = prev.later
        else:
            self._wid, self._faces, self._edges, self._summary, self._adjacency = prev._wid, prev._faces, prev._edges, prev._summary, prev._adjacency

    def owned(self) -> list:
        out = []
        if self.owns:
            got = self._wid if self.later is None else self.later.got and self.later.got.wid
            if got:
                out.append(got)
        if self._tool:
            out.append(self._tool)
        return out + [x["wid"] for x in self.extras]


class Cache:
    def __init__(self):
        self.entries: dict = {}
        self.serial = 0
        self.trash: list = []
        self.sides: dict = {}
        self.posed: dict = {}
        self.applied = None


def cache_of(doc) -> Cache:
    c = getattr(doc, "part_cache", None)
    if c is None:
        c = Cache()
        doc.part_cache = c
    return c


def sync_cache(doc, need_kernel=True) -> Cache:
    c = cache_of(doc)
    try:
        serial = kernel.serial()
    except Exception:
        serial = 0
    if serial != c.serial:
        c.entries.clear()
        c.trash.clear()
        c.sides = {}
        c.posed = {}
        c.applied = None
        c.serial = serial
    return c


def kcall(method, params, timeout=work.LONG):
    return work.kcall(method, params, timeout)


def release(cache: Cache) -> None:
    ids = [w for w in cache.trash if w]
    cache.trash.clear()
    if ids:
        try:
            kernel.call("shape_free", {"ids": ids}, 10.0)
        except Exception:
            pass


def drop_entry(cache: Cache, fid: str) -> None:
    e = cache.entries.pop(fid, None)
    if e is not None:
        for wid in e.owned():
            cache.trash.append(wid)


def flat_refs(rec):
    out = []
    for slot, val in (rec.get("refs") or {}).items():
        for item in (val if isinstance(val, list) else [val]):
            if isinstance(item, dict):
                out.append((slot, item))
    return out


def parents_of(rec, known) -> list:
    found = []
    for _slot, ref in flat_refs(rec):
        if ref.get("kind") in ("feature", "sketch") and ref.get("id"):
            found.append(ref["id"])
        for tok in FEATURE_ID.findall(ref.get("key") or ""):
            found.append(tok)
        if ref.get("kind") == "body" and ref.get("id"):
            found.append(ref["id"])
    if rec.get("lane") and rec.get("type") != "sketch":
        found.append(rec["lane"])
    out = []
    for f in found:
        if f != rec["id"] and f in known and f not in out:
            out.append(f)
    return out


def evaluate(d, ft, params) -> dict:
    scope = S.Scope(d)
    out = copy.deepcopy(params or {})
    for p in ft.params:
        v = out.get(p.name, p.default)
        try:
            if p.kind in ("length", "angle"):
                if isinstance(v, str):
                    v = scope.evaluate_text(v) if v.strip() else None
                elif v is not None:
                    v = float(v)
            elif p.kind == "int" and v is not None:
                v = int(v)
            elif p.kind == "bool":
                v = bool(v)
        except (X.ExprError, ValueError, TypeError) as err:
            raise PartError("%s: %s" % (p.label or p.name, err))
        if v is not None and isinstance(v, (int, float)) and not isinstance(v, bool):
            if p.min is not None and v < p.min:
                raise PartError("%s must be at least %s." % (p.label or p.name, p.min))
            if p.max is not None and v > p.max:
                raise PartError("%s must be at most %s." % (p.label or p.name, p.max))
        if p.kind == "enum" and v is not None and p.choices and v not in p.choices:
            raise PartError("%s must be one of %s." % (p.label or p.name, ", ".join(map(str, p.choices))))
        out[p.name] = v
    return out


class Step:
    def __init__(self, rb, rec, ft, values, prev):
        self.rb = rb
        self.d = rb.d
        self.feat = rec
        self.ft = ft
        self.values = values
        self.prev = prev
        self.mm = U.mm_per_unit(rb.d)
        self.warnings = []
        self.touched = {"faces": {}, "edges": {}}
        self.spread = {}
        self._sigs = {}
        self._index = {}

    @property
    def base(self):
        return self.prev.wid if self.prev is not None else None

    @property
    def base_faces(self):
        return self.prev.faces if self.prev is not None else []

    @property
    def base_edges(self):
        return self.prev.edges if self.prev is not None else []

    def p(self, name):
        return self.values.get(name)

    def length(self, name):
        v = self.values.get(name)
        return None if v is None else float(v) * self.mm

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)

    def refs(self, slot):
        v = (self.feat.get("refs") or {}).get(slot)
        if v is None:
            return []
        return [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]

    def required(self, slot):
        spec = self.ft.slot(slot)
        return spec is None or spec.required

    def key_index(self, tag):
        if tag not in self._index:
            keys = self.base_faces if tag == "faces" else self.base_edges
            self._index[tag] = {k: i for i, k in enumerate(keys)}
        return self._index[tag]

    def sibling(self, tag, ref, idx, taken):
        keys = self.base_faces if tag == "faces" else self.base_edges
        if ("fam", tag) not in self._index:
            fam = {}
            for i, k in enumerate(keys):
                fam.setdefault(names.base_key(k), []).append(i)
            self._index[("fam", tag)] = fam
        group = self._index[("fam", tag)].get(names.base_key(keys[idx])) or []
        if len(group) < 2:
            return idx
        cand = self.signatures(tag)
        pick = names.match_signature(ref["sig"], {str(i): cand[str(i)] for i in group if str(i) in cand}, self.diag(), set(taken))
        if pick is None or pick == idx:
            return idx
        ref["key"] = keys[pick]
        self.rb.healed = True
        return pick

    def signatures(self, tag):
        if tag not in self._sigs:
            if self.base is None:
                self._sigs[tag] = {}
            else:
                got = kcall("feat_signatures", {"id": self.base, tag: "all"}, work.SHORT)
                self._sigs[tag] = got.get(tag) or {}
        return self._sigs[tag]

    def diag(self):
        box = (self.prev.summary or {}).get("bbox") if self.prev is not None else None
        if not box:
            return 1.0
        return max(sum((box[i + 3] - box[i]) ** 2 for i in range(3)) ** 0.5, 1e-6)

    def resolve(self, slot, tag):
        refs = self.refs(slot)
        out = []
        if not refs and self.required(slot):
            raise RefLost("Choose the %s for %s." % (slot, self.ft.label), slot)
        spec = self.ft.slot(slot)
        many = spec is not None and spec.multi
        self.spread[slot] = []
        for at, ref in enumerate(refs):
            key = ref.get("key") or ""
            idx = self.key_index(tag).get(key)
            if idx is not None and ref.get("apart"):
                idx = self.not_apart(tag, ref, idx)
            if idx is not None and ref.get("sig") and not ref.get("more"):
                idx = self.sibling(tag, ref, idx, out)
            if idx is None:
                idx = next((self.key_index(tag)[k] for k in ref.get("more") or [] if k in self.key_index(tag)), None)
                if idx is not None:
                    ref["key"] = (self.base_faces if tag == "faces" else self.base_edges)[idx]
                    self.rb.healed = True
            if idx is None:
                sig = ref.get("sig") or {}
                cand = self.signatures(tag)
                idx = names.match_signature(sig, cand, self.diag(), set(out)) if sig else None
                if idx is None:
                    raise names.lost(slot, ref, "face" if tag == "faces" else "edge")
                self.warn("A reference in %s was re-attached by shape because %s no longer exists." % (slot, key))
                newkey = (self.base_faces if tag == "faces" else self.base_edges)[idx]
                ref["key"] = newkey
                self.rb.healed = True
            for i in [idx] + (self.pieces(tag, ref, idx, {r.get("key") for r in refs if r is not ref}) if many else []):
                if i in out:
                    continue
                out.append(i)
                self.spread[slot].append(at)
                self.touched[tag][(slot, len(out) - 1)] = i
        return out

    def not_apart(self, tag, ref, idx):
        """A cut can hand the name of the picked piece to a piece beside it that was left out; then the one in its place is taken."""
        cand = self.signatures(tag)
        mine = ref.get("spans") or [ref["sig"]]

        def inside(sigs, i):
            return any(names.within(s, cand.get(str(i)) or {}) for s in sigs)

        if not inside(ref["apart"], idx) or inside(mine, idx):
            return idx
        keys = self.base_faces if tag == "faces" else self.base_edges
        size = "a" if tag == "faces" else "l"
        rows = [i for span in mine for i in sorted(names.family(keys, idx), key=lambda i: -(cand[str(i)].get(size) or 0.0)) if inside([span], i)]
        if not rows:
            return idx
        ref["key"] = keys[rows[0]]
        self.rb.healed = True
        return rows[0]

    def pieces(self, tag, ref, idx, asked):
        """What later cuts in earlier features made of the picked edge or face besides the piece that kept its name."""
        keys = self.base_faces if tag == "faces" else self.base_edges
        kin = [i for i in names.family(keys, idx) if keys[i] not in asked]
        held = ref.get("more") or []
        sig, peers, apart = ref.get("sig"), ref.get("peers"), ref.get("apart")
        spans = ref.get("spans") or ([sig] if sig else [])
        cand = self.signatures(tag) if kin and spans else {}
        other = {i for i in kin if any(names.within(s, cand.get(str(i)) or {}) for s in apart or [])}
        out = [i for i in kin if keys[i] in held and i not in other]
        rest = [i for i in kin if i not in out and i not in other and (apart is not None or keys[i] not in (peers or []))]
        if rest and spans and (tag == "edges" or peers is not None):
            size = "a" if tag == "faces" else "l"
            for span in spans:
                inside = [i for i in [idx] + out + rest if names.within(span, cand.get(str(i)) or {})]
                if sum(cand[str(i)][size] for i in inside) <= span[size] * 1.000001:
                    out += [i for i in inside if i != idx and i not in out]
            out.sort()
        more = [keys[i] for i in out]
        fresh = [keys[i] for i in kin if i not in out]
        if more != held or fresh != (peers or []) or (peers is None and not self.rb.settle):
            ref["peers"] = fresh
            ref["more"] = more
            if not more:
                ref.pop("more")
            self.rb.healed = True
        return out

    def faces(self, slot):
        return self.resolve(slot, "faces")

    def edges(self, slot):
        return self.resolve(slot, "edges")

    def face(self, slot):
        got = self.faces(slot)
        if not got:
            raise RefLost("Choose the face for %s." % self.ft.label, slot)
        return got[0]

    def vertices(self, slot):
        out = []
        refs = self.refs(slot)
        if not refs and self.required(slot):
            raise RefLost("Choose the vertex for %s." % self.ft.label, slot)
        for ref in refs:
            p = (ref.get("sig") or {}).get("p")
            if p is None or self.base is None:
                raise RefLost("A vertex reference has no position.", slot)
            got = kcall("feat_signatures", {"id": self.base, "vertices": "all"}, work.SHORT).get("vertices") or {}
            best = min(got.items(), key=lambda kv: names.distance(kv[1]["p"], p), default=None)
            if best is None or names.distance(best[1]["p"], p) > 1e-3 * self.diag() + 1e-6:
                raise RefLost("A vertex in %s no longer exists." % slot, slot)
            out.append(int(best[0]))
        return out

    def entry_for(self, slot):
        refs = self.refs(slot)
        if not refs:
            if self.required(slot):
                raise RefLost("Choose the %s for %s." % (slot, self.ft.label), slot)
            return None
        fid = refs[0].get("id")
        e = self.rb.cache.entries.get(fid)
        rec = store.get(self.d, fid) if fid else None
        if e is None or rec is None:
            raise RefLost("The feature %s in %s no longer exists." % (fid, slot), slot)
        if e.error:
            raise RefLost("%s depends on %s, which failed." % (self.ft.label, fid), slot)
        return e

    def profile(self, slot):
        e = self.entry_for(slot)
        if e is None or e.profile is None:
            raise RefLost("%s needs a sketch." % self.ft.label, slot)
        return e.profile

    def seed(self, slot):
        e = self.entry_for(slot)
        if e is None or not e.tool:
            raise RefLost("The feature in %s keeps no solid to pattern or mirror." % slot, slot)
        return e.tool

    def plane(self, slot):
        refs = self.refs(slot)
        if not refs:
            raise RefLost("Choose the plane for %s." % self.ft.label, slot)
        spec = refs[0]
        fn = registry.PLANE_SOURCES.get(spec.get("source") or ("refgeo" if spec.get("name") else spec.get("kind")))
        if fn is None:
            raise RefLost("Unknown plane source in %s." % slot, slot)
        return fn(self, spec)


class Rebuilder:
    def __init__(self, doc, force=False, start=None):
        self.doc = doc
        self.d = doc.drawing
        self.force = force
        self.start = start
        self.cache = sync_cache(doc)
        self.healed = False
        self.settle = False
        self.fitting = False
        self.parted = False
        self.planned = {}
        self.framed = {}
        self.wait = 0
        self.pause = 1
        self.tips = {}
        self.report = {"rebuilt": [], "reused": [], "errors": [], "ms": 0.0}

    def ref_hash(self, rec):
        parts = []
        for slot, ref in flat_refs(rec):
            if ref.get("kind") == "body":
                parts.append([slot, "body", ref.get("id") or "", self.tips.get(ref.get("id") or "", (None, ""))[1]])
                continue
            parts.append([slot, ref.get("kind"), ref.get("key"), ref.get("id")])
            if ref.get("id") and ref["id"] in self.cache.entries:
                parts.append(self.cache.entries[ref["id"]].hash)
        return parts

    def tool_stamp(self, values):
        out = []
        for h in values.get("tools") or []:
            try:
                e = self.d.get(int(h))
            except (TypeError, ValueError):
                e = None
            out.append([h, None if e is None else [getattr(e, "version", 0), list(getattr(e, "offset", None) or [])]])
        return out

    def feature_hash(self, rec, values, prev_hash):
        parts = [prev_hash, rec["type"], values, self.ref_hash(rec), bool(rec.get("suppressed"))]
        if values.get("tools"):
            parts.append(self.tool_stamp(values))
        for key in ("plane", "axis"):
            held = self.d.tables.get("refgeo") if rec["type"] in ("mirror", "pattern") and isinstance(values.get(key), str) else None
            if held is not None and held.get(values[key]) is not None:
                parts.append([key, held.get(values[key])["geometry"], held.get(values[key])["status"]])
        blob = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":"))
        return hashlib.sha1(blob.encode()).hexdigest()[:20]

    def run(self):
        t0 = time.perf_counter()
        d = self.d
        t = store.tree(d)
        recs = copy.deepcopy(store.records(d))
        order = [f for f in t["order"] if f in recs]
        active = order
        if t.get("rollback") in order:
            active = order[: order.index(t["rollback"]) + 1]
        tips = self.tips
        dirty = set()
        states = {}
        for fid in order:
            if fid not in active:
                states[fid] = ("rolled", "", [], {}, 0.0, "")
        for at, fid in enumerate(active):
            rec = recs[fid]
            ft = registry.TYPES.get(rec["type"])
            lane = store.lane_of(rec)
            prev, prev_hash = tips.get(lane, (None, ""))
            if ft is not None and ft.own_body and lane != fid and not rec.get("suppressed") and prev is not None and prev.wid is not None:
                lanes.part_off(self, t, recs, order, fid)
                lane, prev, prev_hash = fid, None, ""
            takes = [r.get("id") or "" for _s, r in flat_refs(rec) if r.get("kind") == "body"]
            if self.start == fid or dirty & set(takes):
                dirty.add(lane)
            if ft is None:
                e = self.fail_entry(prev, "The feature type %s is not installed." % rec["type"])
                self.cache.entries[fid] = e
                tips[lane] = (e, prev_hash)
                states[fid] = ("error", e.message, [], {}, 0.0, "")
                continue
            ev_t = time.perf_counter()
            try:
                values = evaluate(d, ft, rec.get("params"))
                if lane and lane != fid and lane not in tips and not ft.sketch:
                    raise PartError("The body this feature belongs to is gone.")
            except PartError as err:
                e = self.fail_entry(prev, advice.advise(rec["type"], str(err), None, None, 1.0))
                self.swap(fid, e)
                tips[lane] = (e, "x" + prev_hash)
                states[fid] = ("error", e.message, [], {}, 0.0, "")
                continue
            if rec.get("suppressed"):
                e = Entry()
                e.status = "suppressed"
                e.hash = self.feature_hash(rec, values, prev_hash)
                self.copy_through(e, prev)
                self.swap(fid, e)
                tips[lane] = (e, e.hash)
                states[fid] = ("suppressed", "", [], {}, 0.0, e.hash)
                continue
            hsh = self.feature_hash(rec, values, prev_hash)
            old = self.cache.entries.get(fid)
            if ft.sketch:
                e = self.build_sketch(rec, ft, values, prev, hsh)
            elif old is not None and old.hash == hsh and not self.force and lane not in dirty and not old.error:
                e = old
                self.report["reused"].append(fid)
            else:
                e = self.build_batched(at, active, recs, prev, hsh) or self.build(rec, ft, values, prev, hsh)
            if e is not old:
                self.swap(fid, e)
            if fid in self.report["rebuilt"] and not ft.sketch:
                dirty.add(lane)
            tips[lane] = (e, e.hash if e.hash else prev_hash)
            status = "error" if e.error else ("warning" if e.warnings else "ok")
            states[fid] = (status, e.message, e.warnings, e.failed, e.ms, e.hash)
            if e.error:
                self.report["errors"].append(fid)
            elif takes and not values.get("keep_tools"):
                for used in takes:
                    if used != lane:
                        tips.pop(used, None)
        for fid in list(self.cache.entries):
            if fid not in recs:
                drop_entry(self.cache, fid)
        last, last_hash = tips.get("", (None, ""))
        self.finish(t, recs, order, active, last, last_hash, states)
        release(self.cache)
        self.report["ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return self.report

    def swap(self, fid, e):
        old = self.cache.entries.get(fid)
        if old is not None and old is not e:
            kept = e.owned()
            for wid in old.owned():
                if wid not in kept:
                    self.cache.trash.append(wid)
        self.cache.entries[fid] = e

    def copy_through(self, e, prev):
        if prev is not None:
            e.share(prev)

    def fail_entry(self, prev, message, errors=None, failed=None):
        e = Entry()
        e.error = True
        e.status = "failed"
        e.message = message
        e.failed = failed or {}
        self.copy_through(e, prev)
        e.hash = ""
        return e

    def build_sketch(self, rec, ft, values, prev, hsh):
        step = Step(self, rec, ft, values, prev)
        t0 = time.perf_counter()
        try:
            call = self.framed.pop(rec["id"], None) or ft.plan(step)
            prof = call["profile"]
        except (PartError, S.ParamError, SolidError, X.ExprError, KeyError) as err:
            e = self.fail_entry(prev, advice.advise("sketch", str(err) if not isinstance(err, KeyError) else "The sketch %s is missing." % err, None, None, 1.0))
            return e
        segs = call.get("segs")
        if segs is not None and segs != (rec.get("segs") or {}):
            self.keep_segs(rec, segs)
        dig = hashlib.sha1(profile.digest(prof).encode()).hexdigest()[:20]
        h2 = hashlib.sha1((hsh + dig).encode()).hexdigest()[:20]
        old = self.cache.entries.get(rec["id"])
        if old is not None and old.hash == h2 and not old.error and not self.force:
            self.report["reused"].append(rec["id"])
            old.share(prev)
            return old
        e = Entry()
        e.hash = h2
        e.profile = prof
        e.status = "built"
        self.copy_through(e, prev)
        e.warnings = list(step.warnings)
        e.ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.report["rebuilt"].append(rec["id"])
        return e

    def keep_segs(self, rec, segs):
        rec["segs"] = segs
        q = copy.deepcopy(self.d.tables[store.TABLE].get(rec["id"]))
        if q is not None:
            q["segs"] = segs
            store.put(self.d, q)

    def build_batched(self, at, active, recs, prev, hsh):
        fid = active[at]
        if recs[fid]["type"] not in ("extrude_cut", "hole"):
            return None
        if fid not in self.planned:
            if self.wait > 0:
                self.wait -= 1
                return None
            t0 = time.perf_counter()
            reserve_kernel()
            tried, got = batch.build(self, at, active, recs, prev)
            if got is None:
                self.pause = min(64, self.pause * 2) if tried else self.pause
                self.wait = self.pause if tried else 0
                return None
            self.pause = 1
            chain, shape = got
            ms = round((time.perf_counter() - t0) * 1000.0 / len(chain.tools), 2)
            for k, tool in enumerate(chain.tools):
                self.planned[tool.fid] = (chain, k, shape if k == len(chain.tools) - 1 else None, ms)
                tool.note(self, shape.threads.get(tool.fid, []))
        chain, k, shape, ms = self.planned.pop(fid)
        e = Entry()
        e.hash = hsh
        e.status = "built"
        e.owns = True
        later = batch.Later(chain, k)
        if shape is None:
            e.later = later
        else:
            e.wid, e.faces, e.edges, e.summary, e.adjacency = shape.wid, shape.faces, shape.edges, shape.summary, shape.adjacency
        e.seed = later
        e.ms = ms
        self.report["rebuilt"].append(fid)
        return e

    def build(self, rec, ft, values, prev, hsh):
        step = Step(self, rec, ft, values, prev)
        t0 = time.perf_counter()
        fid = rec["id"]
        call = None
        try:
            reserve_kernel()
            call = ft.plan(step)
            params = dict(call.get("params") or {})
            if ft.needs_body and step.base is None:
                raise PartError("%s needs a body; add a base feature before it." % ft.label)
            if step.base is not None:
                params.setdefault("id", step.base)
            res = {"passthrough": True} if call.get("passthrough") else call["run"](step) if call.get("run") else kcall(call["method"], params)
            if res.get("ok") is False:
                msg = res.get("message") or "The kernel could not build this feature."
                failed = res.get("failed") or {}
                msg = advice.advise(rec["type"], msg, call, step.base, step.mm)
                e = self.fail_entry(prev, msg, res.get("errors"), self.failed_keys(prev, failed))
                e.warnings = [w.get("message", str(w)) if isinstance(w, dict) else str(w) for w in res.get("warnings") or []]
                e.ms = round((time.perf_counter() - t0) * 1000.0, 2)
                return e
            res = self.keep_piece(res, step)
            e = self.carry(hsh, prev) if res.get("passthrough") else self.accept(rec, ft, step, res, prev, hsh)
            e.extras = self.extras_of(call, res, step)
            left, of = self.unblended(call, res)
            if left:
                e.failed = self.failed_keys(prev, {"edges": left})
                step.warn("%d of the %d edges asked for could not be worked and stay sharp. Try a smaller size, or take those edges out of this feature." % (len(left), of))
            losses.tell(step, rec["type"], call, res)
            step.entry = e
            if ft.finish is not None:
                ft.finish(step, res)
            told = res.get("warnings") or []
            usual = [w for w in told if isinstance(w, dict) and w.get("code") == "tangent_propagation"]
            e.notes = [w["message"] for w in usual]
            e.warnings = list(step.warnings) + [w.get("message", str(w)) if isinstance(w, dict) else str(w) for w in told if w not in usual]
            e.ms = round((time.perf_counter() - t0) * 1000.0, 2)
            self.refresh_refs(rec, step)
            self.report["rebuilt"].append(fid)
            return e
        except (PartError, S.ParamError, SolidError, X.ExprError) as err:
            e = self.fail_entry(prev, advice.advise(rec["type"], str(err), call if isinstance(err, SolidError) else None, step.base, step.mm))
            e.ms = round((time.perf_counter() - t0) * 1000.0, 2)
            if isinstance(err, RefLost):
                e.failed = {"slot": err.slot, "key": err.key}
            return e

    def unblended(self, call, res):
        """The edges a fillet or chamfer was asked for that no new face stands on, and how many were asked for."""
        rows = res.get("contours")
        if rows is None:
            return [], 0
        asked = {int(e["edge"] if isinstance(e, dict) else e) for e in (call.get("params") or {}).get("edges") or []}
        done = {int(i) for row in rows if row.get("faces") for i in row["edges"]}
        left = sorted(asked - done)
        if left and len(left) == len(asked) and not (call.get("params") or {}).get("faces"):
            raise PartError("None of the edges asked for could be worked. Try a smaller size or other edges.")
        return left, len(asked)

    def carry(self, hsh, prev):
        e = Entry()
        e.hash = hsh
        e.status = "built"
        self.copy_through(e, prev)
        return e

    def keep_piece(self, res, step):
        pieces = res.get("pieces")
        if not pieces:
            return res
        keep = int(step.p("keep") or 1)
        if not 1 <= keep <= len(pieces):
            for p in pieces:
                self.cache.trash.append(p["id"])
            raise PartError("Keep piece %d does not exist; the split made %d pieces." % (keep, len(pieces)))
        chosen = pieces[keep - 1]
        out = {"id": chosen["id"], "summary": chosen["summary"], "history": {"inputs": [{"id": step.base, "faces": chosen.get("faces") or {}, "edges": chosen.get("edges") or {}}]}}
        out["rest"] = [{"piece": i + 1, "role": "piece", "wid": p["id"], "summary": p["summary"]} for i, p in enumerate(pieces) if i != keep - 1]
        return out

    def extras_of(self, call, res, step):
        out = list(res.get("rest") or [])
        for i, spec in enumerate(call.get("extras") or []):
            params = dict(spec.get("params") or {})
            params.setdefault("id", step.base)
            made = kcall(spec["method"], params)
            out.append({"piece": i + 1, "role": "copy", "wid": made["id"], "summary": made["summary"]})
        return out

    def failed_keys(self, prev, failed):
        out = {}
        if prev is None:
            return out
        for tag, keys in (("faces", prev.faces), ("edges", prev.edges)):
            got = [keys[i] for i in failed.get(tag) or [] if 0 <= i < len(keys)]
            if got:
                out[tag] = got
        return out

    def accept(self, rec, ft, step, res, prev, hsh):
        fid = rec["id"]
        adjacency = res.get("adjacency")
        if adjacency is None:
            adjacency = kcall("feat_topology", {"id": res["id"]}, work.SHORT)["adjacency"]
        nid = res["id"]

        def sig_fetch(tag, idx):
            got = kcall("feat_signatures", {"id": nid, tag: list(idx)}, work.SHORT)
            return {int(k): v for k, v in (got.get(tag) or {}).items()}

        fk, ek = names.name_result(fid, res, step.base, step.base_faces, step.base_edges, adjacency, sig_fetch, None, getattr(step, "joined", None))
        e = Entry()
        e.hash = hsh
        e.wid = nid
        e.owns = True
        e.faces, e.edges = fk, ek
        e.summary = res["summary"]
        e.tool = res.get("tool")
        e.status = "built"
        e.adjacency = adjacency
        return e

    def refresh_refs(self, rec, step):
        want = {"faces": set(step.touched["faces"].values()), "edges": set(step.touched["edges"].values())}
        if step.base is None or not (want["faces"] or want["edges"]):
            return
        new = copy.deepcopy(rec)
        for _slot, ref in flat_refs(new):
            if ref.get("kind") in ("face", "edge") and (ref.get("more") or ref.get("peers")):
                tag = ref["kind"] + "s"
                want[tag].update(i for i in (step.key_index(tag).get(k) for k in (ref.get("more") or []) + (ref.get("peers") or [])) if i is not None)
        got = kcall("feat_signatures", {"id": step.base, "faces": sorted(want["faces"]), "edges": sorted(want["edges"])}, work.SHORT)
        changed = False
        for slot, ref in flat_refs(new):
            tag = "faces" if ref.get("kind") == "face" else "edges" if ref.get("kind") == "edge" else None
            if tag is None:
                continue
            keys = step.base_faces if tag == "faces" else step.base_edges
            try:
                idx = keys.index(ref.get("key"))
            except ValueError:
                continue
            sig = (got.get(tag) or {}).get(str(idx))
            if sig and sig != ref.get("sig"):
                ref["sig"] = sig
                changed = True
            changed = self.remember(ref, sig, step.key_index(tag), got.get(tag) or {}) or changed
        if changed or self.healed:
            store.put(self.d, new)
            self.healed = False

    def remember(self, ref, sig, index, got) -> bool:
        """Keep the shape of every followed piece, and of the pieces beside them, so that a later cut through any of them is understood."""
        def shapes(names_of):
            return [s for s in (got.get(str(index.get(k))) for k in names_of or []) if s]

        want = {"spans": [sig] + shapes(ref["more"]) if sig and ref.get("more") else None, "apart": shapes(ref["peers"]) if ref.get("peers") else None}
        hit = False
        for name, val in want.items():
            if val != ref.get(name):
                hit = True
                ref.pop(name, None) if val is None else ref.__setitem__(name, val)
        return hit

    def finish(self, t, recs, order, active, last, last_hash, states):
        d = self.d
        if any(self.tips):
            last_hash = hashlib.sha1(json.dumps(sorted((k, h) for k, (_e, h) in self.tips.items())).encode()).hexdigest()[:20]
        was, _dot, mark = t["built"].partition(".")
        agreed = self.settle and bool(self.tips) and was == last_hash
        self.fitting = agreed and fits.holds(self, t, mark, last)
        self.report["mended"] = agreed and not self.fitting
        for fid in order:
            rec = recs[fid]
            status, message, warnings, failed, ms, hsh = states.get(fid, ("stale", "", [], {}, 0.0, ""))
            new_state = {"status": status, "message": message, "warnings": warnings, "ms": ms, "failed": failed, "hash": hsh}
            said = self.cache.entries.get(fid)
            if status == "ok" and said is not None and said.notes:
                new_state["notes"] = list(said.notes)
            old_state = rec.get("state") or {}
            if {k: v for k, v in old_state.items() if k != "ms"} != {k: v for k, v in new_state.items() if k != "ms"} or (ms and not self.settle and old_state.get("ms") != ms):
                q = copy.deepcopy(self.d.tables[store.TABLE].get(fid))
                q["state"] = new_state
                store.put(d, q)
        self.apply_body(t, last)
        self.apply_sides(t, recs, active)
        lanes.apply(self, t, recs)
        if not self.fitting:
            t["built"] = "%s.%s" % (last_hash, fits.mark(d, t)) if self.tips else ""
        if t != store.tree(d):
            store.save_tree(d, t)
        if self.report["mended"]:
            fits.tell(self.doc)

    def apply_sides(self, t, recs, active):
        d = self.d
        wanted = {}
        for fid in active:
            e = self.cache.entries.get(fid)
            if e is None or e.error or recs[fid].get("suppressed"):
                continue
            for x in e.extras:
                wanted["%s:%d" % (fid, x["piece"])] = (fid, x)
        for key in lanes.taken_sides(recs, active):
            wanted.pop(key, None)
        held = dict(t.get("sides") or {})
        base_body = d.get(int(t.get("body") or 0)) if t.get("body") else None
        base = (base_body.name if base_body is not None else "") or getattr(self.doc, "name", "") or "Part"
        for key in [k for k in held if k not in wanted]:
            old = d.get(held.pop(key))
            self.cache.sides.pop(key, None)
            if old is not None and old.kind == "solidbody":
                d.erase_entity(old.handle)
        for key, (fid, x) in wanted.items():
            body = d.get(held[key]) if key in held else None
            if body is not None and body.kind != "solidbody":
                body = None
            if body is not None and body.blob and (self.fitting or self.cache.sides.get(key) == (x["wid"], body.handle, body.blob)):
                self.cache.sides[key] = (x["wid"], body.handle, body.blob)
                continue
            source = {"op": "part-" + x["role"], "feature": fid, "piece": x["piece"]}
            name = "%s (%d)" % (base, x["piece"]) if x["role"] == "piece" else "%s copy %d" % (base, x["piece"])
            if body is None:
                body = work.new_body(d, x["wid"], x["summary"], name, source, list(base_body.rgb) if base_body is not None else None)
                if base_body is not None:
                    body.layer = base_body.layer
                held[key] = d.add_entity(body, "model")
            else:
                body = d.modify(body.handle)
                work.apply_result(d, body, x["wid"], x["summary"], source)
            self.cache.sides[key] = (x["wid"], held[key], d.get(held[key]).blob)
        if held:
            t["sides"] = held
        else:
            t.pop("sides", None)

    def apply_body(self, t, last):
        d = self.d
        handle = int(t.get("body") or 0)
        body = d.get(handle) if handle else None
        if last is None or last.wid is None:
            if body is not None:
                d.erase_entity(handle)
            t["body"] = 0
            return
        if body is not None and body.blob and (self.fitting or self.cache.applied == (last.wid, handle, body.blob)):
            self.cache.applied = (last.wid, handle, body.blob)
            return
        blob = work.save_shape(d, last.wid)
        fids, flin = names.assign_pids(d, t, last.faces, "faces")
        eids, elin = names.assign_pids(d, t, last.edges, "edges")
        if body is None:
            body = SolidBody(name=lanes.next_name(d) if self.parted else getattr(self.doc, "name", "") or "Part", source={"op": "part"}, version=0)
            body.blob = blob
            body.face_ids, body.edge_ids = fids, eids
            body.lineage = {**flin, **elin}
            body.summary = work.trim_summary(last.summary)
            body.extent = work.extent_of(d, last.summary.get("bbox"))
            t["body"] = d.add_entity(body, "model")
        else:
            body = d.modify(handle)
            if body.blob != blob or body.face_ids != fids or body.edge_ids != eids:
                body.blob = blob
                body.version = int(body.version) + 1
                body.face_ids, body.edge_ids = fids, eids
                body.lineage = {**flin, **elin}
                body.summary = work.trim_summary(last.summary)
                body.source = {"op": "part"}
                body.offset = [0.0, 0.0, 0.0]
                body.extent = work.extent_of(d, last.summary.get("bbox"))
        self.cache.applied = (last.wid, t["body"], blob)


def reserve_kernel():
    work.reset_if_restarted()


def rebuild(doc, force=False, start=None, settle=False) -> dict:
    d = doc.drawing
    if not store.has_part(d):
        return {"rebuilt": [], "reused": [], "errors": [], "ms": 0.0}
    tx = getattr(doc, "_tx", None)
    if tx is not None:
        tx.part_done = True
    rb = Rebuilder(doc, force, start)
    rb.settle = settle
    try:
        return rb.run()
    except SolidError as err:
        raise PartError(str(err))


def ensure_built(doc) -> None:
    d = doc.drawing
    t = store.tree(d)
    cache = sync_cache(doc)
    if not t["order"]:
        return
    active = t["order"]
    if t.get("rollback") in active:
        active = active[: active.index(t["rollback"]) + 1]
    recs = store.records(d)
    if any(outdated(cache.entries.get(f), recs.get(f) or {}) for f in active):
        rebuild(doc, settle=True)


def outdated(entry, rec) -> bool:
    if rec.get("suppressed"):
        return False
    if entry is None:
        return True
    state = rec.get("state") or {}
    return state.get("status") in ("ok", "warning") and bool(state.get("hash")) and state["hash"] != entry.hash
