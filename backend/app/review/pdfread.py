"""What is read from a PDF. Every function here runs in a helper process, started through app.core.pdfwork."""

import contextlib
import re
import time

import numpy as np

from app.core.pdfwork import PDFIUM, PdfError, PdfLocked

PT_MM = 25.4 / 72.0
MAX_PIXELS = 90_000_000
MARKUP_IDS = {1, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17}


@contextlib.contextmanager
def opened(src):
    import pypdfium2 as pdfium

    path, password = src
    with PDFIUM:
        try:
            pdf = pdfium.PdfDocument(path, password=password or None)
        except pdfium.PdfiumError as err:
            said = str(err)
            if "assword" in said:
                raise PdfLocked("This PDF is protected. Give its password to open it." if not password else "That is not the password of this PDF.")
            raise PdfError("The PDF cannot be read: %s" % said)
        try:
            yield pdf
        finally:
            pdf.close()


def _page(pdf, n: int):
    if not 1 <= n <= len(pdf):
        raise PdfError("The set has no page %d." % n)
    return pdf[n - 1]


def _said(pg) -> str:
    try:
        return pg.get_textpage().get_text_range() or ""
    except Exception:
        return ""


def info(src, most: int, budget: float = 15.0) -> list:
    """Size and text of every page. Text is read as long as the time budget lasts."""
    end = time.monotonic() + budget
    out = []
    with opened(src) as pdf:
        n = len(pdf)
        if not n:
            raise PdfError("The PDF has no pages that can be read.")
        if n > most:
            raise PdfError("A set holds at most %d pages." % most)
        for i in range(n):
            pg = pdf[i]
            w, h = pg.get_size()
            out.append((w, h, _said(pg) if time.monotonic() < end else ""))
            pg.close()
    return out


def size(src, page: int) -> tuple:
    with opened(src) as pdf:
        n = len(pdf)
        if not 1 <= page <= n:
            raise PdfError("The PDF has %d page(s); page %d does not exist." % (n, page))
        w, h = pdf[page - 1].get_size()
        return float(w), float(h), n


def _hide(pg) -> None:
    import pypdfium2.raw as raw

    for i in range(raw.FPDFPage_GetAnnotCount(pg.raw) - 1, -1, -1):
        a = raw.FPDFPage_GetAnnot(pg.raw, i)
        if not a:
            continue
        kind = raw.FPDFAnnot_GetSubtype(a)
        ours = kind == raw.FPDF_ANNOT_LINK and raw.FPDFAnnot_HasKey(a, b"FormCAD")
        raw.FPDFPage_CloseAnnot(a)
        if kind in MARKUP_IDS or ours:
            raw.FPDFPage_RemoveAnnot(pg.raw, i)


def picture(src, page: int, dpi: float, marks: bool, box: list | None = None) -> np.ndarray:
    """The page, or a box of it in sheet millimetres, as RGB pixels, with or without the markups that are in the file."""
    with opened(src) as pdf:
        with contextlib.suppress(Exception):
            pdf.init_forms()
        pg = _page(pdf, page)
        w, h = pg.get_size()
        crop, pw, ph = (0, 0, 0, 0), w, h
        if box is not None:
            x0, y0, x1, y1 = (v / PT_MM for v in box)
            x0, y0, x1, y1 = max(0.0, x0), max(0.0, y0), min(w, x1), min(h, y1)
            if x1 - x0 < 1.0 or y1 - y0 < 1.0:
                raise PdfError("That box is not on the sheet.")
            crop, pw, ph = (x0, h - y1, w - x1, y0), x1 - x0, y1 - y0
        k = min(dpi / 72.0, (MAX_PIXELS / max(pw * ph, 1.0)) ** 0.5)
        if not marks:
            _hide(pg)
        bm = pg.render(scale=k, crop=crop, rev_byteorder=True, fill_color=(255, 255, 255, 255))
        return np.ascontiguousarray(np.asarray(bm.to_numpy())[:, :, :3])


def underlay(src, page: int, side: float) -> np.ndarray:
    with opened(src) as pdf:
        pg = _page(pdf, page)
        w, h = pg.get_size()
        k = max(0.05, min(8.0, side / max(w, h, 1.0)))
        bm = pg.render(scale=k, fill_color=(255, 255, 255, 255), may_draw_forms=True, rev_byteorder=True)
        arr = np.asarray(bm.to_numpy())
        out = np.empty(arr.shape[:2] + (4,), np.uint8)
        out[:, :, :3] = arr[:, :, :3]
        out[:, :, 3] = 255
        return out


def visible(pg) -> tuple:
    a, b = pg.get_mediabox(), pg.get_cropbox()
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else tuple(a)


def sheet_point(x: float, y: float, box: tuple, turn: int) -> tuple:
    left, bottom, right, top = box
    if turn == 90:
        p = y - bottom, x - left
    elif turn == 180:
        p = right - x, y - bottom
    elif turn == 270:
        p = top - y, right - x
    else:
        p = x - left, top - y
    return p[0] * PT_MM, p[1] * PT_MM


def pdf_point(p, box: tuple, turn: int) -> tuple:
    left, bottom, right, top = box
    x, y = p[0] / PT_MM, p[1] / PT_MM
    if turn == 90:
        return left + y, bottom + x
    if turn == 180:
        return right - x, bottom + y
    if turn == 270:
        return right - y, top - x
    return left + x, top - y


def _boxed(rect: tuple, frame: tuple, turn: int) -> list:
    a, b = sheet_point(rect[0], rect[1], frame, turn), sheet_point(rect[2], rect[3], frame, turn)
    return [round(v, 2) for v in (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))]


def _words(pg) -> list:
    tp = pg.get_textpage()
    if tp.count_chars() <= 0:
        return []
    frame, turn = visible(pg), pg.get_rotation()
    out = []
    for i in range(tp.count_rects()):
        r = tp.get_rect(i)
        s = (tp.get_text_bounded(*r) or "").strip()
        if not s:
            continue
        box = _boxed(r, frame, turn)
        w, h = box[2] - box[0], box[3] - box[1]
        out.append({"text": " ".join(s.split()), "box": box, "h": round(min(w, h) if len(s) > 1 else h, 2), "source": "text"})
    return out


def words(src, pages: list, budget: float = 20.0) -> dict:
    """The lines of text of the given pages, as many as the time budget allows."""
    end = time.monotonic() + budget
    out = {}
    with opened(src) as pdf:
        for n in pages:
            pg = _page(pdf, n)
            try:
                out[n] = _words(pg)
            except Exception:
                out[n] = []
            pg.close()
            if time.monotonic() > end:
                break
    return out


def names(src) -> tuple:
    """Page labels, the first bookmark that points at each page, and the whole bookmark tree as rows."""
    labels, toc, tree = {}, {}, []
    with opened(src) as pdf:
        for i in range(len(pdf)):
            try:
                lab = pdf.get_page_label(i)
            except Exception:
                lab = ""
            if lab:
                labels[i + 1] = str(lab)
        try:
            for item in pdf.get_toc():
                dest = item.get_dest()
                idx = dest.get_index() if dest is not None else None
                title = item.get_title() or ""
                tree.append({"title": title, "page": int(idx) + 1 if idx is not None else None, "level": item.level})
                if idx is not None:
                    toc.setdefault(int(idx) + 1, title)
                if len(tree) >= 20000:
                    break
        except Exception:
            pass
    return labels, toc, tree


def links(src, page: int) -> list:
    """Links of a page: the place in sheet millimetres and the page or address they lead to."""
    import ctypes

    import pypdfium2.raw as raw

    out = []
    with opened(src) as pdf:
        pg = _page(pdf, page)
        frame, turn = visible(pg), pg.get_rotation()
        pos, link = ctypes.c_int(0), raw.FPDF_LINK()
        while len(out) < 5000 and raw.FPDFLink_Enumerate(pg.raw, ctypes.byref(pos), ctypes.byref(link)):
            r = raw.FS_RECTF()
            if not raw.FPDFLink_GetAnnotRect(link, ctypes.byref(r)):
                continue
            dest = raw.FPDFLink_GetDest(pdf.raw, link)
            act = raw.FPDFLink_GetAction(link)
            if not dest and act:
                dest = raw.FPDFAction_GetDest(pdf.raw, act)
            to, url = 0, ""
            if dest:
                to = raw.FPDFDest_GetDestPageIndex(pdf.raw, dest) + 1
            elif act and raw.FPDFAction_GetType(act) == raw.PDFACTION_URI:
                n = raw.FPDFAction_GetURIPath(pdf.raw, act, None, 0)
                buf = ctypes.create_string_buffer(max(1, n))
                raw.FPDFAction_GetURIPath(pdf.raw, act, buf, n)
                url = buf.value.decode("utf-8", "replace")
            if to > 0 or re.match(r"(https?|mailto):", url):
                out.append({"box": _boxed((r.left, r.bottom, r.right, r.top), frame, turn), "page": to or None, "url": url})
    return out


def vectors(src, page: int):
    from app.review import vectors as V

    return V._pdf(src, page)


def curves(src, page: int) -> dict:
    from app.output import pdfvector

    return pdfvector._read(src, page)
