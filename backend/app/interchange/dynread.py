"""Looks of dynamic blocks in DXF and DWG files of other programs: the visibility states of a block and the one each reference shows."""
import json

GRAPH = "ACAD_ENHANCEDBLOCK"
VISIBILITY = "BLOCKVISIBILITYPARAMETER"
OTHERS = {
    "BLOCKLINEARPARAMETER": "length", "BLOCKALIGNMENTPARAMETER": "alignment", "BLOCKROTATIONPARAMETER": "rotation", "BLOCKFLIPPARAMETER": "flip",
    "BLOCKPOINTPARAMETER": "point", "BLOCKXYPARAMETER": "width and height", "BLOCKPOLARPARAMETER": "polar", "BLOCKLOOKUPPARAMETER": "lookup",
}
LEAVE = ("handle", "owner", "visible", "xdata", "extra", "order", "reactors")


def _handle(text) -> int:
    try:
        return int(str(text), 16)
    except ValueError:
        return 0


def _tags(obj, name) -> list:
    for sub in obj.xtags.subclasses:
        if sub and sub[0].code == 100 and sub[0].value == name:
            return [(t.code, t.value) for t in sub[1:]]
    return []


def _nodes(doc, br) -> list:
    if br is None or not br.has_extension_dict:
        return []
    graph = br.get_extension_dict().dictionary.get(GRAPH)
    if graph is None or not hasattr(graph, "xtags"):
        return []
    found = (doc.entitydb.get(str(v)) for c, v in _tags(graph, "AcDbEvalGraph") if c == 360)
    return [o for o in found if o is not None and hasattr(o, "xtags")]


def _visibility(obj, inside) -> dict | None:
    rows = _tags(obj, "AcDbBlockVisibilityParameter")
    name = next((str(v) for c, v in rows if c == 301), "") or "Visibility"
    states: list = []
    for c, v in rows:
        if c == 303:
            states.append({"name": str(v), "members": []})
        elif c == 332 and states and _handle(v) in inside:
            states[-1]["members"].append(_handle(v))
    if not states or len({s["name"].casefold() for s in states}) != len(states):
        return None
    listed = [_handle(v) for c, v in rows if c == 331 and _handle(v) in inside]
    point = next((v for c, v in _tags(obj, "AcDbBlock1PtParameter") if c == 1010), None)
    out = {"type": "visibility", "name": name, "states": states, "all": sorted(set(listed) | {h for s in states for h in s["members"]})}
    if point is not None:
        out["base"] = [float(point[0]), float(point[1])]
    return out


def _round(v):
    if isinstance(v, float):
        return round(v, 6) + 0.0
    if isinstance(v, dict):
        return {k: _round(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_round(x) for x in v]
    return v


def _look(e) -> str:
    return json.dumps(_round({k: v for k, v in e.to_dict().items() if k not in LEAVE}), sort_keys=True, default=str)


def _shown(d, block, param, state) -> list:
    keep, union = set(state["members"]), set(param["all"])
    return sorted(_look(e) for e in d.entities("block:" + block) if e.handle in keep or (e.handle not in union and e.visible))


def _source(doc, ins, names) -> str | None:
    """The block that an anonymous copy was made from."""
    try:
        br = doc.blocks.get(ins.block).block_record
        for app in ("AcDbBlockRepBTag", "AcDbBlockRepETag"):
            if br.has_xdata(app):
                return next((names[_handle(t.value)] for t in br.get_xdata(app) if t.code == 1005 and _handle(t.value) in names), None)
    except Exception:
        return None
    return None


def attach(doc, d) -> dict:
    """Gives blocks and references of the drawing what they can show; the answer counts blocks, references and what stays fixed."""
    names, params, fixed = {}, {}, set()
    for rec in list(d.tables["blocks"].values()):
        blk = doc.blocks.get(rec["name"])
        br = blk.block_record if blk is not None else None
        if br is None:
            continue
        names[_handle(br.dxf.handle)] = rec["name"]
        if rec.get("dynamic"):
            continue
        nodes = _nodes(doc, br)
        fixed |= {OTHERS[o.dxftype()] for o in nodes if o.dxftype() in OTHERS}
        looks = [o for o in nodes if o.dxftype() == VISIBILITY]
        inside = {e.handle for e in d.entities("block:" + rec["name"])}
        param = _visibility(looks[0], inside) if len(looks) == 1 else None
        if param is None:
            continue
        lit = {e.handle for e in d.entities("block:" + rec["name"]) if e.visible}
        now = next((s for s in param["states"] if set(s["members"]) == lit & set(param["all"])), None)
        if now is None:
            continue
        param["value"] = now["name"]
        params[rec["name"].casefold()] = (rec, param)
        rec["dynamic"] = {"parameters": [param], "actions": []}
    n = 0
    for ins in [e for e in d.ents.values() if e.kind == "insert" and e.block.startswith("*")] if params else []:
        src = _source(doc, ins, names)
        rec, param = params.get(str(src).casefold(), (None, None))
        copy = d.table_get("blocks", ins.block)
        if rec is None or copy is None:
            continue
        have = sorted(_look(e) for e in d.entities("block:" + ins.block) if e.visible)
        state = next((s for s in param["states"] if _shown(d, rec["name"], param, s) == have), None)
        if state is None:
            continue
        values = {param["name"]: state["name"]}
        ins.extra = {**(ins.extra or {}), "dyn": {"base": rec["name"], "values": values}}
        copy.update({"dyn_of": rec["name"], "dyn_values": values, "dyn_key": rec["name"].casefold() + "|" + json.dumps(values, sort_keys=True)})
        n += 1
    return {"blocks": len(params), "references": n, "fixed": sorted(fixed)}
