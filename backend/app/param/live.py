"""How a dragged object and what is tied to it will look, worked out without touching the drawing."""

import copy

from app.param import adapt
from app.param import store as S


class Trial:
    def __init__(self, d, ents):
        self.real = d
        self.ents = dict(ents)

    def __getattr__(self, name):
        return getattr(self.real, name)

    def get(self, h):
        return self.ents.get(h) or self.real.get(h)

    def modify(self, h):
        if h not in self.ents:
            self.ents[h] = copy.deepcopy(self.real.get(h))
        return self.ents[h]


def followed(d, moved: dict) -> list:
    """The moved objects (handle to its new shape) with their relations met, and every other object that follows them."""
    plain = list(moved.values())
    if not S.has_constraints(d):
        return plain
    tied = {h for r in S.constraints(d) if not r.get("dangling") for h in adapt.handles_of(r)}
    hit = [h for h in moved if h in tied]
    if not hit:
        return plain
    trial = Trial(d, {h: copy.deepcopy(e) for h, e in moved.items()})
    for h, e in trial.ents.items():
        e.handle = h
    try:
        net = adapt.load(trial, seeds=hit)
        for h in hit:
            net.hold_changed(h, d.get(h), 1e8)
        if not net.sk.solve(analyse=False).ok:
            return plain
        net.write_back()
    except (S.ParamError, ValueError):
        return plain
    return list(trial.ents.values())
