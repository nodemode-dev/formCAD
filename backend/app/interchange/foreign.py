"""The readers of other programs' model files, by extension. Each takes a path, a report, the target drawing and the import
options, and returns a drawing. Nothing heavy is imported here, because the document service asks for the list of extensions."""


def _ext(path):
    return path.rsplit(".", 1)[-1].lower()


def acis(path, report, target, options):
    from app.interchange import acisin
    from app.interchange.brep import bring

    return bring.drawing(acisin.read(path, report), path, _ext(path), report, target, options)


READERS = {".sat": acis, ".sab": acis}
FORMATS = [(".sat", "ACIS text (needs the kernel)", "sat"), (".sab", "ACIS binary (needs the kernel)", "sat")]
EXT = tuple(READERS)
