"""Pages of the sets in a review: which ones, in which order, and what lies on them when a set takes them over."""

import os
import re
import tempfile

from app.core import pdfwork
from app.review import marks as M
from app.review import pages as P
from app.review import plansets as PS
from app.review import shown
from app.review import store as S

TURNS = (0, 90, 180, 270)


def ranges(said: str, count: int) -> list:
    """Pages as typed: 1-3, 7, 9-. Nothing means all."""
    said = str(said or "").strip()
    if not said:
        return list(range(1, count + 1))
    out = []
    for part in said.split(","):
        m = re.fullmatch(r"\s*(\d+)?\s*(-)?\s*(\d+)?\s*", part)
        if not m or not (m.group(1) or m.group(3)):
            raise S.ReviewError("Give pages such as 1-3, 7. %s is not a page." % (part.strip() or "An empty place"))
        a = int(m.group(1) or 1)
        b = int(m.group(3) or (count if m.group(2) else a))
        if not 1 <= a <= count or not 1 <= b <= count:
            raise S.ReviewError("The set has pages 1 to %d; %s is not one of them." % (count, part.strip()))
        out += range(a, b + 1) if a <= b else range(a, b - 1, -1)
    return out


def _pdf_set(R: dict, sid: str) -> dict:
    st = S.get_set(R, sid)
    if st["kind"] != "pdf":
        raise S.ReviewError("Only the pages of a PDF set can be taken into a new PDF.")
    return st


def with_marks(R: dict, sid: str, tmp: str) -> str:
    """The file of a set with the markups of the review in it."""
    _pdf_set(R, sid)
    os.makedirs(os.path.join(tmp, sid), exist_ok=True)
    out = os.path.join(tmp, sid, re.sub(r"[^\w. -]", "_", R["sets"][sid]["name"]) + ".pdf")
    pdfwork.unlock(out, pdfwork.source(S.file_of(R, sid))[1])
    PS.annotate_pdf(R, sid, out)
    return out


def arrange(R: dict, home: str, rows: list, target: str, source) -> dict:
    """Writes a new PDF from pages of sets and files. source checks a file name of the caller and gives its full path."""
    if not isinstance(rows, list) or not rows:
        raise S.ReviewError("Give the pages of the new file in their order.")
    with tempfile.TemporaryDirectory(prefix="formcad-pages-") as tmp:
        files: dict = {}
        counts: dict = {}

        def of_set(sid: str) -> str:
            if sid not in files:
                files[sid] = with_marks(R, sid, tmp)
            return files[sid]

        plan, where = [], []
        for r in rows:
            r = {"page": r} if isinstance(r, int) else r
            if not isinstance(r, dict):
                raise S.ReviewError("A page is a number, or an object with page, turn, set, file or blank.")
            odd = [str(k) for k in r if k not in ("page", "pages", "turn", "set", "file", "blank")]
            if odd:
                raise S.ReviewError("%s is not known for a page. It takes page, pages, turn, set, file or blank." % ", ".join(odd))
            turn = int(r.get("turn") or 0) % 360
            if turn not in TURNS:
                raise S.ReviewError("A page is turned by 90, 180 or 270 degrees.")
            if r.get("blank"):
                w, h = (float(v) for v in r["blank"][:2])
                if not (10.0 <= w <= 5000.0 and 10.0 <= h <= 5000.0):
                    raise S.ReviewError("An empty page is 10 to 5000 mm wide and high.")
                plan.append({"blank": [w, h]})
                where.append(None)
                continue
            if r.get("file"):
                path = source(str(r["file"]))
                if path not in counts:
                    counts[path] = len(P.describe(path)["pages"])
                count, sid = counts[path], ""
            else:
                sid = str(r.get("set") or home)
                path, count = of_set(sid), len(_pdf_set(R, sid)["pages"])
            for n in ranges(r.get("pages"), count) if r.get("page") is None else [int(r["page"])]:
                plan.append({"src": pdfwork.source(path), "page": n, "turn": turn})
                where.append((sid, n, turn))
        done = P.apart_many("app.review.pdfpages:assemble", plan, target, limit=pdfwork.LONG, doing="Writing the new PDF", heavy=True)
    return {"path": target, "pages": done["pages"], "unprotected": done["unprotected"], "signatures": done["signatures"], "where": where}


def on_pages(R: dict, sid: str, pages: set) -> int:
    return sum(1 for key in ("marks", "punch", "voice", "items") for x in R[key] if x.get("set") == sid and x.get("page") in pages)


def _turned(p: list, turn: int, w: float, h: float) -> list:
    x, y = p[0], p[1]
    q = {0: (x, y), 90: (h - y, x), 180: (w - x, h - y), 270: (y, w - x)}[turn]
    return [round(q[0], 3), round(q[1], 3)]


def _box(b: list, turn: int, w: float, h: float) -> list:
    p, q = _turned(b[:2], turn, w, h), _turned(b[2:4], turn, w, h)
    return [min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])]


def take_over(R: dict, sid: str, made: dict, info: dict, found: dict | None, when: str) -> dict:
    """The set goes on with the new file: everything that lies on a page follows it, also when the page is turned."""
    st = S.get_set(R, sid)
    old = {p["n"]: p for p in st["pages"]}
    to: dict = {}
    pages = []
    for i, (w, fresh) in enumerate(zip(made["where"], info["pages"]), 1):
        if w is not None and w[0] in R["sets"]:
            was = {p["n"]: p for p in R["sets"][w[0]]["pages"]}[w[1]]
            pg = {**{k: v for k, v in was.items() if k not in ("superseded",)}, "n": i, "w": fresh["w"], "h": fresh["h"]}
            xy = was.get("scale_xy")
            if xy and w[2] in (90, 270):
                pg["scale"] = xy["y"]
                pg["scale_xy"] = {**xy, "x": xy["y"], "y": xy["x"], "base": xy["y"]}
            if was.get("regions"):
                pg["regions"] = [{**g, "box": _box(g["box"], w[2], was["w"], was["h"])} for g in was["regions"]]
            pages.append(pg)
            if w[0] == sid:
                to.setdefault(w[1], (i, w[2]))
        else:
            pages.append(fresh)
    nms = {f["nm"]: (int(n), f) for n, rows in (found or {"pages": {}})["pages"].items() for f in rows}
    for key in ("marks", "punch", "voice", "items"):
        kept = []
        for x in R[key]:
            if x.get("set") == sid:
                if x.get("page") not in to:
                    continue
                n, turn = to[x["page"]]
                w, h = old[x["page"]]["w"], old[x["page"]]["h"]
                x["page"] = n
                if key == "marks":
                    f = nms.get(M.name_of(x))
                    x["pts"] = [list(p) for p in f[1]["pts"]] if f and f[0] == n else [_turned(p, turn, w, h) for p in x["pts"]]
                    if f and f[1].get("cuts") is None:
                        x.pop("cuts", None)
                elif key == "items":
                    if x.get("pts"):
                        x["pts"] = [_turned(p, turn, w, h) for p in x["pts"]]
                    if x.get("holes"):
                        x["holes"] = [[_turned(p, turn, w, h) for p in q] for q in x["holes"]]
                    s = x.get("symbol")
                    if s and s.get("page") in to:
                        m, t = to[s["page"]]
                        x["symbol"] = {**s, "page": m, "box": _box(s["box"], t, old[s["page"]]["w"], old[s["page"]]["h"])}
                elif x.get("at"):
                    x["at"] = _turned(x["at"], turn, w, h)
            if key == "marks" and (x.get("link") or {}).get("set") == sid:
                x["link"] = {"set": sid, "page": to.get(x["link"]["page"], (1, 0))[0]}
            kept.append(x)
        R[key] = kept
    st.update(path=made["path"], file=os.path.basename(made["path"])[:200], pages=pages)
    for k in ("sent", "gone", "layers", "form"):
        st.pop(k, None)
    if found is not None:
        M.saved(R, sid, found, when)
        M.sync(R, sid, found, when)
    return {"id": sid, "path": made["path"], "pages": len(pages)}


def parts(R: dict, sid: str, by, tree: list) -> list:
    """How a set is cut into files: by every n pages, by bookmark, or by ranges that were typed. Gives a name and the pages of each."""
    st = _pdf_set(R, sid)
    count = len(st["pages"])
    if by in (None, "", "page"):
        by = 1
    if by == "bookmark":
        tops = sorted({t["page"]: t["title"] for t in reversed(tree) if t["level"] == 0 and t["page"]}.items())
        if not tops:
            raise S.ReviewError("The PDF has no bookmarks to cut it at.")
        starts = ([(1, "")] if tops[0][0] > 1 else []) + tops
        return [(title or "Front", list(range(n, (starts[i + 1][0] if i + 1 < len(starts) else count + 1)))) for i, (n, title) in enumerate(starts)]
    if isinstance(by, (list, tuple)):
        return [(str(r).replace(" ", ""), ranges(str(r), count)) for r in by]
    n = int(by)
    if not 1 <= n <= count:
        raise S.ReviewError("Each file gets 1 to %d pages." % count)
    names = {p["n"]: str(p.get("number") or p.get("label") or p["n"]) for p in st["pages"]}
    return [(names[a] if n == 1 else "%d-%d" % (a, min(a + n - 1, count)), list(range(a, min(a + n, count + 1)))) for a in range(1, count + 1, n)]


def file_names(folder: str, base: str, cut: list) -> list:
    out, taken = [], set()
    for title, _pages in cut:
        name = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', "_", "%s - %s" % (base, title)).strip(" .")[:120]
        k, full = 1, name
        while full.casefold() in taken or os.path.exists(os.path.join(folder, full + ".pdf")):
            k += 1
            full = "%s (%d)" % (name, k)
        taken.add(full.casefold())
        out.append(os.path.join(folder, full + ".pdf"))
    return out


def printed(R: dict, sid: str, pages: list, markups: bool, target: str) -> dict:
    st = _pdf_set(R, sid)
    PS.current(R, sid)
    return P.apart("app.review.pdfpages:flat", shown.to_write(R, sid), target, PS.to_write(R, sid) if markups else [], st.get("gone") or {}, st.get("uid") or "", pages, markups, limit=pdfwork.LONG, doing="Preparing the pages", heavy=True)
