import os
import tempfile

from app.interchange.dwgcodec import common, files, fromdoc

NAMES = {"R2000": 2000, "AC1015": 2000, "R2004": 2004, "AC1018": 2004, "R2007": 2007, "AC1021": 2007, "R2010": 2010, "AC1024": 2010,
         "R2013": 2013, "AC1027": 2013, "R2018": 2018, "AC1032": 2018}


class DwgWriteError(ValueError):
    pass


def version_of(version) -> int:
    if isinstance(version, int):
        v = version
    else:
        s = str(version or "R2018").strip().upper()
        v = NAMES.get(s) or NAMES.get("R" + s)
        if v is None and s.isdigit():
            v = int(s)
    if v not in fromdoc.VERSIONS:
        raise DwgWriteError("DWG %s is not written; use one of 2000, 2004, 2007, 2010, 2013, 2018." % version)
    return v


def encode_graph(g) -> tuple:
    out = []
    heads = {}
    for rec in g.objects():
        try:
            out.append((rec["handle"], common.encode_object(rec, g.ver, g.classmap, heads)))
        except (KeyError, TypeError, ValueError, IndexError, OverflowError) as err:
            raise DwgWriteError("Object %X (%s) could not be encoded: %s" % (rec["handle"], rec.get("_name"), err))
    return out


def to_bytes(doc, version=2018) -> tuple:
    from app.interchange import dwgcodec

    if dwgcodec.FAILED:
        raise DwgWriteError("Part of the DWG writer did not load: %s" % "; ".join("%s (%s)" % kv for kv in dwgcodec.FAILED.items()))
    ver = version_of(version)
    g = fromdoc.build(doc, ver)
    objs = encode_graph(g)
    m = doc.header.get("$MEASUREMENT", 1)
    extras = {"measurement": 1 if m == 1 else 0}
    images = fromdoc.preview_images(doc, ver)
    if images:
        extras["preview_images"] = images
    if g.acis and ver >= 2013:
        extras["sections"] = {"AcDb:AcDsPrototype_1b": files.acds_section(g.acis)}
    data = files.write_file(ver, g.header, g.classes, objs, extras)
    return data, {"version": ver, "objects": len(objs), "skipped": dict(g.skipped), "lost": dict(g.lost)}


def write_dwg(ezdxf_doc, path: str, version=2018) -> dict:
    data, info = to_bytes(ezdxf_doc, version)
    dest = os.path.realpath(os.path.expanduser(path))
    folder = os.path.dirname(dest) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".fcdwg-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    info["bytes"] = len(data)
    return info
