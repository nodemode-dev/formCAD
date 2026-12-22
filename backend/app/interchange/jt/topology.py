"""Rebuilds the triangles of a version 9 or 10 mesh from the walk it was written as.

The file describes the dual of the mesh: a corner here is a polygon of the model, and a ring here is a point of the model with
the polygons around it. Rings that were added only to close the mesh carry the flag 1 on their corner and are left out."""

from app.interchange.jt.box import JtError

WINDOW = 16
SPREAD = 64
HOLE = 1


class Walk:
    def __init__(self, degrees, valences, groups, flags, masks, masks_long, splits, places):
        self.degrees = [iter(d) for d in degrees]
        self.valences, self.groups, self.flags = valences, groups, flags
        self.masks = [iter(m) for m in masks]
        self.long, self.long_at = masks_long, 0
        self.splits, self.places = iter(splits), iter(places)
        around, rings = sum(valences), sum(len(d) for d in degrees)
        if min(valences, default=0) < 0 or any(x < 0 for d in degrees for x in d) or around > SPREAD * (len(valences) + rings) + 1024:
            raise JtError("The triangles of a mesh do not fit together.")
        if sum(sum(d) for d in degrees) > around:
            raise JtError("The triangles of a mesh do not fit together.")
        self.corner = []
        self.ring, self.empty, self.first, self.marks = [], [], [], []
        self.attrs = 0
        self.active, self.gone = [], set()

    def new_corner(self):
        k = len(self.corner)
        if k >= len(self.valences):
            return -1
        self.corner.append([-1] * self.valences[k])
        return k

    def context(self, ring_ids):
        n = len(ring_ids)
        if n == 5:
            return 6
        if n not in (3, 4):
            return 7
        known = total = 0
        for r in ring_ids:
            if r >= 0:
                known += 1
                total += len(self.ring[r])
        usual = known * (6 if n == 3 else 4)
        return (0 if n == 3 else 3) + (0 if total < usual else 1 if total == usual else 2)

    def new_ring(self, corner):
        """A new ring, or -1 where the walk meets one it has already."""
        try:
            n = next(self.degrees[self.context(self.corner[corner])])
        except StopIteration:
            raise JtError("The triangles of a mesh do not fit together.")
        if n == 0:
            return -1
        if n <= 64:
            mask = next(self.masks[min(7, max(0, n - 2))], 0)
        else:
            words = (n + 31) // 32
            mask = 0
            for k, w in enumerate(self.long[self.long_at:self.long_at + words]):
                mask |= w << (32 * k)
            self.long_at += words
            mask &= (1 << n) - 1
        self.ring.append([-1] * n)
        self.empty.append(n)
        self.first.append(self.attrs)
        self.marks.append(mask)
        self.attrs += mask.bit_count()
        return len(self.ring) - 1

    def put(self, corner, slot, ring, at):
        """A corner goes into a place of a ring, and meets the ring across each edge it now shares."""
        r = self.ring[ring]
        n = len(r)
        if r[at] != corner:
            self.empty[ring] -= 1
        r[at] = corner
        own = self.corner[corner]
        m = len(own)
        before = r[at - 1]
        if before != -1:
            k = slot + 1 if slot + 1 < m else 0
            if own[k] == -1:
                other = self.corner[before]
                own[k] = other[other.index(ring) - 1]
        after = r[at + 1 if at + 1 < n else 0]
        if after != -1:
            if own[slot - 1] == -1:
                other = self.corner[after]
                j = other.index(ring) + 1
                own[slot - 1] = other[j if j < len(other) else 0]

    def meet(self, corner, slot):
        ring = self.new_ring(corner)
        if ring >= 0:
            self.corner[corner][slot] = ring
            r = self.ring[ring]
            r[0] = corner
            self.empty[ring] -= 1
            self.active.append(ring)
            return
        back, at = next(self.splits, 0), next(self.places, -1)
        if not 0 < back <= len(self.active):
            raise JtError("The triangles of a mesh do not fit together.")
        ring = self.active[-back]
        if not 0 <= at < len(self.ring[ring]):
            raise JtError("The triangles of a mesh do not fit together.")
        self.corner[corner][slot] = ring
        self.put(corner, slot, ring, at)

    def next_ring(self):
        active, gone = self.active, self.gone
        while active and active[-1] in gone:
            active.pop()
        best, least = -1, 9999999
        i = len(active) - 1
        while i >= max(0, len(active) - WINDOW):
            r = active[i]
            if r in gone:
                del active[i]
            elif self.empty[r] < least:
                least, best = self.empty[r], r
            i -= 1
        return best

    def fill(self, ring):
        r = self.ring[ring]
        while -1 in r:
            at = r.index(-1)
            corner = self.new_corner()
            if corner < 0 or not self.corner[corner]:
                raise JtError("The triangles of a mesh do not fit together.")
            self.corner[corner][0] = ring
            self.put(corner, 0, ring, at)
            self.close(corner, at)

    def close(self, corner, at):
        own = self.corner[corner]
        m = len(own)
        rp, jp, i = own[0], at, 1
        while i < m and own[i] != -1:
            p = self.ring[rp]
            jp = jp - 1 if jp else len(p) - 1
            other = p[jp]
            if other == -1:
                break
            rn = own[i]
            q = self.ring[rn]
            jn = q.index(other)
            jn = jn - 1 if jn else len(q) - 1
            self.put(corner, i, rn, jn)
            rp, jp = rn, jn
            i += 1
        if i >= m:
            return
        last = i
        rp, jp, i = own[0], at, m - 1
        while own[i] != -1:
            p = self.ring[rp]
            jp = jp + 1 if jp + 1 < len(p) else 0
            other = p[jp]
            if other == -1:
                break
            rn = own[i]
            q = self.ring[rn]
            jn = q.index(other) + 1
            jn = jn if jn < len(q) else 0
            self.put(corner, i, rn, jn)
            rp, jp = rn, jn
            i -= 1
            if i < last:
                return
        for k in range(last, i + 1):
            self.meet(corner, k)

    def run(self):
        """The polygons: for each its points, the records of its corners, and its group."""
        while True:
            corner = self.new_corner()
            if corner < 0:
                break
            for i in range(len(self.corner[corner])):
                self.meet(corner, i)
            while True:
                ring = self.next_ring()
                if ring < 0:
                    break
                self.fill(ring)
                self.gone.add(ring)
        slots = []
        for r, mask, first in zip(self.ring, self.marks, self.first):
            n = mask.bit_count()
            row, seen = {}, 0
            for k, corner in enumerate(r):
                seen += mask >> k & 1
                row[corner] = first + (seen - 1 if seen else n - 1) if n else -1
            slots.append(row)
        out = []
        for corner, own in enumerate(self.corner):
            if corner < len(self.flags) and self.flags[corner] & HOLE:
                continue
            if len(own) >= 3:
                out.append((own, [slots[r].get(corner, -1) for r in own], self.groups[corner] if corner < len(self.groups) else 0))
        return out


def polygons(degrees, valences, groups, flags, masks, masks_long, splits, places):
    """Polygons, the number of points and the number of corner records."""
    w = Walk(degrees, valences, groups, flags, masks, masks_long, splits, places)
    try:
        out = w.run()
    except (ValueError, IndexError):
        raise JtError("The triangles of a mesh do not fit together.")
    return out, len(w.ring), w.attrs
