"""Raw measurements of total stations: angles and distances are worked out to points, station after station.

Read are GSI 8 and 16, SDR 20 and 33, RW5, FBK and JobXML files."""
import math
import os
import re

from app.core import textfile
from app.site.tin import SiteError

KINDS = (".gsi", ".sdr", ".rw5", ".fbk", ".jxl", ".jobxml")
FT, FT_US, EARTH = 0.3048, 1200.0 / 3937.0, 6371000.0


def _dms(text) -> float:
    """Degrees from the DDD.MMSSs way of writing an angle."""
    s = str(text).strip()
    neg = s.startswith("-")
    whole, _, part = s.lstrip("+-").partition(".")
    part = part.ljust(4, "0")
    m, sec = int(part[:2]), float(part[2:4] + "." + (part[4:] or "0"))
    if m >= 60 or sec >= 60.0:
        raise SiteError("%s is not an angle of the form DDD.MMSS." % s)
    v = int(whole or 0) + m / 60.0 + sec / 3600.0
    return -v if neg else v


class Book:
    """Everything a field book says, in metres and degrees."""

    def __init__(self, unit: float = 0.0) -> None:
        self.unit, self.known, self.setups, self.codes, self.order = unit, {}, [], {}, []

    def point(self, name: str, n: float, e: float, z: float, code: str = "") -> None:
        if name not in self.known:
            self.order.append(name)
        self.known[name] = (e, n, z)
        if code or name not in self.codes:
            self.codes[name] = code

    def setup(self, name: str, hi: float) -> dict:
        self.setups.append({"at": name, "hi": hi, "back": "", "back_az": None, "circle": 0.0, "shots": []})
        return self.setups[-1]

    def shot(self, name: str, hz: float, zenith, dist, hr: float, code: str = "", flat: bool = False, rise=None) -> None:
        if not self.setups:
            raise SiteError("The field book measures %s before it names a station." % name)
        self.setups[-1]["shots"].append({"to": name, "hz": hz, "zenith": zenith, "dist": dist, "hr": hr, "code": code, "flat": flat, "rise": rise})


def reduce(b: Book, bend: bool = True) -> dict:
    """Points from the measurements. A height is corrected for the curve of the earth and of the light, unless bend is off."""
    known, seen, notes = dict(b.known), {}, []
    todo = list(b.setups)
    shots = 0
    while todo:
        left = []
        for s in todo:
            at = known.get(s["at"])
            if at is None:
                left.append(s)
                continue
            face = lambda q: ((q["hz"] + 180.0) % 360.0, 360.0 - q["zenith"]) if q["zenith"] is not None and q["zenith"] > 180.0 else (q["hz"], q["zenith"])
            turn = 0.0
            if s["back"]:
                bk = known.get(s["back"])
                az = math.degrees(math.atan2(bk[0] - at[0], bk[1] - at[1])) if bk and math.dist(bk[:2], at[:2]) > 1e-6 else s["back_az"]
                if az is None:
                    left.append(s)
                    continue
                turn = az - s["circle"]
            elif s["back_az"] is not None:
                turn = s["back_az"] - s["circle"]
            for q in s["shots"]:
                if q["dist"] is None:
                    continue
                hz, zen = face(q)
                d, z = q["dist"], math.radians(90.0 if zen is None else zen)
                run = d if q["flat"] else d * math.sin(z)
                up = q["rise"] if q["rise"] is not None else (d / math.tan(z) if q["flat"] else d * math.cos(z)) if zen is not None else 0.0
                if bend and q["rise"] is None:
                    up += (1.0 - 0.13) * run * run / 2.0 / EARTH
                a = math.radians(hz + turn)
                p = (at[0] + run * math.sin(a), at[1] + run * math.cos(a), at[2] + s["hi"] + up - q["hr"])
                shots += 1
                if q["to"] in b.known:
                    miss = math.dist(p[:2], b.known[q["to"]][:2])
                    if miss > 0.02:
                        notes.append("%s measured from %s lies %.3f m from its given place." % (q["to"], s["at"], miss))
                    continue
                if q["to"] not in seen:
                    b.order.append(q["to"])
                seen.setdefault(q["to"], []).append(p)
                if q["code"] or q["to"] not in b.codes:
                    b.codes[q["to"]] = q["code"]
                ps = seen[q["to"]]
                known[q["to"]] = tuple(sum(c) / len(ps) for c in zip(*ps))
        if len(left) == len(todo):
            raise SiteError("The field book gives no coordinates or direction for station %s. Give the first station a place, and a backsight or an azimuth." % left[0]["at"])
        todo = left
    for k, ps in seen.items():
        far = max(math.dist(p[:2], known[k][:2]) for p in ps)
        if far > 0.02:
            notes.append("%s was measured %d times and differs by up to %.3f m; the mean is used." % (k, len(ps), far))
    if not known:
        raise SiteError("The field book holds no station with coordinates and no points.")
    pts, done = [], set()
    for k in b.order:
        if k in known and k not in done:
            done.add(k)
            e, n, z = known[k]
            pts.append({"name": k, "code": b.codes.get(k, ""), "x": e * 1000.0, "y": n * 1000.0, "z": z * 1000.0})
    return {"points": pts, "order": "fieldbook", "skipped": 0, "lines": [], "unit": b.unit or 1.0, "book": {"stations": len({s["at"] for s in b.setups}), "shots": shots, "given": len(b.known), "notes": notes[:30]}}


def _num(s: str) -> float:
    return float(s.strip() or 0.0)


def read_gsi(text: str) -> Book:
    b = Book(1.0)
    scale = {"0": 1e-3, "1": FT * 1e-3, "6": 1e-4, "7": FT * 1e-4, "8": 1e-5}
    hr, station, first = 0.0, "", True
    for line in text.splitlines():
        words = {}
        for w in re.findall(r"\*?(\d\d[\d.]{4})([+-])(\S+)", line):
            words[w[0][:2]] = (w[0][5], w[1], w[2])
        if not words:
            continue

        def length(k, words=words):
            if k not in words:
                return None
            u, s, v = words[k]
            if u not in scale:
                raise SiteError("A GSI line gives a length in a unit that is not known: %s." % line.strip()[:60])
            if u in "17":
                b.unit = FT
            return float(v) * scale[u] * (-1.0 if s == "-" else 1.0)

        def angle(k, words=words):
            if k not in words:
                return None
            u, s, v = words[k]
            if u == "4":
                v = v.zfill(8)
                a = int(v[:-5]) + int(v[-5:-3]) / 60.0 + int(v[-3:]) / 36000.0
            else:
                a = float(v) * {"2": 0.9e-5, "3": 1e-5, "5": 360.0 / 6400.0 * 1e-4}.get(u, 0.9e-5)
            return a if s == "+" else -a

        name = words.get("11", ("", "", ""))[2].lstrip("0") or "0"
        code = " ".join(words[k][2].lstrip("0") for k in ("71", "41") if k in words and words[k][2].strip("0"))
        hr = length("87") if "87" in words else hr
        if "84" in words and "85" in words:
            station = name
            b.point(station, length("85"), length("84"), length("86") or 0.0, code)
            b.setup(station, length("88") or 0.0)
        elif "88" in words and b.setups and not b.setups[-1]["shots"]:
            b.setups[-1]["hi"] = length("88")
        if "81" in words and "82" in words:
            b.point(name, length("82"), length("81"), length("83") or 0.0, code)
        elif ("31" in words or "32" in words) and "21" in words:
            flat = "31" not in words
            if first and not b.setups:
                raise SiteError("This GSI file holds angles and distances without the coordinates of a station (words 84 to 86).")
            b.shot(name, angle("21"), angle("22"), length("32") if flat else length("31"), hr, code, flat, length("33") if flat and "22" not in words else None)
            first = False
    return b


def read_sdr(text: str) -> Book:
    rows = [r.rstrip("\r") for r in text.splitlines() if r.strip()]
    head = next((r for r in rows if r.startswith("00")), "")
    wide = "SDR33" in head.upper() or not head
    p, w = (16, 16) if wide else (4, 10)
    flags = re.search(r"(\d{6})\s*$", head)
    f = flags.group(1) if flags else "111111"
    k = {"1": 1.0, "2": FT, "3": FT_US}.get(f[1], 1.0)
    ang = {"1": 1.0, "2": 0.9, "3": 1.0, "4": 360.0 / 6400.0}.get(f[0], 1.0)
    east_first = f[4] == "2"
    b, hr = Book(k), 0.0
    cut = lambda r, n: [r[4:4 + p].strip()] + [r[4 + p + i * w:4 + p + (i + 1) * w].strip() for i in range(n)]
    two = lambda r, n: [r[4:4 + p].strip(), r[4 + p:4 + 2 * p].strip()] + [r[4 + 2 * p + i * w:4 + 2 * p + (i + 1) * w].strip() for i in range(n)]
    for r in rows:
        t = r[:2]
        if t in ("02", "08"):
            c = cut(r, 5)
            n, e = (c[2], c[1]) if east_first else (c[1], c[2])
            if n and e:
                b.point(c[0], _num(n) * k, _num(e) * k, _num(c[3]) * k, c[5] if t == "02" else c[4])
            if t == "02":
                b.setup(c[0], _num(c[4]) * k)
        elif t == "03":
            hr = _num(r[4:4 + w]) * k
        elif t == "07" and b.setups:
            c = two(r, 2)
            s = b.setups[-1]
            s["back"], s["circle"] = c[1], _num(c[3]) * ang
            if c[2]:
                s["back_az"] = _num(c[2]) * ang
        elif t == "09" and r[2:4] in ("F1", "F2"):
            c = two(r, 4)
            if c[2] and _num(c[2]) > 0:
                b.shot(c[1], _num(c[4]) * ang, _num(c[3]) * ang if c[3] else None, _num(c[2]) * k, hr, c[5])
    return b


def read_rw5(text: str) -> Book:
    b, k, dms, hi, hr = Book(FT), FT, True, 0.0, 0.0
    ang = lambda s: _dms(s) if dms else float(s) * 0.9
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("--GS,"):
            line = "SP," + line[5:]
        if not line or line.startswith("--"):
            continue
        body, _, note = line.partition(",--")
        w = [x.strip() for x in body.split(",")]
        t, v = w[0].upper(), {}
        for x in w[1:]:
            m = re.match(r"(EL|OP|BP|FP|PN|BS|BC|HI|HR|AR|AL|DR|DL|AZ|ZE|VA|CE|SD|HD|UN|AU|AD|SF|EC|EO|N|E)\s*(.*)$", x)
            if m:
                v[m.group(1)] = m.group(2).strip()
        if t == "MO":
            k = {"0": FT, "1": 1.0, "2": FT_US}.get(v.get("UN", "0"), FT)
            dms, b.unit = v.get("AU", "0") != "1", k
        elif t in ("OC", "SP"):
            name = v.get("OP") or v.get("PN") or ""
            if v.get("N") and v.get("E"):
                b.point(name, float(v["N"]) * k, float(v["E"]) * k, float(v.get("EL") or 0.0) * k, note.strip())
            if t == "OC":
                b.setup(name, hi)
        elif t == "BK":
            if not b.setups or b.setups[-1]["at"] != v.get("OP") or b.setups[-1]["shots"]:
                b.setup(v.get("OP", ""), hi)
            b.setups[-1].update(back=v.get("BP", ""), circle=ang(v["BC"]) if v.get("BC") else 0.0, back_az=ang(v["BS"]) if v.get("BS") else None)
        elif t == "LS":
            hi, hr = float(v.get("HI") or hi / k) * k, float(v.get("HR") or hr / k) * k
            if b.setups and v.get("HI"):
                if b.setups[-1]["shots"] and abs(b.setups[-1]["hi"] - hi) > 1e-9:
                    b.setups.append({**b.setups[-1], "hi": hi, "shots": []})
                else:
                    b.setups[-1]["hi"] = hi
        elif t in ("TR", "SS", "FD", "FR", "BD", "BR"):
            if v.get("OP") and (not b.setups or b.setups[-1]["at"] != v["OP"]):
                b.setup(v["OP"], hi)
            s = b.setups[-1]
            hz = ang(v["AR"]) if v.get("AR") else -ang(v["AL"]) if v.get("AL") else 180.0 + ang(v["DR"]) if v.get("DR") else 180.0 - ang(v["DL"]) if v.get("DL") else None
            if v.get("AZ"):
                s["shots"] or s.update(back="", back_az=None, circle=0.0)
                hz = ang(v["AZ"])
            dist = v.get("SD") or v.get("HD")
            if hz is None or not dist or not v.get("FP"):
                continue
            zen = ang(v["ZE"]) if v.get("ZE") else 90.0 - ang(v["VA"]) if v.get("VA") else None
            b.shot(v["FP"], hz + (s["circle"] if t in ("TR", "SS") and not v.get("AZ") else 0.0), zen, float(dist) * k, hr, note.strip(), not v.get("SD"), float(v["CE"]) * k if v.get("CE") else None)
    return b


def read_fbk(text: str) -> Book:
    b, k, ang, hr = Book(FT), FT, _dms, 0.0
    fits = {"DMS": _dms, "DEG": float, "DD": float, "GRAD": lambda s: float(s) * 0.9, "GRADS": lambda s: float(s) * 0.9}
    azs = {}
    for raw in text.splitlines():
        line = raw.split("!")[0].strip()
        w = [a or c for a, c in re.findall(r'"([^"]*)"|(\S+)', line)]
        if not w:
            continue
        t = w[0].upper()
        if t == "UNIT":
            u = " ".join(w[1:]).upper()
            k = 1.0 if "MET" in u else FT_US if "US" in u else FT
            b.unit = k
            ang = next((f for n, f in fits.items() if n in u.split()), ang)
        elif t in ("NEZ", "NE") and len(w) >= 4:
            up = t == "NEZ" and len(w) > 4
            b.point(w[1], float(w[2]) * k, float(w[3]) * k, float(w[4]) * k if up else 0.0, " ".join(w[5 if up else 4:]))
        elif t == "STN":
            b.setup(w[1], float(w[2]) * k if len(w) > 2 and re.fullmatch(r"[-+.\d]+", w[2]) else 0.0)
        elif t == "AZ" and len(w) >= 4:
            azs[(w[1], w[2])] = ang(w[3])
        elif t == "BS" and b.setups:
            s = b.setups[-1]
            s.update(back=w[1], circle=ang(w[2]) if len(w) > 2 else 0.0, back_az=azs.get((s["at"], w[1])))
        elif t == "PRISM":
            hr = float(w[1]) * k
        elif t in ("AD", "F1", "F2", "ZD", "AZ"):
            va = len(w) > 1 and w[1].upper() in ("VA", "VD")
            rest = w[2:] if va else w[1:]
            if len(rest) < (4 if va else 3) or t in ("ZD", "AZ"):
                continue
            how = w[1].upper() if va else ""
            hz, dist = ang(rest[1]), float(rest[2]) * k
            b.shot(rest[0], hz, ang(rest[3]) if how == "VA" else None, dist, hr, " ".join(rest[4 if va else 3:]), how != "VA", float(rest[3]) * k if how == "VD" else None)
    return b


def read_jxl(text: str) -> Book:
    from xml.etree import ElementTree as ET

    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text[:4096], re.I):
        raise SiteError("The file declares its own document type, which a field book does not need.")
    root = ET.fromstring(text)
    b = Book(1.0)
    of = lambda e, k: (e.findtext(k) or "").strip()
    for p in root.iter("Point"):
        g = p.find("Grid")
        if g is None or not of(p, "Name") or not of(g, "North"):
            continue
        b.point(of(p, "Name"), float(of(g, "North")), float(of(g, "East")), float(of(g, "Elevation") or 0.0), of(p, "Code"))
    if not b.known:
        for p in root.iter("PointRecord"):
            g = p.find("ComputedGrid") if p.find("ComputedGrid") is not None else p.find("Grid")
            if g is not None and of(g, "North") and of(p, "Deleted").lower() != "true":
                b.point(of(p, "Name"), float(of(g, "North")), float(of(g, "East")), float(of(g, "Elevation") or 0.0), of(p, "Code"))
    if not b.known:
        raise SiteError("The JobXML file holds no points with grid coordinates.")
    return b


def read(path: str, unit: float = 0.0, bend: bool = True) -> dict:
    ext = os.path.splitext(path)[1].lower()
    if os.path.getsize(path) > 256 * 1024 * 1024:
        raise SiteError("A field book is at most 256 MB.")
    with open(path, encoding=textfile.encoding_of(path), errors="replace") as fh:
        text = fh.read()
    b = {".gsi": read_gsi, ".sdr": read_sdr, ".rw5": read_rw5, ".fbk": read_fbk, ".jxl": read_jxl, ".jobxml": read_jxl}[ext](text)
    return reduce(b, bend)
