import json
import os
import shutil
import time

from app.doc import container, salvage
from app.doc.entities import entity_from_dict
from app.doc.model import Drawing


DAMAGED: set = set()


class RecoverError(Exception):
    pass


def keep_damaged(dest: str) -> None:
    """The first save of what was recovered puts the damaged file aside, for whoever can read more of it."""
    if dest not in DAMAGED:
        return
    DAMAGED.discard(dest)
    try:
        if os.path.isfile(dest) and not os.path.exists(dest + ".damaged"):
            shutil.copy2(dest, dest + ".damaged")
    except OSError:
        pass


def _lenient(name):
    return float("nan") if name == "NaN" else float(name.replace("Infinity", "inf"))


def tolerant(path: str):
    from app.cmd import barred

    why = barred.open_refusal(os.path.expanduser(path))
    if why:
        raise RecoverError(why)
    full = os.path.realpath(os.path.expanduser(path))
    notes = []
    try:
        d, man = container.load(full)
        return d, man, notes
    except container.ContainerError as err:
        notes.append("The file did not open cleanly (%s); recovering what can be read." % err.message)
        if err.code == "newer":
            raise RecoverError(err.message)
    try:
        d, man, more = _rebuild(full)
        if not d.ents and any("lost" in n for n in more):
            raise RecoverError("No object of the drawing can be read any more.")
        DAMAGED.add(full)
        notes += more
    except RecoverError as err:
        old = _older(full)
        if old is None:
            raise
        d, man, when = old
        DAMAGED.add(full)
        return d, man, [*notes, "%s This is the backup copy saved before it, from %s; what was changed after that is not in it." % (err, when)]
    if more and _older(full, False) is not None:
        notes.append("The backup copy %s.bak beside it is whole, but older (%s)." % (os.path.basename(full), _older(full, False)))
    return d, man, notes


def _older(full: str, read: bool = True):
    """The copy that the last save kept beside the file, where there is a whole one."""
    path = full + ".bak"
    if not os.path.isfile(path):
        return None
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(os.stat(path).st_mtime))
    if not read:
        return when if container._complete(path) else None
    try:
        return (*container.load(path, True), when)
    except container.ContainerError:
        return None


def _rebuild(full: str) -> tuple:
    from app.solid import blobs

    notes = []
    try:
        if os.path.getsize(full) > container.MAX_FILE:
            raise RecoverError("The file is larger than the 512 MB limit.")
        with open(full, "rb") as fh:
            raw = fh.read()
    except OSError as err:
        raise RecoverError("The file cannot be read: %s." % (err.strerror or err))
    parts = salvage.names_in(raw)
    man = {}
    try:
        man = json.loads(salvage.part(raw, parts[container.MANIFEST], container.MAX_MANIFEST)[0])
        if not isinstance(man, dict):
            raise ValueError
    except (KeyError, ValueError, UnicodeDecodeError):
        man = {}
        notes.append("The file's description is unreadable; the kind and title of the drawing were guessed.")
    text, whole = salvage.part(raw, parts[container.DOCUMENT], container.MAX_PART) if container.DOCUMENT in parts else (b"", False)
    reader = salvage.Text(text.decode("utf-8", "replace"), _lenient)
    data = reader.document()
    if not any(data.get(k) for k in ("entities", "tables", "header")):
        raise RecoverError("Nothing of the drawing can be read any more: its content is damaged from the start.")
    if reader.cut or not whole and not text.rstrip().endswith(b"}"):
        notes.append("The drawing breaks off part of the way; everything stored after that place is lost.")
    elif not whole:
        notes.append("Part of the drawing was changed by the damage. Check the values you need.")
    if reader.lost and not reader.cut:
        notes.append("%d damaged place%s in the drawing %s skipped." % (reader.lost, "" if reader.lost == 1 else "s", "was" if reader.lost == 1 else "were"))
    stored, bad = {}, 0
    for name, row in parts.items():
        if blobs.NAME.match(name) and len(stored) < blobs.MAX_BLOBS_TOTAL:
            body, good = salvage.part(raw, row, blobs.MAX_BLOB)
            if good:
                stored[name] = body
            else:
                bad += 1
    if bad:
        notes.append("%d stored shape%s or picture%s could not be read." % (bad, "" if bad == 1 else "s", "" if bad == 1 else "s"))
    clean = {"metric": bool(data.get("metric", True)), "header": data.get("header") if isinstance(data.get("header"), dict) else {}}
    tables = data.get("tables") if isinstance(data.get("tables"), dict) else {}
    clean["tables"] = {k: [r for r in v if isinstance(r, dict) and r.get("name")] for k, v in tables.items() if isinstance(v, list)}
    clean["spaces"] = [s for s in data.get("spaces", []) if isinstance(s, str)] if isinstance(data.get("spaces"), list) else []
    ents = []
    skipped = 0
    for item in data.get("entities", []) if isinstance(data.get("entities"), list) else []:
        try:
            if not isinstance(item, dict) or not isinstance(item.get("handle"), int):
                raise ValueError
            e = entity_from_dict(item)
            if not isinstance(e.owner, str) or not e.owner:
                raise ValueError
            e.bounds()
            e.valid()
            ents.append(e.to_dict())
        except Exception:
            skipped += 1
    if skipped:
        notes.append("%d object%s could not be read and %s left out." % (skipped, "" if skipped == 1 else "s", "was" if skipped == 1 else "were"))
    clean["entities"] = ents
    clean["spaces"] = list(dict.fromkeys([*clean["spaces"], *(e["owner"] for e in ents)]))
    nh = data.get("next_handle")
    clean["next_handle"] = nh if isinstance(nh, int) and nh > 0 else 0x100
    for k in ("relations", "foreign", "tolerances"):
        if isinstance(data.get(k), dict):
            clean[k] = data[k]
    for k in ("parts", "assemblies", "pmi", "graphs"):
        if isinstance(data.get(k), list):
            clean[k] = data[k]
    try:
        d = Drawing.from_dict(clean)
    except Exception as err:
        raise RecoverError("The drawing cannot be rebuilt: %s" % err)
    d.blobs.update(stored)
    container.repair(d)
    if ents:
        notes.append("%d object%s came back." % (len(ents), "" if len(ents) == 1 else "s"))
    return d, man, notes
