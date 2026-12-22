import math

import numpy as np

from app.building import detailing as DT
from app.building import model as M
from app.building import steel as S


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
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": [0.0, top + 22.0 * scale], "s": "%s  %s  %s" % (name, size, p["grade"]), "h": 3.2, "al": "bl"})
    prims.append({"k": "t", "L": "A-AREA-IDEN", "e": cid, "p": [0.0, top + 16.0 * scale], "s": "%s  %.2f kg  %d off" % (text, mass, count), "h": 2.5, "al": "bl"})
    return prims


def angle_mass(an: dict) -> float:
    return (an["la"] + an["lb"] - an["t"]) * an["t"] * an["L"] * 1e-9 * S.DENSITY


def _shape(pl: dict) -> tuple:
    holes = tuple(sorted((round(q["x"], 1), round(q["y"], 1), round(q["d"], 1), round(q.get("slot", 0.0), 1)) for q in pl["holes"]))
    turned = tuple(sorted((-x + 0.0, -y + 0.0, d, s) for x, y, d, s in holes))
    ring = tuple(sorted((round(x, 1), round(y, 1)) for x, y in (pl["outline"] or [])[:-1]))
    fold = pl.get("fold")
    return (pl["t"], round(pl["w"], 1), round(pl["h"], 1), pl["grade"], ring, pl.get("grout", 0.0), round(fold["angle"], 1) if fold else 0.0, min(holes, turned) if not ring and not fold else holes)


def lists(h: dict) -> dict:
    members, bolts, welds, groups = [], {}, {}, {}
    for e in sorted(h["elements"].values(), key=lambda x: x["id"]):
        if e["kind"] in ("column", "beam") and e["profile"].get("name") and M.visible(h, e):
            a, b = DT.cut_axis(h, e)
            L = float(np.linalg.norm(b - a))
            kg = S.catalogue().get(e["profile"]["name"], {}).get("mass") or S.area(e["profile"]) * 1e-6 * S.DENSITY
            members.append({"mark": e["id"], "profile": e["profile"]["name"], "grade": e.get("grade") or "S355", "length_mm": round(L), "mass_kg": round(kg * L / 1000.0, 2)})
    for cid, P in sorted(DT.all_parts(h).items()):
        cn = h["elements"][cid]
        for pl in P["plates"]:
            g = groups.setdefault(("P",) + _shape(pl), {"size": "PL%g x %d x %d" % (pl["t"], round(pl["w"]), round(pl["h"])), "grade": pl["grade"], "each_kg": round(DT.plate_mass(pl), 3), "marks": []})
            g["marks"].append(pl["name"])
        for an in P["angles"]:
            g = groups.setdefault(("A", an["la"], an["lb"], an["t"], round(an["L"]), an["grade"], tuple(an["holes_a"]), tuple(an["holes_b"])), {"size": "L%gx%gx%g x %d" % (an["la"], an["lb"], an["t"], round(an["L"])), "grade": an["grade"], "each_kg": round(angle_mass(an), 3), "marks": []})
            g["marks"].append(an["name"])
        for b in DT.bolt_list(h, cn):
            k = (b["size"], b["length"], b["grade"], b["anchor"])
            bolts[k] = bolts.get(k, 0) + b["count"]
        for w in P["welds"]:
            k = (w["kind"], w["a"], "site" if cn["field"] else "shop")
            welds[k] = welds.get(k, 0.0) + w["length"]
    pieces = [{**g, "count": len(g["marks"]), "mass_kg": round(g["each_kg"] * len(g["marks"]), 2)} for _k, g in sorted(groups.items(), key=lambda q: (q[0][0], q[1]["marks"][0]))]
    mm, pm = round(sum(m["mass_kg"] for m in members), 2), round(sum(p["mass_kg"] for p in pieces), 2)
    return {"members": members, "pieces": pieces, "bolts": [{"size": k[0], "length": k[1], "grade": k[2], "anchor": k[3], "count": n} for k, n in sorted(bolts.items())],
            "welds": [{"kind": k[0], "size": k[1], "where": k[2], "length_m": round(v / 1000.0, 2)} for k, v in sorted(welds.items())],
            "totals": {"members": len(members), "members_kg": mm, "pieces": sum(p["count"] for p in pieces), "pieces_kg": pm, "steel_kg": round(mm + pm, 2), "bolts": sum(bolts.values())}}


def tables(h: dict) -> list:
    t = lists(h)
    s = t["totals"]
    return [("Members", [["Mark", "Profile", "Grade", "Length mm", "Mass kg"]] + [[m["mark"], m["profile"], m["grade"], m["length_mm"], m["mass_kg"]] for m in t["members"]] + [["Total", "", "", "", s["members_kg"]]]),
            ("Plates and angles", [["Size", "Grade", "Number", "Each kg", "Mass kg", "Marks"]] + [[p["size"], p["grade"], p["count"], p["each_kg"], p["mass_kg"], ", ".join(p["marks"])] for p in t["pieces"]] + [["Total", "", s["pieces"], "", s["pieces_kg"], ""]]),
            ("Bolts", [["Size", "Length mm", "Grade", "Kind", "Number"]] + [[b["size"], b["length"], b["grade"], "anchor" if b["anchor"] else "bolt", b["count"]] for b in t["bolts"]] + [["Total", "", "", "", s["bolts"]]]),
            ("Welds", [["Kind", "Leg mm", "Made in", "Length m"]] + [[w["kind"], w["size"], w["where"], w["length_m"]] for w in t["welds"]] + [["Total", "", "", round(sum(w["length_m"] for w in t["welds"]), 2)]])]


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
            vids.append(SH.add_view(h, sheets, {"type": "part", "element": cid, "piece": name})["id"])
    singles, alike = [], {}
    if members:
        drilled = DT.holes(h)
        for m in lists(h)["members"]:
            e = h["elements"][m["mark"]]
            plain = not drilled.get(e["id"]) and not e.get("cuts") and not (e.get("fab") or {}).get("camber")
            alike.setdefault((m["profile"], m["grade"], m["length_mm"]) if plain else (e["id"],), []).append(e["id"])
        for ids in alike.values():
            if not shop & set(ids):
                name = "Shop drawing %s%s" % (ids[0], ", %d alike" % len(ids) if len(ids) > 1 else "")
                singles.append((name, SH.add_view(h, sheets, {"type": "member", "element": ids[0]})["id"]))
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
