"""A Revit project as a FormCAD BIM project: storeys, grid, types, native elements where their shape is proved, and the
stored shape with all its data for every other element."""

import hashlib

import numpy as np

from app.building import authoring, forms, shapes
from app.building import model as M
from app.interchange.revit import bars, fit, native
from app.interchange.revit import names as N
from app.interchange.revit.decode import ident
from app.interchange.revit.picture import transform
from app.meshes import store as mesh_store
from app.meshes.core import Mesh

FOOT = N.FOOT
CHUNK = 2_000_000
MAX_TRIANGLES = 12_000_000
MAX_DEPTH = 24
MAX_FEET = 1_000_000.0
BORDER = -2000896
LIGHT_SOURCE = -2001121
MASSES = (-2003400, -2003404)
GREY = (200, 200, 200)
WALLS, PLATES = ("BasicWallType",), {"Floors": "slab", "Roofs": "roof", "Ceilings": "ceiling"}
JOINING = ("Walls", "Floors", "Structural columns", "Columns", "Structural framing", "Structural foundations")
OPENINGS = {"Doors": "door", "Windows": "window"}
TALL = 3000.0


class Shelf:
    """Puts many small meshes into a few big ones, each distinct mesh once."""

    def __init__(self, d):
        self.d = d
        self.rows, self.nv, self.nt = [], 0, 0
        self.seen = {}
        self.names = {}

    def put(self, v, t) -> dict:
        v = np.round(np.asarray(v, np.float64), 4) + 0.0
        t = np.asarray(t, np.int32)
        key = hashlib.sha1(v.tobytes() + b"|" + t.tobytes()).digest()
        got = self.seen.get(key)
        if got is None:
            if self.nt + len(t) > CHUNK and self.nt:
                self.close()
            got = self.seen[key] = {"blob": "%024x" % len(self.names), "v": [self.nv, self.nv + len(v)], "t": [self.nt, self.nt + len(t)]}
            self.rows.append((v, t))
            self.nv += len(v)
            self.nt += len(t)
        return {k: list(x) if isinstance(x, list) else x for k, x in got.items()}

    def close(self) -> None:
        self.names["%024x" % len(self.names)] = mesh_store.put(self.d, mesh_store.pack(Mesh(np.concatenate([v for v, _t in self.rows]), np.concatenate([t for _v, t in self.rows])))) if self.rows else ""
        self.rows, self.nv, self.nt = [], 0, 0

    def settle(self, h: dict) -> None:
        """Gives every element the name of the big mesh that its shape went into."""
        self.close()
        for e in h["elements"].values():
            for m in (e.get("mesh"), (e.get("look") or {}).get("mesh")):
                if forms.stored(m):
                    m["blob"] = self.names[m["blob"]]


class Build:
    def __init__(self, d, facts, report):
        self.d = d
        self.f = facts
        self.m = facts.model
        self.report = report
        self.h = M.blank()
        self.h["storeys"], self.h["nstorey"] = [], 0
        self.levels = {}
        self.shelf = Shelf(d)
        self.rows = {}
        self.solids = {}
        self.told = {}
        self.table = {}
        self.seen = set()
        self.placed = {}
        self.lacking = []
        self.total = 0
        self.failed = self.lost = 0
        self.late = {}

    # storeys and grid

    def storeys(self) -> None:
        rows = sorted((round(z * FOOT, 4), n, num) for num, (n, z) in self.m.levels.items() if num in self.f.reader.own and abs(z) * FOOT < M.LIMIT)
        flat = []
        for z, name, num in rows:
            if flat and z - flat[-1][0] < 1.0:
                flat[-1][2].append(num)
                self.report.note('The level "%s" lies at the height of "%s", so both are one storey.' % (name, flat[-1][1]))
            elif len(flat) < M.MAX_STOREYS:
                flat.append((z, name, [num]))
        if not flat:
            flat = [(0.0, "Level 0", [])]
        for i, (z, name, nums) in enumerate(flat):
            high = flat[i + 1][0] - z if i + 1 < len(flat) else (z - flat[i - 1][0] if i else TALL)
            s = M.add_storey(self.h, name, z, min(max(high, 1.0), 1e5))
            for n in nums:
                self.levels[n] = s["id"]

    def grid(self) -> int:
        made = 0
        for num, kind in self.f.reader.own.items():
            if kind != "Grid":
                continue
            o = self.f.get(num) or {}
            s, name = o.get("m_pSurface"), str(o.get("m_text") or "")
            try:
                if s.kind != "Plane":
                    raise ValueError
                org, x = np.asarray(s["m_origin"], float) * FOOT, np.asarray(s["m_xVec"], float)
                lo, hi = (float(c[0]) * FOOT for c in s["m_Envelope"]["m_corners"]) if isinstance(s["m_Envelope"], dict) else (float(c[0]) * FOOT for c in s["m_Envelope"])
                a, b = org + x * lo, org + x * hi
                if len(name) > 8 or any(g["name"] == name for g in self.h["grids"]):
                    self.report.note('The grid line "%s" keeps the first eight letters of its name, and a name can stand only once.' % name)
                if any(g["name"] == name[:8] for g in self.h["grids"]):
                    raise ValueError
                if abs(x[0]) < 1e-9 or abs(x[1]) < 1e-9:
                    axis, i = ("x", 1) if abs(x[0]) < 1e-9 else ("y", 0)
                    M.add_grid(self.h, name, axis, round(float(a[1 - i]), 4), round(float(min(a[i], b[i])), 4), round(float(max(a[i], b[i])), 4))
                else:
                    authoring.add_line(self.h, name, a[:2].round(4).tolist(), b[:2].round(4).tolist())
                made += 1
            except (AttributeError, KeyError, TypeError, ValueError, M.BuildingError):
                self.report.drop("grid line")
        return made

    # stored shapes

    def look(self, mat) -> tuple:
        num = mat[1]
        if num in self.m.styles:
            num = self.m.styles[num][0]
        got = self.m.materials.get(num)
        return (num, got[1], got[0]) if got else (-1, GREY, "")

    def gather(self, parts, At, trail, out, seen) -> None:
        if id(parts) not in seen:
            seen.add(id(parts))
            self.failed += parts.failed
        flip = np.linalg.det(At[:3, :3]) < 0
        for mat, own, v, t in parts.meshes:
            if self.m.styles.get(own, (0, own))[1] in (LIGHT_SOURCE, BORDER):
                continue
            self.total += len(t)
            if self.total > MAX_TRIANGLES:
                from app.interchange.errors import InterchangeError

                raise InterchangeError("The model holds more than %d million triangles." % (MAX_TRIANGLES // 1_000_000), "too_large")
            w = v @ At[:3, :3].T + At[:3, 3]
            if not np.all(np.abs(w) < MAX_FEET):
                self.failed += 1
                continue
            out.append((self.look(mat), w * FOOT, t[:, ::-1] if flip else t))
        for num, at, _own in parts.places:
            sub = self.m.symbols.get(num)
            if sub is None:
                self.lost += 1
            elif num not in trail and len(trail) < MAX_DEPTH:
                self.gather(sub, At @ at, trail + (num,), out, seen)

    def pieces(self, e) -> list:
        """The stored shape of an element, one piece for each material, in millimetres."""
        got = self.rows.get(e.id)
        if got is None:
            raw = []
            self.gather(e.parts, np.eye(4), (), raw, self.seen)
            by = {}
            for look, v, t in raw:
                by.setdefault(look, []).append((v, t))
            got = []
            for look, rows in by.items():
                at, vs, ts = 0, [], []
                for v, t in rows:
                    vs.append(v)
                    ts.append(np.asarray(t, np.int64) + at)
                    at += len(v)
                got.append((look, np.concatenate(vs), np.concatenate(ts)))
            self.rows[e.id] = got
        return got

    def body(self, num: int):
        if num not in self.solids:
            self.solids[num] = fit.solid([(v, t) for _look, v, t in self.pieces(self.m.elements[num])])
        return self.solids[num]

    def box(self, num: int) -> tuple:
        rows = self.pieces(self.m.elements[num])
        return (*np.min([v.min(axis=0) for _l, v, _t in rows], axis=0).tolist(), *np.max([v.max(axis=0) for _l, v, _t in rows], axis=0).tolist())

    def beside(self, num: int) -> list:
        """The walls, floors, columns and beams whose boxes touch the box of an element."""
        b = np.asarray(self.box(num))
        hit = np.all(self.boxes[:, :3] <= b[3:] + 1.0, axis=1) & np.all(self.boxes[:, 3:] >= b[:3] - 1.0, axis=1)
        return [self.solid_ones[i] for i in np.nonzero(hit)[0] if self.solid_ones[i] != num]

    def is_mass(self, e) -> bool:
        for num in [x[1] for x in e.parts.meshes] + [x[2] for x in e.parts.places]:
            style = self.m.styles.get(num)
            if (style[1] if style else num) in MASSES:
                return True
        return False

    # data

    def about(self, num: int) -> tuple:
        """Name and property sets of an element."""
        got = self.told.get(num)
        if got is None:
            e = self.m.elements.get(num)
            o = self.f.get(num)
            tid, cat, level = self.table[num] if num in self.table else (self.f.type_of(o), "", -1)
            words = [w for w in (self.f.label(self.f.family(tid)), self.f.label(tid)) if w]
            name = " ".join(dict.fromkeys(words)) or cat or (e.kind if e else "Element")
            got = self.told[num] = (name[:120], self.f.about(num, tid, cat, level, o))
        return got[0], {k: dict(v) for k, v in got[1].items()}

    def level_of(self, e, o) -> int:
        for key in ("m_assocLevelId", "m_scheduleOnlyLevelId", "m_bottomId", "m_refLevelId", "m_levelId"):
            n = ident(o.get(key)) if o and key in o else -1
            if n in self.levels:
                return n
        c = (o or {}).get("m_pCurveDriver") or {}
        n = ident(c.get("m_refLevelId")) if "m_refLevelId" in c else -1
        if n in self.levels:
            return n
        host = ident(o.get("m_hostId")) if o and "m_hostId" in o else -1
        if host > 0 and host != e.id:
            n = ident((self.f.get(host) or {}).get("m_assocLevelId"))
            if n in self.levels:
                return n
        return -1

    def cut(self, num: int, o, tid: int, cat: str) -> dict:
        """What a door or window cuts out of its wall."""
        info = o.get("m_pInstanceInfo") or {}
        out = {"num": num, "type": tid, "kind": OPENINGS.get(cat, "opening"), "corners": None, "middle": None, "given": {}}
        real = self.f.get(ident(info.get("m_symbolId"))) or {}
        loops = real.get("m_pCutLoops") or (self.f.get(tid) or {}).get("m_pCutLoops") or []
        e = self.m.elements.get(num)
        rows = self.pieces(e) if e is not None else []
        if rows:
            allv = np.concatenate([v for _l, v, _t in rows])
            out["middle"] = (allv.min(axis=0) + allv.max(axis=0)) / 2.0
        if len(loops) == 1 and info.get("m_Trf"):
            c = loops[0].get("m_curves") or []
            if len(c) == 4 and all(getattr(x, "kind", "") == "GLine" for x in c):
                pts = np.asarray([np.asarray(x["m_origin"], float) + np.asarray(x["m_dirVec"], float) * k for x in c for k in x["m_endParams"]])
                R = np.asarray(info["m_Trf"]["m_3x3"], float)
                out["corners"] = (pts @ R.T + np.asarray(info["m_Trf"]["m_or"], float)) * FOOT
        if out["kind"] != "opening":
            sets = self.f.type_params(tid)
            mat = sets.get("Door Material") or sets.get("Frame Material") or sets.get("Frame")
            out["given"] = {"material": str(mat)[:60] if mat and not isinstance(mat, bool) else "By category"}
        if out["kind"] == "door" and info.get("m_Trf"):
            At = transform(info["m_Trf"])
            out["arcs"] = [tuple((np.asarray(p) @ At[:3, :3].T + At[:3, 3]) * FOOT for p in (h, m)) + (r * FOOT,) for h, m, r in self.f.reader.swings(ident(info.get("m_symbolId")))]
        out["look"] = lambda wall, rec: self.fitted(num, wall, rec)
        return out

    def fitted(self, num: int, wall: dict, rec: dict) -> dict | None:
        """The stored shape of a door or window in the frame of its opening."""
        e = self.m.elements.get(num)
        rows = self.pieces(e) if e is not None else []
        if not rows:
            return None
        m = np.asarray(shapes.in_opening(self.h, wall, {"at": rec["at"], "width": rec["width"], "sill": rec["sill"]}), float).reshape(3, 4)
        R = m[:, :3].T
        flip = np.linalg.det(R) < 0
        mesh, paint = self.stored([(look, (v - m[:, 3]) @ R.T, t[:, ::-1] if flip else t) for look, v, t in rows])
        return {"mesh": mesh, "paint": paint, "fit": [rec["width"], rec["height"]], "type": rec["type"]}

    def stored(self, rows: list) -> tuple:
        at, vs, ts, paint = 0, [], [], []
        for look, v, t in rows:
            vs.append(v)
            ts.append(np.asarray(t, np.int64) + at)
            at += len(v)
            paint.append([len(v), *(round(c / 255.0, 4) for c in look[1])])
        while len(paint) > 200:
            a = paint.pop()
            paint[-1][0] += a[0]
        return self.shelf.put(np.concatenate(vs), np.concatenate(ts)), paint

    # the whole

    def run(self) -> dict:
        self.storeys()
        grids = self.grid()
        jobs, count = [], {}
        main = {-1, *self.m.main_options}
        for e in self.m.elements.values():
            why = "demolished element" if e.demolished else "element of a design option that is not the main one" if e.option not in main else \
                "construction part (its wall, floor or roof is read instead)" if e.kind == "DPart" else "mass study" if self.is_mass(e) else ""
            if why:
                self.late[why] = self.late.get(why, 0) + 1
                continue
            o = self.f.get(e.id) or {}
            tid = self.f.type_of(o)
            if tid < 0 and e.type > 0:
                tid = e.type
            num, cat = self.f.category(e, tid)
            if num in N.DRAWN_ONLY:
                continue
            if not cat:
                cat = "Other"
            level = self.level_of(e, o)
            self.table[e.id] = (tid, cat, level)
            if not self.pieces(e):
                count.setdefault(cat, [0, 0, 0])[2] += 1
                continue
            jobs.append((e, o, tid, cat, level))
        self.solid_ones = [e.id for e, _o, _t, cat, _l in jobs if cat in JOINING]
        self.boxes = np.asarray([self.box(n) for n in self.solid_ones], float).reshape(-1, 6)
        nat = native.Native(self.h, self.f, self.levels, self.body, self.about, self.beside)
        hosted, rows = {}, []
        for e, o, tid, cat, level in jobs:
            if e.kind == "SWall" and self.f.kind(tid)[:1] == WALLS:
                rows.append((e.id, o, tid, level))
            host = ident(o.get("m_hostId")) if "m_hostId" in o else -1
            if host > 0 and self.f.kind(host)[:1] == ("SWall",) and (cat in OPENINGS or (self.f.get(tid) or {}).get("m_pCutLoops")):
                hosted.setdefault(host, []).append(self.cut(e.id, o, tid, cat))
        nat.walls(rows, hosted)
        doors = {num for num, eid in nat.inside.items() if (self.h["elements"].get(eid) or {}).get("kind") in M.HOSTED}
        for e, o, tid, cat, level in jobs:
            done = e.id in nat.made or e.id in doors
            if not done and cat in PLATES and e.kind in ("Floor", "Roof", "ProfileRoof", "FaceRoof", "Ceiling"):
                done = nat.steady(e.id, nat.plate, e.id, o, tid, level, PLATES[cat])
            elif not done and cat in ("Structural columns", "Columns") and e.kind == "FamilyInstance":
                done = nat.steady(e.id, nat.column, e.id, o, tid, level)
            elif not done and cat == "Structural framing" and e.kind == "FamilyInstance":
                done = nat.steady(e.id, nat.beam, e.id, o, tid, level)
            row = count.setdefault(cat, [0, 0, 0])
            if done:
                row[0] += 1
            elif self.shape(e, cat, level):
                row[1] += 1
            else:
                row[2] += 1
        self.placed.update({num: eids[0] for num, eids in nat.made.items()})
        self.placed.update({num: eid for num, eid in nat.inside.items() if eid in self.h["elements"] and num not in self.placed})
        used = {e.get("type") for e in self.h["elements"].values()}
        self.h["types"] = {k: t for k, t in self.h["types"].items() if k in used}
        self.shelf.settle(self.h)
        self.bare(count)
        count["Rooms"] = self.rooms()
        self.h["project"]["name"] = (self.m.project.get("name") or self.m.project.get("title") or "")[:120]
        if self.m.project.get("building"):
            self.h["project"]["building"] = self.m.project["building"][:120]
        return {"count": {k: v for k, v in count.items() if any(v)}, "grids": grids, "why": nat.why, "made": nat.made}

    def storey_at(self, z: float) -> str:
        return max((s for s in self.h["storeys"] if s["elevation"] <= z + 1.0), key=lambda s: s["elevation"], default=self.h["storeys"][0])["id"]

    def bare(self, count: dict) -> None:
        """Elements without a stored shape: bars come from their centre line, the rest is counted as missing."""
        for num, e in self.m.bare.items():
            if e.demolished or e.option not in {-1, *self.m.main_options}:
                continue
            if e.kind == "Rebar":
                made = bars.add(self.h, self.f, num, self.placed, self.storey_at)
                count.setdefault("Rebar", [0, 0, 0])[0 if made else 2] += 1
                if made:
                    self.placed[num] = made["id"]
                continue
            if e.kind != "FamilyInstance" and e.kind not in N.KINDS:
                continue
            o = self.f.get(num) or {}
            c, cat = self.f.category(e, self.f.type_of(o))
            if cat and cat != "Other" and c not in N.DRAWN_ONLY and c not in MASSES and (c == -1 or c in N.CATEGORIES):
                count.setdefault(cat, [0, 0, 0])[2] += 1
                self.lacking.append((cat, num))

    def shape(self, e, cat: str, level: int) -> bool:
        rows = self.pieces(e)
        mesh, paint = self.stored(rows)
        name, psets = self.about(e.id)
        low = float(min(v[:, 2].min() for _l, v, _t in rows))
        sid = self.levels.get(level) or self.storey_at(low)
        big = max(rows, key=lambda r: len(r[2]))[0][2]
        raw = {"kind": "freeform", "storey": sid, "name": name, "psets": psets, "mesh": mesh, "paint": paint, "ifc_class": N.IFC.get(cat, "IfcBuildingElementProxy"), "source": "rvt %d" % e.id, "material": big}
        if e.kind == "SWall" and self.f.kind(self.table[e.id][0])[:1] == ("NewCurtainWallType",):
            raw["ifc_class"] = "IfcCurtainWall"
        try:
            self.placed[e.id] = M.add(self.h, raw)["id"]
        except (M.BuildingError, ValueError) as err:
            self.report.warn("An element was left out: %s" % err)
            return False
        return True

    # rooms

    def rooms(self) -> list:
        made = missing = 0
        for num, kind in list(self.f.reader.own.items()):
            if kind != "RoomElem":
                continue
            o = self.f.get(num) or {}
            vals = self.f.params(o)
            name, number = str(vals.pop("Name", "") or "Room"), str(vals.pop("Number", "") or "")
            parts = self.f.reader.look(self.f.reader.index, num)
            level = next((n for n in (ident(o.get("m_levelId")), ident(o.get("m_assocLevelId"))) if n in self.levels), -1)
            sound = parts is not None and parts.meshes and level > 0 and all(np.all(np.abs(v) < MAX_FEET) for _m, _c, v, _t in parts.meshes)
            got = fit.ground([(v * FOOT, t) for _m, _c, v, t in parts.meshes]) if sound else None
            if got is None or len(got[0]) > M.MAX_POINTS:
                missing += 1
                continue
            ring, holes, z0, z1, volume = got
            st = M.storey(self.h, self.levels[level])
            raw = {"kind": "space", "storey": st["id"], "name": name[:120], "number": number[:20], "outline": [[round(x, 4), round(y, 4)] for x, y in ring], "offset": round(z0 - st["elevation"], 4),
                   "height": round(z1 - z0, 4), "holes": [[[round(x, 4), round(y, 4)] for x, y in r[::-1]] for r in holes][:50], "loose": True,
                   "finishes": {k: vals[w] for k, w in (("floor", "Floor Finish"), ("wall", "Wall Finish"), ("ceiling", "Ceiling Finish"), ("base", "Base Finish")) if vals.get(w)}, "department": vals.get("Department"),
                   "psets": {"Element": {"Category": "Rooms", "Level": st["name"], "Element id": num, **({"Volume (m3)": round(volume / 1e9, 4)} if volume else {})}, **({"Parameters": vals} if vals else {})}}
            try:
                e = M.add(self.h, raw)
            except (M.BuildingError, ValueError):
                missing += 1
                continue
            self.told[num] = (e["name"], e["psets"])
            made += 1
        return [made, 0, missing]

