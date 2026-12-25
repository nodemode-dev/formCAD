import hashlib
import logging
import os
import struct
import threading
import zipfile

import numpy as np

from app.bim import store
from app.core import reach
from app.doc.service import service
from app.services import bim, kernel

MAGIC = 0x4D494246
MESH_VERSION = 1
GEOMETRY_OPS = ("delete", "georef", "place")
IFC_EXT = (".ifc", ".ifczip", ".ifcxml")
MAX_TEXT = 2 * 1024 * 1024 * 1024

_lock = threading.RLock()
_live: dict = {}


class FederationError(ValueError):
    pass


def readable(path: str) -> str:
    raw = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    if not raw or "\x00" in raw or not os.path.isfile(raw):
        raise FederationError("The file was not found.")
    if not raw.lower().endswith(IFC_EXT):
        raise FederationError("FormCAD federates .ifc, .ifczip and .ifcxml files.")
    return raw


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return -1.0


def _apply(handle: str, entry: dict, inverse: bool = False) -> None:
    op = entry["op"]
    if op == "pset":
        values = entry["before"] if inverse else entry["values"]
        bim.call("set_props", {"model": handle, "id": entry["guid"] or entry["id"], "pset": entry["pset"], "values": values})
    elif op == "attr":
        bim.call("set_attr", {"model": handle, "id": entry["guid"] or entry["id"], "name": entry["name"], "value": entry["before"] if inverse else entry["value"]})
    elif op == "place":
        if inverse:
            raise FederationError("reopen")
        ask = {"model": handle, "ifc_class": entry["ifc_class"], "name": entry["name"], "mesh": entry["mesh"], "psets": entry.get("psets") or {}, "storey": entry.get("storey") or None}
        try:
            got = bim.call("add_proxy", ask)
        except bim.BimError as err:
            if "not found in schema" not in str(err):
                raise
            got = bim.call("add_proxy", {**ask, "ifc_class": "IfcFurnishingElement" if entry["ifc_class"] in ("IfcFurniture", "IfcSanitaryTerminal") else "IfcBuildingElementProxy"})
        entry.setdefault("made", got.get("guid"))
    elif op == "georef":
        if inverse:
            raise FederationError("reopen")
        bim.call("georef_write", {"model": handle, "crs": entry["crs"], "map_conversion": entry["map_conversion"]})
    elif op == "delete":
        if inverse:
            raise FederationError("reopen")
        present = []
        for g in entry["guids"]:
            try:
                bim.call("props", {"model": handle, "ids": [g]})
                present.append(g)
            except bim.BimError:
                pass
        if present:
            bim.call("delete", {"model": handle, "ids": present})


def _unfit(path: str) -> str:
    try:
        if not os.path.getsize(path):
            return "The IFC file is empty."
        if path.lower().endswith(".ifczip"):
            with zipfile.ZipFile(path) as z:
                if sum(i.file_size for i in z.infolist()) > MAX_TEXT:
                    return "The IFC archive unpacks to more than FormCAD accepts."
    except (OSError, ValueError, zipfile.BadZipFile):
        return "The IFC archive is damaged."
    return ""


def _open(rec: dict) -> dict:
    why = _unfit(rec["path"])
    if why:
        raise FederationError(why)
    try:
        s = bim.call("open", {"path": rec["path"]})
    except bim.BimError as err:
        if kernel.TOO_BIG in str(err):
            raise FederationError(kernel.TOO_BIG)
        if not bim.status()["available"]:
            raise
        logging.getLogger("formcad.bim").info("the worker did not open a file: %s", err)
        raise FederationError("The worker does not read .ifcxml files; save the model as .ifc in the program that made it." if rec["path"].lower().endswith(".ifcxml") else "The IFC file could not be read. It is damaged, or it is not an IFC file.")
    return {"handle": s["model"], "path": rec["path"], "mtime": _mtime(rec["path"]), "gen": bim.generation(), "applied": [], "undo": [], "summary": s, "mesh": None}


def live(doc_id: str, rec: dict) -> dict:
    key = (doc_id, rec["id"])
    with _lock:
        cur = _live.get(key)
        stale = cur is None or cur["gen"] != bim.generation() or cur["path"] != rec["path"] or (cur["mtime"] != _mtime(rec["path"]) and not cur.get("saved"))
        if stale:
            if cur is not None and cur["gen"] == bim.generation():
                try:
                    bim.call("close", {"model": cur["handle"]})
                except bim.BimError:
                    pass
            held = service.docs.get(doc_id)
            why = reach.linked(rec["path"], held.path if held is not None else "")
            if why:
                raise FederationError(why)
            cur = _open(rec)
            _live[key] = cur
        cur.pop("saved", None)
        target = rec["journal"]
        uids = [e["uid"] for e in target]
        common = 0
        while common < min(len(uids), len(cur["applied"])) and uids[common] == cur["applied"][common]:
            common += 1
        if common < len(cur["applied"]):
            try:
                for entry in reversed(cur["undo"][common:]):
                    _apply(cur["handle"], entry, inverse=True)
                cur["applied"] = cur["applied"][:common]
                cur["undo"] = cur["undo"][:common]
            except FederationError:
                bim.call("close", {"model": cur["handle"]})
                cur = _open(rec)
                _live[key] = cur
                common = 0
        for entry in target[common:]:
            _apply(cur["handle"], entry)
            cur["applied"].append(entry["uid"])
            cur["undo"].append(entry)
        return cur


def forget(doc_id: str, mid: str | None = None) -> None:
    with _lock:
        for key in [k for k in _live if k[0] == doc_id and (mid is None or k[1] == mid)]:
            cur = _live.pop(key)
            if cur["gen"] == bim.generation():
                try:
                    bim.call("close", {"model": cur["handle"]})
                except bim.BimError:
                    pass
            if cur.get("mesh") and os.path.isfile(cur["mesh"]):
                os.remove(cur["mesh"])


def changed_on_disk(doc_id: str, rec: dict) -> bool:
    with _lock:
        cur = _live.get((doc_id, rec["id"]))
        return cur is not None and cur["path"] == rec["path"] and cur["mtime"] != _mtime(rec["path"])


def mark_saved(doc_id: str, mid: str, path: str) -> None:
    with _lock:
        cur = _live.get((doc_id, mid))
        if cur is not None:
            cur.update(path=path, mtime=_mtime(path), applied=[], undo=[], saved=True)


def geometry_key(cur: dict, rec: dict) -> str:
    sig = [cur["path"], str(cur["mtime"])] + [e["uid"] for e in rec["journal"] if e["op"] in GEOMETRY_OPS]
    return hashlib.sha1("|".join(sig).encode()).hexdigest()[:16]


def geometry(doc_id: str, rec: dict) -> dict:
    cur = live(doc_id, rec)
    key = geometry_key(cur, rec)
    if cur.get("mesh_key") == key and cur.get("mesh") and os.path.isfile(cur["mesh"]):
        return cur
    out = str(bim.scratch() / ("%s-%s-%s.npz" % (doc_id[:12], rec["id"], key)))
    res = bim.call("geometry", {"model": cur["handle"], "out": out}, timeout=900.0)
    old = cur.get("mesh")
    cur.update(mesh=out, mesh_key=key, mesh_info=res, mesh_edits=bim.edits(cur["handle"]))
    if old and old != out and os.path.isfile(old):
        os.remove(old)
    return cur


def opened(doc_id: str, mid: str) -> dict | None:
    with _lock:
        cur = _live.get((doc_id, mid))
        return cur if cur is not None and cur["gen"] == bim.generation() else None


def mesh_of(handle: str) -> dict | None:
    """The bodies already read for the view of an open model, when no edit has changed them since."""
    with _lock:
        for cur in _live.values():
            if cur["handle"] == handle and cur["gen"] == bim.generation() and cur.get("mesh") and cur["mesh_edits"] == bim.edits(handle) and os.path.isfile(cur["mesh"]):
                return load_npz(cur["mesh"])
    return None


def load_npz(path: str) -> dict:
    with np.load(path, allow_pickle=False) as z:
        return {k: z[k] for k in z.files}


def meshes(arrays: dict, want: dict) -> list:
    out = []
    t0 = [*arrays["tstart"].tolist(), len(arrays["tris"])]
    for i, g in enumerate(arrays["guids"].tolist()):
        rec = want.get(str(g))
        sub = arrays["tris"][t0[i]:t0[i + 1]]
        if rec is None or not len(sub):
            continue
        used, inv = np.unique(sub, return_inverse=True)
        out.append({**rec, "mesh": {"verts": np.asarray(arrays["verts"])[used].round(3).tolist(), "tris": inv.reshape(-1, 3).tolist()}})
    return out


def ensure_origin(h: dict, arrays: dict) -> list:
    if h.get("origin") is None:
        v = arrays["verts"]
        h["origin"] = [float(x) for x in (v.min(axis=0) if len(v) else np.zeros(3))]
    return h["origin"]


def encode(arrays: dict, origin: list) -> bytes:
    v = (arrays["verts"].astype(np.float64) - np.asarray(origin, np.float64)).astype(np.float32)
    t = arrays["tris"].astype(np.uint32)
    t0 = arrays["tstart"].astype(np.uint32)
    ne = len(t0)
    tn = np.diff(np.append(arrays["tstart"], len(t))).astype(np.uint32) if ne else np.zeros(0, np.uint32)
    col = arrays["colours"].astype(np.float32).reshape(-1, 4)
    head = 16 * 4
    parts = [v.tobytes(), t.tobytes(), t0.tobytes(), tn.tobytes(), col.tobytes()]
    offs, at = [], head
    for p in parts:
        offs.append(at)
        at += len(p)
    header = struct.pack("<10I", MAGIC, MESH_VERSION, len(v), len(t), ne, *offs) + b"\0" * (head - 40)
    return header + b"".join(parts)


def elements(arrays: dict) -> list:
    return [{"id": int(i), "guid": str(g), "class": str(c)} for i, g, c in zip(arrays["ids"], arrays["guids"], arrays["classes"])]


def bbox(arrays: dict, origin: list) -> list | None:
    v = arrays["verts"]
    if not len(v):
        return None
    o = np.asarray(origin, np.float64)
    return [(v.min(axis=0) - o).tolist(), (v.max(axis=0) - o).tolist()]
