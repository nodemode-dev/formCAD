import hashlib
import math
import re

import numpy as np

from app.building import detailing as DT
from app.building import model as M
from app.building import steel as S
from app.building import steelhold

TURNS = {"same": (1, 1, 1), "along": (1, -1, -1), "upright": (-1, -1, 1), "across": (-1, 1, -1)}
FITS = {"i": tuple(TURNS), "rect": tuple(TURNS), "circle": tuple(TURNS), "channel": ("same", "across"), "tee": ("same", "upright"), "angle": ("same",)}
SERIES = {"plate": "P", "angle": "A", "member": "M", "column": "C", "beam": "B", "brace": "V"}
FIRST = {"P": 1001, "A": 1001, "M": 1001, "C": 101, "B": 101, "V": 101}


def _r(v: float) -> float:
    return round(round(float(v), 4), 1) + 0.0


def _key(sig) -> str:
    return hashlib.md5(repr(sig).encode()).hexdigest()[:16]


def steel(h: dict) -> list:
    for e in h["elements"].values():
        if e["kind"] in ("column", "beam") and not e["profile"].get("name"):
            name = S.known_as(e["profile"])
            if name:
                e["profile"] = {**e["profile"], "name": name}
    return [e for e in sorted(h["elements"].values(), key=lambda x: (len(x["id"]), x["id"])) if e["kind"] in ("column", "beam") and e["profile"].get("name") and M.visible(h, e)]


def _cuts(cuts: list, turn: tuple) -> tuple:
    x, side, up = turn
    end = {"start": "end", "end": "start"} if x < 0 else {}
    fl = {"top": "bottom", "bottom": "top"} if up < 0 else {}
    out = []
    for c in cuts:
        if c["type"] == "drill":
            continue
        at = end.get(c["end"], c["end"])
        if c["type"] == "angle":
            out.append(("angle", at, _r(c["flange_angle"] * side), _r(c["web"] * up)))
        else:
            out.append((c["type"], at, fl.get(c["flange"], c["flange"]), *(_r(c.get(k, 0.0)) for k in ("length", "depth", "radius", "angle", "root"))))
    return tuple(sorted(out, key=repr))


def member_signature(h: dict, e: dict, holes: list, outlines: list | None = None) -> tuple:
    """What the shop makes of a member, with the outlines punched on it. Two members with one signature are the same piece, also when one of them stands turned round."""
    from app.building import nc1

    a, t, side, up = S.frame(h, e)
    ca, cb = DT.cut_axis(h, e)
    L, p = float(np.linalg.norm(cb - ca)), e["profile"]
    spots = []
    for q in holes:
        rel, n = np.asarray(q["at"], float) - ca, np.asarray(q["normal"], float)
        web = abs(float(np.dot(n, side))) > abs(float(np.dot(n, up)))
        s, u = float(np.dot(rel, side)), float(np.dot(rel, up))
        spots.append((web, float(np.dot(rel, t)), 0.0 if web and p["kind"] in ("i", "channel", "tee") else s, u if web or p["kind"] not in ("i", "channel", "tee") else math.copysign(p["d"] / 2.0, u), q["d"], q.get("slot", 0.0)))
    fab = nc1.fab_of(h, e)
    camber = float(fab["camber"] or 0.0)
    lines = [[(float(np.dot(q - ca, t)), float(np.dot(q - ca, side)), float(np.dot(q - ca, up))) for q in poly] for poly in outlines or []] if fab["mark"] != "none" else []
    ways = []
    for name in FITS.get(p["kind"], ("same",)):
        x, sg, zu = turn = TURNS[name]
        ways.append((tuple(sorted((w, _r(at if x > 0 else L - at), _r(s * sg), _r(u * zu), _r(d), _r(k)) for w, at, s, u, d, k in spots)), _cuts(e.get("cuts") or [], turn), _r(camber * zu),
                     tuple(sorted(tuple(sorted({(_r(at if x > 0 else L - at), _r(s * sg), _r(u * zu)) for at, s, u in poly})) for poly in lines))))
    return ("member", p["name"], e.get("grade") or "S355", _r(L), _shop(fab), min(ways, key=repr))


def _shop(fab: dict) -> tuple:
    return (_r(fab["tol_minus"]), _r(fab["tol_plus"]), fab["mark"])


def plate_signature(pl: dict) -> tuple:
    fold = pl.get("fold")
    ring = (pl["outline"] or [])[:-1]
    ways = []
    for swap in ((False,) if fold else (False, True)):
        for sx, sy in (((1, 1),) if fold else ((1, 1), (-1, -1), (-1, 1), (1, -1))):
            at = (lambda x, y: (_r(sx * (y if swap else x)), _r(sy * (x if swap else y))))
            slots = lambda q: 0 if not q.get("slot") else 1 if (q.get("dir", "u") == "u") != swap else 2
            w, hh = (pl["h"], pl["w"]) if swap else (pl["w"], pl["h"])
            ways.append((_r(w), _r(hh), tuple(sorted((*at(q["x"], q["y"]), _r(q["d"]), _r(q.get("slot", 0.0)), slots(q)) for q in pl["holes"])), tuple(sorted(at(x, y) for x, y in ring))))
    return ("plate", _r(pl["t"]), pl["grade"], _r(pl.get("grout", 0.0)), (_r(fold["angle"]), _r(fold["r"]), _r(fold["x"])) if fold else (), min(ways, key=repr))


def angle_signature(an: dict) -> tuple:
    ways = []
    for a, b, la, lb in (("holes_a", "holes_b", an["la"], an["lb"]), ("holes_b", "holes_a", an["lb"], an["la"])):
        for turn in (False, True):
            ways.append((_r(la), _r(lb), *(tuple(sorted((_r(an["L"] - z if turn else z), _r(y)) for z, y in an[k])) for k in (a, b))))
    hand = float(np.dot(np.cross(an["up"], an["a"]), an["b"])) > 0.0
    return ("angle", _r(an["t"]), _r(an["L"]), _r(an["d"]), an["grade"], min((ways[0], ways[3]) if hand else (ways[1], ways[2]), key=repr))


def _shape_points(pl: dict) -> list:
    ring = (pl["outline"] or [])[:-1] or [(x * pl["w"] / 2.0, y * pl["h"] / 2.0) for x in (-1, 1) for y in (-1, 1)]
    return [pl["c"] + pl["u"] * x + pl["v"] * y + pl["n"] * z for x, y in ring + [(q["x"], q["y"]) for q in pl["holes"]] for z in (-pl["t"] / 2.0, pl["t"] / 2.0)]


def _assembly_signature(h: dict, e: dict, part: str, on: list) -> tuple:
    a, t, side, up = S.frame(h, e)
    ca, cb = DT.cut_axis(h, e)
    mid = (ca + cb) / 2.0
    frame = np.array([t, side, up])
    held = [(k, np.array([frame @ (q - mid) for q in _shape_points(pl)])) for k, pl in on]
    ways = [tuple(sorted((k, tuple(sorted(tuple(_r(c) for c in q * np.array(TURNS[name], float)) for q in pts))) for k, pts in held)) for name in FITS.get(e["profile"]["kind"], ("same",))]
    return ("assembly", part, min(ways, key=repr))


@steelhold.steady
def survey(h: dict) -> tuple:
    from app.building import nc1

    parts: dict = {}
    drilled, all_parts = DT.holes(h), DT.all_parts(h)
    of: dict = {}

    def put(sig, what, owner, name, piece, size):
        k = _key(sig)
        g = parts.setdefault(k, {"key": k, "what": what, "piece": piece, "size": size, "where": []})
        g["where"].append({"owner": owner, "name": name})
        of[name] = k
        return k
    members = steel(h)
    outlines: dict = {}
    for P in all_parts.values():
        for mid, polys in P["marks"].items():
            outlines.setdefault(mid, []).extend(polys)
    for e in members:
        ca, cb = DT.cut_axis(h, e)
        put(member_signature(h, e, drilled.get(e["id"], []), outlines.get(e["id"])), "member", e["id"], e["id"], e, "%s x %d" % (e["profile"]["name"], round(float(np.linalg.norm(cb - ca)))))
    on: dict = {}
    for cid, P in sorted(all_parts.items(), key=lambda q: (len(q[0]), q[0])):
        shop = _shop(nc1.fab_of(h, h["elements"][cid]))
        for pl in P["plates"]:
            k = put((plate_signature(pl), shop), "plate", cid, pl["name"], pl, "PL%g x %d x %d" % (pl["t"], round(pl["w"]), round(pl["h"])))
            if pl["on"] and not h["elements"][cid]["field"]:
                on.setdefault(pl["on"], []).append((k, pl))
        for an in P["angles"]:
            put((angle_signature(an), shop), "angle", cid, an["name"], an, "L%gx%gx%g x %d" % (an["la"], an["lb"], an["t"], round(an["L"])))
    whole: dict = {}
    for e in members:
        k = _key(_assembly_signature(h, e, of[e["id"]], on.get(e["id"], [])))
        a, b = S.axis(h, e)
        kind = "column" if e["kind"] == "column" else "brace" if DT._is_brace(h, e) else "beam"
        g = whole.setdefault(k, {"key": k, "kind": kind, "main": of[e["id"]], "parts": [q for q, _pl in on.get(e["id"], [])], "ids": []})
        g["ids"].append(e["id"])
    return list(parts.values()), list(whole.values())


def number(h: dict, again: bool = False) -> dict:
    """Gives every piece and every assembly a mark, equal ones the same. Marks that were given stay; a piece that changed gets a new one."""
    held = {} if again else (h.get("project") or {}).get("steel_marks") or {}
    given, last = dict(held.get("marks") or {}), dict(held.get("last") or {})
    parts, whole = survey(h)
    fresh = 0
    rows = [(SERIES[g["what"]], g) for g in parts] + [(SERIES[g["kind"]], g) for g in whole]
    for series, g in sorted(rows, key=lambda q: (q[0], q[1].get("size", ""))):
        if g["key"] not in given:
            last[series] = last.get(series, FIRST[series] - 1) + 1
            given[g["key"]] = "%s%d" % (series, last[series])
            fresh += 1
    h.setdefault("project", {})["steel_marks"] = {"marks": given, "last": last}
    return {"parts": len(parts), "pieces": sum(len(g["where"]) for g in parts), "assemblies": len(whole), "members": sum(len(g["ids"]) for g in whole), "new": fresh}


def forget(h: dict) -> dict:
    (h.get("project") or {}).pop("steel_marks", None)
    return {"parts": 0}


def numbers(h: dict) -> dict:
    """The marks as the model stands now. A piece without a given mark goes by the name of the first one like it."""
    return steelhold.kept(h, "numbers", lambda: _numbers(h))


TYPED = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,15}")


def typed(h: dict, e: dict) -> str:
    """The mark a person gave a member as its name; a name with spaces, or one that is the id of another element, is only a name."""
    name = str(e.get("name") or "").strip()
    return name if TYPED.fullmatch(name) and name != e["id"] and name not in h["elements"] else ""


def _by_hand(h: dict, parts: list, whole: list) -> list:
    """Puts typed marks on the assemblies, and on the piece too when nothing is welded to it. One mark stands for one kind of assembly;
    equal members with different typed marks keep them and are counted apart, those without one go with the first."""
    taken = {g["mark"] for g in parts}
    of, refused = {g["mark"]: g for g in parts}, []
    for g in list(whole):
        named = {i: typed(h, h["elements"][i]) for i in g["ids"]}
        good = []
        for mark in dict.fromkeys(t for t in named.values() if t):
            if mark in taken or any(o is not g and o["mark"] == mark for o in whole):
                refused.append({"mark": mark, "members": [i for i in g["ids"] if named[i] == mark], "why": "%s is the mark of another piece" % mark})
            else:
                good.append(mark)
        if not good:
            continue
        family = [g]
        for mark in good[1:]:
            ids = [i for i in g["ids"] if named[i] == mark]
            family.append({**g, "ids": ids, "count": len(ids), "mark": mark, "typed": True})
            g["ids"] = [i for i in g["ids"] if named[i] != mark]
        g["mark"], g["typed"], g["count"] = good[0], True, len(g["ids"])
        whole += family[1:]
        piece = of.get(g["main"])
        if piece and not g["parts"] and not any(o["main"] == g["main"] and not any(o is f for f in family) for o in whole):
            for f in family[1:]:
                here = [w for w in piece["where"] if w["owner"] in f["ids"]]
                piece["where"] = [w for w in piece["where"] if w["owner"] not in f["ids"]]
                parts.append({**piece, "where": here, "count": len(here), "mark": f["mark"], "piece": h["elements"][f["ids"][0]]})
                f["main"] = f["mark"]
            piece["count"], piece["piece"] = len(piece["where"]), h["elements"][piece["where"][0]["owner"]]
            piece["mark"] = g["main"] = g["mark"]
        taken |= {f["mark"] for f in family}
    return refused


def set_mark(h: dict, eid: str, mark: str) -> dict:
    """Gives a member, and every member that is the same assembly, a mark of your own; an empty one takes it away."""
    M.get(h, eid)
    mark = str(mark or "").strip()
    g = next((g for g in numbers(h)["assemblies"] if eid in g["ids"]), None)
    if g is None:
        raise M.BuildingError("%s is not a steel member with a section from the tables." % eid)
    if mark and not TYPED.fullmatch(mark):
        raise M.BuildingError("A mark is 1 to 16 letters, digits, dots and dashes, such as GB-12.")
    N = numbers(h)
    mine = {o["main"] for o in N["assemblies"] if o["key"] == g["key"]}
    if mark in h["elements"] or any(o["mark"] == mark and o["key"] != g["key"] for o in N["assemblies"]) or any(p["mark"] == mark and p["mark"] not in mine for p in N["parts"]):
        raise M.BuildingError("%s is the mark of another piece already." % mark)
    for i in g["ids"]:
        h["elements"][i]["name"] = mark or "%s %s" % (h["elements"][i]["kind"].capitalize(), i)
    return {"mark": mark, "members": g["ids"]}


def _numbers(h: dict) -> dict:
    held = (h.get("project") or {}).get("steel_marks") or {}
    given = held.get("marks") or {}
    parts, whole = survey(h)
    for g in parts:
        g["mark"], g["count"] = given.get(g["key"]) or g["where"][0]["name"], len(g["where"])
    of = {g["key"]: g["mark"] for g in parts}
    for g in whole:
        g["mark"], g["count"] = given.get(g["key"]) or g["ids"][0], len(g["ids"])
        g["main"], g["parts"] = of[g["main"]], sorted(of[k] for k in g["parts"])
    refused = _by_hand(h, parts, whole)
    order = lambda g: (g["mark"][:1], len(g["mark"]), g["mark"])
    return {"refused": refused,"parts": sorted(parts, key=order), "assemblies": sorted(whole, key=order), "numbered": bool(held), "changed": sum(1 for g in parts + whole if g["key"] not in given) if held else 0,
            "of": {w["name"]: g["mark"] for g in parts for w in g["where"]}, "assembly_of": {i: g["mark"] for g in whole for i in g["ids"]}}
