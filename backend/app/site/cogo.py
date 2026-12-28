import math
import re

from app.site import parcels as L
from app.site import plan as P
from app.site.survey import UNITS, _dms
from app.site.tin import SiteError

WORDS = {"m": ("metre", "metres"), "ft": ("foot", "feet"), "us-ft": ("US survey foot", "US survey feet"), "mm": ("millimetre", "millimetres"), "km": ("kilometre", "kilometres")}
SQUARE = {"m": ("square metres", 1.0, "hectares", 1e4), "ft": ("square feet", 0.3048 ** 2, "acres", 43560.0 * 0.3048 ** 2), "us-ft": ("square feet", UNITS["us-ft"] ** 2, "acres", 43560.0 * UNITS["us-ft"] ** 2)}
_NUM = r"\d+(?:[.,]\d+)?"
_BEARING = re.compile(r"\s*([NS])[A-Z]*\.?\s*(%s(?:\s*[°D\s:'\"M-]+\s*%s){0,2})\s*[°'\"\sS]*?([EW])(?:AST|EST)?(?![A-Z])\.?" % (_NUM, _NUM), re.I)


def unit_of(name: str) -> str:
    u = str(name or "m")
    if u not in SQUARE:
        raise SiteError("Lengths are in %s." % ", ".join(SQUARE))
    return u


def _angle(s: str) -> float:
    w = [float(x.replace(",", ".")) for x in re.findall(_NUM, s)]
    if not 1 <= len(w) <= 3 or any(x >= 60.0 for x in w[1:]):
        raise SiteError("%s is not an angle; write 45°30'15\" or 45.5042." % s.strip())
    return w[0] + sum(x / 60.0 ** i for i, x in enumerate(w[1:], 1))


def azimuth(text) -> float:
    """Degrees clockwise from north, from a bearing such as N 45°30'15" E or from a plain azimuth."""
    m = _BEARING.fullmatch(str(text)) if not isinstance(text, (int, float)) else None
    if not m:
        if str(text).strip()[:1].upper() in ("N", "S"):
            raise SiteError("%s is not a bearing; write N 45°30'15\" E." % str(text).strip())
        return _dms(text) % 360.0
    a = _angle(m.group(2))
    if a > 90.0:
        raise SiteError("A bearing is at most 90 degrees from north or south: %s." % str(text).strip())
    n, e = m.group(1).upper() == "N", m.group(3).upper() == "E"
    return (a if n and e else 180.0 - a if e else 180.0 + a if not n else 360.0 - a) % 360.0


def read(text: str) -> list:
    """One course to a line: a bearing and a length, or a curve with its side, radius and arc length."""
    out = []
    for raw in str(text or "").splitlines():
        s = raw.strip().rstrip(";,.")
        if not s:
            continue
        c = re.match(r"(?:curve|arc|c)\s+(left|right|l|r)\b[\s,]*(?:radius|r)?[\s=]*(%s)[\s,]+(?:length|l)?[\s=]*(%s)(.*)$" % (_NUM, _NUM), s, re.I)
        if c:
            tail = re.sub(r"^[\s,]*(?:chord|cb)?[\s=]*", "", c.group(4), flags=re.I)
            r, a = float(c.group(2).replace(",", ".")), float(c.group(3).replace(",", "."))
            if r <= 0 or not 0 < a < 2 * math.pi * r:
                raise SiteError("A curve has a radius above zero and an arc shorter than the full circle: %s." % s)
            out.append({"type": "curve", "turn": "left" if c.group(1)[0].lower() == "l" else "right", "radius": r, "length": a, **({"chord": azimuth(tail)} if tail else {})})
            continue
        m = _BEARING.match(s)
        if m:
            az, rest = azimuth(m.group(0)), s[m.end():]
        else:
            m = re.match(r"(\S+)[\s,]+(?=%s\D*$)" % _NUM, s)
            if not m:
                raise SiteError("This line is not a course: %s. Write N 45°30'15\" E 100.00, or curve right 50 23.56." % s)
            az, rest = azimuth(m.group(1).rstrip(",")), s[m.end():]
        n = re.fullmatch(r"[\s,]*(%s)\s*[a-z.'²]*" % _NUM, rest, re.I)
        if not n or float(n.group(1).replace(",", ".")) <= 0:
            raise SiteError("This course has no length above zero: %s." % s)
        out.append({"type": "line", "azimuth": az, "length": float(n.group(1).replace(",", "."))})
    if len(out) < 2:
        raise SiteError("Type two courses or more, one to a line.")
    return out


def walk(courses: list, start, k: float) -> dict:
    x, y = float(start[0]), float(start[1])
    ring, corners, head, area, run = [(x, y)], [(x, y)], None, 0.0, 0.0
    for c in courses:
        a, n = c["length"] * k, 1
        if c["type"] == "line":
            head = math.radians(90.0 - c["azimuth"])
            q = [(x + a * math.cos(head), y + a * math.sin(head))]
        else:
            r, s = c["radius"] * k, 1.0 if c["turn"] == "left" else -1.0
            d = s * a / r
            if "chord" in c:
                head = math.radians(90.0 - c["chord"]) - d / 2.0
            if head is None:
                raise SiteError("The first course is a curve; give its chord bearing at the end of the line.")
            ox, oy = x - s * r * math.sin(head), y + s * r * math.cos(head)
            n = max(4, int(math.ceil(a / math.sqrt(40.0 * r))), int(math.ceil(abs(d) / math.radians(8.0))))
            q = [(ox + s * r * math.sin(head + d * i / n), oy - s * r * math.cos(head + d * i / n)) for i in range(1, n + 1)]
            head += d
            area += s * r * r * (abs(d) - math.sin(abs(d))) / 2.0
        run += a
        ring += q
        x, y = q[-1]
        corners.append((x, y))
    ex, ey = x - ring[0][0], y - ring[0][1]
    o = corners[0]
    area += 0.5 * sum((a[0] - o[0]) * (b[1] - o[1]) - (b[0] - o[0]) * (a[1] - o[1]) for a, b in zip(corners, corners[1:]))
    return {"ring": ring, "corners": corners, "area": area, "run": run, "ex": ex, "ey": ey}


def closure(raw: dict) -> dict:
    u = unit_of(raw.get("unit"))
    k = UNITS[u] * 1000.0
    cs = raw["courses"] if isinstance(raw.get("courses"), list) else read(raw.get("courses") or "")
    w = walk(cs, raw.get("at") or [0.0, 0.0], k)
    miss = math.hypot(w["ex"], w["ey"])
    return {"courses": len(cs), "unit": u, "length": round(w["run"] / k, 4), "misclosure": round(miss / k, 5), "misclosure_east": round(w["ex"] / k, 5), "misclosure_north": round(w["ey"] / k, 5),
            "misclosure_bearing": P.bearing_text(w["ex"], w["ey"]) if miss > 0.05 else "", "precision": round(w["run"] / miss) if miss > 0.05 else None, "area_m2": round(abs(w["area"]) / 1e6, 3), "area": round(abs(w["area"]) / k / k, 3)}


def live(raw: dict) -> dict:
    """The closure of what is typed so far: lines that cannot be read yet are named, the others are followed."""
    u = unit_of(raw.get("unit"))
    k = UNITS[u] * 1000.0
    good, bad = [], []
    for i, line in enumerate(str(raw.get("courses") or "").splitlines(), 1):
        if not line.strip():
            continue
        try:
            good.append(read(line + "\nN 0 E 1")[0])
        except SiteError as err:
            bad.append({"line": i, "why": str(err)})
    out = {"unit": u, "courses": len(good), "bad": bad, "points": [], "closure": None, "back": ""}
    try:
        w = walk(good, [0.0, 0.0], k)
        out["points"] = [[round(x / k, 4), round(y / k, 4)] for x, y in w["ring"]]
        miss = math.hypot(w["ex"], w["ey"])
        if miss > 0.05:
            out["back"] = "%s %.3f" % (P.bearing_text(-w["ex"], -w["ey"]), miss / k)
        if len(good) > 1:
            out["closure"] = closure({"courses": good, "unit": u})
    except SiteError as err:
        bad.append({"line": 0, "why": str(err)})
    return out


def parcel(St: dict, raw: dict) -> dict:
    """A parcel from the courses of a deed; what the courses miss by is spread over them by their lengths when asked."""
    out = closure(raw)
    k = UNITS[out["unit"]] * 1000.0
    cs = raw["courses"] if isinstance(raw.get("courses"), list) else read(raw["courses"])
    w = walk(cs, raw.get("at") or [0.0, 0.0], k)
    miss = math.hypot(w["ex"], w["ey"])
    if miss > max(0.01 * w["run"], 10.0):
        raise SiteError("These courses do not close: the last one ends %.3f %s from the start. Check the bearings and lengths." % (miss / k, WORDS[out["unit"]][1]))
    ring = w["ring"]
    if raw.get("balance", True) and miss > 0.05:
        run, far = 0.0, [0.0]
        for a, b in zip(ring, ring[1:]):
            run += math.dist(a, b)
            far.append(run)
        ring = [(x - w["ex"] * s / run, y - w["ey"] * s / run) for (x, y), s in zip(ring, far)]
    rec = L.make(St, ring[:-1] if math.dist(ring[0], ring[-1]) < 10.0 else ring, str(raw.get("name") or ""))
    rec["begin"] = [round(c, 3) for c in ring[0]]
    return {**out, **{n: v for n, v in L.describe(rec).items() if n not in ("courses", "area_m2")}, "parcel_area_m2": round(L.true_area(rec), 2)}


def legal(St: dict, raw: dict) -> dict:
    """The words of a deed for one parcel, clockwise, with a closure worked out again from the rounded courses."""
    rec = L._get(St, str(raw.get("id") or ""))
    u = unit_of(raw.get("unit"))
    k = UNITS[u] * 1000.0
    many = WORDS[u][1]
    cs = [dict(c) for c in L.courses(rec)]
    back = [{**c, "from": c["to"], "to": c["from"]} for c in reversed(cs)]
    if rec.get("begin"):
        i = next((i for i, c in enumerate(back) if math.dist(c["from"][:2], rec["begin"]) < 1.0), 0)
        back = back[i:] + back[:i]
    num = lambda v, d=2: format(round(v, d) + 0.0, ",.%df" % d)
    turn = math.radians((St.get("geo") or {}).get("rotation") or 0.0)
    lines, again = [], []
    for c in back:
        a, b = c["from"], c["to"]
        dx, dy = b[0] - a[0], b[1] - a[1]
        text = P.bearing_text(dx * math.cos(turn) - dy * math.sin(turn), dx * math.sin(turn) + dy * math.cos(turn))
        if c["type"] == "line":
            run = round(math.dist(a, b) / k, 2)
            lines.append("%s, a distance of %s %s" % (text, num(run), many))
            again.append({"type": "line", "azimuth": azimuth(text), "length": run})
            continue
        m = c["mid"]
        right = (b[0] - a[0]) * (m[1] - a[1]) - (b[1] - a[1]) * (m[0] - a[0]) > 0
        r, run = round(c["radius_m"] * 1000.0 / k, 2), round(c["length_m"] * 1000.0 / k, 2)
        d = round(c["delta"] * 3600.0)
        lines.append("along a curve to the %s with a radius of %s %s, through a central angle of %d°%02d'%02d\", an arc distance of %s %s, the chord of which bears %s, %s %s"
                     % ("right" if right else "left", num(r), many, d // 3600, d // 60 % 60, d % 60, num(run), many, text, num(math.dist(a, b) / k), many))
        again.append({"type": "curve", "turn": "right" if right else "left", "radius": r, "length": run, "chord": azimuth(text)})
    first = back[0]["from"]
    at, grid = [first[0] / k, first[1] / k], ""
    if St.get("geo"):
        from app.site import geodesy as Z

        g = St["geo"]
        e = Z.to_map(g, [first[:2]])[0]
        at = [float(v) * (g["crs"].get("unit") or 1.0) * 1000.0 / k for v in e]
        grid = " of the %s" % g["crs"]["name"]
    size, one, big, ten = SQUARE[u]
    a_m2 = L.true_area(rec)
    name = str(rec["name"])
    body = "Beginning at the point North %s, East %s%s;\n" % (num(at[1], 3), num(at[0], 3), grid)
    body += "\n".join("thence %s%s" % (s, ";" if i < len(lines) - 1 else " to the point of beginning.") for i, s in enumerate(lines))
    body += "\n\nContaining %s %s (%s %s), more or less." % (num(a_m2 / one, 1), size, num(a_m2 / ten, 4), big)
    check = closure({"courses": again, "unit": u})
    seal = "Closure from the courses as written: %s %s in %s %s%s" % (num(check["misclosure"], 4), many, num(check["length"]), many, ", 1 : %s" % format(check["precision"], ",") if check["precision"] else "")
    return {"id": rec["id"], "name": name, "text": "%s\n\n%s\n" % (name, body), "closure": check, "seal": seal}
