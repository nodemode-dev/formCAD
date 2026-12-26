"""Setting up a plate by itself: the best side down, room on the bed, more plates when one is full, copies, and the look at it."""

import json
import os
import time

from app.additive import advice, bodies, handoff, jobs, orient, service, store
from app.additive.jobs import QUIET, AdditiveError

PLAY = {"parts": 0.2, "thread": 0.2}
MAX_PLAY = 2.0


class Limit(jobs.Quiet):
    """Looking changes nothing, so it does not stand in the way of a job; it only has an end."""

    def __init__(self, seconds: float):
        self.end = time.monotonic() + seconds

    def check(self) -> None:
        if time.monotonic() > self.end:
            raise AdditiveError("Checking the plate took too long and was stopped.")

    def step(self, phase: str, progress=None) -> None:
        self.check()


def play(d) -> dict:
    held = store.header(d).get("play")
    return {**PLAY, **(held if isinstance(held, dict) else {})}


def set_play(d, parts=None, thread=None) -> dict:
    h = store.header(d)
    now = play(d)
    for key, value in (("parts", parts), ("thread", thread)):
        if value in (None, ""):
            continue
        try:
            x = float(value)
        except (TypeError, ValueError):
            raise AdditiveError("The gap is a number in millimetres.")
        if not 0.0 <= x <= MAX_PLAY:
            raise AdditiveError("The gap on each side is between 0 and %g mm." % MAX_PLAY)
        now[key] = x
    h["play"] = now
    store.save(d, h)
    return now


def loaded(doc, tid: str) -> tuple:
    with doc.lock:
        h = store.header(doc.drawing)
        plate = json.loads(json.dumps(store.need(h, "plates", tid)))
        prof = json.loads(json.dumps(service.profile_of(h, plate)))
    return plate, prof


def look(doc, tid: str, wall: float = 0.0, runner=None, view: bool = False) -> dict:
    plate, prof = loaded(doc, tid)
    parts, items = service.plate_parts(doc, plate, runner)
    rep = advice.report(parts, items, prof["settings"], plate["bed"], wall, Limit(jobs.cap("seconds", runner)), view)
    rep["plate"] = plate["id"]
    rep["bed"] = plate["bed"]
    return rep


def advice_lines(rep: dict) -> list:
    """What to do about it, the worst first."""
    out = []
    for r in rep["items"]:
        w, d, z = r["size"]
        if not r["closed"]:
            out.append("%s is not a closed body. Repair the mesh before printing; its walls were not measured." % r["name"])
        if not r["fits"]:
            out.append("%s is too large for the printer (%.1f by %.1f by %.1f mm). Split it for the bed." % (r["name"], w, d, z))
        elif not r["on_plate"]:
            out.append("%s sits partly outside the bed. Arrange the plate." % r["name"])
        if r["bed_contact_mm2"] < 1.0:
            out.append("%s touches the bed with less than 1 mm2. Find the best position or print it with a brim." % r["name"])
        if r["thin_area_mm2"]:
            out.append("%s has %.0f mm2 of walls thinner than %.2f mm; the thinnest measured is %.2f mm." % (r["name"], r["thin_area_mm2"], rep["wall_mm"], r["thinnest_mm"]))
        if r["overhang_area_mm2"] > 0.5:
            out.append("%s has %.0f mm2 that hangs over and needs support." % (r["name"], r["overhang_area_mm2"]))
    for i, j in rep["overlaps"]:
        out.append("%s and %s overlap on the plate. Arrange the plate." % (rep["items"][i]["name"], rep["items"][j]["name"]))
    return out


def spread(doc, d, tid: str, items: list, act=QUIET, runner=None) -> dict:
    """Arrange the items on the plate and put what finds no room on further plates of the same kind."""
    plate = store.need(store.header(d), "plates", tid)
    out, used = [tid], []
    left, at, big = items, tid, []
    while True:
        done, rep = service.arrange_items(doc, left, plate["bed"], plate["spacing"], None, act, runner)
        away = set(rep["left"])
        stay = [it for k, it in enumerate(done) if k not in away]
        rest = [it for k, it in enumerate(done) if k in away]
        if not stay:
            big = rest
            break
        used.append(rep["utilisation"])
        if at is None:
            at = store.add_plate(d, {"name": "%s, %d" % (plate["name"], len(out) + 1), "profile": plate["profile"], "bed": plate["bed"], "spacing": plate["spacing"], "metal": plate["metal"]}, stay)["id"]
            out.append(at)
        else:
            store.edit_plate(d, at, {"items": stay})
        if not rest:
            break
        left, at = rest, None
    if big:
        # A part no bed can hold stays on the first plate, where the check names it.
        first = store.need(store.header(d), "plates", tid)
        store.edit_plate(d, tid, {"items": (first["items"] if used else []) + big})
    return {"plates": out, "too_large": [it["body"] for it in big], "utilisation": used}


def autoplace(doc, d, tid: str, preset: str = "balanced", runner=None) -> dict:
    """Turn every part to its best side and arrange the plate."""
    plate = json.loads(json.dumps(store.need(store.header(d), "plates", tid)))
    s = service.profile_of(store.header(d), plate)["settings"]
    if preset not in orient.PRESETS:
        raise AdditiveError("A preset is one of: %s." % ", ".join(orient.PRESETS))
    rows = []
    with jobs.activity(doc.id, "autoplace", runner) as act:
        parts, items = service.plate_parts(doc, plate, runner)
        best = {}
        for body in parts:
            if body.handle in best:
                continue
            got = orient.study(body.v, body.t, preset, float(s["support_angle"]), 1, float(s["layer_height"]), act)["candidates"][0]
            best[body.handle] = got["rotation"]
            rows.append({"body": body.handle, "name": body.name, "label": got["label"], "support_volume_mm3": got["terms"]["support_volume_mm3"], "height_mm": got["terms"]["height_mm"]})
        for it in items:
            it["orient"], it["rot_z"] = best[it["body"]], 0.0
        out = spread(doc, d, tid, items, act, runner)
    return {"plate": tid, "bodies": rows, **out}


def copies(doc, d, tid: str, body: int, count: int, runner=None) -> dict:
    plate = json.loads(json.dumps(store.need(store.header(d), "plates", tid)))
    mine = [it for it in plate["items"] if it["body"] == body]
    if not mine:
        raise AdditiveError("The plate does not hold a part with the handle %s." % body)
    cap = jobs.cap("items", runner)
    if not 1 <= count <= cap or count + len(plate["items"]) - len(mine) > cap:
        raise AdditiveError("A plate holds 1 to %d parts here." % cap)
    items = [it for it in plate["items"] if it["body"] != body] + [dict(mine[0]) for _k in range(count)]
    return {"plate": tid, "body": body, "count": count, **spread(doc, d, tid, items, QUIET, runner)}


def fill(doc, d, tid: str, runner=None) -> dict:
    """Every visible body that is on no plate comes onto this one; what is gone or hidden goes off."""
    h = store.header(d)
    shown = [r["handle"] for r in bodies.listing(doc)]
    held = {it["body"] for p in h["plates"] for it in p["items"]}
    mine = store.need(h, "plates", tid)["items"]
    keep = [it for it in mine if it["body"] in shown]
    new = service.default_items(doc, [x for x in shown if x not in held]) if set(shown) - held else []
    items = keep + new
    out = spread(doc, d, tid, items, QUIET, runner) if items else {"plates": [tid], "too_large": [], "utilisation": []}
    if not items:
        store.edit_plate(d, tid, {"items": []})
    return {"plate": tid, "added": len(new), "removed": len(mine) - len(keep), **out}


def replace_on_plates(doc, d, body: int, handles: list, runner=None) -> list:
    """Where a plate held the body, it holds the pieces now."""
    touched = []
    for p in store.header(d)["plates"]:
        if any(it["body"] == body for it in p["items"]):
            keep = [it for it in p["items"] if it["body"] != body]
            new = [{"body": h, "orient": None, "rot_z": 0.0, "x": 0.0, "y": 0.0, "lift": 0.0} for h in handles]
            if len(keep) + len(new) <= jobs.cap("items", runner):
                spread(doc, d, p["id"], keep + new, QUIET, runner)
                touched.append(p["id"])
    return touched


def send(doc, tid: str, runner=None) -> dict:
    if jobs.restricted(runner):
        raise AdditiveError("Only a person can start a program from here. Write the 3MF file with ADDITIVEEXPORT instead.")
    plate, _prof = loaded(doc, tid)
    stem = "".join(c if c.isalnum() or c in "-_" else "_" for c in "%s-%s" % (doc.name.rsplit(".", 1)[0], plate["name"]))[:80].strip("_") or "plate"
    out = service.export_3mf(doc, plate, os.path.join(handoff.folder(), stem + ".3mf"))
    return {**out, **handoff.send(out["path"])}
