"""Project phases: when an element is built and when it is taken down, and which state of the building is shown."""
from app.building import model as M

FIRST = (("P1", "Existing"), ("P2", "New construction"))
FILTERS = {"all": ("existing", "new", "demolish", "temporary"), "complete": ("existing", "new"), "before": ("existing", "demolish"), "changes": ("new", "demolish", "temporary")}
MOST = 40


def plain() -> dict:
    return {"list": [{"id": i, "name": n} for i, n in FIRST], "now": "P2", "filter": "all"}


def of(h: dict) -> dict:
    return h["options"].get("phases") or plain()


def ready(h: dict) -> dict:
    """The phases, made on first use; every element then says when it is built and taken down."""
    p = h["options"].get("phases")
    if p is None:
        p = h["options"]["phases"] = plain()
        for e in h["elements"].values():
            e.update(_from_status(p, e.get("status") or "new"))
    return p


def _rank(p: dict, pid) -> int:
    for i, x in enumerate(p["list"]):
        if x["id"] == pid:
            return i
    raise M.BuildingError("There is no phase %s. The phases are %s." % (pid, ", ".join("%s %s" % (x["id"], x["name"]) for x in p["list"])))


def _from_status(p: dict, status: str) -> dict:
    now = _rank(p, p["now"])
    before = p["list"][max(0, now - 1)]["id"]
    out = {"phase": before if status in ("existing", "demolish") else p["now"]}
    if status in ("demolish", "temporary"):
        out["demolished"] = p["now"]
    return out


def span(h: dict, e: dict) -> tuple:
    """The places of the phases in which an element is built and taken down; the second is None while it stays."""
    p = of(h)
    row = e if e.get("phase") else _from_status(p, e.get("status") or "new")
    order = {x["id"]: i for i, x in enumerate(p["list"])}
    c, d = order.get(row["phase"], 0), row.get("demolished")
    return c, order.get(d) if d else None


def state(h: dict, e: dict, at: int | None = None) -> str:
    """new, existing, demolish or temporary in a phase; empty when the element is not there then."""
    p = of(h)
    v = _rank(p, p["now"]) if at is None else at
    c, d = span(h, e)
    if c > v or (d is not None and d < v):
        return ""
    if d == v:
        return "temporary" if c == v else "demolish"
    return "new" if c == v else "existing"


def shown(h: dict, e: dict) -> bool:
    p = h["options"].get("phases")
    return p is None or state(h, e) in FILTERS[p["filter"]]


def together(h: dict, e: dict, other: dict) -> bool:
    """Whether another element stands when this one is finished."""
    c, _ = span(h, e)
    oc, od = span(h, other)
    return oc <= c and (od is None or od > c)


def take(h: dict, raw: dict, e: dict) -> None:
    """Phase and status of an element: the phase counts, and an element that names only a status takes the phases it stands for."""
    if (raw.get("phase") or raw.get("demolished")) and h["options"].get("phases") is None:
        ready(h)
    p = h["options"].get("phases")
    if p is None:
        return
    row = {"phase": raw["phase"], "demolished": raw.get("demolished")} if raw.get("phase") else {**_from_status(p, e["status"]), **({"demolished": raw["demolished"]} if raw.get("demolished") else {})}
    c = _rank(p, str(row["phase"]))
    e["phase"] = p["list"][c]["id"]
    if row.get("demolished"):
        if _rank(p, str(row["demolished"])) < c:
            raise M.BuildingError("An element cannot be demolished in a phase before the one it is built in.")
        e["demolished"] = str(row["demolished"])
    e["status"] = _status(h, e)


def _status(h: dict, e: dict) -> str:
    got = state(h, e)
    return got or ("demolish" if span(h, e)[1] is not None and span(h, e)[1] < _rank(of(h), of(h)["now"]) else "new")


def restate(h: dict) -> None:
    for e in h["elements"].values():
        e["status"] = _status(h, e)


def _name(p: dict, name, skip: str = "") -> str:
    name = str(name or "").strip()[:60]
    if not name:
        raise M.BuildingError("A phase needs a name.")
    if any(x["name"].lower() == name.lower() and x["id"] != skip for x in p["list"]):
        raise M.BuildingError("There is already a phase called %s." % name)
    return name


def add(h: dict, name: str, after: str = "") -> dict:
    p = ready(h)
    if len(p["list"]) >= MOST:
        raise M.BuildingError("A building holds at most %d phases." % MOST)
    n = max(int(x["id"][1:]) for x in p["list"]) + 1
    row = {"id": "P%d" % n, "name": _name(p, name)}
    p["list"].insert(_rank(p, after) + 1 if after else len(p["list"]), row)
    restate(h)
    return row


def rename(h: dict, pid: str, name: str) -> dict:
    p = ready(h)
    row = p["list"][_rank(p, pid)]
    row["name"] = _name(p, name, pid)
    return row


def remove(h: dict, pid: str) -> dict:
    """What was built or taken down in the phase goes to the phase before it, or to the next one when it was the first."""
    p = ready(h)
    k = _rank(p, pid)
    if len(p["list"]) == 1:
        raise M.BuildingError("A building keeps at least one phase.")
    into = p["list"][k - 1 if k else 1]["id"]
    n = 0
    for e in h["elements"].values():
        hit = [x for x in ("phase", "demolished") if e.get(x) == pid]
        n += bool(hit)
        e.update({x: into for x in hit})
    p["list"].pop(k)
    if p["now"] == pid:
        p["now"] = into
    restate(h)
    return {"removed": pid, "into": into, "elements": n}


def show(h: dict, phase: str = "", keep: str = "") -> dict:
    """The phase that is worked in, and what of it is drawn, counted and exported."""
    p = ready(h)
    if keep:
        if keep not in FILTERS:
            raise M.BuildingError("Show one of %s." % ", ".join(FILTERS))
        p["filter"] = keep
    if phase:
        p["now"] = p["list"][_rank(p, phase)]["id"]
        restate(h)
    return summary(h)


def give(h: dict, ids: list, phase=None, demolished=None) -> list:
    """Sets when elements are built or taken down; what they carry goes along. An empty demolished keeps them standing."""
    ready(h)
    done = []
    for i in ids:
        e = M.get(h, str(i))
        for x in [e, *(c for c in h["elements"].values() if c.get("host") == e["id"] and (phase or demolished) and (demolished or c.get("phase") == e.get("phase")))]:
            v = {k: x.get(k) for k in ("phase", "demolished")}
            if phase:
                v["phase"] = str(phase)
            if demolished is not None:
                v["demolished"] = str(demolished) or None
            M.edit(h, x["id"], v)
            done.append(x["id"])
    return list(dict.fromkeys(done))


def wanted(h: dict, v: dict) -> dict:
    """The phase and filter that a view of a sheet keeps, checked; nothing when it shows what the building shows."""
    p, out = of(h), {}
    if v.get("phase"):
        out["phase"] = p["list"][_rank(p, str(v["phase"]))]["id"]
    if v.get("phase_filter"):
        if v["phase_filter"] not in FILTERS:
            raise M.BuildingError("Show one of %s." % ", ".join(FILTERS))
        out["phase_filter"] = str(v["phase_filter"])
    return out


def view(h: dict, opts: dict) -> dict:
    """The same building as a view with its own phase and filter sees it; the building itself stays as it is. A phase that is gone counts as the present one."""
    if not opts.get("phase") and not opts.get("phase_filter"):
        return h
    p = of(h)
    own = {**p, "now": opts["phase"] if any(x["id"] == opts.get("phase") for x in p["list"]) else p["now"], "filter": opts.get("phase_filter") or p["filter"]}
    if own["filter"] not in FILTERS:
        raise M.BuildingError("Show one of %s." % ", ".join(FILTERS))
    out = {**h, "options": {**h["options"], "phases": own}, "elements": {}}
    for i, e in h["elements"].items():
        row = e if e.get("phase") else {**e, **_from_status(p, e.get("status") or "new")}
        out["elements"][i] = {**row, "status": _status(out, row)}
    return out


def summary(h: dict) -> dict:
    p = of(h)
    n = {x["id"]: [0, 0] for x in p["list"]}
    ids = [x["id"] for x in p["list"]]
    for e in h["elements"].values():
        c, d = span(h, e)
        n[ids[c]][0] += 1
        if d is not None:
            n[ids[d]][1] += 1
    return {"now": p["now"], "filter": p["filter"], "filters": list(FILTERS), "list": [{**x, "built": n[x["id"]][0], "demolished": n[x["id"]][1]} for x in p["list"]]}
