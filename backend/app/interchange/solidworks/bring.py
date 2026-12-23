import os

from app.interchange import compound
from app.interchange.brep import assemble, bring
from app.interchange.brep import model as B
from app.interchange.errors import InterchangeError
from app.interchange.solidworks import info, read, rebuilt
from app.interchange.solidworks.box import Box


def carry_properties(d, props, report):
    from app.assembly import props as P

    kept = {}
    for k, v in props.items():
        try:
            kept[P.key_of(k)] = P.clean_value(v)
        except P.PropError:
            report.drop("property with a name FormCAD does not take")
    if kept:
        try:
            P.put(d, kept)
            report.count("properties", len(kept))
        except P.PropError as err:
            report.warn(str(err))


def drawing(path, report, target=None, options=None):
    options = options or {}
    box = Box(compound.load(path))
    ext = os.path.splitext(path)[1].lower()
    name = os.path.splitext(os.path.basename(path))[0]
    if ext == ".slddrw":
        from app.interchange.solidworks import sheets

        return sheets.drawing(box, path, report)
    wanted = options.get("configuration")
    unit = info.unit(box)
    unit = unit if target is None else "mm"
    solid = any(n.endswith("-Partition") and "Ghost" not in n for n in box.names())
    if box.has(info.TREE) and not solid:
        d = whole(box, path, name, wanted, report, target, options, unit)
        config = read.choose(box, wanted)[0]
    else:
        node, config, rows = read.part(box, wanted, name, report)
        if node is None or not node.bodies:
            raise InterchangeError("The part stores no solid or surface body. Open it in the program that made it, rebuild and save it, and open it here again.", "empty")
        root = node if len(node.bodies) == 1 else B.Node(name, [], [B.Node(b.name, [b]) for b in node.bodies])
        d = bring.drawing(root, path, "sldprt", report, target, options, unit)
        others = [r["name"] for r in rows if r is not config]
        if others:
            stored = [r["name"] for r in rows if r is not config and r["stored"]]
            report.note('The part has %d configurations; "%s" was opened. %s' % (len(rows), config["name"], "Also stored with a solid: %s." % ", ".join(stored[:12]) if stored else "The others are stored without a solid."))
        report.extra["configurations"] = {"opened": config["name"], "stored": [r["name"] for r in rows if r["stored"]], "all": [r["name"] for r in rows]}
        m = info.material(box, config["id"])
        if m:
            report.note("Material in the file: %s." % m)
            for e in d.entities("model"):
                if e.kind == "solidbody":
                    e.source = {**e.source, "material": m[:120]}
        steps = [n for n, kind in info.features(box) if kind not in read.QUIET and n]
        again = None
        if steps and target is None and len(node.bodies) == 1 and options.get("features", True):
            again = rebuilt.attempt(box, config["id"], node.bodies[0], d, name, unit, report)
        if again is not None:
            d = again
            report.extra["document"] = "part"
            report.extra["features"] = steps[:200]
        elif steps:
            report.note("The %d entries of the feature list stay in the file; the shape came in as a finished solid, not as features." % len(steps))
            report.extra["features"] = steps[:200]
    if target is None:
        carry_properties(d, info.properties(box, config["id"] if config else None), report)
    return d


def whole(box, path, name, wanted, report, target, options, unit):
    a = read.Assembly(path, report)
    root = a.tree(box, name, wanted)
    if a.lost:
        report.warn("%d component%s could not be found or read, because the part files are not in the folder of the assembly or below it: %s." % (sum(a.lost.values()), "" if sum(a.lost.values()) == 1 else "s", ", ".join(sorted(a.lost)[:12])))
        for k, n in a.lost.items():
            report.drop("component " + k, n)
    for k, n in a.hollow.items():
        report.drop("component without a solid " + k, n)
    if a.suppressed:
        report.drop("suppressed component", a.suppressed)
    if not assemble.leaves(root) and not a.lost:
        raise InterchangeError("The parts of this assembly hold no solid or surface body (only sketches or reference geometry): %s." % ", ".join(sorted(a.hollow)[:12]), "empty")
    if not assemble.leaves(root):
        raise InterchangeError("None of the parts of this assembly were found. Put the part files in the same folder as the assembly, and open it again. It needs: %s." % ", ".join(sorted(a.lost)[:12]), "missing")
    report.note("Mates are not read; every component stays where the file placed it.")
    if target is None:
        return assemble.assembly(root, path, "sldasm", report, options, unit)
    return bring.drawing(root, path, "sldasm", report, target, options, "mm")
