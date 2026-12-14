import math

import numpy as np

from app.pmi import store

MAX_CONTRIBUTORS = 200
MAX_SAMPLES = 1_000_000
DISTS = ("normal", "uniform", "triangular")


def _num(v, what):
    try:
        x = float(v)
    except (TypeError, ValueError):
        raise store.PmiError("%s must be a number." % what)
    if not math.isfinite(x):
        raise store.PmiError("%s must be finite." % what)
    return x


def contributors(d, raw: list) -> list:
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CONTRIBUTORS:
        raise store.PmiError("A stack-up has 1 to %d contributors." % MAX_CONTRIBUTORS)
    out = []
    for i, c in enumerate(raw, 1):
        if not isinstance(c, dict):
            raise store.PmiError("Each contributor is an object.")
        name = str(c.get("name") or "")[:60]
        if c.get("pmi"):
            rec = store.need(d, str(c["pmi"]))
            if rec["type"] != "dimension":
                raise store.PmiError("%s is not a dimension." % rec["id"])
            if rec["value"] is None and c.get("nominal") is None:
                from app.pmi import geo

                rec = {**rec, "value": geo.kernel_measure(d, store.body_of(d, rec["body"]), rec["dtype"], rec["refs"], rec["refs2"])["value"]}
            nominal = _num(c.get("nominal", rec["value"]), "The nominal")
            plus, minus = rec["plus"], rec["minus"]
            name = name or rec["id"]
        else:
            nominal = _num(c.get("nominal"), "The nominal of contributor %d" % i)
            plus = _num(c.get("plus", 0.0), "The plus tolerance")
            minus = _num(c.get("minus", 0.0), "The minus tolerance")
        if plus < 0 or minus < 0:
            raise store.PmiError("Tolerances are given as positive plus and minus amounts.")
        sense = int(c.get("direction", 1))
        if sense not in (1, -1):
            raise store.PmiError("A contributor's direction is 1 or -1.")
        dist = str(c.get("dist") or "normal")
        if dist not in DISTS:
            raise store.PmiError("A distribution is normal, uniform or triangular.")
        sigmas = _num(c.get("sigmas", 3.0), "The sigma count")
        if not 1.0 <= sigmas <= 6.0:
            raise store.PmiError("A tolerance spans 1 to 6 standard deviations.")
        out.append({"name": name or "C%d" % i, "nominal": nominal, "plus": plus, "minus": minus, "direction": sense, "dist": dist, "sigmas": sigmas})
    return out


def analyse(cs: list, lower=None, upper=None, samples: int = 100000, seed: int = 1) -> dict:
    if not 0 <= int(samples) <= MAX_SAMPLES:
        raise store.PmiError("Monte Carlo takes 0 to %d samples." % MAX_SAMPLES)
    nominal = sum(c["direction"] * c["nominal"] for c in cs)
    mid = sum(c["direction"] * (c["nominal"] + (c["plus"] - c["minus"]) / 2.0) for c in cs)
    half = [(c["plus"] + c["minus"]) / 2.0 for c in cs]
    wc = sum(half)
    rss = math.sqrt(sum(t * t for t in half))
    tot = sum(t * t for t in half) or 1.0
    rows = []
    for c, t in zip(cs, half):
        lo = c["nominal"] - c["minus"]
        hi = c["nominal"] + c["plus"]
        rows.append({"name": c["name"], "nominal": c["nominal"], "plus": c["plus"], "minus": c["minus"], "direction": c["direction"], "min": lo, "max": hi,
                     "worst_case_percent": round(100.0 * t / wc, 3) if wc else 0.0, "rss_percent": round(100.0 * t * t / tot, 3)})
    out = {"nominal": nominal, "mean": mid, "worst_case": {"min": mid - wc, "max": mid + wc, "range": 2.0 * wc}, "rss": {"min": mid - rss, "max": mid + rss, "range": 2.0 * rss}, "contributors": rows}
    if lower is not None and upper is not None and lower >= upper:
        raise store.PmiError("The lower limit must be below the upper limit.")
    if lower is not None or upper is not None:
        out["spec"] = {"lower": lower, "upper": upper, "worst_case_ok": (lower is None or mid - wc >= lower) and (upper is None or mid + wc <= upper),
                       "rss_ok": (lower is None or mid - rss >= lower) and (upper is None or mid + rss <= upper)}
    if samples:
        rng = np.random.default_rng(int(seed))
        total = np.zeros(int(samples))
        for c in cs:
            lo, hi = c["nominal"] - c["minus"], c["nominal"] + c["plus"]
            centre, t = (lo + hi) / 2.0, (hi - lo) / 2.0
            if c["dist"] == "normal":
                x = rng.normal(centre, t / c["sigmas"] if t > 0 else 0.0, int(samples)) if t > 0 else np.full(int(samples), centre)
            elif c["dist"] == "uniform":
                x = rng.uniform(lo, hi, int(samples)) if t > 0 else np.full(int(samples), centre)
            else:
                x = rng.triangular(lo, centre, hi, int(samples)) if t > 0 else np.full(int(samples), centre)
            total += c["direction"] * x
        mc = {"samples": int(samples), "mean": float(total.mean()), "std": float(total.std(ddof=1)) if samples > 1 else 0.0, "min": float(total.min()), "max": float(total.max()),
              "p0_135": float(np.percentile(total, 0.135)), "p99_865": float(np.percentile(total, 99.865))}
        if lower is not None or upper is not None:
            bad = np.zeros(int(samples), bool)
            if lower is not None:
                bad |= total < lower
            if upper is not None:
                bad |= total > upper
            mc["out_of_spec_percent"] = float(100.0 * bad.mean())
            mc["ppm"] = float(1e6 * bad.mean())
        out["monte_carlo"] = mc
    return out


def saved(d) -> dict:
    return dict(store.header(d).get("stackups") or {})


def save(d, name: str, spec: dict) -> dict:
    name = str(name or "").strip()[:60]
    if not name:
        raise store.PmiError("Give the stack-up a name.")
    h = store.header(d)
    st = dict(h.get("stackups") or {})
    if name not in st and len(st) >= 100:
        raise store.PmiError("A part keeps up to 100 stack-ups.")
    st[name] = spec
    h["stackups"] = st
    store.save(d, h)
    return {"name": name}
