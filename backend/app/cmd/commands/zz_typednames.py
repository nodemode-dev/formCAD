"""Typed names an experienced drafter expects, for functions that have another name here, and commands that open a window."""

from app.cmd.context import CommandError
from app.cmd.registry import ALIASES, COMMANDS, command, executes, resolve

SAME = {
    "-attdef": "-att", "-attedit": "attipedit", "-block": "-bmake", "-hatch": "-h -bhatch", "-insert": "-i", "-linetype": "-lt -ltype", "-purge": "purgeall",
    "dataextraction": "attext ddattext attout", "attedit": "ddatte", "attdef": "ddattdef",
    "hatch": "bhatch", "boundary": "-bo -boundary bpoly", "color": "-color ddcolor", "block": "bmake", "bclose": "bc", "bsave": "bs",
    "blockspalette": "adcenter adc dcenter dc designcenter blockpalette blockspaletteopen", "centermark": "cm", "centerline": "cl",
    "standards": "checkstandards chk", "copyclip": "copylink", "datalink": "dl", "datalinkupdate": "dlu", "drawingrecovery": "drm",
    "dsettings": "ddrmodes", "docprops": "dwgprops", "units": "ddunits dwgunits", "compare": "dwgcompare", "open": "dxfin fileopen", "export": "exp dxfout stlout acisout -export exportsettings",
    "import": "imp acisin stlin", "exportpdf": "epdf dwgtopdf", "properties": "ddchprop ddmodify", "layer": "ddlmodes layerpalette classiclayer", "layerstate": "las lman",
    "imageadjust": "iad -imageadjust", "imageattach": "iat", "imageclip": "icl", "pdfattach": "-pdfattach", "pdfimport": "-pdfimport", "xref": "im image -im -image er",
    "interfere": "inf", "layout": "-lo", "laydel": "-laydel", "laymch": "-laymch", "laymrg": "-laymrg", "appload": "lsp load",
    "lispconsole": "vlisp", "measuregeom": "mea", "mleaderalign": "mla", "mleadercollect": "mlc", "mleaderedit": "mle", "mtext": "-mtext", "textedit": "tedit mtedit",
    "new": "n", "sheetset": "newsheetset opensheetset msm markup", "publish": "-publish +publish", "osnap": "-os -osnap", "overkill": "-overkill", "snap": "sn", "pan": "-p -pan rtpan",
    "pasteclip": "pa", "parameters": "-par -parameters", "pagesetup": "psetupin -psetupin", "plotstyle": "-plotstyle", "redraw": "ra redrawall",
    "rename": "-ren ddrename", "refedit": "-refedit", "revolve": "rev", "table": "-table", "thickness": "th", "qpmode": "qp quickproperties",
    "view": "ddview viewgo", "-view": "nview newview", "zoom": "rtzoom", "materiallib": "mat materials matbrowseropen", "movecopybody": "3dmove 3m", "revcloud": "rvc",
    "xline": "constructionline", "autoconstrain": "ac", "zebra": "analysiszebra ze-bra", "curvatureanalysis": "analysiscurvature", "draftanalysis": "analysisdraft", "sectionanalysis": "sec section", "sectionbox": "sectionplane splane",
    "selectsimilar": "ss fastselect fs", "qselect": "qs", "solid": "2dsolid", "3dpoly": "3p", "text": "-text ddtext", "txt2mtxt": "t2m", "explode": "xplode",
    "mirrorbody": "mirror3d 3dmirror", "patternrect": "3darray 3a", "shell": "solidshell", "saveas": "sa -saveas", "limits": "limit",
    "blockreplace": "br-replace", "bodymass": "massprop3d", "sunlight": "sunproperties", "arrayrect": "arrayclassic", "recover": "recoverall",
    "countlist": "bcount", "drawordertofront": "texttofront", "wblock": "acad-wblock", "vports": "viewports", "-vports": "-vport",
}
VIEWS = {"Top": "top", "Bottom": "bottom", "Left": "left", "Right": "right", "Front": "front", "bAck": "back", "Isometric": "iso"}
STYLES = {"Wireframe": "wireframe", "Hidden": "hiddenLine", "Shaded": "shaded", "shaded with Edges": "shadedEdges", "X-ray": "xray", "Ghosted": "ghosted", "Technical": "technical"}


def add_names() -> None:
    for name, words in SAME.items():
        spec = COMMANDS.get(name)
        if spec is None:
            continue
        for w in words.split():
            if w not in COMMANDS and w not in ALIASES:
                ALIASES[w] = spec.name
                spec.aliases = spec.aliases + (w,)


def show(ctx, window: str, on=None) -> dict:
    """Tells the window which of its own commands to run; without a window only the text is seen."""
    turn = ctx.mem["window_turn"] = ctx.mem.get("window_turn", 0) + 1
    out = {"window": window, "turn": turn}
    if on is not None:
        out["on"] = on
    ctx.runner.result = out
    return out


def opener(name, window, label, description, aliases=(), text="", on=None, menu=""):
    say = text or "%s opens in the FormCAD window." % label

    def run(ctx):
        show(ctx, window, on)
        ctx.say(say)
        yield from ()

    def run_exec(ctx, args):
        ctx.say(say)
        return show(ctx, window, on)

    run.__name__ = name
    command(name, aliases=aliases, group="view", label=label, description=description, menu=menu, undoable=False, repeatable=False)(run)
    executes(name)(run_exec)


opener("options", "settings", "Settings", "Open the settings of FormCAD.", ("op", "preferences", "-options", "ddgrips", "gr", "ddselect", "cui", "quickcui", "customize", "traysettings"))
opener("quit", "close-all", "Leave FormCAD", "Close every drawing, asking about unsaved ones. Then close the window to leave.", ("exit",), text="Every drawing is closed, with a question about unsaved ones. Then close the window.")
opener("saveall", "save-all", "Save All", "Save every open drawing.")
opener("closeallother", "close-others", "Close All Other Drawings", "Close every drawing but this one.")
opener("about", "about", "About FormCAD", "Show the version of FormCAD.")
opener("commandline", "win-cmdline", "Command Line", "Show the command line.", ("cli",), on=True)
opener("commandlinehide", "win-cmdline", "Hide the Command Line", "Hide the command line.", on=False)
opener("textscr", "win-cmdhistory", "Command History", "Show the list of what was typed and answered.", ("graphscr",))
opener("menubar", "win-menubar", "Menu Bar", "Show or hide the menu bar in the window.")
opener("statusbar", "win-statusbar", "Status Bar", "Show or hide the status bar.")
opener("filetab", "win-filetabs", "File Tab", "Show the tabs of the open drawings.", on=True)
opener("filetabclose", "win-filetabs", "Hide the File Tab", "Hide the tabs of the open drawings.", on=False)
opener("toolpalettes", "win-toolsets", "Tool Sets", "Show the tool sets.", ("tp", "toolbar", "to", "-toolbar", "ribbon", "workspace", "workspaces", "wscurrent"), on=True)
opener("toolpalettesclose", "win-toolsets", "Hide Tool Sets", "Hide the tool sets.", ("ribbonclose",), on=False)
opener("propertiesclose", "win-properties", "Hide Properties", "Hide the properties.", ("prclose",), on=False)
opener("hidepalettes", "win-hide-palettes", "Hide Palettes", "Hide the panels beside the drawing.", ("poff", "cleanscreenon"))
opener("showpalettes", "win-reset-palettes", "Show Palettes", "Bring the panels beside the drawing back.", ("pon", "cleanscreenoff"))
opener("3dorbit", "v3-toggle", "3D View", "Show the model in 3D, where a drag turns it.", ("3do", "orbit", "3dforbit", "3dcorbit", "3dfly", "3dwalk", "navswheel"), on=True)
opener("2dview", "v3-toggle", "Drawing View", "Go back from 3D to the flat drawing.", on=False)
opener("hide", "v3-mode-hiddenLine", "Hidden Lines", "Show the 3D model with its hidden edges left out.", ("hi",))
opener("navvcube", "toggle-viewcube", "ViewCube", "Show or hide the view cube.")
opener("render", "rn-image", "Render Image", "Make a picture of the 3D model.", ("rr",))
opener("renderwin", "rn-panel", "Render Panel", "Open the render panel.", ("rw", "renderpresets", "rp", "renderenvironment", "light"))
opener("livesection", "v3-section", "Section in 3D", "Cut the 3D view with a plane.", ("3dclip",))


@command("ucsicon", group="view", label="UCS Icon", description="Show or hide the sign of the coordinate axes.", menu="", undoable=False)
def ucsicon_cmd(ctx):
    r = yield ctx.keyword("Enter an option", ["ON", "OFF", "All", "Noorigin", "ORigin", "Properties"], "ON")
    if r.kind != "keyword":
        return
    if r.value in ("ON", "OFF"):
        show(ctx, "toggle-ucs-icon", r.value == "ON")
    else:
        ctx.say("The sign always stands in the corner of the window. Use ON or OFF.")


@executes("ucsicon")
def ucsicon_exec(ctx, args):
    return show(ctx, "toggle-ucs-icon", bool(args.get("on", True)))


@command("vpoint", aliases=("-vp", "-vpoint", "ddvpoint", "vp"), group="view", label="View Direction", description="Look at the model from the top, a side or a corner.", menu="", undoable=False)
def vpoint_cmd(ctx):
    r = yield ctx.keyword("Enter the side to look from", list(VIEWS), "Isometric")
    if r.kind == "keyword":
        show(ctx, "v3-view-" + VIEWS[r.value])


@executes("vpoint")
def vpoint_exec(ctx, args):
    side = str(args.get("side", "isometric")).lower()
    pick = next((v for k, v in VIEWS.items() if k.lower() == side or v == side), None)
    if pick is None:
        raise CommandError("Use top, bottom, left, right, front, back or isometric.")
    return show(ctx, "v3-view-" + pick)


@command("vscurrent", aliases=("vs", "sha", "shademode", "-shademode", "visualstyles", "vsm"), group="view", label="Visual Style", description="Show the 3D model as wires, with hidden lines, shaded or see-through.", menu="", undoable=False)
def vscurrent_cmd(ctx):
    r = yield ctx.keyword("Enter an option", list(STYLES), "Shaded")
    if r.kind == "keyword":
        show(ctx, "v3-mode-" + STYLES[r.value])


@executes("vscurrent")
def vscurrent_exec(ctx, args):
    want = str(args.get("style", "shaded")).lower().replace(" ", "")
    pick = next((v for k, v in STYLES.items() if k.lower().replace(" ", "") == want or v.lower() == want), None)
    if pick is None:
        raise CommandError("Use wireframe, hidden, shaded, shaded with edges, x-ray, ghosted or technical.")
    return show(ctx, "v3-mode-" + pick)


def explain(ctx, word: str) -> dict:
    from app.cmd import typedhints
    from app.sysvars import known
    from app.sysvars.defs import BY_NAME

    w = word.strip().lstrip("'_.")
    spec = resolve(w)
    if spec is None:
        if known(w.upper()):
            ctx.say("%s is a setting: %s." % (w.upper(), BY_NAME[w.upper()].desc))
            return {"name": w.upper(), "kind": "setting"}
        raise CommandError("Unknown command: %s%s" % (w.upper(), typedhints.hint(w)))
    ctx.say("%s: %s" % (spec.name.upper(), spec.description or spec.label))
    if spec.aliases:
        ctx.say("Also typed as: %s" % ", ".join(a.upper() for a in spec.aliases))
    if spec.menu:
        ctx.say("In the menu: %s" % spec.menu)
    return {"name": spec.name, "description": spec.description, "aliases": list(spec.aliases), "menu": spec.menu}


@command("help", aliases=("?",), group="tools", label="Help", description="Open the manual, or say what one command does.", menu="Help > Manual", undoable=False, repeatable=False)
def help_cmd(ctx):
    r = yield ctx.word("Enter a command name, or press Enter for the manual")
    if r.kind == "text":
        explain(ctx, str(r.value))
        return
    show(ctx, "manual")
    ctx.say("The manual opens in the FormCAD window. HELP and a command name says what that command does.")


@executes("help")
def help_exec(ctx, args):
    if args.get("command"):
        return explain(ctx, str(args["command"]))
    return show(ctx, "manual")


add_names()
