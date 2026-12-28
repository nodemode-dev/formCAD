"""Non-graphical objects whose fields nobody has published, such as the rotation parameter of a dynamic block. Their bits travel with the
drawing and go back into a DWG file of the same version. Only the references are taken apart, so that they follow a changed handle."""

from app.interchange.dwgcodec.bits import BitReader, BitWriter

ALSO = {"PLOTSETTINGS", "FIELDLIST", "IDBUFFER"}
PARTS = ("_mtail", "_stail")


def _handles(tail, own: int):
    """The references at the end of an object, or None when the bits are something else."""
    if not tail:
        return []
    n, data = tail
    r = BitReader(data, 0, n)
    out = []
    while n - r.pos >= 8:
        code, _k, v = r.h()
        if code not in (0, 2, 3, 4, 5, 6, 8, 0xA, 0xC) or r.pos > n:
            return None
        ref = {6: own + 1, 8: own - 1, 0xA: own + v, 0xC: own - v}.get(code, v)
        out.append({"code": code if code < 6 else 4, "ref": ref})
    return out


def opened(rec: dict):
    """A copy of the record that holds its undecoded bits as plain fields, or None when it cannot travel."""
    if rec.get("_entity"):
        return None
    try:
        refs = _handles(rec.get("_htail"), int(rec["handle"]))
    except (IndexError, ValueError):
        refs = None
    if refs is None:
        return None
    out = dict(rec)
    out["raw_body"] = bool(rec.get("_raw") or rec.get("_error"))
    out["raw_flag"] = rec.get("_strflag")
    for k in PARTS:
        if rec.get(k):
            out["raw" + k] = [int(rec[k][0]), bytes(rec[k][1])]
    out["raw_refs"] = refs
    return out


def closed(rec: dict) -> dict:
    """The record as the codec wants it."""
    if "raw_refs" not in rec:
        return rec
    out = {k: v for k, v in rec.items() if not k.startswith("raw_")}
    if rec.get("raw_body"):
        out["_raw"] = True
    if rec.get("raw_flag") is not None:
        out["_strflag"] = rec["raw_flag"]
    for k in PARTS:
        if rec.get("raw" + k):
            n, data = rec["raw" + k]
            out[k] = (int(n), bytes(data))
    out["raw_refs"] = rec["raw_refs"]
    return out


def seal(rec: dict) -> None:
    """Writes the references back into bits, once the handles that are not in the file have been cleared."""
    refs = rec.pop("raw_refs", None)
    if refs:
        w = BitWriter()
        for x in refs:
            w.h(int(x["code"]), int(x["ref"]))
        rec["_htail"] = (w.pos, w.getvalue())


def kind_of(name: str) -> str:
    return "part of a dynamic block" if name.startswith("BLOCK") else "object of another program"


def bound(items: dict, year: int) -> list:
    """Of the objects that came with a drawing, one word for each that a DWG file of another year cannot take."""
    import json

    from app.interchange import dxfobjs
    from app.interchange.dwgcodec import fromdoc

    out = []
    for kind, _owner, text in items.values():
        if kind != dxfobjs.CARRY_TYPE:
            continue
        try:
            data = json.loads("".join(str(v) for c, v in dxfobjs.parse(text) if c == 1))
            name, came = str(data["type"]), int(data.get("ver") or 2010)
        except (ValueError, KeyError, TypeError, IndexError):
            continue
        if "raw_refs" in (data.get("rec") or {}) and came != year or name in fromdoc.CARRY_SAME_ERA and fromdoc._era(came) != fromdoc._era(year):
            out.append(kind_of(name))
    return out
