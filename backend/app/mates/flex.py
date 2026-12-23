import copy

import numpy as np

from app.assembly import store as A
from app.assembly import walk, xform
from app.assembly.store import AssemblyError
from app.mates import store as S
from app.param.units import mm_per_unit

LENGTHS = ("tx", "ty", "tz")
MAX_CHILDREN = 2000


def _pts(v, k):
    return [[float(c) * k for c in q] for q in v]


def scaled_joint(o: dict, k: float) -> None:
    for name in ("fa", "fb"):
        if name in o:
            o[name]["o"] = [float(c) * k for c in o[name]["o"]]
    if "rel0" in o:
        o["rel0"]["t"] = [float(c) * k for c in o["rel0"]["t"]]
    for key, lim in (o.get("limits") or {}).items():
        if key in LENGTHS and isinstance(lim, dict):
            for q, v in lim.items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    lim[q] = float(v) * k
    for key, v in ((o.get("state") or {}).get("q") or {}).items():
        if key in LENGTHS:
            o["state"]["q"][key] = float(v) * k


def scaled_mate(rec: dict, k: float) -> dict:
    out = copy.deepcopy(rec)
    if abs(k - 1.0) < 1e-12:
        return out
    for g in out.get("geom") or []:
        g["p"] = [float(c) * k for c in g["p"]]
        if g.get("r") is not None:
            g["r"] = float(g["r"]) * k
        if g.get("pts"):
            g["pts"] = _pts(g["pts"], k)
    kind, o = out["kind"], out.get("opt") or {}
    if out.get("value") is not None and kind in ("distance", "rackpinion", "screw", "slot"):
        out["value"] = float(out["value"]) * k
    if kind == "limitdistance":
        for q in ("min_user", "max_user", "min", "max"):
            if o.get(q) is not None:
                o[q] = float(o[q]) * k
    if "rel_t" in o:
        o["rel_t"] = [float(c) * k for c in o["rel_t"]]
    if "s0" in o:
        o["s0"] = float(o["s0"]) * k
    if kind == "joint":
        scaled_joint(o, k)
    if kind == "jointlink":
        for j in ("j1", "j2"):
            scaled_joint(o[j], k)
        a, b = o["c1"] in LENGTHS, o["c2"] in LENGTHS
        o["q10"], o["q20"] = float(o["q10"]) * (k if a else 1.0), float(o["q20"]) * (k if b else 1.0)
        o["k"] = float(o["k"]) * (k if b else 1.0) / (k if a else 1.0)
        o.pop("state", None)
    return out


def scaled_pose(m, k: float) -> list:
    out = xform.as_matrix(m).copy()
    out[:3, 3] *= k
    return xform.to_list(out)


def snapshot(doc, rec: dict) -> dict:
    if rec["type"] != "assembly":
        raise AssemblyError("Only a sub-assembly can be flexible.")
    insts = {i.key: i for i in walk.instances(doc, True)}
    top = insts.get(rec["id"])
    lp = top.part if top else None
    if lp is None or not getattr(lp, "is_assembly", False):
        raise AssemblyError("The file of %s is not loaded, so it cannot be made flexible." % rec["label"])
    here = mm_per_unit(doc.drawing)
    wanted = set(rec.get("flex_subs") or [])
    rigid = set(rec.get("flex_rigid") or [])
    children, mates = [], []

    def visit(part, base):
        k = mm_per_unit(part.drawing) / here
        for c in A.components(part.drawing):
            if c.get("suppressed"):
                continue
            path = base + c["id"]
            inst = insts.get("%s/%s" % (rec["id"], path))
            sub = inst.part if inst is not None else None
            opens = c["type"] == "assembly" and getattr(sub, "is_assembly", False) and path not in rigid and (path in wanted or bool(c.get("flexible")))
            children.append({"id": path, "transform": scaled_pose(c.get("transform"), k), "fixed": bool(c.get("fixed")), "sub": opens})
            if len(children) > MAX_CHILDREN:
                raise AssemblyError("%s holds more than %d parts that would move; make fewer of its sub-assemblies flexible." % (rec["label"], MAX_CHILDREN))
            if opens:
                own = c.get("flex") or {}
                at = len(children)
                visit(sub, path + "/")
                for child in children[at:]:
                    inner = child["id"][len(path) + 1:]
                    if c.get("flexible") and inner in own:
                        child["transform"] = scaled_pose(own[inner], k)
        for m in S.records(part.drawing):
            if not m.get("suppressed"):
                mates.append(dict(scaled_mate(m, k), at=base.rstrip("/")))

    visit(lp, "")
    known = {c["id"] for c in children}
    for m in mates:
        for g in m["geom"]:
            comp = g.get("comp")
            if comp is None:
                continue
            full = "%s/%s" % (m["at"], comp) if m["at"] else str(comp)
            near = nearest(known, full) or full
            g["comp"] = near
            a, b = insts.get("%s/%s" % (rec["id"], near)), insts.get("%s/%s" % (rec["id"], full))
            if near != full and a is not None and b is not None:
                g.update({q: v for q, v in into(g, np.linalg.inv(a.world) @ b.world).items() if q in ("p", "d", "pts")})
    return {"children": children, "mates": mates, "at": walk_time(), "version": 2}


def nearest(known: set, path: str) -> str:
    while path and path not in known:
        path = path.rpartition("/")[0]
    return path


def walk_time() -> str:
    from app.assembly import model

    return model.now()


def subs_of(rec: dict) -> set:
    return {c["id"] for c in (rec.get("flex_def") or {}).get("children", []) if c.get("sub")}


def home(d, key: str) -> str:
    top, _s, rest = str(key).partition("/")
    top = top.partition("#")[0]
    rec = A.get(d, top)
    if rec is None or not rest or not rec.get("flexible"):
        return top
    subs = subs_of(rec)
    known = {c["id"] for c in (rec.get("flex_def") or {}).get("children", [])}
    path = ""
    for bit in rest.split("/"):
        path = path + "/" + bit if path else bit
        if path not in known:
            path = path.rpartition("/")[0]
            break
        if path not in subs:
            break
    return top + "/" + path if path else top


def kept(rec: dict, snap: dict) -> dict:
    ids = {c["id"] for c in snap["children"]}
    return {k: v for k, v in (rec.get("flex") or {}).items() if k in ids}


def set_flexible(doc, key: str, on: bool) -> dict:
    d = doc.drawing
    top, _s, path = str(key).partition("/")
    rec = A.need(d, top)
    if not path:
        if on:
            snap = snapshot(doc, rec)
            live = d.modify_record(A.COMPONENTS, rec["id"])
            live["flexible"], live["flex_def"] = True, snap
            live["flex"] = kept(live, snap)
        else:
            live = d.modify_record(A.COMPONENTS, rec["id"])
            for k in ("flexible", "flex_def", "flex", "flex_subs", "flex_rigid"):
                live.pop(k, None)
    else:
        if not rec.get("flexible"):
            raise AssemblyError("Make %s flexible first; then the sub-assemblies inside it can be flexible too." % rec["label"])
        inst = next((i for i in walk.instances(doc) if i.key == key), None)
        if inst is None or inst.record["type"] != "assembly":
            raise AssemblyError("Only a sub-assembly can be flexible.")
        outer = path.rpartition("/")[0]
        if outer and outer not in subs_of(rec):
            raise AssemblyError("The sub-assembly that holds %s is rigid; make that one flexible first." % inst.record["label"])
        live = d.modify_record(A.COMPONENTS, rec["id"])
        subs, rigid = set(live.get("flex_subs") or []), set(live.get("flex_rigid") or [])
        (subs.add if on else subs.discard)(path)
        (rigid.discard if on else rigid.add)(path)
        live["flex_subs"], live["flex_rigid"] = sorted(subs), sorted(rigid)
        snap = snapshot(doc, live)
        live["flex_def"] = snap
        live["flex"] = kept(live, snap)
    return {"id": key, "flexible": bool(on), "warnings": rehome(doc, top)}


def rehome(doc, top: str) -> list:
    from app.mates import eqs, ops, pick

    d = doc.drawing
    notes = []
    for rec in S.records(d):
        moved = False
        new = copy.deepcopy(rec)
        for i, ref in enumerate(rec.get("refs") or []):
            comp = str((ref or {}).get("comp") or "")
            if not comp.startswith(top + "/") or i >= len(new["geom"]) or new["geom"][i].get("comp") == home(d, comp):
                continue
            try:
                got = ops.lock_ref(d, ref) if rec["kind"] == "lock" and ops.bare(ref) else pick.resolve(doc, ref)
            except pick.PickError as err:
                notes.append("%s could not follow: %s" % (rec["name"], err))
                continue
            new["geom"][i] = got
            moved = True
        if not moved:
            continue
        if rec["kind"] in ("joint", "jointlink"):
            notes.append("%s was set for the other position of %s; place it again." % (rec["name"], top))
            new["suppressed"] = True
        elif rec["kind"] in ("lock", "gear", "rackpinion", "screw", "slot"):
            for k in ("rel_r", "rel_t", "ua", "ub", "u0a", "u0b", "state", "s0", "n"):
                new["opt"].pop(k, None)
            S.put(d, new)
            model = ops.Model(d)
            m = model.by_id(rec["id"])
            try:
                model.net.prepare(m)
            except eqs.MateError as err:
                notes.append("%s could not follow: %s" % (rec["name"], err))
                continue
            model.save_mate(m)
            continue
        S.put(d, new)
    return notes


def frame_change(doc, key: str, target: str) -> np.ndarray:
    if key == target:
        return np.eye(4)
    worlds = {}
    for i in walk.instances(doc):
        if i.key in (key, target):
            worlds[i.key] = i.world
    if key not in worlds or target not in worlds:
        raise AssemblyError("There is no component %s to pick on." % key)
    return np.linalg.inv(worlds[target]) @ worlds[key]


def into(g: dict, m: np.ndarray) -> dict:
    out = dict(g)
    r, t = m[:3, :3], m[:3, 3]
    out["p"] = [float(v) for v in r @ np.asarray(g["p"], dtype=float) + t]
    if g.get("d") is not None:
        out["d"] = [float(v) for v in r @ np.asarray(g["d"], dtype=float)]
    if g.get("pts"):
        out["pts"] = [[float(v) for v in r @ np.asarray(q, dtype=float) + t] for q in g["pts"]]
    return out
