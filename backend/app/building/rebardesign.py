import math

from app.building import model as M
from app.building import rebar as RB

AREA = lambda d, n: n * math.pi * d * d / 4.0


def results(S: dict) -> list:
    """The combinations that were solved, or the load cases when there are none."""
    raw = (S.get("results") or {}).get("raw") or {}
    got = [c["id"] for c in S.get("combos") or [] if c["id"] in raw] or [c["id"] for c in S.get("cases") or [] if c["id"] in raw]
    if not got:
        raise RB.RebarError("Solve the structure first; the bars come from its member design.")
    return got


def _worst(rows: list) -> dict:
    """One cage that holds what every part of the member and every load needs."""
    cages = [(r["reinforcement"] if "reinforcement" in r else r["column"]) for r in rows]
    out = dict(cages[0]["cage"])
    for c in cages[1:]:
        g = c["cage"]
        out.update({k: max(out[k], g[k]) for k in ("bottom", "top", "count") if k in out})
        out["spacing"] = min(out["spacing"], g["spacing"])
    if "bottom" in out:
        out["layers"] = {face: max((c["layers"][face] for c in cages), key=sum) for face in ("bottom", "top")}
        out["need"] = {face: max(float(c["%s_mm2" % face]) for c in cages) for face in ("bottom", "top")}
        out["need"]["links"] = max(float(c["links_mm2_per_m"]) for c in cages)
    else:
        out["need"] = {"bars": max(float(c["required_min_mm2"]) for c in cages)}
    return out


def place(h: dict, S: dict, ids: list | None = None, rid: str = "") -> dict:
    from app.structure import design

    rows: dict = {}
    for r in [rid] if rid else results(S):
        for m in design.run(h, S, r)["members"]:
            if m.get("material") == "concrete":
                rows.setdefault(m["parent"], []).append(m)
    want = [str(i) for i in ids or []]
    for i in want:
        if i not in rows:
            raise RB.RebarError("%s has no concrete design; solve it as a concrete beam or column first." % M.get(h, i)["id"])
    if not rows:
        raise RB.RebarError("No concrete beam or column was designed.")
    done, skipped = [], []
    above = {s["lower"] for s in RB._stacks(h)}
    for eid in want or sorted(rows):
        host = h["elements"][eid]
        c = _worst(rows[eid])
        failing = sorted({k["name"] for r in rows[eid] for k in r["checks"] if k["ratio"] > 1.0})
        o = {"cover": c["cover"], "link_d": c["link"], "spacing": c["spacing"], "legs": c["legs"]}
        note = []
        try:
            if host["profile"].get("t"):
                raise RB.RebarError("Bars are not placed in hollow members.")
            if "bottom" in c:
                made = RB.beam_cage(h, host, {**o, "bottom": c["bottom"], "top": c["top"], "bottom_d": c["bar"], "top_d": c["bar"], "layers": c["layers"], "pitch": c["pitch"]})
                row = {"bottom": c["bottom"], "top": c["top"], "bottom_mm2": round(AREA(c["bar"], c["bottom"])), "top_mm2": round(AREA(c["bar"], c["top"])),
                       "links_mm2_per_m": round(AREA(c["link"], 2 * ((c["legs"] + 1) // 2)) * 1000.0 / c["spacing"])}
            else:
                if c["legs"] > 2:
                    note.append("Only the outer link is placed; the design counts %d legs." % c["legs"])
                made = RB.column_cage(h, host, {**o, "bar_d": c["bar"], "count": c["count"], "bars": c["count"], "starters": eid in above})
                row = {"bars": c["count"], "bars_mm2": round(AREA(c["bar"], c["count"]))}
        except (RB.RebarError, ValueError) as err:
            skipped.append({"member": eid, "reason": str(err)})
            continue
        done.append({"member": eid, "sets": [e["id"] for e in made], "bar": c["bar"], "link": c["link"], "spacing": c["spacing"], "need": {k: round(v) for k, v in c["need"].items()}, "failing": failing, "notes": note, **row})
    if not done and skipped:
        raise RB.RebarError("%s: %s" % (skipped[0]["member"], skipped[0]["reason"]))
    return {"placed": done, "skipped": skipped}
