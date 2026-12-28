import math
import re

import numpy as np

from app.site import crstable as CT
from app.site import projections as PJ
from app.site.tin import SiteError

FT_US = 1200.0 / 3937.0
ELL = {"WGS 84": (6378137.0, 298.257223563), "GRS 1980": (6378137.0, 298.257222101), "Airy 1830": (6377563.396, 299.3249646), "Airy Modified 1849": (6377340.189, 299.3249646), "Clarke 1866": (6378206.4, 294.978698213898), "International 1924": (6378388.0, 297.0), "Bessel 1841": (6377397.155, 299.1528128), "GRS 1967 Modified": (6378160.0, 298.25)}
METHODS = ("tm", "lcc1", "lcc2", "geographic", "local", *PJ.KINDS)
FIELDS = ("lat0", "lon0", "k0", "fe", "fn", "sp1", "sp2")
DIRECT = {("GDA94", "GDA2020"): [0.06155, -0.01087, -0.04019, 0.0394924, 0.0327221, 0.0328979, -0.009994]}
WORLD = {"code": "EPSG:4326", "name": "WGS 84 latitude and longitude", "method": "geographic", "ellipsoid": "WGS 84", "datum": "WGS 84", "shift": None, "unit": 1.0}


def lookup(code) -> dict:
    c = re.sub(r"^(urn:ogc:def:crs:)?EPSG:+(\d+\.\d+)?:?", "", str(code).strip(), flags=re.I)
    if c.upper().endswith("CRS84") or c == "4326":
        return dict(WORLD)
    hit = CT.entry(c)
    if hit is None:
        raise SiteError("EPSG:%s is not in the table; enter the projection's numbers instead." % c)
    if ELL.get(hit["ellipsoid"]) is None:
        ELL.update({k: v for k, v in CT.ellipsoids().items() if k not in ELL})
    return hit


def define(raw) -> dict:
    if isinstance(raw, (str, int)):
        return lookup(raw)
    if raw.get("code") and not raw.get("method"):
        return lookup(raw["code"])
    m = str(raw.get("method") or "")
    if m not in METHODS:
        raise SiteError("A coordinate system is one of these methods: %s." % ", ".join(METHODS))
    out = {"code": str(raw.get("code") or "")[:40], "name": str(raw.get("name") or "Own coordinate system")[:80], "method": m, "datum": str(raw.get("datum") or "")[:60], "unit": float(raw.get("unit") or 1.0)}
    if m == "local":
        return out
    if raw.get("a"):
        out["ellipsoid"] = [float(raw["a"]), float(raw.get("rf") or 0.0)]
    else:
        out["ellipsoid"] = str(raw.get("ellipsoid") or "GRS 1980")
        if out["ellipsoid"] not in ELL:
            ELL.update({k: v for k, v in CT.ellipsoids().items() if k not in ELL})
        if out["ellipsoid"] not in ELL:
            raise SiteError("The ellipsoid is one of %s, or its axis and flattening." % ", ".join(ELL))
    sh = raw.get("shift")
    out["shift"] = [float(x) for x in sh][:7] + [0.0] * (7 - len(sh)) if sh else None
    if m == "geographic":
        return out
    for k in (*PJ.NEEDS[m], "fe", "fn") if m in PJ.KINDS else FIELDS:
        if k in ("sp1", "sp2") and m in ("tm", "lcc1"):
            continue
        out[k] = float(raw.get(k) if raw.get(k) not in (None, "") else 1.0 if k == "k0" else 0.0)
    if m in PJ.KINDS:
        if abs(out.get("lat0", 0.0)) > 90 or abs(out.get("sp1", 0.0)) > 90 or abs(out["lon0"]) > 360 or out.get("k0", 1.0) <= 0 or out["unit"] <= 0:
            raise SiteError("The latitude, longitude, scale or unit of the projection is out of range.")
        if m == "albers" and abs(out["sp1"] + out["sp2"]) < 1e-9 or m in ("stereo", "hom_a", "hom_b", "krovak") and not 1e-6 < abs(out["lat0"]) < 89.999999:
            raise SiteError("This projection needs an origin or parallels away from the equator and the poles.")
        return out
    if abs(out["lat0"]) > 90 or abs(out["lon0"]) > 360 or out["k0"] <= 0 or out["unit"] <= 0:
        raise SiteError("The latitude, longitude, scale or unit of the projection is out of range.")
    if m == "lcc1" and abs(out["lat0"]) < 1e-6 or m == "lcc2" and abs(out["sp1"] + out["sp2"]) < 1e-9:
        raise SiteError("A Lambert cone needs parallels away from the equator and not opposite each other.")
    return out


def axes(c: dict) -> tuple:
    e = c["ellipsoid"]
    if isinstance(e, str) and e not in ELL:
        ELL.update({k: v for k, v in CT.ellipsoids().items() if k not in ELL})
    a, rf = ELL[e] if isinstance(e, str) else e
    f = 1.0 / rf if rf else 0.0
    return a, f, f * (2.0 - f)


def _kruger(f: float) -> tuple:
    n = f / (2.0 - f)
    A = (1.0 + n ** 2 / 4 + n ** 4 / 64 + n ** 6 / 256) / (1.0 + n)
    al = [n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16 + 41 * n ** 4 / 180 - 127 * n ** 5 / 288 + 7891 * n ** 6 / 37800, 13 * n ** 2 / 48 - 3 * n ** 3 / 5 + 557 * n ** 4 / 1440 + 281 * n ** 5 / 630 - 1983433 * n ** 6 / 1935360,
          61 * n ** 3 / 240 - 103 * n ** 4 / 140 + 15061 * n ** 5 / 26880 + 167603 * n ** 6 / 181440, 49561 * n ** 4 / 161280 - 179 * n ** 5 / 168 + 6601661 * n ** 6 / 7257600, 34729 * n ** 5 / 80640 - 3418889 * n ** 6 / 1995840, 212378941 * n ** 6 / 319334400]
    be = [n / 2 - 2 * n ** 2 / 3 + 37 * n ** 3 / 96 - n ** 4 / 360 - 81 * n ** 5 / 512 + 96199 * n ** 6 / 604800, n ** 2 / 48 + n ** 3 / 15 - 437 * n ** 4 / 1440 + 46 * n ** 5 / 105 - 1118711 * n ** 6 / 3870720,
          17 * n ** 3 / 480 - 37 * n ** 4 / 840 - 209 * n ** 5 / 4480 + 5569 * n ** 6 / 90720, 4397 * n ** 4 / 161280 - 11 * n ** 5 / 504 - 830251 * n ** 6 / 7257600, 4583 * n ** 5 / 161280 - 108847 * n ** 6 / 3991680, 20648693 * n ** 6 / 638668800]
    return A, al, be


def _conf(t, e):
    s = np.sinh(e * np.arctanh(e * t / np.hypot(1.0, t)))
    return t * np.hypot(1.0, s) - s * np.hypot(1.0, t)


def _tm_xi(c: dict, lat, lam) -> tuple:
    a, f, e2 = axes(c)
    e = math.sqrt(e2)
    A, al, _ = _kruger(f)
    t = _conf(np.tan(lat), e)
    xi, eta = np.arctan2(t, np.cos(lam)), np.arcsinh(np.sin(lam) / np.hypot(t, np.cos(lam)))
    x, y = xi.copy(), eta.copy()
    for j, v in enumerate(al, 1):
        x += v * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
        y += v * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
    return a * A * x, a * A * y


def forward(c: dict, lon, lat) -> tuple:
    lon, lat = np.asarray(lon, float), np.asarray(lat, float)
    if c["method"] == "geographic":
        return lon.copy(), lat.copy()
    if c["method"] == "local":
        raise SiteError("A local grid has no latitude and longitude.")
    if np.any(np.abs(lat) > 90.0):
        raise SiteError("A latitude is between -90 and 90 degrees.")
    p = np.radians(np.clip(lat, -89.999999, 89.999999))
    lam = np.radians((lon - c["lon0"] + 180.0) % 360.0 - 180.0)
    u = c.get("unit") or 1.0
    if c["method"] == "tm":
        if np.any(np.abs(lam) > math.radians(80.0)):
            raise SiteError("That place is too far from the central meridian of %s." % c["name"])
        N, E = _tm_xi(c, p, lam)
        N0, _ = _tm_xi(c, np.array(math.radians(c["lat0"])), np.array(0.0))
        return c["fe"] + c["k0"] * E / u, c["fn"] + c["k0"] * (N - N0) / u
    if c["method"] in PJ.KINDS:
        a, _, e2 = axes(c)
        x, y = PJ.KINDS[c["method"]](c, a, e2)[0](lam, p)
        if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))):
            raise SiteError("That place is outside what %s can show." % c["name"])
        return c["fe"] + x / u, c["fn"] + y / u
    n, F, r0, e = _cone(c)
    r = F * _t(p, e) ** n
    w = math.radians((c.get("twist") or 0.0) / 3600.0)
    return c["fe"] + r * np.sin(n * lam - w) / u, c["fn"] + (r0 - r * np.cos(n * lam - w)) / u


def _t(p, e):
    return np.tan(math.pi / 4 - np.asarray(p, float) / 2) / ((1 - e * np.sin(p)) / (1 + e * np.sin(p))) ** (e / 2)


def _cone(c: dict) -> tuple:
    a, _, e2 = axes(c)
    a *= c.get("kf") or 1.0
    e = math.sqrt(e2)
    m = lambda p: math.cos(p) / math.sqrt(1 - e2 * math.sin(p) ** 2)
    if c["method"] == "lcc1":
        p0 = math.radians(c["lat0"])
        n = math.sin(p0)
        F = a * c["k0"] * m(p0) / (n * float(_t(p0, e)) ** n)
        return n, F, F * float(_t(p0, e)) ** n, e
    p1, p2, p0 = (math.radians(c[k]) for k in ("sp1", "sp2", "lat0"))
    n = math.sin(p1) if abs(p1 - p2) < 1e-12 else (math.log(m(p1)) - math.log(m(p2))) / (math.log(float(_t(p1, e))) - math.log(float(_t(p2, e))))
    F = a * m(p1) / (n * float(_t(p1, e)) ** n)
    return n, F, F * float(_t(p0, e)) ** n, e


def inverse(c: dict, E, N) -> tuple:
    E, N = np.asarray(E, float), np.asarray(N, float)
    if c["method"] == "geographic":
        return E.copy(), N.copy()
    if c["method"] == "local":
        raise SiteError("A local grid has no latitude and longitude.")
    a, f, e2 = axes(c)
    e, u = math.sqrt(e2), c.get("unit") or 1.0
    x, y = (E - c["fe"]) * u, (N - c["fn"]) * u
    if c["method"] == "tm":
        A, _, be = _kruger(f)
        N0, _ = _tm_xi(c, np.array(math.radians(c["lat0"])), np.array(0.0))
        xi, eta = (y / c["k0"] + N0) / (a * A), x / c["k0"] / (a * A)
        p, q = xi.copy(), eta.copy()
        for j, v in enumerate(be, 1):
            p = p - v * np.sin(2 * j * xi) * np.cosh(2 * j * eta)
            q = q - v * np.cos(2 * j * xi) * np.sinh(2 * j * eta)
        lam = np.arctan2(np.sinh(q), np.cos(p))
        want = np.sin(p) / np.hypot(np.sinh(q), np.cos(p))
        t = want / (1 - e2)
        for _ in range(12):
            g = _conf(t, e)
            d = (want - g) / np.hypot(1.0, g) * (1 + (1 - e2) * t * t) / ((1 - e2) * np.hypot(1.0, t))
            t = t + d
            if np.all(np.abs(d) < 1e-15 * (1 + np.abs(t))):
                break
        return np.degrees(lam) + c["lon0"], np.degrees(np.arctan(t))
    if c["method"] in PJ.KINDS:
        lam, p = PJ.KINDS[c["method"]](c, a, e2)[1](x, y)
        lon = np.degrees(lam) + c["lon0"]
        return (lon + 180.0) % 360.0 - 180.0, np.degrees(p)
    n, F, r0, e = _cone(c)
    s = math.copysign(1.0, n)
    r = s * np.hypot(x, r0 - y)
    t = (r / F) ** (1.0 / n)
    lam = (np.arctan2(s * x, s * (r0 - y)) + math.radians((c.get("twist") or 0.0) / 3600.0)) / n
    p = math.pi / 2 - 2 * np.arctan(t)
    for _ in range(20):
        q = math.pi / 2 - 2 * np.arctan(t * ((1 - e * np.sin(p)) / (1 + e * np.sin(p))) ** (e / 2))
        if np.all(np.abs(q - p) < 1e-15):
            break
        p = q
    return np.degrees(lam) + c["lon0"], np.degrees(q)


def geocentric(c: dict, lon, lat, h=0.0) -> np.ndarray:
    a, _, e2 = axes(c)
    p, l = np.radians(lat), np.radians(lon)
    v = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
    return np.stack([(v + h) * np.cos(p) * np.cos(l), (v + h) * np.cos(p) * np.sin(l), ((1 - e2) * v + h) * np.sin(p)], axis=-1)


def geodetic(c: dict, X) -> tuple:
    a, _, e2 = axes(c)
    x, y, z = X[..., 0], X[..., 1], X[..., 2]
    r = np.hypot(x, y)
    p = np.arctan2(z, r * (1 - e2))
    for _ in range(12):
        v = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
        p = np.arctan2(z + e2 * v * np.sin(p), r)
    v = a / np.sqrt(1 - e2 * np.sin(p) ** 2)
    h = np.where(np.abs(np.cos(p)) > 1e-6, r / np.maximum(np.cos(p), 1e-12) - v, np.abs(z) - a * math.sqrt(1 - e2))
    return np.degrees(np.arctan2(y, x)), np.degrees(p), h


def helmert(X, s, back: bool = False) -> np.ndarray:
    dx, dy, dz, rx, ry, rz, ds = s
    rx, ry, rz = (math.radians(v / 3600.0) for v in (rx, ry, rz))
    M = (1 + ds * 1e-6) * np.array([[1, -rz, ry], [rz, 1, -rx], [-ry, rx, 1]])
    T = np.array([dx, dy, dz])
    return (np.asarray(X) - T) @ np.linalg.inv(M).T if back else np.asarray(X) @ M.T + T


def convert(a: dict, b: dict, x, y) -> tuple:
    if a.get("code") and a.get("code") == b.get("code"):
        return np.asarray(x, float), np.asarray(y, float)
    lon, lat = inverse(a, x, y)
    pair = (a.get("datum"), b.get("datum"))
    if pair in DIRECT or pair[::-1] in DIRECT:
        lon, lat, _ = geodetic(b, helmert(geocentric(a, lon, lat), DIRECT.get(pair) or DIRECT[pair[::-1]], pair not in DIRECT))
    elif (a.get("shift") or b.get("shift")) and a.get("datum") != b.get("datum"):
        X = geocentric(a, lon, lat)
        if a.get("shift"):
            X = helmert(X, a["shift"])
        if b.get("shift"):
            X = helmert(X, b["shift"], True)
        lon, lat, _ = geodetic(b, X)
    return forward(b, lon, lat)


def set_geo(St: dict, raw: dict) -> dict:
    if raw.get("clear"):
        St["geo"] = None
        return {}
    crs = define(raw.get("crs") if raw.get("crs") is not None else raw)
    if crs["method"] == "geographic":
        raise SiteError("A site needs a map grid in metres or feet, not latitude and longitude.")
    o = raw.get("origin")
    if o is None and raw.get("lat") not in (None, "") and raw.get("lon") not in (None, ""):
        w = lookup("4326")
        e, n = convert(w, crs, float(raw["lon"]), float(raw["lat"]))
        o = [float(e), float(n), float(raw.get("height") or 0.0)]
    if o is None:
        o = (St.get("geo") or {}).get("origin") or [0.0, 0.0, 0.0]
    St["geo"] = {"crs": crs, "origin": [float(c) for c in (list(o) + [0.0, 0.0])[:3]], "rotation": float(raw.get("rotation") or 0.0), "scale": float(raw.get("scale") or 1.0)}
    if St["geo"]["scale"] <= 0:
        raise SiteError("The map scale is above zero.")
    return describe(St)


def describe(St: dict) -> dict:
    g = St.get("geo")
    if not g:
        return {}
    out = dict(g)
    if g["crs"]["method"] != "local":
        try:
            lon, lat = convert(g["crs"], lookup("4326"), np.array(g["origin"][0]), np.array(g["origin"][1]))
            out["lonlat"] = [round(float(lon), 8), round(float(lat), 8)]
        except SiteError:
            pass
        out["notes"] = notes(g["crs"], out.get("lonlat"))
    return out


def notes(c: dict, lonlat=None) -> list:
    """What a surveyor should know before trusting a grid: a place outside its area, a datum without a known move, a grid that was replaced."""
    out = []
    if c.get("box") and (lonlat is None or not CT.inside(c["box"], lonlat[0], lonlat[1], 0.25)):
        out.append("The project zero lies outside the area of %s: %s. Check the grid, its unit and the coordinates." % (c["name"], c["area"]))
    if "accuracy_m" in c:
        if c["accuracy_m"] is None:
            out.append("No move from %s to WGS 84 is held, so latitude and longitude can be off by some hundred metres. Coordinates in the grid itself are exact." % c["datum"])
        elif c["accuracy_m"] > 2.0:
            out.append("Latitude and longitude from %s are good to about %g m; coordinates in the grid itself are exact." % (c["datum"], c["accuracy_m"]))
    if c.get("withdrawn"):
        out.append("This grid was withdrawn from the register; look for its newer entry.")
    if c.get("turned"):
        out.append("This grid counts west and south. FormCAD keeps east and north, so the survey's numbers change their sign.")
    return out


def _unit(g: dict) -> float:
    return (g["crs"].get("unit") or 1.0) * 1000.0


def to_map(g: dict, xy) -> np.ndarray:
    p = np.asarray(xy, float).reshape(-1, np.asarray(xy).shape[-1])
    t = math.radians(g["rotation"])
    k = g["scale"] / _unit(g)
    e = g["origin"][0] + k * (p[:, 0] * math.cos(t) - p[:, 1] * math.sin(t))
    n = g["origin"][1] + k * (p[:, 0] * math.sin(t) + p[:, 1] * math.cos(t))
    return np.c_[e, n] if p.shape[1] < 3 else np.c_[e, n, p[:, 2] / 1000.0 + g["origin"][2]]


def from_map(g: dict, en) -> np.ndarray:
    p = np.asarray(en, float).reshape(-1, np.asarray(en).shape[-1])
    t = math.radians(g["rotation"])
    k = _unit(g) / g["scale"]
    u, v = (p[:, 0] - g["origin"][0]) * k, (p[:, 1] - g["origin"][1]) * k
    x, y = u * math.cos(t) + v * math.sin(t), -u * math.sin(t) + v * math.cos(t)
    return np.c_[x, y] if p.shape[1] < 3 else np.c_[x, y, (p[:, 2] - g["origin"][2]) * 1000.0]


def ifc_params(g: dict) -> dict:
    c = g["crs"]
    t = math.radians(g["rotation"])
    kind = PJ.LABELS.get(c["method"], "")
    return {"crs": {"Name": c.get("code") or c["name"], "Description": c["name"], "GeodeticDatum": c.get("datum") or None, "MapProjection": kind or None}, "unit_m": c.get("unit") or 1.0,
            "map_conversion": {"Eastings": g["origin"][0], "Northings": g["origin"][1], "OrthogonalHeight": g["origin"][2], "XAxisAbscissa": math.cos(t), "XAxisOrdinate": math.sin(t), "Scale": g["scale"] / (c.get("unit") or 1.0)}}
