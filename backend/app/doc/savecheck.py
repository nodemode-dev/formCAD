import copy
import os
import tempfile

from app.doc import refedit

LOSSY = (".dxf", ".dwg", ".dwt")
HELD = {"line", "point", "circle", "arc", "text", "solid", "lwpolyline", "polyline2d", "polyline3d", "insert", "attdef", "dimension"}
HELD_SINCE_2000 = {"ellipse", "ray", "xline", "spline", "helix", "mtext", "hatch", "leader", "mleader", "mline", "wipeout", "table"}
MAX_TYPES = 8
MAX_NAME = 40


def guard(doc) -> str:
    if refedit.current(doc.drawing) is not None:
        return "A block reference is being edited in place: finish with REFCLOSE (Save or Discard) before saving."
    return ""


def write_key(doc, path: str, version: str = "") -> tuple:
    """What decides which objects a save to `path` leaves out."""
    from app.interchange import files

    full = os.path.realpath(os.path.expanduser(path))
    ext = os.path.splitext(full)[1].lower()
    return full, files.save_version(doc, ext, version) or "R2018", doc.state_id


def _uncertain(drawing, old: bool):
    """The drawing without the objects that every file of that version holds, so that a trial of a large drawing takes no time."""
    kept = HELD if old else HELD | HELD_SINCE_2000
    x = copy.copy(drawing)
    x.recorder = None
    x.spaces = {s: handles if s.startswith("sketch:") else [h for h in handles if (e := drawing.ents.get(h)) is None or e.kind not in kept] for s, handles in drawing.spaces.items()}
    return x


def loss(doc, path: str = "", version: str = "") -> dict:
    target = (path or doc.path or "").strip()
    ext = os.path.splitext(target)[1].lower()
    if ext not in LOSSY:
        return {"dropped": {}, "types": [], "more": 0, "backup": backup_note(doc, target)}
    from app.assembly import store
    from app.interchange import dwg, dxf_write, dxfcommon, faults, files
    from app.interchange.errors import InterchangeError, Report

    key = write_key(doc, target, version)
    known = getattr(doc, "save_lost", None)
    if known and known[0] == key and not store.is_assembly(doc.drawing):
        dropped = dict(known[1])
    else:
        report = Report()
        try:
            ver = dxfcommon.parse_version(key[1]) or "R2018"
            year = files.foretell(doc.drawing, ext, ver, report)
            if ext == ".dwg":
                ver = dwg.mid_version(ver)
            files.drop_unwritten(doc.drawing, report, doc)
            trial = _uncertain(doc.drawing, dxfcommon.version_rank(ver) < dxfcommon.version_rank("R2000"))
            with tempfile.TemporaryDirectory(prefix="fcsv_") as tmp:
                dxf_write.write_file(trial, os.path.join(tmp, "check.dxf"), ver, report, 6, dwg_year=year)
        except Exception as err:
            if not isinstance(err, InterchangeError):
                faults.log("the check before a save stopped", err)
            return {"dropped": {}, "types": [], "more": 0, "backup": backup_note(doc, target)}
        dropped = dict(report.dropped)
    names = [(k[:MAX_NAME], n) for k, n in sorted(dropped.items(), key=lambda kv: (-kv[1], kv[0]))]
    return {"dropped": dropped, "types": [{"name": k, "count": n} for k, n in names[:MAX_TYPES]], "more": max(0, len(names) - MAX_TYPES), "backup": backup_note(doc, target)}


def backup_note(doc, target: str) -> str:
    from app.sysvars import registry as sv

    if not target or not os.path.exists(target):
        return "new"
    return "kept" if int(sv.session_value("ISAVEBAK")) else "replaced"


def agreed(doc, path: str, res: dict) -> bool:
    key = (os.path.realpath(path or doc.path or ""), tuple(sorted(res["dropped"].items())))
    return key in getattr(doc, "save_agreed", set())


def agree(doc, path: str, res: dict) -> None:
    key = (os.path.realpath(path or doc.path or ""), tuple(sorted(res["dropped"].items())))
    if not hasattr(doc, "save_agreed"):
        doc.save_agreed = set()
    doc.save_agreed.add(key)
