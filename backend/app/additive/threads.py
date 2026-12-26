"""Threads as closed meshes that can be printed. The profile is the 60 degree metric one: crest P/8, root P/4, 5/8 H deep (ISO 68-1).
A gap moves every side of it, flanks too, so a screw and its nut stay the gap apart along the whole thread."""

import math

import manifold3d as mf
import numpy as np

from app.additive.jobs import AdditiveError
from app.meshes.closed import solid
from app.meshes.core import Mesh, MeshError
from app.meshes.solidops import from_manifold

STEPS = 72
DEPTH = 5.0 / 8.0 * math.sqrt(3.0) / 2.0
TAN30 = math.tan(math.radians(30.0))
KINDS = ("rod", "hex_screw", "socket_screw", "nut", "pair")
HANDS = ("right", "left")


def radii(d: float, pitch: float, off: float) -> tuple:
    return d / 2.0 - DEPTH * pitch + off, d / 2.0 + off


def radius_at(u, d: float, pitch: float, off: float):
    """Radius at u turns from the middle of the crest; off is outwards, square to every side of the profile."""
    lo, hi = radii(d, pitch, off)
    x = np.abs((np.asarray(u, dtype=np.float64) + 0.5) % 1.0 - 0.5) * pitch
    return np.clip(d / 2.0 - (x - pitch / 16.0) / TAN30 + 2.0 * off, lo, hi)


def corners(d: float, pitch: float, off: float) -> list:
    """The bends of one turn of the profile from the root before a crest to the root after it: (along the axis, radius)."""
    lo, hi = radii(d, pitch, off)
    foot = min(pitch / 16.0 + (d / 2.0 + 2.0 * off - lo) * TAN30, pitch / 2.0)
    top = pitch / 16.0 + (d / 2.0 + 2.0 * off - hi) * TAN30
    if top > 1e-4 * pitch:
        return [(-foot, lo), (-top, hi), (top, hi), (foot, lo)]
    return [(-foot, lo), (0.0, float(radius_at(0.0, d, pitch, off))), (foot, lo)]


def helix(d: float, pitch: float, length: float, off: float = 0.0, hand: str = "right"):
    """The threaded core from z 0 to length, with the middle of a crest over the x axis at z 0. The rows of points run along
    the thread, so crest, root and flanks are exact and the mesh stays small."""
    rows = corners(d, pitch, off)
    k = len(rows)
    turns = int(math.ceil(length / pitch)) + 3
    j = np.arange(k * turns + 1)
    z = np.array([rows[x % k][0] for x in j]) + pitch * (j // k - 1.0)
    r = np.array([rows[x % k][1] for x in j])
    a = 2.0 * math.pi * np.arange(STEPS) / STEPS
    v = np.stack([r[:, None] * np.cos(a), r[:, None] * np.sin(a), z[:, None] + pitch * np.arange(STEPS) / STEPS], axis=2).reshape(-1, 3)
    at = lambda i, row: row * STEPS + i if i < STEPS else (row + k) * STEPS
    t = []
    last = k * (turns - 1)
    for row in range(last):
        for i in range(STEPS):
            p, q, s, w = at(i, row), at(i + 1, row), at(i + 1, row + 1), at(i, row + 1)
            t += [(p, q, s), (p, s, w)]
    low, high = len(v), len(v) + 1
    v = np.concatenate([v, [[0.0, 0.0, -pitch], [0.0, 0.0, pitch * (turns - 2.0)]]])
    ring = lambda row: [at(i, row) for i in range(STEPS)] + [at(0, row + x) for x in range(k, 0, -1)] + [at(0, row)]
    for hub, line, up in ((low, ring(0), False), (high, ring(last), True)):
        for p, q in zip(line, line[1:]):
            t.append((hub, p, q) if up else (hub, q, p))
    if hand == "left":
        v[:, 1] *= -1.0
        t = [(p, q, s) for p, s, q in t]
    body = solid(v, np.array(t, np.int64))
    if body is None:
        raise AdditiveError("The thread could not be closed at these sizes.")
    return body.trim_by_plane((0.0, 0.0, 1.0), 0.0).trim_by_plane((0.0, 0.0, -1.0), -length)


def cone(r0: float, r1: float, z0: float, z1: float):
    return mf.Manifold.cylinder(z1 - z0, r0, r1, STEPS).translate((0.0, 0.0, z0))


def hexagon(across: float, height: float, z0: float):
    r = across / math.sqrt(3.0)
    pts = [[r * math.cos(math.radians(60 * k)), r * math.sin(math.radians(60 * k))] for k in range(6)]
    return mf.CrossSection([np.array(pts)]).extrude(height).translate((0.0, 0.0, z0))


def check(d: float, pitch: float, length: float, gap: float, hand: str) -> None:
    if not (1.0 <= d <= 500.0):
        raise AdditiveError("The thread diameter is between 1 and 500 mm.")
    if not (0.1 <= pitch <= d / 2.5):
        raise AdditiveError("The pitch is between 0.1 mm and %.3g mm for this diameter." % (d / 2.5))
    if not (pitch * 0.5 <= length <= 2000.0) or length / pitch > 400:
        raise AdditiveError("The length is at least half a pitch and at most 400 turns.")
    if not (0.0 <= gap <= 2.0):
        raise AdditiveError("The gap on each side is between 0 and 2 mm.")
    if gap > 0.2 * pitch:
        raise AdditiveError("A gap of %.3g mm on each side leaves too little of a thread with a pitch of %.3g mm; the most is %.3g mm. Use a coarser pitch." % (gap, pitch, 0.2 * pitch))
    if hand not in HANDS:
        raise AdditiveError("The hand is right or left.")


def shank(d: float, pitch: float, length: float, gap: float, hand: str = "right", both_ends: bool = False):
    """An outside thread from z 0 up to length, with a lead-in at the far end."""
    lo, hi = radii(d, pitch, -gap)
    grow = hi - lo + 0.1 * pitch
    keep = cone(hi, hi, 0.0, length) if not both_ends else cone(lo - 0.1 * pitch, lo - 0.1 * pitch + length + 1.0, 0.0, length + 1.0)
    ends = [keep, cone(lo - 0.1 * pitch + length + 1.0, lo - 0.1 * pitch, -1.0, length)] if grow < length else [keep]
    out = helix(d, pitch, length, -gap, hand)
    for k in ends:
        out = out ^ k
    return out


def hole(d: float, pitch: float, depth: float, gap: float, hand: str = "right", through: bool = True):
    """What to cut for an inside thread, from z 0 down to -depth, with a countersink at the open ends."""
    over = pitch
    lo, hi = radii(d, pitch, gap)
    long = depth + (2.0 * over if through else over)
    phase = 360.0 * (depth + (over if through else 0.0)) / pitch * (-1.0 if hand == "right" else 1.0)
    tool = helix(d, pitch, long, gap, hand).rotate((0.0, 0.0, phase)).translate((0.0, 0.0, -depth - (over if through else 0.0)))
    out = tool + cone(lo, hi + 0.05 * pitch + over, -(hi - lo) - 0.05 * pitch, over)
    if through:
        out = out + cone(hi + 0.05 * pitch + over, lo, -depth - over, -depth + (hi - lo) + 0.05 * pitch)
    return out


def mesh_of(solid, what: str) -> Mesh:
    if solid.status() != mf.Error.NoError or solid.is_empty() or solid.volume() <= 0:
        raise AdditiveError("The %s could not be made from these sizes." % what)
    try:
        return from_manifold(solid)
    except MeshError as err:
        raise AdditiveError(str(err))


def make(kind: str, d: float, pitch: float, length: float, gap: float, sizes: dict, hand: str = "right"):
    """The screw stands on its head with the thread upwards, the nut lies flat: both print without support."""
    check(d, pitch, length, gap, hand)
    if kind == "rod":
        return shank(d, pitch, length, gap, hand, True)
    if kind == "nut":
        across, high = sizes["across_flats"], sizes["thickness"]
        if across <= d + 2.0 * gap + 0.8:
            raise AdditiveError("The nut is too narrow for this thread.")
        return hexagon(across, high, -high) - hole(d, pitch, high, gap, hand)
    if kind == "hex_screw":
        return hexagon(sizes["across_flats"], sizes["head_h"], -sizes["head_h"]) + shank(d, pitch, length, gap, hand)
    if kind == "socket_screw":
        head = cone(sizes["head_d"] / 2.0, sizes["head_d"] / 2.0, -sizes["head_h"], 0.0)
        return head - hexagon(sizes["socket_s"], sizes["socket_depth"] + 1.0, -sizes["head_h"] - 1.0) + shank(d, pitch, length, gap, hand)
    raise AdditiveError("The kind is rod, hex_screw, socket_screw, nut or pair.")
