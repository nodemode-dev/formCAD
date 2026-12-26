"""Names people know from elsewhere for things FormCAD does under another name or leaves out, with the way to go instead."""

HINTS = {
    ("vbaload", "vbarun", "vbaide", "vbastmt", "netload", "arx", "webload"): "FormCAD runs LISP files (APPLOAD), scripts (SCRIPT) and Python macros and plugins (Settings).",
    ("dbconnect", "dbc"): "Read tables from a file with DATALINK, or send object data to a table with DATAEXTRACTION.",
    ("dwfattach", "exportdwf", "3ddwf", "dwfout", "dgnimport", "dgnattach", "dgnexport", "wmfin", "wmfout", "psout"): "This file type is not written or read here. PDF, SVG, DXF and DWG are.",
    ("trace",): "Use PLINE with its Width option.",
    ("shape", "loadshape", "mkshape", "mkltype"): "Use a block for a symbol, or LINETYPE to load line patterns.",
    ("dview",): "Use VPOINT for a view direction, or 3DORBIT to turn the model.",
    ("mvsetup",): "Use LAYOUT for sheets, MVIEW for viewports and PAGESETUP for paper.",
    ("etransmit", "archive"): "Use SHEETPACKAGE to put drawings and their files into one archive.",
    ("field", "updatefield"): "Fields are typed inside a text; REGENALL brings them up to date.",
    ("hyperlink", "-hyperlink", "gotourl", "attachurl"): "Links belong to PDF markups here.",
    ("insertobj", "io", "olelinks", "olescale", "pasteascii", "pastespec"): "Objects of other programs cannot be placed in a drawing. PASTECLIP brings drawing objects, IMAGEATTACH a picture, DATALINK a table.",
    ("menuload", "menuunload", "cuiload", "cuiexport", "cuiimport", "menu"): "Menu files are not used. Shortcuts are in Settings, short names in ALIASEDIT.",
    ("convertctb", "convertpstyles"): "A drawing uses the plot style table chosen in PAGESETUP.",
    ("sigvalidate", "digitalsign", "securityoptions"): "Drawings are not signed or locked with a password here.",
    ("rtext", "rtedit"): "Use TEXT or MTEXT.",
    ("wmfopts", "3dsin", "dumpshx", "logfileon", "logfileoff", "redefine", "undefine", "partiaload", "partialopen", "viewres", "dragmode", "blipmode", "treestat", "regenauto", "redir", "openonmobile"): "FormCAD does not need this one.",
    ("mslide", "vslide"): "Keep views with VIEW, or save a picture with PNGOUT.",
    ("jpgout", "tifout", "bmpout", "saveimg"): "Save a picture with PNGOUT.",
    ("actrecord", "actstop", "actmanager"): "Record with MACRORECORD, MACROSTOP and MACROPLAY.",
    ("wedge", "we", "pyramid", "pyr", "polysolid", "psolid"): "Draw the outline and use EXTRUDE.",
    ("3dface", "3df", "3dmesh", "pface", "tabsurf", "rulesurf", "revsurf", "edgesurf"): "Use SOLID for a flat filled face, or SRFLOFT and SRFPATCH for a surface.",
    ("solidedit",): "Pull faces with PUSHPULL, round edges with FILLETEDGE, hollow with SHELL.",
    ("flatshot", "fshot", "solview", "soldraw", "solprof"): "Use VIEWBASE to draw views of a model on a sheet.",
    ("plotstamp", "-plotstamp"): "The plot window has a line for text at the edge of the sheet.",
    ("publishtoweb", "ptw"): "Save pages with EXPORTPDF, or pictures with PNGOUT and SVGOUT.",
    ("ti",): "Type TILEMODE, MODEL or LAYOUT.",
    ("layvpi",): "Use VPLAYER with Freeze.",
}
_BY_NAME = {name: text for names, text in HINTS.items() for name in names}


def hint(word: str) -> str:
    text = _BY_NAME.get(str(word).strip().lower().lstrip("_."))
    return ". " + text if text else ""
