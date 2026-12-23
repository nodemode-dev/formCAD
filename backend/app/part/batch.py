import json

from app.param import sketch as K
from app.part import names
from app.part.registry import TYPES, PartError
from app.solid import work
from app.solid.work import SolidError

MAX_TOOLS = 256
MAX_SEGMENTS = 1000
GAP = 0.01
FAR = 1.0e9
SAME = 1e-6
MARK = ";"
SIDE = "side:"


class Unfit(Exception):
    first = 0


def kcall(method, params, timeout=work.LONG):
    return work.kcall(method, params, timeout)


def free(wid) -> None:
    if wid:
        try:
            kcall("shape_free", {"ids": [wid]}, work.SHORT)
        except SolidError:
            pass


def segment_box(s):
    if s["t"] == "circle":
        (x, y), r = s["c"], float(s["r"])
        return x - r, y - r, x + r, y + r
    (ax, ay), (bx, by) = s["a"], s["b"]
    pad = abs(float(s.get("bulge", 0.0) or 0.0)) * max(abs(bx - ax), abs(by - ay)) * 1.5
    return min(ax, bx) - pad, min(ay, by) - pad, max(ax, bx) + pad, max(ay, by) + pad


def flat_box(segs):
    boxes = [segment_box(s) for s in segs]
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def span_of(params):
    def reach(end):
        return FAR if end.get("type") == "through" else float(end.get("depth") or 0.0)

    ahead = reach(params["end1"])
    back = 0.0
    if params["end1"].get("type") == "mid":
        ahead = back = ahead / 2.0
    elif params.get("two"):
        back = reach(params["end2"])
    lo, hi = (-ahead, back) if params.get("flip") else (-back, ahead)
    off = float(params.get("start_offset") or 0.0)
    return lo + off, hi + off


def world_box(frame, flat, span):
    o, x, n = frame["origin"], frame["xdir"], frame["normal"]
    y = [n[1] * x[2] - n[2] * x[1], n[2] * x[0] - n[0] * x[2], n[0] * x[1] - n[1] * x[0]]
    pts = [[o[i] + x[i] * u + y[i] * v + n[i] * w for i in range(3)] for u in flat[0::2] for v in flat[1::2] for w in span]
    return [min(p[i] for p in pts) for i in range(3)] + [max(p[i] for p in pts) for i in range(3)]


def apart(a, b) -> bool:
    half = len(a) // 2
    return any(a[i] > b[i + half] + GAP or b[i] > a[i + half] + GAP for i in range(half))


class Tool:
    method = "feat_extrude"

    def together(self, base, tools):
        return cut_together(base, tools)

    def note(self, rb, threads) -> None:
        return None

    def __init__(self, fid, params):
        prof = params["profile"]
        self.fid = fid
        self.params = params
        self.frame = prof["frame"]
        self.segs = [s for region in prof["regions"] for s in region["outer"]["segs"]]
        self.sides = len(self.segs)
        self.key = json.dumps({**{k: v for k, v in params.items() if k != "profile"}, "frame": self.frame}, sort_keys=True)
        self.flat = flat_box(self.segs)
        self.box = world_box(self.frame, self.flat, span_of(params))

    def clear_of(self, other) -> bool:
        return self.frame == other.frame and apart(self.flat, other.flat) or apart(self.box, other.box)

    def regions(self) -> list:
        out = []
        for region in self.params["profile"]["regions"]:
            outer = region["outer"]
            out.append({"outer": {**outer, "segs": [{**s, "role": self.fid + MARK + str(s.get("role") or "")} for s in outer["segs"]]}, "holes": []})
        return out


def tool_of(fid, params):
    prof = params.get("profile") or {}
    regions = prof.get("regions") or []
    if not regions or prof.get("open") or any(r.get("holes") for r in regions):
        return None
    if params.get("op") != "cut" or params.get("thin") or params.get("draft1") or params.get("draft2") or "face" in params["end1"]:
        return None
    if params["end1"].get("type") not in ("blind", "mid", "through") or params.get("two") and params["end2"].get("type") not in ("blind", "through"):
        return None
    roles = [s.get("role") for r in regions for s in r["outer"]["segs"]]
    if len(set(roles)) != len(roles) or any(not r or "#" in str(r) or MARK in str(r) for r in roles):
        return None
    return Tool(fid, params)


class Shape:
    def __init__(self, wid, faces, edges, summary, adjacency=None):
        self.wid, self.faces, self.edges, self.summary, self.adjacency = wid, faces, edges, summary, adjacency


def carried(rows, count, total):
    out = {}
    for i in range(count):
        row = rows.get(str(i)) or {}
        to = row.get("to") or []
        if row.get("deleted") or len(to) != 1 or not 0 <= to[0] < total:
            raise Unfit
        out[i] = to[0]
    if len(set(out.values())) != count:
        raise Unfit
    return out


def made_faces(res, tools, count, taken):
    out = {}
    caps = {}
    sides = {t.fid: 0 for t in tools}
    for idx, role in ((res.get("created") or {}).get("faces") or {}).items():
        i = int(idx)
        if i in taken or "#" in role:
            raise Unfit
        if role.startswith(SIDE) and MARK in role:
            fid, _sep, rest = role[len(SIDE):].partition(MARK)
            if fid not in sides:
                raise Unfit
            sides[fid] += 1
            out[i] = "%s:%s%s" % (fid, SIDE, rest)
        else:
            caps[i] = role
    if any(sides[t.fid] != t.sides for t in tools):
        raise Unfit
    near: dict = {i: set() for i in caps}
    for faces in res["adjacency"]:
        for i in faces:
            if i in near:
                near[i].update(out[j].split(":", 1)[0] for j in faces if j in out)
    for i, role in caps.items():
        if len(near[i]) != 1:
            raise Unfit
        out[i] = "%s:%s" % (next(iter(near[i])), role)
    if len(out) + len(taken) != count or len(set(out.values())) != len(out):
        raise Unfit
    return out


def same_edges(base, res, moved) -> None:
    old = kcall("feat_signatures", {"id": base.wid, "edges": "all"}, work.SHORT)["edges"]
    new = kcall("feat_signatures", {"id": res["id"], "edges": sorted(moved.values())}, work.SHORT)["edges"]
    for i, j in moved.items():
        a, b = old[str(i)], new[str(j)]
        if a["k"] != b["k"] or abs(a["l"] - b["l"]) > SAME or names.distance(a["c"], b["c"]) > SAME:
            raise Unfit


def cut_together(base, tools):
    first = tools[0]
    profile = {"frame": first.frame, "regions": [r for t in tools for r in t.regions()], "open": [], "points": [], "axis_lines": {}}
    try:
        res = kcall("feat_extrude", {**first.params, "profile": profile, "id": base.wid})
    except SolidError:
        raise Unfit
    ident = res.get("id")
    free(res.get("tool"))
    try:
        if res.get("ok") is False or res.get("warnings") or not res.get("adjacency"):
            raise Unfit
        s, was = res["summary"], base.summary
        segs = sum(t.sides for t in tools)
        if not s.get("valid") or s["solids"] != was["solids"] or s["vertices"] != was["vertices"] + 2 * segs or s["edges"] != was["edges"] + 3 * segs:
            raise Unfit
        hist = res["history"]["inputs"][0]
        faces = carried(hist.get("faces") or {}, len(base.faces), s["faces"])
        edges = carried(hist.get("edges") or {}, len(base.edges), s["edges"])
        named = made_faces(res, tools, s["faces"], set(faces.values()))
        same_edges(base, res, edges)

        def sig_fetch(tag, idx):
            got = kcall("feat_signatures", {"id": ident, tag: list(idx)}, work.SHORT)
            return {int(k): v for k, v in (got.get(tag) or {}).items()}

        fk, ek = names.name_result("", res, base.wid, base.faces, base.edges, res["adjacency"], sig_fetch, named)
        return Shape(ident, fk, ek, s, res["adjacency"])
    except Unfit:
        free(ident)
        raise


def combined(base, tools):
    groups: dict = {}
    for t in tools:
        groups.setdefault(t.key, []).append(t)
    cur, threads = base, {}
    for group in groups.values():
        try:
            got = group[0].together(cur, group)
            threads.update(getattr(got, "threads", None) or {})
        except Unfit as err:
            err.first = tools.index(group[0])
            raise
        finally:
            if cur is not base:
                free(cur.wid)
        cur = got
    cur.threads = threads
    return cur


def single(base, tool):
    res = kcall(tool.method, {**tool.params, "id": base.wid})

    def sig_fetch(tag, idx):
        got = kcall("feat_signatures", {"id": res["id"], tag: list(idx)}, work.SHORT)
        return {int(k): v for k, v in (got.get(tag) or {}).items()}

    fk, ek = names.name_result(tool.fid, res, base.wid, base.faces, base.edges, res["adjacency"], sig_fetch)
    return Shape(res["id"], fk, ek, res["summary"], res["adjacency"]), res.get("tool")


class Chain:
    def __init__(self, base, tools):
        self.base = base
        self.tools = tools

    def start(self):
        b = self.base
        return Shape(b.wid, b.faces, b.edges, b.summary, b.adjacency)

    def prefix(self, count):
        base = self.start()
        if count == 0:
            return base
        try:
            return combined(base, self.tools[:count])
        except Unfit:
            cur = base
            for t in self.tools[:count]:
                nxt, seed = single(cur, t)
                free(seed)
                if cur is not base:
                    free(cur.wid)
                cur = nxt
            return cur


class Later:
    def __init__(self, chain, k):
        self.chain = chain
        self.k = k
        self.got = None

    def shape(self) -> Shape:
        if self.got is None:
            self.got = self.chain.prefix(self.k + 1)
        return self.got

    def seed(self):
        before = self.chain.prefix(self.k)
        try:
            shape, tool = single(before, self.chain.tools[self.k])
        finally:
            if self.k:
                free(before.wid)
        free(shape.wid)
        return tool


def held_face(rec, prev) -> bool:
    ref = (rec.get("refs") or {}).get("face") or {}
    p = rec.get("params") or {}
    return bool(p.get("origin") and p.get("xdir") and not p.get("offset") and ref.get("key") in prev.faces)


def gather(rb, at, active, recs, prev):
    from app.part import batchholes, rebuild

    tools, profiles, segs = [], {}, 0
    lane = recs[active[at]].get("lane") or ""
    for fid in active[at:]:
        rec = recs[fid]
        if (rec.get("lane") or "") != lane:
            break
        ft = TYPES.get(rec["type"])
        if ft is None or rec.get("suppressed") or ft.type not in ("sketch", "extrude_cut", "hole") or len(tools) >= MAX_TOOLS:
            break
        try:
            step = rebuild.Step(rb, rec, ft, rebuild.evaluate(rb.d, ft, rec.get("params")), None)
            if ft.sketch:
                if (step.p("plane") or "XY") not in K.PLANES:
                    if step.p("plane") != "face" or not held_face(rec, prev):
                        break
                    step.prev = prev
                    rb.framed[fid] = ft.plan(step)
                    if step.warnings:
                        rb.framed.pop(fid)
                        break
                    profiles[fid] = rb.framed[fid]["profile"]
                    continue
                profiles[fid] = ft.plan(step)["profile"]
                continue
            ref = (step.refs("sketch") or [{}])[0].get("id")
            if ref in profiles:
                step.profile = lambda _slot, prof=profiles[ref]: prof
            if ft.type == "hole":
                tool = batchholes.tool_of(fid, step)
            else:
                if step.p("end1") == "face" or step.refs("face1"):
                    break
                tool = tool_of(fid, ft.plan(step)["params"])
        except (PartError, SolidError, ValueError, KeyError):
            break
        if tool is None or segs + tool.sides > MAX_SEGMENTS or not all(tool.clear_of(t) for t in tools):
            break
        tools.append(tool)
        segs += tool.sides
    return tools


def build(rb, at, active, recs, prev):
    if prev is None:
        return False, None
    tools = gather(rb, at, active, recs, prev)
    if len(tools) < 2 or prev.wid is None or not prev.summary:
        rb.framed.clear()
        return False, None
    while len(tools) > 1:
        chain = Chain(prev, tools)
        try:
            shape = combined(chain.start(), tools)
            end = active.index(tools[-1].fid)
            for fid in [f for f in rb.framed if active.index(f) > end]:
                rb.framed.pop(fid)
            return True, (chain, shape)
        except Unfit as err:
            tools = tools[: max(err.first, len(tools) // 2)]
    rb.framed.clear()
    return True, None
