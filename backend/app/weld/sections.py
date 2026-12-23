import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data" / "section-sizes.json"
_held: dict = {}


def doc() -> dict:
    if "doc" not in _held:
        try:
            _held["doc"] = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _held["doc"] = {}
    return _held["doc"]


def rows(shape: str) -> list:
    """Standard sizes of a profile shape with the values a member takes and where they were read."""
    from app.sizes import store

    table = (doc().get("tables") or {}).get(shape)
    own = store.weld_rows(shape)
    if not table:
        return own
    source = (doc().get("sources") or {}).get(table["source"]) or {}
    out = []
    for raw in table["rows"]:
        values = dict(zip(table["columns"], (float(v) for v in raw)))
        area = values.pop("area") * 100.0
        if shape == "rect_tube":
            name = "%g x %g x %g" % (values["h"], values["w"], values["t"])
            values["r"] = 2.0 * values["t"]
        else:
            name = "%g x %g x %g" % (values["a"], values["b"], values["t"])
        out.append({"id": name, "values": values, "area": area, "source": table["source"], "title": source.get("title", ""), "status": "read_once"})
    return own + sorted(out, key=lambda r: tuple(r["values"].values()))
