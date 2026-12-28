"""Compares the shape as it will be drawn with every driving size before anything is stored."""

from app.param import adapt, live
from app.param import units as U
from app.solve.errors import SolverFault

CLOSE = 1e-6


def apart(kind, got, want) -> float:
    gap = abs(got - want)
    if kind == "angle":
        gap = min(gap % 360.0, 360.0 - gap % 360.0)
    return gap / max(1.0, abs(want))


def failing(d, net) -> list:
    """The sizes that the solved shape does not have, as (name, wanted, found)."""
    trial = live.Trial(d, {})
    net.d = trial
    try:
        net.write_back()
    finally:
        net.d = d
    fresh = adapt.Network(trial, scope=net.scope)
    out = []
    for cid, rec in net.recs.items():
        con = net.sk.cons.get(cid)
        if con is None or con.value is None:
            continue
        try:
            got = fresh.sk.measure(rec["kind"], fresh.refs(rec["refs"]), con.ctx)
        except (SolverFault, ValueError):
            got = float("nan")
        if not apart(rec["kind"], got, con.value) <= CLOSE:
            out.append((rec.get("label") or rec["kind"], U.format_value(con.value), U.format_value(got, 4)))
    return out
