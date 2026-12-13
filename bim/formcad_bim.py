import json
import os
import sys
from importlib import metadata

OUT = sys.stdout
PROTOCOL = 1
PACKAGES = ("ifcopenshell", "ifctester", "bcf-client", "ifcdiff", "ifcclash", "ifccsv", "numpy", "shapely")


def versions() -> dict:
    out = {"python": sys.version.split()[0]}
    for name in PACKAGES:
        try:
            out[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            out[name] = "unknown"
    return out


def isolate_stdout() -> None:
    global OUT
    try:
        saved = os.dup(1)
        OUT = os.fdopen(saved, "w", encoding="utf-8", buffering=1)
        os.dup2(2, 1)
    except OSError:
        OUT = sys.stdout


def hello(_params: dict) -> dict:
    from bim_methods import METHODS

    out = versions()
    out["methods"] = sorted([*METHODS, "hello", "shutdown"])
    out["units"] = "mm"
    out["protocol"] = PROTOCOL
    out["schemas"] = ["IFC2X3", "IFC4", "IFC4X3_ADD2"]
    return out


def reply(obj: dict) -> None:
    try:
        OUT.write(json.dumps(obj) + "\n")
        OUT.flush()
    except BrokenPipeError:
        os._exit(0)


def serve() -> int:
    from bim_methods import METHODS

    isolate_stdout()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
            ident = request.get("id")
            method = request.get("method")
        except (ValueError, AttributeError):
            reply({"id": None, "error": {"message": "The request is not a JSON object."}})
            continue
        if method == "shutdown":
            reply({"id": ident, "result": {"ok": True}})
            return 0
        if method == "hello":
            reply({"id": ident, "result": hello(request.get("params") or {})})
            continue
        handler = METHODS.get(method)
        if handler is None:
            reply({"id": ident, "error": {"message": "Unknown method %s." % method}})
            continue
        try:
            reply({"id": ident, "result": handler(request.get("params") or {})})
        except Exception as err:
            reply({"id": ident, "error": {"message": str(err) or type(err).__name__}})
    return 0


def selfcheck() -> int:
    info = versions()
    try:
        import ifcopenshell
        import ifcopenshell.geom
        import ifctester
        import bcf

        info["ifcopenshell_version"] = ifcopenshell.version
        info["ifc"] = "ok"
    except Exception as err:
        info["ifc"] = "missing: %s" % err
        print(json.dumps(info))
        return 1
    print(json.dumps(info))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if "--selfcheck" in sys.argv:
        sys.exit(selfcheck())
    sys.exit(serve())
