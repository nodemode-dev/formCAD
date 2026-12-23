import os

from app.interchange import compound
from app.interchange.brep import assemble, bring
from app.interchange.errors import InterchangeError
from app.interchange.xt import read
from app.interchange.xt.parse import XtError


def drawing(path, report, target=None, options=None):
    name = os.path.splitext(os.path.basename(path))[0]
    try:
        root, part = read.tree(compound.load(path, 512 * 1024 * 1024), report, name)
    except XtError as err:
        raise InterchangeError("The Parasolid file cannot be read: %s" % err, "damaged")
    if not root.bodies and not root.children:
        raise InterchangeError("The Parasolid file holds no solids or surfaces that can be read.", "empty")
    report.note("Parasolid data of version %s." % part.version.rsplit(" ", 1)[-1])
    fmt = os.path.splitext(path)[1][1:].lower()
    if root.children and target is None:
        return assemble.assembly(root, path, fmt, report, options)
    return bring.drawing(root, path, fmt, report, target, options)
