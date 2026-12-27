from app.doc import tables as T
from app.doc.model import Drawing
from app.sysvars import registry as sv

KINDS = ("drawing", "part", "assembly", "surface", "form", "graph", "ecad", "bim")

A3 = (420.0, 297.0)
A4 = (297.0, 210.0)
ANSI_B = (431.8, 279.4)

TEMPLATES = {
    "drawing-mm-a3": {"label": "2D drawing, millimetres, A3", "kind": "drawing", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Drawing"},
    "drawing-inch-ansi-b": {"label": "2D drawing, inches, ANSI B", "kind": "drawing", "metric": False, "limits": (17.0, 11.0), "sheet": ANSI_B, "prefix": "Drawing"},
    "drawing-sheet": {"label": "Drawing sheet, millimetres, A4", "kind": "drawing", "metric": True, "limits": (297.0, 210.0), "sheet": A4, "prefix": "Sheet"},
    "part": {"label": "Part", "kind": "part", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Part"},
    "assembly": {"label": "Assembly", "kind": "assembly", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Assembly"},
    "surface": {"label": "Surface", "kind": "surface", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Surface"},
    "form": {"label": "Form", "kind": "form", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Form"},
    "graph": {"label": "Graph", "kind": "graph", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Graph"},
    "ecad": {"label": "Electronics design", "kind": "ecad", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Board"},
    "bim": {"label": "BIM project", "kind": "bim", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Project"},
    "review": {"label": "PDF review", "kind": "bim", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Review", "area": "review"},
    "takeoff": {"label": "Takeoff", "kind": "bim", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Takeoff", "area": "takeoff"},
    "civil": {"label": "Civil site", "kind": "bim", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Site", "area": "site"},
    "steel": {"label": "Steel and rebar", "kind": "bim", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Structure", "area": "steel", "frame": True},
    "metric": {"label": "Millimetres", "kind": "drawing", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Drawing"},
    "iso": {"label": "Millimetres", "kind": "drawing", "metric": True, "limits": (420.0, 297.0), "sheet": A3, "prefix": "Drawing"},
    "imperial": {"label": "Inches", "kind": "drawing", "metric": False, "limits": (12.0, 9.0), "sheet": (279.4, 215.9), "prefix": "Drawing"},
    "inch": {"label": "Inches", "kind": "drawing", "metric": False, "limits": (12.0, 9.0), "sheet": (279.4, 215.9), "prefix": "Drawing"},
}


def lookup(template: str):
    name = (template or "").strip().lower()
    if name:
        return TEMPLATES.get(name)
    return {"label": "Blank", "kind": "drawing", "metric": bool(sv.session_value("MEASUREINIT")), "limits": (), "prefix": "Drawing"}


FILE_EXT = (".fcad", ".dwt", ".dxf")


def folder() -> str:
    import os

    from app.core import config

    path = os.path.join(str(config.data_dir()), "templates")
    os.makedirs(path, mode=0o700, exist_ok=True)
    return path


def file_for(ref: str):
    import os

    r = os.path.expanduser((ref or "").strip())
    if not r or r == ".":
        return None
    candidates = [r] if os.path.dirname(r) else [os.path.join(folder(), r)]
    if not os.path.dirname(r):
        candidates.append(r)
    for base in candidates:
        for path in ([base] if os.path.splitext(base)[1].lower() in FILE_EXT else [base + e for e in FILE_EXT]):
            if os.path.isfile(path):
                return os.path.realpath(path)
    return None


def refusal(ref: str) -> str:
    import os

    from app.cmd import barred

    r = os.path.expanduser((ref or "").strip())
    if not r or r == "." or lookup(r) is not None:
        return ""
    path = file_for(r)
    if path is None:
        if not os.path.dirname(r):
            return ""
        path = os.path.realpath(r)
    root = os.path.realpath(folder())
    if path.startswith(root.rstrip(os.sep) + os.sep):
        return ""
    return barred.path_refusal(path) and (barred.path_refusal(r) or barred.path_refusal(path))


def load_file(ref: str):
    import os

    why = refusal(ref)
    if why:
        raise ValueError(why)
    path = file_for(ref)
    if path is None:
        return None
    ext = os.path.splitext(path)[1].lower()
    if ext == ".fcad":
        from app.doc import container

        try:
            drawing, manifest = container.load(path)
        except container.ContainerError as err:
            raise ValueError(err.message)
        kind = manifest.get("kind")
        return drawing, (kind if kind in KINDS else "drawing"), path
    from app.interchange import files
    from app.interchange.errors import InterchangeError

    try:
        drawing = files.read_any(path)[0]
    except InterchangeError as err:
        raise ValueError(str(err))
    return drawing, "drawing", path


def listing() -> list:
    import os

    out = [{"name": k, "label": v["label"], "kind": v["kind"], "source": "built-in"} for k, v in TEMPLATES.items()]
    try:
        for n in sorted(os.listdir(folder())):
            if os.path.splitext(n)[1].lower() in FILE_EXT:
                out.append({"name": n, "label": os.path.splitext(n)[0], "kind": "drawing", "source": "file", "path": os.path.join(folder(), n)})
    except OSError:
        pass
    return out


def apply(drawing: Drawing, spec: dict) -> None:
    for start, name in (("AUNITSINIT", "AUNITS"), ("LUPRECINIT", "LUPREC")):
        if sv.chosen(start):
            drawing.header[name] = int(sv.session_value(start))
    if not spec["limits"]:
        return
    drawing.header["LIMMIN"] = [0.0, 0.0]
    drawing.header["LIMMAX"] = [float(spec["limits"][0]), float(spec["limits"][1])]
    width, height = spec["sheet"]
    for order, name in ((1, "Layout1"), (2, "Layout2")):
        rec = T.new_layout(name, order, bool(spec["metric"]))
        rec["page_setup"]["width"] = float(width)
        rec["page_setup"]["height"] = float(height)
        drawing.tables["layouts"].put(rec)
    if spec.get("area"):
        from app.bim import store

        h = store.header(drawing)
        store.set_area(h, spec["area"])
        store.save(drawing, h)
    if spec.get("frame"):
        _frame(drawing)


def _frame(drawing: Drawing) -> None:
    """Two levels, a grid of three bays by two at 6 m, and a steel column and beam to draw with."""
    from app.building import model as M
    from app.building import types

    h = M.header(drawing)
    M.edit_storey(h, "L0", {"height": 4000.0})
    M.add_storey(h, "Level 1", height=4000.0)
    for i in range(4):
        M.add_grid(h, str(i + 1), "x", i * 6000.0, -2000.0, 14000.0)
    for i, name in enumerate("ABC"):
        M.add_grid(h, name, "y", i * 6000.0, -2000.0, 20000.0)
    types.add(h, {"kind": "column", "name": "Steel column HEB200", "profile": "HEB200", "material": "Steel"})
    types.add(h, {"kind": "beam", "name": "Steel beam IPE300", "profile": "IPE300", "material": "Steel"})
    M.save(drawing, h)
