"""What the window, the command line and agents ask of the desk: one paper at a time, reports, and the shared file."""

import os
import tempfile

from app.review import bcf, kept
from app.review import marks as M
from app.review import pages as P
from app.review import rfi as Q
from app.review import rfi_share as SH
from app.review import store as S
from app.review import submittal as SUB

TYPES = (".pdf", ".xlsx", ".csv", ".bcf", ".zip")
MAKERS = {"rfi": Q.add, "submittal": SUB.add_submittal, "round": SUB.add_round, "transmittal": SUB.add_transmittal}


def make(R: dict, d, v: dict, who: str) -> dict:
    v = dict(v)
    fn = MAKERS.get(str(v.pop("kind", "") or "rfi"))
    if fn is None:
        raise S.ReviewError("Choose one of %s." % ", ".join(Q.KINDS))
    return Q.view(R, fn(R, d, v, who), who)


def alter(R: dict, d, key: str, v: dict, who: str) -> dict:
    x, v = Q.find(R, key), dict(v)
    steps = v.pop("steps", None)
    if steps is not None:
        SUB.set_steps(R, x, steps, who)
    Q.edit(R, x, v, who)
    return Q.view(R, x, who)


def act(R: dict, d, key: str, what: str, v: dict, who: str) -> dict:
    """One step of a paper, by its name."""
    x = Q.find(R, key)
    text = Q.words(v, "text", 2000)
    rfi = x["kind"] == "rfi"
    if what == "send":
        (Q.send if rfi else SUB.send)(R, x, who)
    elif what in ("answer", "remark") and rfi:
        Q.answer(R, d, x, {**v, "official": what == "answer" and v.get("official") is not False}, who)
    elif what == "review":
        SUB.review(R, d, x, v, who)
    elif what == "resubmit":
        SUB.resubmit(R, d, x, v, who)
    elif what == "next":
        x = SUB.next_round(R, d, x, v, who)
    elif what == "close" and x["kind"] != "transmittal":
        Q.close(R, x, who, text) if rfi else SUB.close(R, x, v, who)
    elif what == "reopen":
        Q.reopen(R, x, who, text) if rfi else SUB.reopen(R, x, who, text)
    elif what == "void":
        Q.void(R, x, who, text)
    elif what == "comment":
        if not text:
            raise S.ReviewError("Write the remark.")
        Q.told(x, who, "Remark", text)
    elif what == "attach":
        for f in v.get("files") or [v]:
            Q.told(x, who, "File added", Q.attach(d, x, f if isinstance(f, dict) else {"path": f}, who)["name"])
    elif what == "detach":
        Q.told(x, who, "File taken off", Q.drop(x, "files", str(v.get("file") or ""))["name"])
    elif what == "link":
        k = Q.link(R, v)
        if any(Q.same_link(k, o) for o in x["links"]):
            raise S.ReviewError("%s is linked to that already." % x["number"])
        Q.item(x, "links", k)
    elif what == "unlink":
        Q.drop(x, "links", str(v.get("link") or ""))
    elif what == "pin":
        Q.pin(R, x, v, who)
    else:
        raise S.ReviewError("A %s cannot do that." % Q.WORDS[x["kind"]])
    return Q.view(R, x, who)


def picked(R: dict, d, v: dict, who: str) -> tuple:
    rows = Q.chosen(R, v.get("filter"), str(v.get("me") or "") or who)
    kept.lay_out(R, d)
    return R, [x["uid"] for x in rows], {f["kept"]: d.blobs.get(f["kept"]) for x in Q.papers(R) for f in x["files"]}


def export(R: dict, ids: list, blobs: dict, v: dict, path: str) -> dict:
    """The chosen papers as a PDF, a workbook, a table, BCF topics, or (one transmittal) an archive with everything it hands over."""
    from app.review import rfi_report

    rows = [x for x in Q.papers(R) if x["uid"] in set(ids)]
    if not rows:
        raise S.ReviewError("The list is empty, so there is nothing to write.")
    ext, title = os.path.splitext(path)[1].lower(), str(v.get("title") or "")[:200]
    with tempfile.TemporaryDirectory(prefix="formcad-rfi-") as tmp:
        if ext == ".pdf":
            return rfi_report.pdf(R, rows, path, title, pictures(R, blobs, tmp))
        if ext == ".zip":
            if len(rows) != 1 or rows[0]["kind"] != "transmittal":
                raise S.ReviewError("An archive is written for one transmittal.")
            return bundle(R, rows[0], path, blobs, tmp)
    if ext == ".bcf":
        topics = Q.topics(R, rows)
        if not topics:
            raise S.ReviewError("Only requests for information are written as BCF topics.")
        return bcf.write(path, topics, str(v.get("version") or "3.0"), {"name": Q.setup(R)["project"] or "FormCAD requests"})
    sheets = rfi_report.tables(R, rows)
    if ext == ".csv":
        S.write_rows(path, M.plain(sheets[0][1]), sheets[0][0])
    else:
        from app.doc import xlsxwrite

        xlsxwrite.write(path, sheets)
    return {"path": path, "items": len(rows), "sheets": [n for n, _r in sheets]}


def bundle(R: dict, x: dict, path: str, blobs: dict, tmp: str) -> dict:
    from app.review import rfi_report

    cover = os.path.join(tmp, "cover.pdf")
    rfi_report.pdf(R, [x], cover, "", pictures(R, {}, tmp))
    files, sets, missing = [], set(), []
    for k in x["links"]:
        if k["kind"] == "paper":
            y = next((y for y in Q.papers(R) if y["uid"] == k["paper"]), None)
            if y:
                out = os.path.join(tmp, "paper%d.pdf" % len(files))
                rfi_report.pdf(R, [y], out, "", pictures(R, blobs, tmp))
                files.append((y["number"] + ".pdf", out))
        elif k["kind"] in ("set", "sheet"):
            sid = Q.set_of(R, k)
            if sid in sets:
                continue
            sets.add(sid)
            if sid and S.here(R["sets"][sid]):
                files.append((S.file_name(R["sets"][sid]), S.file_of(R, sid)))
            else:
                missing.append(k["file"])
    files += [(f["name"], blobs[f["kept"]]) for f in x["files"] if blobs.get(f["kept"])]
    return {**rfi_report.bundle(R, x, path, cover, files), "missing": missing}


def pictures(R: dict, blobs: dict, tmp: str):
    """The marked places of a paper, cut out of their sheets, and its pictures."""
    def of(x: dict) -> list:
        out = []
        for i, k in enumerate(x["links"]):
            w = Q.place(R, k) if k["kind"] in ("mark", "sheet") else None
            if w is None or not w.get("box") or k.get("stamp") or len(out) >= 20 or not S.here(R["sets"][w["set"]]):
                continue
            pg, b = S.page_of(R, w["set"], w["page"]), w["box"]
            side = min(max(1.6 * (b[2] - b[0]), 2.4 * (b[3] - b[1]), 120.0), pg["w"])
            tall = min(side * 0.55, pg["h"])
            x0 = min(max((b[0] + b[2]) / 2 - side / 2, 0.0), pg["w"] - side)
            y0 = min(max((b[1] + b[3]) / 2 - tall / 2, 0.0), pg["h"] - tall)
            try:
                data = P.png(P.region(S.file_of(R, w["set"]), w["page"], [x0, y0, x0 + side, y0 + tall], min(200.0, 25.4 * 1400 / side), False))
            except P.PageError:
                continue
            path = os.path.join(tmp, "%s-%d.png" % (x["uid"], i))
            with open(path, "wb") as fh:
                fh.write(data)
            grow = max(1.0, side / 200.0)
            box = [max(0.0, (b[0] - grow - x0) / side), max(0.0, (b[1] - grow - y0) / tall), min(1.0, (b[2] + grow - x0) / side), min(1.0, (b[3] + grow - y0) / tall)]
            out.append(("%s, %s" % (k.get("label") or w["page"], k["name"]), path, box))
        for f in x["files"]:
            if os.path.splitext(f["name"])[1].lower() in (".png", ".jpg", ".jpeg") and blobs.get(f["kept"]):
                path = os.path.join(tmp, f["kept"].split("/")[1])
                with open(path, "wb") as fh:
                    fh.write(blobs[f["kept"]])
                out.append((f["name"], path, None))
        return out

    return of


def shared_path(R: dict, v: dict) -> str:
    known = SH.path_of(R)
    if not v.get("path") and not known:
        raise S.ReviewError("Choose the shared file first.")
    return SH.target(str(v.get("path") or known), bool(v.get("path")))


def share_ready(R: dict, path: str) -> dict:
    """What is read before the project is touched: the shared file, and the sheets that this project does not have."""
    old = path if os.path.isfile(path) else ""
    box = SH.read(path) if old else SH.empty()
    fresh = []
    for full, name in SH.fetch_sheets(path, box, R) if old else []:
        info, when, found, why = P.describe(full), M.stamp(full), None, ""
        if info["kind"] == "pdf":
            try:
                found = P.apart("app.review.notes:read_all", full, S.MAX_MARKS, limit=60.0, doing="Reading the markups", heavy=True)
            except P.PageError as err:
                why = str(err)
        fresh.append((full, name, info, found, why, when))
    new, large = SH.give_sheets(box, R)
    return {"path": path, "old": old, "box": box, "fresh": fresh, "new": new, "large": large}


class Same(Exception):
    """Both sides hold the same already, so the project gets no new version."""


def share_join(R: dict, d, job: dict, who: str, window: str) -> dict:
    box, old = job["box"], job["old"]
    was, before = SH._print(box), SH._print(R)
    for full, name, info, found, why, when in job["fresh"]:
        st = S.add_set(R, full, name, info)
        if found is not None:
            M.sync(R, st["id"], found, when)
        if why:
            st["marks_note"] = why
    box["sets"] += [{k: x for k, x in s.items() if k != "path"} for s in job["new"]]
    told = SH.join(R, d, box, who, SH.pushed_of(window))
    told["lost_files"] = len(SH.take_blobs(old, box, d)) if old else 0
    if SH._print(box) != was or not old:
        SH.write(job["path"], box, d.blobs, job["new"], old)
    out = {**told, "path": job["path"], "sheets_in": len(job["fresh"]), "too_large": job["large"], "papers": len(box["papers"]), "made": not old}
    if SH._print(R) == before:
        raise Same(out)
    return out


def share_done(job: dict, window: str) -> None:
    SH.remember(job["box"]["desk"], job["path"])
    SH.SEEN[window] = SH.stamp(job["path"])
