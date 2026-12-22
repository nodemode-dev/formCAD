import json
from pathlib import Path

FILE = Path(__file__).resolve().parents[1] / "data" / "standard-sizes.json"
_held: dict = {}


def doc() -> dict:
    if "doc" not in _held:
        try:
            _held["doc"] = json.loads(FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _held["doc"] = {}
    return _held["doc"]


def sources() -> dict:
    return dict(doc().get("sources") or {})


def notice() -> str:
    return str(doc().get("notice") or "")


def rows(section: str) -> list:
    table = (doc().get("tables") or {}).get(section)
    if not table:
        return []
    fixed = {"standard": doc().get("standard", ""), "source": table["source"], "status": table["status"]}
    if table.get("note"):
        fixed["note"] = table["note"]
    return [{**dict(zip(table["columns"], row)), **fixed} for row in table["rows"]]
