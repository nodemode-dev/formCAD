import hashlib
import json
import re

from app.doc import blockedit, ids
from app.doc.model import MISSING, SPACE_MODEL, Drawing, block_space
from app.doc.refedit import RECORD

LINK = "TEAM"
PERSONAL = frozenset((LINK, "SNAPUNIT", "GRIDUNIT", "SNAPBASE", "SNAPANG", "LWDISPLAY", "CLAYER", "CECOLOR", "CELTYPE", "CELWEIGHT", "CELTSCALE", "TEXTSTYLE", "TEXTSIZE", "DIMSTYLE", "CMLEADERSTYLE",
                      "CTABLESTYLE", "CANNOSCALE", "ANNOAUTOSCALE", "THICKNESS", "ELEVATION", "CONSTRAINTINFER", "FILLETRAD", "CHAMFERA", "CHAMFERB", "CHAMFERC", "CHAMFERD", "CHAMMODE", "CENTEREXE",
                      "CIRCLERAD", "CMLJUST", "CMLSCALE", "CMLSTYLE", "DIMASSOC", "DONUTID", "DONUTOD", "EDGEMODE", "HPANG", "HPDLGMODE", "HPNAME", "HPSCALE", "HPASSOC", "HPSEPARATE", "HPORIGIN",
                      "HPORIGINMODE", "HPISLAND", "HPGAPTOL", "HPDRAWORDER", "HPTRANSP", "HPANNOTATIVE", "HPBOUND", "GRADNAME", "GRADCOLOR1", "GRADCOLOR2", "GRADANGLE", "GRADCENTERED", "GRADTINT",
                      "INSNAME", "OFFSETDIST", "OFFSETERASE", "OFFSETLAYER", "POLYSIDES", "PROJMODE", "REVCLOUDARCLEN", "REVCLOUDSTYLE", "REVCLOUDTYPE", "SPLINESEGS", "SPLKNOTS", "SPLMETHOD", "SPLDEGREE",
                      "TRIMEXTENDMODE", "TRIMMODE", "HELIXTURNS", "HELIXTWIST", "HELIXBASE", "HELIXTOP", "HELIXHEIGHT", "BRKBLOCK", "BRKSIZE", "BRKEXT", "PLINEWID", "PLINEGEN", "TRACEWID", "UCSNAME", "BSTOREY",
                      "UCSORG", "UCSXDIR", "UCSYDIR", "WORLDUCS", "PUCSORG", "PUCSXDIR", "PUCSYDIR", "PUCSNAME"))
OWN_TABLES = frozenset(("vports",))
OWN_PATHS = {"BIM": (("area",), ("models", "*", "path"), ("bcf", "path"), ("bcf", "server")), "REVIEW": (("sets", "*", "path"),), "SITE": (("clouds", "*", "path"),)}
XREF_OWN = ("status", "reason", "resolved", "objects")
CURRENT = {"CLAYER": ("layers", "0"), "CELTYPE": ("linetypes", "ByLayer"), "TEXTSTYLE": ("textstyles", "Standard"), "DIMSTYLE": ("dimstyles", "Standard"), "CMLEADERSTYLE": ("mleaderstyles", "Standard"), "CTABLESTYLE": ("tablestyles", "Standard")}
SPAN = 1 << 22
ID_SPAN = ids.SPAN
MAX_SLOT = 1000
IDS = re.compile(r'"[A-Za-z]{1,4}(\d{1,9})"|"(?:id|n)": (\d{1,9})\b')
COUNTERS = {name: ("next",) for name in ("ADDITIVE", "GRAPHS", "REVIEW", "INSPECTION", "SYSTEMS", "ELECTRICAL", "PERFORM", "BUILDING", "SHEETS", "BIM", "SITE", "PMI", "PARTTREE", "ECAD_PCB", "MBD", "CONCEPT", "COMPONENTS")}
COUNTERS.update({"ASSEMBLY": ("next", "next_pattern"), "MATES": ("next", "next_step")})
ID_TABLES = {"PARTTREE": ("features",), "ASSEMBLY": ("components", "patterns"), "MATES": ("mates",), "GRAPHS": ("graphs",)}


def dumps(v) -> str:
    return json.dumps(v, separators=(",", ":"), sort_keys=True, ensure_ascii=False, allow_nan=False)


class Locals:
    def __init__(self, blocks: dict):
        self.names = {k for k, r in blocks.items() if r is not None and (blockedit.is_scratch(r["name"]) or r["name"] == RECORD)}
        self.top = {k for k, r in blocks.items() if r is not None and isinstance(r.get("xref"), dict) and "|" not in k}
        self.prefixes = tuple(k + "|" for k in self.top)

    def record(self, table: str, key: str) -> bool:
        if table in OWN_TABLES:
            return True
        if table == "blocks" and key in self.names:
            return True
        return bool(self.prefixes) and table in ("blocks", "linetypes", "textstyles", "dimstyles") and key.startswith(self.prefixes)

    def space(self, name: str) -> bool:
        if not name.startswith("block:"):
            return False
        key = name[6:].casefold()
        return key in self.names or key in self.top or key.startswith("*bedit$") or bool(self.prefixes) and key.startswith(self.prefixes)


def locals_of(d) -> Locals:
    return Locals(d.tables["blocks"]._items)


def record(table: str, rec):
    if table == "blocks" and rec is not None and isinstance(rec.get("xref"), dict):
        return {**rec, "xref": {k: v for k, v in rec["xref"].items() if k not in XREF_OWN}}
    return rec


def is_counter(name: str, value) -> bool:
    return name.startswith("next") and type(value) is int


def header(name: str, value):
    if value is MISSING or name in PERSONAL:
        return MISSING
    if type(value) is dict:
        return {k: v for k, v in value.items() if not is_counter(k, v)}
    return value


def own_path(name: str, path: tuple) -> bool:
    for pat in OWN_PATHS.get(name, ()):
        if len(pat) == len(path) and all(a == "*" or a == b for a, b in zip(pat, path)):
            return True
    return False


def prune(name: str, p, at: tuple = ()):
    if name not in OWN_PATHS or p is None or p[0] != "{":
        return p
    out = {}
    for k, q in p[1].items():
        if own_path(name, at + (k,)):
            continue
        q = prune(name, q, at + (k,))
        if q is not None:
            out[k] = q
    return ["{", out] if out else None


def _strip_own(name: str, value, at: tuple = ()):
    if type(value) is not dict:
        return value
    return {k: _strip_own(name, v, at + (k,)) for k, v in value.items() if not own_path(name, at + (k,))}


def plain_header(name: str, value):
    v = header(name, value)
    if v is MISSING or name not in OWN_PATHS:
        return v
    return _strip_own(name, v)


def digest(d) -> str:
    loc = locals_of(d)
    out = hashlib.sha256()

    def feed(*parts) -> None:
        out.update(dumps(parts).encode("utf-8"))
        out.update(b"\n")

    for name in sorted(d.tables):
        if name in OWN_TABLES:
            continue
        for key, rec in d.tables[name]._items.items():
            if not loc.record(name, key):
                feed("t", name, key, record(name, rec))
    for name in sorted(d.header):
        v = plain_header(name, d.header[name])
        if v is not MISSING:
            feed("h", name, v)
    for name in sorted(d.spaces.keys()):
        if not loc.space(name):
            feed("s", name, list(d.spaces[name]))
    for h in sorted(d.ents):
        e = d.ents[h]
        if not loc.space(e.owner):
            feed("e", h, e.as_row())
    return out.hexdigest()


def _bare(name: str, p, at: tuple = ()):
    if p[0] in ("+", "="):
        return [p[0], _strip_own(name, p[1], at)]
    if p[0] == "{":
        return ["{", {k: _bare(name, q, at + (k,)) for k, q in p[1].items() if not own_path(name, at + (k,))}]
    return p


def outward(text: str) -> str:
    """The operations as they leave this computer: places of files on it are left out."""
    if not any('["h","%s"' % n in text for n in OWN_PATHS):
        return text
    return dumps([["h", o[1], _bare(o[1], o[2])] if o[0] == "h" and o[1] in OWN_PATHS else o for o in json.loads(text)])


def forget_paths(d) -> None:
    for name in OWN_PATHS:
        if name in d.header:
            d.header[name] = _strip_own(name, d.header[name])


def snapshot(d, paths: bool = True) -> dict:
    loc = locals_of(d)
    part = header if paths else plain_header
    return {
        "metric": d.metric,
        "header": {k: v for k, v in ((n, part(n, x)) for n, x in d.header.items()) if v is not MISSING},
        "tables": {n: [record(n, r) for k, r in t._items.items() if not loc.record(n, k)] for n, t in d.tables.items() if n not in OWN_TABLES},
        "spaces": [s for s in d.spaces.keys() if not loc.space(s)],
        "entities": [e.as_row() for e in d.ordered_entities() if not loc.space(e.owner)],
        "next_handle": d.next_handle,
        "tolerances": dict(d.tolerances),
        "relations": d.relations,
        "foreign": d.foreign,
        "parts": d.reserved3d["parts"], "assemblies": d.reserved3d["assemblies"], "pmi": d.reserved3d["pmi"], "graphs": d.reserved3d["graphs"],
    }


def build(data: dict) -> Drawing:
    from app.doc import container

    container.validate_document(data)
    d = Drawing.from_dict(data, owned=True)
    container.repair(d)
    by_record(d)
    return d


def by_record(d) -> None:
    if "SITE" in d.header:
        from app.site import store

        store.by_record(d)


def adopt(d, old) -> None:
    for name in PERSONAL:
        if name in old.header:
            d.header[name] = old.header[name]
    for name in OWN_TABLES:
        d.tables[name] = old.tables[name]
    d.blobs.update(old.blobs)
    d.session_hidden = {h for h in old.session_hidden if h in d.ents}
    for name in OWN_PATHS:
        mine, got = old.header.get(name), d.header.get(name)
        if type(mine) is dict and type(got) is dict:
            _carry(name, mine, got, ())


def _carry(name: str, mine: dict, got: dict, at: tuple) -> None:
    for k, v in mine.items():
        if own_path(name, at + (k,)):
            got[k] = v
        elif type(v) is dict and type(got.get(k)) is dict:
            _carry(name, v, got[k], at + (k,))


def settle_current(d) -> None:
    for name, (table, fallback) in CURRENT.items():
        cur = d.header.get(name)
        if cur is None or str(cur).casefold() in ("bylayer", "byblock"):
            continue
        if not d.tables[table].has(str(cur)):
            d.header[name] = fallback


def _slot_ids(text: str, base: int) -> int:
    top = base
    for m in IDS.finditer(text):
        n = int(m.group(1) or m.group(2))
        if base < n < base + ID_SPAN and n > top:
            top = n
    return top


def seat_header(d, name: str, slot: int) -> None:
    v = d.header.get(name)
    if type(v) is not dict or name in PERSONAL:
        return
    base, top = slot * ID_SPAN, None
    for k in {*COUNTERS.get(name, ()), *(k for k in v if is_counter(k, v[k]))}:
        cur = v.get(k)
        if type(cur) is int and base < cur < base + ID_SPAN:
            continue
        if top is None:
            top = _slot_ids(json.dumps([v, [list(d.tables[t]._items.values()) for t in ID_TABLES.get(name, ())]]), base)
        v[k] = top + 1


def reach(slot: int, origin: int) -> tuple:
    return (0, origin) if slot == 0 else (origin + (slot - 1) * SPAN, origin + slot * SPAN)


def keep_seat(d, old, slot: int, origin: int) -> None:
    lo, hi = reach(slot, origin)
    if lo < old.next_handle < hi:
        d.next_handle = max(d.next_handle, old.next_handle)
    pid = getattr(old, "pid_next", 0)
    if slot * SPAN < pid < (slot + 1) * SPAN:
        d.pid_next = max(d.pid_next, pid)
    base = slot * ID_SPAN
    for name in COUNTERS:
        a, b = old.header.get(name), d.header.get(name)
        if type(a) is dict and type(b) is dict:
            for k, v in a.items():
                if is_counter(k, v) and base < v < base + ID_SPAN:
                    b[k] = max(v, b.get(k) or 0)


def seat(d, slot: int, origin: int) -> None:
    lo, hi = reach(slot, origin)
    top = lo
    for h in d.ents:
        if lo <= h < hi and h > top:
            top = h
    d.next_handle = max(top + 1, 0x100)
    d.id_base = slot * ID_SPAN
    d.name_tag = "" if slot == 0 else "-%d" % slot
    d.tables["groups"].base = d.tables["blocks"].base = slot * ID_SPAN
    plo, phi = slot * SPAN, (slot + 1) * SPAN
    pid = plo
    for e in d.ents.values():
        if e.kind in ("solidbody", "meshbody"):
            for ids in (e.face_ids, e.edge_ids):
                for x in ids:
                    if plo < x < phi and x > pid:
                        pid = x
    d.pid_next = pid + 1
    for name in list(d.header):
        seat_header(d, name, slot)


def origin_of(d) -> int:
    top = max(d.ents, default=0)
    return (max(top, d.next_handle) // SPAN + 1) * SPAN


__all__ = ["LINK", "PERSONAL", "SPACE_MODEL", "Locals", "adopt", "block_space", "build", "digest", "dumps", "header", "keep_seat", "locals_of", "origin_of", "prune", "record", "seat", "seat_header", "settle_current", "snapshot"]
