"""What stands on a storey goes along when the storey gets another height."""
import math

from app.building import holding
from app.building import model as M

TALL = ("wall", "column", "curtain", "space", "opening")
NEAR = 0.5


def _near(a, b) -> bool:
    return a is not None and abs(float(a) - b) < NEAR


def fit(h: dict, sid: str, old: float, new: float) -> list:
    """Walls, columns, stairs, rooms, beams and roofs that were as high as the storey take its new height."""
    if abs(old - new) < 1e-6:
        return []
    from app.building import placing

    done, stairs = [], []
    for e in [x for x in h["elements"].values() if x["storey"] == sid]:
        k, v = e["kind"], {}
        if k in TALL and not e.get("top") and not e.get("shape") and not (k == "opening" and e.get("host")) and _near(e.get("height"), old):
            v["height"] = new
        elif k == "stair" and _near(e["rise"], old):
            v = {"rise": new, "risers": max(2, round(new / (e["rise"] / e["risers"])))}
            stairs.append(e["id"])
        elif k == "ramp" and _near(e["rise"], old):
            v["rise"] = new
            stairs.append(e["id"])
        elif k == "beam" and _near(e["z"], old):
            v = {"z": new, **({"z2": new} if _near(e["z2"], old) else {})}
        elif k in ("roof", "slab") and _near(e.get("offset"), old):
            v["offset"] = new
        elif k == "roof" and e.get("bound") and e["roof"] != "flat" and _near(float(e.get("offset") or 0.0) + max((abs(float(r.get("o") or 0.0)) for r in e["bound"] if r), default=0.0) * math.tan(math.radians(e["slope"])), old):
            v["offset"] = float(e["offset"]) + new - old
        if not v:
            continue
        if (e.get("attach") or {}).get("top"):
            was = e
            M.renew(h, e["id"], {**e, **v})
            holding.children(h, was, h["elements"][e["id"]])
        else:
            M.edit(h, e["id"], v)
        done.append(e["id"])
    for s in stairs:
        if any(o["kind"] == "opening" and o["name"] in ("Stair %s" % s, "Ramp %s" % s) for o in h["elements"].values()):
            try:
                placing.stair_opening(h, s)
            except M.BuildingError:
                holding.say(h, "The hole over stair %s was not cut again. Cut the slab above it again." % s)
    return done


def edit(h: dict, s: dict, values: dict) -> None:
    follow = values.get("follow", True) is not False
    above = sorted((o for o in h["storeys"] if o["elevation"] > s["elevation"]), key=lambda o: o["elevation"])
    below = sorted((o for o in h["storeys"] if o["elevation"] < s["elevation"]), key=lambda o: o["elevation"])
    if "height" in values:
        old, new = s["height"], M.num(values["height"], "height", 1.0, 1e5)
        s["height"] = new
        if follow and above and _near(above[0]["elevation"] - s["elevation"], old):
            for o in above:
                o["elevation"] += new - old
        if follow:
            fit(h, s["id"], old, new)
    if "elevation" in values:
        was, now = s["elevation"], M.num(values["elevation"], "elevation")
        if any(o is not s and abs(o["elevation"] - now) < 1e-6 for o in h["storeys"]):
            raise M.BuildingError("A storey already sits at %g mm." % now)
        s["elevation"] = now
        h["storeys"].sort(key=lambda x: x["elevation"])
        if not follow:
            return
        if below and now - below[-1]["elevation"] >= 1.0 and _near(was - below[-1]["elevation"], below[-1]["height"]):
            old, below[-1]["height"] = below[-1]["height"], now - below[-1]["elevation"]
            fit(h, below[-1]["id"], old, below[-1]["height"])
        if above and above[0]["elevation"] - now >= 1.0 and _near(above[0]["elevation"] - was, s["height"]):
            old, s["height"] = s["height"], above[0]["elevation"] - now
            fit(h, s["id"], old, s["height"])
