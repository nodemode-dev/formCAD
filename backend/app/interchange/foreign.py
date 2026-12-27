"""The readers of other programs' model files, by extension. Each takes a path, a report, the target drawing and the import
options, and returns a drawing. Nothing heavy is imported here, because the document service asks for the list of extensions."""


def _ext(path):
    return path.rsplit(".", 1)[-1].lower()


def acis(path, report, target, options):
    from app.interchange import acisin
    from app.interchange.brep import bring

    return bring.drawing(acisin.read(path, report), path, _ext(path), report, target, options)


def parasolid(path, report, target, options):
    from app.interchange.xt import bring

    return bring.drawing(path, report, target, options)


def solidworks(path, report, target, options):
    from app.interchange.solidworks import bring

    return bring.drawing(path, report, target, options)


def grasshopper(path, report, target, options):
    from app.interchange.ghdef import read

    return read.drawing(path, report, target, options)


def sketchup(path, report, target, options):
    from app.interchange.sketchup import bring

    return bring.drawing(path, report, target, options)


def revit(path, report, target, options):
    from app.interchange.revit import bring

    return bring.drawing(path, report, target, options)


def jt(path, report, target, options):
    from app.interchange.jt import bring

    return bring.drawing(path, report, target, options)


def shapes(path, report, target, options):
    from app.interchange.brep import shapefile

    return shapefile.drawing(path, report, target, options)


READERS = {
    ".sat": acis, ".sab": acis, ".x_t": parasolid, ".xmt_txt": parasolid, ".x_b": parasolid, ".xmt_bin": parasolid,
    ".sldprt": solidworks, ".sldasm": solidworks, ".slddrw": solidworks, ".gh": grasshopper, ".ghx": grasshopper,
    ".jt": jt, ".skp": sketchup, ".rvt": revit, ".rfa": revit, ".rte": revit, ".brep": shapes, ".brp": shapes,
}
FORMATS = [
    (".sat", "ACIS text (needs the kernel)", "sat"), (".sab", "ACIS binary (needs the kernel)", "sat"),
    (".x_t", "Parasolid text (needs the kernel)", "xt"), (".xmt_txt", "Parasolid text (needs the kernel)", "xt"),
    (".x_b", "Parasolid binary (needs the kernel)", "xt"), (".xmt_bin", "Parasolid binary (needs the kernel)", "xt"),
    (".sldprt", "SolidWorks part (needs the kernel)", "solidworks"), (".sldasm", "SolidWorks assembly (needs the kernel)", "solidworks"),
    (".slddrw", "SolidWorks drawing", "solidworks"), (".gh", "Grasshopper definition", "graph"), (".ghx", "Grasshopper definition, XML", "graph"),
    (".jt", "JT model (solids need the kernel)", "jt"), (".skp", "SketchUp model", "mesh"), (".rvt", "Revit project", "mesh"), (".rfa", "Revit family", "mesh"), (".rte", "Revit template", "mesh"),
    (".brep", "Kernel shape text (needs the kernel)", "brep"), (".brp", "Kernel shape text (needs the kernel)", "brep"),
]
EXT = tuple(READERS)
