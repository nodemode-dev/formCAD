import math
import re
import threading
from collections import OrderedDict

from app.review import linetext
from app.review import pages as P
from app.review import scantext

SHEET_NO = re.compile(r"(?<![A-Za-z0-9])([A-Z]{1,3}[- .]?\d{1,3}(?:\.\d{1,3})?)(?![A-Za-z0-9])")
NOT_TITLE = re.compile(r"^\W*(scale|date|drawn|checked|approved|project|client|sheet|drawing|dwg|rev|revision|title|status|issue|job|size|by|no\.?|number|phase|\u00a9|copyright|for (?:tender|construction|information|approval|review|comment|permit)|not for construction|preliminary|as.built)\b", re.I)
TITLE_HEAD = re.compile(r"^(?:drawing |sheet |dwg\.? )?(?:title|name)\W*$", re.I)
NUMBER_HEAD = re.compile(r"(?:drawing|sheet|dwg|drg|sht|plan|blatt)\.?\s*(?:no|nr|num|number|nummer|#)?\s*[.:#]*", re.I)
STEEL = re.compile(r"^(IPE|HEA|HEB|HEM|UPN|UPE|SHS|RHS|CHS|PL|FL|HP|UB|UC|M\d|W\d|L\d|C\d\d/|S\d{3}|B\d{3}|DN|H\d)")
FEW = 24
_lock = threading.Lock()
_cache: "OrderedDict[tuple, list]" = OrderedDict()
_plain: dict = {}


def read_ahead(path: str, pages: list) -> None:
    """Reads the text of many pages of a PDF in one go, so a search does not open the file once per page."""
    if P.kind_of(path) != "pdf":
        return
    when = P._mtime(path)
    left = [n for n in pages if (path, when, n) not in _plain]
    while left:
        got = P.apart("app.review.pdfread:words", path, left[:100])
        _keep({(path, when, n): rows for n, rows in got.items()})
        left = [n for n in left if n not in got]


def _keep(rows: dict) -> None:
    if len(_plain) + len(rows) > 4000:
        _plain.clear()
    _plain.update(rows)


def _entities(path: str) -> list:
    from app.doc import find, queries

    doc = P._drawing(path)
    win, real, n = P._placed(doc)
    k = real / n
    out = []
    with doc.lock:
        for e in doc.drawing.entities():
            slots = find.slots(e)
            if not slots or not e.visible or not doc.drawing.layer_visible(e.layer):
                continue
            said = [queries.plain_text(get()) for get, _set in slots]
            b = e.bounds()
            said = " ".join(" ".join(said).split())
            if said and b:
                out.append({"text": said, "box": [round((b[0] - win[0]) * k, 2), round((win[3] - b[3]) * k, 2), round((b[2] - win[0]) * k, 2), round((win[3] - b[1]) * k, 2)], "h": round((b[3] - b[1]) * k, 2), "source": "text"})
    return out


def live(path: str, page: int) -> list:
    key = (path, P._mtime(path), page)
    got = _plain.get(key)
    if got is None:
        got = P.apart("app.review.pdfread:words", path, [page]).get(page, []) if P.kind_of(path) == "pdf" else _entities(path)
        _keep({key: got})
    return got


def _picture(path: str, page: int, got: list) -> bool:
    from app.review import vectors

    return P.kind_of(path) == "pdf" and sum(len(r["text"]) for r in got) < FEW and not vectors.has_drawing(path, page)


def unread(path: str, page: int) -> bool:
    return scantext.cached(path, page) is None and _picture(path, page, lines(path, page, False))


def lines(path: str, page: int, scans: bool = True) -> list:
    key = (path, P._mtime(path), page)
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
            return hit
    out = list(live(path, page))
    seen = [r["box"] for r in out]
    try:
        for r in linetext.read(path, page):
            if not any(linetext._overlap(r["box"], b) > 0.4 for b in seen):
                out.append({"text": r["text"], "box": r["box"], "h": r["h"], "source": "drawn" if r["sure"] else "likely"})
    except (P.PageError, OSError):
        pass
    if _picture(path, page, out):
        if not scans and scantext.cached(path, page) is None:
            return out
        from app.review import vectors

        v = vectors.of(path, page)
        w, h = v.width, v.height
        out +=[{"text": r["text"], "box": r["box"], "h": r["h"], "source": "scan" if r["sure"] else "likely"} for r in scantext.read(path, page, w, h) if not any(linetext._overlap(r["box"], b) > 0.4 for b in seen)]
    with _lock:
        _cache[key] = out
        while len(_cache) > 1500:
            _cache.popitem(last=False)
    return out


def text(path: str, page: int) -> str:
    return "\n".join(r["text"] for r in lines(path, page, False))


def nature(path: str, page: int) -> str:
    got = lines(path, page)
    live = sum(len(r["text"]) for r in got if r["source"] == "text")
    drawn = sum(len(r["text"]) for r in got if r["source"] != "text")
    if live >= FEW and live >= drawn:
        return "text"
    if any(r["source"] == "scan" for r in got):
        return "scanned"
    if drawn:
        return "drawn"
    if live:
        return "text"
    from app.review import vectors

    return "lines" if vectors.has_drawing(path, page) else "scan"


def _beside(q: list, b: list) -> bool:
    """A value right of its heading on the same line, or close under it."""
    return b[1] < q[3] and b[3] > q[1] and -1.0 <= b[0] - q[2] <= 15.0 or _under(q, b)


def _under(q: list, b: list) -> bool:
    if q[3] - q[1] > q[2] - q[0]:
        return b[1] < q[3] and b[3] > q[1] and (-1.0 <= b[0] - q[2] <= 12.0 or -1.0 <= q[0] - b[2] <= 12.0)
    return b[0] < q[2] and b[2] > q[0] and -1.0 <= b[1] - q[3] <= 12.0


def quick(path: str, page: int) -> list:
    """The text of a page as far as it can be had at once."""
    return live(path, page) if partly(path, page) else lines(path, page, False)


def number_of(path: str, page: int, w: float, h: float) -> tuple:
    """Number and title of a sheet. Lettering drawn as lines is only read when the real text of the title block does not say both."""
    got = number_at_once(path, page, w, h)
    return got if all(got) else _number_in(lines(path, page), w, h, 0.6)


def number_at_once(path: str, page: int, w: float, h: float) -> tuple:
    return _number_in(live(path, page), w, h, 0.85) if partly(path, page) else ("", "")


def _number_in(got: list, w: float, h: float, close: float) -> tuple:
    if not got:
        return "", ""
    best = None
    unsure = any(r["source"] == "scan" for r in got)
    diag = math.hypot(w, h) or 1.0
    numbered = [r["box"] for r in got if NUMBER_HEAD.fullmatch(r["text"].strip())]
    for r in got:
        for m in SHEET_NO.finditer(r["text"]):
            code = m.group(1)
            if STEEL.match(code) or r["source"] != "text" and (sum(c.isdigit() for c in code) < 2 or unsure and r["source"] == "likely"):
                continue
            b = r["box"]
            near, alone = 1.0 - math.hypot(w - b[2], h - b[3]) / diag, r["text"].strip() == code
            named = NUMBER_HEAD.fullmatch(r["text"][:m.start()].strip()) is not None or alone and any(_beside(q, b) for q in numbered)
            left = alone and r["h"] >= 3.5 and 1.0 - math.hypot(b[0], h - b[3]) / diag > 0.88
            s = 1.5 * near + 0.8 * min(r["h"] / 5.0, 1.5) + (0.8 if alone else 0.0) + (0.25 if "-" in code or "." in code else 0.0) + ((2.0 if near > 0.85 else 1.0) if named else 0.0)
            if (near > close or named or left) and (best is None or s > best[0]):
                best = (s, code, r)
    if best is None:
        return "", ""
    at = best[2]["box"]
    heads = [r["box"] for r in got if TITLE_HEAD.match(r["text"].strip())]
    title = None
    for r in got:
        said = r["text"].strip()
        if r is best[2] or sum(c.isalpha() for c in said) < 5 or NOT_TITLE.match(said) or len(said) > 90 or unsure and r["source"] == "likely":
            continue
        b = r["box"]
        dy = max(b[1] - at[3], at[1] - b[3], 0.0)
        dx = max(b[0] - at[2], at[0] - b[2], 0.0)
        along, across = (dy, dx) if at[3] - at[1] > at[2] - at[0] else (dx, dy)
        if across > 70.0 or along > 200.0 or b[0] < 0.35 * w <= at[0]:
            continue
        named = any(_under(q, b) for q in heads)
        s = r["h"] - 0.02 * (dx + dy) + (4.0 if named else 0.0)
        if along > 130.0 and s < 3.0 or unsure and heads and not named:
            continue
        if title is None or s > title[0]:
            title = (s, said)
    return best[1], title[1] if title else ""


def partly(path: str, page: int) -> bool:
    """A page with real text on which lettering that is drawn as lines was not looked for yet."""
    with _lock:
        if (path, P._mtime(path), page) in _cache:
            return False
    return sum(len(r["text"]) for r in live(path, page)) >= FEW


def _fold(s: str) -> str:
    return s.lower().translate(str.maketrans("oil|", "0111"))


def find(path: str, page: int, query: str, limit: int = 200, quick: bool = False) -> list:
    out = []
    q = query.lower()
    qf = _fold(query)
    for r in live(path, page) if quick and partly(path, page) else lines(path, page, False):
        t = r["text"]
        low = t.lower()
        i = low.find(q)
        if i < 0 and r["source"] != "text":
            i = _fold(t).find(qf)
        if i < 0:
            continue
        a, b = max(0, i - 40), min(len(t), i + len(q) + 40)
        x0, y0, x1, y1 = r["box"]
        n = max(len(t), 1)
        box = [x0 + (x1 - x0) * i / n, y0, x0 + (x1 - x0) * min(n, i + len(q)) / n, y1] if x1 - x0 > y1 - y0 else r["box"]
        out.append({"text": t[a:b], "box": [round(v, 2) for v in box], "source": r["source"]})
        if len(out) >= limit:
            break
    return out
