import re

from app.solid import work
from app.solid.work import SolidError

TRIES = 7
SIZED = {"fillet": ("feature_fillet", "radius"), "chamfer": ("feature_chamfer", "distance"), "shell": ("feature_shell", "thickness"), "face_fillet": ("feature_fillet", "radius")}
HINTS = (
    (r"no longer exists|is gone", "Edit the feature and pick that face or edge again, or roll back to just before it to see what changed."),
    (r"needs a body; add a base", "Make a boss first, or move this feature below one in the tree."),
    (r"removes no material", "Reverse the direction, make it deeper, or check that the sketch lies over the body."),
    (r"adds no material", "Reverse the direction or make it longer; what it adds lies inside the body now."),
    (r"no closed region|profile has no closed", "Close the gaps in the sketch: the ends of the lines must meet. Thin wall works with an open sketch."),
    (r"branches at", "Trim the line that leaves the outline at that point, or make it construction geometry."),
    (r"needs a sketch|sketch .* is missing", "Pick a sketch for this feature, or bring the deleted one back with undo."),
    (r"Unknown name", "Define that parameter, or correct the name in the expression."),
    (r"Circular reference", "Give one of these a plain number to break the circle."),
    (r"could not reach that face|No face lies ahead", "Reverse the direction, or use a depth or Through instead."),
    (r"invalid (solid|shape)", "Two parts of it probably meet at a single point or line; change one size a little."),
    (r"could not be combined", "The new shape may only touch the body along a line; let them overlap a little."),
    (r"depends on .* which failed", "Mend that feature first; this one follows by itself."),
    (r"share no edge", ""),
    (r"profile, path or sections|sweep failed|sweep did not close", "A bend of the path may be tighter than the profile is wide; use a larger bend, a smaller profile, or another orientation."),
    (r"loft failed", "Give the sections the same number of sides, and list them in order."),
)


def hint_for(message: str) -> str:
    for pattern, text in HINTS:
        if re.search(pattern, message, re.I):
            return text
    return ""


def scaled(params, key, k):
    out = dict(params)
    if out.get(key) is not None:
        out[key] = float(out[key]) * k
    rows = []
    for e in out.get("edges") or []:
        if isinstance(e, dict):
            e = dict(e)
            for name in ("radius", "radius1", "radius2", "distance", "distance2"):
                if e.get(name) is not None:
                    e[name] = float(e[name]) * k
            if e.get("points"):
                e["points"] = [[u, float(r) * k] for u, r in e["points"]]
        rows.append(e)
    if rows:
        out["edges"] = rows
    if key == "distance" and out.get("distance2") is not None:
        out["distance2"] = float(out["distance2"]) * k
    return out


def works(method, params) -> bool:
    try:
        res = work.kcall(method, params, work.SHORT)
    except SolidError:
        return False
    if res.get("id"):
        try:
            work.kcall("shape_free", {"ids": [res["id"]]}, work.SHORT)
        except SolidError:
            pass
    return res.get("ok") is not False


def largest(kind, params, mm) -> str:
    method, key = SIZED[kind]
    size = params.get(key)
    if not size or not params.get("id"):
        return ""
    lo, hi = 0.0, 1.0
    for i in range(TRIES):
        mid = (lo + hi) / 2.0 if lo else hi / 2.0
        if works(method, scaled(params, key, mid)):
            lo = mid
        else:
            hi = mid
        if hi < 0.02:
            break
    if not lo:
        return ""
    best = lo * float(size) / mm
    return "Up to about %s works here." % ("%.3g" % (best * 0.999))


def advise(kind, message, call, base, mm) -> str:
    text = message.rstrip()
    if call and kind in SIZED and base is not None and "Choose" not in text:
        params = dict(call.get("params") or {})
        params.setdefault("id", base)
        got = largest(kind, params, mm)
        if got:
            return text + " " + got
    hint = hint_for(text)
    return text + " " + hint if hint and hint not in text else text
