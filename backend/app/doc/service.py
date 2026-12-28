import atexit
import functools
import json
import os
import re
import shutil
import threading
import time

from app.building import identity
from app.core import dropped
from app.doc import container, events, ondisk, templates
from app.doc.autosave import AutoSaver
from app.doc.document import Document
from app.doc.fastcopy import release_heap
from app.doc.model import Drawing
from app.interchange import foreign
from app.sysvars import registry as sv

EXT = ".fcad"
FOREIGN_EXT = (".dxf", ".dwg", ".dwt", ".svg", ".svgz", ".step", ".stp", ".iges", ".igs", ".3dm", ".stl", ".obj", ".3mf", ".glb", ".gltf", ".ply") + foreign.EXT
MAX_RECENT = 30
LEFT_BEHIND = 3600.0


class DocumentFault(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


def _opens(fn):
    @functools.wraps(fn)
    def run(self, path, *args, **kwargs):
        try:
            return fn(self, path, *args, **kwargs)
        except DocumentFault:
            raise
        except Exception as err:
            from app.interchange import faults

            if faults.own(err):
                raise DocumentFault(str(err)) from err
            faults.log("%s could not be opened" % path, err)
            raise DocumentFault(faults.not_opened(str(path), err), 500) from err

    return run


def _kind(manifest: dict) -> str:
    kind = manifest.get("kind")
    return kind if kind in templates.KINDS else "drawing"


def _endless(drawing) -> str:
    from app.doc import autosave

    bad = autosave.broken(drawing)
    if not bad:
        return "The drawing holds a number that cannot be stored. Run AUDIT with Fix, then save again."
    names = ", ".join("%s %X" % (e.kind, e.handle) for e in bad[:5]) + (" and %d more" % (len(bad) - 5) if len(bad) > 5 else "")
    return "The drawing was not saved: %s %s an endless or impossible size or place. Run AUDIT with Fix to remove %s, then save again." % (names, "has" if len(bad) == 1 else "have", "it" if len(bad) == 1 else "them")


def _sweep_beside(full: str) -> None:
    """A save that was cut off by a crash leaves its hidden work folder beside the drawing."""
    folder = os.path.dirname(full)
    try:
        with os.scandir(folder) as rows:
            for i, row in enumerate(rows):
                if i > 5000:
                    return
                if row.name.startswith(".fcad-") and time.time() - row.stat(follow_symlinks=False).st_mtime > LEFT_BEHIND:
                    if row.is_dir(follow_symlinks=False):
                        shutil.rmtree(row.path, ignore_errors=True)
                    elif row.name.endswith(".tmp") and row.is_file(follow_symlinks=False):
                        os.unlink(row.path)
    except OSError:
        pass


def _data_dir():
    from app.core import config

    return config.data_dir()


def _autosave_dir():
    raw = str(sv.session_value("SAVEFILEPATH") or "").strip()
    if raw:
        return os.path.expanduser(raw)
    from app.core import config

    return config.autosave_dir()


class Service:
    def __init__(self):
        self.docs: dict = {}
        self.lock = threading.RLock()
        self.active_id = ""
        self.counter = 0
        self.number = 0
        self.epoch = 0
        self.saver = AutoSaver(_autosave_dir, lambda: list(self.docs.values()), lambda: int(sv.session_value("SAVETIME")))
        self._started = False

    def start(self) -> None:
        with self.lock:
            if self._started:
                return
            self._started = True
        from app.core import config, private

        private.close(config.data_dir(), config.data_dir_source() == "default")
        self.saver.start()
        atexit.register(self.stop)
        from app.core import runtime

        runtime.before_leaving(self.stop)

    def stop(self) -> None:
        if not self._started:
            return
        self._started = False
        self.saver.stop(True)

    def get(self, doc_id: str) -> Document:
        doc = self.docs.get(doc_id)
        if doc is None:
            raise DocumentFault("No such document.", 404)
        self.active_id = doc_id
        return doc

    def active(self):
        return self.docs.get(self.active_id)

    def summaries(self) -> list:
        return [d.summary() for d in self.docs.values()]

    def _register(self, doc: Document) -> Document:
        self.start()
        self.number += 1
        doc.number = self.number
        self.docs[doc.id] = doc
        self.active_id = doc.id
        self.epoch += 1
        events.publish({"type": "docs", "reason": "open", "id": doc.id, "epoch": self.epoch})
        return doc

    def new(self, name: str = "", template: str = "") -> Document:
        spec = templates.lookup(template)
        if template and spec is None:
            try:
                loaded = templates.load_file(template)
            except ValueError as err:
                raise DocumentFault(str(err))
            if loaded is None:
                raise DocumentFault("Unknown template " + template + ".")
            with self.lock:
                self.counter += 1
                tdrawing, tkind, _path = loaded
                identity.renew(tdrawing)
                doc = Document(tdrawing, name.strip() or "Drawing%d" % self.counter, "", tkind, tdrawing.metric)
                return self._register(doc)
        if spec is None:
            spec = {"kind": "drawing", "metric": bool(sv.session_value("MEASUREINIT")), "prefix": "Drawing"}
        metric = bool(spec["metric"])
        with self.lock:
            self.counter += 1
            title = name.strip() or "%s%d" % (spec["prefix"], self.counter)
            drawing = Drawing(metric)
            if "limits" in spec:
                templates.apply(drawing, spec)
            doc = Document(drawing, title, "", spec["kind"], metric)
            return self._register(doc)

    def _already_open(self, full: str) -> Document | None:
        with self.lock:
            for d in self.docs.values():
                if d.path and os.path.realpath(d.path) == full:
                    self.active_id = d.id
                    return d
        return None

    @_opens
    def open(self, path: str) -> Document:
        if not path:
            raise DocumentFault("A path is required.")
        full = os.path.realpath(os.path.expanduser(path))
        if os.path.splitext(full)[1].lower() in FOREIGN_EXT:
            return self.open_foreign(full)
        already = self._already_open(full)
        if already is not None:
            return already
        before = ondisk.stamp(full)
        try:
            drawing, manifest = container.load(full)
        except container.ContainerError as err:
            from app.interchange import whatis

            raise DocumentFault(whatis.refusal(full) or err.message)
        name = os.path.splitext(os.path.basename(full))[0]
        keep = "" if dropped.inside(full) else full
        doc = Document(drawing, name, keep, _kind(manifest), drawing.metric)
        doc.created = str(manifest.get("created") or doc.created)
        ondisk.note(doc, before)
        doc.notice = getattr(drawing, "mended", "") or getattr(drawing, "unmeasured", "") or container.from_later(manifest)
        if getattr(drawing, "mended", ""):
            doc.saved_state = doc.autosaved_state = -1
            doc.dirty_since = time.time()
        from app.doc import xref

        doc.xref_notes = xref.resolve_all(drawing, full)
        with self.lock:
            already = self._already_open(full)
            if already is not None:
                return already
            self._register(doc)
        if keep:
            self.add_recent(full)
        return doc

    @_opens
    def open_foreign(self, full: str, recover: bool = False, unit: str = "", options=None) -> Document:
        from app.interchange import files
        from app.interchange.errors import InterchangeError

        already = self._already_open(full)
        if already is not None:
            return already
        before = ondisk.stamp(full)
        try:
            drawing, report, kind = files.read_any(full, recover, None, unit, None, options)
        except InterchangeError as err:
            raise DocumentFault(str(err))
        name = os.path.splitext(os.path.basename(full))[0]
        keep = full if kind in (".dxf", ".dwg") and not dropped.inside(full) else ""
        doc = Document(drawing, name, keep, _kind({"kind": report.extra.pop("document", "drawing")}), drawing.metric)
        doc.import_notes = report.to_dict()
        ondisk.note(doc, before)
        from app.doc import xref

        doc.xref_notes = xref.resolve_all(drawing, full)
        with self.lock:
            already = self._already_open(full)
            if already is not None:
                return already
            self._register(doc)
        if keep:
            self.add_recent(full)
        return doc

    def save_foreign(self, doc: Document, target: str, version: str = "", binary: bool = False) -> Document:
        from app.core import busy

        try:
            with doc.lock.soon():
                return self._save_foreign(doc, target, version, binary)
        except busy.Busy:
            self.saver.write(doc, 0.0)
            raise

    def _save_foreign(self, doc: Document, target: str, version: str, binary: bool) -> Document:
        from app.interchange import files
        from app.interchange.errors import InterchangeError

        from app.doc import savecheck

        with doc.lock:
            if doc.in_tx():
                raise DocumentFault("A command is still recording; finish it before saving.", 409)
            if savecheck.guard(doc):
                raise DocumentFault(savecheck.guard(doc), 409)
            if why := ondisk.refusal(doc, target):
                raise DocumentFault(why, 409)
            doc.undo.end_group()

            def backup(old: str) -> None:
                if int(sv.session_value("ISAVEBAK")):
                    try:
                        container.keep_backup(old)
                    except OSError as err:
                        raise DocumentFault("Could not keep a backup of the file: " + str(err))

            try:
                report = files.save_document(doc, target, version, binary, backup)
            except InterchangeError as err:
                raise DocumentFault(str(err), 500 if err.code == "fault" else 400)
            dest = os.path.realpath(os.path.expanduser(target))
            doc.save_lost = (savecheck.write_key(doc, dest, version), dict(report.dropped))
            if os.path.splitext(dest)[1].lower() != ".dwt":
                doc.mark_saved(dest)
                ondisk.note(doc)
                doc.name = os.path.splitext(os.path.basename(dest))[0]
                if report.dropped and not savecheck.agreed(doc, dest, {"dropped": report.dropped}):
                    doc.saved_state = doc.autosaved_state = -1
                    doc.dirty_since = time.time()
                else:
                    self.saver.discard(doc)
            doc.import_notes = report.to_dict()
        self.add_recent(dest)
        events.publish({"type": "docs", "reason": "save", "id": doc.id})
        doc.announce("save")
        return doc

    def save(self, doc: Document, path: str = "") -> Document:
        target = (path or doc.path or "").strip()
        if not target:
            raise DocumentFault("The drawing has no file name yet; give a path.")
        from app.core import outputs

        try:
            if path:
                target = outputs.checked(target, (".fcad", ".dxf", ".dwg", ".dwt"), EXT)
            else:
                outputs.allow(target)
        except outputs.OutputRefused as err:
            raise DocumentFault(str(err))
        if os.path.splitext(target)[1].lower() in (".dxf", ".dwg", ".dwt"):
            return self.save_foreign(doc, target)
        if os.path.splitext(target)[1] == "":
            target += EXT
        from app.doc import savecheck

        with doc.settled() as drawing:
            if doc.lock.mine() and doc.in_tx():
                raise DocumentFault("A command is still recording; finish it before saving.", 409)
            if savecheck.guard(doc):
                raise DocumentFault(savecheck.guard(doc), 409)
            if why := ondisk.refusal(doc, target):
                raise DocumentFault(why, 409)
            if doc.lock.mine():
                doc.undo.end_group()
            from app.doc import recover

            recover.keep_damaged(os.path.realpath(os.path.expanduser(target)))
            try:
                dest = container.save(target, drawing, doc.name, doc.created, bool(sv.session_value("ISAVEBAK")), doc.kind)
            except container.ContainerError as err:
                raise DocumentFault(_endless(drawing) if err.code == "nonfinite" else err.message)
            except Exception as err:
                from app.interchange import faults

                faults.log("%s could not be saved" % target, err)
                raise DocumentFault(faults.not_written(target, err), 500) from err
            doc.mark_saved(dest)
            ondisk.note(doc)
            doc.name = os.path.splitext(os.path.basename(dest))[0]
            self.saver.discard(doc)
        self.add_recent(dest)
        events.publish({"type": "docs", "reason": "save", "id": doc.id})
        doc.announce("save")
        return doc

    def close(self, doc: Document, force: bool = False) -> bool:
        with self.lock:
            if doc.dirty and not force:
                return False
            runner = doc.runner
            if runner is not None and runner.run is not None:
                if doc.lock.acquire(timeout=0.5):
                    try:
                        runner.cancel_run(quiet=True)
                    finally:
                        doc.lock.release()
            doc.lock.stop()
            self.docs.pop(doc.id, None)
            self.saver.discard(doc)
            if self.active_id == doc.id:
                self.active_id = next(reversed(self.docs), "") if self.docs else ""
            self.epoch += 1
        release_heap()
        events.publish({"type": "docs", "reason": "close", "id": doc.id, "epoch": self.epoch})
        return True

    def recent_path(self):
        return _data_dir() / "recent.json"

    def recent(self) -> list:
        try:
            items = json.loads(self.recent_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [i for i in items if isinstance(i, str)]

    def add_recent(self, path: str) -> None:
        _sweep_beside(path)
        items = [p for p in self.recent() if p != path]
        items.insert(0, path)
        try:
            container.atomic_write(str(self.recent_path()), json.dumps(items[:MAX_RECENT]).encode("utf-8"), 0o600)
        except (OSError, ValueError):
            pass

    def recovery_list(self) -> list:
        self.start()
        return self.saver.listing()

    @_opens
    def recovery_open(self, name: str) -> Document:
        """The copy as an unsaved drawing at its old place. It gets no place where a save would replace something newer: the file changed since, or is open already."""
        path = self.saver.resolve(name)
        if path is None:
            raise DocumentFault("That recovery file is not available.", 404)
        from app.doc import autosave, recover, xref

        notes: list = []
        mended = False
        try:
            drawing, manifest = container.load(path)
        except container.ContainerError:
            mended = True
            try:
                drawing, manifest, notes = recover.tolerant(path)
            except recover.RecoverError as err:
                raise DocumentFault("This recovery copy is damaged and cannot be read. It stays where it is: %s" % path) from err
        try:
            told = autosave.read_about(path)
        except Exception:
            told = {}
        home = str(told.get("path") or "")
        with self.lock:
            title = str(told.get("title") or manifest.get("title") or "Recovered")
            place = home
            if home and autosave.moved_on(told):
                place = ""
                notes.append("%s was changed after this copy was made. The copy has no file of its own yet, so saving it asks for a name." % os.path.basename(home))
            elif home and any(d.path and os.path.realpath(d.path) == os.path.realpath(home) for d in self.docs.values()):
                place = ""
                notes.append("%s is open already. The copy has no file of its own yet, so saving it asks for a name." % os.path.basename(home))
            if getattr(drawing, "mended", ""):
                notes.append(drawing.mended)
            if home and not place:
                title += " (recovered)"
            doc = Document(drawing, title, place, _kind(manifest), drawing.metric)
            doc.created = str(manifest.get("created") or doc.created)
            doc.xref_notes = xref.resolve_all(drawing, home)
            doc.saved_state = -1
            doc.recovery_notes = notes
            if place:
                doc.disk = {**(told.get("file") or {}), "path": os.path.realpath(place)}
            self.counter = max(self.counter, *[int(n) for n in re.findall(r"^\D+(\d{1,6})$", title)], 0)
            self._register(doc)
            if mended or not self.saver.adopt(doc, path):
                doc.autosaved_state = -1
                doc.dirty_since = time.time()
        return doc

    def recovery_discard(self, name: str) -> bool:
        return self.saver.remove_listed(name)


service = Service()
