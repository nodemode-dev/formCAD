import os

from app.cmd.context import CommandError
from app.cmd.registry import command, executes

GROUP = "building"


@command("bgbxml", group=GROUP, label="Export gbXML", description="Write the building's zones, surfaces and openings as gbXML 7.03 for energy analysis.", menu="BIM > Perform > Export gbXML", undoable=False)
def bgbxml(ctx):
    t = yield ctx.text("gbXML file to write")
    if t.kind != "text":
        return
    out = bgbxml_exec(ctx, {"path": t.value})
    ctx.say("Wrote %d zones and %.1f m² of floor to %s." % (out["zones"], out["floor_area_m2"], out["path"]))


@executes("bgbxml")
def bgbxml_exec(ctx, args):
    from app.building import model as M
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked
    from app.perform import gbxml, thermal

    raw = os.path.abspath(os.path.expanduser(str(args.get("path") or "").strip()))
    why = barred.path_refusal(raw, ctx.runner)
    if why:
        raise CommandError(why)
    try:
        target = checked(raw, (".xml",), ".xml")
        h = M.header(ctx.d)
        perf = ctx.d.header.get("PERFORM") or {}
        tm = thermal.model(h, perf.get("constructions"))
    except (OutputRefused, thermal.PerformError) as err:
        raise CommandError(str(err))
    text = gbxml.export(h, tm, (h.get("project") or {}).get("name") or "FormCAD building", float(perf.get("lat", 0.0)), float(perf.get("lon", 0.0)), str(perf.get("postcode", "")))
    with open(target + ".part", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(target + ".part", target)
    return {"path": target, **gbxml.summary(tm)}
