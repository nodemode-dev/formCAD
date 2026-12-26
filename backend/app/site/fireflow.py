"""What a pressure network can still give at its nodes in a fire, while a least pressure is kept."""
from app.site import pressure as W
from app.site.tin import SiteError

MOST = 2.0


def _with(net: dict, factor: float, at: str = "", extra: float = 0.0) -> dict:
    nodes = {k: {**n, "demand_l_s": n["demand_l_s"] * factor + (extra * 1000.0 if k == at else 0.0)} if n["kind"] == "junction" else n for k, n in net["nodes"].items()}
    return {**net, "nodes": nodes}


def fire(net: dict, raw: dict) -> dict:
    """The greatest draw at each junction that leaves residual_m there and elsewhere_m at every other junction."""
    keep = float(raw.get("residual_m") if raw.get("residual_m") not in (None, "") else 14.06)
    others = raw.get("elsewhere_m")
    others = None if others in (None, "") else float(others)
    need = float(raw.get("need_l_s") or 0.0) / 1000.0
    factor = float(raw.get("factor") or 1.0)
    top = float(raw.get("most_l_s") or MOST * 1000.0) / 1000.0
    if keep < 0 or need < 0 or factor < 0 or top <= 0:
        raise SiteError("Pressures, flows and the demand factor are zero or more.")
    nodes = net["nodes"]
    picked = [k for k in (raw.get("nodes") or nodes) if nodes.get(k, {}).get("kind") == "junction"]
    if not picked:
        raise SiteError("The network has no junctions to draw water from.")
    if len(picked) > 2000:
        raise SiteError("Pick at most 2,000 junctions for one run.")
    base = W.solve(net, factor=factor)
    z = {k: n["z"] / 1000.0 for k, n in nodes.items()}
    wet = [k for k, n in nodes.items() if n["kind"] == "junction" and k in base["heads"]]
    rows = []
    for k in picked:
        still = base["heads"].get(k)
        if still is None:
            rows.append({"id": k, "name": nodes[k]["name"], "static_m": None, "available_l_s": 0.0, "limit": k, "enough": need <= 0})
            continue
        last = {"flows": base["flows"]}

        def spare(q, k=k, last=last):
            """The smallest margin over the kept pressures at a draw of q, and the node where it is."""
            try:
                r = W.solve(_with(net, factor, k, q), start=last["flows"])
            except SiteError:
                return -1e6, k
            last["flows"] = r["flows"]
            gaps = [(r["heads"][k] - z[k] - keep, k)]
            if others is not None:
                gaps += [(r["heads"][o] - z[o] - others, o) for o in wet if o != k and base["heads"][o] - z[o] > others]
            return min(gaps)

        lo, (a, who) = 0.0, spare(0.0)
        if a <= 0:
            rows.append({"id": k, "name": nodes[k]["name"], "static_m": round(still - z[k], 2), "available_l_s": 0.0, "limit": who, "enough": need <= 0})
            continue
        hi = max(need, 0.02)
        b, who = spare(hi)
        while b > 0 and hi < top:
            lo, a = hi, b
            hi = min(hi * 2.5, top)
            b, who = spare(hi)
        if b > 0:
            rows.append({"id": k, "name": nodes[k]["name"], "static_m": round(still - z[k], 2), "available_l_s": round(hi * 1000.0, 2), "limit": "", "enough": True, "more": True})
            continue
        for i in range(60):
            q = lo + (hi - lo) * (a / (a - b) if i % 3 and b > -1e5 else 0.5)
            m, w = spare(q)
            if m > 0:
                lo, a = q, m
            else:
                hi, b, who = q, m, w
            if hi - lo < 1e-6 or abs(m) < 1e-5:
                break
        q = lo if a < -b else hi
        rows.append({"id": k, "name": nodes[k]["name"], "static_m": round(still - z[k], 2), "available_l_s": round(q * 1000.0, 2), "limit": who, "enough": q >= need - 1e-6})
    rows.sort(key=lambda r: r["available_l_s"])
    return {"nodes": rows, "residual_m": keep, "elsewhere_m": others, "need_l_s": need * 1000.0, "factor": factor, "short": [r["id"] for r in rows if not r["enough"]]}


def hydrant(raw: dict) -> dict:
    """Flow at a kept pressure from a hydrant test: static, residual and flow read in the field."""
    s, r, q = (float(raw.get(k) or 0.0) for k in ("static_m", "residual_m", "flow_l_s"))
    keep = float(raw.get("keep_m") if raw.get("keep_m") not in (None, "") else 14.06)
    if not s > r > 0 or q <= 0 or keep < 0 or keep >= s:
        raise SiteError("A hydrant test has a static pressure above the residual one, a flow above zero, and keeps less than the static pressure.")
    return {"available_l_s": round(q * ((s - keep) / (s - r)) ** 0.54, 2), "keep_m": keep}
