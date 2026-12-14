from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.routers.bim import _edit, _read
from app.structure import design as DS
from app.structure import frame as F

router = APIRouter(tags=["structure"])


class OptionsBody(BaseModel):
    family: Optional[str] = None
    materials: Optional[dict[str, dict[str, Any]]] = None
    members: Optional[dict[str, dict[str, Any]]] = None
    replace: bool = False


def _material_options(mod, family: str) -> list:
    fn = getattr(mod, "options", None)
    if callable(fn):
        return fn(family)
    return [{k: v for k, v in o.items() if k != "family"} for o in getattr(mod, "OPTIONS", []) if o.get("family") in (None, "both", family)]


def _generic(mod, k: str, v, family: str):
    o = next((o for o in _material_options(mod, family) if o["key"] == k), None)
    if o is None:
        raise ValueError("%s is not a design setting." % k)
    if o["kind"] == "choice":
        for c in o["choices"]:
            if str(c) == str(v):
                return c
        raise ValueError("%s is one of %s." % (o["label"], ", ".join(str(c) for c in o["choices"])))
    if o["kind"] == "bool":
        if isinstance(v, bool) or str(v).lower() in ("true", "false", "1", "0", "yes", "no"):
            return v if isinstance(v, bool) else str(v).lower() in ("true", "1", "yes")
        raise ValueError("%s is true or false." % o["label"])
    x = float(v)
    if ("min" in o and x < o["min"]) or ("max" in o and x > o["max"]) or x != x:
        raise ValueError("%s is %g to %g." % (o["label"], o.get("min", 0), o.get("max", 0)))
    if "min" not in o and not 0 <= x <= 1e6:
        raise ValueError("%s is 0 or more." % o["label"])
    return x


def _answer(S: dict) -> dict:
    family = DS.family_of(S)
    D = S.get("design") or {}
    mats = {"steel": DS.STEEL_OPTIONS}
    for name, mod in DS.designers().items():
        mats[name] = _material_options(mod, family)
    return {"families": list(DS.FAMILIES), "family": family, "codes": DS.codes(family), "materials": mats,
            "values": {"materials": D.get("materials") or {}, "members": D.get("members") or {}}}


def _steel(k: str, v) -> float | None:
    o = next((o for o in DS.STEEL_OPTIONS if o["key"] == k), None)
    if o is None:
        return None
    x = float(v)
    if not o["min"] <= x <= o["max"]:
        raise F.StructureError("%s is %g to %g." % (o["label"], o["min"], o["max"]))
    return x


def _clean(name: str, values: dict, family: str) -> dict:
    mods = DS.designers()
    out = {}
    for k, v in list(values.items())[:64]:
        if name in ("steel", "member"):
            x = _steel(k, v)
            if x is not None:
                out[k] = x
                continue
            if name == "steel":
                raise F.StructureError("%s is not a steel design setting." % k)
        err = None
        for m in ([mods[name]] if name in mods else list(mods.values())):
            fn = getattr(m, "validate", None)
            if not callable(fn):
                fn = (lambda mod: lambda kk, vv, ff: _generic(mod, kk, vv, ff))(m)
            try:
                out[k] = fn(k, v, family)
                err = None
                break
            except (ValueError, TypeError) as e:
                if err is None or "is not a" in str(err):
                    err = e
        else:
            if name == "member" and (err is None or "is not a" in str(err)):
                raise F.StructureError("%s is not a design setting." % k)
            raise F.StructureError(str(err) if err else "%s is not a design setting." % k)
    return out


@router.get("/docs/{doc_id}/structure/design-options")
def get_options(doc_id: str) -> dict:
    try:
        return _read(doc_id, lambda h, doc: _answer(F.header(doc.drawing)))
    except F.StructureError as err:
        raise HTTPException(400, str(err))


@router.put("/docs/{doc_id}/structure/design-options")
def put_options(doc_id: str, body: OptionsBody) -> dict:
    def run(h, doc):
        S = F.header(doc.drawing)
        D = dict(S.get("design") or {})
        if body.family is not None:
            if body.family not in DS.FAMILIES:
                raise F.StructureError("The family of design codes is EN or US.")
            D["family"] = body.family
        family = D.get("family") if D.get("family") in DS.FAMILIES else "EN"
        if body.materials is not None:
            mats = {} if body.replace else dict(D.get("materials") or {})
            for name, vals in body.materials.items():
                if name != "steel" and name not in DS.designers():
                    raise F.StructureError("Design settings are for %s." % ", ".join(["steel", *DS.designers()]))
                mats[name] = {**({} if body.replace else (mats.get(name) or {})), **_clean(name, vals or {}, family)}
            D["materials"] = mats
        if body.members is not None:
            mem = {} if body.replace else dict(D.get("members") or {})
            for mid, vals in list(body.members.items())[:20000]:
                mem[str(mid)] = {**({} if body.replace else (mem.get(str(mid)) or {})), **_clean("member", vals or {}, family)}
            D["members"] = mem
        S["design"] = D
        F.save(doc.drawing, S)
        return _answer(S)

    try:
        return _edit(doc_id, "STRUCTDESIGN", run)
    except F.StructureError as err:
        raise HTTPException(400, str(err))
