import math

import numpy as np

from app.site.tin import SiteError

NB = ((0, 1), (1, 0), (1, 1), (1, -1))


def curve_number(rain_mm: float, cn: float, ia: float = 0.2) -> float:
    if not 1.0 <= cn <= 100.0:
        raise SiteError("A curve number is from 1 to 100.")
    s = 25400.0 / cn - 254.0
    return (rain_mm - ia * s) ** 2 / (rain_mm + (1.0 - ia) * s) if rain_mm > ia * s else 0.0


def horton(intensity: float, minutes: float, f0: float, fc: float, k: float, steps: int = 2000) -> float:
    if f0 < fc or fc < 0 or k <= 0:
        raise SiteError("Horton infiltration starts at a rate no less than its final rate and decays with k above zero.")
    dt = minutes / 60.0 / steps
    te = took = 0.0
    cum = lambda t: fc * t + (f0 - fc) / k * (1.0 - math.exp(-k * t))
    for _ in range(steps):
        can = cum(te + dt) - cum(te)
        if can <= intensity * dt:
            took += can
            te += dt
            continue
        took += intensity * dt
        want = cum(te) + intensity * dt
        for _ in range(30):
            f = fc + (f0 - fc) * math.exp(-k * te)
            d = (want - cum(te)) / max(f, 1e-12)
            te += d
            if abs(d) < 1e-12:
                break
    return took


def excess(storm: dict) -> dict:
    minutes = float(storm.get("minutes") or 60.0)
    if minutes <= 0:
        raise SiteError("Give the storm a duration above zero minutes.")
    depth = storm.get("depth_mm")
    intensity = float(depth) / minutes * 60.0 if depth not in (None, "") else float(storm.get("intensity") or 0.0)
    if intensity <= 0:
        raise SiteError("Give the rainfall as an intensity in mm/h or a depth in mm.")
    P = intensity * minutes / 60.0
    m = str(storm.get("loss") or "none")
    if m == "none":
        Q = P
    elif m == "cn":
        Q = curve_number(P, float(storm.get("cn") or 80.0))
    elif m == "constant":
        Q = max(P - float(storm.get("initial_mm") or 0.0) - float(storm.get("rate") or 0.0) * minutes / 60.0, 0.0)
    elif m == "horton":
        Q = P - horton(intensity, minutes, float(storm.get("f0") or 75.0), float(storm.get("fc") or 10.0), float(storm.get("k") or 4.0))
    elif m == "coefficient":
        c = float(storm.get("c") if storm.get("c") is not None else 0.5)
        if not 0 <= c <= 1:
            raise SiteError("A runoff coefficient is from 0 to 1.")
        Q = c * P
    else:
        raise SiteError("Losses are none, cn, constant, horton or coefficient.")
    Q = min(max(Q, 0.0), P)
    return {"rain_mm": P, "runoff_mm": Q, "lost_mm": P - Q, "intensity": intensity, "minutes": minutes}


def basin(z: np.ndarray) -> dict:
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import breadth_first_order, minimum_spanning_tree

    ny, nx = z.shape
    N = ny * nx
    valid = ~np.isnan(z)
    if not valid.any():
        raise SiteError("The surface has no ground on that grid.")
    pad = np.zeros((ny + 2, nx + 2), bool)
    pad[1:-1, 1:-1] = valid
    full = np.ones_like(valid)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            full &= pad[1 + dy:ny + 1 + dy, 1 + dx:nx + 1 + dx]
    rim = valid & ~full
    ids = np.arange(N).reshape(ny, nx)
    zf = np.where(valid, z, 0.0)
    lo = float(zf[valid].min())
    I, J, W = [ids[rim]], [np.full(int(rim.sum()), N)], [zf[rim] - lo + 1.0]
    for dy, dx in NB:
        a = (slice(0, ny - dy), slice(max(-dx, 0), nx - max(dx, 0)))
        b = (slice(dy, ny), slice(max(dx, 0), nx - max(-dx, 0)))
        ok = valid[a] & valid[b]
        I.append(ids[a][ok])
        J.append(ids[b][ok])
        W.append(np.maximum(zf[a], zf[b])[ok] - lo + 1.0)
    g = coo_matrix((np.concatenate(W), (np.concatenate(I), np.concatenate(J))), shape=(N + 1, N + 1)).tocsr()
    order, pred = breadth_first_order(minimum_spanning_tree(g), N, directed=False)
    zl, pl = zf.ravel().tolist() + [-math.inf], pred.tolist()
    fl = [math.inf] * (N + 1)
    dl = [0] * (N + 1)
    fl[N] = -math.inf
    for v in order[1:].tolist():
        p = pl[v]
        a, b = zl[v], fl[p]
        fl[v] = a if a > b else b
        dl[v] = dl[p] + 1
    filled = np.array(fl[:N]).reshape(ny, nx)
    best, at = np.zeros((ny, nx)), np.full((ny, nx), -1, np.int64)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            if not (dy or dx):
                continue
            a = (slice(max(-dy, 0), ny - max(dy, 0)), slice(max(-dx, 0), nx - max(dx, 0)))
            b = (slice(max(dy, 0), ny - max(-dy, 0)), slice(max(dx, 0), nx - max(-dx, 0)))
            with np.errstate(invalid="ignore"):
                s = np.where(valid[a] & valid[b], (filled[a] - filled[b]) / math.hypot(dy, dx), 0.0)
            up = s > best[a] + 1e-9
            best[a] = np.where(up, s, best[a])
            at[a] = np.where(up, ids[b], at[a])
    pr = pred[:N].reshape(ny, nx)
    down = np.where(at >= 0, at, np.where(valid & (pr >= 0) & (pr < N), pr, -1))
    depth = np.array(dl[:N])
    seq = np.lexsort((-depth, -np.where(valid.ravel(), filled.ravel(), -np.inf)))[:int(valid.sum())]
    return {"filled": filled, "down": down.ravel(), "seq": seq, "valid": valid}


def report(lo, z: np.ndarray, W: dict, cell: float, pond: float, storm: dict | None) -> dict:
    from scipy.ndimage import label

    ny, nx = z.shape
    valid, filled = W["valid"], W["filled"]
    depth = np.where(valid, np.where(valid, filled, 0.0) - np.where(valid, z, 0.0), 0.0)
    lab, n = label(depth > 1e-6, structure=np.ones((3, 3)))
    lf = lab.ravel()
    cap = np.bincount(lf, weights=depth.ravel(), minlength=n + 1) * cell * cell / 1e9
    cap[0] = 0.0
    ex = excess(storm) if storm else None
    each = (ex["runoff_mm"] if ex else 1.0) * cell * cell / 1e9
    vol = np.where(valid.ravel(), each, 0.0).tolist()
    cells = [1] * (ny * nx)
    run = [0.0] * (ny * nx)
    top = np.where(valid, z, 0.0).ravel().tolist()
    room, dl, ll = cap.tolist(), W["down"].tolist(), lf.tolist()
    ends = []
    diag = cell * math.sqrt(2.0)
    for v in W["seq"].tolist():
        d = dl[v]
        k = ll[v]
        q = vol[v]
        if ex and k and (d < 0 or ll[d] != k):
            keep = q if q < room[k] else room[k]
            room[k] -= keep
            q -= keep
            vol[v] = q
        if d < 0:
            ends.append(v)
            continue
        vol[d] += q
        cells[d] += cells[v]
        r = run[v] + (cell if abs(d - v) in (1, nx) else diag)
        if r > run[d]:
            run[d], top[d] = r, top[v]
    acc = np.array(cells)
    if ex:
        room = np.array(room)
        stored = cap - room
        got = np.zeros_like(depth)
        order = np.argsort(lf, kind="stable")
        starts = np.searchsorted(lf[order], np.arange(1, n + 2))
        zr, dr, gr = z.ravel(), depth.ravel(), got.ravel()
        for k in range(1, n + 1):
            i = order[starts[k - 1]:starts[k]]
            if room[k] <= 1e-9 * max(cap[k], 1.0):
                gr[i] = dr[i]
                continue
            want = stored[k] * 1e9 / (cell * cell)
            if want <= 0:
                continue
            s = np.sort(zr[i])
            need = np.arange(1, len(s) + 1) * s - np.cumsum(s)
            m = int(np.searchsorted(need, want, side="right"))
            level = (want + s[:m].sum()) / m
            gr[i] = np.maximum(level - zr[i], 0.0)
        depth = gr.reshape(ny, nx)
    show = depth > pond
    py, px = np.nonzero(show)
    ponds = np.c_[lo[0] + px * cell, lo[1] + py * cell, depth[show]].tolist()
    thr = max(8.0, 0.002 * valid.sum())
    v = np.nonzero((acc >= thr) & (W["down"] >= 0) & valid.ravel())[0]
    d = W["down"][v]
    zf = z.ravel()
    at = lambda i: np.c_[lo[0] + (i % nx) * cell, lo[1] + (i // nx) * cell, zf[i]]
    out = {"cell": cell, "ponds": ponds[:20000], "pond_volume_m3": round(float(depth[show].sum()) * cell * cell / 1e9, 3), "paths": np.stack([at(v), at(d)], axis=1)[:20000].tolist() if len(v) else []}
    if not ex:
        return out
    ends.sort(key=lambda i: -vol[i])
    from app.site.drainage import kirpich

    rows = []
    for i in ends[:8]:
        area = float(acc[i]) * cell * cell / 1e10
        L = run[i] / 1000.0
        tc = kirpich(L, max((top[i] - float(zf[i])) / max(run[i], 1.0), 1e-4)) if L > 0 else 0.0
        c = ex["runoff_mm"] / ex["rain_mm"] * min(vol[i] / max(float(acc[i]) * each, 1e-12), 1.0)
        rows.append({"at": [float(lo[0] + (i % nx) * cell), float(lo[1] + (i // nx) * cell)], "area_ha": round(area, 3), "volume_m3": round(vol[i], 2), "flow_length_m": round(L, 1), "tc_min": round(tc, 1),
                     "peak_l_s": round(c * ex["intensity"] * area / 360.0 * min(ex["minutes"] / tc, 1.0) * 1000.0 if tc > 0 else c * ex["intensity"] * area / 0.36, 1)})
    total = float(valid.sum()) * each
    left = sum(vol[i] for i in ends)
    return {**out, "storm": {k: round(v, 3) for k, v in ex.items()}, "runoff_m3": round(total, 2), "ponded_m3": round(float(stored.sum()), 2), "leaves_m3": round(left, 2), "outlets": rows}
