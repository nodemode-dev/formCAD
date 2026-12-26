"""The world's map grids by EPSG number, with a search by words and by place."""
import functools
import json
import math
import os
import re
import unicodedata

PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "map-grids.json")
IDLE = {"state", "plane", "grid", "zone", "epsg", "system", "coordinate", "coordinates", "map", "in", "of", "the"}
WORDS = {"england": "united kingdom", "britain": "united kingdom", "uk": "united kingdom", "usa": "united states", "us": "united states", "holland": "netherlands", "ftus": "survey", "nz": "zealand", "uae": "emirates", "feet": "feet", "ft": "feet"}
STATES = {"al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california", "co": "colorado", "ct": "connecticut", "fl": "florida", "ga": "georgia", "nc": "north carolina", "sc": "south carolina", "nd": "north dakota", "sd": "south dakota", "ny": "new york", "nj": "new jersey", "nm": "new mexico", "nh": "new hampshire", "tx": "texas", "tn": "tennessee", "ut": "utah", "va": "virginia", "vt": "vermont", "wa": "washington", "wi": "wisconsin", "wv": "west virginia", "wy": "wyoming", "pa": "pennsylvania", "oh": "ohio", "ok": "oklahoma", "mi": "michigan", "mn": "minnesota", "mo": "missouri", "ms": "mississippi", "mt": "montana", "ma": "massachusetts", "md": "maryland", "ky": "kentucky", "ks": "kansas", "il": "illinois", "ia": "iowa"}


def plain(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if not unicodedata.combining(c)).lower()


@functools.lru_cache(maxsize=1)
def table() -> dict:
    with open(PATH, encoding="utf-8") as fh:
        t = json.load(fh)
    t["at"] = {r[0]: r for r in t["grids"]}
    t["flat"] = {r[0]: r for r in t["degrees"]}
    return t


@functools.lru_cache(maxsize=1)
def _texts() -> list:
    t = table()
    areas = [plain(a[0]) for a in t["areas"]]
    return [("%d %s" % (r[0], plain(r[1])), areas[r[7]]) for r in t["grids"]]


def ellipsoids() -> dict:
    out = {}
    for _, name, a, rf in table()["datums"]:
        out.setdefault(name, (float(a), float(rf)))
    return out


def _more(datum: list, shift: int, area: list) -> dict:
    w = table()["shifts"][shift] if shift >= 0 else None
    return {"datum": datum[0], "ellipsoid": datum[1], "shift": [float(v) for v in w[0]] if w and any(w[0]) else None, "accuracy_m": float(w[1]) if w else None, "area": area[0], "box": area[1:]}


def entry(code) -> dict | None:
    t = table()
    try:
        n = int(code)
    except ValueError:
        return None
    r = t["at"].get(n)
    if r is None:
        f = t["flat"].get(n)
        return None if f is None else {"code": "EPSG:%d" % n, "name": f[1] + " latitude and longitude", "method": "geographic", "unit": 1.0, **_more(t["datums"][f[2]], f[3], t["areas"][f[4]])}
    more = dict(r[8]) if len(r) > 8 else {}
    old, turned = more.pop("old", 0), more.pop("turned", 0)
    out = {"code": "EPSG:%d" % n, "name": r[1], "method": r[2], "unit": float(t["units"][r[4]]), **{k: float(v) for k, v in zip((*t["order"][r[2]], "fe", "fn"), r[3])}, **more, **_more(t["datums"][r[5]], r[6], t["areas"][r[7]])}
    if old:
        out["withdrawn"] = True
    if turned:
        out["turned"] = True
    return out


def inside(box: list, lon: float, lat: float, room: float = 0.0) -> bool:
    s, n, w, e = box
    if not s - room <= lat <= n + room:
        return False
    return (lon - w + room) % 360.0 <= (e - w) % 360.0 + 2 * room or e - w >= 360.0 - 2 * room


def _size(box: list) -> float:
    s, n, w, e = box
    return (n - s) * ((e - w) % 360.0 or 360.0) * math.cos(math.radians((s + n) / 2.0))


def search(words: str = "", lon=None, lat=None, limit: int = 200) -> dict:
    """The grids that hold every word in their number, name or area, and the place when one is given, the best match first."""
    t = table()
    said = re.findall(r"[^\s,;()/]+", plain(words))
    ask = [WORDS.get(w, w) for w in said if w not in IDLE and not w.startswith("epsg:")] + [w[5:] for w in said if w.startswith("epsg:")]
    hit = []
    for r, (name, area) in zip(t["grids"], _texts()):
        box = t["areas"][r[7]][1:]
        if lon is not None and not inside(box, lon, lat):
            continue
        score = 0
        for w in ask:
            in_name = re.search(r"(?<![a-z0-9])" + re.escape(w), name)
            if in_name:
                score += 2 if name[in_name.end():in_name.end() + 1] in ("", " ", ")", "/", ",") else 1
            elif w in area or w in name:
                score += 1
            elif w in STATES and STATES[w] in area:
                score += 1
            else:
                break
        else:
            m = r[8] if len(r) > 8 else {}
            hit.append((bool(m.get("old")), -score, "2011" not in r[1] and "NAD83" in r[1], r[2] not in ("tm", "lcc1", "lcc2", "stereo", "hom_a", "hom_b", "krovak"), round(_size(box), 1), r[0], r))
    hit.sort(key=lambda h: h[:-1])
    return {"systems": [{"code": str(h[-1][0]), "name": h[-1][1], "method": h[-1][2], "area": t["areas"][h[-1][7]][0]} for h in hit[:limit]], "found": len(hit), "held": len(t["grids"])}
