"""The project's own building against an IDS file, before the IFC file is handed on."""
import os
import tempfile

from app.building import export
from app.building import model as M
from app.services import bim

FORMS = ("IFC2X3", "IFC4", "IFC4X3")


def check(h: dict, key: str, ids_path: str, schema: str = "IFC4", bcf_out: str = "", author: str = "FormCAD", mapping: str = "") -> dict:
    """The worker's report with the building's own element ids beside each fault."""
    from app.bim.store import lasting_guid

    if not h["elements"]:
        raise M.BuildingError("The building has no elements to check.")
    if schema not in FORMS:
        raise M.BuildingError("The IFC version is %s." % ", ".join(FORMS))
    with tempfile.TemporaryDirectory(prefix="fc-ids-", dir=bim.scratch()) as folder:
        path = os.path.join(folder, "building.ifc")
        sent = export.payload(h, path, schema, "reference", mapping, key=key)
        wrote = export.write(sent)
        handle = bim.call("open", {"path": path})["model"]
        try:
            out = bim.call("ids_check", {"model": handle, "ids_path": ids_path, "bcf_out": bcf_out, "author": author}, timeout=900.0)
        finally:
            bim.call("close", {"model": handle})
    mine = {e.get("guid") or lasting_guid(sent["project"]["key"], e["id"]): e["id"] for e in sent["elements"]}
    for s in out["specifications"]:
        for q in s["requirements"]:
            for row in q["failed"]:
                row["element"] = mine.get(row["guid"] or "", "").split(":")[0]
    return {**out, "model": "B", "name": (h.get("project") or {}).get("name") or "Building model", "schema": schema, "left_out": wrote["left_out"]}
