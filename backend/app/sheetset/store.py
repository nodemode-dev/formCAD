import copy
import json
import os
import threading
import uuid

from app.core import config, reach
from app.doc import container

EXT = ".fcset"
FORMAT = "formcad-sheetset"
VERSION = 1
MAX_BYTES = 16 * 1024 * 1024
MAX_SHEETS = 5000
RECENT = 12

lock = threading.RLock()
_cache: dict = {}


class SheetSetError(ValueError):
    pass


def new_id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:8]


def blank(name: str) -> dict:
    return {"format": FORMAT, "version": VERSION, "id": uuid.uuid4().hex, "rev": 1, "name": name, "description": "", "props": {}, "groups": [], "sheets": []}


def full_path(path: str) -> str:
    raw = os.path.expanduser(str(path or "").strip().strip('"'))
    if not raw or "\x00" in raw:
        raise SheetSetError("Give the file name of a sheet set.")
    if not raw.lower().endswith(EXT):
        raw += EXT
    return os.path.realpath(raw)


def needed(path: str) -> None:
    raw = os.path.expanduser(str(path).strip().strip('"'))
    reach.need(raw if raw.lower().endswith(EXT) else raw + EXT, SheetSetError)


def stamp(full: str) -> str:
    try:
        st = os.stat(full)
    except OSError:
        return ""
    return "%x-%x" % (st.st_mtime_ns, st.st_size)


def _text(v, limit=2000) -> str:
    return str(v if v is not None else "").replace("\r", " ").strip()[:limit]


def clean(raw) -> dict:
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        raise SheetSetError("The file is not a formCAD sheet set.")
    if int(raw.get("version") or 0) > VERSION:
        raise SheetSetError("The sheet set was written by a newer formCAD.")
    out = blank(_text(raw.get("name"), 200) or "Sheet set")
    out["id"] = _text(raw.get("id"), 64) or out["id"]
    out["rev"] = int(raw.get("rev") or 1)
    out["description"] = _text(raw.get("description"))
    out["props"] = {_text(k, 64): _text(v) for k, v in (raw.get("props") or {}).items() if _text(k, 64)}
    seen = set()
    for g in raw.get("groups") or []:
        gid = _text(g.get("id"), 64)
        if gid and gid not in seen:
            seen.add(gid)
            out["groups"].append({"id": gid, "name": _text(g.get("name"), 200) or "Group"})
    ids = set()
    for s in (raw.get("sheets") or [])[:MAX_SHEETS]:
        sid = _text(s.get("id"), 64)
        if not sid or sid in ids:
            continue
        ids.add(sid)
        gid = _text(s.get("group"), 64)
        out["sheets"].append({"id": sid, "group": gid if gid in seen else "", "number": _text(s.get("number"), 64), "title": _text(s.get("title"), 400), "file": _text(s.get("file"), 4000), "layout": _text(s.get("layout"), 255),
                              "publish": bool(s.get("publish", True)), "props": {_text(k, 64): _text(v) for k, v in (s.get("props") or {}).items() if _text(k, 64)}})
    out["sheets"] = arranged(out)
    return out


def arranged(st: dict) -> list:
    order = {"": -1, **{g["id"]: i for i, g in enumerate(st["groups"])}}
    return sorted(st["sheets"], key=lambda s: order.get(s["group"], -1))


def load(path: str, own: bool = False) -> dict:
    full = full_path(path)
    if not own:
        needed(path)
    mark = stamp(full)
    if not mark:
        raise SheetSetError("The sheet set %s was not found." % os.path.basename(full))
    with lock:
        hit = _cache.get(full)
        if hit is not None and hit[0] == mark:
            return hit[1]
        if os.path.getsize(full) > MAX_BYTES:
            raise SheetSetError("The sheet set is larger than 16 MB.")
        try:
            with open(full, "r", encoding="utf-8") as fh:
                got = clean(json.load(fh))
        except (OSError, ValueError, AttributeError, TypeError) as err:
            raise SheetSetError(str(err) if isinstance(err, SheetSetError) else "The sheet set %s could not be read." % os.path.basename(full))
        got["path"] = full
        _cache[full] = (mark, got)
        return got


def save(st: dict, full: str) -> dict:
    out = {k: v for k, v in st.items() if k != "path"}
    out["sheets"] = arranged(st)
    out["rev"] = int(st.get("rev") or 0) + 1
    if not os.path.isdir(os.path.dirname(full)):
        raise SheetSetError("The folder %s does not exist." % os.path.dirname(full))
    try:
        container.atomic_write(full, json.dumps(out, ensure_ascii=False, indent=1).encode("utf-8"))
    except OSError as err:
        raise SheetSetError("The sheet set could not be saved: %s" % err)
    remember(full)
    return load(full)


def create(path: str, name: str = "") -> dict:
    full = full_path(path)
    needed(path)
    with lock:
        if os.path.lexists(full):
            raise SheetSetError("%s already exists; open it instead." % os.path.basename(full))
        return save(blank(_text(name, 200) or os.path.splitext(os.path.basename(full))[0]), full)


def change(path: str, fn):
    with lock:
        st = copy.deepcopy(load(path))
        full = st["path"]
        got = fn(st)
        return save(st, full), got


def there(st: dict, full: str) -> bool:
    return not reach.linked(full, st["path"]) and os.path.isfile(full)


def file_of(st: dict, sheet: dict) -> str:
    p = sheet["file"].replace("\\", "/")
    base = os.path.dirname(st["path"])
    full = p if os.path.isabs(p) else os.path.join(base, p)
    if not os.path.isfile(full):
        beside = os.path.join(base, os.path.basename(p))
        if os.path.isfile(beside):
            full = beside
    return os.path.realpath(full)


def stored(st: dict, full: str) -> str:
    base = os.path.dirname(st["path"])
    try:
        rel = os.path.relpath(full, base)
    except ValueError:
        return full
    return rel.replace(os.sep, "/") if rel.count("..") <= 3 else full


def _recent_file():
    return config.data_dir() / "sheetsets.json"


def recent() -> list:
    try:
        got = json.loads(_recent_file().read_text(encoding="utf-8"))
        return [p for p in got if isinstance(p, str) and os.path.isfile(p)][:RECENT]
    except (OSError, ValueError):
        return []


def remember(full: str) -> None:
    have = recent()
    if have[:1] == [full]:
        return
    try:
        container.atomic_write(str(_recent_file()), json.dumps([full] + [p for p in have if p != full][: RECENT - 1]).encode("utf-8"))
    except OSError:
        return
