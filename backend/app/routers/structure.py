import uuid
from collections import OrderedDict
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.building import model as bmodel
from app.routers.bim import _edit, _read
from app.structure import frame as F

router = APIRouter(tags=["structure"])
MODEL_ID = "A"
_cache: "OrderedDict[tuple, dict]" = OrderedDict()


class SettingsBody(BaseModel):
    tol: Optional[float] = None
    base: Optional[str] = None
    beam_ends: Optional[str] = None
    releases: Optional[dict[str, dict[str, str]]] = None
    supports: Optional[dict[str, str]] = None
    materials: Optional[dict[str, str]] = None
    scale: Optional[float] = None
    show: Optional[str] = None


class CaseBody(BaseModel):
    name: str
    kind: str = "dead"
    self_weight: bool = False
    members: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    areas: list[dict[str, Any]] = []


class ComboBody(BaseModel):
    name: str
    factors: dict[str, float]


def _change(doc_id: str, label: str, fn):
    def run(h, doc):
        S = F.header(doc.drawing)
        out = fn(S, doc)
        F.save(doc.drawing, S)
        return out

    try:
        return _edit(doc_id, label, run)
    except F.StructureError as err:
        raise HTTPException(400, str(err))


def _get(doc_id: str, fn):
    try:
        return _read(doc_id, lambda h, doc: fn(F.header(doc.drawing), doc))
    except F.StructureError as err:
        raise HTTPException(400, str(err))


def has_results(doc) -> bool:
    return bool((F.header(doc.drawing).get("results") or {}).get("raw"))


def arrays(doc) -> dict:
    S = F.header(doc.drawing)
    key = (doc.id, doc.rev)
    hit = _cache.get(key)
    if hit is None:
        hit = F.mesh(S, str(S.get("show") or ""), float(S.get("scale") or 0.0))
        _cache[key] = hit
        while len(_cache) > 4:
            _cache.popitem(last=False)
    return hit


def _summary(S: dict, doc) -> dict:
    res = S.get("results") or {}
    return {k: S[k] for k in ("tol", "base", "beam_ends", "releases", "supports", "materials", "cases", "combos", "scale")} | {
        "show": S.get("show") or "", "solved": {k: {kk: vv for kk, vv in v.items() if kk != "members"} for k, v in (res.get("summary") or {}).items()},
        "nodes": len(res.get("nodes") or []), "members": len(res.get("members") or []), "materials_known": list(F.MATERIALS), "supports_known": list(F.SUPPORTS),
        "analysis": res.get("analysis") or ("first" if res.get("summary") else ""), "analyses": list(F.ANALYSES), "buckling": F.buckling_summary(S)}


@router.get("/docs/{doc_id}/structure")
def summary(doc_id: str) -> dict:
    return _get(doc_id, _summary)


@router.get("/docs/{doc_id}/structure/model")
def analytical(doc_id: str) -> dict:
    def run(S, doc):
        m = F.build(bmodel.header(doc.drawing), S)
        return {"nodes": [[round(float(c), 1) for c in n] for n in m["nodes"]], "members": [{"id": x["id"], "kind": x["kind"], "a": x["a"], "b": x["b"], "profile": x["profile"], "material": x["mat_name"]} for x in m["members"]],
                "supports": {str(k): v for k, v in m["supports"].items()}}

    return _get(doc_id, run)


@router.put("/docs/{doc_id}/structure/settings")
def settings(doc_id: str, body: SettingsBody) -> dict:
    def run(S, doc):
        for k in ("base", "beam_ends"):
            v = getattr(body, k)
            if v is not None:
                if v not in (F.SUPPORTS if k == "base" else ("fixed", "pinned")):
                    raise F.StructureError("%s is one of %s." % (k.replace("_", " "), ", ".join(F.SUPPORTS if k == "base" else ("fixed", "pinned"))))
                S[k] = v
        if body.tol is not None:
            if not 1.0 <= body.tol <= 1000.0:
                raise F.StructureError("The joining tolerance is 1 to 1000 mm.")
            S["tol"] = body.tol
        if body.releases is not None:
            for mid, ends in body.releases.items():
                if any(v not in ("fixed", "pinned") for v in ends.values()) or any(k not in ("start", "end") for k in ends):
                    raise F.StructureError("A release sets start or end to fixed or pinned.")
            S["releases"] = {k: dict(v) for k, v in list(body.releases.items())[:20000]}
        if body.supports is not None:
            if any(v not in F.SUPPORTS for v in body.supports.values()):
                raise F.StructureError("A support is %s." % ", ".join(F.SUPPORTS))
            S["supports"] = dict(body.supports)
        if body.materials is not None:
            S["materials"] = {k: str(v)[:20] for k, v in body.materials.items()}
        if body.scale is not None:
            S["scale"] = max(0.0, float(body.scale))
        if body.show is not None:
            S["show"] = body.show[:40]
        return _summary(S, doc)

    return _change(doc_id, "STRUCTSET", run)


@router.post("/docs/{doc_id}/structure/cases")
def add_case(doc_id: str, body: CaseBody) -> dict:
    if body.kind not in F.CASE_KINDS:
        raise HTTPException(400, "A load case kind is %s." % ", ".join(F.CASE_KINDS))

    def run(S, doc):
        if len(S["cases"]) >= 50:
            raise F.StructureError("A project holds at most 50 load cases.")
        for a in body.areas:
            if float(a.get("q", 0.0)) < 0 or float(a.get("q", 0.0)) > 1000:
                raise F.StructureError("An area load is 0 to 1000 kN/m2.")
        c = {"id": "LC%d" % (len(S["cases"]) + 1 + sum(1 for x in S["cases"] if x["id"] == "LC%d" % (len(S["cases"]) + 1))), "name": body.name.strip()[:60] or "Case", "kind": body.kind,
             "self_weight": body.self_weight, "members": body.members[:5000], "nodes": body.nodes[:5000], "areas": body.areas[:500]}
        while any(x["id"] == c["id"] for x in S["cases"]):
            c["id"] = "LC" + uuid.uuid4().hex[:4]
        S["cases"].append(c)
        S["results"] = None
        return c

    return _change(doc_id, "STRUCTCASE", run)


@router.delete("/docs/{doc_id}/structure/cases/{cid}")
def drop_case(doc_id: str, cid: str) -> dict:
    def run(S, doc):
        n = len(S["cases"])
        S["cases"] = [c for c in S["cases"] if c["id"] != cid]
        if len(S["cases"]) == n:
            raise KeyError("No load case %s." % cid)
        for cb in S["combos"]:
            cb["factors"].pop(cid, None)
        S["results"] = None
        return {"removed": cid}

    return _change(doc_id, "STRUCTCASE", run)


@router.post("/docs/{doc_id}/structure/combos")
def add_combo(doc_id: str, body: ComboBody) -> dict:
    def run(S, doc):
        ids = {c["id"] for c in S["cases"]}
        bad = [k for k in body.factors if k not in ids]
        if bad or not body.factors:
            raise F.StructureError("A combination names existing load cases with a factor each%s." % ((": no " + ", ".join(bad)) if bad else ""))
        cb = {"id": "CO%d" % (len(S["combos"]) + 1), "name": body.name.strip()[:60] or "Combination", "factors": {k: float(v) for k, v in body.factors.items()}}
        while any(x["id"] == cb["id"] for x in S["combos"]):
            cb["id"] = "CO" + uuid.uuid4().hex[:4]
        S["combos"].append(cb)
        S["results"] = None
        return cb

    return _change(doc_id, "STRUCTCOMBO", run)


@router.post("/docs/{doc_id}/structure/combos/standard")
def standard_combos(doc_id: str) -> dict:
    def run(S, doc):
        g = [c["id"] for c in S["cases"] if c["kind"] == "dead"]
        q = [c["id"] for c in S["cases"] if c["kind"] in ("live", "snow")]
        w = [c["id"] for c in S["cases"] if c["kind"] == "wind"]
        if not g:
            raise F.StructureError("Add a dead load case first.")
        made = []
        for name, fg, fq, fw in (("ULS 1.35G + 1.5Q", 1.35, 1.5, 0.0), ("ULS 1.35G + 1.5W + 1.05Q", 1.35, 1.05, 1.5), ("SLS G + Q", 1.0, 1.0, 0.0)):
            if fw and not w:
                continue
            factors = {**{c: fg for c in g}, **{c: fq for c in q}, **{c: fw for c in w if fw}}
            cb = {"id": "CO%d" % (len(S["combos"]) + 1), "name": name, "factors": factors}
            S["combos"].append(cb)
            made.append(cb)
        S["results"] = None
        return {"made": made}

    return _change(doc_id, "STRUCTCOMBO", run)


@router.delete("/docs/{doc_id}/structure/combos/{cid}")
def drop_combo(doc_id: str, cid: str) -> dict:
    def run(S, doc):
        n = len(S["combos"])
        S["combos"] = [c for c in S["combos"] if c["id"] != cid]
        if len(S["combos"]) == n:
            raise KeyError("No combination %s." % cid)
        S["results"] = None
        return {"removed": cid}

    return _change(doc_id, "STRUCTCOMBO", run)


class SolveBody(BaseModel):
    analysis: str = "first"
    modes: int = 4
    case: str = ""
    segments: int = 4
    torsion: bool = False


@router.post("/docs/{doc_id}/structure/solve")
def solve(doc_id: str, body: Optional[SolveBody] = None) -> dict:
    b = body or SolveBody()
    if b.analysis not in F.ANALYSES:
        raise HTTPException(400, "The analysis is first, second or buckling.")
    if not 1 <= b.modes <= 20 or not 1 <= b.segments <= 16:
        raise HTTPException(400, "Ask for 1 to 20 buckling modes and 1 to 16 segments per member.")
    return _change(doc_id, "STRUCTSOLVE", lambda S, doc: F.solve(bmodel.header(doc.drawing), S, b.analysis, b.modes, b.case[:40], b.segments, b.torsion))


@router.get("/docs/{doc_id}/structure/results/{rid}")
def results(doc_id: str, rid: str, sort: str = "ratio", limit: int = 200) -> dict:
    def run(S, doc):
        res = S.get("results") or {}
        summ = (res.get("summary") or {}).get(rid)
        if summ is None:
            raise KeyError("No results for %s; solve first." % rid)
        rows = sorted(summ["members"], key=lambda r: -(r.get(sort) or 0) if isinstance(r.get(sort), (int, float)) else 0)
        return {**{k: v for k, v in summ.items() if k != "members"}, "members": rows[:max(1, min(limit, 20000))], "analysis": res.get("analysis") or "first",
                "second": (res.get("second") or {}).get(rid), "buckling": F.buckling_summary(S), "parts": summ.get("parts") or {}}

    return _get(doc_id, run)


@router.get("/docs/{doc_id}/structure/buckling/{rid}/{mode}")
def buckling_mode(doc_id: str, rid: str, mode: int, scale: float = 0.0) -> Response:
    from app.bim import federation

    def run(h, doc):
        return federation.encode(F.buckling_mesh(F.header(doc.drawing), rid, mode, max(0.0, float(scale))), h["origin"] or [0.0, 0.0, 0.0])

    return Response(content=_read(doc_id, run), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


class DesignBody(BaseModel):
    members: dict[str, dict[str, float]] = {}
    replace: bool = False


@router.put("/docs/{doc_id}/structure/design")
def design_settings(doc_id: str, body: DesignBody) -> dict:
    def run(S, doc):
        cur = {} if body.replace else dict((S.get("design") or {}).get("members") or {})
        for mid, v in list(body.members.items())[:20000]:
            bad = [k for k in v if k not in ("ky", "kz", "klt", "c1")]
            if bad:
                raise F.StructureError("A member's design settings are ky, kz, klt and c1, not %s." % ", ".join(bad))
            if any(not 0.0 <= float(x) <= 10.0 for k, x in v.items() if k != "c1") or not 0.5 <= float(v.get("c1", 1.0)) <= 3.0:
                raise F.StructureError("Buckling length factors are 0 to 10 (klt 0 means the member is held against lateral torsional buckling) and C1 is 0.5 to 3.")
            cur[str(mid)] = {**(cur.get(str(mid)) or {}), **{k: float(x) for k, x in v.items()}}
        S["design"] = {**(S.get("design") or {}), "members": cur}
        return S["design"]

    return _change(doc_id, "STRUCTDESIGN", run)


@router.get("/docs/{doc_id}/structure/design/{rid}")
def design_check(doc_id: str, rid: str, limit: int = 500) -> dict:
    from app.structure import design

    def run(S, doc):
        out = design.run(bmodel.header(doc.drawing), S, rid)
        out["members"] = out["members"][:max(1, min(limit, 20000))]
        out["settings"] = (S.get("design") or {}).get("members") or {}
        return out

    return _get(doc_id, run)


@router.get("/docs/{doc_id}/structure/members/{mid}")
def member(doc_id: str, mid: str, case: str = "") -> dict:
    def run(S, doc):
        rid = case or next(iter((S.get("results") or {}).get("raw") or {}), "")
        return F.member_detail(bmodel.header(doc.drawing), S, rid, mid)

    return _get(doc_id, run)
