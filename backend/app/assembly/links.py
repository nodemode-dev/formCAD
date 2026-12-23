import copy
import math
import os
import re

import numpy as np

from app.assembly import parts, refs, store, walk
from app.assembly.store import AssemblyError
from app.bodies import refgeo
from app.param.units import mm_per_unit
from app.part import names
from app.solid import planes, work

HEADER = "CONTEXTLINKS"
TAKES = ("auto", "holes")
MAX_LINKS = 500
SAME = 1e-9


def blank(d) -> dict:
    return {"next": 1 + (getattr(d, "id_base", None) or 0), "items": {}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    return copy.deepcopy(raw) if isinstance(raw, dict) else blank(d)


def items(d) -> dict:
    raw = d.header.get(HEADER)
    return raw.get("items", {}) if isinstance(raw, dict) else {}


def kcall(method, params):
    return work.kcall(method, params, work.SHORT)


def find_instance(host, key):
    for inst in walk.instances(host):
        if inst.key == key:
            return inst
    raise AssemblyError("There is no component %s in the assembly any more." % key)


def body_in(inst, link):
    lp = inst.part
    if lp is None or getattr(lp, "is_assembly", False) or not lp.bodies:
        raise AssemblyError("%s has no solid to follow." % inst.record["label"])
    for b in lp.bodies:
        if b.handle == link.get("body"):
            return lp, b
    if len(lp.bodies) == 1:
        return lp, lp.bodies[0]
    raise AssemblyError("The body it followed in %s is gone." % inst.record["label"])


def index_of(link, wid, body) -> int:
    which = link["on"]
    ids = body.face_ids if which == "face" else body.edge_ids if which == "edge" else []
    if link.get("pid") and link["pid"] in ids:
        return ids.index(link["pid"])
    tag = {"face": "faces", "edge": "edges", "vertex": "vertices"}[which]
    sigs = kcall("feat_signatures", {"id": wid, tag: "all"}).get(tag) or {}
    if which == "vertex":
        near = min(sigs.items(), key=lambda kv: names.distance(kv[1]["p"], link["sig"]["p"]), default=None)
        if near is None:
            raise AssemblyError("The corner it followed is gone.")
        return int(near[0])
    box = (body.summary or {}).get("bbox") or [0, 0, 0, 1, 1, 1]
    size = max(math.dist(box[:3], box[3:]), 1e-6)
    got = names.match_signature(link["sig"], sigs, size, set())
    if got is None:
        raise AssemblyError("The %s it followed is gone; choose it again." % which)
    return int(got)


def signature(wid, which, index) -> dict:
    tag = {"face": "faces", "edge": "edges", "vertex": "vertices"}[which]
    got = kcall("feat_signatures", {"id": wid, tag: "all" if which == "vertex" else [index]}).get(tag) or {}
    sig = got.get(str(index))
    if sig is None:
        raise AssemblyError("That %s is not in the part." % which)
    return sig


def circles(wid, face) -> list:
    rows = kcall("feat_topology", {"id": wid})["adjacency"]
    out = []
    for i, pair in enumerate(rows):
        if face in pair:
            g = kcall("geometry", {"id": wid, "edge": i})
            if g.get("kind") == "circle" and not any(math.dist(g["centre"], c["centre"]) < 1e-6 for c in out):
                out.append(g)
    return out


def measure(host, me: str, part_d, link) -> dict:
    inst = find_instance(host, link["key"])
    mine = find_instance(host, me)
    lp, body = body_in(inst, link)
    wid = parts.shapes(lp, body)
    idx = index_of(link, wid, body)
    hm, pm = mm_per_unit(host.drawing), mm_per_unit(part_d)
    m = np.linalg.inv(mine.world) @ inst.world
    r, t = m[:3, :3], m[:3, 3] * hm

    def point(p):
        return [round(float(v), 9) + 0.0 for v in (r @ np.asarray(p, dtype=float) + t) / pm]

    def way(v):
        return [round(float(x), 12) + 0.0 for x in r @ np.asarray(v, dtype=float)]

    g = kcall("geometry", {"id": wid, link["on"]: idx})
    kind = g.get("kind")
    out = {"index": idx, "pid": (body.face_ids if link["on"] == "face" else body.edge_ids)[idx] if link["on"] != "vertex" and idx < len(body.face_ids if link["on"] == "face" else body.edge_ids) else 0}
    if kind == "plane":
        out.update(kind="plane", p=point(g["origin"]), d=way(g["normal"]))
        if link.get("take") == "holes":
            out["holes"] = [{"c": point(c["centre"]), "r": float(c["radius"]) / pm} for c in circles(wid, idx)]
    elif kind in ("cylinder", "cone"):
        out.update(kind="axis", p=point(g["axis_origin"]), d=way(g["axis"]), r=float(g["radius"]) / pm)
    elif kind == "circle":
        out.update(kind="axis", p=point(g["centre"]), d=way(g["axis"]), r=float(g["radius"]) / pm)
    elif kind == "line":
        out.update(kind="axis", p=point(g["mid"]), d=way(g["direction"]))
    elif kind in ("sphere", "vertex"):
        out.update(kind="point", p=point(g.get("centre") or g.get("point")))
        if kind == "sphere":
            out["r"] = float(g["radius"]) / pm
    else:
        raise AssemblyError("Pick a flat face, a round face, a straight or round edge or a corner of the neighbour.")
    if link.get("take") == "holes" and not out.get("holes"):
        raise AssemblyError("That face has no round holes.")
    return out


def geometry_params(got) -> tuple:
    if got["kind"] == "plane":
        pl = planes.on_face(got["p"], got["d"])
        o = np.asarray(got["d"]) * float(np.asarray(got["p"]) @ np.asarray(got["d"]))
        return "plane", "three_points", {"points": [o.tolist(),(o + np.asarray(pl["x"])).tolist(), (o + np.asarray(pl["y"])).tolist()]}
    if got["kind"] == "axis":
        return "axis", "point_direction", {"point": got["p"], "direction": got["d"]}
    return "point", "coordinates", {"xyz": got["p"]}


def values_of(link, got) -> dict:
    if got["kind"] == "plane":
        return {}
    base = re.sub(r"\W", "_", link["label"])
    out = {base + "_" + a: got["p"][i] for i, a in enumerate("xyz")}
    if got.get("r"):
        out[base + "_d"] = 2.0 * got["r"]
    return out


def put_points(doc, link, got) -> str:
    from app.doc.entities import Point
    from app.param import sketch as K
    from app.param import store as S
    from app.part import tree

    d = doc.drawing
    pl = refgeo.Resolver(d).record(link["ref"])["geometry"]
    o, x, y = (np.asarray(pl[k], dtype=float) for k in ("origin", "x", "y"))
    want = [[float((np.asarray(h["c"]) - o) @ x), float((np.asarray(h["c"]) - o) @ y), 0.0] for h in got["holes"]]
    name = link.get("sketch")
    sk = S.get_sketch(d, name) if name else None
    if sk is None:
        ents = [d.add_entity(Point(position=p), "model") for p in want]
        rec = tree.create_sketch(doc, None, source={"kind": "plane", "source": "refgeo", "name": link["ref"]}, entities=ents)
        name = rec["params"]["sketch"] if "params" in rec else rec["feature"]["params"]["sketch"]
        return name
    held = [h for h in sk["entities"] if d.get(int(h)) is not None and d.get(int(h)).kind == "point"]
    for h, p in zip(held, want):
        if math.dist(d.get(int(h)).position, p) > SAME:
            d.modify(int(h)).position = p
    for h in held[len(want):]:
        d.erase_entity(int(h))
    more = [d.add_entity(Point(position=p), sk.get("space") or "model") for p in want[len(held):]]
    if more:
        K.add_entities(d, name, more)
    return name


def apply(doc, link, got) -> bool:
    from app.param import ops as PO

    d = doc.drawing
    kind, method, params = geometry_params(got)
    changed = False
    t = d.tables["refgeo"]
    old = t.get(link["ref"]) if link.get("ref") else None
    if old is None:
        base = re.sub(r"[^\w <>-]", "_", link["label"])
        name, n = base, 2
        while t.has(name):
            name, n = "%s %d" % (base, n), n + 1
        link["ref"] = refgeo.create(d, kind, method, params, name)["name"]
        changed = True
    elif old["kind"] != kind:
        raise AssemblyError("%s was a %s and is now a %s; make the link again." % (link["label"], old["kind"], kind))
    elif not same(old["params"], params):
        refgeo.update(d, link["ref"], params)
        changed = True
    for name, value in values_of(link, got).items():
        rows = {p["name"].casefold(): p for p in d.tables["parameters"].values()}
        held = rows.get(name.casefold())
        text = "%.10g" % value
        if held is None or held["expr"] != text:
            PO.set_parameter(d, name, text, None, "Follows %s" % link["key"])
            changed = True
    if link.get("take") == "holes" and (changed or not same(link.get("holes"), got["holes"])):
        link["sketch"] = put_points(doc, link, got)
        changed = True
    link["holes"] = got.get("holes") or []
    return changed


def same(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= SAME * max(1.0, abs(a))
    return a == b


def add(doc, host, me: str, key: str, on: str, index: int, body=None, take: str = "auto", label: str = "") -> dict:
    if on not in ("face", "edge", "vertex"):
        raise AssemblyError("Pick a face, an edge or a corner.")
    if take not in TAKES:
        raise AssemblyError("Take the geometry itself or the holes of a face.")
    if key == me or key.startswith(me + "/"):
        raise AssemblyError("Pick something on a neighbour, not on the part you are editing.")
    d = doc.drawing
    h = header(d)
    if len(h["items"]) >= MAX_LINKS:
        raise AssemblyError("A part follows at most %d things." % MAX_LINKS)
    inst = find_instance(host, key)
    link = {"key": key, "on": on, "take": take, "body": body, "frozen": False}
    lp, b = body_in(inst, link)
    wid = parts.shapes(lp, b)
    link["body"] = b.handle
    link["sig"] = signature(wid, on, int(index))
    ids = b.face_ids if on == "face" else b.edge_ids if on == "edge" else []
    link["pid"] = ids[int(index)] if int(index) < len(ids) else 0
    n = int(h["next"])
    h["next"] = n + 1
    lid = "L%d" % n
    link.update(id=lid, label=str(label or "").strip()[:60] or "%s %s" % (inst.record["label"].split("<")[0], lid), of=inst.record["label"], host=refs.stored_path(host.path, doc.path, True) if host.path and doc.path else "", host_abs=host.path or "", me=me)
    got = measure(host, me, d, link)
    apply(doc, link, got)
    link.update(kind=got["kind"], pid=got["pid"], status="ok", message="")
    h["items"][lid] = link
    d.set_header(HEADER, h)
    rebuild(doc)
    return copy.deepcopy(link)


def rebuild(doc) -> None:
    from app.part import rebuild as R
    from app.part import store as PS

    refgeo.rebuild(doc.drawing)
    if PS.has_part(doc.drawing):
        R.rebuild(doc)


def update(doc, host, only=None, force: bool = False) -> dict:
    d = doc.drawing
    h = header(d)
    moved, failed, kept = [], [], []
    for lid, link in h["items"].items():
        if only and lid not in only:
            continue
        if link.get("frozen") and not force:
            kept.append(lid)
            continue
        try:
            got = measure(host, link["me"], d, link)
            if apply(doc, link, got):
                moved.append(lid)
            link.update(status="ok", message="", pid=got["pid"] or link.get("pid", 0))
        except (AssemblyError, refgeo.RefError, work.SolidError, ValueError) as err:
            link.update(status="lost", message=str(err))
            failed.append({"id": lid, "message": str(err)})
    if h != d.header.get(HEADER):
        d.set_header(HEADER, h)
    if moved:
        rebuild(doc)
    return {"moved": moved, "failed": failed, "frozen": kept, "links": list(h["items"].values())}


def edit(doc, lid: str, frozen=None, label=None) -> dict:
    d = doc.drawing
    h = header(d)
    link = h["items"].get(lid)
    if link is None:
        raise AssemblyError("There is no link %s." % lid)
    if frozen is not None:
        link["frozen"] = bool(frozen)
    if label:
        link["label"] = str(label).strip()[:60]
    d.set_header(HEADER, h)
    return copy.deepcopy(link)


def freeze_all(doc, frozen: bool) -> dict:
    h = header(doc.drawing)
    for link in h["items"].values():
        link["frozen"] = bool(frozen)
    doc.drawing.set_header(HEADER, h)
    return {"links": list(h["items"].values())}


def remove(doc, lid: str) -> dict:
    d = doc.drawing
    h = header(d)
    if lid not in h["items"]:
        raise AssemblyError("There is no link %s." % lid)
    link = h["items"].pop(lid)
    d.set_header(HEADER, h)
    return {"removed": lid, "kept": link.get("ref", "")}


def outdated(host) -> list:
    out, seen = [], set()
    for inst in walk.instances(host):
        if inst.depth or inst.index or inst.record["type"] != "part":
            continue
        path = inst.status.get("resolved") or ""
        if not path or path in seen:
            continue
        seen.add(path)
        try:
            lp = parts.load(path)
        except parts.PartLoadError:
            continue
        mine = os.path.realpath(host.path) if host.path else ""
        rows = [k for k in items(lp.drawing).values() if not k.get("frozen") and k.get("host_abs") and os.path.realpath(k["host_abs"]) == mine]
        stale = []
        for link in rows:
            try:
                got = measure(host, link["me"], lp.drawing, link)
            except (AssemblyError, work.SolidError, ValueError) as err:
                stale.append({"id": link["id"], "message": str(err)})
                continue
            kind, _method, params = geometry_params(got)
            t = lp.drawing.tables["refgeo"]
            rec = t.get(link["ref"])
            pars = {p["name"].casefold(): p["expr"] for p in lp.drawing.tables["parameters"].values()}
            wrong = any(pars.get(k.casefold()) != "%.10g" % v for k, v in values_of(link, got).items())
            if rec is None or rec["kind"] != kind or not same(rec["params"], params) or wrong or not same(link.get("holes") or [], got.get("holes") or []):
                stale.append({"id": link["id"], "message": ""})
        if stale:
            out.append({"cid": rows[0]["me"], "label": inst.record["label"], "path": path, "links": stale})
    return out


__all__ = ["add", "edit", "freeze_all", "header", "items", "outdated", "remove", "store", "update"]
