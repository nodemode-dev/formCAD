import math

import numpy as np

from app.doc import ids
from app.site.store import SiteError


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _cross(p, q, r, s) -> bool:
    return _orient(p, q, r) * _orient(p, q, s) < 0 and _orient(r, s, p) * _orient(r, s, q) < 0


def _edges(tris: list) -> dict:
    m = {}
    for i, t in enumerate(tris):
        for k in range(3):
            a, b = t[k], t[(k + 1) % 3]
            m.setdefault((min(a, b), max(a, b)), []).append(i)
    return m


def enforce(verts: np.ndarray, tris: np.ndarray, segments: list, max_iter: int = 20000) -> tuple:
    from collections import deque

    xy = verts[:, :2]
    T = [list(map(int, t)) for t in tris]
    E = _edges(T)

    def key(u, v):
        return (min(u, v), max(u, v))

    def drop(i):
        t = T[i]
        for k in range(3):
            E[key(t[k], t[(k + 1) % 3])].remove(i)

    def put(i, t):
        if _orient(xy[t[0]], xy[t[1]], xy[t[2]]) < 0:
            t = [t[0], t[2], t[1]]
        T[i] = t
        for v in t:
            around.setdefault(v, set()).add(i)
        for k in range(3):
            E.setdefault(key(t[k], t[(k + 1) % 3]), []).append(i)

    around = {}
    for i, t in enumerate(T):
        for v in t:
            around.setdefault(v, set()).add(i)

    def walk(a, b):
        out = []
        t = None
        for i in around.get(a, ()):
            if a in T[i]:
                e = [v for v in T[i] if v != a]
                if _cross(xy[a], xy[b], xy[e[0]], xy[e[1]]):
                    t = i
                    break
        while t is not None:
            out.append(key(*e))
            ts = E.get(key(*e)) or []
            t = next((i for i in ts if i != t), None)
            if t is None:
                return None
            o = next(v for v in T[t] if v not in e)
            if o == b:
                return out
            e = next(([o, v] for v in e if _cross(xy[a], xy[b], xy[o], xy[v])), None)
            if e is None or len(out) > len(T):
                return None
        return None

    missing = 0
    for a, b in segments:
        if a == b or E.get(key(a, b)):
            continue
        found = walk(a, b)
        q = deque(found if found is not None else [e for e, ts in E.items() if ts and a not in e and b not in e and _cross(xy[a], xy[b], xy[e[0]], xy[e[1]])])
        it = stall = 0
        while q and it < max_iter and stall <= len(q):
            it += 1
            u, v = q.popleft()
            ts = E.get((u, v)) or []
            if len(ts) != 2:
                stall += 1
                continue
            i0, i1 = ts
            o0 = next(x for x in T[i0] if x not in (u, v))
            o1 = next(x for x in T[i1] if x not in (u, v))
            if _orient(xy[o0], xy[o1], xy[u]) * _orient(xy[o0], xy[o1], xy[v]) >= 0:
                q.append((u, v))
                stall += 1
                continue
            stall = 0
            drop(i0)
            drop(i1)
            put(i0, [o0, o1, u])
            put(i1, [o1, o0, v])
            E.pop((u, v), None)
            n = key(o0, o1)
            if a not in n and b not in n and _cross(xy[a], xy[b], xy[o0], xy[o1]):
                q.append(n)
        if not E.get(key(a, b)):
            missing += 1
    return np.asarray(T, np.int64), missing


def constrained(pts: np.ndarray, breaklines: list, outer: list | None = None, hides: list | None = None, max_edge: float = 0.0) -> dict:
    from scipy.spatial import Delaunay

    from app.site import tin as Tn

    base = Tn.decimate(pts, Tn.MAX_TIN // 2, ground=True)
    lines = [np.asarray(b, float) for b in (breaklines or []) if len(b) >= 2]
    for poly in [outer] + list(hides or []):
        if poly:
            p = np.asarray(poly, float)
            if p.shape[1] == 2:
                z = Tn.sample({"verts": base, "tris": Delaunay(base[:, :2]).simplices.astype(np.int64)}, p)
                p = np.c_[p, np.nan_to_num(z, nan=float(np.nanmean(base[:, 2])))]
            lines.append(np.vstack([p, p[:1]]))
    nb = len([b for b in (breaklines or []) if len(b) >= 2])
    lines = _split_crossings(lines)
    allp = np.vstack([l[:, :3] for l in lines] + [base]) if lines else base
    allp = allp[Tn.distinct(allp)].copy()
    if len(allp) < 3:
        raise SiteError("A surface needs three points or more.")
    segs = []
    from scipy.spatial import cKDTree

    tree = cKDTree(allp[:, :2])
    for li, l in enumerate(lines):
        idx = tree.query(l[:, :2])[1].tolist()
        for i, j in zip(idx, idx[1:]):
            if i != j:
                segs += _through(allp, i, j, setz=li < nb, tree=tree)
    tri = Delaunay(allp[:, :2]).simplices.astype(np.int64)
    missing = 0
    if segs:
        from app.site.merge import crossed

        s = np.asarray(segs)
        on = crossed({"verts": allp, "tris": tri}, allp[s[:, 0]], allp[s[:, 1]], True)
        part, missing = enforce(allp, tri[on], segs)
        tri = np.vstack([tri[~on], part])
    c = allp[tri][:, :, :2].mean(axis=1)
    keep = np.ones(len(tri), bool)
    if outer:
        keep &= _inside(c, np.asarray(outer, float)[:, :2])
    for h in hides or []:
        keep &= ~_inside(c, np.asarray(h, float)[:, :2])
    tri = tri[keep]
    if max_edge > 0:
        e = np.max([np.linalg.norm(allp[tri[:, i], :2] - allp[tri[:, (i + 1) % 3], :2], axis=1) for i in range(3)], axis=0)
        tri = tri[e <= max_edge]
    return {"verts": allp, "tris": tri, "constraints": len(segs), "unrecovered": missing}


def build(pts: np.ndarray, raw: dict) -> dict:
    from app.site import tin as Tn

    soft = [b for b in raw.get("soft_breaklines") or [] if len(b) >= 2]
    hard = [b for b in raw.get("breaklines") or [] if len(b) >= 2]
    me = float(raw.get("max_edge") or 0.0)
    if soft:
        pts = np.asarray(Tn.build_tin(pts, soft, 0.0)["verts"], float)
    if not hard and not raw.get("outer") and not raw.get("hides"):
        return Tn.build_tin(pts, None, me)
    return constrained(pts, hard, raw.get("outer"), raw.get("hides"), me)


def edit_surface(S: dict, sid: str, raw: dict) -> dict:
    from app.site import store as St

    s = S["surfaces"].get(sid)
    if s is None:
        raise KeyError("No surface %s." % sid)
    op = str(raw.get("op") or "")
    v = St.mesh_of(s)["verts"].copy()
    if op == "add_points":
        add = np.asarray([[float(c) for c in p[:3]] for p in raw.get("points") or []], float)
        if not len(add):
            raise SiteError("Give the points to add as x, y, z.")
        v = np.vstack([v, add])
    elif op in ("delete_points", "raise", "lower", "set_z"):
        poly = np.asarray(raw.get("inside") or [], float)
        if len(poly) < 3:
            raise SiteError("Give the area as a closed outline of three points or more.")
        sel = _inside(v[:, :2], poly[:, :2])
        if not sel.any():
            raise SiteError("No surface point lies inside that outline.")
        if op == "delete_points":
            v = v[~sel]
        elif op == "set_z":
            v[sel, 2] = float(raw.get("z", 0.0))
        else:
            v[sel, 2] += float(raw.get("by", 0.0)) * (1 if op == "raise" else -1)
    elif op == "add_breakline":
        pl = raw.get("points") or []
        if len(pl) < 2:
            raise SiteError("A breakline has two points or more.")
        s.setdefault("soft_breaklines" if raw.get("soft") else "breaklines", []).append([[float(c) for c in p[:3]] for p in pl])
    elif op == "boundary":
        kind = str(raw.get("kind") or "outer")
        pl = raw.get("points") or []
        if kind == "clear":
            s["outer"], s["hides"] = None, []
        elif len(pl) < 3:
            raise SiteError("A boundary has three points or more.")
        elif kind == "outer":
            s["outer"] = [[float(p[0]), float(p[1])] for p in pl]
        elif kind == "hide":
            s.setdefault("hides", []).append([[float(p[0]), float(p[1])] for p in pl])
        else:
            raise SiteError("A boundary is outer, hide or clear.")
    elif op == "swap_edge":
        a, b = int(raw.get("a", -1)), int(raw.get("b", -1))
        T = St.mesh_of(s)["tris"].tolist()
        E = _edges(T)
        ts = E.get((min(a, b), max(a, b))) or []
        if len(ts) != 2:
            raise SiteError("That edge is not shared by two triangles.")
        o0 = next(x for x in T[ts[0]] if x not in (a, b))
        o1 = next(x for x in T[ts[1]] if x not in (a, b))
        xy = v[:, :2]
        if _orient(xy[o0], xy[o1], xy[a]) * _orient(xy[o0], xy[o1], xy[b]) >= 0:
            raise SiteError("Swapping that edge would fold the surface.")
        out = []
        for t in ([o0, o1, a], [o1, o0, b]):
            out.append(t if _orient(xy[t[0]], xy[t[1]], xy[t[2]]) > 0 else [t[0], t[2], t[1]])
        T[ts[0]], T[ts[1]] = out
        St.set_mesh(s, v, T)
        return {**St.summary_surface(s), "op": op}
    elif op != "rebuild":
        raise SiteError("A surface edit is add_points, delete_points, raise, lower, set_z, add_breakline, boundary, swap_edge or rebuild.")
    tin = build(v, {"breaklines": s.get("breaklines"), "soft_breaklines": s.get("soft_breaklines") if op == "add_breakline" and raw.get("soft") else None,
                    "outer": s.get("outer"), "hides": s.get("hides"), "max_edge": s.get("max_edge", 0.0)})
    St.set_mesh(s, tin["verts"], tin["tris"])
    return {**St.summary_surface(s), "op": op, "unrecovered": tin.get("unrecovered", 0)}


def _through(P: np.ndarray, i: int, j: int, tol: float = 1.0, setz: bool = True, tree=None) -> list:
    a, b = P[i, :2], P[j, :2]
    d = b - a
    L2 = float(d @ d)
    if L2 <= 0:
        return []
    lo, hi = np.minimum(a, b) - tol, np.maximum(a, b) + tol
    if tree is not None:
        cand = np.asarray(sorted(tree.query_ball_point((a + b) / 2.0, np.sqrt(L2) / 2.0 + tol)), np.int64)
    else:
        cand = np.nonzero(np.all((P[:, :2] >= lo) & (P[:, :2] <= hi), axis=1))[0]
    w = P[cand, :2] - a
    t = (w @ d) / L2
    off = np.abs(w[:, 0] * d[1] - w[:, 1] * d[0]) / np.sqrt(L2)
    on = (off <= tol) & (t > 1e-9) & (t < 1 - 1e-9) & (cand != i) & (cand != j)
    mids = cand[on][np.argsort(t[on])]
    if setz:
        for k, tk in zip(mids, np.sort(t[on])):
            P[k, 2] = P[i, 2] + tk * (P[j, 2] - P[i, 2])
    chain = [i] + mids.tolist() + [j]
    return list(zip(chain, chain[1:]))


def _split_crossings(lines: list) -> list:
    segs = [(li, k, l[k, :3], l[k + 1, :3]) for li, l in enumerate(lines) for k in range(len(l) - 1)]
    extra = {}
    if not segs:
        return lines
    ends = np.asarray([[s[2][:2], s[3][:2]] for s in segs])
    lo, hi = ends.min(axis=1), ends.max(axis=1)
    for i in range(len(segs)):
        li, ki, p, q = segs[i]
        for j in (i + 1 + np.nonzero((lo[i + 1:] <= hi[i]).all(axis=1) & (hi[i + 1:] >= lo[i]).all(axis=1))[0]).tolist():
            lj, kj, r, s = segs[j]
            if li == lj and abs(ki - kj) <= 1:
                continue
            if not _cross(p, q, r, s):
                continue
            d = (q[0] - p[0]) * (s[1] - r[1]) - (q[1] - p[1]) * (s[0] - r[0])
            t = ((r[0] - p[0]) * (s[1] - r[1]) - (r[1] - p[1]) * (s[0] - r[0])) / d
            u = ((r[0] - p[0]) * (q[1] - p[1]) - (r[1] - p[1]) * (q[0] - p[0])) / d
            z = ((p[2] + t * (q[2] - p[2])) + (r[2] + u * (s[2] - r[2]))) / 2.0
            x = p + t * (q - p)
            pt = np.array([x[0], x[1], z])
            extra.setdefault((li, ki), []).append((t, pt))
            extra.setdefault((lj, kj), []).append((u, pt))
    out = []
    for li, l in enumerate(lines):
        rows = [l[0, :3]]
        for k in range(len(l) - 1):
            rows += [pt for _, pt in sorted(extra.get((li, k), []), key=lambda e: e[0])]
            rows.append(l[k + 1, :3])
        out.append(np.asarray(rows, float))
    return out


def _inside(pts: np.ndarray, poly: np.ndarray) -> np.ndarray:
    x, y = pts[:, 0], pts[:, 1]
    out = np.zeros(len(pts), bool)
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cond = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / ((y1 - y0) if y1 != y0 else 1e-12) + x0)
        out ^= cond
    return out


def balance_pad(S: dict, pid: str, target_net: float = 0.0, tol: float = 0.05) -> dict:
    from app.site import store as St

    pad = S["pads"].get(pid)
    if pad is None:
        raise KeyError("No pad %s." % pid)
    z0 = float(pad["z"])

    def net(z):
        pad["z"] = z
        v = St.pad_volume(S, pid)
        return float(v["cut_m3"]) - float(v["fill_m3"]) - target_net, v

    lo, hi = z0 - 20000.0, z0 + 20000.0
    flo, _ = net(lo)
    fhi, _ = net(hi)
    if flo * fhi > 0:
        pad["z"] = z0
        raise SiteError("No pad level within 20 m balances the earthwork to that target.")
    v = None
    for _ in range(60):
        mid = (lo + hi) / 2.0
        f, v = net(mid)
        if abs(f) <= tol or hi - lo < 1.0:
            break
        if (f > 0) == (flo > 0):
            lo, flo = mid, f
        else:
            hi = mid
    pad["z"] = round(mid, 1)
    return {"pad": pid, "z": pad["z"], "volumes": St.pad_volume(S, pid)}


def mass_haul(corridor: dict, shrink: float = 0.9) -> dict:
    from app.site.corridor import sections_of

    secs = [s for s in sections_of(corridor) if "cut_m2" in s]
    if len(secs) < 2:
        raise SiteError("The corridor needs sections with ground to draw a mass-haul diagram; make it over a surface.")
    rows, acc = [{"sta": secs[0]["sta"], "ordinate_m3": 0.0}], 0.0
    for a, b in zip(secs, secs[1:]):
        L = (b["sta"] - a["sta"]) / 1000.0
        cut = (a["cut_m2"] + b["cut_m2"]) / 2.0 * L * shrink
        fill = (a["fill_m2"] + b["fill_m2"]) / 2.0 * L
        acc += cut - fill
        rows.append({"sta": b["sta"], "ordinate_m3": round(acc, 2)})
    o = [r["ordinate_m3"] for r in rows]
    return {"rows": rows, "shrink": shrink, "final_m3": round(acc, 2), "peak_m3": round(max(o), 2), "trough_m3": round(min(o), 2),
            "balance": "surplus to waste" if acc > 0 else "borrow needed" if acc < 0 else "balanced"}


def _p3(p) -> str:
    return "%.4f %.4f %.4f" % (p[1] / 1000.0, p[0] / 1000.0, (p[2] if len(p) > 2 else 0.0) / 1000.0)


def _p2(p) -> str:
    return "%.4f %.4f" % (p[1] / 1000.0, p[0] / 1000.0)


def extend_landxml(text: str, S: dict) -> str:
    import xml.etree.ElementTree as ET

    from app.site.align import NS

    ET.register_namespace("", NS)
    root = ET.fromstring(text.split("\n", 1)[1] if text.startswith("<?xml") else text)
    q = lambda t: "{%s}%s" % (NS, t)
    for sf, s in zip(root.iter(q("Surface")), S["surfaces"].values()):
        src = ET.Element(q("SourceData"))
        if s.get("breaklines") or s.get("soft_breaklines"):
            bls = ET.SubElement(src, q("Breaklines"))
            for kind, rows in (("standard", s.get("breaklines") or []), ("nondestructive", s.get("soft_breaklines") or [])):
                for b in rows:
                    ET.SubElement(ET.SubElement(bls, q("Breakline"), {"brkType": kind}), q("PntList3D")).text = " ".join(_p3(p) for p in b)
        if s.get("outer") or s.get("hides"):
            bd = ET.SubElement(src, q("Boundaries"))
            for kind, rows in (("outer", [s["outer"]] if s.get("outer") else []), ("void", s.get("hides") or [])):
                for b in rows:
                    ET.SubElement(ET.SubElement(bd, q("Boundary"), {"bndType": kind, "edgeTrim": "true", "name": kind}), q("PntList2D")).text = " ".join(_p2(p) for p in b)
        if len(src):
            sf.insert(0, src)
    pts = list((S.get("points") or {}).values())
    if pts:
        cg = ET.Element(q("CgPoints"))
        for p in pts:
            ET.SubElement(cg, q("CgPoint"), {"name": p["name"], **({"desc": p["code"]} if p.get("code") else {})}).text = _p3([p["x"], p["y"], p["z"]])
        root.insert(1, cg)
    if S.get("gradings"):
        pf = ET.SubElement(root, q("PlanFeatures"), {"name": "Grading"})
        for g in S["gradings"].values():
            f = ET.SubElement(pf, q("PlanFeature"), {"name": g["name"]})
            line = list(g["feature"]) + ([g["feature"][0]] if g["closed"] else [])
            cgm = ET.SubElement(f, q("CoordGeom"))
            for a, b in zip(line, line[1:]):
                el = ET.SubElement(cgm, q("Line"))
                ET.SubElement(el, q("Start")).text = _p3(a)
                ET.SubElement(el, q("End")).text = _p3(b)
    if S["structures"]:
        nets = ET.SubElement(root, q("PipeNetworks"))
        for net in sorted({s["network"] for s in S["structures"].values()}):
            pn = ET.SubElement(nets, q("PipeNetwork"), {"name": net, "pipeNetType": "storm" if net == "storm" else "sanitary" if net == "sanitary" else "other"})
            ss = ET.SubElement(pn, q("Structs"))
            for s in S["structures"].values():
                if s["network"] != net:
                    continue
                st = ET.SubElement(ss, q("Struct"), {"name": s["id"], "desc": s["name"], "elevRim": "%.4f" % (s["rim"] / 1000.0), "elevSump": "%.4f" % (s["invert"] / 1000.0)})
                ET.SubElement(st, q("Center")).text = _p2(s["at"])
                ET.SubElement(st, q("CircStruct"), {"diameter": "%.4f" % (s["diameter"] / 1000.0)})
                ends = [(p["invert_in"], "in", p["id"]) for p in S["pipes"].values() if p["to"] == s["id"]] + [(p["invert_out"], "out", p["id"]) for p in S["pipes"].values() if p["from"] == s["id"]]
                for level, way, pid in ends:
                    ET.SubElement(st, q("Invert"), {"elev": "%.4f" % (level / 1000.0), "flowDir": way, "refPipe": pid})
            pp = ET.SubElement(pn, q("Pipes"))
            for p in S["pipes"].values():
                if p.get("network", net) != net:
                    continue
                run = math.dist(S["structures"][p["from"]]["at"], S["structures"][p["to"]]["at"])
                el = ET.SubElement(pp, q("Pipe"), {"name": p["id"], "refStart": p["from"], "refEnd": p["to"], "length": "%.4f" % (run / 1000.0)})
                ET.SubElement(el, q("CircPipe"), {"diameter": "%.4f" % (p["diameter"] / 1000.0)})
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")


def _nums(t) -> list:
    return [float(x) for x in (t or "").replace(",", " ").split()]


def _across(root, ns: str):
    """Pipe and manhole diameters have a unit of their own in LandXML, often inches in a file in feet."""
    from app.site.exchange import FEET, METRES, _unit_of

    head = root.find(ns + "Units")
    m = next(iter(head), None) if head is not None else None
    name = (m.get("diameterUnit") or "").lower().replace(" ", "") if m is not None else ""
    k = FEET.get(name) or METRES.get(name)
    small = 0.0254 if m is not None and m.tag == ns + "Imperial" else 0.001
    line = _unit_of(root, ns)
    return lambda v: float(v) * 1000.0 * (k or (small if float(v) > 10.0 else line))


def read_extra(text: str) -> dict:
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        raise SiteError("The LandXML file cannot be read: %s" % err)
    ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
    pts = []
    for el in root.iter(ns + "CgPoint"):
        v = _nums(el.text)
        if len(v) >= 2:
            pts.append({"name": el.get("name") or "", "code": el.get("desc") or el.get("code") or "", "x": v[1] * 1000.0, "y": v[0] * 1000.0, "z": (v[2] * 1000.0) if len(v) > 2 else 0.0})
    surf = {}
    for nth, sf in enumerate(root.iter(ns + "Surface")):
        d = {"breaklines": [], "soft_breaklines": [], "outer": None, "hides": []}
        for b in sf.iter(ns + "Breakline"):
            for pl in b.iter(ns + "PntList3D"):
                v = _nums(pl.text)
                line = [[v[i + 1] * 1000.0, v[i] * 1000.0, v[i + 2] * 1000.0] for i in range(0, len(v) - 2, 3)]
                if len(line) >= 2:
                    d["soft_breaklines" if (b.get("brkType") or "").lower() == "nondestructive" else "breaklines"].append(line)
        for b in sf.iter(ns + "Boundary"):
            ring = []
            for tag, k in (("PntList2D", 2), ("PntList3D", 3)):
                for pl in b.iter(ns + tag):
                    v = _nums(pl.text)
                    ring = [[v[i + 1] * 1000.0, v[i] * 1000.0] for i in range(0, len(v) - k + 1, k)]
            if len(ring) >= 3:
                if b.get("bndType") == "outer" and d["outer"] is None:
                    d["outer"] = ring
                elif b.get("bndType") in ("void", "island", "hide"):
                    d["hides"].append(ring)
        surf[nth] = d
    structs, pipes, inverts = [], [], {}
    across = _across(root, ns)
    for el in root.iter(ns + "Struct"):
        c = el.find(ns + "Center")
        v = _nums(c.text) if c is not None else []
        circ = el.find(ns + "CircStruct")
        net = None
        for i in el.iter(ns + "Invert"):
            if i.get("elev") and i.get("refPipe"):
                inverts[(i.get("refPipe"), el.get("name"))] = float(i.get("elev")) * 1000.0
        structs.append({"name": el.get("name"), "desc": el.get("desc") or el.get("name"), "at": [v[1] * 1000.0, v[0] * 1000.0] if len(v) >= 2 else None,
                        "rim": float(el.get("elevRim", "nan")) * 1000.0, "invert": float(el.get("elevSump", "nan")) * 1000.0,
                        "diameter_mm": across(circ.get("diameter")) if circ is not None and circ.get("diameter") else 1200.0, "network": net})
    for pn in root.iter(ns + "PipeNetwork"):
        kind = pn.get("pipeNetType") or "storm"
        for el in pn.iter(ns + "Struct"):
            for s in structs:
                if s["name"] == el.get("name"):
                    s["network"] = kind if kind in ("storm", "sanitary") else "storm"
        for el in pn.iter(ns + "Pipe"):
            circ = el.find(ns + "CircPipe")
            level = lambda old, node: float(el.get(old)) * 1000.0 if el.get(old) else inverts.get((el.get("name"), node))
            pipes.append({"name": el.get("name"), "from": el.get("refStart"), "to": el.get("refEnd"), "diameter_mm": across(circ.get("diameter")) if circ is not None and circ.get("diameter") else 300.0,
                          "invert_out": level("elevStart", el.get("refStart")), "invert_in": level("elevEnd", el.get("refEnd"))})
    feats = []
    for f in root.iter(ns + "PlanFeature"):
        line = []
        for el in f.iter():
            if el.tag in (ns + "Start", ns + "End"):
                v = _nums(el.text)
                if len(v) >= 2:
                    p = [v[1] * 1000.0, v[0] * 1000.0, v[2] * 1000.0 if len(v) > 2 else 0.0]
                    if not line or line[-1] != p:
                        line.append(p)
        if len(line) >= 2:
            feats.append({"name": f.get("name") or "Feature", "points": line})
    return {"points": pts, "surfaces": surf, "structures": structs, "pipes": pipes, "features": feats}


def add_points(S: dict, raw: dict) -> dict:
    rows = raw.get("points") or []
    if not rows:
        raise SiteError("Give the points as a list of x, y, z with an optional name and code.")
    P = S.setdefault("points", {})
    made = []
    base = ids.base_of(S)
    n = 1 if base else len(P) + 1
    stem = "CP" + ids.mark_of(base) + "%d"
    for r in rows:
        if isinstance(r, dict):
            x, y, z, name, code = float(r["x"]), float(r["y"]), float(r.get("z", 0.0)), str(r.get("name") or ""), str(r.get("code") or "")
        else:
            x, y, z, name, code = float(r[0]), float(r[1]), float(r[2]) if len(r) > 2 else 0.0, "", ""
        while stem % n in P:
            n += 1
        pid = stem % n
        P[pid] = {"id": pid, "name": (name or pid)[:40], "code": code[:40], "x": x, "y": y, "z": z}
        made.append(pid)
    return {"made": made, "points": len(P)}
