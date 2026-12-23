import math
from bisect import bisect_left

from app.cmd.commands import modify
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc.entities import Circle

SKIP = {"handle", "owner", "reactors", "extra", "xdata", "annotation_scales"}
PROPS = {"layer": "layer", "color": "color", "linetype": "linetype", "ltscale": "ltscale", "lineweight": "lineweight", "transparency": "transparency", "thickness": "thickness", "plotstyle": "plot_style"}
SLICES = 2048
TAU = 2.0 * math.pi


class Joined:
    def __init__(self, n):
        self.up = list(range(n))

    def find(self, i):
        while self.up[i] != i:
            self.up[i] = self.up[self.up[i]]
            i = self.up[i]
        return i

    def join(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.up[max(a, b)] = min(a, b)

    def sets(self):
        out: dict = {}
        for i in range(len(self.up)):
            out.setdefault(self.find(i), []).append(i)
        return [v for v in out.values() if len(v) > 1]


def _same(a, b, tol) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same(v, b[k], tol) for k, v in a.items())
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y, tol) for x, y in zip(a, b))
    return a == b


def _backwards(row) -> dict:
    v = row["vertices"]
    n = len(v)
    out = []
    for i in range(n - 1, -1, -1):
        src = v[(i - 1) % n] if row.get("closed") or i else {"bulge": 0.0}
        out.append({**v[i], "bulge": -(src.get("bulge", 0.0) or 0.0)})
    return {**row, "vertices": out}


class Pass:
    def __init__(self, ctx, handles, tol, ignore, overlap, ends):
        self.ctx = ctx
        self.d = ctx.d
        self.tol = tol
        self.overlap = overlap
        self.ends = ends
        self.props = [f for name, f in PROPS.items() if name not in ignore]
        self.dropped = 0
        self.merged = 0
        here = ctx.d.spaces.get(ctx.doc.current_space, ())
        place = {h: i for i, h in enumerate(here)}
        rows = [e for e in ctx.editable(handles) if e.handle in place]
        rows.sort(key=lambda e: (not e.reactors, place[e.handle]))
        self.rows = rows
        self.rank = {e.handle: i for i, e in enumerate(rows)}
        self.gone: set = set()

    def look(self, e) -> tuple:
        return tuple(str(getattr(e, f, "")).casefold() for f in self.props)

    def drop(self, e) -> None:
        self.d.erase_entity(e.handle)
        self.gone.add(e.handle)

    def groups(self, *kinds) -> list:
        out: dict = {}
        for e in self.rows:
            if e.kind in kinds and e.handle not in self.gone:
                out.setdefault(self.look(e), []).append(e)
        return list(out.values())

    def run(self) -> None:
        for e in list(self.rows):
            if e.kind == "line" and math.dist(e.start, e.end) <= self.tol:
                self.drop(e)
                self.dropped += 1
        self.identical()
        if self.overlap or self.ends:
            for group in self.groups("line"):
                self.lines(group)
            for group in self.groups("arc", "circle"):
                self.arcs(group)

    def identical(self) -> None:
        by_kind: dict = {}
        for i, e in enumerate(self.rows):
            if e.handle not in self.gone and e.kind != "viewport":
                by_kind.setdefault((e.kind, self.look(e)), []).append((i, e))
        for (kind, _look), rows in by_kind.items():
            if len(rows) < 2:
                continue
            boxed = []
            for i, e in rows:
                b = e.bounds()
                if b is not None:
                    boxed.append((b, i, e))
            boxed.sort(key=lambda r: (r[0][0], r[1]))
            known: dict = {}

            def shape(e):
                got = known.get(e.handle)
                if got is None:
                    drop = SKIP | set(PROPS.values())
                    got = known[e.handle] = {k: v for k, v in e.as_row().items() if k not in drop}
                return got

            for n, (b, i, e) in enumerate(boxed):
                if e.handle in self.gone:
                    continue
                for c, j, o in boxed[n + 1:]:
                    if c[0] - b[0] > self.tol:
                        break
                    if o.handle in self.gone or any(abs(b[k] - c[k]) > self.tol for k in (1, 2, 3)):
                        continue
                    if self.twins(kind, shape(e), shape(o)):
                        first, second = (e, o) if i < j else (o, e)
                        self.drop(second)
                        self.dropped += 1
                        if second is e:
                            break

    def twins(self, kind, a, b) -> bool:
        if _same(a, b, self.tol):
            return True
        if kind == "line":
            return _same([a["start"], a["end"]], [b["end"], b["start"]], self.tol)
        if kind == "lwpolyline":
            return any(_same(a, turned, self.tol) for way in (b, _backwards(b)) for turned in self.turns(a, way))
        return False

    def turns(self, a, b):
        yield b
        if a.get("closed") and b.get("closed") and len(a["vertices"]) == len(b["vertices"]):
            start = a["vertices"][0]["p"]
            for k, v in enumerate(b["vertices"]):
                if k and _same(list(start), list(v["p"]), self.tol):
                    yield {**b, "vertices": b["vertices"][k:] + b["vertices"][:k]}

    def touching(self, lo, hi, lo2, hi2) -> bool:
        shared = min(hi, hi2) - max(lo, lo2)
        return shared > self.tol if not self.ends else (shared >= -self.tol if self.overlap else abs(shared) <= self.tol)

    def lines(self, group) -> None:
        if len(group) < 2:
            return
        ox = sum(e.start[0] for e in group) / len(group)
        oy = sum(e.start[1] for e in group) / len(group)
        info = []
        buckets: dict = {}
        for i, e in enumerate(group):
            dx, dy = e.end[0] - e.start[0], e.end[1] - e.start[1]
            size = math.hypot(dx, dy)
            if size <= self.tol:
                info.append(None)
                continue
            ang = math.atan2(dy, dx) % math.pi
            mid = ((e.start[0] + e.end[0]) / 2 - ox, (e.start[1] + e.end[1]) / 2 - oy)
            info.append((size, dx / size, dy / size, mid))
            slot = int(ang / math.pi * SLICES) % SLICES
            buckets.setdefault(slot, []).append(i)
        tied = Joined(len(group))
        for slot, ids in buckets.items():
            pool = ids + (buckets.get((slot + 1) % SLICES) or [])
            if len(pool) < 2:
                continue
            ang = (slot + 1) * math.pi / SLICES
            nx, ny = -math.sin(ang), math.cos(ang)
            reach = max(info[i][0] for i in pool)
            rho = sorted((info[i][3][0] * nx + info[i][3][1] * ny, i) for i in pool)
            spread = math.sin(2 * math.pi / SLICES)
            for n, (r, i) in enumerate(rho):
                for r2, j in rho[n + 1:]:
                    if r2 - r > self.tol + spread * reach:
                        break
                    if r2 - r > self.tol + spread * (info[i][0] + info[j][0]):
                        continue
                    if tied.find(i) != tied.find(j) and self.in_line(group[i], info[i], group[j], info[j]):
                        tied.join(i, j)
        for ids in tied.sets():
            base = max(ids, key=lambda i: info[i][0])
            e = group[base]
            ux, uy = info[base][1], info[base][2]
            ends = [p for i in ids for p in (group[i].start, group[i].end)]
            ends.sort(key=lambda p: (p[0] - e.start[0]) * ux + (p[1] - e.start[1]) * uy)
            first, last = list(ends[0]), list(ends[-1])
            keep = min((group[i] for i in ids), key=lambda e: self.rank[e.handle])
            live = self.d.modify(keep.handle)
            live.start, live.end = first, last
            for i in ids:
                if group[i] is not keep:
                    self.drop(group[i])
                    self.merged += 1

    def in_line(self, a, ia, b, ib) -> bool:
        if ia[0] < ib[0]:
            a, ia, b, ib = b, ib, a, ia
        ux, uy = ia[1], ia[2]
        along = []
        for p in (b.start, b.end):
            px, py = p[0] - a.start[0], p[1] - a.start[1]
            if abs(px * uy - py * ux) > self.tol or abs(p[2] - a.start[2]) > self.tol:
                return False
            along.append(px * ux + py * uy)
        return abs(a.end[2] - a.start[2]) <= self.tol and self.touching(0.0, ia[0], min(along), max(along))

    def arcs(self, group) -> None:
        if len(group) < 2 or not any(e.kind == "arc" for e in group):
            return
        group.sort(key=lambda e: e.center[0])
        xs = [e.center[0] for e in group]
        done: set = set()
        for n, e in enumerate(group):
            if e.handle in done:
                continue
            ring = [o for o in group[n:bisect_left(xs, e.center[0] + self.tol * 1.000001 + 1e-300)] if o.handle not in done and math.dist(o.center, e.center) <= self.tol and abs(o.radius - e.radius) <= self.tol and list(o.normal) == list(e.normal)]
            if len(ring) < 2:
                continue
            done.update(o.handle for o in ring)
            whole = next((o for o in ring if o.kind == "circle"), None)
            if whole is not None:
                if self.overlap:
                    for o in ring:
                        if o is not whole and o.kind == "arc":
                            self.drop(o)
                            self.merged += 1
                continue
            self.sweep(ring)

    def sweep(self, ring) -> None:
        slack = self.tol / max(ring[0].radius, 1e-300)
        spans = []
        for e in ring:
            a = e.start_angle % TAU
            spans.append([a, a + ((e.end_angle - e.start_angle) % TAU or TAU), [e]])
        spans.sort(key=lambda s: s[0])
        out = [spans[0]]
        for s in spans[1:]:
            last = out[-1]
            if self.meets(last[1] - s[0], slack):
                last[1] = max(last[1], s[1])
                last[2] += s[2]
            else:
                out.append(s)
        if len(out) > 1 and self.meets(out[-1][1] - TAU - out[0][0], slack):
            head = out.pop(0)
            out[-1][1] = max(out[-1][1], head[1] + TAU)
            out[-1][2] += head[2]
        for a, b, owners in out:
            if len(owners) < 2:
                continue
            keep = min(owners, key=lambda e: self.rank[e.handle])
            if b - a >= TAU - slack:
                full = Circle(center=list(keep.center), radius=keep.radius)
                for f in ("layer", "color", "linetype", "lineweight", "ltscale", "transparency", "plot_style", "thickness", "normal"):
                    setattr(full, f, getattr(keep, f))
                self.d.replace(keep.handle, full)
            else:
                live = self.d.modify(keep.handle)
                live.start_angle, live.end_angle = a % TAU, b % TAU
            for e in owners:
                if e is not keep:
                    self.drop(e)
                    self.merged += 1

    def meets(self, shared, slack) -> bool:
        if self.overlap and self.ends:
            return shared >= -slack
        return shared > slack if self.overlap else abs(shared) <= slack


def clean(ctx, handles, tol=1e-6, ignore=(), overlap=True, ends=True) -> dict:
    if not (math.isfinite(tol) and tol >= 0):
        raise CommandError("The tolerance must be zero or more.")
    ignore = {str(x).lower() for x in ignore}
    strange = ignore - set(PROPS)
    if strange:
        raise CommandError("Properties to ignore can be: %s." % ", ".join(PROPS))
    work = Pass(ctx, handles, max(float(tol), 1e-12), ignore, overlap, ends)
    work.run()
    ctx.say("%d duplicate(s) deleted, %d overlapping object(s) merged." % (work.dropped, work.merged))
    return {"checked": len(work.rows), "deleted": work.dropped, "merged": work.merged}


@command("overkill", aliases=("dedupe",), group="modify", label="Delete Duplicate Objects", description="Delete objects that lie exactly on others and merge lines and arcs that overlap.", menu="Modify > Delete Duplicate Objects")
def overkill(ctx):
    s = yield ctx.select("Select objects")
    if s.kind != "selection" or not s.value:
        return
    mem = ctx.mem.setdefault("overkill", {"tol": 1e-6, "ignore": (), "overlap": True, "ends": True})
    while True:
        k = yield ctx.keyword("Clean up now or", ["Tolerance", "Ignore", "Overlaps", "Ends", "Done"], default="Done")
        if k.kind == "enter" or (k.kind == "keyword" and k.value == "Done"):
            break
        if k.kind != "keyword":
            return
        if k.value == "Tolerance":
            n = yield ctx.number("Enter the largest distance that still counts as the same place", default=mem["tol"], minimum=0.0)
            if n.kind == "number":
                mem["tol"] = n.value
        elif k.value == "Ignore":
            t = yield ctx.text("Enter properties to ignore, separated by commas, or None", default=",".join(mem["ignore"]) or "None")
            if t.kind == "text":
                words = [w.strip().lower() for w in str(t.value).split(",") if w.strip()]
                if words == ["none"]:
                    mem["ignore"] = ()
                elif set(words) <= set(PROPS):
                    mem["ignore"] = tuple(words)
                else:
                    ctx.say("Properties to ignore can be: %s." % ", ".join(PROPS))
        else:
            name = "overlap" if k.value == "Overlaps" else "ends"
            y = yield ctx.yesno("Merge lines and arcs that partly overlap" if name == "overlap" else "Merge lines and arcs that meet end to end", "Yes" if mem[name] else "No")
            if y.kind == "keyword":
                mem[name] = y.value == "Yes"
    clean(ctx, list(s.value), mem["tol"], mem["ignore"], mem["overlap"], mem["ends"])


@executes("overkill")
def overkill_exec(ctx, args):
    handles = [e.handle for e in ctx.visible_entities()] if args.get("all") else modify.targets(ctx, args)
    return clean(ctx, handles, float(args.get("tolerance", 1e-6)), args.get("ignore") or (), bool(args.get("overlaps", True)), bool(args.get("ends", True)))
