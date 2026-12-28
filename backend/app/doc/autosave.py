import copy
import io
import json
import logging
import os
import platform
import re
import threading
import time
import zipfile
from datetime import datetime, timezone

from app.core import busy, runtime
from app.doc import container, events, ondisk
from app.sysvars.defs import BY_NAME

PATTERN = re.compile(r"^(?P<title>.+)_(?P<inst>\d{1,10}-[0-9a-f]{1,32})_(?P<uid>\d+)\.sv\$$")
LOCK_FRESH = 300.0
LOCK_REFRESH = 60.0
MAX_SCAN = 10000
TICK = 2.0
QUIET = 3.0
LONGEST = 30.0
MOST = 55.0
STANDARD = {10, BY_NAME["SAVETIME"].default}
RETRY = 30.0
WATCHED = 40.0
MANY = 200
HEAVY = 500_000
CHUNK = 400
BREATH = 0.003
STALE_PART = 86400.0
ABOUT = "recovery.json"
OWN_FILES = (".fcad", ".dxf", ".dwg")


def sanitize_title(title: str) -> str:
    out = "".join(c if (c.isalnum() or c in " .-_()") else "-" for c in title)[:80].strip(" .")
    while len(out.encode("utf-8", "replace")) > 160:
        out = out[:-1].strip(" .")
    return out or "Drawing"


def about(doc) -> dict:
    return {"title": doc.name, "path": doc.path, "file": getattr(doc, "disk", None) if doc.path else None, "kind": doc.kind, "objects": len(doc.drawing.ents)}


def read_about(path: str) -> dict:
    """What a recovery file says of itself, without reading the drawing. Raises where it is no whole container."""
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        if container.DOCUMENT not in names:
            raise zipfile.BadZipFile("no drawing in it")
        if ABOUT in names and zf.getinfo(ABOUT).file_size <= container.MAX_MANIFEST:
            told = json.loads(zf.read(ABOUT))
        else:
            told = json.loads(zf.read(container.MANIFEST)) if container.MANIFEST in names else {}
    if not isinstance(told, dict):
        raise ValueError("not a description")
    path = told.get("path")
    told["path"] = path if isinstance(path, str) and os.path.isabs(path) and path.lower().endswith(OWN_FILES) else ""
    return told


def moved_on(told: dict) -> bool:
    """The drawing's own file is no longer the one the copy was made beside: saved again, or changed from outside."""
    if not told.get("path") or not os.path.exists(told["path"]):
        return False
    known, path = told.get("file"), os.path.realpath(told["path"])
    return not isinstance(known, dict) or not known.get("stamp") or ondisk.same({**known, "path": path}, path) == "changed"


def settled(doc):
    """The drawing as it was before the command that is still running."""
    d, tx = doc.drawing, doc._tx
    if tx is None or not len(tx.before):
        return d
    view = copy.copy(d)
    view.recorder = None
    view.ents = dict(d.ents)
    view.spaces = {name: list(handles) for name, handles in d.spaces.items()}
    view.header = dict(d.header)
    view.tables = {}
    for name, table in d.tables.items():
        twin = copy.copy(table)
        twin._items, twin._free = dict(table._items), {}
        view.tables[name] = twin
    view.restore(tx.before)
    return view


def broken(d) -> list:
    """Objects with an endless or impossible number, as damaged files bring them. No file can hold them."""
    out = []
    for e in list(d.ents.values()):
        try:
            json.dumps(e.as_row(), allow_nan=False)
        except ValueError:
            out.append(e)
    return out


def without_broken(doc) -> bytes | None:
    with doc.lock:
        d = settled(doc)
        bad = {e.handle for e in broken(d)}
        if not bad:
            return None
        view = copy.copy(d)
        view.recorder = None
        view.ents = {h: e for h, e in d.ents.items() if h not in bad}
        view.spaces = {name: [h for h in handles if h not in bad] for name, handles in d.spaces.items()}
        return container.encode(view, doc.name, doc.created, doc.kind, True)


class Moved(Exception):
    pass


def encode_in_steps(doc, breath: float = BREATH) -> bytes:
    """The same content as container.encode, read a few hundred objects at a time so that the drawing stays usable. Raises Moved when it changes meanwhile."""
    from app.doc import editstate
    from app.solid import blobs

    with doc.lock:
        state, tx = doc.state_id, doc._tx
        noted = len(tx.before) if tx is not None else 0
        view = settled(doc)
        hollow = copy.copy(view)
        hollow.recorder = None
        hollow.spaces = {name: [] for name in view.spaces}
        head = editstate.persistent_dict(hollow, True)
        kept = set(head["spaces"])
        handles = [h for name, listed in view.spaces.items() if name in kept for h in listed if h in view.ents]
        del head["entities"]
        start = json.dumps(head, separators=(",", ":"), allow_nan=False)[:-1] + ',"entities":['
        manifest = container.build_manifest(view, doc.name, doc.created, None, doc.kind)
        parts = blobs.container_entries(view)
        whole = view is not doc.drawing
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.writestr(container.MANIFEST, json.dumps(manifest, indent=2, allow_nan=False))
        with zf.open(container.DOCUMENT, "w", force_zip64=True) as out:
            out.write(start.encode("utf-8"))
            for at in range(0, len(handles), CHUNK):
                with doc.lock:
                    if doc.state_id != state or doc._tx is not tx or tx is not None and len(tx.before) != noted:
                        raise Moved
                    ents = view.ents if whole else doc.drawing.ents
                    text = json.dumps([ents[h].as_row() for h in handles[at:at + CHUNK]], separators=(",", ":"), allow_nan=False)
                out.write(((b"," if at else b"") + text[1:-1].encode("utf-8")))
                if breath:
                    time.sleep(breath)
            out.write(b"]}")
        for name, data in parts:
            zf.writestr(name, data)
    return buf.getvalue()


def with_about(data: bytes, told: dict) -> bytes:
    buf = io.BytesIO(data)
    with zipfile.ZipFile(buf, "a", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(ABOUT, json.dumps(told))
    return buf.getvalue()


class AutoSaver:
    def __init__(self, folder_fn, docs_fn, savetime_fn):
        self.folder_fn = folder_fn
        self.docs_fn = docs_fn
        self.savetime_fn = savetime_fn
        self.instance = "%d-%x" % (os.getpid(), int(time.time() * 1000))
        self.thread = None
        self.stop_event = threading.Event()
        self.last_lock = 0.0
        self.files = threading.RLock()
        self.seen: dict = {}
        self.cost: dict = {}
        self.moved: dict = {}
        self.failed: dict = {}
        self.known: dict = {}
        self.told: tuple = ()
        self.started = 0.0

    def folder(self) -> str:
        path = str(self.folder_fn())
        os.makedirs(path, mode=0o700, exist_ok=True)
        return path

    def lock_path(self, instance: str = "") -> str:
        return os.path.join(self.folder(), (instance or self.instance) + ".lock")

    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.refresh_lock(True)
        self.sweep_locks()
        self.told = tuple(x["file"] for x in self.listing())
        self.started = time.time()
        self.thread = threading.Thread(target=self.loop, name="formcad-autosave", daemon=True)
        self.thread.start()

    def stop(self, clean: bool = True) -> None:
        """A drawing with unsaved work keeps its copy: whoever chose not to save has closed it, and nobody asked about the others."""
        self.stop_event.set()
        if clean:
            for doc in self.docs_fn():
                if not doc.dirty:
                    self.discard(doc)
            self.last_save()
            try:
                os.unlink(self.lock_path())
            except OSError:
                pass

    def refresh_lock(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self.last_lock < LOCK_REFRESH:
            return
        try:
            if self.last_lock and os.path.exists(self.lock_path()):
                os.utime(self.lock_path())
            else:
                mine = {"pid": os.getpid(), "host": platform.node(), "born": runtime.born(os.getpid())}
                container.atomic_write(self.lock_path(), json.dumps(mine).encode("utf-8"), 0o600)
            self.last_lock = now
        except OSError:
            pass

    def loop(self) -> None:
        while not self.stop_event.wait(TICK):
            try:
                self.refresh_lock()
                self.run_once()
                if time.time() - self.started < WATCHED:
                    self.tell()
            except Exception:
                logging.getLogger("formcad.autosave").exception("the autosave stopped for a moment")

    def tell(self) -> None:
        """An engine that lost its window goes on for a few seconds; what it leaves is offered as soon as it has gone."""
        now = tuple(x["file"] for x in self.listing())
        if now != self.told:
            self.told = now
            events.publish({"type": "docs", "reason": "recovery", "count": len(now)})

    def file_for(self, doc) -> str:
        number = getattr(doc, "number", 0)
        return os.path.join(self.folder(), "%s_%s_%d.sv$" % (sanitize_title(doc.name), self.instance, number))

    def longest(self, doc) -> float:
        return min(MOST, max(LONGEST, self.cost.get(doc.id, 0.0) * 20))

    def due(self, doc, now: float) -> bool:
        """A few seconds after the last change, and within a minute while changes go on. A SAVETIME that a person chose is kept as it is: that many minutes, or never for 0."""
        minutes = self.savetime_fn()
        if minutes <= 0 or not doc.dirty or doc.state_id == doc.autosaved_state or not doc.dirty_since:
            return False
        if now - self.failed.get(doc.id, 0.0) < RETRY:
            return False
        if minutes not in STANDARD:
            return now - doc.dirty_since >= minutes * 60.0
        state, since = self.seen.get(doc.id, (None, now))
        if state != doc.state_id:
            self.seen[doc.id] = (doc.state_id, now)
            since = now
        quiet = max(QUIET, self.cost.get(doc.id, 0.0) * 4)
        return now - since >= quiet or now - doc.dirty_since >= self.longest(doc)

    def run_once(self, now: float | None = None) -> int:
        now = now if now is not None else time.time()
        count = 0
        docs = list(self.docs_fn())
        for doc in docs:
            if self.due(doc, now):
                late = self.moved.get(doc.id, 0) >= 3 and now - doc.dirty_since >= self.longest(doc)
                if self.write(doc, 1.0, gently=not late):
                    count += 1
            elif not doc.dirty and doc.autosave_file:
                self.discard(doc)
        open_ids = {d.id for d in docs}
        for kept in (self.seen, self.cost, self.moved, self.failed):
            for gone in [k for k in kept if k not in open_ids]:
                kept.pop(gone, None)
        return count

    def save_now(self, wait: float = 1.0) -> int:
        count = 0
        for doc in list(self.docs_fn()):
            if doc.dirty and doc.state_id != doc.autosaved_state:
                if self.write(doc, wait):
                    count += 1
        self.refresh_lock(True)
        return count

    def last_save(self) -> None:
        if self.savetime_fn() > 0:
            self.save_now(3.0)

    def write(self, doc, wait: float = -1, gently: bool = False) -> bool:
        """`gently` lets go of a large drawing between steps and gives up when it changes, so that nobody waits for the autosave."""
        try:
            return self._write(doc, wait, gently)
        except (ValueError, container.ContainerError) as err:
            try:
                state, told, data = doc.state_id, about(doc), without_broken(doc)
                if data is not None:
                    self._put(doc, state, told, data)
                    return True
            except Exception as again:
                err = again
            return self._failed(doc, err)

    def _put(self, doc, state: int, told: dict, data: bytes) -> bool:
        data = with_about(data, told)
        with self.files:
            if not doc.dirty or not any(d is doc for d in self.docs_fn()):
                return False
            target = doc.autosave_file or self.file_for(doc)
            container.atomic_write(target, data, 0o600)
            doc.autosave_file = target
            doc.autosaved_state = state
            doc.dirty_since = 0.0 if doc.state_id == state else time.time()
        return True

    def _failed(self, doc, err: Exception) -> bool:
        logging.getLogger("formcad.autosave").error("a drawing could not be autosaved", exc_info=err)
        doc.dirty_since = time.time()
        if doc.id not in self.failed:
            reason = err.strerror if isinstance(err, OSError) and err.strerror else str(err) or type(err).__name__
            events.publish({"type": "docs", "reason": "autosave-failed", "id": doc.id, "name": doc.name, "message": reason})
        self.failed[doc.id] = time.time()
        return False

    def _write(self, doc, wait: float, gently: bool) -> bool:
        began = time.monotonic()
        heavy = len(doc.drawing.ents) > MANY or sum(map(len, list(doc.drawing.blobs.values()))) > HEAVY
        try:
            at_rest = bool(doc.lock.lends) and not doc.lock.mine()
            if at_rest:
                with doc.settled() as drawing:
                    state, told = doc.state_id, about(doc)
                    data = container.encode(drawing, doc.name, doc.created, doc.kind, True)
            elif not doc.lock.acquire(timeout=wait):
                return False
            held = not at_rest
            try:
                if held:
                    state, told = doc.state_id, about(doc)
                if at_rest:
                    pass
                elif heavy and gently:
                    doc.lock.release()
                    held = False
                    data = encode_in_steps(doc)
                elif heavy:
                    data = encode_in_steps(doc, 0)
                else:
                    data = container.encode(settled(doc), doc.name, doc.created, doc.kind, True)
            finally:
                if held:
                    doc.lock.release()
            if not self._put(doc, state, told, data):
                return False
        except (ValueError, container.ContainerError):
            raise
        except busy.Busy:
            return False
        except Moved:
            self.moved[doc.id] = self.moved.get(doc.id, 0) + 1
            return False
        except Exception as err:
            return self._failed(doc, err)
        self.cost[doc.id] = time.monotonic() - began
        self.moved.pop(doc.id, None)
        self.failed.pop(doc.id, None)
        return True

    def discard(self, doc) -> None:
        with self.files:
            path = doc.autosave_file
            doc.autosave_file = ""
            if path:
                try:
                    os.unlink(path)
                except OSError:
                    pass

    def instance_alive(self, instance: str) -> bool:
        """Whether the engine that wrote the copy still runs. Its process says so; only for another computer on a shared folder the age of the lock has to do."""
        if instance == self.instance:
            return True
        try:
            path = self.lock_path(instance)
            age = time.time() - os.stat(path).st_mtime
            with open(path, encoding="utf-8") as fh:
                told = json.loads(fh.read(4096) or "{}")
        except (OSError, ValueError):
            return False
        told = told if isinstance(told, dict) else {}
        if told.get("host") and told["host"] != platform.node():
            return age <= LOCK_FRESH
        pid = int(instance.partition("-")[0])
        if pid == os.getpid() or not runtime._alive(pid):
            return False
        now = runtime.born(pid) if told.get("born") else ""
        return now == told["born"] if now else age <= LOCK_FRESH

    def listing(self) -> list:
        folder = self.folder()
        out = []
        adopted = {d.autosave_file for d in self.docs_fn() if d.autosave_file}
        try:
            with os.scandir(folder) as it:
                for i, entry in enumerate(it):
                    if i >= MAX_SCAN:
                        break
                    m = PATTERN.match(entry.name)
                    if not m or not entry.is_file(follow_symlinks=False):
                        continue
                    if os.path.join(folder, entry.name) in adopted:
                        continue
                    if self.instance_alive(m.group("inst")):
                        continue
                    st = entry.stat()
                    told = self.describe(os.path.join(folder, entry.name), st)
                    title = told.get("title")
                    out.append({"file": entry.name, "title": title if isinstance(title, str) and title else m.group("title"), "instance": m.group("inst"), "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"), "size": st.st_size, "mtime": st.st_mtime,
                                "path": told.get("path") or "", "kind": str(told.get("kind") or "drawing"), "objects": told.get("objects"), "damaged": bool(told.get("damaged")), "changed": moved_on(told)})
        except OSError:
            return []
        out.sort(key=lambda x: x["mtime"])
        for x in out:
            del x["mtime"]
        return out

    def describe(self, path: str, st) -> dict:
        key = (path, st.st_mtime_ns, st.st_size)
        if key not in self.known:
            if len(self.known) > 500:
                self.known.clear()
            try:
                self.known[key] = read_about(path)
            except OSError:
                return {}
            except Exception:
                self.known[key] = {"damaged": True}
        return self.known[key]

    def adopt(self, doc, path: str) -> bool:
        """The copy becomes this engine's own, so that no other FormCAD on the folder offers it while the drawing is open here."""
        target = self.file_for(doc)
        with self.files:
            try:
                os.replace(path, target)
            except OSError:
                return False
            doc.autosave_file = target
            doc.autosaved_state = doc.state_id
        return True

    def resolve(self, name: str):
        base = os.path.basename(name)
        if base != name or not PATTERN.match(base):
            return None
        if not any(x["file"] == base for x in self.listing()):
            return None
        return os.path.join(self.folder(), base)

    def remove_listed(self, name: str) -> bool:
        path = self.resolve(name)
        if path is None:
            return False
        try:
            os.unlink(path)
        except OSError:
            return False
        self.sweep_locks()
        return True

    def sweep_locks(self) -> None:
        folder = self.folder()
        live = set()
        try:
            names = os.listdir(folder)
        except OSError:
            return
        for n in names:
            m = PATTERN.match(n)
            if m:
                live.add(m.group("inst"))
        for n in names:
            if n.startswith(".fcad-") and n.endswith(".tmp"):
                try:
                    if time.time() - os.stat(os.path.join(folder, n)).st_mtime > STALE_PART:
                        os.unlink(os.path.join(folder, n))
                except OSError:
                    pass
            elif n.endswith(".lock"):
                inst = n[:-5]
                if inst != self.instance and inst not in live and not self.instance_alive(inst):
                    try:
                        os.unlink(os.path.join(folder, n))
                    except OSError:
                        pass
