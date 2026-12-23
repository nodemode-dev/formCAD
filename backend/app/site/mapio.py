import math
import os

import numpy as np

from app.site import align as A
from app.site import geodesy as Z
from app.site import gis
from app.site import pack
from app.site import plan as P
from app.site import tin as T
from app.site.tin import SiteError

USES = ("auto", "points", "lines", "parcels", "surface")
LEVELS = ("z", "elev", "elevation", "level", "height", "contour", "hoehe", "altitude", "alt")


def _frame(St: dict, crs, sample: np.ndarray) -> tuple:
    g = St.get("geo")
    if g:
        if crs is None or g["crs"]["method"] == "local":
            return g, None
        return g, crs
    if crs is None:
        if np.abs(sample[:, :2]).max() <= 180.0:
            crs = Z.lookup("4326")
        else:
            crs = {"code": "", "name": "Grid of the file", "method": "local", "datum": "", "unit": 1.0}
    mid = np.median(sample[:, :2], axis=0)
    if crs["method"] == "geographic":
        lon, lat = float(mid[0]), float(mid[1])
        if abs(lat) > 84:
            raise SiteError("A site this near a pole needs its own coordinate system; set it first.")
        grid = Z.lookup(("326" if lat >= 0 else "327") + "%02d" % (int((lon + 180.0) // 6.0) % 60 + 1))
        e, n = Z.convert(crs, grid, lon, lat)
        o = [float(e), float(n)]
    else:
        grid, o = crs, mid.tolist()
    St["geo"] = {"crs": grid, "origin": [round(o[0], -1), round(o[1], -1), 0.0], "rotation": 0.0, "scale": 1.0}
    return St["geo"], crs


def _bring(g: dict, crs, p: np.ndarray) -> np.ndarray:
    if crs is not None and crs["method"] != "local" and crs != g["crs"]:
        e, n = Z.convert(crs, g["crs"], p[:, 0], p[:, 1])
        p = np.c_[e, n, p[:, 2:]] if p.shape[1] > 2 else np.c_[e, n]
    return Z.from_map(g, p)


def read(path: str) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".geojson", ".json"):
        return gis.read_geojson(path)
    if ext == ".shp":
        return gis.read_shp(path)
    if ext in (".tif", ".tiff"):
        return gis.read_geotiff(path)
    raise SiteError("Map data comes from GeoJSON, shapefile (.shp) and GeoTIFF elevation files.")


@T.reads_a_file
def bring_in(St: dict, doc_id: str, raw: dict) -> dict:
    from app.site import parcels as L
    from app.site import survey as V
    from app.site.store import add_surface, new_id

    path = str(raw.get("path") or "")
    use = str(raw.get("use") or "auto")
    if use not in USES:
        raise SiteError("Map data is used as %s." % ", ".join(USES))
    d = read(path)
    crs = Z.define(raw["crs"]) if raw.get("crs") else d.get("crs")
    crs = Z.define(crs) if isinstance(crs, (str, int)) else crs
    name = str(raw.get("name") or os.path.splitext(os.path.basename(path))[0])[:60]
    if "z" in d:
        z = d["z"]
        m = d["affine"]
        j, i = np.nonzero(~np.isnan(z))
        if len(j) < 3:
            raise SiteError("The elevation grid holds no levels.")
        lim, k = T.MAX_TIN // 2, 1
        if len(j) > lim:
            k = int(math.ceil(math.sqrt(len(j) / lim)))
            keep = (j % k == 0) & (i % k == 0)
            j, i = j[keep], i[keep]
        p = np.c_[m[0] * i + m[1] * j + m[2], m[3] * i + m[4] * j + m[5], z[j, i] * d["unit_z"]]
        g, crs = _frame(St, crs, p)
        q = _bring(g, crs, p)
        step = 1.6 * math.hypot(m[0], m[3]) * (111320.0 if crs and crs["method"] == "geographic" else (g["crs"].get("unit") or 1.0)) * 1000.0 * k
        s = add_surface(St, doc_id, {"points": q, "name": name, "max_edge": step})
        return {"surface": s["id"], "points": s["points"], "crs": g["crs"]["name"], "geo": Z.describe(St)}
    feats = d["features"]
    if not feats:
        raise SiteError("The map file holds no shapes.")
    allp = np.asarray([p[:2] for f in feats for r in f["parts"] for p in r], float)
    g, crs = _frame(St, crs, allp)
    field = str(raw.get("level_field") or "")

    def level(f):
        for k, v in f["props"].items():
            if (k == field if field else k.lower() in LEVELS) and isinstance(v, (int, float)):
                return float(v)
        return None

    out = {"points": 0, "lines": 0, "parcels": 0, "crs": g["crs"]["name"]}
    pts, lines, areas, ground, brk = [], [], [], [], []
    for f in feats:
        lv = level(f)
        parts = []
        for r in f["parts"]:
            a = np.asarray([(p + [lv if lv is not None else 0.0])[:3] if len(p) < 3 else (p[:3] if p[2] or lv is None else [p[0], p[1], lv]) for p in r], float)
            parts.append(_bring(g, crs, a))
        flat = lv is None and not any(len(p) > 2 for r in f["parts"] for p in r)
        if use == "surface":
            if not flat:
                for a in parts:
                    ground.append(a)
                    if f["kind"] != "point" and len(a) > 1 and raw.get("breaklines"):
                        brk.append(a.tolist())
        elif f["kind"] == "point" and use in ("auto", "points"):
            nm = next((str(v) for k, v in f["props"].items() if k.lower() in ("name", "id", "no", "number", "point") and v not in (None, "")), "")
            cd = next((str(v) for k, v in f["props"].items() if k.lower() in ("code", "desc", "description", "type") and v), "")
            pts.append({"name": nm, "code": cd, "x": parts[0][0, 0], "y": parts[0][0, 1], "z": parts[0][0, 2]})
        elif f["kind"] == "area" and use in ("auto", "parcels") and len(f["parts"][0]) >= 4:
            areas.append((parts[0][:, :2], next((str(v) for k, v in f["props"].items() if k.lower() in ("name", "lot", "number", "label", "id") and v not in (None, "")), "")))
        elif use in ("auto", "lines") and f["kind"] != "point":
            lines += [a for a in parts if len(a) > 1]
    if use == "surface":
        if not ground:
            raise SiteError("None of the shapes carries a level; name the field that holds it.")
        s = add_surface(St, doc_id, {"points": np.vstack(ground), "breaklines": brk, "name": name})
        return {"surface": s["id"], "points": s["points"], "crs": g["crs"]["name"], "geo": Z.describe(St)}
    if pts:
        out["points"] = V.add(St, pts)["made"]
    if len(areas) > 2000:
        lines += [np.c_[a, np.zeros(len(a))] for a, _ in areas]
        areas = []
    for a, nm in areas:
        try:
            L.make(St, a.tolist(), nm)
            out["parcels"] += 1
        except SiteError:
            continue
    if lines:
        mid = new_id(St, "MP")
        at = np.cumsum([0] + [len(a) for a in lines]).tolist()
        St.setdefault("maps", {})[mid] = {"id": mid, "name": name, "pts": pack.points(np.vstack(lines)), "at": pack.rows(at), "count": len(lines)}
        out["lines"] = len(lines)
    if not (out["points"] or out["lines"] or out["parcels"]):
        raise SiteError("The map file holds no shapes of that kind.")
    out["geo"] = Z.describe(St)
    return out


def map_lines(m: dict) -> list:
    p, at = pack.unpoints(m["pts"]), pack.unrows(m["at"])
    return [p[a:b] for a, b in zip(at, at[1:])]


def shapes(St: dict, what: list) -> list:
    from app.site import parcels as L
    from app.site import survey as V
    from app.site.store import tin_of

    out = []
    if "parcels" in what:
        for p in (St.get("parcels") or {}).values():
            d = L.describe(p)
            out.append({"kind": "area", "parts": [[[*q, 0.0] for q in p["ring"]]], "props": {"layer": "parcels", "name": p["name"], "number": p["number"], "area_m2": d["area_m2"], "frontage": d["frontage_m"]}})
    if "alignments" in what:
        for k, al in St["alignments"].items():
            s = P.key_stations(al, 2000.0) if any(e["type"] != "line" for e in al["elements"]) else np.asarray(P.span(al))
            q = P.locate(al, s)
            z = A.profile_zs(al, s)
            out.append({"kind": "line", "parts": [np.c_[q["x"], q["y"], z if z is not None else np.zeros(len(s))].tolist()], "props": {"layer": "alignments", "name": al["name"], "id": k, "length_m": round((s[-1] - s[0]) / 1000.0, 3)}})
    if "points" in what:
        for p in (St.get("points") or {}).values():
            out.append({"kind": "point", "parts": [[[p["x"], p["y"], p["z"]]]], "props": {"layer": "points", "name": p["name"], "code": p["code"], "level": round(p["z"] / 1000.0, 4)}})
        for l in V.linework(St):
            out.append({"kind": "line", "parts": [l["points"]], "props": {"layer": l["layer"], "name": l["code"]}})
    if "drainage" in what:
        for s in St["structures"].values():
            out.append({"kind": "point", "parts": [[[*s["at"], s["rim"]]]], "props": {"layer": "structures", "name": s["name"], "code": s["network"], "level": round(s["rim"] / 1000.0, 4)}})
        for p in St["pipes"].values():
            a, b = St["structures"][p["from"]], St["structures"][p["to"]]
            out.append({"kind": "line", "parts": [[[*a["at"], p["invert_out"]], [*b["at"], p["invert_in"]]]], "props": {"layer": "pipes", "name": p["id"], "diameter": p["diameter"]}})
    if "contours" in what:
        for sid, s in St["surfaces"].items():
            if s.get("hidden"):
                continue
            for lv in T.contours(tin_of(St, sid), float(St.get("contour") or 1000.0), True):
                for c in chain(lv["segments"]):
                    out.append({"kind": "line", "parts": [c.tolist()], "props": {"layer": "contours", "name": s["name"], "level": round(lv["z"] / 1000.0, 3)}})
    return out


def chain(segs: np.ndarray) -> list:
    a = np.round(segs[:, :, :2] * 100).astype(np.int64)
    link, seen, out = {}, np.zeros(len(a), bool), []
    keys = [((int(p[0][0]), int(p[0][1])), (int(p[1][0]), int(p[1][1]))) for p in a]
    for i, k in enumerate(keys):
        for e in (0, 1):
            link.setdefault(k[e], []).append((i, e))

    def follow(i, e):
        path = []
        while True:
            seen[i] = True
            path.append(segs[i][1 - e])
            nx = [(j, f) for j, f in link[keys[i][1 - e]] if not seen[j]]
            if not nx:
                return path
            i, e = nx[0]

    ends = [i for i, k in enumerate(keys) if len(link[k[0]]) == 1 or len(link[k[1]]) == 1]
    for i in ends + list(range(len(keys))):
        if seen[i]:
            continue
        e = 0 if len(link[keys[i][0]]) == 1 else 1 if len(link[keys[i][1]]) == 1 else 0
        start = segs[i][e]
        p = [start] + follow(i, e)
        out.append(np.asarray(p))
    return out


def give_out(St: dict, raw: dict, path: str) -> dict:
    ext = os.path.splitext(path)[1].lower()
    g = St.get("geo")
    if ext in (".tif", ".tiff"):
        return _raster(St, raw, path)
    what = raw.get("what") or ["parcels", "alignments", "points", "drainage"]
    feats = shapes(St, what)
    if not feats:
        raise SiteError("The site holds none of the things picked for the map file.")
    base = g or {"crs": {"method": "local", "name": "Project", "code": "", "unit": 1.0}, "origin": [0.0, 0.0, 0.0], "rotation": 0.0, "scale": 1.0}
    world = ext != ".shp" and g and g["crs"]["method"] != "local"
    w = Z.lookup("4326")
    for f in feats:
        parts = []
        for r in f["parts"]:
            m = Z.to_map(base, np.asarray(r, float))
            if world:
                lon, lat = Z.convert(g["crs"], w, m[:, 0], m[:, 1])
                m = np.c_[np.round(lon, 9), np.round(lat, 9), np.round(m[:, 2], 4)]
            parts.append(np.round(m, 9 if world else 4).tolist())
        f["parts"] = parts
    if ext == ".shp":
        files = gis.write_shp(path, feats, g["crs"] if g else None)
    else:
        code = str((g or {}).get("crs", {}).get("code") or "") if g and not world else ""
        gis.write_geojson(path, feats, code[5:] if code.startswith("EPSG:") else "")
        files = [path]
    return {"files": files, "shapes": len(feats), "crs": "WGS 84 latitude and longitude" if world else base["crs"]["name"], "placed": bool(g)}


def _raster(St: dict, raw: dict, path: str) -> dict:
    from app.site.store import tin_of

    sid = str(raw.get("surface") or next((k for k, s in St["surfaces"].items() if not s.get("hidden")), ""))
    tin = tin_of(St, sid)
    g = St.get("geo") or {"crs": {"method": "local", "name": "Project", "code": "", "unit": 1.0}, "origin": [0.0, 0.0, 0.0], "rotation": 0.0, "scale": 1.0}
    u = g["crs"].get("unit") or 1.0
    m = Z.to_map(g, tin["verts"])
    lo, hi = m.min(axis=0), m.max(axis=0)
    cell = float(raw.get("cell_m") or 0.0) / u or max(float(np.sqrt((hi[0] - lo[0]) * (hi[1] - lo[1]) / 1e6)), 0.1 / u)
    x0, y1 = math.floor(lo[0] / cell) * cell, math.ceil(hi[1] / cell) * cell
    W, H = int(math.ceil((hi[0] - x0) / cell)), int(math.ceil((y1 - lo[1]) / cell))
    if W * H > 25_000_000:
        raise SiteError("That cell size gives more than 25 million cells; use a larger one.")
    X, Y = np.meshgrid(x0 + (np.arange(W) + 0.5) * cell, y1 - (np.arange(H) + 0.5) * cell)
    z = T.sample(tin, Z.from_map(g, np.c_[X.ravel(), Y.ravel()])) / 1000.0 + g["origin"][2]
    gis.write_geotiff(path, z.reshape(H, W), x0, y1, cell, g["crs"])
    return {"files": [path], "width": W, "height": H, "cell_m": round(cell * u, 4), "crs": g["crs"]["name"], "placed": bool(St.get("geo"))}
