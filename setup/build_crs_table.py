"""Writes backend/app/data/map-grids.json, the parameters of the world's map grids.

Reads the proj.db file of a PROJ installation (MIT), which holds the EPSG Geodetic Parameter Dataset of the IOGP.
Usage: python setup/build_crs_table.py /path/to/proj.db backend/app/data/map-grids.json
"""
import json
import re
import sqlite3
import sys

KEEP = {"9807": "tm", "9808": "tm", "9801": "lcc1", "9802": "lcc2", "9803": "lcc2", "1051": "lcc2", "9822": "albers", "9806": "cassini", "9809": "stereo", "9810": "polar", "9829": "polar_b", "9812": "hom_a", "9815": "hom_b",
        "9820": "laea", "9804": "merc", "9805": "merc_b", "9818": "polyconic", "9819": "krovak", "1041": "krovak", "9811": "nzmg", "1024": "webmerc", "1052": "urban", "1028": "eqc"}
NAMES = {"8801": "lat0", "8802": "lon0", "8805": "k0", "8806": "fe", "8807": "fn", "8821": "lat0", "8822": "lon0", "8823": "sp1", "8824": "sp2", "8826": "fe", "8827": "fn", "8811": "lat0", "8812": "lon0", "8813": "az", "8814": "skew", "8815": "k0", "8816": "fe", "8817": "fn",
         "8832": "sp1", "8833": "lon0", "8833b": "lon0", "1036": "az", "8818": "sp1", "8819": "k0", "1038": "kf", "1039": "h0"}
MODERN = ("4326", "4258", "4269", "4283", "7844", "6318", "4617", "4152", "4759", "4674", "4167", "6668", "4612")
ORDER = {"tm": ("lat0", "lon0", "k0"), "lcc1": ("lat0", "lon0", "k0"), "lcc2": ("lat0", "lon0", "sp1", "sp2"), "albers": ("lat0", "lon0", "sp1", "sp2"), "cassini": ("lat0", "lon0"), "stereo": ("lat0", "lon0", "k0"), "polar": ("lat0", "lon0", "k0"), "polar_b": ("sp1", "lon0"),
         "hom_a": ("lat0", "lon0", "az", "skew", "k0"), "hom_b": ("lat0", "lon0", "az", "skew", "k0"), "laea": ("lat0", "lon0"), "merc": ("lat0", "lon0", "k0"), "merc_b": ("sp1", "lon0"), "polyconic": ("lat0", "lon0"), "krovak": ("lat0", "lon0", "az", "sp1", "k0"), "nzmg": ("lat0", "lon0"),
         "webmerc": ("lat0", "lon0"), "urban": ("lat0", "lon0", "h0"), "eqc": ("sp1", "lon0")}


class Db:
    """Codes are numbers in some releases of the file and text in others; they are read as text."""

    def __init__(self, path: str) -> None:
        self.c = sqlite3.connect(path)

    def execute(self, q: str):
        cur = self.c.execute(q)
        text = [d[0].endswith("code") for d in cur.description]
        return [tuple(str(v) if t and v is not None else v for t, v in zip(text, r)) for r in cur]


def main(db: str, out: str) -> None:
    c = Db(db)
    uom = {k: v for k, v in c.execute("select code,conv_factor from unit_of_measure where auth_name='EPSG'")}

    def angle(v, u):
        if u == "9110":
            s, t = (-1.0 if v < 0 else 1.0), "%.10f" % abs(v)
            d, f = t.split(".")
            return s * (int(d) + int(f[:2]) / 60.0 + float(f[2:4] + "." + f[4:]) / 3600.0)
        return v * uom[u] * 57.29577951308232

    ell = {k: (n, a * uom[u], rf if rf else (a / (a - b) if b and a != b else 0.0)) for k, n, a, u, rf, b in c.execute("select code,name,semi_major_axis,uom_code,inv_flattening,semi_minor_axis from ellipsoid where auth_name='EPSG'")}
    pm = {k: angle(v, u) for k, v, u in c.execute("select code,longitude,uom_code from prime_meridian where auth_name='EPSG'")}
    datum = {k: (n, e, p) for k, n, e, p in c.execute("select code,name,ellipsoid_code,prime_meridian_code from geodetic_datum where auth_name='EPSG'")}
    geod = {k: (re.sub(r" \((Paris|Ferro|Oslo|Jakarta|Rome|Madrid|Lisbon|Bern|Athens|Greenwich|Bogota|Stockholm|Brussels)\)$", "", n), d) for k, n, d in c.execute("select code,name,datum_code from geodetic_crs where auth_name='EPSG'")}
    home = {n: k for k, (n, d) in geod.items() if d in datum and datum[d][2] == "8901"}
    extent = {k: (d or n, s, nn, w, e) for k, n, d, s, nn, w, e in c.execute("select code,name,description,south_lat,north_lat,west_lon,east_lon from extent where auth_name='EPSG' and south_lat is not null and west_lon is not null")}
    used = {}
    for t, o, x in c.execute("select object_table_name,object_code,extent_code from usage where object_auth_name='EPSG'"):
        used.setdefault((t, o), x)

    moves = {}
    for r in c.execute("select code,method_code,source_crs_code,target_crs_code,accuracy,tx,ty,tz,translation_uom_code,rx,ry,rz,rotation_uom_code,scale_difference,scale_difference_uom_code,rate_tx,px from helmert_transformation_table where auth_name='EPSG' and deprecated=0 and source_crs_auth_name='EPSG' and target_crs_auth_name='EPSG'"):
        code, m, a, b, acc, tx, ty, tz, tu, rx, ry, rz, ru, ds, du, rate, px = r
        if rate is not None or px is not None or m not in ("9603", "9606", "9607") or b not in MODERN or used.get(("helmert_transformation", code)) not in extent:
            continue
        s = 1.0 if m == "9606" else -1.0
        k = uom[tu]
        p = [tx * k, ty * k, tz * k] + ([0.0] * 4 if m == "9603" else [s * angle(v, ru) * 3600.0 for v in (rx, ry, rz)] + [ds * uom[du] * 1e6])
        moves.setdefault(a, []).append(([round(v, 7) + 0.0 for v in p], float(acc) if acc not in (None, "") else 99.0, extent[used[("helmert_transformation", code)]], b == "4326", int(code)))

    def span(w, e):
        return e - w if e >= w else e - w + 360.0

    def overlap(p, q):
        h = max(0.0, min(p[2], q[2]) - max(p[1], q[1]))
        mid = lambda x: x[3] + span(x[3], x[4]) / 2.0
        d = abs((mid(p) - mid(q) + 180.0) % 360.0 - 180.0)
        w = min(span(p[3], p[4]), span(q[3], q[4]), max(0.0, (span(p[3], p[4]) + span(q[3], q[4])) / 2.0 - d))
        return h * w / max((p[2] - p[1]) * span(p[3], p[4]), 1e-9)

    def shift(g, area):
        got = moves.get(g) or moves.get(home.get(geod[g][0]))
        if g in MODERN:
            return [0.0] * 7, 1.0 if g != "4326" else 0.0
        best = max(got or [], key=lambda m: (round(min(overlap(area, m[2]), 1.0), 1), -m[1], m[3], m[4]), default=None)
        if best is None or overlap(area, best[2]) < 0.3:
            return ([0.0] * 7, 2.0) if ell[datum[geod[g][1]][1]][0] in ("GRS 1980", "WGS 84", "CGCS2000") else None
        return best[0], best[1]

    axes = {}
    for s, n, o, u in c.execute("select coordinate_system_code,name,orientation,uom_code from axis where coordinate_system_auth_name='EPSG' order by coordinate_system_order"):
        axes.setdefault(s, []).append((n, o, u))
    lists = {"units": [], "datums": [], "shifts": [], "areas": []}
    at = {k: {} for k in lists}

    def slot(kind, v):
        key = json.dumps(v)
        if key not in at[kind]:
            at[kind][key] = len(lists[kind])
            lists[kind].append(v)
        return at[kind][key]

    num = lambda v: int(v) if v == int(v) else float("%.13g" % v)
    rows, left = [], {}
    params = ",".join("param%d_code,param%d_value,param%d_uom_code" % (i, i, i) for i in range(1, 8))
    for r in c.execute("select p.code,p.name,p.coordinate_system_code,p.geodetic_crs_code,p.deprecated,v.method_code,%s from projected_crs p join conversion_table v on v.auth_name=p.conversion_auth_name and v.code=p.conversion_code where p.auth_name='EPSG' and p.geodetic_crs_auth_name='EPSG' order by cast(p.code as int)" % params):
        code, name, cs, g, old, m = r[:6]
        ax = axes.get(cs) or []
        ways = {o.lower() for _, o, _ in ax}
        turned = ways == {"west", "south"}
        if m not in KEEP or len(ax) != 2 or not (ways == {"east", "north"} or turned or m in ("9810", "9829", "9820") and all(o.lower().startswith(("north", "south")) for o in ways)) or ax[0][2] != ax[1][2] or geod[g][1] not in datum:
            left[m] = left.get(m, 0) + 1
            continue
        x = extent.get(used.get(("projected_crs", code)))
        if x is None:
            left["area"] = left.get("area", 0) + 1
            continue
        unit = uom[ax[0][2]]
        dn, de, dp = datum[geod[g][1]]
        z = {}
        for i in range(7):
            pc, pv, pu = r[6 + 3 * i:9 + 3 * i]
            if pc is None:
                continue
            k = NAMES[pc]
            z[k] = pv * uom[pu] / unit if k in ("fe", "fn") else pv * uom[pu] if k in ("k0", "kf", "h0") else angle(pv, pu)
        z["lon0"] += pm[dp]
        kind = KEEP[m]
        p = [num(z.get(k, 0.0)) for k in ORDER[kind]] + [num((-1.0 if turned else 1.0) * z.get(k, 0.0)) for k in ("fe", "fn")]
        more = {k: num(z[k]) for k in ("kf",) if k in z}
        if m == "9803":
            more["twist"] = 29.2985
        if turned:
            more["turned"] = 1
        if old:
            more["old"] = 1
        en, ea, erf = ell[de]
        w = shift(g, x)
        rows.append([int(code), name.replace("(ftUS)", "(US survey feet)").replace("(ft)", "(feet)"), kind, p, slot("units", num(unit)), slot("datums", [geod[g][0], en, num(ea), num(erf)]), -1 if w is None else slot("shifts", [[num(v) for v in w[0]], num(w[1])]), slot("areas", [x[0].rstrip("."), *[round(v, 2) for v in x[1:]]]), *([more] if more else [])])
    flat = []
    for g, d, cs in c.execute("select code,datum_code,coordinate_system_code from geodetic_crs where auth_name='EPSG' and type='geographic 2D' and deprecated=0 order by cast(code as int)"):
        x = extent.get(used.get(("geodetic_crs", g)))
        if x is None or d not in datum or datum[d][2] != "8901" or any(u not in ("9122", "9102") for _, _, u in axes.get(cs) or [(0, 0, "")]):
            continue
        en, ea, erf = ell[datum[d][1]]
        w = shift(g, x)
        flat.append([int(g), geod[g][0], slot("datums", [geod[g][0], en, num(ea), num(erf)]), -1 if w is None else slot("shifts", [[num(v) for v in w[0]], num(w[1])]), slot("areas", [x[0].rstrip("."), *[round(v, 2) for v in x[1:]]])])
    dump = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    ver = dict(c.execute("select key,value from metadata"))
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write('{"source":%s,\n"order":%s,\n' % (dump("EPSG Geodetic Parameter Dataset %s, IOGP, read from PROJ" % ver["EPSG.VERSION"]), dump(ORDER)))
        for k, v in lists.items():
            fh.write('"%s":[\n%s],\n' % (k, ",\n".join(dump(q) for q in v)))
        fh.write('"degrees":[\n%s],\n' % ",\n".join(dump(q) for q in flat))
        fh.write('"grids":[\n%s]}\n' % ",\n".join(dump(q) for q in rows))
    print(len(rows), "grids,", sum(1 for q in rows if q[6] < 0), "without a shift; left out by method:", left)


main(*sys.argv[1:3])
