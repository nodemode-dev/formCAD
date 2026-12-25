import copy
import os

import numpy as np

from app.assembly import model, parts, props, refs, store, walk, xform
from app.assembly.store import AssemblyError
from app.core import reach
from app.doc.service import DocumentFault, service
from app.param.units import mm_per_unit
from app.solid import work

HEADER = "MIRROROF"
WAYS = ("auto", "same", "mirrored")
CLOSE = 1e-4
FLIP = np.diag([-1.0, 1.0, 1.0, 1.0])


def reflection(point, normal) -> np.ndarray:
    n = np.asarray(normal, dtype=float)
    size = float(np.linalg.norm(n))
    if size < 1e-9:
        raise AssemblyError("The mirror plane has no direction.")
    n = n / size
    m = np.eye(4)
    m[:3, :3] -= 2.0 * np.outer(n, n)
    m[:3, 3] = 2.0 * float(np.asarray(point, dtype=float) @ n) * n
    return m


def plane_of(doc, spec) -> tuple:
    from app.mates import eqs, ops, pick

    if isinstance(spec, str):
        axis = {"yz": 0, "xz": 1, "xy": 2}.get(spec.lower())
        if axis is None:
            raise AssemblyError("The mirror plane is XY, XZ, YZ, a flat face, or a point and a normal.")
        return np.zeros(3), np.eye(3)[axis]
    if isinstance(spec, dict) and spec.get("comp"):
        side = pick.side_of(pick.resolve(doc, spec))
        if side.k != eqs.PL:
            raise AssemblyError("Pick a flat face as the mirror plane.")
        net = ops.Model(doc.drawing).net
        w = eqs.world(side, net.pose(side.comp))
        return w["p"], w["d"]
    if isinstance(spec, dict) and spec.get("normal") is not None:
        return np.asarray(spec.get("point") or [0, 0, 0], dtype=float), np.asarray(spec["normal"], dtype=float)
    raise AssemblyError("Give the mirror plane.")


def rows_of(lp) -> list:
    out = []
    for b in lp.bodies:
        wid = parts.shapes(lp, b)
        for sig in (work.kcall("feat_signatures", {"id": wid, "faces": "all"}, work.SHORT).get("faces") or {}).values():
            out.append((int(sig.get("k") or 0), float(sig.get("a") or 0.0), np.asarray(sig.get("c") or [0, 0, 0], dtype=float), np.asarray(sig.get("n") or [0, 0, 0], dtype=float), float(sig.get("r") or 0.0), int(sig.get("k") or 0) == 0))
    return out


def own_plane(lp):
    rows = rows_of(lp)
    if not rows or len(rows) > 400:
        return None
    area = sum(r[1] for r in rows)
    mid = sum(r[1] * r[2] for r in rows) / max(area, 1e-12)
    size = max(float(np.max(np.abs(r[2] - mid))) for r in rows) + 1.0
    for axis in range(3):
        flip = np.ones(3)
        flip[axis] = -1.0
        left = list(rows)
        good = True
        for k, a, c, n, r, flat in rows:
            want_c = mid + flip * (c - mid)
            want_n = flip * n
            hit = next((i for i, o in enumerate(left) if o[0] == k and abs(o[1] - a) <= CLOSE * max(a, 1.0) and abs(o[4] - r) <= CLOSE * size and np.max(np.abs(o[2] - want_c)) <= CLOSE * size
                        and (np.max(np.abs(o[3] - want_n)) < 1e-6 or not flat and np.max(np.abs(o[3] + want_n)) < 1e-6)), None)
            if hit is None:
                good = False
                break
            left.pop(hit)
        if good and only_simple(rows):
            m = np.eye(4)
            m[axis, axis] = -1.0
            m[axis, 3] = 2.0 * float(mid[axis])
            return m
    return None


def only_simple(rows) -> bool:
    return all(r[0] in (0, 1, 2, 3, 4) for r in rows)


def mirrored_file(host, inst) -> str:
    lp = inst.part
    source = inst.status.get("resolved") or getattr(lp, "path", "")
    folder = os.path.dirname(os.path.realpath(host.path)) if host.path else os.path.dirname(source)
    stem = refs.stem(source) + (" " + inst.config if inst.config else "") + " mirrored"
    full = os.path.join(folder, stem + refs.EXT)
    if os.path.isfile(full):
        held = parts.load(full).drawing.header.get(HEADER)
        if held and os.path.realpath(os.path.join(folder, held.get("path", ""))) == os.path.realpath(source):
            refresh(full)
            return full
        n = 2
        while os.path.isfile(os.path.join(folder, "%s %d%s" % (stem, n, refs.EXT))):
            n += 1
        full = os.path.join(folder, "%s %d%s" % (stem, n, refs.EXT))
    doc = service.new(os.path.splitext(os.path.basename(full))[0], "part")
    try:
        with doc.lock:
            with doc.transaction("MIRRORPART"):
                fill(doc, lp, source, folder, inst.config)
            service.save(doc, full)
    except DocumentFault as err:
        raise AssemblyError(str(err))
    finally:
        service.close(doc, force=True)
    return full


def fill(doc, lp, source, folder, config) -> None:
    d = doc.drawing
    if hasattr(lp, "full"):
        lp = lp.full()
    for key in ("INSUNITS",):
        if key in lp.drawing.header:
            d.set_header(key, lp.drawing.header[key])
    d.metric = lp.drawing.metric
    old = [e.handle for e in d.ordered_entities() if e.kind == "solidbody"]
    matrix = [-1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0]
    for i, b in enumerate(lp.bodies):
        res = work.kcall("transform", {"id": parts.shapes(lp, b), "matrix": matrix}, work.LONG)
        body = work.new_body(d, res["id"], res["summary"], b.name, {"op": "mirror-of", "path": os.path.basename(source)}, b.rgb)
        body.material = b.material
        if i < len(old):
            live = d.modify(old[i])
            keep = {k: copy.deepcopy(v) for k, v in body.to_dict().items() if k not in ("handle", "owner", "layer", "kind")}
            for k, v in keep.items():
                setattr(live, k, v)
        else:
            d.add_entity(body)
    for h in old[len(lp.bodies):]:
        d.erase_entity(h)
    values = dict(lp.props)
    if values.get("part_number"):
        values["part_number"] += "-M"
    if values.get("description"):
        values["description"] += ", mirrored"
    props.put(d, values)
    d.set_header(HEADER, {"path": refs.stored_path(source, os.path.join(folder, "x" + refs.EXT), True), "sig": copy.deepcopy(lp.sig), "config": config})


def refresh(path: str) -> bool:
    lp = parts.load(path)
    held = lp.drawing.header.get(HEADER)
    if not isinstance(held, dict):
        return False
    folder = os.path.dirname(os.path.realpath(path))
    source = os.path.realpath(os.path.join(folder, held.get("path", "")))
    if reach.linked(source, path) or not os.path.isfile(source):
        return False
    src = parts.load(source)
    if refs.same_sig(held.get("sig") or {}, src.sig):
        return False
    conf = held.get("config") or ""
    if conf and conf in src.configs and conf != src.active_config:
        from app.assembly import variants

        src = variants.variant(src, conf)
    open_now = {d.id for d in service.docs.values()}
    doc = service.open(path)
    try:
        with doc.lock:
            with doc.transaction("MIRRORPART"):
                fill(doc, src, source, folder, conf)
            service.save(doc)
    finally:
        if doc.id not in open_now:
            service.close(doc, force=True)
    parts.forget(path)
    return True


def mirror(doc, cids, plane, way: str = "auto") -> dict:
    if way not in WAYS:
        raise AssemblyError("Mirror by auto, same or mirrored.")
    d = doc.drawing
    point, normal = plane_of(doc, plane)
    m = reflection(point, normal)
    insts = {i.cid: i for i in walk.instances(doc) if i.depth == 0 and not i.index}
    made, notes = [], []
    for cid in cids:
        rec = store.find_component(d, cid)
        inst = insts.get(rec["id"])
        if inst is None or inst.part is None:
            raise AssemblyError("%s is not loaded." % rec["label"])
        if rec["type"] != "part":
            raise AssemblyError("%s is not a part file; mirror the parts of a sub-assembly inside its own file." % rec["label"])
        try:
            own = own_plane(inst.part) if way in ("auto", "same") else None
        except work.SolidError as err:
            raise AssemblyError(str(err))
        path = inst.status.get("resolved") or inst.part.path
        if own is None and way == "same":
            own = FLIP
            notes.append("%s is not symmetric, so its copy is only turned around." % rec["label"])
        config = rec.get("config") or ""
        if own is None:
            path, config = mirrored_file(doc, inst), ""
            own = FLIP
        local = own.copy()
        local[:3, 3] /= mm_per_unit(d)
        pose = m @ inst.world @ local
        got = model.insert(doc, path, None, xform.to_list(pose), config, fixed=False)
        made.append({"id": got["id"], "label": got["label"], "of": rec["id"], "file": os.path.basename(path), "new_part": os.path.realpath(path) != os.path.realpath(inst.status.get("resolved") or path)})
    return {"made": made, "notes": notes}
