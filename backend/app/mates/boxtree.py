import numpy as np

LEAF = 4


class BoxTree:
    def __init__(self, lo, hi, leaf: int = LEAF):
        self.lo = np.asarray(lo, dtype=float).reshape(-1, 3)
        self.hi = np.asarray(hi, dtype=float).reshape(-1, 3)
        n = self.lo.shape[0]
        self.order = np.arange(n)
        self.nlo, self.nhi, self.kids, self.span = [], [], [], []
        if n:
            mid = 0.5 * (self.lo + self.hi)
            todo = [(0, n, -1, 0)]
            while todo:
                a, b, parent, side = todo.pop()
                ids = self.order[a:b]
                me = len(self.nlo)
                lo_, hi_ = self.lo[ids].min(axis=0), self.hi[ids].max(axis=0)
                self.nlo.append(lo_)
                self.nhi.append(hi_)
                self.kids.append([-1, -1])
                self.span.append((a, b))
                if parent >= 0:
                    self.kids[parent][side] = me
                if b - a <= leaf:
                    continue
                c = mid[ids]
                axis = int(np.argmax(c.max(axis=0) - c.min(axis=0)))
                half = (b - a) // 2
                self.order[a:b] = ids[np.argpartition(c[:, axis], half)]
                todo.append((a, a + half, me, 0))
                todo.append((a + half, b, me, 1))
        self.nlo = np.array(self.nlo).reshape(-1, 3)
        self.nhi = np.array(self.nhi).reshape(-1, 3)
        self.kids = np.array(self.kids, dtype=int).reshape(-1, 2)
        self.tests = 0

    def pairs(self, pad: float = 0.0) -> np.ndarray:
        out = []
        if not len(self.span):
            return np.zeros((0, 2), dtype=int)
        front = np.array([[0, 0]])
        while front.size:
            a, b = front[:, 0], front[:, 1]
            self.tests += len(front)
            meet = np.all(self.nlo[a] <= self.nhi[b] + pad, axis=1) & np.all(self.nlo[b] <= self.nhi[a] + pad, axis=1)
            front = front[meet]
            if not front.size:
                break
            a, b = front[:, 0], front[:, 1]
            la, lb = self.kids[a, 0] < 0, self.kids[b, 0] < 0
            for x, y in front[la & lb]:
                (a0, a1), (b0, b1) = self.span[x], self.span[y]
                ia, ib = self.order[a0:a1], self.order[b0:b1]
                self.tests += len(ia) * len(ib)
                hit = np.all(self.lo[ia][:, None] <= self.hi[ib][None] + pad, axis=2) & np.all(self.lo[ib][None] <= self.hi[ia][:, None] + pad, axis=2)
                p, q = np.nonzero(hit)
                got = np.stack([ia[p], ib[q]], axis=1)
                if x == y:
                    got = got[got[:, 0] < got[:, 1]]
                out.append(got)
            go = front[~(la & lb)]
            if not go.size:
                break
            a, b = go[:, 0], go[:, 1]
            same = a == b
            nxt = [np.stack([self.kids[a[same], 0], self.kids[a[same], 0]], 1), np.stack([self.kids[a[same], 1], self.kids[a[same], 1]], 1), np.stack([self.kids[a[same], 0], self.kids[a[same], 1]], 1)]
            a, b = a[~same], b[~same]
            size = lambda i: np.sum(self.nhi[i] - self.nlo[i], axis=1)
            first = (self.kids[a, 0] >= 0) & ((self.kids[b, 0] < 0) | (size(a) >= size(b)))
            nxt += [np.stack([self.kids[a[first], k], b[first]], 1) for k in (0, 1)] + [np.stack([a[~first], self.kids[b[~first], k]], 1) for k in (0, 1)]
            front = np.concatenate(nxt)
        if not out:
            return np.zeros((0, 2), dtype=int)
        got = np.sort(np.concatenate(out), axis=1)
        return np.unique(got, axis=0)


def turned(lo, hi, m) -> tuple:
    c, h = 0.5 * (np.asarray(lo) + np.asarray(hi)), 0.5 * (np.asarray(hi) - np.asarray(lo))
    mid = m[:3, :3] @ c + m[:3, 3]
    ext = np.abs(m[:3, :3]) @ h
    return mid - ext, mid + ext
