"""Views, sheets and schedules of a Revit project as FormCAD's own, with their level, scale, cut, crop and the notes that
stand in them. What has no equal is counted by name for the report."""

import math
import re

import numpy as np

from app.building import designer
from app.building import model as M
from app.building import sheets as SH
from app.doc import papers
from app.interchange.revit import names as N
from app.interchange.revit.decode import bare, ident

FOOT = N.FOOT
VIEWS = ("DBViewPlan", "DBViewSection", "DBView3d")
OWNED = ("TextNote", "LinearDimString", "IndependentTag", "ScheduleInstance", "SpotElevation", "FamilyInstance")
FAULTS = (SH.SheetError, M.BuildingError, designer.DesignerError, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError)
TITLE_BLOCK = -2000280
DETAIL = {1: "coarse", 2: "medium", 3: "fine"}
COUNT, LEVEL_FIELDS, ROOM_FIELDS = -1152353, (-1002062, -1006916, -1012014, -1114317), {-1006900: "name", -1006901: "number", -1006902: "area_m2", -1006921: "volume_m3"}
SOURCES = {-2000011: "wall", -2000014: "window", -2000023: "door", -2000160: "space", -2000032: "slab", -2000035: "roof", -2000038: "ceiling", -2001330: "column", -2001320: "beam", -2009000: "rebar"}
PAD, HIDDEN = 4.0, ("fonttbl", "colortbl", "stylesheet", "info", "pict", "generator", "listtable", "listoverridetable")
SIDES = {(0, -1): "south", (0, 1): "north", (1, 0): "east", (-1, 0): "west"}


def plain(raw) -> str:
    """The words of a note stored as rich text."""
    raw = bare(raw)
    if isinstance(raw, (list, tuple)):
        raw = bytes(int(b) & 255 for b in raw)
    if not isinstance(raw, (bytes, bytearray)):
        return ""
    text = bytes(raw).split(b"\0")[0].decode("latin-1")[:200000]
    out, stack, quiet, skip = [], [], False, 0
    for m in re.finditer(r"\\'([0-9a-fA-F]{2})|\\([a-z]+)(-?\d+)? ?|\\(.)|([{}])|[\r\n]+|([^\\{}\r\n])", text, re.S):
        code, word, num, sign, brace, char = m.groups()
        if brace == "{":
            stack.append(quiet)
        elif brace == "}":
            quiet = stack.pop() if stack else False
        elif sign == "*" or word in HIDDEN:
            quiet = True
        elif quiet:
            continue
        elif word in ("par", "line"):
            out.append("\n")
        elif word == "tab":
            out.append(" ")
        elif word == "u" and num:
            out.append(chr(int(num) % 65536))
            skip = 1
        elif code or char or (sign and sign in "\\{}"):
            if skip:
                skip -= 1
                continue
            out.append(bytes([int(code, 16)]).decode("cp1252", "replace") if code else char or sign)
    return re.sub(r"[ \t]+\n", "\n", "".join(out)).strip()


class Views:
    def __init__(self, d, build, report):
        self.d = d
        self.b = build
        self.f = build.f
        self.h = build.h
        self.report = report
        self.S = SH.blank()
        self.ids = {}
        self.frames = {}
        self.left = {}
        self.count = {"views": 0, "schedules": 0, "sheets": 0, "notes": 0, "dimensions": 0, "tags": 0}
        self.names = set()

    def skip(self, what: str) -> None:
        self.left[what] = self.left.get(what, 0) + 1

    def run(self) -> dict:
        lists = {}
        for num in self.f.reader.raw:
            k = self.f.kind(num)
            if "DBView" in k or k[0] == "Viewport" or (k[0] in OWNED and num in self.f.reader.own):
                lists.setdefault("view" if "DBView" in k else k[0], []).append(num)
        sheets = []
        for num in lists.get("view", ()):
            o = self.f.get(num)
            if o is None or ident(o.get("m_famId")) != -1:
                continue
            kind = self.f.kind(num)[0]
            if o.get("m_sheetNumber") and kind == "DBViewDrafting":
                sheets.append((num, o))
                continue
            if kind in ("DBViewProject", "DBViewAnonDrafting"):
                continue
            viewer = self.f.get(ident(o.get("m_viewerId"))) if ident(o.get("m_viewerId")) > 0 else None
            if viewer is None or ident(viewer.get("m_dbViewId")) != num:
                if ident(o.get("m_viewerId")) == -1 and kind in VIEWS:
                    self.skip("view template")
                continue
            try:
                if kind == "DBViewPlan":
                    self.plan(num, o, viewer)
                elif kind == "DBViewSection":
                    self.section(num, o, viewer)
                elif kind == "DBView3d":
                    self.space(num, o, viewer)
                elif kind == "DBViewSchedule":
                    self.schedule(num, o)
                elif kind in ("DBViewDrafting", "DBViewRendering", "DBViewLegend", "PanelScheduleView"):
                    self.skip({"DBViewDrafting": "drafting view", "DBViewRendering": "rendering", "DBViewLegend": "legend", "PanelScheduleView": "panel schedule"}[kind])
            except FAULTS as err:
                self.report.note('The view "%s" was left out: %s' % (self.view_name(o), str(err) or type(err).__name__))
                self.skip("view")
        self.notes(lists)
        self.sheets(sheets, lists)
        if self.S["views"] or self.S["sheets"]:
            p = self.b.m.project
            for k, field in (("client", "client"), ("number", "number"), ("date", "issue"), ("status", "status"), ("author", "author"), ("organization", "office")):
                if p.get(k):
                    self.S["titles"][field] = str(p[k])[:120]
            SH.save(self.d, self.S)
        return self.count

    # views

    @staticmethod
    def view_name(o) -> str:
        return str(o.get("m_viewName") or "View")

    def named(self, o) -> str:
        """A view's name, with its kind when another view has the same one."""
        n = self.view_name(o)[:80]
        if n in self.names:
            n = ("%s (%s)" % (n[:50], self.f.label(ident(o.get("m_dbViewTypeId"))) or "view"))[:80]
        base, k = n, 2
        while n in self.names:
            n = "%s %d" % (base[:75], k)
            k += 1
        self.names.add(n)
        return n

    def scale(self, o) -> tuple:
        """The nearest scale that FormCAD draws, and the stored one."""
        s = 1.0 / float(o.get("m_scale") or 0.01)
        near = min(SH.SCALES, key=lambda x: abs(math.log(x / s)))
        if abs(near - s) > 0.01 * s:
            self.report.note('The view "%s" has the scale 1:%g; it is drawn at 1:%d.' % (self.view_name(o), round(s, 3), near))
        return near, s

    def base(self, o) -> dict:
        d = DETAIL.get(self.f.plain(o, -1011002))
        gone = {ident(c) for f in o.get("m_oaDrawFilters") or () if f is not None and "m_categoryIds" in f for c in f["m_categoryIds"]}
        without = sorted({N.CATEGORIES[c] for c in gone if c in N.CATEGORIES})
        return {"name": self.named(o), "scale": self.scale(o)[0], "tags": False, "dims": False, "grids": -2000220 not in gone, **({"without": without} if without else {}), **({"detail": d} if d else {})}

    @staticmethod
    def crop(viewer) -> list | None:
        """Left, low, right and high of the crop in feet, in the view's own directions from its own origin."""
        s = viewer.get("m_boundedSpace") or {}
        on, off = s.get("m_boundActive"), s.get("m_boundOffset")
        if not s.get("m_isOn") or not on or not all(on[0]) or not all(on[1]):
            return None
        (x1, x0), (y1, y0) = off[0], off[1]
        return [float(x0), float(y0), float(x1), float(y1)] if x1 > x0 and y1 > y0 else None

    def add(self, num: int, raw: dict, frame: dict) -> None:
        v = SH.add_view(self.h, self.S, raw)
        self.ids[num] = v["id"]
        self.frames[num] = {**frame, "scale": v["scale"]}
        self.count["views"] += 1

    def plan(self, num: int, o, viewer) -> None:
        level = ident(o.get("m_genElemId"))
        sid = self.b.levels.get(level)
        if sid is None:
            raise ValueError("it shows no level")
        x, y = np.asarray(o["m_horzDir"], float), np.asarray(o["m_vertDir"], float)
        z = M.storey(self.h, sid)["elevation"]
        raw = {**self.base(o), "type": "plan", "storey": sid}
        r = o.get("m_pPlanViewRange2") or {}
        at = ident((r.get("m_levelIds") or [-1])[0])
        cut = (self.b.m.levels[at][1] if at in self.b.m.levels else z / FOOT) * FOOT + float((r.get("m_offsets") or [4.0])[0]) * FOOT - z
        if cut < 1.0:
            raise ValueError("it is cut below its level")
        raw["cut"] = round(cut, 3)
        kind = o.get("m_planViewType")
        if kind == 2:
            raw["look"] = "up"
        frame = {"kind": "plan", "origin": (0.0, 0.0)}
        c = self.crop(viewer)
        org = np.asarray(viewer["m_boundedSpace"]["m_orig"], float) if c else None
        if abs(x[0] - 1.0) < 1e-6 and abs(y[1] - 1.0) < 1e-6:
            if c:
                raw["crop"] = [round((v + org[i % 2]) * FOOT, 3) for i, v in enumerate(c)]
                frame["origin"] = (float(org[0]) * FOOT, float(org[1]) * FOOT)
        else:
            self.report.note('The view "%s" is turned on its sheet; it stands upright here, without its crop.' % self.view_name(o))
        self.add(num, raw, frame)

    def section(self, num: int, o, viewer) -> None:
        u, up, out = (np.asarray(o[k], float) for k in ("m_horzDir", "m_vertDir", "m_viewDir"))
        if abs(up[2] - 1.0) > 1e-6 or abs(u[2]) > 1e-6:
            raise ValueError("it does not look level")
        s = viewer["m_boundedSpace"]
        org = np.asarray(s["m_orig"], float)
        (x1, x0), (y1, y0), (far, _near) = s["m_boundOffset"]
        p0, p1 = org + u * float(x0), org + u * float(x1)
        deep = float(far) * FOOT if s["m_boundActive"][2][0] else 1e5
        look = "elevation" if o.get("m_sectionViewType") == 2 or "InteriorElev" in "".join(viewer_kind(self, viewer)) else "section"
        raw = {**self.base(o), "type": look, "p0": [round(float(c) * FOOT, 3) for c in p0[:2]], "p1": [round(float(c) * FOOT, 3) for c in p1[:2]], "depth": round(min(max(deep, 10.0), 1e6), 3)}
        if look == "elevation":
            raw["side"] = SIDES[(int(round(out[0])), 0) if abs(out[0]) >= abs(out[1]) else (0, int(round(out[1])))]
        c = self.crop(viewer)
        if c:
            raw["crop"] = [0.0, round((org[2] + c[1]) * FOOT, 3), round((c[2] - c[0]) * FOOT, 3), round((org[2] + c[3]) * FOOT, 3)]
        self.add(num, raw, {"kind": "upright", "p0": p0, "u": u, "origin": (-float(x0) * FOOT, float(org[2]) * FOOT)})

    def space(self, num: int, o, viewer) -> None:
        if viewer.get("m_projMethodType") != 1:
            self.skip("perspective view")
            return
        d = np.asarray(o["m_viewDir"], float)
        tilt = math.degrees(math.asin(max(-1.0, min(1.0, d[2]))))
        if not 5.0 <= tilt <= 85.0:
            self.skip("3D view that looks level, straight down or up")
            return
        self.add(num, {**self.base(o), "type": "axon", "azimuth": round(math.degrees(math.atan2(d[1], d[0])), 4), "altitude": round(tilt, 4)}, {"kind": "space"})

    # schedules

    def schedule(self, num: int, o) -> None:
        sc = find(o, "ScheduleSchema")
        cat = ident(sc["m_categoryId"])
        name = self.view_name(o)[:80]
        source = SOURCES.get(cat, "element")
        label = self.b.f.category_name(cat)
        mine = [e for e in self.h["elements"].values() if (e["kind"] == source if source != "element" else (e.get("psets") or {}).get("Element", {}).get("Category") == label)]
        if source != "element" and label:
            others = any((e.get("psets") or {}).get("Element", {}).get("Category") == label and e["kind"] != source for e in self.h["elements"].values())
            if others:
                source = "element"
                mine = [e for e in self.h["elements"].values() if (e.get("psets") or {}).get("Element", {}).get("Category") == label]
        if not mine:
            self.skip("schedule of things that are not in this model")
            return
        fields, keys, lost = [], {}, []
        for fid, f in zip([ident(x) for x in sc.get("m_fieldIds") or ()], sc.get("m_pFields") or ()):
            pid = ident(f.get("m_paramElemId"))
            key = self.column(pid, mine, source)
            head = str(f.get("m_columnHeading") or "")[:60]
            if key is None:
                lost.append(head)
                continue
            keys[fid] = key
            if not f.get("m_hidden"):
                fields.append({"key": key, "label": head or key, "total": "count" if pid == COUNT else "none"})
        if not fields:
            self.skip("schedule whose columns are not read")
            return
        filters = [{"key": "Element.Category", "op": "=", "value": label}] if source == "element" else []
        for r in sc.get("m_filterArr") or ():
            v = r.get("m_value") or {}
            key = keys.get(ident(r.get("m_fieldId")))
            want = self.f.label(ident(v.get("m_elemId"))) if v.get("m_storageType") == 4 else str(v.get("m_str") or "") if v.get("m_storageType") == 3 else None
            if r.get("m_filterType") != 2 or key is None or not want:
                lost.append("a filter")
                continue
            if key == "storey":
                sid = self.b.levels.get(ident(v.get("m_elemId")))
                want = M.storey(self.h, sid)["name"] if sid else want
            filters.append({"key": key, "op": "=", "value": want})
        sort = [{"key": keys[ident(r["m_fieldId"])], "desc": r.get("m_sortOrder") == 1} for r in sc.get("m_sortFieldArr") or () if ident(r.get("m_fieldId")) in keys]
        each = bool(sc.get("m_bInstanceSchedule", 1))
        counted = any(f["total"] == "count" for f in fields)
        S = self.h.setdefault("schedules", {})
        if len(S) >= designer.MAX_SCHEDULES:
            self.skip("schedule beyond the limit")
            return
        sid = "SC%d" % (len(S) + 1)
        S[sid] = designer.check({"id": sid, "name": name, "source": source, "fields": fields, "filters": filters, "sort": sort, "itemise": each or not (counted and sort), "group_by": sort[0]["key"] if sort and counted and not each else "",
                                 "totals": bool(sc.get("m_showGrandTotal"))})
        v = SH.add_view(self.h, self.S, {"type": "schedule", "schedule": sid, "name": self.named(o)})
        self.ids[num] = v["id"]
        self.count["schedules"] += 1
        if lost:
            self.report.note('The schedule "%s" comes without: %s.' % (name, ", ".join(dict.fromkeys(x or "a column" for x in lost))))

    def column(self, pid: int, mine: list, source: str) -> str | None:
        """The key under which FormCAD lists what a column of a stored schedule shows."""
        if pid == COUNT:
            return "id"
        if pid in LEVEL_FIELDS:
            return "storey"
        if source == "space" and pid in ROOM_FIELDS:
            return ROOM_FIELDS[pid]
        if pid in (-1002050, -1001209):
            return "Element.Type"
        if pid == -1002051:
            return "Element.Family"
        if pid == -1002052:
            return "name"
        d = self.f.definition(pid)
        if d is None:
            return None
        unit = N.unit_of(d[2]) if d[1] == "m_value" else None
        name = N.with_unit(d[0], unit[0]) if unit else d[0]
        for part in ("Parameters", "Type parameters"):
            if any(name in ((e.get("psets") or {}).get(part) or {}) for e in mine):
                return "%s.%s" % (part, name)
        return None

    # notes

    def at(self, view: int, p) -> list | None:
        """A point in space as the place it has in a view."""
        fr = self.frames.get(view)
        p = np.asarray(p, float)
        if fr is None or fr["kind"] == "space":
            return None
        if fr["kind"] == "plan":
            return [round(float(p[0]) * FOOT, 3), round(float(p[1]) * FOOT, 3)]
        return [round(float((p - fr["p0"]) @ fr["u"]) * FOOT, 3), round(float(p[2]) * FOOT, 3)]

    def note(self, view: int, raw: dict) -> bool:
        try:
            SH.add_note(self.h, self.S, self.ids[view], raw)
            return True
        except (SH.SheetError, M.BuildingError, ValueError, KeyError, TypeError):
            return False

    def text_height(self, o) -> float:
        a = (self.f.get(ident(o.get("m_attrId"))) or {}).get("m_lineAndTextAttr") or {}
        font = self.f.get(ident(a.get("m_fontId"))) or {}
        return min(max(float((font.get("m_pFont") or {}).get("m_size") or 0.0082) * FOOT, 1.0), 50.0)

    def notes(self, lists: dict) -> None:
        jobs = (("TextNote", "text note", self.words), ("LinearDimString", "dimension", self.dimension), ("IndependentTag", "tag", self.tag), ("SpotElevation", "spot elevation", lambda _view, _o: False))
        for kind, what, make in jobs:
            for num in lists.get(kind, ()):
                o = self.f.get(num) or {}
                view = ident(o.get("m_ownerDBViewId"))
                if view < 0:
                    continue
                if self.frames.get(view, {"kind": "space"})["kind"] == "space":
                    self.skip("%s on a sheet or in a view without an equal" % what)
                    continue
                try:
                    done = make(view, o)
                except FAULTS:
                    done = False
                if not done:
                    self.skip(what)

    def words(self, view: int, o) -> bool:
        p = self.at(view, o["m_orig"])
        said = plain(o.get("m_oSavedRtfData"))
        if not said:
            return False
        high = self.text_height(o)
        lead = o.get("m_leaders") or ()
        raw = {"type": "text", "s": said, "h": round(high, 3), "p": [p[0], round(p[1] - high * self.frames[view]["scale"], 3)]}
        tip = self.at(view, lead[0]["m_end"]) if len(lead) and isinstance(lead[0], dict) and "m_end" in lead[0] else None
        if tip:
            raw.update(to={"t": "view", "p": tip}, leader=True)
        if not self.note(view, raw):
            return False
        self.count["notes"] += 1
        return True

    def dimension(self, view: int, o) -> bool:
        pts = [self.at(view, p) for p in o.get("m_refPnts") or ()]
        if len(pts) < 2 or any(p is None for p in pts):
            return False
        a, b = pts[0], pts[1]
        way = "h" if abs(a[1] - b[1]) < 0.5 else "v" if abs(a[0] - b[0]) < 0.5 else "a"
        L = math.dist(a, b)
        if L < 0.1:
            return False
        u = (1.0, 0.0) if way == "h" else (0.0, 1.0) if way == "v" else ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        for p, q, s in zip(pts, pts[1:], o.get("m_ArrSegInfo") or ()):
            told = float(bare(s["m_values"][0]["m_value"]))
            if told >= 0 and abs(abs((q[0] - p[0]) * u[0] + (q[1] - p[1]) * u[1]) - told * FOOT) > 1.0:
                return False
        if not self.note(view, {"type": "dim", "refs": [{"t": "view", "p": p} for p in pts], "dir": way, "off": 0.0}):
            return False
        self.count["dimensions"] += 1
        return True

    def tag(self, view: int, o) -> bool:
        """A tag becomes the words it shows, worked out from the parameters its family names."""
        rows = ((o.get("m_taggedEntitiesCell") or {}).get("m_taggedEntities") or ())
        spot = (o.get("m_oTagOrientationCell") or {}).get("m_headLocation")
        if len(rows) != 1 or spot is None or view not in self.frames:
            return False
        num = ident((rows[0].get("m_taggedId") or {}).get("m_linkInstOrHostId"))
        eid = self.b.placed.get(num)
        p = self.at(view, spot)
        if eid is None or p is None:
            return False
        sets = self.b.about(num)[1]
        words = []
        for t in (self.f.get(ident(o.get("m_symbolId"))) or {}).get("m_tagNoteData") or ():
            for r in t.get("m_paramDataFormattingArr") or ():
                d = self.f.definition(ident(r.get("m_paramId")))
                v = next((sets[s][d[0]] for s in ("Parameters", "Type parameters") if d and d[0] in (sets.get(s) or {})), None)
                if v is None or isinstance(v, bool):
                    return False
                words.append(str(v))
        if not words or not self.note(view, {"type": "text", "s": " ".join(words), "h": 2.5, "p": p}):
            return False
        self.count["tags"] += 1
        return True

    # sheets

    def paper(self, num: int, lists: dict) -> tuple:
        """The paper that fits the title block on a sheet: its name, and the name of the title block."""
        for t in lists.get("FamilyInstance", ()):
            rec = self.f.reader.raw[t]
            if ident(self.f.reader.dec.head(*rec[:3], self.f.reader.schema.names["Element"].number).get("m_ownerDBViewId")) != num:
                continue
            o = self.f.get(t) or {}
            tid = self.f.type_of(o)
            fam = self.f.get(self.f.family(tid)) or {}
            if ident(fam.get("m_categoryId")) != TITLE_BLOCK:
                continue
            box = bare((self.f.get(tid) or {}).get("m_outline"))
            block = " ".join(dict.fromkeys(w for w in (self.f.label(self.f.family(tid)), self.f.label(tid)) if w))
            if box:
                w, h = sorted((abs(box[1][0] - box[0][0]) * FOOT, abs(box[1][1] - box[0][1]) * FOOT), reverse=True)
                best = min(papers.SIZES, key=lambda s: abs(max(s["width"], s["height"]) - w) + abs(min(s["width"], s["height"]) - h))
                off = abs(max(best["width"], best["height"]) - w) + abs(min(best["width"], best["height"]) - h)
                return best["name"], block, off > 30.0
            return "", block, False
        return "", "", False

    def sheets(self, rows: list, lists: dict) -> None:
        ports, tables = {}, {}
        for n in lists.get("Viewport", ()):
            o = self.f.get(n) or {}
            if ident(o.get("m_ownerDBViewId")) > 0:
                ports.setdefault(ident(o["m_ownerDBViewId"]), []).append(o)
        for n in lists.get("ScheduleInstance", ()):
            o = self.f.get(n) or {}
            tables.setdefault(ident(o.get("m_ownerDBViewId")), []).append(o)
        for num, o in sorted(rows, key=lambda r: str(r[1]["m_sheetNumber"])):
            if len(self.S["sheets"]) >= SH.MAX_SHEETS:
                self.skip("sheet beyond the limit")
                continue
            try:
                paper, block, odd = self.paper(num, lists)
            except FAULTS:
                paper, block, odd = "", "", False
            fields = {k: str(o.get(f) or "").strip()[:80] for k, f in (("author", "m_drawnBy"), ("checker", "m_checkedBy"), ("date", "m_issueDate"), ("designer", "m_designedBy"), ("approver", "m_approvedBy"))}
            try:
                s = SH.add_sheet(self.S, {"number": o["m_sheetNumber"], "name": o.get("m_viewName"), "paper": paper or "A1"})
            except SH.SheetError as err:
                self.report.note("A sheet was left out: %s" % err)
                self.skip("sheet")
                continue
            s["fields"] = {k: v for k, v in {**fields, "block": block}.items() if v}
            if odd or not paper:
                self.report.note("Sheet %s has a title block of no standard size; it is set on %s." % (s["number"], s["paper"]))
            self.count["sheets"] += 1
            area = SH.sheet_area(SH._paper(s["paper"]))
            for v in ports.get(num, ()):
                try:
                    self.place(s, ident(v.get("m_dbViewId")), v, area)
                except FAULTS:
                    self.skip("view on a sheet")
            for t in tables.get(num, ()):
                view = ident(t.get("m_scheduleId"))
                if view in self.ids:
                    SH.place(self.S, s["id"], self.ids[view])
                else:
                    self.skip("table on a sheet")

    def place(self, sheet: dict, view: int, port, area: tuple) -> None:
        vid = self.ids.get(view)
        if vid is None:
            if self.f.kind(view)[:1] not in (("DBViewDrafting",),) or view != ident(port.get("m_ownerDBViewId")):
                self.skip("view on a sheet that has no equal")
            return
        v = self.S["views"][vid]
        fr = self.frames.get(view) or {}
        c = v.get("crop")
        spot = None
        if "origin" in fr:
            low = [float(port["m_offset"][i]) * FOOT + ((c[i] - fr["origin"][i]) / fr["scale"] if c else 0.0) for i in (0, 1)]
            spot = [round(low[0] - PAD, 1), round(low[1] - PAD - SH.TITLE_BAND, 1)]
            if not (-1.0 <= spot[0] <= area[0] and -SH.TITLE_BAND - PAD - 1.0 <= spot[1] <= area[1]):
                spot = None
        SH.place(self.S, sheet["id"], vid, spot)
        if spot and not c:
            sheet["views"][-1]["o"] = [round(x, 3) for x in fr["origin"]]


def viewer_kind(views: Views, viewer) -> tuple:
    return tuple(views.f.kind(ident(viewer.get("m_id"))))


def find(o, kind: str):
    """The first object of a class anywhere inside another."""
    stack = [o]
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if getattr(x, "kind", "") == kind:
                return x
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    raise ValueError("it holds no %s" % kind)
