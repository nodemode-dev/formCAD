import json
import math
import os
import re
import struct
import zlib

import numpy as np

from app.core import reach
from app.site import geodesy as Z
from app.site.tin import SiteError

MAX_FEATURES = 200_000
MAX_CELLS = 60_000_000


def read_geojson(path: str) -> dict:
    if os.path.getsize(path) > 512 * 1024 * 1024:
        raise SiteError("A GeoJSON file is at most 512 MB.")
    try:
        with open(path, encoding="utf-8-sig") as fh:
            d = json.load(fh)
    except (ValueError, UnicodeDecodeError) as err:
        raise SiteError("The GeoJSON file is damaged, or it is not GeoJSON.") from err
    if not isinstance(d, dict) or "type" not in d:
        raise SiteError("That file is not GeoJSON.")
    crs = "4326"
    c = d.get("crs")
    if isinstance(c, dict):
        crs = str((c.get("properties") or {}).get("name") or "4326")
    feats = d.get("features") if d["type"] == "FeatureCollection" else [d] if d["type"] == "Feature" else [{"geometry": d, "properties": {}}]
    out = []
    for f in feats or []:
        _geom((f or {}).get("geometry"), (f or {}).get("properties") or {}, out)
        if len(out) > MAX_FEATURES:
            raise SiteError("A map file holds at most %d shapes." % MAX_FEATURES)
    return {"crs": crs, "features": out}


def _pos(p) -> list:
    if not isinstance(p, list) or len(p) < 2 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in p[:3]):
        raise SiteError("The GeoJSON file holds a place that is not a pair of numbers.")
    return [float(x) for x in p[:3]]


def _geom(g, props, out) -> None:
    if not isinstance(g, dict):
        return
    t, c = g.get("type"), g.get("coordinates")
    if t == "GeometryCollection":
        for q in g.get("geometries") or []:
            _geom(q, props, out)
    elif t == "Point" and c:
        out.append({"kind": "point", "parts": [[_pos(c)]], "props": props})
    elif t == "MultiPoint":
        out += [{"kind": "point", "parts": [[_pos(p)]], "props": props} for p in c]
    elif t == "LineString":
        out.append({"kind": "line", "parts": [[_pos(p) for p in c]], "props": props})
    elif t == "MultiLineString":
        out.append({"kind": "line", "parts": [[_pos(p) for p in l] for l in c], "props": props})
    elif t == "Polygon" and c:
        out.append({"kind": "area", "parts": [[_pos(p) for p in l] for l in c], "props": props})
    elif t == "MultiPolygon":
        out += [{"kind": "area", "parts": [[_pos(p) for p in l] for l in q], "props": props} for q in c]


def write_geojson(path: str, feats: list, code: str = "") -> None:
    rows = []
    for f in feats:
        P = f["parts"]
        g = {"type": "Point", "coordinates": P[0][0]} if f["kind"] == "point" else {"type": "LineString", "coordinates": P[0]} if f["kind"] == "line" else {"type": "Polygon", "coordinates": [_wind(r, i == 0) for i, r in enumerate(P)]}
        rows.append({"type": "Feature", "geometry": g, "properties": f["props"]})
    d = {"type": "FeatureCollection", **({"crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::" + code}}} if code else {}), "features": rows}
    with open(path + ".part", "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".part", path)


def _wind(r, ccw: bool) -> list:
    a = sum((r[i][0] - r[0][0]) * (r[(i + 1) % len(r)][1] - r[0][1]) - (r[(i + 1) % len(r)][0] - r[0][0]) * (r[i][1] - r[0][1]) for i in range(len(r)))
    r = list(r) if (a > 0) == ccw else list(r)[::-1]
    return r if r[0] == r[-1] else r + [r[0]]


def _beside(stem: str, kinds: tuple) -> str | None:
    path = next((stem + e for e in kinds if os.path.isfile(stem + e)), None)
    if path is not None:
        reach.need(path, SiteError)
    return path


def read_shp(path: str) -> dict:
    with open(path, "rb") as fh:
        b = fh.read(600 * 1024 * 1024)
    if len(b) < 100 or struct.unpack(">i", b[:4])[0] != 9994:
        raise SiteError("That file is not a shapefile.")
    props = _dbf(os.path.splitext(path)[0])
    out, at, n = [], 100, 0
    while at + 12 <= len(b):
        size = struct.unpack(">i", b[at + 4:at + 8])[0] * 2
        rec = b[at + 8:at + 8 + size]
        if size < 4 or len(rec) < size:
            raise SiteError("The shapefile is cut short at shape %d." % (n + 1))
        p = props[n] if n < len(props) else {}
        n += 1
        at += 8 + size
        if p is None:
            continue
        try:
            _shape(rec, p, out)
        except (struct.error, ValueError):
            raise SiteError("Shape %d of the shapefile is damaged." % n)
        if len(out) > MAX_FEATURES:
            raise SiteError("A map file holds at most %d shapes." % MAX_FEATURES)
    prj = _beside(os.path.splitext(path)[0], (".prj", ".PRJ"))
    crs = _wkt(open(prj, encoding="utf-8", errors="replace").read()) if prj else None
    return {"crs": crs, "features": out}


def _shape(rec: bytes, p: dict, out: list) -> None:
    t = struct.unpack("<i", rec[:4])[0]
    if t == 0:
        return
    if t in (1, 11, 21):
        out.append({"kind": "point", "parts": [[list(struct.unpack("<%dd" % (3 if t == 11 else 2), rec[4:28 if t == 11 else 20]))]], "props": p})
        return
    if t in (8, 18, 28):
        n = struct.unpack("<i", rec[36:40])[0]
        xy = np.frombuffer(rec, "<f8", 2 * n, 40).reshape(n, 2)
        z = np.frombuffer(rec, "<f8", n, 40 + 16 * n + 16) if t == 18 else None
        out += [{"kind": "point", "parts": [[[*map(float, q)] + ([float(z[i])] if z is not None else [])]], "props": p} for i, q in enumerate(xy)]
        return
    if t not in (3, 5, 13, 15, 23, 25):
        raise ValueError
    k, n = struct.unpack("<2i", rec[36:44])
    if k < 1 or n < 1 or k > n:
        raise ValueError
    s = np.frombuffer(rec, "<i4", k, 44).tolist() + [n]
    xy = np.frombuffer(rec, "<f8", 2 * n, 44 + 4 * k).reshape(n, 2)
    if t in (13, 15):
        xy = np.c_[xy, np.frombuffer(rec, "<f8", n, 44 + 4 * k + 16 * n + 16)]
    parts = [xy[a:c].tolist() for a, c in zip(s, s[1:])]
    if t in (3, 13, 23):
        out.append({"kind": "line", "parts": parts, "props": p})
        return
    outer, holes = [], []
    for r in parts:
        a = sum(u[0] * v[1] - v[0] * u[1] for u, v in zip([[q[0] - r[0][0], q[1] - r[0][1]] for q in r], [[q[0] - r[0][0], q[1] - r[0][1]] for q in r[1:]]))
        (outer if a <= 0 else holes).append(r)
    if not outer:
        outer, holes = holes, []
    from app.site.merge import _even_odd

    groups = [[r] for r in outer]
    for h in holes:
        i = next((i for i, o in enumerate(outer) if _even_odd([[q[:2] for q in o]], np.asarray([h[0][:2]]))[0]), 0)
        groups[i].append(h)
    out += [{"kind": "area", "parts": g, "props": p} for g in groups]


def _dbf(stem: str) -> list:
    path = _beside(stem, (".dbf", ".DBF"))
    if path is None:
        return []
    with open(path, "rb") as fh:
        b = fh.read()
    if len(b) < 33:
        return []
    enc = "utf-8"
    cpg = _beside(stem, (".cpg", ".CPG"))
    if cpg:
        w = open(cpg, encoding="ascii", errors="replace").read().strip().lower()
        enc = "cp" + w if w.isdigit() else w or "utf-8"
        try:
            "".encode(enc)
        except LookupError:
            enc = "utf-8"
    n, head, size = struct.unpack("<IHH", b[4:12])
    cols, at = [], 32
    while at + 32 <= head and b[at] != 0x0D:
        cols.append((b[at:at + 11].split(b"\0")[0].decode("ascii", "replace"), chr(b[at + 11]), b[at + 16]))
        at += 32
    out = []
    for i in range(min(n, 5_000_000)):
        r = b[head + i * size:head + (i + 1) * size]
        if len(r) < size:
            break
        if r[:1] == b"*":
            out.append(None)
            continue
        q, d = 1, {}
        for name, kind, w in cols:
            raw = r[q:q + w]
            q += w
            try:
                s = raw.decode(enc).strip().strip("\0")
            except UnicodeDecodeError:
                s = raw.decode("latin-1").strip().strip("\0")
            if kind in "NF":
                try:
                    v = float(s)
                    d[name] = int(v) if kind == "N" and v.is_integer() and "." not in s else v
                except ValueError:
                    d[name] = None
            elif kind == "L":
                d[name] = s[:1].upper() in ("T", "Y") if s[:1] not in ("", "?") else None
            else:
                d[name] = s
        out.append(d)
    return out


def write_shp(path: str, feats: list, crs: dict | None) -> list:
    stem = os.path.splitext(path)[0]
    made = []
    for kind, code, tail in (("point", 11, "_points"), ("line", 13, "_lines"), ("area", 15, "_areas")):
        rows = [f for f in feats if f["kind"] == kind]
        if not rows:
            continue
        base = stem + tail if len({f["kind"] for f in feats}) > 1 else stem
        recs, boxes = [], []
        for f in rows:
            P = [np.asarray([(list(p) + [0.0])[:3] for p in r], float) for r in f["parts"]]
            if kind == "area":
                P = [np.asarray(_wind(r.tolist(), i != 0)) for i, r in enumerate(P)]
            A = np.vstack(P)
            boxes.append([A[:, 0].min(), A[:, 1].min(), A[:, 0].max(), A[:, 1].max(), A[:, 2].min(), A[:, 2].max()])
            if kind == "point":
                recs.append(struct.pack("<i4d", code, *A[0], 0.0))
                continue
            starts = np.cumsum([0] + [len(r) for r in P[:-1]])
            recs.append(struct.pack("<i4d2i", code, *boxes[-1][:4], len(P), len(A)) + starts.astype("<i4").tobytes() + A[:, :2].astype("<f8").tobytes() + struct.pack("<2d", *boxes[-1][4:]) + A[:, 2].astype("<f8").tobytes())
        B = np.asarray(boxes)
        box = [B[:, 0].min(), B[:, 1].min(), B[:, 2].max(), B[:, 3].max(), B[:, 4].min(), B[:, 5].max(), 0.0, 0.0]
        head = lambda n: struct.pack(">7i", 9994, 0, 0, 0, 0, 0, n // 2) + struct.pack("<2i8d", 1000, code, *box)
        body, idx, at = b"", [], 100
        chunks = []
        for i, r in enumerate(recs, 1):
            idx.append(struct.pack(">2i", at // 2, len(r) // 2))
            chunks.append(struct.pack(">2i", i, len(r) // 2) + r)
            at += 8 + len(r)
        body = b"".join(chunks)
        with open(base + ".shp", "wb") as fh:
            fh.write(head(at) + body)
        with open(base + ".shx", "wb") as fh:
            fh.write(head(100 + 8 * len(idx)) + b"".join(idx))
        _write_dbf(base + ".dbf", [f["props"] for f in rows])
        with open(base + ".cpg", "w", encoding="ascii") as fh:
            fh.write("UTF-8")
        if crs and crs["method"] != "local":
            with open(base + ".prj", "w", encoding="utf-8") as fh:
                fh.write(wkt(crs))
        made.append(base + ".shp")
    return made


def _write_dbf(path: str, rows: list) -> None:
    names, cols = [], []
    for r in rows:
        for k in r:
            if k not in names:
                names.append(k)
    names = names[:120] or ["id"]
    used = set()
    for k in names:
        s = re.sub(r"[^A-Za-z0-9_]", "_", k)[:10] or "F"
        i = 1
        while s.upper() in used:
            s = s[:10 - len(str(i))] + str(i)
            i += 1
        used.add(s.upper())
        v = [r.get(k) for r in rows]
        num = all(x is None or (isinstance(x, (int, float)) and not isinstance(x, bool)) for x in v) and any(x is not None for x in v)
        if num:
            whole = all(x is None or float(x).is_integer() for x in v)
            cells = ["" if x is None else "%d" % x if whole else "%.6f" % x for x in v]
            w = min(max([len(c) for c in cells] + [1]), 31)
            cols.append((s, "N", w, 0 if whole else 6, [c.rjust(w)[:w].encode("ascii") for c in cells]))
        else:
            cells = [("" if x is None else str(x)).encode("utf-8")[:254] for x in v]
            w = max([len(c) for c in cells] + [1])
            cols.append((s, "C", w, 0, [c.decode("utf-8", "ignore").encode("utf-8").ljust(w) for c in cells]))
    size = 1 + sum(c[2] for c in cols)
    head = struct.pack("<4BIHH20x", 3, 126, 1, 1, len(rows), 33 + 32 * len(cols), size)
    head += b"".join(struct.pack("<11sc4xBB14x", c[0].encode("ascii"), c[1].encode("ascii"), c[2], c[3]) for c in cols) + b"\r"
    with open(path, "wb") as fh:
        fh.write(head + b"".join(b" " + b"".join(c[4][i] for c in cols) for i in range(len(rows))) + b"\x1a")


PROJECTIONS = {"tm": "Transverse_Mercator", "lcc1": "Lambert_Conformal_Conic_1SP", "lcc2": "Lambert_Conformal_Conic_2SP", "albers": "Albers_Conic_Equal_Area", "cassini": "Cassini_Soldner", "stereo": "Oblique_Stereographic", "polar": "Polar_Stereographic", "polar_b": "Polar_Stereographic_Variant_B",
               "hom_a": "Hotine_Oblique_Mercator", "hom_b": "Hotine_Oblique_Mercator_Azimuth_Center", "laea": "Lambert_Azimuthal_Equal_Area", "merc": "Mercator_1SP", "merc_b": "Mercator_2SP", "webmerc": "Popular_Visualisation_Pseudo_Mercator", "polyconic": "Polyconic", "krovak": "Krovak", "nzmg": "New_Zealand_Map_Grid", "urban": "Colombia_Urban", "eqc": "Equirectangular"}
PARAMETERS = {"lat0": "Latitude_Of_Origin", "lon0": "Central_Meridian", "az": "Azimuth", "skew": "Rectified_Grid_Angle", "sp1": "Standard_Parallel_1", "sp2": "Standard_Parallel_2", "k0": "Scale_Factor", "h0": "Projection_Plane_Height"}
NAMED = {**{v.lower(): k for k, v in PROJECTIONS.items()}, "double_stereographic": "stereo", "albers": "albers", "cassini": "cassini", "hotine_oblique_mercator_azimuth_natural_origin": "hom_a", "mercator_auxiliary_sphere": "webmerc", "stereographic_north_pole": "polar_b", "stereographic_south_pole": "polar_b"}


def wkt(c: dict) -> str:
    a, f, _ = Z.axes(c)
    e = c["ellipsoid"] if isinstance(c["ellipsoid"], str) else "Own ellipsoid"
    d = c.get("datum") or e
    geo = 'GEOGCS["%s",DATUM["D_%s",SPHEROID["%s",%r,%r]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]' % (d, re.sub(r"\W+", "_", d), e, a, 1.0 / f if f else 0.0)
    if c["method"] == "geographic":
        return geo
    p = PROJECTIONS[c["method"]]
    v = [("False_Easting", c["fe"]), ("False_Northing", c["fn"])]
    if c["method"] in ("tm", "lcc1", "lcc2"):
        v.append(("Central_Meridian", c["lon0"]))
        v += [("Standard_Parallel_1", c["sp1"]), ("Standard_Parallel_2", c["sp2"])] if c["method"] == "lcc2" else [("Scale_Factor", c["k0"])]
        v.append(("Latitude_Of_Origin", c["lat0"]))
        if c.get("kf"):
            v.append(("Scale_Factor", c["kf"]))
    else:
        v += [(PARAMETERS[k], c[k]) for k in PARAMETERS if k in c]
    u = c.get("unit") or 1.0
    return 'PROJCS["%s",%s,PROJECTION["%s"],%s,UNIT["%s",%r]%s]' % (c["name"].replace('"', ""), geo, p, ",".join('PARAMETER["%s",%r]' % (k, float(x)) for k, x in v), "Meter" if u == 1.0 else "Foot_US" if abs(u - Z.FT_US) < 1e-12 else "Unit", u,
                                                                  ',AUTHORITY["EPSG","%s"]' % c["code"][5:] if str(c.get("code", "")).startswith("EPSG:") else "")


def _wkt(s: str):
    m = re.search(r'AUTHORITY\s*\[\s*"EPSG"\s*,\s*"?(\d+)"?\s*\]\s*\]\s*$', s.strip())
    if m:
        try:
            return Z.lookup(m.group(1))
        except SiteError:
            pass
    sp = re.search(r'SPHEROID\s*\[\s*"([^"]*)"\s*,\s*([\d.eE+-]+)\s*,\s*([\d.eE+-]+)', s) or re.search(r'ELLIPSOID\s*\[\s*"([^"]*)"\s*,\s*([\d.eE+-]+)\s*,\s*([\d.eE+-]+)', s)
    if not sp:
        return None
    datum = re.search(r'DATUM\s*\[\s*"([^"]*)"', s)
    base = {"a": float(sp.group(2)), "rf": float(sp.group(3)), "datum": re.sub(r"^D_", "", datum.group(1)).replace("_", " ") if datum else ""}
    if not re.match(r"\s*PROJCS", s):
        return Z.define({"method": "geographic", "name": "Latitude and longitude", **base})
    par = {k.lower(): float(v) for k, v in re.findall(r'PARAMETER\s*\[\s*"([^"]+)"\s*,\s*([\d.eE+-]+)', s)}
    p = re.search(r'PROJECTION\s*\[\s*"([^"]+)"', s)
    kind = p.group(1).lower() if p else ""
    name = re.search(r'PROJCS\s*\[\s*"([^"]*)"', s)
    unit = re.findall(r'UNIT\s*\[\s*"[^"]*"\s*,\s*([\d.eE+-]+)', s)
    get = lambda *ks: next((par[k] for k in ks if k in par), None)
    raw = {"name": name.group(1) if name else "From file", **base, "fe": get("false_easting"), "fn": get("false_northing"), "lon0": get("central_meridian", "longitude_of_origin", "longitude_of_center"), "lat0": get("latitude_of_origin", "latitude_of_center"), "k0": get("scale_factor"), "sp1": get("standard_parallel_1"), "sp2": get("standard_parallel_2"), "unit": float(unit[-1]) if unit else 1.0}
    if "transverse_mercator" in kind or "gauss_kruger" in kind:
        raw["method"] = "tm"
    elif "lambert_conformal_conic" in kind:
        raw["method"] = "lcc2" if raw["sp2"] is not None else "lcc1"
        if raw["method"] == "lcc1" and raw["lat0"] is None:
            raw["lat0"] = raw["sp1"]
    elif kind in NAMED:
        raw["method"] = NAMED[kind]
        raw["az"] = get("azimuth")
        raw["skew"] = get("rectified_grid_angle", "xy_plane_rotation") if raw["method"] != "hom_b" or "rectified_grid_angle" in par else get("azimuth")
        raw["h0"] = get("projection_plane_height")
        if raw["method"] == "krovak":
            raw["az"], raw["sp1"], raw["lat0"] = raw["az"] or 30.2881397527778, get("pseudo_standard_parallel_1", "standard_parallel_1") or 78.5, raw["lat0"] or 49.5
    else:
        return None
    return Z.define(raw)


_TYPE = {1: ("B", 1), 2: ("s", 1), 3: ("H", 2), 4: ("I", 4), 5: ("II", 8), 6: ("b", 1), 8: ("h", 2), 9: ("i", 4), 11: ("f", 4), 12: ("d", 8), 13: ("I", 4), 16: ("Q", 8), 17: ("q", 8), 18: ("Q", 8)}


def read_geotiff(path: str) -> dict:
    with open(path, "rb") as fh:
        b = fh.read(2 * 1024 ** 3)
    if b[:2] not in (b"II", b"MM"):
        raise SiteError("That file is not a TIFF.")
    en = "<" if b[:2] == b"II" else ">"
    big = struct.unpack(en + "H", b[2:4])[0]
    if big not in (42, 43):
        raise SiteError("That file is not a TIFF.")
    try:
        tags = _ifd(b, en, big == 43)
        return _tiff(b, en, tags)
    except (struct.error, IndexError, KeyError, zlib.error, ValueError) as err:
        if isinstance(err, SiteError):
            raise
        raise SiteError("The GeoTIFF is damaged or cut short.")


def _ifd(b: bytes, en: str, big: bool) -> dict:
    at = struct.unpack(en + ("Q" if big else "I"), b[8:16] if big else b[4:8])[0]
    n = struct.unpack(en + ("Q" if big else "H"), b[at:at + (8 if big else 2)])[0]
    if n > 4096:
        raise ValueError
    at += 8 if big else 2
    out = {}
    for i in range(n):
        e = b[at + i * (20 if big else 12):at + (i + 1) * (20 if big else 12)]
        tag, ty = struct.unpack(en + "HH", e[:4])
        cnt = struct.unpack(en + ("Q" if big else "I"), e[4:12] if big else e[4:8])[0]
        if ty not in _TYPE:
            continue
        f, size = _TYPE[ty]
        val = e[12:] if big else e[8:]
        if size * cnt > len(val):
            o = struct.unpack(en + ("Q" if big else "I"), val)[0]
            val = b[o:o + size * cnt]
        if ty == 2:
            out[tag] = val[:cnt].split(b"\0")[0].decode("latin-1")
        else:
            out[tag] = np.frombuffer(val, {"II": en + "u4"}.get(f, en + {"B": "u1", "b": "i1", "H": "u2", "h": "i2", "I": "u4", "i": "i4", "f": "f4", "d": "f8", "Q": "u8", "q": "i8"}.get(f, "u1")), cnt * (2 if f == "II" else 1)).tolist()
    return out


def _lzw(data: bytes) -> bytes:
    out, table = bytearray(), [bytes([i]) for i in range(256)] + [b"", b""]
    bits = val = 0
    width, prev = 9, None
    for c in data:
        val = (val << 8) | c
        bits += 8
        while bits >= width:
            code = (val >> (bits - width)) & ((1 << width) - 1)
            bits -= width
            val &= (1 << bits) - 1
            if code == 256:
                table = table[:258]
                width, prev = 9, None
                continue
            if code == 257:
                return bytes(out)
            if prev is None:
                e = table[code]
            else:
                if code < len(table):
                    e = table[code]
                elif code == len(table):
                    e = prev + prev[:1]
                else:
                    raise ValueError
                table.append(prev + e[:1])
            out += e
            prev = e
            n = len(table) + 1
            width = 9 if n < 512 else 10 if n < 1024 else 11 if n < 2048 else 12
    return bytes(out)


def _packbits(d: bytes) -> bytes:
    out, i = bytearray(), 0
    while i < len(d):
        n = d[i]
        i += 1
        if n < 128:
            out += d[i:i + n + 1]
            i += n + 1
        elif n > 128:
            out += d[i:i + 1] * (257 - n)
            i += 1
    return bytes(out)


def _tiff(b: bytes, en: str, t: dict) -> dict:
    W, H = int(t[256][0]), int(t[257][0])
    if W * H > MAX_CELLS or W < 2 or H < 2:
        raise SiteError("The elevation grid is %d by %d; it holds 2 by 2 up to 60 million cells." % (W, H))
    spp, bits, fmt = int(t.get(277, [1])[0]), int(t.get(258, [1])[0]), int(t.get(339, [1])[0])
    comp, pred, planar = int(t.get(259, [1])[0]), int(t.get(317, [1])[0]), int(t.get(284, [1])[0])
    kind = {(1, 8): "u1", (1, 16): "u2", (1, 32): "u4", (2, 8): "i1", (2, 16): "i2", (2, 32): "i4", (3, 32): "f4", (3, 64): "f8"}.get((fmt, bits))
    if kind is None:
        raise SiteError("The TIFF holds %d-bit cells of a kind that is not an elevation." % bits)
    if comp not in (1, 5, 8, 32773, 32946):
        raise SiteError("The TIFF is packed with method %d; save it without compression, or with LZW or Deflate." % comp)
    size = bits // 8
    tile = 322 in t
    tw, th = (int(t[322][0]), int(t[323][0])) if tile else (W, int(min(t.get(278, [H])[0], H)))
    off, cnt = (t[324], t[325]) if tile else (t[273], t[279])
    if not 0 < tw <= 65536 or not 0 < th <= max(H, 65536):
        raise ValueError
    out = np.zeros((H, W), "f8")
    inner = spp if planar == 1 else 1
    across = -(-W // tw)
    for i in range(across * -(-H // th)):
        y, x = i // across * th, i % across * tw
        raw = b[off[i]:off[i] + cnt[i]]
        rows = th if tile else min(th, H - y)
        need = tw * rows * inner * size
        if need > 1 << 30:
            raise ValueError
        raw = raw if comp == 1 else _lzw(raw) if comp == 5 else _packbits(raw) if comp == 32773 else zlib.decompressobj().decompress(raw, need + 1)
        if len(raw) < need:
            if not cnt[i]:
                raw = b"\0" * need
            else:
                raise ValueError
        if pred == 3:
            a = np.frombuffer(raw[:need], "u1").reshape(rows, tw * inner * size)
            a = np.cumsum(a.reshape(rows, -1, inner), axis=1, dtype="u1").reshape(rows, size, tw * inner) if inner == 1 else np.cumsum(a.reshape(rows, -1, inner), axis=1, dtype="u1").reshape(rows, size, tw * inner)
            a = a.transpose(0, 2, 1).copy().view(">" + kind).reshape(rows, tw, inner)
        else:
            a = np.frombuffer(raw[:need], en + kind).reshape(rows, tw, inner)
            if pred == 2:
                a = np.cumsum(a, axis=1, dtype=kind)
        h, w = min(rows, H - y), min(tw, W - x)
        out[y:y + h, x:x + w] = a[:h, :w, 0]
    nd = t.get(42113)
    try:
        nd = float(str(nd).strip()) if nd not in (None, "") else None
    except ValueError:
        nd = None
    out[~np.isfinite(out) | (np.abs(out) > 1e6) | (np.isclose(out, nd) if nd is not None and math.isfinite(nd) else False)] = np.nan
    keys = _geokeys(t)
    if 33550 in t and 33922 in t:
        sx, sy = t[33550][:2]
        i, j, _, x, y, _ = t[33922][:6]
        m = [sx, 0.0, x - i * sx, 0.0, -sy, y + j * sy]
    elif 34264 in t:
        q = t[34264]
        m = [q[0], q[1], q[3], q[4], q[5], q[7]]
    else:
        raise SiteError("The TIFF has no place on the map (no scale and tie point).")
    if keys.get(1025) != 2:
        m[2] += (m[0] + m[1]) / 2.0
        m[5] += (m[3] + m[4]) / 2.0
    return {"z": out, "affine": m, "crs": _crs_of(keys), "code": keys.get(3072) or keys.get(2048), "unit_z": Z.FT_US if keys.get(4099) == 9003 else 0.3048 if keys.get(4099) == 9002 else 1.0}


def _geokeys(t: dict) -> dict:
    d = t.get(34735) or []
    out = {}
    for i in range(1, (d[3] if len(d) > 3 else 0) + 1):
        k, loc, n, v = d[4 * i:4 * i + 4]
        out[k] = v if loc == 0 else (t.get(34736) or [])[v] if loc == 34736 and n == 1 else (t.get(34737) or "")[v:v + n].rstrip("|") if loc == 34737 else None
    return out


def _crs_of(k: dict):
    code = k.get(3072)
    if code and code != 32767:
        try:
            return Z.lookup(code)
        except SiteError:
            return None
    if k.get(1024) == 2:
        try:
            return Z.lookup(k.get(2048) or "4326")
        except SiteError:
            return Z.lookup("4326")
    ct = k.get(3075)
    ell = {7001: "Airy 1830", 7004: "Bessel 1841", 7008: "Clarke 1866", 7019: "GRS 1980", 7022: "International 1924", 7030: "WGS 84"}.get(k.get(2056)) or {4326: "WGS 84", 4269: "GRS 1980", 4258: "GRS 1980", 4267: "Clarke 1866", 4277: "Airy 1830"}.get(k.get(2048))
    if ct not in (1, 8, 9) or (ell is None and not k.get(2057)):
        return None
    raw = {"method": {1: "tm", 8: "lcc2", 9: "lcc1"}[ct], "name": k.get(3073) or "From file", "lat0": k.get(3081) or k.get(3085), "lon0": k.get(3080) or k.get(3084), "k0": k.get(3092), "fe": k.get(3082) or k.get(3086), "fn": k.get(3083) or k.get(3087), "sp1": k.get(3078), "sp2": k.get(3079), "unit": {9003: Z.FT_US, 9002: 0.3048}.get(k.get(3076), 1.0)}
    raw.update({"ellipsoid": ell} if ell else {"a": k[2057], "rf": k.get(2059)})
    return Z.define(raw)


def write_geotiff(path: str, z: np.ndarray, x0: float, y1: float, cell: float, crs: dict | None) -> None:
    H, W = z.shape
    data = np.where(np.isnan(z), -9999.0, z).astype("<f4")
    rows = 64
    strips = [zlib.compress(data[i:i + rows].tobytes(), 6) for i in range(0, H, rows)]
    code = str((crs or {}).get("code") or "")
    keys, dbl, txt = [(1024, 0, 1, 1), (1025, 0, 1, 1)], [], ""
    if code.startswith("EPSG:") and code[5:].isdigit():
        keys.append((3072, 0, 1, int(code[5:])))
    elif crs and crs["method"] in ("tm", "lcc1", "lcc2"):
        a, f, _ = Z.axes(crs)

        def dk(k, v):
            keys.append((k, 34736, 1, len(dbl)))
            dbl.append(float(v))

        txt = crs["name"].encode("ascii", "replace").decode("ascii") + "|"
        keys += [(2048, 0, 1, 32767)]
        dk(2057, a)
        dk(2059, 1.0 / f if f else 0.0)
        keys += [(3072, 0, 1, 32767), (3073, 34737, len(txt), 0), (3074, 0, 1, 32767), (3075, 0, 1, {"tm": 1, "lcc2": 8, "lcc1": 9}[crs["method"]]), (3076, 0, 1, 9003 if abs((crs.get("unit") or 1.0) - Z.FT_US) < 1e-9 else 9001)]
        if crs["method"] == "lcc2":
            dk(3078, crs["sp1"])
            dk(3079, crs["sp2"])
            for k, n in ((3084, "lon0"), (3085, "lat0"), (3086, "fe"), (3087, "fn")):
                dk(k, crs[n])
        else:
            for k, n in ((3080, "lon0"), (3081, "lat0"), (3082, "fe"), (3083, "fn"), (3092, "k0")):
                dk(k, crs[n])
    keys.sort()
    gk = [1, 1, 0, len(keys)] + [v for k in keys for v in k]
    tags = [(256, 4, [W]), (257, 4, [H]), (258, 3, [32]), (259, 3, [8]), (262, 3, [1]), (273, 4, None), (277, 3, [1]), (278, 4, [rows]), (279, 4, [len(s) for s in strips]), (284, 3, [1]), (339, 3, [3]), (33550, 12, [cell, cell, 0.0]), (33922, 12, [0.0, 0.0, 0.0, x0, y1, 0.0]), (34735, 3, gk)]
    if dbl:
        tags.append((34736, 12, dbl))
    if txt:
        tags.append((34737, 2, txt + "\0"))
    tags.append((42113, 2, "-9999\0"))
    at = 8 + 2 + 12 * len(tags) + 4
    enc = lambda ty, v: v.encode("ascii") if ty == 2 else struct.pack("<%d%s" % (len(v), {3: "H", 4: "I", 12: "d"}[ty]), *v)
    extra, spot = b"", {}
    for tag, ty, v in tags:
        n = 4 * len(strips) if v is None else len(enc(ty, v))
        if n > 4:
            spot[tag] = at + len(extra)
            extra += b"\0" * n if v is None else enc(ty, v)
            extra += b"\0" * (len(extra) % 2)
    first = at + len(extra)
    offs = (first + np.cumsum([0] + [len(s) for s in strips[:-1]])).tolist()
    ifd = struct.pack("<H", len(tags))
    for tag, ty, v in tags:
        v = offs if v is None else v
        d = enc(ty, v)
        if tag == 273 and tag in spot:
            i = spot[tag] - at
            extra = extra[:i] + d + extra[i + len(d):]
        ifd += struct.pack("<HHI", tag, ty, len(v)) + (struct.pack("<I", spot[tag]) if tag in spot else d.ljust(4, b"\0"))
    with open(path + ".part", "wb") as fh:
        fh.write(struct.pack("<2sHI", b"II", 42, 8) + ifd + b"\0\0\0\0" + extra + b"".join(strips))
    os.replace(path + ".part", path)
