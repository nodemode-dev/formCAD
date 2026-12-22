import numpy as np

AXES = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))
CELLS = 1400
FEWEST = 24
EDGE = 0.04
SLACK = 0.02


def gather(rows, mmu) -> dict:
    from app.solid import scene

    out: dict = {}
    parsed: dict = {}
    for r in rows:
        if r["raw"] is None:
            continue
        got = parsed.get(id(r["raw"]))
        if got is None:
            m = scene.parse(r["raw"])
            got = parsed[id(r["raw"])] = (m["pos"].astype(float), m["idx"].reshape(-1, 3))
        w = r["world"]
        pos = ((got[0] + np.asarray(r["body"].offset, dtype=float) * r["lp"].mm_per_unit) / mmu) @ w[:3, :3].T + w[:3, 3]
        top = r["inst"].path[0].split("#")[0].split("/")[0]
        out.setdefault(top, []).append(pos[got[1]])
    return {k: np.concatenate(v) for k, v in out.items()}


def small_first(tri2, step, shape):
    lo = np.floor(tri2.min(axis=1) / step - 0.5).astype(int) + 1
    hi = np.floor(tri2.max(axis=1) / step - 0.5).astype(int)
    lo = np.maximum(lo, 0)
    hi = np.minimum(hi, np.array(shape) - 1)
    size = hi - lo + 1
    keep = np.all(size > 0, axis=1)
    return lo, size, keep


def heights(tri, u, v, w, origin, step, shape) -> tuple:
    low = np.full(shape[0] * shape[1], np.inf)
    top = np.full(shape[0] * shape[1], -np.inf)
    flat = np.stack([tri @ u - origin[0], tri @ v - origin[1]], axis=2)
    h = tri @ w
    lo, size, keep = small_first(flat, step, shape)
    a, b, c = flat[:, 0], flat[:, 1], flat[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    keep &= np.abs(area) > 1e-12
    span = np.ceil(np.log2(np.where(keep[:, None], np.maximum(size, 1), 1))).astype(int)
    for ex, ey in np.unique(span[keep], axis=0):
        pick = np.nonzero(keep & (span[:, 0] == ex) & (span[:, 1] == ey))[0]
        gx, gy = np.meshgrid(np.arange(2**ex), np.arange(2**ey), indexing="ij")
        gx, gy = gx.ravel(), gy.ravel()
        for part in np.array_split(pick, max(1, int(np.ceil(pick.size * gx.size / 4e6)))):
            ix = lo[part, 0][:, None] + gx
            iy = lo[part, 1][:, None] + gy
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            A, B, C, D = a[part][:, :, None], b[part][:, :, None], c[part][:, :, None], area[part][:, None]
            wb = ((x - A[:, 0]) * (C[:, 1] - A[:, 1]) - (y - A[:, 1]) * (C[:, 0] - A[:, 0])) / D
            wc = ((B[:, 0] - A[:, 0]) * (y - A[:, 1]) - (B[:, 1] - A[:, 1]) * (x - A[:, 0])) / D
            hit = (wb >= -1e-9) & (wc >= -1e-9) & (wb + wc <= 1 + 1e-9) & (ix < shape[0]) & (iy < shape[1])
            z = h[part, 0][:, None] + wb * (h[part, 1] - h[part, 0])[:, None] + wc * (h[part, 2] - h[part, 0])[:, None]
            at = (ix * shape[1] + iy)[hit]
            np.minimum.at(low, at, z[hit])
            np.maximum.at(top, at, z[hit])
    return low.reshape(shape), top.reshape(shape)


def solid(mask, least) -> bool:
    return int(np.count_nonzero(mask)) > max(2, EDGE * least)


def table(meshes: dict, dirs=AXES) -> dict:
    keys = list(meshes)
    out = {k: [{"dir": list(d), "blockers": []} for d in dirs] for k in keys}
    if not keys:
        return out
    lo = np.array([meshes[k].reshape(-1, 3).min(axis=0) for k in keys])
    hi = np.array([meshes[k].reshape(-1, 3).max(axis=0) for k in keys])
    size = float(np.max(hi.max(axis=0) - lo.min(axis=0)))
    least = float(np.min(np.max(hi - lo, axis=1)))
    step = max(size / CELLS, min(size / 200.0, least / FEWEST))
    slack = max(SLACK * step, 1e-6 * size)
    seen = {}
    for di, d in enumerate(dirs):
        d = np.asarray(d, dtype=float)
        axis = int(np.argmax(np.abs(d)))
        if axis not in seen:
            u, v, w = np.eye(3)[(axis + 1) % 3], np.eye(3)[(axis + 2) % 3], np.eye(3)[axis]
            pu, pv = lo @ u, lo @ v
            base = np.stack([np.floor(pu / step) * step, np.floor(pv / step) * step], axis=1)
            maps = []
            for i, k in enumerate(keys):
                shape = (int(np.ceil((hi[i] @ u - base[i, 0]) / step)) + 1, int(np.ceil((hi[i] @ v - base[i, 1]) / step)) + 1)
                maps.append(heights(meshes[k], u, v, w, base[i], step, shape))
            cell = np.round(base / step).astype(int)
            seen[axis] = (maps, cell, np.array([m[0].shape for m in maps]), [int(np.count_nonzero(np.isfinite(m[0]))) for m in maps])
        maps, cell, shapes, area = seen[axis]
        up = d[axis] > 0
        ends = cell + shapes
        for i, k in enumerate(keys):
            ni = shapes[i]
            ahead = hi[:, axis] > lo[i][axis] + slack if up else lo[:, axis] < hi[i][axis] - slack
            ahead &= np.all(cell < ends[i], axis=1) & np.all(ends > cell[i], axis=1)
            ahead[i] = False
            for j in np.nonzero(ahead)[0]:
                o, nj = keys[j], shapes[j]
                a, b = np.maximum(cell[i], cell[j]), np.minimum(cell[i] + ni, cell[j] + nj)
                si = tuple(slice(a[q] - cell[i][q], b[q] - cell[i][q]) for q in (0, 1))
                sj = tuple(slice(a[q] - cell[j][q], b[q] - cell[j][q]) for q in (0, 1))
                if up:
                    mask = maps[j][1][sj] > maps[i][0][si] + slack
                else:
                    mask = maps[j][0][sj] < maps[i][1][si] - slack
                if solid(mask, min(area[i], area[j])):
                    out[k][di]["blockers"].append(o)
    return out
