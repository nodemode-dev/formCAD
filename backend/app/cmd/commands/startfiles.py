from pathlib import Path

from app.cmd.commands.filecmds import fault, new_drawing, pack_doc
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import templates
from app.doc.service import service
from app.interchange import dxfcommon

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "demos"
SAVE_VERSIONS = [v[1:] for v in dxfcommon.VERSION_ORDER if v != "R12"]


def template_names() -> list:
    own = sorted(p.name for p in Path(templates.folder()).iterdir() if p.suffix.lower() in templates.FILE_EXT)
    return own + [k for k in templates.TEMPLATES if k not in ("iso", "inch", "metric", "imperial")]


@command("newfromtemplate", group="file", label="New from Template", description="Start a new drawing from a template of yours or one that ships with formCAD.", menu="File > New from Template...", undoable=False, repeatable=False)
def newfromtemplate(ctx):
    for n in template_names():
        ctx.say(n if n not in templates.TEMPLATES else "%s  %s" % (n, templates.TEMPLATES[n]["label"]))
    r = yield ctx.text("Template name or file")
    if r.kind == "text":
        new_drawing(ctx, str(r.value))


@executes("newfromtemplate")
def newfromtemplate_exec(ctx, args):
    t = str(args.get("template") or "")
    if not t:
        return {"templates": template_names()}
    return new_drawing(ctx, t, str(args.get("name") or ""))


@command("opensample", group="file", label="Open Sample", description="Open a copy of a drawing, part or graph that ships with formCAD.", menu="Help > Open Sample", undoable=False, repeatable=False)
def opensample(ctx):
    r = yield ctx.keyword("Sample", ["Drafting", "Part", "Graph"], default="Drafting")
    opensample_exec(ctx, {"sample": r.value if r.kind == "keyword" else "Drafting"})


@executes("opensample")
def opensample_exec(ctx, args):
    key = str(args.get("sample") or args.get("option") or "drafting").lower()
    path = SAMPLES / ("%s.fcad" % key)
    if key not in ("drafting", "part", "graph") or not path.is_file():
        raise CommandError("The samples are drafting, part and graph.")
    doc = fault(service.new, "Sample %s" % key, str(path))
    ctx.say("Opened a copy of the %s sample." % key)
    return pack_doc(doc)


@command("defaultsaveformat", group="file", label="Default Save Version", description="Choose the version of DXF and DWG files that are saved without naming one.", menu="File > Default Save Format", undoable=False)
def defaultsaveformat(ctx):
    now = str(ctx.var("SAVEASVERSION") or "2018").lstrip("R")
    r = yield ctx.keyword("Version", SAVE_VERSIONS, default=now)
    if r.kind == "keyword":
        defaultsaveformat_exec(ctx, {"version": r.value})


@executes("defaultsaveformat")
def defaultsaveformat_exec(ctx, args):
    v = str(args.get("version") or args.get("option") or "").lstrip("Rr")
    if v not in SAVE_VERSIONS:
        raise CommandError("Choose one of %s." % ", ".join(SAVE_VERSIONS))
    ctx.setvar("SAVEASVERSION", v)
    ctx.say("DXF and DWG files are saved as version %s unless you choose another." % v)
    return {"version": v}
