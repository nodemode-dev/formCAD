"""What a call would do, without doing it: it runs on a private copy of the document, and the differences are listed."""

import contextlib
import contextvars
import copy
import os

from app.automation import filewrites, forms, ops
from app.core import guard
from app.doc.document import Document

TWIN: contextvars.ContextVar = contextvars.ContextVar("formcad_twin", default=None)
MAX_ROWS = 200
TOOLS = frozenset({
    "formcad_command_line", "formcad_script", "formcad_execute", "formcad_steps", "formcad_set_variable", "formcad_select", "building_add", "building_edit", "building_data", "building_types",
    "sheets_edit", "site_edit", "steel_edit", "structure_edit", "systems_edit", "systems_network", "electrical_edit", "takeoff_edit", "concept_edit", "perform_edit", "perform_envelope",
})
WRITERS = frozenset({"formcad_export", "formcad_save_document", "building_export", "sheets_publish", "bim_save"})
OUTSIDE = frozenset({"vault", "macro", "script", "toolbox", "additive", "harness"})
NO_DRY = "%s has no dry run, because what it does is not kept in the document. Nothing was done."


class Shelf(dict):
    """The open documents. While a dry run is going its own thread of work finds the copy under the document's id; nobody else does."""

    def get(self, key, default=None):
        twin = TWIN.get()
        return twin if twin is not None and key == twin.id else super().get(key, default)

    def __getitem__(self, key):
        twin = TWIN.get()
        return twin if twin is not None and key == twin.id else super().__getitem__(key)


def refusal(tool: dict, args: dict) -> str:
    """Why this call cannot be tried on a copy, or nothing."""
    from app.cmd import registry

    name = tool["name"]
    if (tool.get("annotations") or {}).get("readOnlyHint") or name in WRITERS:
        return ""
    if name not in TOOLS and not name.startswith("cmd_"):
        return NO_DRY % name
    words = [filewrites._command(tool, args)] if name == "formcad_execute" or name.startswith("cmd_") else []
    if name in ("formcad_command_line", "formcad_script"):
        words = [str(line).split()[0].lstrip("'_.") for line in str(args.get("text") or "").splitlines() if str(line).split()]
    for word in words:
        spec = registry.resolve(word) if word else None
        if spec is not None and spec.name not in filewrites.FILE_COMMANDS and (spec.group in OUTSIDE or not spec.undoable and forms._kind_of(spec) != "read"):
            return NO_DRY % spec.name.upper()
    return ""


def twin_of(doc) -> Document:
    with doc.lock:
        if doc.in_tx():
            raise ops.OpError("A command is still running in this document; finish it first.")
        memo = {id(doc.drawing.recorder): None}
        twin = Document(copy.deepcopy(doc.drawing, memo), doc.name, doc.path, doc.kind, doc.drawing.metric)
        for key in ("id", "rev", "created", "number", "tab", "active_vp", "vp_max", "aspect"):
            setattr(twin, key, getattr(doc, key))
        for key in ("selection", "subselection", "lastpoint", "view", "space_views", "prev_selection"):
            setattr(twin, key, copy.deepcopy(getattr(doc, key)))
    twin.announce = lambda reason: None
    twin.request_view = lambda mode, **params: {}
    twin.live_touch = lambda: False
    return twin


@contextlib.contextmanager
def on_copy(doc):
    from app.doc.service import service

    with service.lock:
        if not isinstance(service.docs, Shelf):
            service.docs = Shelf(service.docs)
    from app.sysvars import registry as sv

    twin = twin_of(doc)
    session = dict(sv._session)
    mark, writes = TWIN.set(twin), guard.WRITES.set(filewrites.DRY)
    try:
        yield twin
    finally:
        guard.WRITES.reset(writes)
        TWIN.reset(mark)
        for key in [k for k, v in sv._session.items() if k not in session or session[k] != v]:
            if key in session:
                sv._session[key] = session[key]
            else:
                del sv._session[key]


def _elements(drawing) -> dict:
    from app.building import model as M

    try:
        h = M.header(drawing)
    except Exception:
        return {}
    return {"elements": dict(h.get("elements") or {}), "storeys": {s["id"]: s for s in h.get("storeys") or []}, "types": dict(h.get("types") or {}) if isinstance(h.get("types"), dict) else {}}


def _row(e) -> dict:
    out = {"handle": e.handle, "kind": e.kind, "layer": e.layer}
    if getattr(e, "name", ""):
        out["name"] = e.name
    box = ops._bounds(e)
    if box:
        out["bounds"] = [round(v, 6) for v in box]
    return out


def _fields(a, b) -> list:
    left, right = a.to_dict(), b.to_dict()
    return sorted(k for k in set(left) | set(right) if left.get(k) != right.get(k))


def differences(doc, twin) -> dict:
    """What the copy has that the document has not. Read under the document's lock."""
    with doc.lock:
        old, new = doc.drawing, twin.drawing
        since = min(doc.rev, twin.rev)
        touched = {h for h, r in twin.ent_rev.items() if r > since} & set(new.ents)
        gone = [h for h, r in twin.removed_rev.items() if r > since and h in old.ents and h not in new.ents]
        made = [_row(new.ents[h]) for h in sorted(touched) if h not in old.ents]
        changed = []
        for h in sorted(touched):
            if h in old.ents:
                what = _fields(old.ents[h], new.ents[h])
                if what:
                    changed.append(dict(_row(new.ents[h]), fields=what, was=ops._bounds(old.ents[h])))
        out = {"creates": made, "changes": changed, "removes": [_row(old.ents[h]) for h in sorted(gone)]}
        before, after = _elements(old), _elements(new)
        for table in before:
            a, b = before[table], after.get(table, {})
            rows = [{"id": k, "change": "new", "kind": v.get("kind", ""), "name": v.get("name", "")} for k, v in b.items() if k not in a]
            rows += [{"id": k, "change": "removed", "kind": v.get("kind", ""), "name": v.get("name", "")} for k, v in a.items() if k not in b]
            rows += [{"id": k, "change": "changed", "kind": v.get("kind", ""), "name": v.get("name", ""), "fields": sorted(f for f in set(v) | set(a[k]) if v.get(f) != a[k].get(f))} for k, v in b.items() if k in a and a[k] != v]
            if rows:
                out["building_" + table] = rows
        out["tables"] = sorted(k for k, r in twin.table_rev.items() if r > since)
        heads = sorted(k for k in set(old.header) | set(new.header) if old.header.get(k) != new.header.get(k))
        out["settings"] = [k for k in heads if k != "HANDSEED" and isinstance(new.header.get(k, old.header.get(k)), (int, float, str, list)) and len(str(new.header.get(k))) < 200]
    counts = {k: len(v) for k, v in out.items() if v}
    cut = {k: v[:MAX_ROWS] for k, v in out.items() if v}
    if any(len(v) > MAX_ROWS for v in out.values()):
        cut["note"] = "Only the first %d rows of each list are shown; counts holds the full numbers." % MAX_ROWS
    return dict(cut, counts=counts)


def files_view(files: list) -> list:
    rows = []
    for path in files:
        there = os.path.isfile(path)
        rows.append({"path": path, "replaces_a_file": there, **({"bytes_now": os.path.getsize(path)} if there else {}), "folder_granted": filewrites.granted(os.path.dirname(path)) if guard.CALLER.get() else True})
    return rows


def answer(would: dict, out: dict | None) -> dict:
    said = dict((out or {}).get("structuredContent") or {})
    ok = out is None or not out.get("isError")
    data = {"ok": ok, "dry_run": True, "note": "Nothing was changed. This is what the call would do.", "would": would}
    if not ok:
        data["error"] = said.get("error", "The call would fail.")
    for key in ("result", "output", "warnings", "steps"):
        if said.get(key):
            data[key] = said[key]
    return data
