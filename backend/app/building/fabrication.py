import math

import numpy as np

from app.building import detailing as DT
from app.building import model as M
from app.building import steel as S
from app.building import shopview, steelhold, steelmarks


def piece(h: dict, cid: str, name: str) -> tuple:
    P = DT.all_parts(h).get(cid)
    if P is None:
        raise M.BuildingError("No connection %s." % cid)
    for pl in P["plates"]:
        if pl["name"] == name:
            return "plate", pl
    for an in P["angles"]:
        if an["name"] == name:
            return "angle", an
    raise M.BuildingError("%s has no piece %s." % (cid, name))


def _circle(eid: str, x: float, y: float, r: float) -> dict:
    return {"k": "c", "L": "A-DOOR", "e": eid, "c": [x, y], "r": r}


def _chain(D, vals: list, size: float, at, side, off: float, scale: float) -> list:
    out = []
    marks = [0.0] + sorted({round(v, 1) for v in vals}) + [size]
    for a, b in zip(marks, marks[1:]):
        if b - a > 0.5:
            out += D._dim(at(a), at(b), side, off * scale, scale)
    return out


@steelhold.steady
def drawing(h: dict, cid: str, name: str, scale: float) -> list:
    from app.building import drawings as D

    kind, p = piece(h, cid, name)
    prims: list = []
    if kind == "plate":
        w, hh = p["w"], p["h"]
        loop = [[x + w / 2.0, y + hh / 2.0] for x, y in (p["outline"][:-1] if p["outline"] else [(-w / 2, -hh / 2), (w / 2, -hh / 2), (w / 2, hh / 2), (-w / 2, hh / 2)])]
        prims.append({"k": "pg", "L": "A-CUT", "e": cid, "pts": loop})
        holes = [(q["x"] + w / 2.0, q["y"] + hh / 2.0, q["d"], q.get("slot", 0.0), q.get("dir", "u")) for q in p["holes"]]
        for x, y, d, slot, way in holes:
            if slot:
                r = d / 2.0
                arc = [(slot / 2.0 + r * math.cos(a), r * math.sin(a)) for a in np.linspace(-math.pi / 2, math.pi / 2, 9)] + [(-slot / 2.0 - r * math.cos(a), -r * math.sin(a)) for a in np.linspace(-math.pi / 2, math.pi / 2, 9)]
                prims.append({"k": "pg", "L": "A-DOOR", "e": cid, "pts": [[x + (a if way == "u" else b), y + (b if way == "u" else a)] for a, b in arc]})
            else:
                prims.append(_circle(cid, x, y, d / 2.0))
        if p.get("grout"):
            prims.append(_circle(cid, w / 2.0, hh / 2.0, p["grout"] / 2.0))
        if p.get("fold"):
            x = p["fold"]["x"]
            prims.append({"k": "pl", "L": "A-OVHD", "e": cid, "pts": [[x, 0.0], [x, hh]]})
            prims.append({"k": "t", "L": "A-DIMS", "e": cid, "p": [x - 1.0 * scale, hh / 2.0], "s": "fold %g deg R%g" % (round(p["fold"]["angle"], 1), p["fold"]["r"]), "h": 2.5, "al": "bl", "rot": 90.0})
        xs, ys = [q[0] for q in holes], [q[1] for q in holes]
        if p["outline"]:
            xs, ys = xs + [q[0] for q in loop], ys + [q[1] for q in loop]
        prims += _chain(D, xs, w, lambda v: [v, 0.0], [0, -1], 7.0, scale) + _chain(D, ys, hh, lambda v: [0.0, v], [-1, 0], 7.0, scale)
        prims += D._dim([0.0, hh], [w, hh], [0, 1], 7.0 * scale, scale, text="%d" % round(w)) + D._dim([0.0, 0.0], [0.0, hh], [-1, 0], 13.0 * scale, scale, text="%d" % round(hh))
        mass, size, top = DT.plate_mass(p), "PL%g x %d x %d" % (p["t"], round(w), round(hh)), hh
        sizes = sorted({(q[2], q[3]) for q in holes})
    else:
        L, la, lb, t = p["L"], p["la"], p["lb"], p["t"]
        gap = 14.0 * scale
        for y0, leg, hl in ((0.0, la, p["holes_a"]), (-gap - lb, lb, p["holes_b"])):
            prims.append({"k": "pg", "L": "A-CUT", "e": cid, "pts": [[0, y0], [L, y0], [L, y0 + leg], [0, y0 + leg]]})
            prims.append({"k": "pl", "L": "A-BEYOND", "e": cid, "pts": [[0, y0 + t], [L, y0 + t]]})
            prims += [_circle(cid, z, y0 + y, p["d"] / 2.0) for z, y in hl]
            prims += _chain(D, [y for _z, y in hl], leg, lambda v, b=y0: [0.0, b + v], [-1, 0], 7.0, scale)
        prims += _chain(D, [z for z, _y in p["holes_b"]], L, lambda v, b=-gap - lb: [v, b], [0, -1], 7.0, scale) + D._dim([0.0, la], [L, la], [0, 1], 7.0 * scale, scale, text="%d" % round(L))
        mass, size, top = angle_mass(p), "L%gx%gx%g x %d" % (la, lb, t, round(L)), la
        sizes = [(p["d"], 0.0)]
    count = sum(1 for r in lists(h)["pieces"] if name in r["marks"] for _ in range(r["count"])) or 1
    n = len(p["holes"]) if kind == "plate" else len(p["holes_a"]) + len(p["holes_b"])
    text = "%d holes %s" % (n, ", ".join("d%g%s" % (d, " slot +%g" % s if s else "") for d, s in sizes)) if n else "no holes"
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": [0.0, top + 22.0 * scale], "s": "%s  %s  %s" % (_marked(h, name), size, p["grade"]), "h": 3.2, "al": "bl"})
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": [0.0, top + 16.0 * scale], "s": "%s  %.2f kg  %d off" % (text, mass, count), "h": 2.5, "al": "bl"})
    return prims


def _marked(h: dict, name: str) -> str:
    """The mark that the cutting files carry, with the place of the piece in the model behind it."""
    mark = steelmarks.numbers(h)["of"].get(name)
    return "%s (%s)" % (mark, name) if mark else name


def angle_mass(an: dict) -> float:
    return (an["la"] + an["lb"] - an["t"]) * an["t"] * an["L"] * 1e-9 * S.DENSITY


def _drilled(area: float, t: float) -> float:
    return area * t * 1e-9 * S.DENSITY


def _hole_area(d: float, slot: float = 0.0) -> float:
    return math.pi * d * d / 4.0 + slot * d


def plate_net(pl: dict) -> float:
    return DT.plate_mass(pl) - _drilled(sum(_hole_area(q["d"], q.get("slot", 0.0)) for q in pl["holes"]) + math.pi * pl.get("grout", 0.0) ** 2 / 4.0, pl["t"])


def angle_net(an: dict) -> float:
    return angle_mass(an) - _drilled(_hole_area(an["d"]) * (len(an["holes_a"]) + len(an["holes_b"])), an["t"])


def member_weights(h: dict, e: dict, holes: list) -> tuple:
    """Length, the weight of the full bar and the weight with holes, copes, notches and angled ends taken off."""
    from app.building import geometry as G

    a, b = DT.cut_axis(h, e)
    L = float(np.linalg.norm(b - a))
    kg = S.record(e["profile"]["name"]).get("mass") or S.area(S.full(e["profile"])) * 1e-6 * S.DENSITY
    gross = kg * L / 1000.0
    off = sum(_drilled(_hole_area(q["d"], q.get("slot", 0.0)), q["depth"]) for q in holes)
    if e.get("cuts"):
        whole = G._profile_section(e["profile"]).extrude(L)
        m = np.zeros((3, 4))
        _o, t, side, up = S.frame(h, e)
        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = side, up, t, a
        solid = whole.transform(m)
        cut = DT.cutters(h, e, holes=False)
        if cut is not None:
            off += (solid.volume() - (solid - cut).volume()) * 1e-9 * S.DENSITY
    return L, gross, max(gross - off, 0.0)


STOCKS = (6000.0, 12000.0)


@steelhold.steady
def cutting(h: dict, stock=None, saw: float = 5.0) -> dict:
    """Cuts the members from stock bars, the longest piece first and into the fullest bar it still fits; the last bar of a run is the shortest that will do."""
    lengths = sorted({M.num(v, "stock length", 500, 30000) for v in (stock or [STOCKS[-1]])})
    saw = M.num(saw, "saw cut", 0, 30)
    if not lengths:
        raise M.BuildingError("Give at least one stock length.")
    of = steelmarks.numbers(h)["of"]
    runs: dict = {}
    for e in steelmarks.steel(h):
        a, b = DT.cut_axis(h, e)
        runs.setdefault((e["profile"]["name"], e.get("grade") or "S355"), []).append((float(np.linalg.norm(b - a)), of.get(e["id"], e["id"])))
    bars, rows, long = [], [], []
    for (profile, grade), want in sorted(runs.items()):
        kg = S.record(profile).get("mass") or 0.0
        made = []
        for L, mark in sorted(want, reverse=True):
            if L > lengths[-1] + 1e-6:
                long.append({"mark": mark, "profile": profile, "length_mm": round(L, 1)})
                continue
            fits = [q for q in made if q["used"] + saw + L <= lengths[-1] + 1e-6]
            if fits:
                q = max(fits, key=lambda q: q["used"])
                q["used"] += saw + L
                q["pieces"].append({"mark": mark, "length_mm": round(L, 1)})
            else:
                made.append({"profile": profile, "grade": grade, "used": L, "pieces": [{"mark": mark, "length_mm": round(L, 1)}]})
        for q in made:
            q["stock_mm"] = next(v for v in lengths if q["used"] <= v + 1e-6)
            q["rest_mm"] = round(q["stock_mm"] - q.pop("used"), 1)
        bars += made
        total, bought = sum(L for L, _m in want if L <= lengths[-1] + 1e-6), sum(q["stock_mm"] for q in made)
        rows.append({"profile": profile, "grade": grade, "pieces": len(want), "bars": len(made), "length_m": round(total / 1000.0, 3), "bought_m": round(bought / 1000.0, 3), "waste_percent": round((1.0 - total / bought) * 100.0, 1) if bought else 0.0, "bought_kg": round(bought / 1000.0 * kg, 1)})
    return {"stock_mm": lengths, "saw_mm": saw, "bars": bars, "profiles": rows, "too_long": long}


@steelhold.steady
def lists(h: dict) -> dict:
    return steelhold.kept(h, "lists", lambda: _lists(h))


def _lists(h: dict) -> dict:
    alike, bolts, welds, groups = {}, {}, {}, {}
    marks, drilled = steelmarks.numbers(h), DT.holes(h)
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] in ("column", "beam") and e["profile"].get("name") and M.visible(h, e):
            L, gross, net = member_weights(h, e, drilled.get(e["id"], []))
            g = alike.setdefault(marks["of"][e["id"]], {"mark": marks["of"][e["id"]], "profile": e["profile"]["name"], "grade": e.get("grade") or "S355", "length_mm": round(L), "each_kg": round(gross, 2), "net_each_kg": round(net, 2), "paint_each_m2": round(S.girth(S.full(e["profile"])) * L * 1e-6, 3), "ids": []})
            g["ids"].append(e["id"])
    times = lambda g, k: round(g[k] * len(g["ids"]), 2)
    members = [{**g, "count": len(g["ids"]), "mass_kg": times(g, "each_kg"), "net_kg": times(g, "net_each_kg"), "paint_m2": times(g, "paint_each_m2")} for g in alike.values()]
    for cid, P in sorted(DT.all_parts(h).items()):
        cn = h["elements"][cid]
        for pl in P["plates"]:
            g = groups.setdefault(marks["of"][pl["name"]], {"kind": "plate", "size": "PL%g x %d x %d" % (pl["t"], round(pl["w"]), round(pl["h"])), "grade": pl["grade"], "each_kg": round(DT.plate_mass(pl), 3), "net_each_kg": round(plate_net(pl), 3), "marks": []})
            g["marks"].append(pl["name"])
        for an in P["angles"]:
            g = groups.setdefault(marks["of"][an["name"]], {"kind": "angle", "size": "L%gx%gx%g x %d" % (an["la"], an["lb"], an["t"], round(an["L"])), "grade": an["grade"], "each_kg": round(angle_mass(an), 3), "net_each_kg": round(angle_net(an), 3), "marks": []})
            g["marks"].append(an["name"])
        for b in DT.bolt_list(h, cn):
            k = (b["size"], b["length"], b["grade"], b["anchor"])
            bolts[k] = bolts.get(k, 0) + b["count"]
        for w in P["welds"]:
            k = (w["kind"], w["a"], "site" if cn["field"] else "shop")
            welds[k] = welds.get(k, 0.0) + w["length"]
    pieces = [{**g, "part": mark, "count": len(g["marks"]), "mass_kg": round(g["each_kg"] * len(g["marks"]), 2), "net_kg": round(g["net_each_kg"] * len(g["marks"]), 2)} for mark, g in sorted(groups.items(), key=lambda q: (q[1]["kind"] == "plate", q[1]["marks"][0]))]
    mm, pm = round(sum(m["mass_kg"] for m in members), 2), round(sum(p["mass_kg"] for p in pieces), 2)
    whole = []
    loose = {p["part"]: p for p in pieces}
    for g in marks["assemblies"]:
        m = alike[g["main"]]
        each = m["net_each_kg"] + sum(loose[k]["net_each_kg"] for k in g["parts"])
        whole.append({"mark": g["mark"], "main": g["main"], "size": "%s x %d" % (m["profile"], m["length_mm"]), "parts": g["parts"], "count": g["count"], "net_each_kg": round(each, 2), "net_kg": round(each * g["count"], 2), "ids": g["ids"]})
    return {"members": members, "assemblies": whole, "numbered": marks["numbered"], "changed": marks["changed"], "weights": "Gross: full bars and plates. Net: holes, copes, notches and angled ends taken off. Bolts and welds are not in either.", "pieces": pieces, "bolts": [{"size": k[0], "length": k[1], "grade": k[2], "anchor": k[3], "count": n} for k, n in sorted(bolts.items())],
            "welds": [{"kind": k[0], "size": k[1], "where": k[2], "length_m": round(v / 1000.0, 2)} for k, v in sorted(welds.items())],
            "totals": {"members": sum(m["count"] for m in members), "members_kg": mm, "pieces": sum(p["count"] for p in pieces), "pieces_kg": pm, "steel_kg": round(mm + pm, 2), "bolts": sum(bolts.values()),
                       "net_kg": round(sum(m["net_kg"] for m in members) + sum(p["net_kg"] for p in pieces), 2), "paint_m2": round(sum(m["paint_m2"] for m in members), 2)}}


@steelhold.steady
def tables(h: dict, stock=None, saw: float = 5.0) -> list:
    t = lists(h)
    s = t["totals"]
    c = cutting(h, stock, saw)
    net = lambda rows: round(sum(r["net_kg"] for r in rows), 2)
    whole = [("Assemblies", [["Mark", "Main part", "Size", "Welded parts", "Number", "Each net kg", "Net kg", "Members"]] + [[a["mark"], a["main"], a["size"], ", ".join(a["parts"]), a["count"], a["net_each_kg"], a["net_kg"], ", ".join(a["ids"])] for a in t["assemblies"]] + [["Total", "", "", "", sum(a["count"] for a in t["assemblies"]), "", net(t["assemblies"]), ""]])]
    return whole + [("Members", [["Mark", "Profile", "Grade", "Length mm", "Number", "Each kg", "Mass kg", "Net kg", "Paint m2", "Members"]] + [[m["mark"], m["profile"], m["grade"], m["length_mm"], m["count"], m["each_kg"], m["mass_kg"], m["net_kg"], m["paint_m2"], ", ".join(m["ids"])] for m in t["members"]] + [["Total", "", "", "", s["members"], "", s["members_kg"], net(t["members"]), s["paint_m2"], ""], [t["weights"]]]),
            ("Plates and angles", [["Size", "Grade", "Number", "Each kg", "Mass kg", "Marks", "Net kg", "Part"]] + [[p["size"], p["grade"], p["count"], p["each_kg"], p["mass_kg"], ", ".join(p["marks"]), p["net_kg"], p["part"]] for p in t["pieces"]] + [["Total", "", s["pieces"], "", s["pieces_kg"], "", net(t["pieces"]), ""]]),
            ("Cut list", [["Profile", "Grade", "Stock mm", "Pieces", "Rest mm", "Saw cut %g mm, stock %s mm" % (c["saw_mm"], ", ".join("%g" % v for v in c["stock_mm"]))]] + [[b["profile"], b["grade"], b["stock_mm"], ", ".join("%s %g" % (q["mark"], q["length_mm"]) for q in b["pieces"]), b["rest_mm"]] for b in c["bars"]] + [["Longer than the stock", "", "", ", ".join("%s %g" % (q["mark"], q["length_mm"]) for q in c["too_long"]), ""]] * bool(c["too_long"])),
            ("Bolts", [["Size", "Length mm", "Grade", "Kind", "Number"]] + [[b["size"], b["length"], b["grade"], "anchor" if b["anchor"] else "bolt", b["count"]] for b in t["bolts"]] + [["Total", "", "", "", s["bolts"]]]),
            ("Welds", [["Kind", "Leg mm", "Made in", "Length m"]] + [[w["kind"], w["size"], w["where"], w["length_m"]] for w in t["welds"]] + [["Total", "", "", round(sum(w["length_m"] for w in t["welds"]), 2)]])]


@steelhold.steady
def part_sheets(h: dict, sheets: dict, paper: str = "A3", members: bool = True) -> dict:
    from app.building import sheets as SH

    gone = [vid for vid, v in sheets["views"].items() if v["type"] == "part" and not any(v["piece"] in (p["name"] for p in P["plates"] + P["angles"]) for P in [DT.all_parts(h).get(v["element"]) or {"plates": [], "angles": []}])]
    have = {(v["element"], v["piece"]) for v in sheets["views"].values() if v["type"] == "part"}
    shop = {v["element"] for v in sheets["views"].values() if v["type"] == "member"}
    vids, skipped = [], []
    for g in lists(h)["pieces"]:
        name = g["marks"][0]
        cid = name.rsplit("-", 1)[0]
        if (cid, name) not in have:
            vids.append(SH.add_view(h, sheets, {"type": "part", "element": cid, "piece": name, "name": _marked(h, name)})["id"])
    singles = []
    if members:
        for m in lists(h)["members"]:
            ids = m["ids"]
            if not shop & set(ids):
                name = "Shop drawing %s%s" % (m["mark"], " (%d alike)" % len(ids) if len(ids) > 1 else "")
                singles.append((name, SH.add_view(h, sheets, {"type": "member", "element": ids[0], "scale": shopview.fitting(h["elements"][ids[0]]["profile"])})["id"]))
    made = []
    if vids:
        made += SH.layout_views(h, sheets, vids, paper, "Plates and angles")
    for mid, vid in singles:
        try:
            made += SH.layout_views(h, sheets, [vid], paper, mid)
        except SH.SheetError as err:
            sheets["views"].pop(vid, None)
            skipped.append("%s: %s" % (mid, err))
    return {"pieces": len(vids), "members": len(singles) - len(skipped), "sheets": [s["id"] for s in made], "skipped": skipped, "stale": gone}
