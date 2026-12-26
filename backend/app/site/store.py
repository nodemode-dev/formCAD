import copy
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from collections import OrderedDict

import numpy as np

from app.site import align as A
from app.site import pack
from app.site import tin as T
from app.site.tin import SiteError

SCHEMA = 2
HEADER = "SITE"
MAX_CLOUDS = 20
MAX_SURFACES = 20
SURF_LIMIT = 400_000
_tins: "OrderedDict[str, dict]" = OrderedDict()
_points: "OrderedDict[str, dict]" = OrderedDict()
_old_clouds: "OrderedDict[tuple, tuple]" = OrderedDict()
FIELDS = ("id", "name", "code", "x", "y", "z")


def blank() -> dict:
    return {"schema": SCHEMA, "next": 1, "clouds": {}, "surfaces": {}, "alignments": {}, "corridors": {}, "pads": {}, "structures": {}, "pipes": {}, "routes": {}, "rain": None, "contour": 1000.0, "show": {"contours": True, "slopes": False, "bands": True}}


def header(d) -> dict:
    raw = d.header.get(HEADER)
    base = blank()
    base["next"] += d.id_base or 0
    if isinstance(raw, dict):
        base.update(copy.deepcopy({k: v for k, v in raw.items() if k != "points"}))
        held = raw.get("points")
        if isinstance(held, str):
            base["points"] = dict(_unpacked(held))
        elif held is not None:
            base["points"] = {k: dict(p) for k, p in held.items()}
    if int(base.get("schema", 1)) > SCHEMA:
        raise SiteError("This site was written with schema %s by a newer FormCAD; this version reads schema %d." % (base["schema"], SCHEMA))
    if int(base.get("schema", 1)) < 2:
        _upgrade(base)
    return base


def _unpacked(s: str) -> dict:
    if s not in _points:
        _points[s] = {r[0]: dict(zip(FIELDS, r)) for r in pack.unrows(s)}
        while len(_points) > 6:
            _points.popitem(last=False)
    return _points[s]


def by_record(d) -> None:
    """Shared drawings travel record by record, so the packed point list is held open while a drawing is shared."""
    raw = d.header.get(HEADER)
    if not isinstance(raw, dict):
        return
    if isinstance(raw.get("points"), str):
        raw = d.header[HEADER] = {**raw, "points": {k: dict(p) for k, p in _unpacked(raw["points"]).items()}}
    look = raw.get("survey")
    if isinstance(look, dict) and any("id" not in s for s in look.get("styles") or ()):
        from app.site import survey

        d.header[HEADER] = {**raw, "survey": {**look, "styles": survey.named(look["styles"])}}


def _upgrade(S: dict) -> None:
    for o in list(S["surfaces"].values()) + list(S["corridors"].values()):
        if "verts" in o:
            set_mesh(o, o.pop("verts"), o.pop("tris"))
        if isinstance(o.get("sections"), list):
            o["sections"] = pack.rows(o["sections"])
    S["schema"] = SCHEMA


def set_mesh(o: dict, verts, tris) -> dict:
    o["mesh_v"] = pack.points(verts)
    o["mesh_t"] = pack.faces(tris, o["mesh_v"])
    return o


def mesh_of(o: dict) -> dict:
    key = (o["mesh_v"], o["mesh_t"])
    hit = _tins.get(key)
    if hit is None:
        hit = {"verts": pack.unpoints(o["mesh_v"]), "tris": pack.unfaces(o["mesh_t"])}
        _tins[key] = hit
        while len(_tins) > 24:
            _tins.popitem(last=False)
    else:
        _tins.move_to_end(key)
    return hit


def save(d, S: dict) -> None:
    out = copy.deepcopy({k: v for k, v in S.items() if k != "points"})
    P = S.get("points")
    if d.id_base is not None and P is not None:
        old = (d.header.get(HEADER) or {}).get("points")
        old = old if isinstance(old, dict) else {}
        out["points"] = {k: old[k] if old.get(k) == p else dict(p) for k, p in P.items()}
    elif P:
        s = next((k for k, v in reversed(_points.items()) if v == P), None)
        if s is None:
            s = pack.rows([[p[f] for f in FIELDS] for p in P.values()])
            _points[s] = dict(P)
        out["points"] = s
    d.set_header(HEADER, out)


def new_id(S: dict, prefix: str) -> str:
    n = "%s%d" % (prefix, S["next"])
    S["next"] += 1
    return n


def _cloud_root() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "clouds")


def _keep_cloud(p: np.ndarray) -> str:
    """The points stay beside the drawing in a folder named after what they are, so every copy of the drawing finds them."""
    from app.site import clouds

    p = np.ascontiguousarray(p, np.float64)
    key = hashlib.sha256(p.tobytes()).hexdigest()[:40]
    home = os.path.join(_cloud_root(), "kept", key)
    if os.path.isfile(os.path.join(home, "points.lod.json")):
        return key
    os.makedirs(os.path.dirname(home), exist_ok=True)
    work = tempfile.mkdtemp(prefix="new-", dir=os.path.dirname(home))
    try:
        clouds.build(p, os.path.join(work, "points"))
        np.save(os.path.join(work, "points-ground.npy"), T.decimate(p, SURF_LIMIT // 2, ground=True))
        if not os.path.isfile(os.path.join(home, "points.lod.json")):
            os.replace(work, home)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return key


def _is_cloud(stem: str, rec: dict) -> bool:
    from app.site import clouds

    lo, hi = rec["bbox"]
    try:
        if os.path.isfile(stem + ".lod.json"):
            i = clouds.index(stem)
            return i["count"] == rec["count"] and np.allclose([*i["min"], i["z"][1]], [*lo, hi[2]], rtol=0, atol=0.01)
        if os.path.isfile(stem + ".npy") and not rec.get("lod"):
            p = np.load(stem + ".npy", mmap_mode="r")
            return len(p) == rec.get("shown", rec["count"]) and bool((p.min(axis=0) >= np.array(lo) - 0.01).all() and (p.max(axis=0) <= np.array(hi) + 0.01).all())
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        pass
    return False


def cloud_stem(rec: dict) -> str:
    """Where the points of a cloud are on this computer, without the ending; empty when they are not here.

    Versions before 0.86 kept them in a folder named after one opening of the drawing. Those are used where they lie when their points are the ones the drawing names."""
    root, key = _cloud_root(), rec.get("store")
    if isinstance(key, str) and re.fullmatch("[0-9a-f]{40}", key):
        stem = os.path.join(root, "kept", key, "points")
        if os.path.isfile(stem + ".lod.json") and os.path.isfile(stem + ".lod"):
            return stem
    cid = str(rec.get("id") or "")
    if not re.fullmatch(r"P\w{1,40}", cid) or not os.path.isdir(root):
        return ""
    sign = (root, cid, json.dumps([rec.get("count"), rec.get("bbox"), rec.get("lod")]))
    when = os.stat(root).st_mtime_ns
    hit = _old_clouds.get(sign)
    if hit and hit[0] == when and (not hit[1] or os.path.isdir(os.path.dirname(hit[1]))):
        return hit[1]
    found = next((s for s in (os.path.join(root, f, cid) for f in sorted(os.listdir(root)) if f != "kept") if _is_cloud(s, rec)), "")
    _old_clouds[sign] = (when, found)
    while len(_old_clouds) > 200:
        _old_clouds.popitem(last=False)
    return found


def _cloud(S: dict, cid: str) -> dict:
    rec = S["clouds"].get(cid)
    if rec is None:
        raise KeyError("No point cloud %s." % cid)
    return rec


def cloud_place(S: dict, cid: str) -> str:
    rec = _cloud(S, cid)
    stem = cloud_stem(rec)
    if not stem:
        raise SiteError("The points of cloud %s are not on this computer. Choose Find the points under Ground and pick the file they came from." % rec["name"])
    return stem


def cloud_look(S: dict, cid: str, beside: str = "") -> str:
    """The file a missing cloud came from, at its old place or beside the drawing, if this program may read it."""
    from app.core import reach

    path = str(_cloud(S, cid).get("path") or "")
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    tries = [path] + ([os.path.join(beside, name)] if beside and name else [])
    return next((p for p in tries if p and os.path.isabs(p) and not reach.refusal(p) and os.path.isfile(p)), "")


def cloud_find(S: dict, cid: str, path: str) -> dict:
    """Reads the points of a missing cloud again and lays them where they were, if they are the same ones."""
    rec = _cloud(S, cid)
    if not os.path.isfile(path):
        raise SiteError("There is no file at %s." % path)
    raw = T.read_points(path)
    lo, hi = np.asarray(rec["bbox"], float)
    if len(raw) == rec["count"]:
        from app.site import geodesy as Z

        for g in (rec.get("grid"), None, S.get("geo")):
            p = Z.from_map(g, raw / 1000.0) if g else raw
            if np.allclose(np.ptp(p, axis=0), hi - lo, rtol=0, atol=0.5):
                off = lo - p.min(axis=0)
                p = p if (np.abs(off) < 0.01).all() else p + off
                rec.update(store=_keep_cloud(p), path=path, lod=True, shown=len(p))
                return rec
    raise SiteError("That file holds other points than cloud %s: it has %s, the cloud has %s. Add it as a new point cloud instead." % (rec["name"], format(len(raw), ","), format(int(rec["count"]), ",")))


def _near(S: dict, p: np.ndarray) -> np.ndarray:
    """Points in map coordinates are moved to the project's own zero, which is set from the first file that needs it."""
    if S.get("geo"):
        from app.site import geodesy as Z

        if float(np.abs(p[:, :2]).max()) > 1e7 and S["geo"]["origin"][0]:
            return Z.from_map(S["geo"], p / 1000.0)
    elif float(np.abs(np.median(p[:, :2], axis=0)).max()) > 1e7:
        o = (np.round(np.median(p[:, :2], axis=0) / 1e4) * 10.0).tolist()
        S["geo"] = {"crs": {"code": "", "name": "Grid of the file", "method": "local", "datum": "", "unit": 1.0}, "origin": [*o, 0.0], "rotation": 0.0, "scale": 1.0}
        return p - [o[0] * 1000.0, o[1] * 1000.0, 0.0]
    return p


def add_cloud(S: dict, doc_id: str, path: str, name: str = "") -> dict:
    if len(S["clouds"]) >= MAX_CLOUDS:
        raise SiteError("A project holds at most %d point clouds." % MAX_CLOUDS)
    raw = T.read_points(path)
    cid = new_id(S, "P")
    p = _near(S, raw)
    g = S.get("geo") if p is not raw else None
    grid = {"crs": {"unit": g["crs"].get("unit") or 1.0}, **{k: g[k] for k in ("origin", "rotation", "scale")}} if g else None
    rec = {"id": cid, "name": (name or os.path.splitext(os.path.basename(path))[0])[:80], "path": path, "count": int(len(p)), "shown": int(len(p)), "lod": True, "bbox": [p.min(axis=0).tolist(), p.max(axis=0).tolist()], "store": _keep_cloud(p), "grid": grid}
    S["clouds"][cid] = rec
    return rec


def cloud_points(S: dict, cid: str, ground: bool = False) -> np.ndarray:
    path = cloud_place(S, cid) + ("-ground.npy" if ground else ".npy")
    if not os.path.isfile(path):
        raise KeyError("The point cloud %s has no stored points; add it again." % cid)
    return np.load(path)


def add_surface(S: dict, doc_id: str, raw: dict) -> dict:
    if len(S["surfaces"]) >= MAX_SURFACES:
        raise SiteError("A project holds at most %d surfaces." % MAX_SURFACES)
    if raw.get("cloud"):
        pts = cloud_points(S, str(raw["cloud"]), ground=True)
    elif raw.get("path"):
        pts = _near(S, T.read_points(str(raw["path"])))
    elif isinstance(raw.get("points"), np.ndarray):
        pts = raw["points"]
    elif raw.get("points"):
        pts = np.asarray([[float(c) for c in p[:3]] for p in raw["points"]], float)
    else:
        raise SiteError("A surface comes from a point cloud, a point file or a list of points.")
    from app.site import terrain as TR

    tin = TR.build(pts, raw)
    sid = new_id(S, "T")
    S["surfaces"][sid] = {**set_mesh({"id": sid, "name": str(raw.get("name") or "Existing ground")[:80]}, tin["verts"], tin["tris"]),
                          "breaklines": raw.get("breaklines") or [], "soft_breaklines": raw.get("soft_breaklines") or [], "outer": raw.get("outer") or None,
                          "hides": raw.get("hides") or [], "max_edge": float(raw.get("max_edge") or 0.0), "source": raw.get("cloud") or raw.get("path") or "points"}
    given = S["clouds"].get(str(raw.get("cloud") or ""), {}).get("count") or raw.get("given") or len(pts)
    thin = {"thinned_from": int(given)} if given > T.MAX_TIN // 2 else {}
    S["surfaces"][sid].update(thin)
    return {**summary_surface(S["surfaces"][sid]), "unrecovered": tin.get("unrecovered", 0)}


def summary_surface(s: dict) -> dict:
    m = mesh_of(s)
    v = m["verts"]
    return {"id": s["id"], "name": s["name"], "points": len(v), "triangles": len(m["tris"]), "z": [float(v[:, 2].min()), float(v[:, 2].max())] if len(v) else None, **({"thinned_from": s["thinned_from"]} if s.get("thinned_from") else {})}


def tin_of(S: dict, sid: str) -> dict:
    s = S["surfaces"].get(sid)
    if s is None:
        raise KeyError("No surface %s." % sid if sid else "Make a surface first.")
    return mesh_of(s)


def add_pad(S: dict, raw: dict) -> dict:
    outline = raw.get("outline") or []
    if len(outline) < 3:
        raise SiteError("A pad outline has three points or more.")
    kind = str(raw.get("type") or "pad")
    if kind not in ("pad", "pond", "swale"):
        raise SiteError("A grading object is a pad, a pond or a swale.")
    pid = new_id(S, "G")
    S["pads"][pid] = {"id": pid, "type": kind, "name": str(raw.get("name") or kind.capitalize())[:80], "outline": [[float(p[0]), float(p[1])] for p in outline], "z": float(raw.get("z", 0.0)),
                      "depth": float(raw.get("depth", 1500.0)), "slope": float(raw.get("slope", 2.0)), "surface": str(raw.get("surface") or next(iter(S["surfaces"]), ""))}
    return S["pads"][pid]


def pad_volume(S: dict, pid: str) -> dict:
    p = S["pads"].get(pid)
    if p is None:
        raise KeyError("No grading object %s." % pid)
    tin = tin_of(S, p["surface"])
    z0 = p["z"] if p["type"] == "pad" else p["z"] - p["depth"]
    v = T.volume_to_plane(tin, p["outline"], z0)
    return {"id": pid, "level": z0, **v}


def add_structure(S: dict, raw: dict) -> dict:
    sid = new_id(S, "MH")
    at = [float(raw["at"][0]), float(raw["at"][1])] if raw.get("at") else None
    if at is None:
        raise SiteError("A structure needs a place [x, y].")
    rim = raw.get("rim")
    if rim is None and S["surfaces"]:
        z = T.sample(tin_of(S, next(iter(S["surfaces"]))), np.array([at]))[0]
        rim = None if np.isnan(z) else float(z)
    if rim is None:
        raise SiteError("Give the rim level, or add a surface to take it from.")
    S["structures"][sid] = {"id": sid, "name": str(raw.get("name") or sid)[:40], "at": at, "rim": float(rim), "invert": float(raw.get("invert", float(rim) - 1500.0)), "diameter": float(raw.get("diameter", 1200.0)),
                            "network": str(raw.get("network") or "storm")}
    return S["structures"][sid]


def add_pipe(S: dict, raw: dict) -> dict:
    a, b = str(raw.get("from") or ""), str(raw.get("to") or "")
    if a not in S["structures"] or b not in S["structures"] or a == b:
        raise SiteError("A pipe runs from one structure to another.")
    sa, sb = S["structures"][a], S["structures"][b]
    pid = new_id(S, "PP")
    inv_a = float(raw.get("invert_out", sa["invert"]))
    inv_b = float(raw.get("invert_in", sb["invert"]))
    S["pipes"][pid] = {"id": pid, "from": a, "to": b, "diameter": float(raw.get("diameter", 300.0)), "invert_out": inv_a, "invert_in": inv_b, "network": sa["network"]}
    return S["pipes"][pid]


def network_check(S: dict, min_slope: float = 0.5, min_cover: float = 900.0) -> list:
    out = []
    for p in S["pipes"].values():
        sa, sb = S["structures"][p["from"]], S["structures"][p["to"]]
        L = math.dist(sa["at"], sb["at"])
        slope = (p["invert_out"] - p["invert_in"]) / max(L, 1e-6) * 100.0
        if slope < min_slope:
            out.append({"pipe": p["id"], "check": "slope", "detail": "%.2f percent, under %.2f percent" % (slope, min_slope)})
        cover = min(sa["rim"] - p["invert_out"], sb["rim"] - p["invert_in"]) - p["diameter"]
        if cover < min_cover:
            out.append({"pipe": p["id"], "check": "cover", "detail": "%.0f mm of cover, under %.0f mm" % (cover, min_cover)})
        if p["invert_out"] > sa["rim"] or p["invert_in"] > sb["rim"]:
            out.append({"pipe": p["id"], "check": "invert", "detail": "an invert sits above a rim"})
    for s in S["structures"].values():
        outs = [p for p in S["pipes"].values() if p["from"] == s["id"]]
        ins = [p for p in S["pipes"].values() if p["to"] == s["id"]]
        if outs and ins and min(p["invert_in"] for p in ins) < max(p["invert_out"] for p in outs):
            out.append({"structure": s["id"], "check": "drop", "detail": "an outlet sits higher than an inlet"})
    return out


def mesh(S: dict) -> dict:
    import manifold3d as mf

    verts, tris, t0, cols, ids, guids, classes = [], [], [], [], [], [], []
    nv = nt = 0

    def add(v, t, colour, guid, cls, per_vertex=None):
        nonlocal nv, nt
        v = np.asarray(v, float)
        t = np.asarray(t, np.int64)
        if not len(v) or not len(t):
            return
        verts.append(v)
        tris.append(t + nv)
        t0.append(nt)
        cols.append(list(colour) + [1.0])
        ids.append(len(ids) + 1)
        guids.append(guid)
        classes.append(cls)
        nv += len(v)
        nt += len(t)

    for s in S["surfaces"].values():
        if s.get("hidden"):
            continue
        tin = tin_of(S, s["id"])
        v, t = tin["verts"], tin["tris"]
        if S["show"].get("bands", True):
            z = v[:, 2]
            q = np.floor(np.clip((z - z.min()) / max(float(z.max() - z.min()), 1e-9), 0, 0.999) * 8)
            tq = q[t].min(axis=1)
            for k in range(8):
                sel = np.nonzero(tq == k)[0]
                if len(sel):
                    c = (0.24 + 0.54 * k / 7, 0.48 + 0.18 * k / 7, 0.30 + 0.14 * k / 7)
                    sub = t[sel]
                    used, inv = np.unique(sub, return_inverse=True)
                    add(v[used], inv.reshape(-1, 3), c, "%s-b%d" % (s["id"], k), "IfcGeographicElement")
        else:
            add(v, t, (0.42, 0.56, 0.38), s["id"], "IfcGeographicElement")
        if S["show"].get("slopes"):
            arr, atr = [], []
            for sl in T.slopes(tin, max(1, len(t) // 400)):
                c = np.asarray(sl["at"]) + [0, 0, 40]
                dx, dy = sl["dir"]
                fwd, side = np.array([dx, dy, 0.0]) * 900.0, np.array([-dy, dx, 0.0]) * 300.0
                k = len(arr)
                arr += [c + fwd, c - fwd * 0.5 + side, c - fwd * 0.5 - side]
                atr += [[k, k + 1, k + 2]]
            add(arr, atr, (0.90, 0.40, 0.20), "%s-slopes" % s["id"], "IfcAnnotation")
    from app.site import corridor as C

    for c in S["corridors"].values():
        for part, colour, v, t in C.painted(c):
            add(v + [0, 0, 20], t, colour, c["id"] if part == "lane" else "%s-%s" % (c["id"], part), "IfcRoad")
    for j in (S.get("junctions") or {}).values():
        jm = mesh_of(j)
        add(jm["verts"] + [0, 0, 20], jm["tris"], C.PAINT["lane"], j["id"], "IfcRoad")
    if S.get("gradings"):
        from app.site import grading as G

        for g in S["gradings"].values():
            gt = G.graded_tin(g)
            add(gt["verts"] + [0, 0, 20], gt["tris"], (0.78, 0.62, 0.40), g["id"], "IfcEarthworksFill")
    for p in S["pads"].values():
        z0 = p["z"] if p["type"] == "pad" else p["z"] - p["depth"]
        ring = p["outline"]
        try:
            cs = mf.CrossSection([[tuple(q) for q in ring]])
            body = cs.extrude(80.0).translate([0, 0, z0 - 40.0])
            m = body.to_mesh()
            add(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), (0.80, 0.72, 0.48) if p["type"] == "pad" else (0.35, 0.55, 0.80), p["id"], "IfcEarthworksFill" if p["type"] == "pad" else "IfcEarthworksCut")
        except Exception:
            pass
    for s in S["structures"].values():
        body = mf.Manifold.cylinder(max(s["rim"] - s["invert"], 100.0), s["diameter"] / 2.0, s["diameter"] / 2.0, 24).translate([s["at"][0], s["at"][1], s["invert"]])
        m = body.to_mesh()
        add(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), (0.55, 0.55, 0.58), s["id"], "IfcDistributionChamberElement")
    for p in S["pipes"].values():
        sa, sb = S["structures"][p["from"]], S["structures"][p["to"]]
        a = np.array([sa["at"][0], sa["at"][1], p["invert_out"] + p["diameter"] / 2.0])
        b = np.array([sb["at"][0], sb["at"][1], p["invert_in"] + p["diameter"] / 2.0])
        d = b - a
        L = float(np.linalg.norm(d))
        if L < 1.0:
            continue
        z = d / L
        x = np.cross([0.0, 0.0, 1.0], z)
        x = x / np.linalg.norm(x) if np.linalg.norm(x) > 1e-9 else np.array([1.0, 0.0, 0.0])
        y = np.cross(z, x)
        M4 = np.eye(4)
        M4[0:3, 0], M4[0:3, 1], M4[0:3, 2], M4[0:3, 3] = x, y, z, a
        m = mf.Manifold.cylinder(L, p["diameter"] / 2.0, p["diameter"] / 2.0, 16).transform(M4[0:3, :]).to_mesh()
        add(np.asarray(m.vert_properties)[:, :3], np.asarray(m.tri_verts), (0.25, 0.45, 0.75) if p["network"] == "storm" else (0.55, 0.40, 0.25), p["id"], "IfcPipeSegment")
    for r in S["routes"].values():
        pts = np.asarray(r["points"], float)
        rib, rt = [], []
        for a, b in zip(pts, pts[1:]):
            d = b - a
            L = float(np.linalg.norm(d[:2])) or 1.0
            n = np.array([-d[1], d[0], 0.0]) / L * 300.0
            k = len(rib)
            rib += [a - n + [0, 0, 60], a + n + [0, 0, 60], b + n + [0, 0, 60], b - n + [0, 0, 60]]
            rt += [[k, k + 1, k + 2], [k, k + 2, k + 3]]
        add(rib, rt, (0.85, 0.25, 0.65), r["id"], "IfcAnnotation")
    rain = S.get("rain")
    if rain:
        rib, rt = [], []
        for a, b in rain.get("paths", [])[:8000]:
            a, b = np.asarray(a), np.asarray(b)
            d = b - a
            L = float(np.linalg.norm(d[:2])) or 1.0
            n = np.array([-d[1], d[0], 0.0]) / L * 80.0
            k = len(rib)
            rib += [a - n + [0, 0, 50], a + n + [0, 0, 50], b + n + [0, 0, 50], b - n + [0, 0, 50]]
            rt += [[k, k + 1, k + 2], [k, k + 2, k + 3]]
        add(rib, rt, (0.20, 0.55, 0.95), "rain-paths", "IfcAnnotation")
        c = float(rain.get("cell", 1000.0)) / 2.0
        pv, pt = [], []
        for x, y, dep in rain.get("ponds", [])[:12000]:
            k = len(pv)
            zz = 0.0
            pv += [[x - c, y - c, zz], [x + c, y - c, zz], [x + c, y + c, zz], [x - c, y + c, zz]]
            pt += [[k, k + 1, k + 2], [k, k + 2, k + 3]]
        if pv and S["surfaces"]:
            tin = tin_of(S, next(iter(S["surfaces"])))
            pv = np.asarray(pv)
            g = T.sample(tin, pv[:, :2])
            base = np.nan_to_num(g, nan=float(np.nanmean(g)) if np.isfinite(g).any() else 0.0)
            dep = np.repeat([p[2] for p in rain["ponds"][:12000]], 4)
            pv[:, 2] = base + dep
            add(pv, pt, (0.25, 0.50, 0.95), "rain-ponds", "IfcAnnotation")
    if not verts:
        return {"verts": np.zeros((0, 3)), "tris": np.zeros((0, 3), np.uint32), "tstart": np.zeros(0, np.int64), "colours": np.zeros((0, 4), np.float32), "ids": np.zeros(0, np.int64), "guids": np.array([]), "classes": np.array([])}
    return {"verts": np.concatenate(verts), "tris": np.concatenate(tris).astype(np.uint32), "tstart": np.asarray(t0, np.int64), "colours": np.asarray(cols, np.float32),
            "ids": np.asarray(ids, np.int64), "guids": np.asarray(guids), "classes": np.asarray(classes)}
