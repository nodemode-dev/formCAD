import copy
import json
import os

from app.doc import container, layerops, purge
from app.doc import rename as RN

EXT = ".fcstandard"
FORMAT = "formcad-standards"
TABLES = ("layers", "textstyles", "dimstyles", "linetypes")
WORD = {"layers": "layer", "textstyles": "text style", "dimstyles": "dimension style", "linetypes": "linetype", "objects": "object"}
FIELDS = {
    "layers": ("color", "linetype", "lineweight", "transparency", "plot"),
    "textstyles": ("font", "big_font", "height", "width_factor", "oblique", "backwards", "upside_down", "vertical", "annotative"),
}
LABELS = {"color": "colour", "lineweight": "lineweight", "width_factor": "width factor", "big_font": "big font", "upside_down": "upside down", "plot": "plotting"}
ALWAYS = {"layers": ("0", "defpoints"), "linetypes": ("bylayer", "byblock", "continuous")}
RULES = {"unknown": True, "missing": False, "objects": False}
DRAWINGS = (".fcad", ".dxf", ".dwg", ".dwt")


class StandardsError(ValueError):
    pass


def take(d, name: str, rules=None) -> dict:
    out = {"format": FORMAT, "version": 1, "name": name, "rules": {**RULES, **{k: bool(v) for k, v in (rules or {}).items() if k in RULES}}, "map": {}}
    used = set()
    for t in TABLES:
        out[t] = [copy.deepcopy(r) for r in d.tables[t].values() if "|" not in r["name"]]
        for r in out[t]:
            r.pop("xdata", None)
    for r in out["layers"]:
        used.add(str(r.get("linetype", "")).casefold())
    return out


def load(path: str) -> dict:
    full = os.path.realpath(os.path.expanduser(str(path or "").strip().strip('"')))
    if not os.path.isfile(full):
        raise StandardsError("The standards file %s was not found." % (os.path.basename(full) or path))
    name = os.path.splitext(os.path.basename(full))[0]
    if os.path.splitext(full)[1].lower() in DRAWINGS:
        from app.sheetset import ops
        from app.sheetset.store import SheetSetError

        try:
            got = take(ops.drawing_of(full, ops.open_docs()).drawing, name)
        except SheetSetError as err:
            raise StandardsError(str(err))
        got["path"] = full
        return got
    try:
        if os.path.getsize(full) > 32 * 1024 * 1024:
            raise ValueError
        with open(full, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
        if raw.get("format") != FORMAT:
            raise ValueError
    except (OSError, ValueError, AttributeError):
        raise StandardsError("%s is not a standards file or a drawing." % os.path.basename(full))
    if int(raw.get("version") or 0) > 1:
        raise StandardsError("The standards file was written by a newer formCAD.")
    out = {"format": FORMAT, "version": 1, "name": str(raw.get("name") or name), "path": full, "rules": {**RULES, **{k: bool(v) for k, v in (raw.get("rules") or {}).items() if k in RULES}}, "map": raw.get("map") if isinstance(raw.get("map"), dict) else {}}
    for t in TABLES:
        out[t] = [r for r in raw.get(t) or [] if isinstance(r, dict) and isinstance(r.get("name"), str)]
    return out


def save(std: dict, path: str) -> str:
    full = os.path.realpath(os.path.expanduser(str(path or "").strip().strip('"')))
    if not full.lower().endswith(EXT):
        full += EXT
    if not os.path.isdir(os.path.dirname(full)):
        raise StandardsError("The folder %s does not exist." % os.path.dirname(full))
    if os.path.isfile(full):
        load(full)
    container.atomic_write(full, json.dumps({k: v for k, v in std.items() if k != "path"}, ensure_ascii=False, indent=1).encode("utf-8"))
    return full


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return bool(a) == bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)))
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return all(_same(a.get(k), b.get(k)) for k in set(a) | set(b))
    return str(a if a is not None else "").casefold() == str(b if b is not None else "").casefold()


def differences(table: str, have: dict, want: dict) -> list:
    if table == "dimstyles":
        a, b = have.get("vars", {}), want.get("vars", {})
        return [{"field": k, "have": a.get(k), "want": b[k]} for k in b if not _same(a.get(k), b[k])] + ([] if _same(have.get("annotative"), want.get("annotative")) else [{"field": "annotative", "have": bool(have.get("annotative")), "want": bool(want.get("annotative"))}])
    if table == "linetypes":
        a, b = [_plain(e) for e in have.get("elements", [])], [_plain(e) for e in want.get("elements", [])]
        return [] if _same(a, b) else [{"field": "pattern", "have": pattern(have), "want": pattern(want)}]
    return [{"field": k, "have": have.get(k), "want": want.get(k)} for k in FIELDS[table] if k in want and not _same(have.get(k), want.get(k))]


def _plain(e) -> dict:
    return {k: v for k, v in e.items() if k in ("length", "text", "shape", "scale", "rotation", "absolute", "x", "y")}


def pattern(rec) -> str:
    return ", ".join('"%s"' % e["text"] if "text" in e else "[%s]" % e["shape"] if "shape" in e else "%g" % round(float(e.get("length", 0.0)), 4) for e in rec.get("elements", [])) or "solid"


def shown(field: str, v) -> str:
    if field == "color" and isinstance(v, (int, float)):
        return str(int(v))
    if field == "lineweight" and isinstance(v, (int, float)):
        return "default" if v < 0 else "%.2f mm" % (v / 100.0)
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return "%g" % round(v, 6)
    return str(v) if v not in (None, "") else "none"


def nearest(table: str, rec: dict, std: dict) -> str:
    pick = std["map"].get(table, {}) if isinstance(std["map"].get(table), dict) else {}
    hit = next((v for k, v in pick.items() if k.casefold() == rec["name"].casefold()), None)
    names = [r["name"] for r in std[table]]
    if hit and any(n.casefold() == str(hit).casefold() for n in names):
        return hit

    def key(n):
        return "".join(c for c in n.casefold() if c.isalnum())

    same = next((n for n in names if key(n) == key(rec["name"])), None)
    if same:
        return same
    alike = [r["name"] for r in std[table] if not differences(table, rec, r)]
    if table in ("linetypes", "textstyles") and alike:
        return alike[0]
    if len(alike) == 1:
        return alike[0]
    import difflib

    close = difflib.get_close_matches(rec["name"].casefold(), [n.casefold() for n in names], 1, 0.72)
    if close:
        return next(n for n in names if n.casefold() == close[0])
    return {"layers": "0", "textstyles": "Standard", "dimstyles": "Standard", "linetypes": "Continuous"}[table]


def check(d, std: dict, ignored=()) -> list:
    out = []
    skip = set(ignored)

    def say(table, name, what, text, **kw):
        pid = "%s|%s|%s" % (table, name.casefold(), what)
        out.append({"id": pid, "table": table, "name": name, "problem": what, "text": text, "ignored": pid in skip, **kw})

    for t in TABLES:
        want = {r["name"].casefold(): r for r in std[t]}
        if not want:
            continue
        used = purge.referenced(d, t)
        always = ALWAYS.get(t, ())
        for rec in d.tables[t].values():
            name = rec["name"]
            low = name.casefold()
            if "|" in name:
                continue
            if low in want:
                diff = differences(t, rec, want[low])
                if diff:
                    say(t, name, "differs", "%s %s: %s." % (WORD[t].capitalize(), name, "; ".join("%s is %s, not %s" % (LABELS.get(x["field"], x["field"]), shown(x["field"], x["have"]), shown(x["field"], x["want"])) for x in diff[:6]) + (" and %d more" % (len(diff) - 6) if len(diff) > 6 else "")), differences=diff, used=low in used)
            elif std["rules"]["unknown"] and low not in always:
                busy = low in used
                to = nearest(t, rec, std) if busy else ""
                say(t, name, "unknown", "%s %s is not in the standard%s." % (WORD[t].capitalize(), name, ", its objects go to %s" % to if busy else " and is not used"), replace=to, used=busy)
        if std["rules"]["missing"]:
            have = {n.casefold() for n in d.tables[t].names()}
            for low, r in want.items():
                if low not in have:
                    say(t, r["name"], "missing", "%s %s of the standard is missing." % (WORD[t].capitalize(), r["name"]), used=False)
    if std["rules"]["objects"]:
        for field, plain, word in (("color", 256, "colour"), ("linetype", "bylayer", "linetype"), ("lineweight", -1, "lineweight")):
            hs = [h for h, e in d.ents.items() if not _plain_value(getattr(e, field, plain), plain) and not e.owner.startswith("block:")]
            if hs:
                say("objects", field, "own", "%d object(s) have a %s of their own instead of their layer's." % (len(hs), word), count=len(hs), handles=hs[:500], used=True)
    return out


def _plain_value(v, plain) -> bool:
    return str(v).casefold() == str(plain).casefold()


def _put(d, table, rec) -> None:
    rec = copy.deepcopy(rec)
    old = d.table_get(table, rec["name"])
    if old is not None:
        fresh = copy.deepcopy(old)
        for k, v in rec.items():
            if table == "layers" and k in ("on", "frozen", "locked", "xdata", "new_vp_freeze"):
                continue
            fresh[k] = {**fresh.get("vars", {}), **v} if k == "vars" else v
        fresh["name"] = old["name"]
        rec = fresh
    else:
        if table == "layers":
            rec.setdefault("xdata", {})
    d.table_set(table, rec)


def bring(d, std, table, name) -> str:
    rec = next((r for r in std[table] if r["name"].casefold() == str(name).casefold()), None)
    have = d.table_get(table, name)
    if have is not None:
        return have["name"]
    if rec is None:
        raise StandardsError("%s %s is not in the standard." % (WORD[table].capitalize(), name))
    if table == "layers" and rec.get("linetype"):
        needs(d, std, "linetypes", rec["linetype"])
    if table == "dimstyles":
        v = rec.get("vars", {})
        if v.get("DIMTXSTY"):
            needs(d, std, "textstyles", v["DIMTXSTY"])
        for k in ("DIMLTYPE", "DIMLTEX1", "DIMLTEX2"):
            if v.get(k):
                needs(d, std, "linetypes", v[k])
    _put(d, table, rec)
    return rec["name"]


def needs(d, std, table, name) -> None:
    if d.table_get(table, name) is None and any(r["name"].casefold() == str(name).casefold() for r in std[table]):
        bring(d, std, table, name)


def fold(d, table, old, new) -> None:
    if table == "layers":
        layerops.merge_layers(d, [old], new)
        return
    keep = copy.deepcopy(d.table_get(table, new))
    d.table_remove(table, new)
    RN.rename(d, {"textstyles": "textstyle", "dimstyles": "dimstyle", "linetypes": "linetype"}[table], old, keep["name"])
    d.table_set(table, keep)
    if table == "textstyles":
        for rec in list(d.tables["tablestyles"].values()):
            if any(str(c.get("text_style", "")).casefold() == old.casefold() for c in rec.get("cell_styles", [])):
                for c in d.modify_record("tablestyles", rec["name"])["cell_styles"]:
                    if str(c.get("text_style", "")).casefold() == old.casefold():
                        c["text_style"] = keep["name"]
        for h in [h for h, e in d.ents.items() if e.kind == "mleader" and str(getattr(e, "text_style", "") or "").casefold() == old.casefold()]:
            d.modify(h).text_style = keep["name"]
    if table == "dimstyles":
        for h in [h for h, e in d.ents.items() if e.kind == "leader" and str(getattr(e, "style", "")).casefold() == old.casefold()]:
            d.modify(h).style = keep["name"]
    if table == "linetypes":
        for rec in list(d.tables["dimstyles"].values()):
            if any(str(rec["vars"].get(k, "")).casefold() == old.casefold() for k in ("DIMLTYPE", "DIMLTEX1", "DIMLTEX2")):
                v = d.modify_record("dimstyles", rec["name"])["vars"]
                for k in ("DIMLTYPE", "DIMLTEX1", "DIMLTEX2"):
                    if str(v.get(k, "")).casefold() == old.casefold():
                        v[k] = keep["name"]


def fix(d, std: dict, ids=None, replace=None) -> dict:
    done, left = [], []
    order = {"differs": 0, "missing": 1, "unknown": 2, "own": 3}
    replace = replace or {}
    todo = [p for p in check(d, std) if ids is None or p["id"] in ids]
    if ids is not None:
        known = {p["id"] for p in todo}
        gone = [i for i in ids if i not in known]
        if gone and not todo:
            raise StandardsError("That problem is not in the drawing any more; check again.")
    todo.sort(key=lambda p: (order[p["problem"]], {"linetypes": 0, "textstyles": 1, "layers": 2, "dimstyles": 3, "objects": 4}[p["table"]]))
    if any(p["problem"] == "unknown" for p in todo):
        todo.sort(key=lambda p: (order[p["problem"]], {"layers": 0, "dimstyles": 1, "textstyles": 2, "linetypes": 3, "objects": 4}[p["table"]] if p["problem"] == "unknown" else 0))
    for p in todo:
        t, name = p["table"], p["name"]
        try:
            if p["problem"] in ("differs", "missing"):
                rec = next(r for r in std[t] if r["name"].casefold() == name.casefold())
                if t == "layers" and rec.get("linetype"):
                    needs(d, std, "linetypes", rec["linetype"])
                if t == "dimstyles" and rec.get("vars", {}).get("DIMTXSTY"):
                    needs(d, std, "textstyles", rec["vars"]["DIMTXSTY"])
                _put(d, t, rec) if p["problem"] == "differs" else bring(d, std, t, name)
            elif p["problem"] == "own":
                plain = {"color": 256, "linetype": "ByLayer", "lineweight": -1}[name]
                for h in [h for h, e in d.ents.items() if not _plain_value(getattr(e, name, plain), plain) and not e.owner.startswith("block:")]:
                    if not d.layer_locked(d.ents[h].layer):
                        setattr(d.modify(h), name, plain)
            elif name.casefold() not in purge.referenced(d, t):
                if t == "layers":
                    layerops.delete_layers(d, [name])
                else:
                    d.table_remove(t, name)
            else:
                to = replace.get(p["id"]) or p["replace"] or nearest(t, d.table_get(t, name), std)
                fold(d, t, name, bring(d, std, t, to))
            done.append(p["id"])
        except (StandardsError, RN.RenameError, layerops.LayerError) as err:
            left.append({"id": p["id"], "why": str(err)})
    return {"fixed": done, "left": left}
