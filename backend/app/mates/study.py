import math
import time

import numpy as np

from app.assembly import xform
from app.mates import interf, ops
from app.mates import store as S

MAX_STEPS = 2000
MAX_DRIVERS = 12


def _curve(drv: dict, duration: float):
    keys = drv.get("keys")
    if keys:
        pts = sorted((float(t), float(v)) for t, v in keys)
        if len(pts) < 1 or pts[0][0] < 0 or pts[-1][0] > duration + 1e-9:
            raise S.MateRefused("Key times run from 0 to the study's duration.")
        ts = [p[0] for p in pts]
        vs = [p[1] for p in pts]
        return lambda t: float(np.interp(t, ts, vs))
    if drv.get("speed") is not None:
        v0, sp = float(drv.get("from", 0.0)), float(drv["speed"])
        return lambda t: v0 + sp * t
    if drv.get("start") is not None and drv.get("end") is not None:
        a, b = float(drv["start"]), float(drv["end"])
        return lambda t: a + (b - a) * (t / duration if duration > 0 else 1.0)
    raise S.MateRefused("A driver gives keys [[time, value], ...], a speed with a starting value, or a start and end.")


def run(doc, drivers: list, duration: float = 1.0, steps: int = 50, track: list | None = None, interference: bool = False, clearance=None, ignore=None, commit: bool = False) -> dict:
    d = doc.drawing
    if not drivers or len(drivers) > MAX_DRIVERS:
        raise S.MateRefused("A study drives 1 to %d mates." % MAX_DRIVERS)
    if not 0 < float(duration) <= 1e5 or not 1 <= int(steps) <= MAX_STEPS:
        raise S.MateRefused("A study lasts a positive time in up to %d steps." % MAX_STEPS)
    duration, steps = float(duration), int(steps)
    model = ops.Model(d)
    drv = []
    for raw in drivers:
        rec = S.get(d, raw.get("mate"))
        if rec is None:
            raise S.MateRefused("There is no mate %s." % raw.get("mate"))
        m = model.by_id(rec["id"])
        if m.kind not in ("distance", "angle"):
            raise S.MateRefused("Only distance and angle mates drive a study; %s is a %s mate." % (rec["name"], m.kind))
        if m.suppressed:
            raise S.MateRefused("%s is suppressed." % rec["name"])
        drv.append((m, rec, _curve(raw, duration)))
    t0 = time.perf_counter()
    snap = model.net.snapshot()
    states = {m.id: dict(m.opt.get("state", {})) for m, _, _ in drv}
    times = [duration * i / steps for i in range(steps + 1)]
    last = {}
    for m, rec, f in drv:
        last[m.id] = float(rec["value"] if rec["value"] is not None else f(0.0))

    def set_all(vals):
        for m, _, _ in drv:
            v = vals[m.id]
            m.value = math.radians(v) if m.kind == "angle" else v
    lead = model.net.solve()
    if not lead.ok:
        model.net.restore(snap)
        raise S.MateRefused("The assembly does not solve before the study starts.")
    frames = []
    ok, message = True, ""
    for t in times:
        target = {m.id: f(t) for m, _, f in drv}
        n = 1
        for m, _, _ in drv:
            step = ops.STEP_DEG if m.kind == "angle" else 0.04 * model.L
            n = max(n, int(math.ceil(abs(target[m.id] - last[m.id]) / step - 1e-9)))
        good = model.net.snapshot()
        failed = False
        for k in range(1, n + 1):
            set_all({mid: last[mid] + (target[mid] - last[mid]) * k / n for mid in target})
            rep = model.net.solve(retries=1)
            if not rep.ok:
                failed = True
                break
        if failed:
            model.net.restore(good)
            ok = False
            message = "The mechanism locks at %.4g s; the study stops there." % t
            break
        last = dict(target)
        frames.append({"t": t, "values": dict(target), "poses": ops.poses_of(model)})
    result = {"ok": ok, "message": message, "times": [f["t"] for f in frames], "drivers": {str(rec["id"]): [f["values"][m.id] for f in frames] for m, rec, _ in drv},
              "names": {str(rec["id"]): rec["name"] for _, rec, _ in drv}, "steps": len(frames)}
    result["tracks"] = [_track(frames, tr) for tr in (track or [])]
    if interference:
        rows = []
        for f in frames[:: max(1, len(frames) // 60)]:
            res = interf.check(doc, clearance=clearance, poses=f["poses"], ignore=ignore)
            rows.append({"t": f["t"], "count": res["count"], "pairs": [[r["a"], r["b"]] for r in res["interferences"]][:10], "worst_volume": max([r["volume"] for r in res["interferences"]], default=0.0)})
        hits = [r for r in rows if r["count"]]
        result["interference"] = {"checked": len(rows), "frames_with_interference": len(hits), "first_at": hits[0]["t"] if hits else None, "rows": rows}
    result["poses"] = [{"t": f["t"], "poses": f["poses"]} for f in frames[:: max(1, len(frames) // 200)]]
    if commit and frames:
        for m, rec, _ in drv:
            rec2 = dict(model.recs[m.id])
            rec2["value"] = frames[-1]["values"][m.id]
            model.recs[m.id] = rec2
            model.save_mate(m)
        model.write(model.changed(snap))
        model.save_states()
    else:
        model.net.restore(snap)
        for m, _, _ in drv:
            m.opt["state"] = states[m.id]
    result["ms"] = (time.perf_counter() - t0) * 1000.0
    return result


def _track(frames: list, tr: dict) -> dict:
    cid = tr.get("component")
    p = np.array([float(v) for v in (tr.get("point") or [0.0, 0.0, 0.0])][:3] + [1.0])
    pos = []
    for f in frames:
        if cid not in f["poses"]:
            raise S.MateRefused("There is no component %s to track." % cid)
        M = xform.as_matrix(f["poses"][cid])
        pos.append((M @ p)[:3])
    P = np.asarray(pos)
    t = np.asarray([f["t"] for f in frames])
    if len(P) >= 3:
        V = np.gradient(P, t, axis=0)
        A = np.gradient(V, t, axis=0)
    else:
        V = np.zeros_like(P)
        A = np.zeros_like(P)
    sp = np.linalg.norm(V, axis=1)
    ac = np.linalg.norm(A, axis=1)
    travel = float(np.sum(np.linalg.norm(np.diff(P, axis=0), axis=1))) if len(P) > 1 else 0.0
    return {"component": cid, "point": [float(v) for v in p[:3]], "positions": P.round(6).tolist(), "speed": sp.round(6).tolist(), "acceleration": ac.round(6).tolist(),
            "max_speed": float(sp.max()) if len(sp) else 0.0, "max_acceleration": float(ac.max()) if len(ac) else 0.0, "travel": travel}


def to_csv(res: dict) -> str:
    heads = ["time"] + ["%s (%s)" % (res["names"][k], k) for k in res["drivers"]]
    for tr in res["tracks"]:
        heads += ["%s x" % tr["component"], "%s y" % tr["component"], "%s z" % tr["component"], "%s speed" % tr["component"], "%s acceleration" % tr["component"]]
    lines = [",".join('"%s"' % h.replace('"', "'") for h in heads)]
    for i, t in enumerate(res["times"]):
        row = ["%.6g" % t] + ["%.6g" % res["drivers"][k][i] for k in res["drivers"]]
        for tr in res["tracks"]:
            row += ["%.6g" % v for v in tr["positions"][i]] + ["%.6g" % tr["speed"][i], "%.6g" % tr["acceleration"][i]]
        lines.append(",".join(row))
    return "\n".join(lines) + "\n"
