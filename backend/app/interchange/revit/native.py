"""Building elements made from what a Revit file says about its walls, floors, roofs, ceilings, columns, beams, doors and
windows. Every one is made by FormCAD's own rules and then held against the stored shape. One that differs is not made; the
caller keeps the stored shape instead."""

import math

import manifold3d as mf
import numpy as np

from app.building import model as M
from app.building import shapes, solids, types
from app.interchange.revit import fit
from app.interchange.revit import names as N
from app.interchange.revit.decode import ident

FOOT = N.FOOT
ROUNDS = 12
NEAR = 60.0


def r4(x: float) -> float:
    return round(float(x), 4)


class Native:
    """Works on one building header. `body` gives the solid of a stored element by its number, or None."""

    def __init__(self, h: dict, facts, storeys: dict, body, about, beside):
        self.beside = beside
        self.h = h
        self.f = facts
        self.at_level = storeys
        self.body = body
        self.about = about
        self.types = {}
        self.made = {}
        self.inside = {}
        self.why = {}

    def storey(self, level: int, z: float) -> dict:
        sid = self.at_level.get(level)
        if sid is None:
            below = [s for s in self.h["storeys"] if s["elevation"] <= z + 1.0]
            sid = (below[-1] if below else self.h["storeys"][0])["id"]
        return M.storey(self.h, sid)

    def type_id(self, kind: str, tid: int, name: str, given: dict) -> str:
        """The building type of a stored type, made at its first use."""
        key = (kind, tid if tid > 0 else name, repr(sorted(given.items(), key=lambda r: r[0])))
        got = self.types.get(key)
        if got is None:
            raw = {"kind": kind, "name": types.free_name(self.h, kind, name[:76] or kind.capitalize()), **given}
            psets = self.f.type_params(tid)
            for k, field in (("Description", "description"), ("Manufacturer", "manufacturer"), ("Fire Rating", "fire"), ("Keynote", "keynote")):
                if psets.get(k):
                    raw[field] = str(psets[k])
            got = self.types[key] = types.add(self.h, raw)["id"]
        return got

    def layered(self, kind: str, tid: int, thickness: float) -> dict:
        """Type and layers of a wall, floor, roof or ceiling. The layers count only when they add up to the stored thickness."""
        rows = [l for l in self.f.layers(tid) if l["thickness"] >= 0.1][:16]
        name = self.f.label(tid)
        if rows and abs(sum(l["thickness"] for l in rows) - thickness) < 0.5:
            given = {"layers": rows}
        else:
            given = {"thickness": r4(thickness), "material": rows[0]["material"] if len(rows) == 1 else "By category"}
        return {"type": self.type_id(kind, tid, name, given), **given}

    def put(self, num: int, raw: dict) -> dict | None:
        try:
            e = M.add(self.h, raw)
        except (M.BuildingError, KeyError, ValueError, TypeError) as err:
            self.why[num] = str(err)
            return None
        self.made.setdefault(num, []).append(e["id"])
        return e

    def drop(self, num: int) -> None:
        for eid in self.made.pop(num, []):
            self.h["elements"].pop(eid, None)

    # walls

    def wall_line(self, o) -> dict | None:
        """The middle line of a wall, turned so that the first layer of its type lies to the right, where FormCAD puts it."""
        line = self.stored_line(o)
        if line and not o.get("m_isFlipped"):
            line = {"start": line["end"], "end": line["start"], "bulge": -line["bulge"], "u": None if line["u"] is None else -line["u"]}
        return line

    def stored_line(self, o) -> dict | None:
        c = ((o or {}).get("m_pCurveDriver") or {}).get("m_pCrv")
        kind = getattr(c, "kind", "")
        if kind == "GLine":
            p, u, e = np.asarray(c["m_origin"]) * FOOT, np.asarray(c["m_dirVec"], float), c["m_endParams"]
            if abs(u[2]) > 1e-9 or e[1] - e[0] < 0.01:
                return None
            u = u / np.linalg.norm(u)
            a, b = p + u * e[0] * FOOT, p + u * e[1] * FOOT
            return {"start": a[:2], "end": b[:2], "bulge": 0.0, "u": u[:2]}
        if kind == "GArc":
            return arc_line(c)
        return None

    def steady(self, num: int, make, *args):
        """One damaged element keeps its stored shape; the others go on."""
        try:
            return make(*args)
        except (ArithmeticError, AttributeError, LookupError, RuntimeError, TypeError, ValueError, np.linalg.LinAlgError):
            self.drop(num)
            self.why[num] = "damaged values"
            return None

    def walls(self, rows: list, hosted: dict) -> None:
        """rows: number, record, type, level. hosted: the openings that doors and windows cut, by the number of their wall."""
        jobs = {}
        for num, o, tid, level in rows:
            line = self.wall_line(o)
            s = self.body(num)
            t = sum(l["thickness"] for l in self.f.layers(tid))
            if line is None or s is None or t < 1.0 or int(o.get("m_wallCrossSection", 1)) != 1:
                self.why[num] = "no straight or round line" if line is None else "open shape" if s is None else "no layers or a slanted section"
                continue
            job = self.steady(num, self.wall_job, num, o, tid, level, line, s, t, hosted.get(num) or [])
            if job:
                jobs[num] = job
        state = {num: 0 for num in jobs}
        around = near(jobs)
        checked = {}
        for _ in range(ROUNDS):
            for num, job in jobs.items():
                want = state[num]
                if job.get("shown") != want:
                    self.drop(num)
                    job["shown"] = want
                    if want < len(job["ways"]) and not self.wall_put(num, job, job["ways"][want]):
                        self.drop(num)
                        state[num] += 1
                        job["shown"] = None
            if any(job.get("shown") != state[num] for num, job in jobs.items()):
                continue
            sh = solids.Shapes(self.h)
            now = {num: sh.solid(self.h["elements"][self.made[num][0]]) for num in jobs if num in self.made}
            changed = False
            for num, job in jobs.items():
                if num not in now:
                    continue
                key = (state[num], sh.key(self.h["elements"][self.made[num][0]]), tuple(state[k] for k in around[num]))
                if checked.get(num) == key:
                    continue
                if self.wall_fits(now[num], job["solid"], [now.get(k, jobs[k]["solid"]) for k in around[num]], [jobs[k]["solid"] for k in around[num]]):
                    checked[num] = key
                else:
                    state[num] += 1
                    changed = True
            if not changed:
                break
        else:
            for num in jobs:
                if num in self.made and checked.get(num) is None:
                    self.drop(num)
        for num in jobs:
            if num not in self.made:
                self.why[num] = "its shape differs from a plain wall"

    @staticmethod
    def wall_fits(mine, stored, beside, stored_beside) -> bool:
        """Two walls that meet may share the corner in another way, so a piece that the neighbour fills does not count."""
        if isinstance(mine, tuple) or mine.is_empty():
            return False
        for a, b, others in ((mine, stored, stored_beside), (stored, mine, beside)):
            for p in fit.rest(a, b):
                left = [p]
                for o in others:
                    left = [q for x in left for q in fit.rest(x, o)]
                    if not left:
                        break
                if left:
                    return False
        return True

    def wall_job(self, num, o, tid, level, line, s, t, openings) -> dict | None:
        z0, z1 = s.bounding_box()[2], s.bounding_box()[5]
        st = self.storey(level, z0)
        base = st["elevation"] + float(self.f.plain(o, -1001108) or 0.0) * FOOT
        up = ident(o.get("m_upToLevelId"))
        high = float(self.f.plain(o, -1001105) or 0.0) * FOOT
        top = None
        if up in self.at_level:
            top = {"storey": self.at_level[up], "offset": r4(float(self.f.plain(o, -1001109) or 0.0) * FOOT)}
            told = M.storey(self.h, top["storey"])["elevation"] + top["offset"]
        else:
            told = base + high
        L = math.dist(line["start"], line["end"])
        raw = {"kind": "wall", "storey": st["id"], "start": [r4(c) for c in line["start"]], "end": [r4(c) for c in line["end"]], "bulge": line["bulge"], "thickness": t,
               "offset": r4(base - st["elevation"]), "height": r4(max(told - base, high, 1.0)), **self.layered("wall", tid, t)}
        if top and told - base > 1.0:
            raw["top"] = top
            raw["height"] = r4(told - base)
        ways = []
        if line["bulge"]:
            ways.append((raw, []))
            return {"solid": s, "ways": ways, "box": s.bounding_box()}
        u = line["u"]
        openings = [{**q, "rect": along(q["corners"], line["start"], u) if q.get("corners") is not None else None} for q in openings]
        flat = fit.turned(s, [u[0], u[1], 0.0], [0.0, 0.0, 1.0], [u[1], -u[0], 0.0], [line["start"][0], line["start"][1], 0.0]).project()
        cut = mf.CrossSection([[(a, c), (b, c), (b, d), (a, d)] for a, c, b, d in (q["rect"] for q in openings if q["rect"])], mf.FillRule.Positive) if any(q["rect"] for q in openings) else None
        whole = flat + cut if cut is not None else flat
        outer, holes = fit.parts(whole)
        if len(outer) != 1:
            self.why[num] = "a wall in several pieces"
            return None
        gaps = [fit.box_of(r[::-1]) for r in holes]
        if any(g is None for g in gaps):
            self.why[num] = "an opening that is not a rectangle"
            return None
        loose = [q for q in openings if not q["rect"] and q.get("middle") is not None]
        openings = [q for q in openings if q["rect"]]
        extra = []
        for g in gaps:
            for q in loose:
                m = along([q["middle"]], line["start"], u)
                if g[0] < m[0] < g[2] and g[1] < m[1] < g[3]:
                    openings.append({**q, "rect": g})
                    loose.remove(q)
                    break
            else:
                extra.append({"rect": g, "num": None})
        s0, s1 = min(p[0] for p in outer[0]), max(p[0] for p in outer[0])
        low = min(p[1] for p in outer[0])
        for way in ("join", "butt"):
            a, b = (0.0, L) if way == "join" else (s0, s1)
            r = {**raw}
            if way == "butt":
                r.update(start=[r4(line["start"][0] + u[0] * a), r4(line["start"][1] + u[1] * a)], end=[r4(line["start"][0] + u[0] * b), r4(line["start"][1] + u[1] * b)], unjoined=True)
            holes_here = [{**q, "rect": (q["rect"][0] - a, q["rect"][1], q["rect"][2] - a, q["rect"][3])} for q in openings + extra if q["rect"]]
            ways.append((r, holes_here))
            zb = min(base, low) if low < base - 0.5 else base
            reach = max(3.0 * t, 700.0) if way == "join" else 0.0
            ring = []
            for x, z in outer[0]:
                x -= a
                if x < min(reach, L / 3.0) and (x < 1.0 or self.at_end(outer[0], x + a, low)):
                    x = 0.0
                elif x > (b - a) - min(reach, L / 3.0) and (x > b - a - 1.0 or self.at_end(outer[0], x + a, low)):
                    x = b - a
                ring.append([r4(min(max(x, 0.0), b - a)), r4(max(z - zb, 0.0))])
            ring = [p for i, p in enumerate(ring) if p != ring[i - 1]]
            if len(ring) >= 3 and abs(fit.area(ring)) > 100.0:
                shaped = {**r, "offset": r4(zb - st["elevation"]), "shape": ring}
                ways.append((shaped, holes_here))
        return {"solid": s, "ways": ways, "box": s.bounding_box()}

    @staticmethod
    def at_end(ring, x: float, low: float) -> bool:
        """Whether a place along the wall is where its outline begins or ends."""
        xs = [p[0] for p in ring]
        return abs(x - min(xs)) < 1.0 or abs(x - max(xs)) < 1.0

    def wall_put(self, num, job, way) -> bool:
        raw, holes = way
        psets = self.about(num)
        w = self.put(num, {**raw, "name": psets[0], "psets": psets[1]})
        if w is None:
            return False
        zb = M.base_z(self.h, w)
        for q in holes:
            x0, z0, x1, z1 = q["rect"]
            z0 = max(z0, zb)
            if x1 - x0 < 50.0 or z1 - z0 < 50.0:
                return False
            rec = {"kind": q.get("kind") or "opening", "host": w["id"], "at": r4((x0 + x1) / 2.0), "width": r4(x1 - x0), "height": r4(z1 - z0), "sill": r4(z0 - zb)}
            if q["num"] is not None:
                name, sets = self.about(q["num"])
                rec.update(name=name, psets=sets)
            if rec["kind"] in M.HOSTED:
                if rec["kind"] == "door":
                    rec.update(swing(q.get("arcs") or (), self.frame(w, rec), rec["width"]))
                given = {**q["given"], **({"leaves": 2} if rec.get("leaves") == 2 else {})}
                rec["type"] = self.type_id(rec["kind"], q["type"], name, {"width": rec["width"], "height": rec["height"], **given})
                rec.update(given)
                rec["own"] = ["sill"] if rec["kind"] == "window" else []
                rec["look"] = q["look"](w, rec)
            try:
                e = M.add(self.h, rec)
            except (M.BuildingError, KeyError, ValueError, TypeError):
                return False
            if any(abs(e[k] - rec[k]) > 0.01 for k in ("at", "width", "height", "sill")):
                self.h["elements"].pop(e["id"], None)
                return False
            self.made[num].append(e["id"])
            if q["num"] is not None:
                self.inside[q["num"]] = e["id"]
        return True

    def frame(self, wall: dict, rec: dict) -> np.ndarray:
        """Along the wall, to its left, up, and the middle of the sill, as columns."""
        return np.asarray(shapes.in_opening(self.h, wall, rec), float).reshape(3, 4)

    # floors, roofs, ceilings

    def plate(self, num: int, o, tid: int, level: int, kind: str) -> bool:
        s = self.body(num)
        got = fit.prism(s) if s is not None else None
        if got is None:
            self.why[num] = "open shape" if s is None else "not a flat plate"
            return self.sloped(num, o, tid, level, s) if kind == "roof" and s is not None else False
        cs, z0, z1 = got
        outer, holes = fit.parts(cs)
        if len(outer) != 1 or len(outer[0]) > M.MAX_POINTS or len(holes) > 200:
            self.why[num] = "a plate in several pieces"
            return False
        st = self.storey(level, z1)
        lay = self.layered(kind, tid, z1 - z0)
        name, psets = self.about(num)
        raw = {"kind": kind, "storey": st["id"], "outline": [[r4(x), r4(y)] for x, y in outer[0]], "name": name, "psets": psets, **lay}
        if kind == "slab":
            raw["offset"] = r4(z1 - st["elevation"])
        elif kind == "roof":
            raw.update(offset=r4(z0 - st["elevation"]), roof="flat", slope=0)
        else:
            low = min(0.0, z0 - st["elevation"] - 1.0)
            raw.update(offset=r4(low), height=r4(z0 - st["elevation"] - low))
        e = self.put(num, raw)
        if e is None:
            return False
        return self.punch(num, e, holes) and self.confirm(num, s)

    def punch(self, num: int, host: dict, holes: list) -> bool:
        for r in holes:
            try:
                q = M.add(self.h, {"kind": "opening", "host": host["id"], "outline": [[r4(x), r4(y)] for x, y in r[::-1]]})
            except (M.BuildingError, KeyError, ValueError):
                self.drop(num)
                return False
            self.made[num].append(q["id"])
        return True

    def confirm(self, num: int, stored, shared: bool = False) -> bool:
        """Keeps an element only when its own solid is the stored one. With shared, it may reach into a column, floor or wall
        beside it that took a piece out of the stored shape."""
        eid = self.made[num][0]
        got = Alone(self.h, [self.h["elements"][i] for i in self.made[num]]).solid(self.h["elements"][eid])
        if not isinstance(got, tuple) and not got.is_empty():
            if fit.same(got, stored):
                return True
            if shared and not fit.rest(stored, got):
                left = fit.rest(got, stored)
                for k in self.beside(num):
                    o = self.body(k)
                    left = [q for p in left for q in fit.rest(p, o)] if o is not None else left
                    if not left:
                        return True
        self.drop(num)
        self.why[num] = "its shape differs from a plain element"
        return False

    def sloped(self, num: int, o, tid: int, level: int, s) -> bool:
        """A roof of even slopes that all start at one height: a single slope, a gable or a hip."""
        m = s.to_mesh64()
        v, t = np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts, np.int64)
        n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
        size = np.linalg.norm(n, axis=1)
        n = n / np.maximum(size, 1e-12)[:, None]
        under = [i for i in range(len(t)) if n[i, 2] < -0.05 and size[i] > 1.0]
        planes = []
        for i in under:
            d = float(n[i] @ v[t[i, 0]])
            for p in planes:
                if np.abs(p[0] - n[i]).max() < 1e-3 and abs(p[1] - d) < 2.0:
                    p[2] += size[i]
                    break
            else:
                planes.append([n[i], d, size[i]])
        self.why[num] = "not a roof of even slopes"
        if not planes or len(planes) > 40:
            return False
        outer, holes = fit.parts(s.project())
        if len(outer) != 1:
            return False
        ring = outer[0]
        lean = [math.degrees(math.acos(min(1.0, -p[0][2]))) for p in planes]
        if min(lean) < 0.5 or max(lean) > 75.0:
            return False
        t_ = sum(l["thickness"] for l in self.f.layers(tid))
        if t_ < 1.0:
            return False
        st = self.storey(level, s.bounding_box()[2])
        name, psets = self.about(num)

        def z_at(p, q):
            return (p[1] - p[0][0] * q[0] - p[0][1] * q[1]) / p[0][2]

        def eave(p):
            """The side of the outline that runs level at the foot of a plane."""
            best = None
            for i in range(len(ring)):
                a, b = ring[i], ring[(i + 1) % len(ring)]
                za, zb = z_at(p, a), z_at(p, b)
                if abs(za - zb) < 2.0 and math.dist(a, b) > 100.0 and (best is None or za < best[1]):
                    best = (i, za)
            return best

        feet = [eave(p) for p in planes]
        if any(f is None for f in feet):
            return False
        raw = {"kind": "roof", "storey": st["id"], "outline": [[r4(x), r4(y)] for x, y in ring], "name": name, "psets": psets, **self.layered("roof", tid, t_)}
        if len(planes) == 1:
            raw.update(roof="single", slope=round(lean[0], 6), edge=feet[0][0], offset=r4(feet[0][1] - st["elevation"]))
        else:
            if max(f[1] for f in feet) - min(f[1] for f in feet) > 2.0:
                return False
            edges = [{"gable": True} for _ in ring]
            for p, f, a in zip(planes, feet, lean):
                for i in range(len(ring)):
                    if abs(z_at(p, ring[i]) - f[1]) < 2.0 and abs(z_at(p, ring[(i + 1) % len(ring)]) - f[1]) < 2.0:
                        edges[i] = {"slope": round(a, 6)}
            raw.update(roof="gable" if any("gable" in e for e in edges) else "hip", slope=round(lean[0], 6), edges=edges, offset=r4(feet[0][1] - st["elevation"]))
        e = self.put(num, raw)
        return e is not None and self.punch(num, e, holes) and self.confirm(num, s)

    # columns and beams

    def column(self, num: int, o, tid: int, level: int) -> bool:
        s = self.body(num)
        if s is None:
            self.why[num] = "open shape"
            return False
        t = ((o or {}).get("m_pInstanceInfo") or {}).get("m_Trf")
        x = np.asarray(t["m_3x3"], float)[:, 0] if t else np.array([1.0, 0.0, 0.0])
        if abs(x[2]) > 1e-6:
            x = np.array([1.0, 0.0, 0.0])
        x = x / np.linalg.norm(x)
        b = s.bounding_box()
        c = [(b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0, 0.0]
        q = fit.turned(s, x, [-x[1], x[0], 0.0], [0.0, 0.0, 1.0], c)
        got = self.middle(q)
        p, turn, (mx, my) = fit.profile_turned(got[0]) if got else (None, 0.0, (0.0, 0.0))
        if p is None:
            self.why[num] = "not a straight column of a known section"
            return False
        st = self.storey(level, got[1])
        mat = self.material(num, tid)
        name, psets = self.about(num)
        p["name"] = self.f.label(tid)[:60]
        raw = {"kind": "column", "storey": st["id"], "at": [r4(c[0] + x[0] * mx - x[1] * my), r4(c[1] + x[1] * mx + x[0] * my)], "rotation": round((math.degrees(math.atan2(x[1], x[0])) + turn) % 360.0, 6),
               "offset": r4(got[1] - st["elevation"]), "height": r4(got[2] - got[1]), "profile": p, "material": mat, "grade": "-", "name": name, "psets": psets}
        raw["type"] = self.type_id("column", tid, name, {"profile": p, "material": mat, "grade": "-"})
        return self.put(num, raw) is not None and self.confirm(num, s, True)

    @staticmethod
    def middle(q):
        """The section halfway along an upright solid, with its bottom and top."""
        b = q.bounding_box()
        cs = q.slice((b[2] + b[5]) / 2.0)
        return None if cs.is_empty() or b[5] - b[2] < 10.0 else (cs, b[2], b[5])

    def beam(self, num: int, o, tid: int, level: int) -> bool:
        s = self.body(num)
        c = ((o or {}).get("m_pCurveDriver") or {}).get("m_pCrv")
        if s is None or getattr(c, "kind", "") != "GLine":
            self.why[num] = "open shape" if s is None else "not a straight beam"
            return False
        t = np.asarray(c["m_dirVec"], float)
        t = t / np.linalg.norm(t)
        side = np.cross([0.0, 0.0, 1.0], t)
        if np.linalg.norm(side) < 0.05:
            self.why[num] = "a member that stands upright"
            return False
        side /= np.linalg.norm(side)
        up = np.cross(t, side)
        org = np.asarray(c["m_origin"], float) * FOOT
        got = self.middle(fit.turned(s, side, up, t, org))
        p = fit.profile(got[0]) if got else None
        if p is None:
            self.why[num] = "not a known section"
            return False
        mx, my = p.pop("mid")
        tries = [(p, my)]
        told = sorted({v for k, v in self.f.type_params(tid).items() if k.endswith("(mm)") and isinstance(v, float)}, reverse=True)
        if p["kind"] == "rect" and not any(abs(v - p["d"]) < 0.5 for v in told):
            deep = [v for v in told if p["d"] + 1.0 < v < 4.0 * p["d"]][:4]
            tries = [({**p, "d": round(v, 3)}, my + k * (v - p["d"]) / 2.0) for v in deep for k in (1.0, -1.0)] + tries
        mat = self.material(num, tid)
        name, psets = self.about(num)
        for q, y in tries:
            q["name"] = self.f.label(tid)[:60]
            mid = org + side * mx + up * y
            a, b = mid + t * got[1], mid + t * got[2]
            st = self.storey(level, min(a[2], b[2]))
            half = q["d"] / 2.0
            raw = {"kind": "beam", "storey": st["id"], "start": [r4(a[0]), r4(a[1])], "end": [r4(b[0]), r4(b[1])], "z": r4(a[2] + half - st["elevation"]), "z2": r4(b[2] + half - st["elevation"]),
                   "profile": q, "material": mat, "grade": "-", "name": name, "psets": psets}
            before = set(self.h["types"])
            key = len(self.types)
            raw["type"] = self.type_id("beam", tid, name, {"profile": q, "material": mat, "grade": "-"})
            if self.put(num, raw) is not None and self.confirm(num, s, True):
                return True
            if len(self.types) > key:
                self.types.popitem()
                for x in set(self.h["types"]) - before:
                    del self.h["types"][x]
        self.why[num] = "cut or notched ends"
        return False

    def material(self, num: int, tid: int) -> str:
        sets = self.about(num)[1]
        for part in ("Parameters", "Type parameters"):
            v = (sets.get(part) or {}).get("Structural Material")
            if v:
                return str(v)[:60]
        return "By category"


class Alone(solids.Shapes):
    """The shapes of a few elements as if nothing else stood in the building, so that one check does not cost a whole model."""

    def __init__(self, h: dict, elements: list):
        few = {**h, "elements": {e["id"]: e for e in elements}}
        super().__init__(few)


def arc_line(c) -> dict | None:
    """A round wall's line: ends and bulge, from centre, radius, axes and angles."""
    try:
        o, x, y = np.asarray(c["m_center"], float), np.asarray(c["m_xVec"], float), np.asarray(c["m_yVec"], float)
        r = float(c["m_radius"])
        a0, a1 = (float(v) for v in c["m_endParams"])
    except (KeyError, TypeError, ValueError):
        return None
    if abs(x[2]) > 1e-9 or abs(y[2]) > 1e-9 or not 0.001 < a1 - a0 < 1.95 * math.pi:
        return None
    p, q = ((o + r * (math.cos(a) * x + math.sin(a) * y)) * FOOT for a in (a0, a1))
    turn = 1.0 if x[0] * y[1] - x[1] * y[0] > 0 else -1.0
    b = math.tan((a1 - a0) / 4.0) * turn
    return {"start": p[:2], "end": q[:2], "bulge": b, "u": None} if abs(b) <= 1.0 else None


def swing(arcs, frame, width: float) -> dict:
    """The hinge side and the side a door opens to, from the quarter circles of its plan picture. Without one, or with
    leaves that open both ways, the door is drawn without a swing."""
    found = set()
    for hinge, middle, radius in arcs:
        if radius < 0.35 * width:
            continue
        a, b = (frame[:, :3].T @ (np.asarray(p, float) - frame[:, 3]) for p in (hinge, middle))
        if abs(abs(a[0]) - width / 2.0) < 0.15 * width:
            found.add((a[0] < 0, b[1] > a[1]))
    ways = {f[1] for f in found}
    if len(ways) != 1:
        return {"swing": "none"}
    side = {} if ways == {True} else {"side": "right"}
    return {"swing": "left", "leaves": 2, **side} if len(found) == 2 else {"swing": "left" if found.pop()[0] else "right", **side}


def along(points, start, u) -> tuple:
    """The box of points in the plane of a wall: from its start along it, and up."""
    p = np.asarray(points, float).reshape(-1, 3)
    s = (p[:, 0] - start[0]) * u[0] + (p[:, 1] - start[1]) * u[1]
    return float(s.min()), float(p[:, 2].min()), float(s.max()), float(p[:, 2].max())


def near(jobs: dict) -> dict:
    """For every wall the others whose boxes touch its own."""
    out = {}
    rows = list(jobs.items())
    boxes = np.asarray([j["box"] for _n, j in rows], float).reshape(-1, 6)
    for i, (num, _job) in enumerate(rows):
        b = boxes[i]
        hit = np.all(boxes[:, :3] <= b[3:] + NEAR, axis=1) & np.all(boxes[:, 3:] >= b[:3] - NEAR, axis=1)
        out[num] = [rows[k][0] for k in np.nonzero(hit)[0] if k != i]
    return out
