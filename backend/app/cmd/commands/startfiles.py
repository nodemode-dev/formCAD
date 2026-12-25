import os
import tempfile
from pathlib import Path

from app.cmd.commands.filecmds import fault, new_drawing, pack_doc
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.doc import templates
from app.doc.service import service
from app.interchange import dxfcommon

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "demos"
SAVE_VERSIONS = [v[1:] for v in dxfcommon.VERSION_ORDER if v != "R12"]
POINT_UNITS = {"metres": 1.0, "feet": 0.3048, "survey": 1200.0 / 3937.0}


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


@command("surveyfile", aliases=("importsurvey",), group="file", label="Import Survey File", description="Bring survey points in metres, feet or US survey feet into a civil site and make the ground surface from them.", repeatable=False)
def surveyfile(ctx):
    r = yield ctx.text("Survey file")
    if r.kind != "text" or not str(r.value).strip():
        return
    u = yield ctx.keyword("Units of the file", ["Metres", "Feet", "Survey"], default="Metres")
    surveyfile_exec(ctx, {"path": str(r.value).strip(), "unit": u.value if u.kind == "keyword" else "Metres"})


@executes("surveyfile")
def surveyfile_exec(ctx, args):
    from fastapi import HTTPException

    from app.cmd import barred
    from app.routers import civil, site

    path = os.path.expanduser(str(args.get("path") or "").strip())
    word = str(args.get("unit") or "metres").strip().lower()
    if not path:
        raise CommandError("Name the survey file to import.")
    if word not in POINT_UNITS:
        raise CommandError("The units of a survey file are metres, feet or survey (US survey feet).")
    if ctx.doc.kind != "bim":
        raise CommandError("Survey points go into a civil site. Start one with Civil on the start page.")
    path = os.path.realpath(path)
    why = barred.path_refusal(path, ctx.runner)
    if why:
        raise CommandError(why)
    ask = {"path": path, "order": str(args.get("order") or "auto"), "surface": args.get("surface", True) not in (False, "0", "no", "No")}
    k = POINT_UNITS[word]
    drawn = path.lower().endswith((".dxf", ".dwg"))

    def bring(St, d, h):
        if k == 1.0 or drawn:
            return civil.survey_import(St, ask, d)
        new_grid = St.get("geo") is None
        with tempfile.TemporaryDirectory(prefix="formcad-survey-") as work:
            read = _metres(path, ask["order"], k, St.get("geo"), os.path.join(work, "points.csv"))
            out = civil.survey_import(St, {**ask, "path": read["path"], "order": "pnezd"}, d)
        g = St.get("geo")
        if new_grid and g:
            g["crs"] = {**g["crs"], "unit": k}
            g["origin"] = [g["origin"][0] / k, g["origin"][1] / k, g["origin"][2]]
            out["geo"] = dict(g)
        return {**out, "order": read["order"], "skipped": read["skipped"]}

    try:
        return site._change(ctx.doc.id, "SURVEYFILE", bring)["result"]
    except HTTPException as err:
        raise CommandError(str(err.detail))


def _metres(path: str, order: str, k: float, geo, dest: str) -> dict:
    """The points of a text file whose numbers are k metres, written so that the site reads them right: levels in metres, places in metres or in the units of the map grid the site already has."""
    import csv

    import numpy as np

    from app.site import survey

    f = survey.read_file(path, order)
    pts = f["points"]
    plan = k
    if geo:
        on_grid = k / (geo["crs"].get("unit") or 1.0)
        mid = np.median(np.array([[p["x"], p["y"]] for p in pts]), axis=0) / 1000.0 * on_grid
        if float(np.hypot(*(mid - geo["origin"][:2]))) < float(np.hypot(*mid)):
            plan = on_grid
    with open(dest, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        for p in pts:
            level = "" if p.get("flat") else repr(p["z"] / 1000.0 * k)
            w.writerow([p["name"], repr(p["y"] / 1000.0 * plan), repr(p["x"] / 1000.0 * plan), level, p["code"].replace(",", " ").replace('"', "")])
    return {"path": dest, "order": f["order"], "skipped": f["skipped"]}


@command("defaultsaveformat",group="file", label="Default Save Version", description="Choose the version of DXF and DWG files that are saved without naming one.", menu="File > Default Save Format", undoable=False)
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
