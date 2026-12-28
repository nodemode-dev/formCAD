"""The drawings of a steel frame as one set: made in one step, brought up to date in one step, and issued with a letter on every sheet that changed."""
import hashlib
import os
import re
from datetime import datetime

from app.building import detailing as DT
from app.building import fabrication, shopview, steelhold, steelmarks
from app.building import model as M
from app.building import sheets as SH
from app.core.eastern import EASTERN

KEY = "steel_set"
KINDS = ("arrangement", "assembly", "member", "part", "bending", "bars")
FIRST = {"arrangement": 1, "assembly": 101, "part": 501}
PAPERS = ("A3", "A2", "A1")
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
TEXTS = 600


def _number(S: dict, kind: str) -> str:
    used = {s["number"] for s in S["sheets"]}
    n = FIRST[kind]
    while "S-%03d" % n in used:
        n += 1
    return "S-%03d" % n


def _fit(h: dict, S: dict, vid: str, papers: tuple, name: str) -> dict:
    """The smallest of the papers that takes the view at a readable scale."""
    v = S["views"][vid]
    start = v["scale"]
    for scale in [s for s in SH.SCALES if s >= start]:
        v["scale"] = scale
        prims = SH.view_prims(h, S, v)
        _box, w, hgt = SH._paper_box(prims, scale)
        for paper in papers:
            area = SH.sheet_area(SH._paper(paper))[2]
            if w <= area[2] - area[0] and hgt + SH.TITLE_BAND <= area[3] - area[1]:
                return SH.layout_views(h, S, [vid], paper, name)[0]
    raise SH.SheetError("%s fits on no sheet." % name)


@steelhold.steady
def one(h: dict, S: dict, eid: str, kind: str = "assembly") -> dict:
    """A sheet of its own for one member, at a scale that shows its section and its holes."""
    e, kind = M.get(h, eid), "member" if kind == "part" else kind
    if kind not in ("member", "assembly") or e["kind"] not in ("column", "beam"):
        raise M.BuildingError("A shop drawing shows a column or a beam, alone or with its plates.")
    N = steelmarks.numbers(h)
    mark = N["assembly_of"].get(eid, eid) if kind == "assembly" else N["of"].get(eid, eid)
    name = "%s %s %s" % ("Assembly" if kind == "assembly" else "Part", mark, e["profile"].get("name") or "")
    vid = SH.add_view(h, S, {"type": kind, "element": eid, "name": name.strip(), "scale": shopview.fitting(e["profile"])})["id"]
    return _fit(h, S, vid, PAPERS, name.strip())


def _views(S: dict, sheet: dict) -> list:
    return [S["views"][p["view"]] for p in sheet["views"] if p["view"] in S["views"]]


def _tidy(h: dict, S: dict) -> list:
    """Takes away the views of pieces that are gone, and the sheets of the set that are empty after that."""
    pieces = {p["name"] for P in DT.all_parts(h).values() for p in P["plates"] + P["angles"]}
    els, held = h["elements"], S.setdefault(KEY, {"sheets": {}, "issued": {}})
    live = {st["id"] for st in h["storeys"]}
    mine = {s["id"]: s for s in S["sheets"] if s["id"] in held["sheets"]}
    for sheet in mine.values():
        for v in _views(S, sheet):
            if v["type"] == "part" and v["piece"] not in pieces or v["type"] in ("assembly", "member") and v["element"] not in els or v["type"] == "arrangement" and v["storey"] not in live:
                SH.remove_view(S, v["id"])
    gone = [s for s in mine.values() if not s["views"]]
    for s in gone:
        SH.remove_sheet(S, s["id"])
    for sid in list(held["sheets"]):
        if not any(s["id"] == sid for s in S["sheets"]):
            held["sheets"].pop(sid)
            held["issued"].pop(sid, None)
    return [s["number"] for s in gone]


def make(h: dict, S: dict, paper: str = "", parts: bool = True) -> dict:
    """Every drawing the frame needs. What is there already stays on its sheet, so a second run only adds what is new."""
    if not steelmarks.steel(h):
        raise M.BuildingError("There is no steel member with a catalogue profile to draw.")
    if not ((h.get("project") or {}).get("steel_marks")) or steelmarks.numbers(h)["changed"]:
        steelmarks.number(h)
    return _make(h, S, paper, parts)


@steelhold.steady
def _make(h: dict, S: dict, paper: str, parts: bool) -> dict:
    gone = _tidy(h, S)
    held = S[KEY]["sheets"]
    N = steelmarks.numbers(h)
    made: list = []

    def keep(kind: str, sheet: dict, name: str) -> None:
        sheet["number"], sheet["name"] = _number({"sheets": [s for s in S["sheets"] if s is not sheet]}, kind), name[:80]
        held[sheet["id"]] = kind
        made.append(sheet["id"])

    drawn = {v["storey"] for s in S["sheets"] if s["id"] in held for v in _views(S, s) if v["type"] == "arrangement"}
    big = (paper,) if paper else PAPERS
    for st in h["storeys"]:
        if st["id"] in drawn or not any(e["storey"] == st["id"] for e in steelmarks.steel(h)):
            continue
        vid = SH.add_view(h, S, {"type": "arrangement", "storey": st["id"], "scale": 50})["id"]
        keep("arrangement", _fit(h, S, vid, big, "%s steel arrangement" % st["name"]), "%s steel arrangement" % st["name"])
    shown = {}
    for s in list(S["sheets"]):
        for v in _views(S, s) if s["id"] in held else []:
            if v["type"] == "assembly":
                mark = N["assembly_of"].get(v["element"])
                if mark is None or mark in shown:
                    SH.remove_view(S, v["id"])
                    SH.remove_sheet(S, s["id"])
                    held.pop(s["id"])
                    S[KEY]["issued"].pop(s["id"], None)
                    gone.append(s["number"])
                else:
                    shown[mark] = s
                    main = h["elements"][v["element"]]["profile"]["name"]
                    s["name"] = v["name"] = ("Assembly %s %s" % (mark, main))[:80]
    skipped = []
    for g in N["assemblies"]:
        if g["mark"] in shown:
            continue
        name = "Assembly %s %s" % (g["mark"], h["elements"][g["ids"][0]]["profile"]["name"])
        vid = SH.add_view(h, S, {"type": "assembly", "element": g["ids"][0], "name": name, "scale": shopview.fitting(h["elements"][g["ids"][0]]["profile"])})["id"]
        try:
            keep("assembly", _fit(h, S, vid, PAPERS, name), name)
        except SH.SheetError as err:
            S["views"].pop(vid, None)
            skipped.append("%s: %s" % (g["mark"], err))
            if len(S["sheets"]) >= SH.MAX_SHEETS:
                break
    if parts and len(S["sheets"]) < SH.MAX_SHEETS:
        got = fabrication.part_sheets(h, S, "A3", False)
        skipped += got["skipped"]
        for sid in got["sheets"]:
            keep("part", SH.sheet_of(S, sid), "Plates and angles")
    return {"sheets": len(held), "made": [SH.sheet_of(S, i)["number"] for i in made], "removed": gone, "assemblies": len(N["assemblies"]), "skipped": skipped, **_found(h)}


def _found(h: dict) -> dict:
    bad = DT.problems(h)
    return {"failing": len(bad), "problems": bad[:20]}


def _stop(h: dict, anyway: bool, what: str) -> dict:
    """The workshop gets nothing with a joint that cannot be built, unless somebody says so."""
    got = _found(h)
    if got["failing"] and not anyway:
        raise M.BuildingError("Not %s: the check finds %d faults in the joints. %s. Repair them, or say anyway." % (
            what, got["failing"], "; ".join("%s (%s): %s" % (r["connection"], " to ".join(r["members"]), r["check"]) for r in got["problems"][:3])))
    return got


def _content(h: dict, S: dict, sheet: dict) -> tuple:
    """What stands on a sheet, without its title block: a stamp of everything drawn, and the texts to say what changed."""
    got, texts = hashlib.sha1(), []

    def flat(v):
        if isinstance(v, dict):
            return tuple((k, flat(v[k])) for k in sorted(v))
        if isinstance(v, (list, tuple)):
            return tuple(flat(x) for x in v)
        return round(float(v), 1) + 0.0 if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)
    for p in sheet["views"]:
        v = S["views"].get(p["view"])
        if v is None:
            continue
        try:
            prims = SH.view_prims(h, S, v)
        except (ValueError, KeyError) as err:
            prims = [{"k": "t", "s": str(err)}]
        got.update(repr((flat(p.get("at") or []), v["scale"], v["name"], [flat(q) for q in prims])).encode())
        texts += [str(q["s"]) for q in prims if q["k"] == "t"]
    return got.hexdigest()[:20], texts[:TEXTS]


def _steel_sheets(S: dict) -> list:
    return [s for s in S["sheets"] if any(v["type"] in KINDS for v in _views(S, s))]


def _differ(old: list, new: list) -> str:
    left, more = list(old), []
    for t in new:
        if t in left:
            left.remove(t)
        else:
            more.append(t)
    said = ["now %s" % t.strip() for t in more[:2]] + ["was %s" % t.strip() for t in left[:2]]
    return "; ".join(said)[:200] or "lines or places changed"


@steelhold.steady
def status(h: dict, S: dict) -> dict:
    """Every steel sheet with its letter: new, changed since it was issued, or as issued."""
    issued = (S.get(KEY) or {}).get("issued") or {}
    rows = []
    for s in _steel_sheets(S):
        was = issued.get(s["id"])
        stamp, texts = _content(h, S, s)
        state = "new" if was is None else "issued" if was["stamp"] == stamp else "changed"
        rows.append({"id": s["id"], "number": s["number"], "name": s["name"], "revision": (was or {}).get("code", ""), "date": (was or {}).get("date", ""), "state": state, "what": _differ(was["texts"], texts) if state == "changed" else ""})
    return {"sheets": rows, **{k: sum(1 for r in rows if r["state"] == k) for k in ("new", "changed", "issued")}, **_found(h)}


def after(code: str) -> str:
    """The letter that follows; I and O are left out because they read as numbers."""
    if not code:
        return "A"
    if not all(c in LETTERS for c in code):
        return str(int(code) + 1) if code.isdigit() else code + "A"
    n = 0
    for c in code:
        n = n * len(LETTERS) + LETTERS.index(c) + 1
    out = ""
    n += 1
    while n:
        n, k = divmod(n - 1, len(LETTERS))
        out = LETTERS[k] + out
    return out


@steelhold.steady
def issue(h: dict, S: dict, text: str = "", by: str = "", date: str = "", anyway: bool = False) -> dict:
    """Gives every new or changed sheet its next letter; a sheet that is as it was issued keeps the letter it has."""
    date = str(date or datetime.now(EASTERN).strftime("%Y-%m-%d")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        raise M.BuildingError("The date of an issue is year-month-day, 2027-01-31.")
    held = S.setdefault(KEY, {"sheets": {}, "issued": {}})
    rows = [r for r in status(h, S)["sheets"] if r["state"] != "issued"]
    if not rows:
        raise M.BuildingError("No steel sheet changed since it was issued." if held["issued"] else "There are no steel sheets to issue; make the drawing set first.")
    got = _stop(h, anyway, "issued")
    out = []
    for r in rows:
        s = SH.sheet_of(S, r["id"])
        revs = s.setdefault("revisions", [])
        code = after(revs[-1]["code"] if revs else r["revision"])
        revs.append({"code": code, "date": date, "text": (str(text) or r["what"] or "First issue")[:200], "by": str(by)[:20]})
        stamp, texts = _content(h, S, s)
        held["issued"][r["id"]] = {"code": code, "date": date, "stamp": stamp, "texts": texts}
        out.append({"number": s["number"], "name": s["name"], "revision": code, "state": r["state"], "what": r["what"]})
    return {"issued": out, "date": date, **got}


@steelhold.steady
def package(h: dict, S: dict, folder: str, anyway: bool = False) -> dict:
    """What a workshop is sent, in one folder: the drawings as a PDF, a file for every piece, the plates as DXF and the lists."""
    from app.building import nc1 as NC
    from app.building import steel
    from app.core.outputs import checked
    from app.doc import xlsxwrite

    if not _steel_sheets(S):
        raise M.BuildingError("There are no steel sheets yet; make the drawing set first.")
    got = _stop(h, anyway, "written")
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as err:
        raise M.BuildingError("The folder %s cannot be made: %s." % (folder, err.strerror or err))
    name = re.sub(r"[^A-Za-z0-9._-]", "_", (h.get("project") or {}).get("name") or "steel")[:60]
    safe = lambda n: re.sub(r"[^A-Za-z0-9._-]", "_", n)
    files: dict = {"nc1": [], "dxf": []}
    ids = [s["id"] for s in _steel_sheets(S)]
    files["pdf"] = SH.publish(h, S, "pdf", checked(os.path.join(folder, name + "-drawings.pdf"), (".pdf",)), ids)["files"]
    lists = checked(os.path.join(folder, name + "-lists.xlsx"), (".xlsx",))
    xlsxwrite.write(lists, fabrication.tables(h) + ([_bars(steel.bending_schedule(h))] if any(e["kind"] == "rebar" for e in h["elements"].values()) else []))
    files["lists"] = [lists]
    for sub in ("nc1", "dxf"):
        os.makedirs(os.path.join(folder, sub), exist_ok=True)
    left: list = []
    for piece, text in NC.pieces(h, None, (h.get("project") or {}).get("name") or "FormCAD", left):
        path = checked(os.path.join(folder, "nc1", safe(piece) + ".nc1"), (".nc1",))
        with open(path, "w", encoding="ascii", errors="replace") as fh:
            fh.write(text)
        files["nc1"].append(path)
    for g in steelmarks.numbers(h)["parts"]:
        if g["what"] == "plate":
            files["dxf"].append(NC.plate_dxf({**g["piece"], "name": g["mark"]}, checked(os.path.join(folder, "dxf", safe(g["mark"]) + ".dxf"), (".dxf",))))
    return {"folder": folder, "files": files, "left": left, "count": sum(len(v) for v in files.values()), **got}


def _bars(s: dict) -> tuple:
    head = ["Member", "Bar mark", "Size", "Number", "Length m", "Shape code", "Total m", "Mass kg", *("%s mm" % k for k in s["letters"])]
    return "Bending schedule", [head] + [[r["member"], r["mark"], r["size_name"], r["number"], r["length_m"], r["shape"], r["total_m"], r["mass_kg"], *(r["dims"].get(k, "") for k in s["letters"])] for r in s["rows"]] + [["", "Total", "", "", "", "", s["total_m"], s["mass_kg"]]]
