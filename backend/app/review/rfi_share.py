"""One file for several people: requests, submittals, rounds, transmittals, markups and the sheets themselves lie in a file in a shared
folder. Everybody works in a project of their own and lays it over that file; no server and no account take part."""

import contextlib
import copy
import datetime
import hashlib
import json
import os
import re
import time
import uuid
import zipfile
import zlib

from app.core import outputs, reach
from app.review import kept
from app.review import marks as M
from app.review import rfi as Q
from app.review import store as S
from app.review import submittal as SUB

FORMAT = "formcad-review"
SCHEMA = 1
EXT = ".fcreview"
MOST_SHEETS = 64 * 1024 * 1024
MOST_JSON = 256 * 1024 * 1024
MOST_FILE = 1024 * 1024 * 1024
WAIT = 15.0
STALE = 60.0
SHA = re.compile(r"[0-9a-f]{64}\Z")
OWN = ("src", "id", "set", "page", "linked", "request")
_pushed: dict = {}
_shas: dict = {}
SEEN: dict = {}


class ShareError(S.ReviewError):
    pass


def target(path: str, fresh: bool = False) -> str:
    raw = os.path.expanduser(str(path or "").strip())
    if not raw or "\x00" in raw:
        raise ShareError("Name the shared file.")
    full = os.path.abspath(raw)
    if not full.lower().endswith(EXT):
        if os.path.splitext(full)[1]:
            raise ShareError("A shared review file ends in %s." % EXT)
        full += EXT
    reach.need(full, ShareError)
    try:
        outputs.allow(full)
    except outputs.OutputRefused as err:
        raise ShareError(str(err))
    if not os.path.isdir(os.path.dirname(full)):
        raise ShareError("The folder of the shared file cannot be reached now: %s" % os.path.dirname(full))
    if os.path.isdir(full) or not fresh and not os.path.isfile(full):
        raise ShareError("The shared file is not there: %s" % full)
    return full


def _places() -> str:
    from app.core import config

    return os.path.join(str(config.data_dir()), "shared-reviews.json")


def _known() -> dict:
    try:
        with open(_places(), encoding="utf-8") as fh:
            v = json.load(fh)
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def path_of(R: dict) -> str:
    """Where the shared file lies is a matter of this computer, so the project does not say it."""
    desk = (R.get("request_share") or {}).get("desk")
    return str(_known().get(desk) or "") if desk else ""


def remember(desk: str, path: str) -> None:
    rows = _known()
    rows.pop(desk, None)
    if path:
        rows[desk] = path
    tmp = "%s.%s.part" % (_places(), os.urandom(4).hex())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(dict(list(rows.items())[-500:]), fh, indent=1)
    os.replace(tmp, _places())


def stamp(path: str) -> str:
    try:
        st = os.stat(path)
        return "%d-%d" % (st.st_mtime_ns, st.st_size)
    except OSError:
        return ""


@contextlib.contextmanager
def alone(path: str):
    """One writer at a time, also from another computer. A lock that somebody left behind ends after a minute."""
    lock, until = path + ".lock", time.monotonic() + WAIT
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - os.path.getmtime(lock) > STALE:
                    os.unlink(lock)
                    continue
        except OSError as err:
            raise ShareError("The folder of the shared file cannot be written: %s" % (err.strerror or err))
        if time.monotonic() > until:
            raise ShareError("Somebody else is writing the shared file. Try again in a moment.")
        time.sleep(0.1)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.unlink(lock)


def empty() -> dict:
    return {"format": FORMAT, "schema": SCHEMA, "desk": uuid.uuid4().hex, "setup": {}, "papers": {}, "dead": {}, "sets": [], "marks": {}, "dead_marks": {}}


def read(path: str) -> dict:
    try:
        if os.path.getsize(path) > MOST_FILE:
            raise ShareError("The shared file is larger than FormCAD reads.")
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("review.json")
            if info.file_size > MOST_JSON:
                raise ShareError("The shared file is larger than FormCAD reads.")
            v = json.loads(z.read(info).decode("utf-8"))
        if not isinstance(v, dict) or v.get("format") != FORMAT:
            raise ValueError
        if int(v.get("schema") or 0) > SCHEMA:
            raise ShareError("The shared file was written by a newer FormCAD. Update this one first.")
        out = {**empty(), **v}
        if not all(isinstance(out[k], dict) for k in ("setup", "papers", "dead", "marks", "dead_marks")) or not isinstance(out["sets"], list):
            raise ValueError
        for uid, x in out["papers"].items():
            _sound(uid, x)
        for m in out["marks"].values():
            if not isinstance(m, dict) or not isinstance(m.get("mark"), dict) or m["mark"].get("kind") not in S.MARKS:
                raise ValueError
            S._pts(m["mark"].get("pts"), 1)
        return out
    except ShareError:
        raise
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, zlib.error, RuntimeError):
        raise ShareError("%s is not a shared review file, or it is damaged. Nothing was changed." % os.path.basename(path))


def _sound(uid: str, x) -> None:
    if not isinstance(x, dict) or x.get("uid") != uid or not re.match(r"[0-9a-f]{32}\Z", uid) or x.get("kind") not in Q.KINDS or not isinstance(x.get("at"), dict):
        raise ValueError
    for k in ("number", "title", "status", "from", "to", "due", "author", "created"):
        if not isinstance(x.get(k), str):
            raise ValueError
    Q.day(x["due"])
    x.setdefault("cc", [])
    x.setdefault("gone", {})
    need = {"rfi": ("links", "files", "log", "answers"), "submittal": ("links", "files", "log", "steps", "revisions"), "round": ("links", "files", "log", "steps"), "transmittal": ("links", "files", "log")}[x["kind"]]
    for k in Q.LISTS:
        if k in need or k in x:
            if not all(isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("at"), int) for r in x.setdefault(k, [])):
                raise ValueError
    for k in ("cost", "time"):
        if x["kind"] == "rfi" and not isinstance(x.get(k), dict):
            raise ValueError
    if any(k.get("kind") not in Q.LINKS for k in x["links"]) or any(not kept.NAME.match(str(f.get("kept") or "")) for f in x["files"]):
        raise ValueError


def _sha(path: str) -> str:
    key = (path, stamp(path))
    if key not in _shas:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for part in iter(lambda: fh.read(1 << 20), b""):
                h.update(part)
        _shas[key] = h.hexdigest()
    return _shas[key]


def fetch_sheets(path: str, P: dict, R: dict) -> list:
    """The drawing sets of the shared file that this project does not have, laid out on this computer. Runs outside the drawing's lock."""
    from app.core import config
    from app.review import pages

    had = set((R.get("request_share") or {}).get("sets") or ())
    here = {S.file_name(s).casefold() for s in R["sets"].values()}
    out = []
    for s in P["sets"]:
        name = os.path.basename(str(s.get("file") or "").replace("\\", "/"))
        if not name or name.casefold() in here or name.casefold() in had or not SHA.match(str(s.get("sha") or "")) or not name.lower().endswith(pages.SET_EXT):
            continue
        folder = os.path.join(str(config.data_dir()), "review", "sheets", s["sha"][:24])
        full = os.path.join(folder, re.sub(r'[\x00-\x1f<>:"/\\|?*]+', "_", name))
        if not os.path.isfile(full):
            with zipfile.ZipFile(path) as z:
                try:
                    info = z.getinfo("sheets/" + s["sha"])
                except KeyError:
                    continue
                if info.file_size > MOST_FILE:
                    continue
                data = z.read(info)
            if hashlib.sha256(data).hexdigest() != s["sha"]:
                raise ShareError("%s in the shared file is damaged." % name)
            os.makedirs(folder, exist_ok=True)
            tmp = "%s.%s.part" % (full, os.urandom(4).hex())
            with open(tmp, "wb") as fh:
                fh.write(data)
            os.replace(tmp, full)
        out.append((full, str(s.get("name") or name)[:120]))
    return out


def give_sheets(P: dict, R: dict) -> tuple:
    """The sets that go into the shared file for the first time, and the names of those that are too large for it."""
    have = {s["file"].casefold() for s in P["sets"]}
    room = MOST_SHEETS - sum(int(s.get("size") or 0) for s in P["sets"] if s.get("sha"))
    new, large = [], []
    for sid in R["order"]:
        s = R["sets"].get(sid)
        if s is None or S.file_name(s).casefold() in have:
            continue
        row = {"file": S.file_name(s), "name": s["name"], "kind": s["kind"], "pages": len(s["pages"])}
        if S.here(s):
            size = os.path.getsize(s["path"])
            if size <= room:
                row.update(sha=_sha(s["path"]), size=size, path=s["path"])
                room -= size
            else:
                large.append(row["file"])
        new.append(row)
        have.add(row["file"].casefold())
    return new, large


def _when(v) -> float:
    try:
        return datetime.datetime.fromisoformat(str(v)).timestamp()
    except ValueError:
        return 0.0


def _mark_out(R: dict, m: dict) -> dict:
    out = {k: v for k, v in m.items() if k not in OWN}
    for k in kept.FIELDS:
        if out.get(k):
            out[k] = os.path.basename(str(out[k]).replace("\\", "/"))
    ln = m.get("link")
    if isinstance(ln, dict) and ln.get("set") in R["sets"]:
        out["link"] = {"file": S.file_name(R["sets"][ln["set"]]), "page": ln.get("page") or 1}
    return copy.deepcopy(out)


def _print(rec: dict) -> str:
    return hashlib.sha1(json.dumps(rec, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _mark_in(R: dict, sid: str, row: dict, own: dict | None) -> dict:
    m = copy.deepcopy(row["mark"])
    ln = m.get("link")
    if isinstance(ln, dict) and "file" in ln:
        m["link"] = {"set": Q.set_of(R, {"file": str(ln["file"])}) or sid, "page": ln["page"]}
    m.update(id=own["id"] if own else S.new_id(R, "K"), set=sid, page=int(row["page"]))
    if own is not None:
        for k in ("src", *kept.FIELDS):
            if own.get(k):
                m[k] = own[k]
    m["pts"] = S._pts(m["pts"], S.MARK_NEEDS.get(m["kind"], 1))
    return m


def _join_marks(R: dict, P: dict, pushed: dict) -> dict:
    """Markups: whoever changed one since the last time counts; when both did, the later version counts, with the words of the one who changed them. The replies of both stay, and other new words of the earlier one stay as a reply. One that was changed is not taken away by somebody who did not see the change."""
    seen = (R.get("request_share") or {}).get("marks") or {}
    words = (R.get("request_share") or {}).get("words") or {}
    files = {s["file"].casefold() for s in P["sets"]}
    told = {"in": 0, "out": 0}
    mine = {}
    for m in R["marks"]:
        f = S.file_name(R["sets"][m["set"]]) if m["set"] in R["sets"] else ""
        if f.casefold() in files:
            m.setdefault("nm", M.name_of(m))
            mine[m["nm"]] = m
    pages = {sid: {p["n"] for p in s["pages"]} for sid, s in R["sets"].items()}
    put: dict = {}
    dropped = set()
    for nm in dict.fromkeys([*mine, *P["marks"]]):
        m, row = mine.get(nm), P["marks"].get(nm)
        out = None if m is None else {"file": S.file_name(R["sets"][m["set"]]), "page": m["page"], "mark": _mark_out(R, m)}
        a, b, was = _print(out) if out else "", _print(row) if row else "", seen.get(nm, "")
        if pushed.get(nm) == b and b and a != b:
            was = b
        if out and nm in P["dead_marks"]:
            if a == was:
                dropped.add(nm)
                told["in"] += 1
                continue
            P["dead_marks"].pop(nm)
        if a == b:
            continue
        if row and not out and was and b == was and Q.set_of(R, {"file": str(row["file"])}):
            P["marks"].pop(nm)
            P["dead_marks"][nm] = Q.ms()
            pushed[nm] = ""
            told["out"] += 1
            continue
        if out and (not row or b == was):
            P["marks"][nm] = out
            pushed[nm] = a
            told["out"] += 1
            continue
        if row and out and a != was:
            first, second = (out, row) if _when(out["mark"].get("changed") or out["mark"].get("when")) > _when(row["mark"].get("changed") or row["mark"].get("when")) else (row, out)
            row = copy.deepcopy(first)
            before = words.get(nm)
            if before and before == _print(str(first["mark"].get("text") or "")):
                row["mark"]["text"] = second["mark"].get("text") or ""
            said = {r.get("nm") or _print(r): r for v in (second, first) for r in v["mark"].get("replies") or []}
            other = str(second["mark"].get("text") or "")
            if other and other != str(row["mark"].get("text") or "") and before != _print(other):
                tag = "fc-%s" % hashlib.sha1((nm + other).encode()).hexdigest()[:32]
                said[tag] = {"nm": tag, "author": "FormCAD", "when": second["mark"].get("changed") or second["mark"].get("when") or "", "text": "Two people changed this markup at the same time. The other words were: %s" % other}
            row["mark"]["replies"] = sorted(said.values(), key=lambda r: _when(r.get("when")))
            if _print(row) != b:
                P["marks"][nm] = row
                pushed[nm] = _print(row)
                told["out"] += 1
        sid = Q.set_of(R, {"file": str(row["file"])})
        if not sid or int(row["page"]) not in pages[sid]:
            continue
        put[nm] = (sid, row)
        told["in"] += 1
    for i, m in enumerate(R["marks"]):
        if m.get("nm") in put:
            sid, row = put.pop(m["nm"])
            R["marks"][i] = _mark_in(R, sid, row, m)
    if len(R["marks"]) + len(put) > S.MAX_MARKS:
        raise ShareError("The project and the shared file have more than %d markups together." % S.MAX_MARKS)
    R["marks"] = [m for m in R["marks"] if m.get("nm") not in dropped] + [_mark_in(R, sid, row, None) for sid, row in put.values()]
    return told


def _paper_out(x: dict) -> dict:
    out = copy.deepcopy({k: v for k, v in x.items() if k != "id"})
    for k in out["links"]:
        k.pop("set", None)
    return out


def _fill(R: dict, x: dict) -> dict:
    for k in x["links"]:
        if k["kind"] in ("set", "sheet", "mark") and not k.get("set"):
            k["set"] = Q.set_of(R, k)
    return x


def join_paper(x: dict, y: dict, pushed: dict) -> dict:
    """Lays the paper of the shared file over the own one, field by field and entry by entry. A step that was taken back here after it
    was shared is taken back there too, unless somebody has changed it since."""
    uid = x["uid"]
    for f, b in y["at"].items():
        a = int(x["at"].get(f) or 0)
        if a == b:
            continue
        if pushed.get((uid, f)) == b:
            x["at"][f] = max(Q.ms(), b + 1)
        elif b > a and f in y:
            x[f], x["at"][f] = copy.deepcopy(y[f]), b
    for f, v in y.items():
        if f not in x:
            x[f] = copy.deepcopy(v)
    gone = x.setdefault("gone", {})
    for lst in Q.LISTS:
        if lst not in x and lst not in y:
            continue
        mine, theirs = {r["id"]: r for r in x.get(lst) or []}, {r["id"]: r for r in y.get(lst) or []}
        rows = []
        for key in dict.fromkeys([*theirs, *mine]):
            r, s = mine.get(key), theirs.get(key)
            g, h = int(gone.get(key) or 0), int(y["gone"].get(key) or 0)
            if r and h and not g and pushed.get((uid, "gone", key)) == h:
                r["at"] = max(Q.ms(), h + 1)
                y["gone"].pop(key)
                h = 0
            elif not r and s and not g and pushed.get((uid, key)) == s["at"]:
                gone[key] = max(Q.ms(), s["at"] + 1)
                continue
            elif r and s and r["at"] != s["at"] and pushed.get((uid, key)) == s["at"]:
                r["at"] = max(Q.ms(), s["at"] + 1)
            last = r if s is None or r and r["at"] >= s["at"] else copy.deepcopy(s)
            if last["at"] <= max(g, h):
                gone[key] = max(g, h)
                continue
            gone.pop(key, None)
            rows.append(last)
        x[lst] = sorted(rows, key=lambda r: (r.get("order", 0) if lst == "steps" else _when(r.get("when")) if lst in ("answers", "log") else 0, r["at"] if lst in ("answers", "log") else 0))
    for key, h in y["gone"].items():
        gone[key] = max(int(gone.get(key) or 0), int(h))
    x["changed"] = max(str(x.get("changed") or ""), str(y.get("changed") or ""), key=_when)
    return x


def _note_pushed(x: dict, y: dict | None, pushed: dict) -> None:
    uid = x["uid"]
    for f, a in x["at"].items():
        if y is None or a > int(y["at"].get(f) or 0):
            pushed[(uid, f)] = a
    for lst in Q.LISTS:
        theirs = {r["id"]: r["at"] for r in (y or {}).get(lst) or []}
        for r in x.get(lst) or []:
            if r["at"] > theirs.get(r["id"], 0):
                pushed[(uid, r["id"])] = r["at"]
    for key, g in (x.get("gone") or {}).items():
        if g > int(((y or {}).get("gone") or {}).get(key) or 0):
            pushed[(uid, "gone", key)] = g


def join(R: dict, d, P: dict, who: str, pushed: dict) -> dict:
    """Both sides after this hold the same, but for drafts, which stay with the person who writes them."""
    told = {"new": [], "changed": [], "sent": 0, "renumbered": []}
    s = Q.setup(R)
    theirs = P["setup"] if isinstance(P["setup"].get("at"), dict) else {"at": {}}
    s["at"] = dict(s["at"])
    for k, b in theirs["at"].items():
        if k in theirs and int(b) > int(s["at"].get(k) or 0):
            s[k], s["at"][k] = theirs[k], b
    if s["at"]:
        R[Q.SETUP] = s
        P["setup"] = copy.deepcopy(s)
    mine = {x["uid"]: x for x in Q.papers(R)}
    for uid in list(P["dead"]):
        x = mine.get(uid)
        if x is not None and x["status"] != "Draft":
            if all(int(a) <= int(P["dead"][uid]) for a in x["at"].values()) and pushed.get((uid, "dead")) != P["dead"][uid]:
                R[Q.KEY] = [y for y in Q.papers(R) if y["uid"] != uid]
                mine.pop(uid)
            else:
                P["dead"].pop(uid)
    for uid, y in list(P["papers"].items()):
        x = mine.get(uid)
        if x is None or x["status"] == "Draft":
            made = pushed.get((uid, "made"))
            if made and all(pushed.get((uid, f)) == b for f, b in y["at"].items()):
                P["papers"].pop(uid)
                P["dead"][uid] = Q.ms()
                pushed[(uid, "dead")] = P["dead"][uid]
                continue
        if x is None:
            x = copy.deepcopy(y)
            x["id"] = S.new_id(R, "Q")
            Q.papers(R).append(x)
            mine[uid] = x
            told["new"].append(uid)
            continue
        if x["status"] == "Draft":
            x["at"]["status"] = 0
            pushed.pop((uid, "status"), None)
        before = _print(_paper_out(x))
        join_paper(x, copy.deepcopy(y), pushed)
        if _print(_paper_out(x)) != before:
            told["changed"].append(uid)
    taken = {(y["kind"], y["number"].casefold()): uid for uid, y in P["papers"].items()}
    for x in Q.papers(R):
        if x["kind"] in LATER and x["steps"]:
            SUB.settle(x)
        if x["uid"] not in P["papers"] and taken.get((x["kind"], x["number"].casefold()), x["uid"]) != x["uid"]:
            old, x["number"] = x["number"], ""
            Q.put(x, "number", Q.next_number(R, x["kind"]))
            Q.told(x, who, "Number changed", "From %s to %s: somebody else had taken it" % (old, x["number"]))
            Q.on_sheet(R, x, who)
            told["renumbered"].append([old, x["number"]])
    for x in Q.papers(R):
        if x["status"] == "Draft":
            continue
        y, out = P["papers"].get(x["uid"]), _paper_out(x)
        if y is None:
            pushed[(x["uid"], "made")] = 1
        if y is None or _print(out) != _print(y):
            _note_pushed(x, y, pushed)
            P["papers"][x["uid"]] = out
            told["sent"] += 1
    marks = _join_marks(R, P, pushed)
    for x in Q.papers(R):
        _fill(R, x)
    Q.index(R)
    told.update(marks_in=marks["in"], marks_out=marks["out"])
    here = {S.file_name(s).casefold() for s in R["sets"].values()}
    shown = {nm: row for nm, row in P["marks"].items() if str(row["file"]).casefold() in here}
    new = {"desk": P["desk"], "marks": {nm: _print(row) for nm, row in shown.items()}, "words": {nm: _print(str(row["mark"].get("text") or "")) for nm, row in shown.items()}, "sets": sorted({s["file"].casefold() for s in P["sets"]})}
    was = R.get("request_share") or {}
    if any(was.get(k) != v for k, v in new.items()):
        R["request_share"] = new
    return told


LATER = ("submittal", "round")


def blobs_of(P: dict) -> set:
    return {f["kept"] for x in P["papers"].values() for f in x["files"]} | {str(m["mark"]["kept"]) for m in P["marks"].values() if kept.NAME.match(str(m["mark"].get("kept") or ""))}


def take_blobs(path: str, P: dict, d) -> list:
    """The attached files that this project does not have yet."""
    lost = []
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        for n in blobs_of(P):
            if n in d.blobs:
                continue
            if n not in names or z.getinfo(n).file_size > kept.MOST:
                lost.append(n)
                continue
            data = z.read(n)
            if n.split("/")[1][:24] != _digest(data):
                raise ShareError("An attached file in the shared file is damaged. Nothing was changed.")
            d.blobs[n] = data
    return lost


def _digest(data: bytes) -> str:
    from app.solid import blobs

    return blobs.digest(data)


def write(path: str, P: dict, d_blobs: dict, new_sets: list, old: str) -> None:
    """The new shared file takes the place of the old one in one step."""
    want = blobs_of(P)
    rows = [{k: v for k, v in s.items() if k != "path"} for s in P["sets"]]
    tmp = "%s.%s.part" % (path, os.urandom(4).hex())
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("review.json", json.dumps({**P, "sets": rows}, separators=(",", ":"), sort_keys=True, ensure_ascii=False))
            done = set()
            if old:
                with zipfile.ZipFile(old) as was:
                    for info in was.infolist():
                        n = info.filename
                        if n in done or not (n in want or n.startswith("sheets/") and any(s.get("sha") == n[7:] for s in rows)):
                            continue
                        z.writestr(n, was.read(info), zipfile.ZIP_STORED)
                        done.add(n)
            for n in sorted(want - done):
                if n in d_blobs:
                    z.writestr(n, d_blobs[n], zipfile.ZIP_STORED)
            for s in new_sets:
                if s.get("path") and "sheets/" + s["sha"] not in done:
                    z.write(s["path"], "sheets/" + s["sha"], zipfile.ZIP_STORED)
                    done.add("sheets/" + s["sha"])
        os.replace(tmp, path)
    except OSError as err:
        raise ShareError("The shared file could not be written: %s" % (err.strerror or err))
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def pushed_of(window: str) -> dict:
    """What this window has put into the shared file since it was opened, to tell a step taken back here from a change of somebody else."""
    if len(_pushed) > 200:
        _pushed.clear()
    return _pushed.setdefault(window, {})
