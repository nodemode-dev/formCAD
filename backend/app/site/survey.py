import fnmatch
import math
import os
import re

import numpy as np

from app.core import textfile
from app.doc import ids
from app.site import fieldbook
from app.site.tin import MAX_TIN, SiteError, decimate, reads_a_file

MARKS = ("cross", "circle", "square", "triangle", "tree", "dot", "none")
ORDERS = ("auto", "pnezd", "penzd", "nezd", "enzd", "xyz")
DEFAULT_STYLES = [
    {"match": "EP*", "mark": "cross", "color": 1, "layer": "SURVEY-ROAD", "breakline": True}, {"match": "TOB*", "mark": "cross", "color": 30, "layer": "SURVEY-BANK", "breakline": True}, {"match": "TOE*", "mark": "cross", "color": 32, "layer": "SURVEY-BANK", "breakline": True},
    {"match": "CL*", "mark": "cross", "color": 2, "layer": "SURVEY-ROAD", "breakline": True}, {"match": "TREE*", "mark": "tree", "color": 3, "layer": "SURVEY-TREE", "breakline": False}, {"match": "BLD*", "mark": "square", "color": 5, "layer": "SURVEY-BLDG", "breakline": False},
    {"match": "FNC*", "mark": "triangle", "color": 6, "layer": "SURVEY-FENCE", "breakline": False}, {"match": "CP*", "mark": "triangle", "color": 1, "layer": "SURVEY-CONTROL", "breakline": False}, {"match": "GS*", "mark": "dot", "color": 8, "layer": "SURVEY-GROUND", "breakline": False}, {"match": "*", "mark": "cross", "color": 7, "layer": "SURVEY", "breakline": False},
]
CODES = {"begin": "B", "end": "E", "curve": "BC", "straight": "EC", "close": "CL"}
UNITS = {"m": 1.0, "ft": 0.3048, "us-ft": 1200.0 / 3937.0, "mm": 0.001, "km": 1000.0}
DXF_UNITS = {1: 0.0254, 2: 0.3048, 3: 1609.344, 4: 0.001, 5: 0.01, 6: 1.0, 7: 1000.0, 10: 0.9144, 14: 0.1, 21: 1200.0 / 3937.0, 22: 100.0 / 3937.0, 23: 3600.0 / 3937.0, 24: 1200.0 * 5280.0 / 3937.0}


def named(styles: list) -> list:
    seen, out = {}, []
    for s in styles:
        n = seen[s["match"]] = seen.get(s["match"], 0) + 1
        out.append({**s, "id": s["match"] if n == 1 else "%s %d" % (s["match"], n)})
    return out


def _state(St: dict) -> dict:
    S = St.setdefault("survey", {})
    S.setdefault("groups", {})
    S.setdefault("styles", named(DEFAULT_STYLES))
    S.setdefault("codes", dict(CODES))
    S.setdefault("traverses", {})
    return S


def _float(s: str):
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) else None


@reads_a_file
def read_file(path: str, order: str = "auto", unit: str = "", else_m: float = 1.0) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if unit and unit not in UNITS:
        raise SiteError("The unit of a survey file is %s." % ", ".join(UNITS))
    if ext in (".dxf", ".dwg"):
        return read_dxf(path, UNITS[unit] if unit else 0.0, else_m)
    if ext in fieldbook.KINDS:
        return fieldbook.read(path)
    size = UNITS[unit] if unit else else_m
    mm = size * 1000.0
    if order not in ORDERS:
        raise SiteError("The order of the columns is %s." % ", ".join(ORDERS))
    rows, skipped = [], 0
    with open(path, encoding=textfile.encoding_of(path), errors="replace", newline="") as fh:
        head = fh.read(8192)
        fh.seek(0)
        sep = "\t" if head.count("\t") > 2 * head.count("\n") else "," if head.count(",") >= head.count(";") and head.count(",") > head.count("\n") else ";" if head.count(";") > head.count("\n") else None
        dec = sep == ";" and head.count(",") > 2 * head.count(".")
        for line in fh:
            line = line.strip()
            if not line or line[0] in "#!*/":
                continue
            w = [c.strip().strip('"') for c in (line.split(sep) if sep else line.split())]
            if dec:
                w = [c.replace(",", ".") for c in w]
            rows.append(w)
            if len(rows) > 2_000_000:
                raise SiteError("A survey file holds at most 2,000,000 points.")
    pick = order if order != "auto" else _guess(rows)
    out = []
    for w in rows:
        n = [_float(c) for c in w]
        k = 1 if pick in ("pnezd", "penzd") else 0
        if len(w) < k + 2 or n[k] is None or n[k + 1] is None:
            skipped += 1
            continue
        a, b = n[k], n[k + 1]
        x, y = (b, a) if pick in ("pnezd", "nezd") else (a, b)
        z = n[k + 2] if len(w) > k + 2 else None
        rest = w[k + 3:] if z is not None else w[k + 2:]
        out.append({"name": w[0] if k else str(len(out) + 1), "code": " ".join(c for c in rest if c), "x": x * mm, "y": y * mm, "z": (z or 0.0) * mm, **({} if z is not None else {"flat": True})})
    if not out:
        raise SiteError("No line of that file holds a survey point; the columns are number, northing, easting, level and code.")
    return {"points": out, "order": pick, "skipped": skipped, "lines": [], "unit": size}


def first_is_north(head: str):
    """Which of the two the title line names first; None when it names neither."""
    head = head.lower()
    n, e = (re.search(r"(?<![a-z])(%s)(?![a-z])" % w, head) for w in (r"n|north\w*|y", r"e|east\w*|x"))
    return None if not n or not e else n.start() < e.start()


def _guess(rows: list) -> str:
    named = plain = 0
    for w in rows[:500]:
        n = [_float(c) for c in w]
        if len(w) >= 4 and all(v is not None for v in n[1:4]) and (n[0] is None or float(n[0]).is_integer()):
            named += 1
        elif len(w) >= 3 and all(v is not None for v in n[:3]):
            plain += 1
    north = first_is_north(" ".join(rows[0])) if rows and not any(_float(c) is not None for c in rows[0]) else None
    if named >= plain:
        return "penzd" if north is False else "pnezd"
    return "nezd" if north else "xyz"


def read_dxf(path: str, unit: float = 0.0, else_m: float = 1.0) -> dict:
    import shutil

    import ezdxf

    from app.interchange import dwg, dxf_read
    from app.interchange.errors import InterchangeError, Report

    work = None
    try:
        if path.lower().endswith(".dwg"):
            path, work = dwg.dwg_to_dxf(path, report=Report())
        d = dxf_read.load_ezdxf(path, False, Report())[0]
    except InterchangeError as err:
        raise SiteError("The drawing cannot be read: %s" % err)
    except (OSError, ezdxf.DXFError) as err:
        raise SiteError("The drawing cannot be read. It is damaged, or it cannot be opened.") from err
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)

    size = unit or DXF_UNITS.get(d.units) or else_m
    k = size * 1000.0
    pts, texts, lines = [], [], []
    for e in d.modelspace():
        t = e.dxftype()
        if t == "POINT":
            p = e.dxf.location
            pts.append({"name": "", "code": e.dxf.layer, "x": p.x * k, "y": p.y * k, "z": p.z * k})
        elif t == "INSERT":
            p = e.dxf.insert
            tags = {a.dxf.tag.upper(): a.dxf.text for a in e.attribs}
            z = next((_float(v) for g, v in tags.items() if g in ("ELEV", "ELEVATION", "Z", "LEVEL", "HEIGHT", "RL") and _float(v) is not None), None)
            if tags or p.z:
                pts.append({"name": next((v for g, v in tags.items() if g in ("NAME", "NO", "NUMBER", "POINT", "PT", "ID")), ""), "code": next((v for g, v in tags.items() if g in ("CODE", "DESC", "DESCRIPTION")), e.dxf.name),
                            "x": p.x * k, "y": p.y * k, "z": z * k if z is not None else p.z * k})
        elif t in ("TEXT", "MTEXT"):
            s = e.dxf.text if t == "TEXT" else e.plain_text()
            v = _float(s.strip().replace(",", ".").lstrip("+"))
            if v is not None:
                p = e.dxf.insert
                texts.append((p.x * k, p.y * k, v * k, p.z * k, e.dxf.layer))
        elif t == "LINE":
            a, b = e.dxf.start, e.dxf.end
            if a.z or b.z:
                lines.append([[a.x * k, a.y * k, a.z * k], [b.x * k, b.y * k, b.z * k]])
        elif t == "POLYLINE" and e.is_3d_polyline:
            lines.append([[v.x * k, v.y * k, v.z * k] for v in e.points()])
        elif t == "LWPOLYLINE" and e.dxf.elevation:
            z = e.dxf.elevation * k
            lines.append([[p[0] * k, p[1] * k, z] for p in e.get_points("xy")])
    if texts:
        from scipy.spatial import cKDTree

        flat = [p for p in pts if not p["z"]]
        used = set()
        if flat:
            q = np.array([[p["x"], p["y"]] for p in flat])
            tr = cKDTree(np.array([[t[0], t[1]] for t in texts]))
            gap = float(np.median(cKDTree(q).query(q, k=2)[0][:, 1])) if len(q) > 1 else 1e4
            dist, i = tr.query(q)
            for p, dd, j in zip(flat, dist, i):
                if dd <= gap / 2.0 and j not in used:
                    p["z"] = texts[j][2]
                    used.add(int(j))
        pts += [{"name": "", "code": t[4], "x": t[0], "y": t[1], "z": t[3] if t[3] else t[2]} for j, t in enumerate(texts) if j not in used and not flat]
    pts = [p for p in pts if p["z"]] or pts
    if not pts and not lines:
        raise SiteError("The DXF holds no points, level texts or 3D lines.")
    for i, p in enumerate(pts, 1):
        p["name"] = p["name"] or str(i)
    return {"points": pts, "order": "dxf", "skipped": 0, "lines": [l for l in lines if len(l) >= 2], "unit": size}


def add(St: dict, pts: list, shift=(0.0, 0.0, 0.0)) -> dict:
    P = St.setdefault("points", {})
    base = ids.base_of(St)
    n = St.get("next_point") or 0
    if not base < n < base + ids.SPAN:
        n = base + 1 if base else len(P) + 1
    n -= base
    stem = "CP" + ids.mark_of(base) + "%d"
    made = []
    for r in pts:
        while stem % n in P:
            n += 1
        pid = stem % n
        n += 1
        P[pid] = {"id": pid, "name": str(r.get("name") or pid)[:40], "code": str(r.get("code") or "")[:60], "x": r["x"] - shift[0], "y": r["y"] - shift[1], "z": r["z"] - shift[2]}
        made.append(pid)
    St["next_point"] = base + n
    return {"made": len(made), "first": made[0] if made else "", "points": len(P)}


def _ranges(text: str) -> list:
    out = []
    for w in re.split(r"[,\s;]+", text.strip()):
        if not w:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", w)
        out.append((int(m.group(1)), int(m.group(2) or m.group(1))) if m else w)
    return out


def _number(name: str):
    m = re.fullmatch(r"\D*(\d+)", name)
    return int(m.group(1)) if m else None


def members(St: dict, g: dict) -> list:
    codes = [c for c in re.split(r"[,\s;]+", (g.get("codes") or "").upper()) if c]
    skip = [c for c in re.split(r"[,\s;]+", (g.get("except") or "").upper()) if c]
    rng = _ranges(g.get("numbers") or "")
    lo, hi = g.get("above_m"), g.get("below_m")
    out = []
    for p in (St.get("points") or {}).values():
        key = p["code"].upper().split(" ")[0] if p["code"] else ""
        if codes and not any(fnmatch.fnmatchcase(key, c) for c in codes):
            continue
        if skip and any(fnmatch.fnmatchcase(key, c) for c in skip):
            continue
        if rng:
            n = _number(p["name"])
            if not any((isinstance(r, tuple) and n is not None and r[0] <= n <= r[1]) or r == p["name"] for r in rng):
                continue
        if lo is not None and p["z"] < lo * 1000.0 or hi is not None and p["z"] > hi * 1000.0:
            continue
        out.append(p["id"])
    return out


def set_group(St: dict, raw: dict) -> dict:
    from app.site.store import new_id

    S = _state(St)
    gid = str(raw.get("id") or "") or new_id(St, "PG")
    num = lambda k: float(raw[k]) if raw.get(k) not in (None, "") else None
    g = {"id": gid, "name": str(raw.get("name") or "Group %s" % gid[2:])[:60], "codes": str(raw.get("codes") or "")[:400], "except": str(raw.get("except") or "")[:400], "numbers": str(raw.get("numbers") or "")[:400], "above_m": num("above_m"), "below_m": num("below_m"), "hidden": bool(raw.get("hidden"))}
    S["groups"][gid] = g
    return {**g, "count": len(members(St, g))}


def set_styles(St: dict, rows: list) -> list:
    out = []
    for r in rows:
        m = str(r.get("match") or "").strip().upper()
        if not m:
            continue
        mk = str(r.get("mark") or "cross")
        if mk not in MARKS:
            raise SiteError("A marker is %s." % ", ".join(MARKS))
        c = int(r.get("color") or 7)
        if not 1 <= c <= 255:
            raise SiteError("A colour number is from 1 to 255.")
        out.append({"match": m[:40], "mark": mk, "color": c, "layer": re.sub(r"[<>/\\\":;?*|=`,]", "-", str(r.get("layer") or "SURVEY"))[:60], "breakline": bool(r.get("breakline"))})
    if not out:
        raise SiteError("Keep one style row or more.")
    _state(St)["styles"] = named(out[:200])
    return _state(St)["styles"]


def style_of(styles: list, code: str) -> dict:
    key = code.upper().split(" ")[0] if code else ""
    return next((s for s in styles if fnmatch.fnmatchcase(key, s["match"])), {"match": "*", "mark": "cross", "color": 7, "layer": "SURVEY", "breakline": False})


def linework(St: dict) -> list:
    S = _state(St)
    C = {k: v.upper() for k, v in S["codes"].items()}
    ops = {v: k for k, v in C.items()}
    live, out = {}, []

    def finish(key, close=False):
        l = live.pop(key, None)
        if l and len(l["pts"]) >= 2:
            if l["bend"] is not None:
                _bend(l)
            st = style_of(S["styles"], key)
            out.append({"code": key, "layer": st["layer"], "color": st["color"], "breakline": st["breakline"], "closed": close and len(l["pts"]) > 2, "points": l["pts"] + ([l["pts"][0]] if close and len(l["pts"]) > 2 else []), "ids": l["ids"]})

    for p in (St.get("points") or {}).values():
        w = p["code"].upper().split()
        if not w:
            continue
        i = 0
        while i < len(w):
            key = w[i]
            i += 1
            acts = []
            while i < len(w) and w[i] in ops:
                acts.append(ops[w[i]])
                i += 1
            if key in ops or not (acts or key in live or re.search(r"\d$", key)):
                continue
            if "begin" in acts:
                finish(key)
            l = live.setdefault(key, {"pts": [], "ids": [], "bend": None})
            l["pts"].append([p["x"], p["y"], p["z"]])
            l["ids"].append(p["id"])
            if "straight" in acts and l["bend"] is not None:
                _bend(l)
            if "curve" in acts:
                l["bend"] = len(l["pts"]) - 1
            if "end" in acts or "close" in acts:
                finish(key, "close" in acts)
    for key in list(live):
        finish(key)
    return out


def _bend(l: dict) -> None:
    from app.site.parcels import _circle

    i = l["bend"]
    l["bend"] = None
    q = l["pts"][i:]
    if len(q) < 3:
        return
    new = [q[0]]
    if len(q) == 3:
        c = _circle(*[p[:2] for p in q])
        if c is None:
            return
        a = [math.atan2(p[1] - c[1], p[0] - c[0]) for p in q]
        d1, d2 = math.remainder(a[1] - a[0], 2 * math.pi), math.remainder(a[2] - a[1], 2 * math.pi)
        if d1 * d2 < 0:
            d1, d2 = (d1 % (2 * math.pi), d2 % (2 * math.pi)) if abs(d1) < abs(d2) and d1 > 0 or abs(d1) >= abs(d2) and d2 > 0 else (-(-d1 % (2 * math.pi)), -(-d2 % (2 * math.pi)))
        for s, d, u, v in ((a[0], d1, q[0], q[1]), (a[1], d2, q[1], q[2])):
            n = max(1, int(math.ceil(abs(d) / math.radians(5.0))))
            new += [[c[0] + c[2] * math.cos(s + d * k / n), c[1] + c[2] * math.sin(s + d * k / n), u[2] + (v[2] - u[2]) * k / n] for k in range(1, n + 1)]
    else:
        from scipy.interpolate import CubicSpline

        a = np.asarray(q)
        t = np.r_[0.0, np.cumsum(np.sqrt(np.hypot(*np.diff(a[:, :2], axis=0).T)))]
        if (np.diff(t) <= 0).any():
            return
        cs = CubicSpline(t, a, bc_type="natural")
        for u, v in zip(t, t[1:]):
            new += cs(np.linspace(u, v, 9)[1:]).tolist()
    l["pts"] = l["pts"][:i] + new


def overview(St: dict) -> dict:
    S = _state(St)
    counts = {}
    for p in (St.get("points") or {}).values():
        k = p["code"].upper().split(" ")[0] if p["code"] else ""
        counts[k] = counts.get(k, 0) + 1
    return {"groups": [{**g, "count": len(members(St, g))} for g in S["groups"].values()], "styles": S["styles"], "codes": S["codes"], "traverses": list(S["traverses"].values()), "count": len(St.get("points") or {}), "by_code": sorted(counts.items(), key=lambda c: -c[1])[:200], "lines": len(linework(St))}


def surface(St: dict, doc_id: str, raw: dict) -> dict:
    from app.site.store import add_surface

    gid = str(raw.get("group") or "")
    P = St.get("points") or {}
    if gid:
        g = _state(St)["groups"].get(gid)
        if g is None:
            raise KeyError("No point group %s." % gid)
        ids = members(St, g)
    else:
        out = set(raw.get("leave_out") or [])
        ids = [i for i in P if i not in out]
    pts = [[P[i]["x"], P[i]["y"], P[i]["z"]] for i in ids]
    if len(pts) < 3:
        pts += [[float(c) for c in p[:3]] for l in raw.get("breaklines") or [] for p in l]
    if len(pts) < 3:
        raise SiteError("That group holds fewer than three points.")
    keep = set(ids)
    brk = [l["points"] for l in linework(St) if l["breakline"] and any(i in keep for i in l["ids"])] if raw.get("lines", True) else []
    out = add_surface(St, doc_id, {"points": decimate(np.asarray(pts, float), MAX_TIN // 2), "given": len(pts), "breaklines": brk + (raw.get("breaklines") or []), "max_edge": raw.get("max_edge") or 0, "name": raw.get("name") or "Survey ground"})
    return {**out, "breaklines": len(brk) + len(raw.get("breaklines") or [])}


def odd(St: dict, ids: list) -> list:
    z = np.array([St["points"][i]["z"] for i in ids], float)
    if len(z) < 8:
        return []
    a, b, c = np.percentile(z, [25, 50, 75])
    return [ids[k] for k in np.nonzero(np.abs(z - b) > 10.0 * max(c - a, 1000.0))[0]]


def stray(St: dict) -> set:
    ids = list(St.get("points") or {})
    out = set(odd(St, ids))
    if len(ids) < 8:
        return out
    xy = np.array([[St["points"][i]["x"], St["points"][i]["y"]] for i in ids], float)
    a, b, c = np.percentile(xy, [25, 50, 75], axis=0)
    far = np.abs(xy - b).max(axis=1) > 10.0 * max(float((c - a).max()), 1000.0)
    return out | {ids[k] for k in np.nonzero(far)[0]}


def _dms(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if s[:1].upper() in ("N", "S"):
        from app.site.cogo import azimuth

        return azimuth(s)
    m = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)(?:[°d\s:-]+(\d+(?:\.\d+)?))?(?:['m\s:-]+(\d+(?:\.\d+)?))?[\"s'\s]*", s)
    if not m:
        raise SiteError("%s is not an angle; write 126°55'17\" or 126.92139." % s)
    d = float(m.group(2)) + float(m.group(3) or 0) / 60.0 + float(m.group(4) or 0) / 3600.0
    return -d if m.group(1) == "-" else d


def dms(a: float) -> str:
    s = round(abs(a) * 36000.0) % 12960000 / 10.0
    return "%s%d°%02d'%04.1f\"" % ("-" if a < 0 else "", int(s // 3600), int(s // 60) % 60, s % 60)


def traverse(raw: dict) -> dict:
    legs = raw.get("legs") or []
    if len(legs) < 2:
        raise SiteError("A traverse has two legs or more.")
    start = [float(c) for c in (raw.get("start") or [0.0, 0.0])[:2]]
    loop = raw.get("end") in (None, "", [])
    end = start if loop else [float(c) for c in raw["end"][:2]]
    dist = [float(l["distance"]) for l in legs]
    if min(dist) <= 0:
        raise SiteError("Every leg has a distance above zero, in metres.")
    n = len(legs)
    names = [str(raw.get("from") or "1")] + [str(l.get("to") or k + 2) for k, l in enumerate(legs)]
    if loop:
        names[-1] = names[0]
    by_angle = all(l.get("angle") not in (None, "") for l in legs[1:]) and legs[0].get("azimuth") in (None, "")
    mis_a, count, last = None, 0, None
    if by_angle:
        if raw.get("azimuth") in (None, ""):
            raise SiteError("Give the azimuth of the first leg, or of the backsight.")
        az0 = _dms(raw["azimuth"])
        back = legs[0].get("angle") not in (None, "")
        ang = [_dms(l["angle"]) if l.get("angle") not in (None, "") else None for l in legs]
        close = raw.get("close_angle")
        az = [(az0 + ang[0]) % 360.0 if back else az0 % 360.0]
        for a in ang[1:]:
            az.append((az[-1] + 180.0 + a) % 360.0)
        read = list(az)
        if close not in (None, "") and (loop or raw.get("end_azimuth") not in (None, "")):
            want = _dms(raw["end_azimuth"]) if raw.get("end_azimuth") not in (None, "") else (az0 if back else az[0])
            last = (want - 180.0 - _dms(close)) % 360.0
            mis_a = math.remainder(az[-1] - last, 360.0)
            count = n + (1 if back else 0)
            az = [(a - mis_a / count * (k + (1 if back else 0))) % 360.0 for k, a in enumerate(az)]
    else:
        if any(l.get("azimuth") in (None, "") for l in legs):
            raise SiteError("Give every leg an azimuth, or every leg an angle to the right.")
        az = [_dms(l["azimuth"]) % 360.0 for l in legs]
        read = az
    dep = [d * math.sin(math.radians(a)) for d, a in zip(dist, az)]
    lat = [d * math.cos(math.radians(a)) for d, a in zip(dist, az)]
    ex, ey = sum(dep) - (end[0] - start[0]), sum(lat) - (end[1] - start[1])
    per = sum(dist)
    lin = math.hypot(ex, ey)
    method = str(raw.get("method") or "compass")
    out = {"method": method, "loop": loop, "perimeter_m": per, "misclosure_e": ex, "misclosure_n": ey, "misclosure_m": lin, "precision": per / lin if lin > 1e-12 else None, "angular_s": None if mis_a is None else mis_a * 3600.0, "angles": count}
    if method == "compass":
        d2 = [a - ex * d / per for a, d in zip(dep, dist)]
        l2 = [a - ey * d / per for a, d in zip(lat, dist)]
        x, y, pts = start[0], start[1], [start]
        for a, b in zip(d2, l2):
            x, y = x + a, y + b
            pts.append([x, y])
        extra = {}
    elif method == "least":
        pts, extra = _least(start, end, read, last, dist, dep, lat, raw, by_angle)
        d2 = [b[0] - a[0] for a, b in zip(pts, pts[1:])]
        l2 = [b[1] - a[1] for a, b in zip(pts, pts[1:])]
    else:
        raise SiteError("Adjust by the compass rule or by least squares.")
    rows = []
    for k in range(n):
        rows.append({"from": names[k], "to": names[k + 1], "distance": dist[k], "azimuth": az[k], "azimuth_text": dms(az[k]), "departure": dep[k], "latitude": lat[k], "adj_departure": d2[k], "adj_latitude": l2[k],
                     "adj_distance": math.hypot(d2[k], l2[k]), "adj_azimuth_text": dms(math.degrees(math.atan2(d2[k], l2[k])) % 360.0)})
    out.update(legs=rows, points=[{"name": m, "e": p[0], "n": p[1]} for m, p in zip(names, pts)][:n if loop else n + 1], **extra)
    if loop:
        out["area_m2"] = abs(0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip([[p[0] - start[0], p[1] - start[1]] for p in pts], [[p[0] - start[0], p[1] - start[1]] for p in pts[1:]])))
    return out


def _least(start, end, az, last, dist, dep, lat, raw, by_angle) -> tuple:
    n = len(dist)
    sd0, ppm = float(raw.get("sd_distance_mm") or 5.0) / 1000.0, float(raw.get("sd_ppm") or 5.0) * 1e-6
    sa = math.radians(float(raw.get("sd_angle_s") or 5.0) / 3600.0)
    X = [list(start)]
    for a, b in zip(dep, lat):
        X.append([X[-1][0] + a, X[-1][1] + b])
    X = np.array(X[1:n])
    m = n - 1
    if m < 1:
        raise SiteError("Least squares needs a point between the fixed ones.")
    azr = np.radians(az)
    obs_d = np.asarray(dist)
    turn = [math.remainder(azr[k + 1] - azr[k], 2 * math.pi) for k in range(n - 1)]

    def full(X):
        return np.vstack([start, X, end])

    def rows_(X):
        P = full(X)
        D = np.diff(P, axis=0)
        L = np.hypot(D[:, 0], D[:, 1])
        A, w, W = [], [], []

        def col(k):
            return None if k == 0 or k == n else 2 * (k - 1)

        def daz(k, s, row):
            for q, g in ((k, -1.0), (k + 1, 1.0)):
                c = col(q)
                if c is not None:
                    row[c] += s * g * D[k, 1] / L[k] ** 2
                    row[c + 1] -= s * g * D[k, 0] / L[k] ** 2

        th = np.arctan2(D[:, 0], D[:, 1])
        for k in range(n):
            row = np.zeros(2 * m)
            for q, g in ((k, -1.0), (k + 1, 1.0)):
                c = col(q)
                if c is not None:
                    row[c] += g * D[k, 0] / L[k]
                    row[c + 1] += g * D[k, 1] / L[k]
            A.append(row)
            w.append(obs_d[k] - L[k])
            W.append(1.0 / math.hypot(sd0, ppm * obs_d[k]))
        if by_angle:
            row = np.zeros(2 * m)
            daz(0, 1.0, row)
            A.append(row)
            w.append(math.remainder(azr[0] - th[0], 2 * math.pi))
            W.append(1.0 / (sa * 1e-3))
            for k in range(n - 1):
                row = np.zeros(2 * m)
                daz(k + 1, 1.0, row)
                daz(k, -1.0, row)
                A.append(row)
                w.append(math.remainder(turn[k] - (th[k + 1] - th[k]), 2 * math.pi))
                W.append(1.0 / sa)
            if last is not None:
                row = np.zeros(2 * m)
                daz(n - 1, 1.0, row)
                A.append(row)
                w.append(math.remainder(math.radians(last) - th[-1], 2 * math.pi))
                W.append(1.0 / sa)
        else:
            for k in range(n):
                row = np.zeros(2 * m)
                daz(k, 1.0, row)
                A.append(row)
                w.append(math.remainder(azr[k] - th[k], 2 * math.pi))
                W.append(1.0 / sa)
        return np.array(A), np.array(w), np.array(W)

    for it in range(50):
        A, w, W = rows_(X)
        dx, *_ = np.linalg.lstsq(A * W[:, None], w * W, rcond=None)
        X = X + dx.reshape(-1, 2)
        if float(np.abs(dx).max()) < 1e-9:
            break
    A, w, W = rows_(X)
    dof = len(w) - 2 * m
    s0 = math.sqrt(float(((w * W) ** 2).sum()) / dof) if dof > 0 else None
    Qx = np.linalg.inv((A * W[:, None]).T @ (A * W[:, None]))
    ell = []
    for k in range(m):
        q = Qx[2 * k:2 * k + 2, 2 * k:2 * k + 2]
        v, e = np.linalg.eigh(q)
        ell.append({"major_mm": round(math.sqrt(max(v[1], 0)) * 1000.0, 2), "minor_mm": round(math.sqrt(max(v[0], 0)) * 1000.0, 2), "azimuth": round(math.degrees(math.atan2(e[0, 1], e[1, 1])) % 180.0, 2)})
    return full(X).tolist(), {"sigma0": s0, "freedom": dof, "ellipses": ell, "iterations": it + 1, "distance_residuals_mm": [round(-float(x) * 1000.0, 3) for x in w[:n]], "angle_residuals_s": [round(-math.degrees(float(x)) * 3600.0, 3) for x in w[n + (1 if by_angle else 0):]]}


def save_traverse(St: dict, raw: dict) -> dict:
    from app.site.store import new_id

    S = _state(St)
    r = traverse(raw)
    tid = str(raw.get("id") or "") or new_id(St, "TV")
    ids = []
    if raw.get("points", True):
        old = S["traverses"].get(tid, {}).get("made") or []
        for i in old:
            (St.get("points") or {}).pop(i, None)
        before = set(St.get("points") or {})
        z = float(raw.get("level_m") or 0.0) * 1000.0
        add(St, [{"name": p["name"], "code": "CP", "x": p["e"] * 1000.0, "y": p["n"] * 1000.0, "z": z} for p in r["points"]])
        ids = [i for i in St["points"] if i not in before]
    S["traverses"][tid] = {"id": tid, "name": str(raw.get("name") or "Traverse %s" % tid[2:])[:60], "made": ids, "input": {k: v for k, v in raw.items() if k != "id"}, "summary": {k: r[k] for k in ("method", "perimeter_m", "misclosure_m", "precision", "angular_s")}}
    return {"id": tid, **r}


def report_text(r: dict, name: str = "Traverse") -> str:
    out = [name, "", "Adjusted by %s" % ("the compass rule" if r["method"] == "compass" else "least squares"), "Perimeter            %.3f m" % r["perimeter_m"]]
    if r["angular_s"] is not None:
        out.append("Angular misclosure   %.1f\" over %d angles" % (r["angular_s"], r["angles"]))
    out += ["Misclosure east      %+.4f m" % r["misclosure_e"], "Misclosure north     %+.4f m" % r["misclosure_n"], "Linear misclosure    %.4f m" % r["misclosure_m"], "Precision            %s" % ("1 : %s" % format(int(r["precision"]), ",") if r["precision"] else "exact")]
    if r.get("sigma0") is not None:
        out.append("Reference deviation  %.3f with %d degrees of freedom" % (r["sigma0"], r["freedom"]))
    out += ["", "%-8s %-8s %-14s %12s %12s %12s %12s %12s" % ("From", "To", "Azimuth", "Distance", "Departure", "Latitude", "Adj. dep.", "Adj. lat.")]
    out += ["%-8s %-8s %-14s %12.3f %12.4f %12.4f %12.4f %12.4f" % (l["from"], l["to"], l["azimuth_text"], l["distance"], l["departure"], l["latitude"], l["adj_departure"], l["adj_latitude"]) for l in r["legs"]]
    out += ["", "%-8s %14s %14s" % ("Point", "East", "North")] + ["%-8s %14.4f %14.4f" % (p["name"], p["e"], p["n"]) for p in r["points"]]
    if r.get("area_m2") is not None:
        out += ["", "Area                 %.2f m²" % r["area_m2"]]
    return "\n".join(out) + "\n"
