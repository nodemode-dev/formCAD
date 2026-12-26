"""Cross sections of roads by name: a set that comes with the program and those kept in the project."""
from app.site import roads as R
from app.site.tin import SiteError

DITCH = {"type": "ditch", "foreslope": 4, "depth": 600, "bottom": 600, "backslope": 3}
BANK = {"type": "daylight", "cut": 2, "fill": 3}
KERB = {"type": "curb", "height": 150, "width": 150}


def _p(kind: str, width: float, slope=None) -> dict:
    return {"type": kind, "width": width, **({} if slope is None else {"slope": slope})}


BUILT_IN = {
    "country": ("Country road, two lanes", {"both": [_p("lane", 3500), _p("shoulder", 1500, -4), DITCH, BANK]}),
    "lane": ("Narrow lane", {"both": [_p("lane", 2750), _p("shoulder", 500, -4), BANK]}),
    "street": ("Street with kerbs and sidewalks", {"both": [_p("lane", 3250), KERB, _p("sidewalk", 1800, 2), BANK]}),
    "parking": ("Street with parking, verges and sidewalks", {"both": [_p("lane", 3250), _p("shoulder", 2200, -2.5), KERB, _p("verge", 1500, 2), _p("sidewalk", 1500, 2), BANK]}),
    "avenue": ("Four lanes with a median", {"both": [_p("median", 2000, 0), _p("lane", 3500), _p("lane", 3500), KERB, _p("sidewalk", 2000, 2), BANK]}),
    "highway": ("Divided highway, two lanes each way", {"both": [_p("median", 3000, -4), _p("shoulder", 1200, -2.5), _p("lane", 3600), _p("lane", 3600), _p("shoulder", 3000, -4), DITCH, BANK]}),
    "motorway": ("Motorway, three lanes each way", {"both": [_p("median", 2000, 0), _p("shoulder", 750, -2.5), _p("lane", 3750), _p("lane", 3750), _p("lane", 3750), _p("shoulder", 3000, -2.5), _p("verge", 1500, -6), BANK]}),
    "oneway": ("One lane falling to the right", {"left": [_p("lane", 1750, 2.5), _p("shoulder", 500, 2.5), BANK], "right": [_p("lane", 1750, -2.5), _p("shoulder", 1000, -4), DITCH, BANK]}),
    "path": ("Foot and cycle path", {"both": [_p("lane", 1500, -2), _p("verge", 500, -4), BANK]}),
    "track": ("Gravel track with ditches", {"both": [_p("lane", 1750, -4), {**DITCH, "depth": 400, "bottom": 400}, BANK]}),
}


def listed(St: dict) -> list:
    out = [{"id": k, "name": n, "assembly": R.check_assembly(a), "own": False} for k, (n, a) in BUILT_IN.items()]
    return out + [{**t, "own": True} for t in (St.get("templates") or {}).values()]


def find(St: dict, tid: str) -> dict:
    t = next((t for t in listed(St) if t["id"] == tid), None)
    if t is None:
        raise KeyError("No road template %s." % tid)
    return t["assembly"]


def keep(St: dict, raw: dict) -> dict:
    from app.site.store import new_id

    name = str(raw.get("name") or "").strip()[:60]
    if not name:
        raise SiteError("Give the template a name.")
    held = St.setdefault("templates", {})
    asm = R.check_assembly(raw.get("assembly") or {})
    for side in asm.values():
        for c in side:
            if any(isinstance(c.get(k), (int, float)) and not 0 <= c[k] <= 1e5 for k in ("width", "height", "depth", "bottom", "cut", "fill")):
                raise SiteError("Widths, heights and depths are from 0 to 100 m.")
    tid = str(raw.get("id") or "") or next((k for k, t in held.items() if t["name"] == name), "") or new_id(St, "RX")
    if tid in BUILT_IN:
        raise SiteError("This template comes with the program; give yours another name.")
    held[tid] = {"id": tid, "name": name, "assembly": asm}
    return held[tid]


def drop(St: dict, tid: str) -> dict:
    if (St.get("templates") or {}).pop(tid, None) is None:
        raise KeyError("The project keeps no road template %s." % tid)
    return {"removed": tid}


def regions(St: dict, raw: list) -> list:
    """Regions that name a template get its parts, so a later change of the template leaves a road as it is."""
    return [{**{k: v for k, v in r.items() if k != "template"}, **({"assembly": find(St, str(r["template"]))} if r.get("template") else {})} for r in raw]
