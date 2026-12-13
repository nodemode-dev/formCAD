import math
from datetime import datetime, timedelta, timezone

import pyclipper

Q = 10.0


def position(lat: float, lon: float, when: datetime) -> dict:
    if when.tzinfo is None:
        raise ValueError("Give the time with its UTC offset.")
    u = when.astimezone(timezone.utc)
    jd = (u - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400.0 + 2451545.0
    T = (jd - 2451545.0) / 36525.0
    L0 = (280.46646 + T * (36000.76983 + T * 0.0003032)) % 360.0
    Mo = 357.52911 + T * (35999.05029 - 0.0001537 * T)
    e = 0.016708634 - T * (0.000042037 + 0.0000001267 * T)
    Mr = math.radians(Mo)
    C = math.sin(Mr) * (1.914602 - T * (0.004817 + 0.000014 * T)) + math.sin(2 * Mr) * (0.019993 - 0.000101 * T) + math.sin(3 * Mr) * 0.000289
    true_long = L0 + C
    omega = 125.04 - 1934.136 * T
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    eps0 = 23.0 + (26.0 + (21.448 - T * (46.815 + T * (0.00059 - T * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    decl = math.degrees(math.asin(math.sin(math.radians(eps)) * math.sin(math.radians(app_long))))
    y = math.tan(math.radians(eps / 2.0)) ** 2
    L0r = math.radians(L0)
    eot = 4.0 * math.degrees(y * math.sin(2 * L0r) - 2 * e * math.sin(Mr) + 4 * e * y * math.sin(Mr) * math.cos(2 * L0r) - 0.5 * y * y * math.sin(4 * L0r) - 1.25 * e * e * math.sin(2 * Mr))
    minutes = u.hour * 60 + u.minute + u.second / 60.0
    tst = (minutes + eot + 4.0 * lon) % 1440.0
    ha = tst / 4.0 - 180.0
    latr, dr, har = math.radians(lat), math.radians(decl), math.radians(ha)
    cz = math.sin(latr) * math.sin(dr) + math.cos(latr) * math.cos(dr) * math.cos(har)
    zen = math.degrees(math.acos(max(-1.0, min(1.0, cz))))
    alt = 90.0 - zen
    if alt > -0.575:
        te = math.tan(math.radians(alt))
        if alt > 85:
            r = 0.0
        elif alt > 5:
            r = 58.1 / te - 0.07 / te ** 3 + 0.000086 / te ** 5
        else:
            r = 1735 + alt * (-518.2 + alt * (103.4 + alt * (-12.79 + alt * 0.711)))
        alt += r / 3600.0
    az = math.degrees(math.atan2(math.sin(har), math.cos(har) * math.sin(latr) - math.tan(dr) * math.cos(latr))) + 180.0
    return {"altitude": round(alt, 4), "azimuth": round(az % 360.0, 4), "declination": round(decl, 4), "equation_of_time_min": round(eot, 3)}


def direction(alt: float, az: float, north: float = 0.0) -> list:
    a, z = math.radians(alt), math.radians(az - north)
    return [math.cos(a) * math.sin(z), math.cos(a) * math.cos(z), math.sin(a)]


def shadows(prisms: list, alt: float, az: float, ground: float = 0.0, north: float = 0.0) -> list:
    if alt <= 0.5:
        return []
    s = direction(alt, az, north)
    k = 1.0 / math.tan(math.radians(alt))
    flat = math.hypot(s[0], s[1])
    dx, dy = (-s[0] / flat * k, -s[1] / flat * k) if flat > 1e-9 else (0.0, 0.0)
    out = []
    for pr in prisms:
        ring, z0, z1 = pr["outline"], float(pr["z0"]), float(pr["z1"])
        lo, hi = max(z0 - ground, 0.0), max(z1 - ground, 0.0)
        if hi <= 0:
            continue
        base = [(x + dx * lo, y + dy * lo) for x, y in ring]
        top = [(x + dx * hi, y + dy * hi) for x, y in ring]
        pc = pyclipper.Pyclipper()
        n = len(ring)
        paths = [base, top] + [[base[i], base[(i + 1) % n], top[(i + 1) % n], top[i]] for i in range(n)]
        for k, path in enumerate(paths):
            q = [(round(x * Q), round(y * Q)) for x, y in path]
            if abs(pyclipper.Area(q)) <= 1:
                continue
            if not pyclipper.Orientation(q):
                q.reverse()
            pc.AddPath(q, pyclipper.PT_SUBJECT if k == 0 else pyclipper.PT_CLIP, True)
        for r in pc.Execute(pyclipper.CT_UNION, pyclipper.PFT_NONZERO, pyclipper.PFT_NONZERO):
            out.append({"id": pr["id"], "ring": [[x / Q, y / Q] for x, y in r], "hole": not pyclipper.Orientation(r)})
    return out


def parse(date: str, time: str, utc_offset: float) -> datetime:
    try:
        d = datetime.strptime("%s %s" % (date, time), "%Y-%m-%d %H:%M")
    except ValueError:
        raise ValueError("Give the date as YYYY-MM-DD and the time as HH:MM.")
    if not -14 <= utc_offset <= 14:
        raise ValueError("A UTC offset is between -14 and 14 hours.")
    return d.replace(tzinfo=timezone(timedelta(hours=utc_offset)))
