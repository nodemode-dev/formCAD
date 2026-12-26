"""A large scene as numbers instead of text.

Layout: b"FCS1", the length of the header as uint32, the header (JSON, padded to a multiple of 8), then the columns.
The header keeps every field of the JSON answer; `items` holds only the objects that are not flat, and `pack` says how
many numbers each column has. All numbers are little endian float64, the style numbers uint32."""

import json
import sys
from array import array

import numpy as np

MEDIA = "application/x-formcad-scene"
WORTH = 1000
ORDER = ("line", "circle", "arc", "poly")
POOLED = 24


def wanted(accept) -> bool:
    return MEDIA in (accept or "")


def _bytes(a):
    if sys.byteorder != "little":
        a.byteswap()
    return a.tobytes()


def split_prims(prims):
    """Long runs of numbers leave the text: (prims with counts, all their numbers in a row), or None when it is not worth it."""
    total = 0
    for p in prims:
        if p.get("t") in ("pl", "tri"):
            total += len(p["pts"])
    if total < POOLED:
        return None
    parts, nums = [], []
    for p in prims:
        if p.get("t") not in ("pl", "tri"):
            parts.append(p)
            continue
        q = {k: v for k, v in p.items() if k != "pts"}
        q["n"] = len(p["pts"])
        nums += p["pts"]
        last = parts[-1] if parts else None
        if last is not None and "n" in last:
            again = last.pop("k", 1)
            if last == q:
                last["k"] = again + 1
                continue
            if again > 1:
                last["k"] = again
        parts.append(q)
    return parts, np.array(nums, dtype="<f8")


def whole_prims(parts, nums):
    out = []
    at = 0
    for q in parts:
        if "n" not in q:
            out.append(q)
            continue
        rest = {k: v for k, v in q.items() if k not in ("n", "k", "t")}
        for _ in range(q.get("k", 1)):
            out.append({"t": q["t"], "pts": nums[at:at + q["n"]].tolist(), **rest})
            at += q["n"]
    return out


def pack(entries, tail) -> bytes:
    """`tail` is the text of the other fields of the answer, starting with a comma."""
    heads = {}
    cols = {name: array("d") for name in ORDER}
    styles = {name: array("I") for name in ORDER}
    texts, pools = [], []
    for en in entries:
        rec = en.flat
        if rec is None:
            texts.append(en.text)
            if en.pool is not None:
                pools.append(en.pool)
            continue
        name, head, nums = rec
        at = heads.get(head)
        if at is None:
            at = heads[head] = len(heads)
        cols[name].extend(nums)
        styles[name].append(at)
    pool = b"".join(p.tobytes() for p in pools)
    info = {"heads": len(heads), "pool": len(pool) // 8, "cols": {n: [len(styles[n]), len(cols[n])] for n in ORDER}}
    head = '{"items":[%s],"heads":[%s],"pack":%s%s}' % (",".join(texts), ",".join("{%s}" % h for h in heads), json.dumps(info), tail)
    raw = head.encode("utf-8")
    raw += b" " * (-(8 + len(raw)) % 8)
    out = [b"FCS1", len(raw).to_bytes(4, "little"), raw]
    out += [_bytes(cols[n]) for n in ORDER]
    out.append(pool)
    out += [_bytes(styles[n]) for n in ORDER]
    return b"".join(out)
