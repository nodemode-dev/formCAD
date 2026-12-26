import copy

from app.param import adapt, explain, proof
from app.param import expr as X
from app.param import store as S
from app.param import units as U
from app.solve import shift
from app.solve.errors import SolverFault

TOL = 1e-12
STEPS = 8
TURNS_OVER = "Refused: with %s = %s the shape would turn over or collapse. The drawing was not changed."


class Refused(S.ParamError):
    def __init__(self, message: str, explanation=None):
        super().__init__(message)
        self.message = message
        self.explanation = explanation


def mark(d) -> None:
    rec = d.recorder
    if rec is not None:
        rec.constraint_done = True


def touch(d, handles) -> None:
    for h in handles:
        if d.get(h) is not None:
            d.modify(h)


def summary(rep) -> dict:
    return {"status": rep.status, "dof": rep.dof, "iterations": rep.iterations, "ms": round(rep.ms, 3), "redundant": [r["id"] for r in rep.redundant if r["id"] < S.IMPLICIT_BASE]}


def sketch_of(d, handle) -> str:
    for s in S.sketches(d):
        if handle in s["entities"]:
            return s["name"]
    ent = d.get(handle)
    owner = str(ent.owner) if ent is not None else ""
    return owner[7:] if owner.startswith("sketch:") and S.get_sketch(d, owner[7:]) is not None else ""


def settle_sketch(d, handles, sketch):
    names = {sketch_of(d, h) for h in handles}
    if sketch:
        if S.get_sketch(d, sketch) is None:
            raise S.ParamError("There is no sketch named %s." % sketch)
        if any(sketch_of(d, h) != sketch for h in handles):
            raise S.ParamError("Every object must belong to sketch %s." % sketch)
        return sketch
    names.discard("")
    if len(names) > 1:
        raise S.ParamError("The objects belong to different sketches.")
    if names:
        only = next(iter(names))
        if any(sketch_of(d, h) != only for h in handles):
            raise S.ParamError("Some objects are outside sketch %s." % only)
        return only
    return ""


def norm_refs(raw) -> list:
    out = []
    for r in raw:
        if isinstance(r, (int, float)):
            out.append([int(r), "whole"])
        elif isinstance(r, str):
            h, _, part = r.partition(":")
            out.append([int(h, 0), part or "whole"])
        else:
            out.append([int(r[0]), str(r[1]) if len(r) > 1 and r[1] else "whole"])
    return out


def check_label(d, label: str, ignore: str = "") -> None:
    bad = X.valid_name(label)
    if bad:
        raise S.ParamError(bad)
    if S.name_taken(d, label, ignore):
        raise S.ParamError("The name %s is already in use." % label)


def attempt(d, net, rec, value, force=False):
    sk = net.sk
    refs = net.refs(rec["refs"])
    try:
        sk.restore(rec["id"], rec["kind"], refs, value, rec.get("label") or None, dict(rec.get("ctx") or {}))
    except SolverFault as err:
        raise S.ParamError(str(err))
    before = list(sk._x)
    net.recs[rec["id"]] = rec
    size = sk.measure(rec["kind"], refs, rec.get("ctx")) if value is not None else None
    rep = sk.solve()
    if size is not None and abs(size - value) > TOL and (rep.ok or not rep.cores) and not any(r["id"] == rec["id"] for r in rep.redundant):
        if shift.settle(sk, [(rec["kind"], refs, value)], before) is not None:
            rep = sk.solve()
        elif rep.ok:
            if not sk.reach([(rec["id"], size, value)], STEPS):
                sk._x = before
                raise Refused(TURNS_OVER % (rec.get("label") or rec["kind"], U.format_value(value)))
            rep = sk.solve()
    ours = any(r["id"] == rec["id"] for r in rep.redundant)
    if (not rep.ok) or (ours and not force):
        info = explain.explain(d, net, rep, rec["id"], before)
        sk._x = before
        raise Refused("Refused: " + info["message"] + " The drawing was not changed.", info)
    insist(d, net)
    return rep


def insist(d, net) -> None:
    """Nothing is stored unless the shape has every size it is said to have."""
    wrong = proof.failing(d, net)
    if wrong:
        raise Refused("Refused: the shape could not take %s = %s, it came out as %s. The drawing was not changed." % wrong[0])


def commit_net(d, net, extra_driven=True) -> list:
    changed = net.write_back()
    touch(d, net.bind.keys())
    if extra_driven:
        refresh_driven(d, net)
    return changed


def refresh_driven(d, net) -> None:
    for cid, val in net.driven_values().items():
        rec = S.get_con(d, cid)
        if rec is not None and abs(float(rec.get("value") or 0.0) - val) > 1e-9:
            rec = copy.deepcopy(rec)
            rec["value"] = val
            S.put_con(d, rec)


def same_relation(d, kind, refs):
    want = (kind, sorted((int(h), str(p)) for h, p in refs))
    for r in S.constraints(d):
        if r["kind"] == kind and not r.get("dangling") and (kind, sorted((int(h), str(p)) for h, p in r["refs"])) == want:
            return r
    return None


def add_constraint(d, kind, raw_refs, expr=None, value=None, driving=True, label=None, sketch=None, force=False, hold=()) -> dict:
    if kind not in S.GEOMETRIC_WORDS and kind not in S.DIM_KINDS:
        raise S.ParamError("Unknown constraint type '%s'." % kind)
    refs = norm_refs(raw_refs)
    if not refs:
        raise S.ParamError("A constraint needs at least one object.")
    handles = sorted({h for h, _ in refs})
    scope_name = settle_sketch(d, handles, sketch)
    have = None if force or kind in S.DIM_KINDS else same_relation(d, kind, refs)
    if have is not None:
        if have.get("auto"):
            S.put_con(d, {k: v for k, v in have.items() if k != "auto"})
            mark(d)
        return {"id": have["id"], "label": "", "kind": kind, "moved": [], "existing": True}
    net = adapt.load(d, seeds=handles, sketch=scope_name or None)
    for h in handles:
        net.binding(h)
    resolved = net.refs(refs)
    cid = S.next_id(d)
    rec = {"id": cid, "kind": kind, "refs": refs, "sketch": scope_name, "label": "", "expr": "", "value": None, "driving": True, "ctx": {}}
    dim = kind in S.DIM_KINDS
    solver_value = None
    if dim:
        label = label or S.next_label(d, kind)
        check_label(d, label)
        rec["label"] = label
        rec["driving"] = bool(driving)
        try:
            measured = net.sk.measure(kind, resolved)
        except SolverFault as err:
            raise S.ParamError(str(err))
        if expr is not None and str(expr).strip():
            rec["expr"] = str(expr).strip()
            bad = X.check(rec["expr"])
            if bad:
                raise S.ParamError(bad)
            scope = S.Scope(d)
            scope.dims[label.casefold()] = rec
            try:
                solver_value = scope.lookup(label)
            except X.ExprError as err:
                raise S.ParamError(str(err))
        elif value is not None:
            solver_value = float(value)
            rec["expr"] = U.format_value(solver_value)
        else:
            solver_value = float(U.format_value(measured))
            rec["expr"] = U.format_value(measured)
        if not driving:
            rec["expr"] = ""
            rec["value"] = measured
            rec["ctx"] = {}
            S.put_con(d, rec)
            mark(d)
            touch(d, handles)
            return {"id": cid, "label": label, "kind": kind, "value": measured, "driving": False, "status": "reference", "moved": []}
        rec["value"] = solver_value
    rep = attempt(d, net, rec, solver_value, force)
    rec["ctx"] = copy.deepcopy(net.sk.cons[cid].ctx)
    S.put_con(d, rec)
    moved = commit_net(d, net)
    mark(d)
    out = {"id": cid, "label": rec["label"], "kind": kind, "moved": moved, "report": summary(rep)}
    if dim:
        out["value"] = rec["value"]
        out["expr"] = rec["expr"]
    return out


def add_relations(d, pairs, auto=False, half=None) -> list | None:
    """Add many relations in one solve and leave out those the others already give. `half` collects the coincidences of which only one direction was free."""
    rows = [(kind, norm_refs(refs)) for kind, refs in pairs]
    handles = sorted({h for _, refs in rows for h, _ in refs})
    try:
        scope_name = settle_sketch(d, handles, None)
    except S.ParamError:
        return None
    net = adapt.load(d, seeds=handles, sketch=(scope_name or None) if not auto else None)
    sk = net.sk
    first = S.next_id(d)
    waiting = {}
    for k, (kind, refs) in enumerate(rows):
        rec = {"id": first + k, "kind": kind, "refs": refs, "sketch": scope_name, "label": "", "expr": "", "value": None, "driving": True, "ctx": {}}
        if auto:
            rec["auto"] = True
            if kind == "fix" and refs[0][1] == "center" and d.get(refs[0][0]).kind == "lwpolyline":
                rec["at"] = [0.0, 0.0]
        waiting[rec["id"]] = rec
    kept = {}
    while waiting:
        for cid, rec in list(waiting.items()):
            try:
                sk.restore(cid, rec["kind"], net.refs(rec["refs"]), None, None, {})
                net.recs[cid] = rec
            except (SolverFault, S.ParamError):
                sk.cons.pop(cid, None)
                del waiting[cid]
        rep = sk.solve()
        if not rep.ok:
            return None
        extra = {r["id"]: r for r in rep.redundant if r["id"] in waiting}
        for cid in extra:
            sk.remove(cid)
            net.recs.pop(cid, None)
        if half is not None:
            half.extend(waiting[cid]["refs"] for cid, r in extra.items() if waiting[cid]["kind"] == "coincident" and r["rows"] == 1 and all(p != "whole" or d.get(h).kind == "point" for h, p in waiting[cid]["refs"]))
        fresh = {cid: rec for cid, rec in waiting.items() if cid not in extra}
        kept.update(fresh)
        waiting = {cid: waiting[cid] for cid, r in extra.items() if fresh and any(c["id"] in extra for c in r["duplicates"])}
    rep = sk.solve()
    if not rep.ok or proof.failing(d, net):
        return None
    made = []
    for k, rec in enumerate(sorted(kept.values(), key=lambda r: r["id"])):
        rec["ctx"] = copy.deepcopy(sk.cons[rec["id"]].ctx)
        rec["id"] = first + k
        S.put_con(d, rec)
        made.append(rec)
    commit_net(d, net)
    mark(d)
    return [(rec["id"], [h for h, _ in rec["refs"]]) for rec in made]


def unused_check(d, ids) -> None:
    gone = set(ids)
    removing = [S.get_con(d, i) for i in gone]
    labels = {r["label"].casefold() for r in removing if r and r.get("label")}
    if not labels:
        return
    rest = [r for r in S.dim_records(d) if r["id"] not in gone]
    for r in removing:
        if r and r.get("label"):
            users = S.dependents(d, r["label"], dims=rest)
            if users:
                raise S.ParamError("%s is used by %s." % (r["label"], users[0]))


def remove_constraints(d, ids) -> dict:
    ids = sorted({int(i) for i in ids})
    recs = [S.get_con(d, i) for i in ids]
    missing = [i for i, r in zip(ids, recs) if r is None]
    if missing:
        raise S.ParamError("There is no constraint #%d." % missing[0])
    unused_check(d, ids)
    handles = set()
    for r in recs:
        handles.update(adapt.handles_of(r))
    try:
        reach = set(adapt.load(d, seeds=sorted(handles)).bind)
    except S.ParamError:
        reach = set()
    for r in recs:
        S.drop_con(d, r["id"])
    touch(d, handles | reach)
    mark(d)
    return {"removed": ids, "count": len(ids)}


def constraints_of(d, handles) -> list:
    hs = set(handles)
    return [r for r in S.constraints(d) if hs & set(adapt.handles_of(r))]


def reevaluate(d, scope) -> dict:
    values = {}
    for r in S.dim_records(d):
        if r.get("driving", True):
            try:
                values[r["id"]] = scope.lookup(r["label"])
            except X.ExprError as err:
                raise S.ParamError("%s: %s" % (r["label"], err))
    for p in S.user_params(d):
        try:
            scope.lookup(p["name"])
        except X.ExprError as err:
            raise S.ParamError("%s: %s" % (p["name"], err))
    return values


def apply_values(d, scope, values: dict, extra_records=()) -> list:
    changed = []
    for r in S.dim_records(d):
        if r.get("driving", True) and r["id"] in values and abs(values[r["id"]] - float(r.get("value") or 0.0)) > TOL:
            changed.append(r)
    if not changed:
        return []
    seeds = sorted({h for r in changed for h in adapt.handles_of(r)})
    net = adapt.load(d, seeds=seeds, scope=scope)
    start = list(net.sk._x)
    if shift.settle(net.sk, [(r["kind"], net.refs(r["refs"]), values[r["id"]]) for r in changed], start) is None:
        net = adapt.load(d, seeds=seeds, scope=S.Scope(d))
        for r in changed:
            net.add_record(r, value=float(r.get("value") or 0.0))
        if not net.sk.reach([(r["id"], float(r.get("value") or 0.0), values[r["id"]]) for r in changed], STEPS):
            net = adapt.load(d, seeds=seeds, scope=scope)
            before = list(net.sk._x)
            bad = net.sk.solve(analyse=False)
            if bad.ok:
                raise Refused(TURNS_OVER % (changed[0]["label"], U.format_value(values[changed[0]["id"]])))
            info = explain.explain(d, net, bad, changed[0]["id"], before)
            raise Refused("Refused: the new values cannot all be met. " + info["message"] + " The drawing was not changed.", info)
    insist(d, net)
    out = []
    for r in changed:
        nr = copy.deepcopy(r)
        nr["value"] = values[r["id"]]
        S.put_con(d, nr)
        out.append(r["label"])
    commit_net(d, net)
    return out


def set_parameter(d, name, expr, unit=None, comment=None) -> dict:
    expr = str(expr).strip()
    bad = X.valid_name(name)
    if bad:
        raise S.ParamError(bad)
    if any(r["label"].casefold() == name.casefold() for r in S.dim_records(d)):
        return set_dimension(d, name, expr)
    bad = X.check(expr or "0")
    if bad:
        raise S.ParamError(bad)
    old = next((p for p in S.user_params(d) if p["name"].casefold() == name.casefold()), None)
    rec = {"name": old["name"] if old else name, "expr": expr or "0", "unit": (unit if unit is not None else (old or {}).get("unit", "")) or "", "comment": (comment if comment is not None else (old or {}).get("comment", "")) or ""}
    if rec["unit"] and not U.is_unit(rec["unit"]):
        raise S.ParamError("Unknown unit '%s'." % rec["unit"])
    params = [p for p in S.user_params(d) if p["name"].casefold() != name.casefold()] + [rec]
    scope = S.Scope(d, params=params)
    values = reevaluate(d, scope)
    moved = apply_values(d, scope, values)
    S.put_param(d, rec)
    mark(d)
    return {"name": rec["name"], "value": scope.lookup(rec["name"]), "created": old is None, "changed": moved}


def set_dimension(d, label, expr) -> dict:
    rec = next((r for r in S.dim_records(d) if r["label"].casefold() == label.casefold()), None)
    if rec is None:
        raise S.ParamError("There is no dimension named %s." % label)
    expr = str(expr).strip()
    if not rec.get("driving", True):
        raise S.ParamError("%s is a reference dimension; make it driving first." % rec["label"])
    bad = X.check(expr)
    if bad:
        raise S.ParamError(bad)
    nr = copy.deepcopy(rec)
    nr["expr"] = expr
    dims = [r for r in S.dim_records(d) if r["id"] != rec["id"]] + [nr]
    scope = S.Scope(d, dims=dims)
    values = reevaluate(d, scope)
    nr["value"] = float(rec.get("value") or 0.0)
    S.put_con(d, nr)
    try:
        moved = apply_values(d, S.Scope(d), values)
    except S.ParamError:
        S.put_con(d, rec)
        raise
    mark(d)
    return {"name": rec["label"], "value": values[rec["id"]], "changed": moved}


def set_driving(d, label, driving: bool) -> dict:
    rec = next((r for r in S.dim_records(d) if r["label"].casefold() == label.casefold()), None)
    if rec is None:
        raise S.ParamError("There is no dimension named %s." % label)
    if bool(rec.get("driving", True)) == bool(driving):
        return {"name": rec["label"], "driving": bool(driving), "changed": False}
    handles = adapt.handles_of(rec)
    nr = copy.deepcopy(rec)
    if driving:
        nr["driving"] = True
        nr["expr"] = U.format_value(float(rec.get("value") or 0.0))
        net = adapt.load(d, seeds=handles, sketch=rec.get("sketch") or None)
        net.driven = [r for r in net.driven if r["id"] != rec["id"]]
        attempt(d, net, nr, float(rec.get("value") or 0.0))
        nr["ctx"] = copy.deepcopy(net.sk.cons[rec["id"]].ctx)
        S.put_con(d, nr)
        commit_net(d, net)
    else:
        dependents = S.dependents(d, rec["label"])
        if dependents:
            raise S.ParamError("%s is used by %s." % (rec["label"], dependents[0]))
        nr["driving"] = False
        nr["expr"] = ""
        S.put_con(d, nr)
        touch(d, handles)
    mark(d)
    return {"name": rec["label"], "driving": bool(driving), "changed": True}


def delete_parameter(d, name) -> dict:
    if any(r["label"].casefold() == name.casefold() for r in S.dim_records(d)):
        raise S.ParamError("%s belongs to a dimensional constraint; delete the constraint instead." % name)
    p = next((p for p in S.user_params(d) if p["name"].casefold() == name.casefold()), None)
    if p is None:
        raise S.ParamError("There is no parameter named %s." % name)
    users = S.dependents(d, p["name"])
    if users:
        raise S.ParamError("%s is used by %s." % (p["name"], users[0]))
    d.table_remove(S.PARAMS, p["name"])
    mark(d)
    return {"name": p["name"]}


def rename_parameter(d, old, new) -> dict:
    bad = X.valid_name(new)
    if bad:
        raise S.ParamError(bad)
    if S.name_taken(d, new, old):
        raise S.ParamError("The name %s is already in use." % new)
    prm = next((p for p in S.user_params(d) if p["name"].casefold() == old.casefold()), None)
    dim = next((r for r in S.dim_records(d) if r["label"].casefold() == old.casefold()), None)
    if prm is None and dim is None:
        raise S.ParamError("There is no parameter named %s." % old)
    for p in S.user_params(d):
        text = X.rename(p.get("expr") or "", old, new)
        if text != p.get("expr"):
            q = dict(p)
            q["expr"] = text
            S.put_param(d, q)
    handles = set()
    for r in S.dim_records(d):
        text = X.rename(r.get("expr") or "", old, new) if r.get("driving", True) else ""
        label = new if dim is not None and r["id"] == dim["id"] else r["label"]
        if text != (r.get("expr") or "") or label != r["label"]:
            q = copy.deepcopy(r)
            q["expr"] = text
            q["label"] = label
            S.put_con(d, q)
            handles.update(adapt.handles_of(r))
    if prm is not None:
        d.table_remove(S.PARAMS, prm["name"])
        q = dict(prm)
        q["name"] = new
        S.put_param(d, q)
    touch(d, handles)
    mark(d)
    return {"old": old, "new": new}


def listing(d) -> dict:
    scope = S.Scope(d)
    rows = []
    for r in S.dim_records(d):
        row = {"name": r["label"], "expr": r.get("expr") or "", "type": r["kind"], "group": "dimensional", "driving": bool(r.get("driving", True)), "constraint": r["id"], "sketch": r.get("sketch", ""), "unit": "deg" if r["kind"] == "angle" else ""}
        try:
            row["value"] = scope.lookup(r["label"])
            row["error"] = ""
        except X.ExprError as err:
            row["value"] = None
            row["error"] = str(err)
        row["shown"] = "error" if row["value"] is None else "%.4f" % row["value"]
        rows.append(row)
    for p in S.user_params(d):
        row = {"name": p["name"], "expr": p.get("expr") or "", "type": "User", "group": "user", "unit": p.get("unit") or "", "comment": p.get("comment") or "", "driving": True, "constraint": None, "sketch": ""}
        try:
            row["value"] = scope.lookup(p["name"])
            row["error"] = ""
        except X.ExprError as err:
            row["value"] = None
            row["error"] = str(err)
        row["shown"] = "error" if row["value"] is None else row["value"] if isinstance(row["value"], str) else "%.4f" % U.from_base(d, row["value"], row["unit"])
        rows.append(row)
    return {"parameters": rows, "dimensional": [r for r in rows if r["group"] == "dimensional"], "user": [r for r in rows if r["group"] == "user"]}


def status(d, sketch=None, handles=None) -> dict:
    sk_rec = S.get_sketch(d, sketch) if sketch else None
    if sketch and sk_rec is None:
        raise S.ParamError("There is no sketch named %s." % sketch)
    if sketch:
        net = adapt.load(d, sketch=sketch)
    elif handles:
        net = adapt.load(d, seeds=list(handles))
    else:
        net = adapt.load(d, everything=True)
    rep = net.sk.solve(analyse=True)
    stat = net.entity_status(rep)
    ents = {}
    mine = set(S.members(d, sk_rec)) if sk_rec else set()
    for h, v in stat.items():
        st = v["status"]
        if st == "unconstrained":
            st = "under" if h in mine else "none"
        ents[h] = {"status": st, "dof": min(v["dof"], rep.dof) if h in mine else v["dof"]}
    for h in (S.members(d, sk_rec) if sk_rec else []):
        ents.setdefault(h, {"status": "under", "dof": 0})
    dangling = [r["id"] for r in S.constraints(d) if r.get("dangling") and (not sketch or r.get("sketch") == sketch)]
    over = bool(rep.redundant) or not rep.ok
    if over:
        overall = "over"
    elif sk_rec is not None and ents and rep.dof == 0:
        overall = "fully"
    elif sk_rec is None and rep.dof == 0 and rep.status == "fully":
        overall = "fully"
    elif ents:
        overall = "under"
    else:
        overall = "none"
    red = []
    for r in rep.redundant:
        if r["id"] >= S.IMPLICIT_BASE:
            continue
        red.append(explain.item(d, net, r["id"]))
        red[-1]["duplicates"] = [explain.item(d, net, x["id"]) for x in r["duplicates"] if x["id"] < S.IMPLICIT_BASE]
    conflicts = [explain.item(d, net, c["id"]) for c in rep.conflicts]
    return {"status": overall, "dof": rep.dof, "entities": {str(h): v for h, v in ents.items()}, "redundant": red, "conflicts": conflicts, "dangling": dangling, "constraints": len(net.recs), "ms": round(rep.ms, 3), "sketch": sketch or "",
            "fixes": fixes(d, ents, red, conflicts, dangling, rep.dof)}


FREE_HINTS = {
    "line": "make it horizontal or vertical, give its length, and fix or dimension one end",
    "lwpolyline": "dimension its segments and fix or dimension one corner",
    "circle": "give its radius and fix or dimension its centre",
    "arc": "give its radius and angle and fix or dimension its centre",
    "ellipse": "give both axes and fix or dimension its centre",
    "point": "fix it or dimension it to geometry that is already placed",
    "spline": "fix or dimension its control points",
}


def fixes(d, ents: dict, red: list, conflicts: list, dangling: list, most: int) -> list:
    out = []
    for c in conflicts:
        out.append({"kind": "conflict", "constraint": c["id"], "handles": c["handles"], "text": "Remove or change %s: it cannot hold together with the others." % (c["label"] or c["text"])})
    for r in red:
        out.append({"kind": "redundant", "constraint": r["id"], "handles": r["handles"], "text": "Remove %s, or make it a driven dimension: the others already fix it." % (r["label"] or r["text"])})
    for cid in dangling:
        out.append({"kind": "dangling", "constraint": cid, "handles": [], "text": "Delete constraint #%s: its geometry is gone." % cid})
    for h, v in sorted(ents.items(), key=lambda kv: -kv[1]["dof"]):
        if v["status"] not in ("under", "none") or v["dof"] <= 0:
            continue
        e = d.get(int(h))
        kind = getattr(e, "kind", "") if e is not None else ""
        hint = FREE_HINTS.get(kind, "add constraints or dimensions to it")
        ways = min(v["dof"], most) or v["dof"]
        out.append({"kind": "under", "handles": [int(h)], "dof": ways, "text": "%s %s can still move in %d way%s: %s." % (adapt.KIND_NAMES.get(kind, kind).capitalize() or "Entity", h, ways, "" if ways == 1 else "s", hint)})
        if len(out) >= 50:
            break
    return out
