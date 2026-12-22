import math

from app.building import model as M
from app.building import walls


def move(h: dict, ids: list, dx, dy, copy: bool = False, stretch: bool = True) -> dict:
    dx, dy = M.num(dx, "dx"), M.num(dy, "dy")
    picked = [M.get(h, str(i)) for i in ids]
    if copy:
        made = []
        mapping: dict = {}
        for e in sorted(picked, key=lambda x: bool(x.get("host"))):
            raw = {k: v for k, v in M.clone(e).items() if k not in ("id", "guid", "grid", "seq", "history")}
            if e.get("host") and e["host"] in mapping:
                raw["host"] = mapping[e["host"]]
            n = M.add(h, _shifted(h, raw, dx, dy))
            mapping[e["id"]] = n["id"]
            made.append(n["id"])
        for e in [x for x in list(h["elements"].values()) if x.get("host") in mapping and x["id"] not in mapping and x["id"] not in made]:
            made.append(M.add(h, _shifted(h, {**{k: v for k, v in M.clone(e).items() if k not in ("id", "guid", "seq", "history")}, "host": mapping[e["host"]]}, dx, dy, True))["id"])
        return {"made": made}
    moving = {e["id"] for e in picked}
    follow = []
    if stretch:
        for w in [e for e in picked if e["kind"] == "wall" and abs(e.get("bulge") or 0.0) < 1e-9]:
            a, b = w["start"], w["end"]
            L = math.dist(a, b)
            u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
            for o in h["elements"].values():
                if o["kind"] != "wall" or o["id"] in moving or o["storey"] != w["storey"] or abs(o.get("bulge") or 0.0) > 1e-9:
                    continue
                for end, other in (("start", "end"), ("end", "start")):
                    q = o[end]
                    s = (q[0] - a[0]) * u[0] + (q[1] - a[1]) * u[1]
                    gap = abs((q[0] - a[0]) * -u[1] + (q[1] - a[1]) * u[0])
                    if gap > max(w["thickness"], o["thickness"]) * 0.51 or not -w["thickness"] <= s <= L + w["thickness"]:
                        continue
                    hit = walls._meet((a[0] + dx, a[1] + dy), u, o[other], walls._unit(o[other], q))
                    follow.append((o["id"], end, list(hit) if hit else [q[0] + dx, q[1] + dy]))
    done = []
    for e in picked:
        if e.get("host") in moving:
            continue
        M.edit(h, e["id"], _shifted(h, e, dx, dy))
        done.append(e["id"])
    for oid, end, p in follow:
        M.edit(h, oid, {end: [round(p[0], 4), round(p[1], 4)]})
    return {"moved": done, "stretched": sorted({f[0] for f in follow})}


def _shifted(h: dict, e: dict, dx: float, dy: float, riding: bool = False) -> dict:
    out = dict(e)
    host = h["elements"].get(e.get("host") or "")
    if host is not None and host["kind"] == "wall" and "at" in e and not isinstance(e["at"], list):
        if not riding:
            c, d, _ = walls.at(host, e["at"])
            out["at"] = walls.nearest(host, (c[0] + dx, c[1] + dy))[1]
        return out
    for k in ("start", "end", "at"):
        if isinstance(e.get(k), (list, tuple)):
            out[k] = [round(e[k][0] + dx, 4), round(e[k][1] + dy, 4)]
    for k in ("outline", "path"):
        if e.get(k):
            out[k] = [[round(p[0] + dx, 4), round(p[1] + dy, 4), *p[2:]] for p in e[k]]
    if e.get("holes"):
        out["holes"] = [[[p[0] + dx, p[1] + dy] for p in r] for r in e["holes"]]
    if e.get("follow"):
        out["follow"] = [e["follow"][0] + dx, e["follow"][1] + dy]
    if e.get("mesh"):
        out["mesh"] = {"verts": [[v[0] + dx, v[1] + dy, v[2]] for v in e["mesh"]["verts"]], "tris": e["mesh"]["tris"]}
        out.pop("wrapped", None)
    if e.get("bars"):
        out["bars"] = [[[p[0] + dx, p[1] + dy, p[2]] for p in b] for b in e["bars"]]
    out.pop("grid", None)
    return out
