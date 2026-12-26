import difflib
import re
import sys

UNIT_CODES = {"in": 1, "ft": 2, "mm": 4, "cm": 5, "m": 6}
UNIT_NAMES = {1: "inches", 2: "feet", 3: "miles", 4: "millimetres", 5: "centimetres", 6: "metres", 7: "kilometres", 9: "mils", 10: "yards", 14: "decimetres"}
METRIC = ("mm", "cm", "m")
FAILED = ("error", "failed")
READS_ALL = ("app.cmd.barred", "app.cmd.runner", "app.cmd.macro")
MISSING_KEY = re.compile(r"^Internal error in ([^:]+): '([A-Za-z_]\w*)'$")
NO_SUCH_SHAPE = re.compile(r"persistent id .* is not known|^There is no (face|edge) \d|(face|edge) by its persistent id|reference needs pid|^That (face|edge) does not exist")


def units(doc) -> dict:
    from app.param.units import mm_per_unit

    d = doc.drawing
    code = int(d.header.get("INSUNITS", 0) or 0)
    return {"units": UNIT_NAMES.get(code) or ("millimetres" if d.metric else "inches"), "mm_per_unit": mm_per_unit(d)}


class Given(dict):
    """Command parameters that remember which of them the command looked at."""

    def __init__(self, *a):
        super().__init__(*a)
        self.read = set()

    def note(self, key=None):
        if sys._getframe(2).f_globals.get("__name__") in READS_ALL:
            return
        self.read.update(super().keys() if key is None else (key,))

    def __getitem__(self, key):
        self.note(key)
        return super().__getitem__(key)

    def __contains__(self, key):
        self.note(key)
        return super().__contains__(key)

    def get(self, key, default=None):
        self.note(key)
        return super().get(key, default)

    def pop(self, key, *default):
        self.note(key)
        return super().pop(key, *default)

    def setdefault(self, key, default=None):
        self.note(key)
        return super().setdefault(key, default)

    def __iter__(self):
        self.note()
        return super().__iter__()

    def keys(self):
        self.note()
        return super().keys()

    def items(self):
        self.note()
        return super().items()

    def values(self):
        self.note()
        return super().values()

    def copy(self):
        self.note()
        return dict(super().items())


def takes(spec) -> list:
    from app.automation import params

    return params.names_of(spec)


def broken(doc) -> dict:
    """The features of the part that failed: id -> (name, reason)."""
    from app.part import store

    d = doc.drawing
    if not store.has_part(d):
        return {}
    out = {}
    for rec in store.ordered(d):
        st = rec.get("state") or {}
        if st.get("status") in FAILED and not rec.get("suppressed"):
            out[rec["id"]] = (rec["label"], st.get("message") or "it could not be built")
    return out


def touched(result) -> set:
    """The features an answer speaks of: the one it made or changed, and those a rebuild reports."""
    if not isinstance(result, dict):
        return set()
    out = {str(result["id"])} if result.get("id") and isinstance(result.get("state"), dict) else set()
    report = result.get("report") if isinstance(result.get("report"), dict) else result
    errors = report.get("errors")
    if isinstance(errors, list) and "rebuilt" in report:
        out |= {str(e) for e in errors if isinstance(e, str)}
    return out


def failures(before: dict, after: dict, result) -> list:
    named = touched(result)
    return [{"id": f, "label": label, "message": why} for f, (label, why) in after.items() if f in named or f not in before]


def failure_text(rows: list, made: str = "") -> str:
    first = rows[0]
    text = "%s could not be built: %s" % (first["label"], first["message"])
    if len(rows) > 1:
        text += " Also failed: %s." % ", ".join(r["label"] for r in rows[1:])
    if made == first["id"]:
        return text + " It stays in the tree as failed: mend it with FEATEDIT, remove it with FEATDELETE, or undo this step."
    return text + " Mend the feature or undo this step."


def body_of(doc, result) -> dict | None:
    """The body a feature answer is about, with its size, so that a wrong unit or depth shows at once."""
    if not isinstance(result, dict) or not isinstance(result.get("state"), dict):
        return None
    from app.param.units import mm_per_unit
    from app.part import store

    d = doc.drawing
    rec = store.get(d, str(result.get("id") or ""))
    if rec is None or rec["type"] == "sketch":
        return None
    t = store.tree(d)
    lane = store.lane_of(rec)
    body = d.get(int((t.get("lanes") or {}).get(lane) or 0) if lane else int(t.get("body") or 0))
    if body is None or body.kind != "solidbody":
        return None
    out = {"handle": body.handle, "name": body.name}
    box = (body.summary or {}).get("bbox")
    if box:
        s = mm_per_unit(d)
        out["size"] = [round((box[i + 3] - box[i]) / s, 6) for i in range(3)]
    return dict(out, units=units(doc)["units"])


def _is(kind: str, value) -> bool:
    """Whether a value can be of a kind, as params names the kinds. In doubt it can."""
    from app.automation import params

    def number(v):
        try:
            return not isinstance(v, bool) and float(v) == float(v)
        except (TypeError, ValueError):
            return False

    sort = params.sort_of(kind)
    if params.fits(kind, ("none",)):
        return True
    if kind.endswith("points"):
        return isinstance(value, (list, tuple)) and all(_is("point", v) for v in value) and len(value) >= (3 if kind == "three points" else 2 if kind.startswith("two") else 1)
    if sort == "number":
        return number(value)
    if sort == "point":
        return isinstance(value, (list, tuple)) and len(value) in (2, 3) and all(number(v) for v in value)
    if sort in ("list", "handles"):
        return isinstance(value, (list, tuple)) and (sort == "list" or all(number(v) for v in value))
    if sort == "object":
        return isinstance(value, dict)
    return True


def wrong_kind(text: str, spec, args: dict) -> str:
    """A fault inside a command that comes from a value of the wrong kind, told as a person would: which one, and what belongs there."""
    if spec is None or not ((text or "").startswith("Internal error in ") or (text or "").endswith("is not a number. Nothing was changed.")):
        return ""
    from app.automation import params

    own = params._own(spec)
    rows = [(name, params.about(name, spec.name, own), value) for name, value in args.items()]
    bad = [(name, row, value) for name, row, value in rows if row[2] and not _is({"length": "number", "angle": "number", "int": "number", "bool": params.YES}.get(row[0], row[0]), value)]
    if bad:
        return "%s: %s Nothing was changed." % (spec.name.upper(), " ".join("%s does not fit %s. It is: %s" % (repr(value)[:60], name, params.told(*row)) for name, row, value in bad))
    return ""


def plain_error(text: str, spec) -> str:
    if NO_SUCH_SHAPE.search(text or ""):
        return text + " formcad_topology lists the faces and edges with their ids."
    if (text or "").startswith("Unknown command: "):
        from app.cmd import registry

        near = difflib.get_close_matches(text.split(": ", 1)[1].lower(), list(registry.COMMANDS), 5, 0.6)
        return "%s.%s formcad_search finds a command by plain words." % (text, " Close to it: %s." % ", ".join(near) if near else "")
    hit = MISSING_KEY.match(text or "")
    if not hit or spec is None:
        return text
    names = takes(spec)
    return "%s needs the parameter %s.%s" % (hit.group(1), hit.group(2), " It takes %s." % ", ".join(names) if names else "")
