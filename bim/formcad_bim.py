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


def find_plugins() -> None:
    if not getattr(sys, "frozen", False):
        return
    import ifcopenshell

    ifcopenshell.set_plugin_search_paths([os.path.dirname(os.path.abspath(ifcopenshell.__file__))])


def trial() -> None:
    import tempfile

    from bim_methods import METHODS

    faces = ((0, 2, 1), (0, 3, 2), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4), (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7))
    with tempfile.TemporaryDirectory(prefix="formcad-bim-") as folder:
        for schema in ("IFC2X3", "IFC4", "IFC4X3"):
            ident = METHODS["create"]({"schema": schema})["model"]
            for x in (0.0, 500.0):
                corners = [[x + dx, x * 0.2 + dy, x * 0.6 + dz] for dz in (0.0, 1000.0) for dx, dy in ((0.0, 0.0), (1000.0, 0.0), (1000.0, 1000.0), (0.0, 1000.0))]
                METHODS["add_proxy"]({"model": ident, "name": "Box", "mesh": {"verts": corners, "tris": [list(f) for f in faces]}})
            made = METHODS["geometry"]({"model": ident, "out": os.path.join(folder, schema + ".npz")})
            size = [round(hi - lo) for lo, hi in zip(*made["bbox"])]
            if made["triangles"] != 24 or size != [1500, 1100, 1300]:
                raise RuntimeError("%s: the trial boxes came back as %d triangles of size %s" % (schema, made["triangles"], size))
            if len(METHODS["clash"]({"models": [ident]})["clashes"]) != 1:
                raise RuntimeError("%s: the clash of the trial boxes was not found" % schema)
            METHODS["close"]({"model": ident})


def serve() -> int:
    find_plugins()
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
        find_plugins()
        trial()
        info["ifc"] = "ok"
    except Exception as err:
        info["ifc"] = "failed: %s" % err
        print(json.dumps(info))
        return 1
    print(json.dumps(info))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if "--selfcheck" in sys.argv:
        sys.exit(selfcheck())
    sys.exit(serve())
