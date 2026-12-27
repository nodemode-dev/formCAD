import re

from app.part import batch

HOLE = re.compile(r"^hole(\d+)(?=[:#])")
LOOSE = ("mirror", "copy_body", "split_body", "base_body", "weld_frame")


def tell(step, kind, call, res) -> None:
    """Warn when a feature built less than it was asked for, or left the body in more pieces than before."""
    if step.prev is None or step.base is None or res.get("passthrough"):
        return
    params = call.get("params") or {}
    if call.get("method") == "feat_hole":
        holes(step, params, res)
    elif kind == "extrude_cut":
        areas(step, params)
    if res.get("instance_faces"):
        instances(step, res)
    pieces(step, kind, res)


def holes(step, params, res) -> None:
    count = len(params.get("positions") or [])
    made = {int(m.group(1)) for role in ((res.get("created") or {}).get("faces") or {}).values() for m in [HOLE.match(role)] if m}
    if made and count > len(made):
        step.warn("%d of the %d points lie beside the body, so no hole is made there." % (count - len(made), count))


def areas(step, params) -> None:
    prof = params.get("profile") or {}
    regions = prof.get("regions") or []
    box = (step.prev.summary or {}).get("bbox")
    if len(regions) < 2 or not box or params.get("thin") or params.get("draft1") or params["end1"]["type"] not in ("blind", "through", "mid"):
        return
    span = batch.span_of(params)
    beside = sum(1 for r in regions if batch.apart(batch.world_box(prof["frame"], batch.flat_box(r["outer"]["segs"]), span), box))
    if beside:
        step.warn("%d of the %d areas lie beside the body and cut nothing." % (beside, len(regions)))


def instances(step, res) -> None:
    rows = res["instance_faces"]
    idle = [k for k, faces in rows.items() if not any(row.get("to") for row in (faces.get("faces") or {}).values())]
    if idle and len(idle) < len(rows):
        step.warn("%d of the %d copies do not meet the body and change nothing." % (len(idle), len(rows)))


def pieces(step, kind, res) -> None:
    was, now = (step.prev.summary or {}).get("solids"), (res.get("summary") or {}).get("solids")
    if was and now and now > was and kind not in LOOSE and not step.ft.own_body and not res.get("warnings"):
        step.warn("The body now has %d separate pieces." % now)
