import html
import json
import os
import re
import sqlite3
import threading
import time
import zipfile
from pathlib import Path

from app.core import reach

TEXT_EXT = (".md", ".txt", ".rst", ".csv", ".json", ".html", ".htm", ".xml")
DOC_EXT = (".pdf", ".docx", ".dxf")
MAX_FILES = 5000
MAX_BYTES = 50 * 1024 * 1024
CHUNK = 1800
MAX_SPACES = 50
_lock = threading.RLock()


class KnowledgeError(ValueError):
    pass


def _root() -> Path:
    from app.core import config

    p = Path(str(config.data_dir())) / "knowledge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(str(_root() / "index.sqlite"), timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, space TEXT, mtime REAL, size INTEGER, parts INTEGER, error TEXT)")
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS parts USING fts5(text, path UNINDEXED, space UNINDEXED, part UNINDEXED, label UNINDEXED, tokenize='unicode61 remove_diacritics 2')")
    return c


def spaces() -> list:
    f = _root() / "spaces.json"
    try:
        raw = json.loads(f.read_text())
    except (OSError, ValueError):
        return []
    return [s for s in raw if isinstance(s, dict) and s.get("name") and s.get("folder")] if isinstance(raw, list) else []


def _save_spaces(items: list) -> None:
    (_root() / "spaces.json").write_text(json.dumps(items, indent=1))


def _check_name(name: str) -> str:
    n = str(name or "").strip()
    if not re.match(r"^[A-Za-z0-9 _.-]{1,60}$", n):
        raise KnowledgeError("A knowledge space name is 1 to 60 letters, digits, spaces, dots, dashes or underscores.")
    return n


def add_space(name: str, folder: str) -> dict:
    n = _check_name(name)
    full = os.path.realpath(os.path.expanduser(str(folder or "")))
    reach.need(os.path.expanduser(str(folder or "")), KnowledgeError)
    if not os.path.isdir(full):
        raise KnowledgeError("%s is not a folder on this computer." % folder)
    with _lock:
        items = [s for s in spaces() if s["name"] != n]
        if len(items) >= MAX_SPACES:
            raise KnowledgeError("FormCAD keeps at most %d knowledge spaces." % MAX_SPACES)
        items.append({"name": n, "folder": full, "added": time.strftime("%Y-%m-%d %H:%M")})
        _save_spaces(items)
    return index(n)


def remove_space(name: str) -> dict:
    with _lock:
        items = spaces()
        if not any(s["name"] == name for s in items):
            raise KeyError("There is no knowledge space %s." % name)
        _save_spaces([s for s in items if s["name"] != name])
        c = _db()
        with c:
            c.execute("DELETE FROM parts WHERE space = ?", (name,))
            c.execute("DELETE FROM files WHERE space = ?", (name,))
        c.close()
    return {"removed": name}


def _clean(s: str) -> str:
    return re.sub(r"[ \t\r\f\v]+", " ", re.sub(r"\n{3,}", "\n\n", s)).strip()


def _chunks(text: str, label: str) -> list:
    text = _clean(text)
    out, i = [], 0
    while i < len(text):
        j = min(len(text), i + CHUNK)
        if j < len(text):
            k = text.rfind("\n", i + CHUNK // 2, j)
            if k < 0:
                k = text.rfind(" ", i + CHUNK // 2, j)
            j = k if k > 0 else j
        part = text[i:j].strip()
        if part:
            out.append((label, part))
        i = j
    return out


def _extract(path: str) -> list:
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXT:
        with open(path, "rb") as f:
            raw = f.read(MAX_BYTES).decode("utf-8", "replace")
        if ext in (".html", ".htm", ".xml"):
            raw = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)))
        return _chunks(raw, "")
    if ext == ".pdf":
        from pypdf import PdfReader

        out = []
        r = PdfReader(path)
        for i, page in enumerate(r.pages[:2000]):
            try:
                t = page.extract_text() or ""
            except Exception:
                t = ""
            out += [("page %d" % (i + 1), p) for _, p in _chunks(t, "")]
        return out
    if ext == ".docx":
        with zipfile.ZipFile(path) as z:
            if z.getinfo("word/document.xml").file_size > 128 * 1024 * 1024:
                raise KnowledgeError("The document is larger than FormCAD reads.")
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        return _chunks(html.unescape(re.sub(r"<[^>]+>", "", xml)), "")
    if ext == ".dxf":
        import ezdxf

        doc = ezdxf.readfile(path)
        lines = []
        for e in doc.modelspace().query("TEXT MTEXT"):
            lines.append(e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text)
        return _chunks("\n".join(lines), "drawing text")
    return []


def index(name: str = "") -> dict:
    todo = [s for s in spaces() if not name or s["name"] == name]
    if name and not todo:
        raise KeyError("There is no knowledge space %s." % name)
    done = {"files": 0, "parts": 0, "skipped": 0, "unchanged": 0, "errors": []}
    with _lock:
        c = _db()
        try:
            for s in todo:
                seen = set()
                count = 0
                for root, dirs, files in os.walk(s["folder"]):
                    dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                    for fn in sorted(files):
                        if fn.startswith(".") or not fn.lower().endswith(TEXT_EXT + DOC_EXT):
                            continue
                        p = os.path.join(root, fn)
                        count += 1
                        if count > MAX_FILES:
                            done["skipped"] += 1
                            continue
                        try:
                            st = os.stat(p)
                        except OSError:
                            continue
                        seen.add(p)
                        if st.st_size > MAX_BYTES or reach.refusal(p):
                            done["skipped"] += 1
                            continue
                        row = c.execute("SELECT mtime, size FROM files WHERE path = ?", (p,)).fetchone()
                        if row and abs(row[0] - st.st_mtime) < 1e-6 and row[1] == st.st_size:
                            done["unchanged"] += 1
                            continue
                        try:
                            parts = _extract(p)
                            err = ""
                        except Exception as e:
                            parts, err = [], "%s: %s" % (e.__class__.__name__, str(e)[:120])
                            done["errors"].append({"file": p, "error": err})
                        with c:
                            c.execute("DELETE FROM parts WHERE path = ?", (p,))
                            c.executemany("INSERT INTO parts (text, path, space, part, label) VALUES (?, ?, ?, ?, ?)", [(t, p, s["name"], i, lab) for i, (lab, t) in enumerate(parts)])
                            c.execute("INSERT OR REPLACE INTO files (path, space, mtime, size, parts, error) VALUES (?, ?, ?, ?, ?, ?)", (p, s["name"], st.st_mtime, st.st_size, len(parts), err))
                        done["files"] += 1
                        done["parts"] += len(parts)
                gone = [r[0] for r in c.execute("SELECT path FROM files WHERE space = ?", (s["name"],)) if r[0] not in seen]
                with c:
                    for p in gone:
                        c.execute("DELETE FROM parts WHERE path = ?", (p,))
                        c.execute("DELETE FROM files WHERE path = ?", (p,))
        finally:
            c.close()
    done["errors"] = done["errors"][:20]
    return done


def listing() -> dict:
    with _lock:
        c = _db()
        try:
            out = []
            for s in spaces():
                f, p = c.execute("SELECT COUNT(*), COALESCE(SUM(parts), 0) FROM files WHERE space = ?", (s["name"],)).fetchone()
                bad = c.execute("SELECT COUNT(*) FROM files WHERE space = ? AND error != ''", (s["name"],)).fetchone()[0]
                out.append({**s, "files": f, "parts": p, "unreadable": bad})
        finally:
            c.close()
    return {"spaces": out}


def _query(q: str) -> str:
    words = re.findall(r"[\w][\w'.-]*", q, re.UNICODE)[:20]
    if not words:
        raise KnowledgeError("Give some words to search for.")
    return " ".join('"%s"' % w.replace('"', "") for w in words)


def search(q: str, space: str = "", limit: int = 10) -> dict:
    expr = _query(q)
    limit = max(1, min(int(limit), 50))
    with _lock:
        c = _db()
        try:
            sql = "SELECT path, space, part, label, snippet(parts, 0, '[', ']', ' ... ', 24), bm25(parts) FROM parts WHERE parts MATCH ?"
            args = [expr]
            if space:
                sql += " AND space = ?"
                args.append(space)
            rows = c.execute(sql + " ORDER BY bm25(parts) LIMIT ?", args + [limit]).fetchall()
            if not rows and len(expr.split()) > 1:
                rows = c.execute(sql + " ORDER BY bm25(parts) LIMIT ?", [" OR ".join(expr.split())] + args[1:] + [limit]).fetchall()
        finally:
            c.close()
    return {"query": q, "results": [{"file": r[0], "space": r[1], "part": r[2], "where": r[3], "snippet": r[4], "score": round(-float(r[5]), 3)} for r in rows]}


def read(path: str, part: int = -1) -> dict:
    with _lock:
        c = _db()
        try:
            known = c.execute("SELECT space, parts FROM files WHERE path = ?", (path,)).fetchone()
            if not known:
                raise KeyError("%s is not in a knowledge space." % path)
            if part >= 0:
                rows = c.execute("SELECT part, label, text FROM parts WHERE path = ? AND part = ?", (path, int(part))).fetchall()
            else:
                rows = c.execute("SELECT part, label, text FROM parts WHERE path = ? ORDER BY part LIMIT 20", (path,)).fetchall()
        finally:
            c.close()
    rows = sorted(rows, key=lambda r: int(r[0]))
    return {"file": path, "space": known[0], "parts": known[1], "text": [{"part": int(r[0]), "where": r[1], "text": r[2]} for r in rows]}
