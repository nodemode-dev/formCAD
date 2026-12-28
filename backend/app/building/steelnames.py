"""The names that steel and rebar values take, for the window, the commands and agents alike. A name that is none of them is refused before anything changes."""
from app.building import model as M
from app.building import params

CONNECTION = ("type", "members", "end", "bolts", "plate", "weld", "forces", "edge", "gap", "slot", "grout", "rise", "angle", "stiffeners", "field", "material")
INSIDE = {"bolts": ("rows", "cols", "d", "pitch", "gauge", "grade"), "plate": ("t", "w", "h", "grade"), "forces": ("V", "N", "M"), "angle": ("a", "b", "t")}
CUT = {"cope": ("length", "depth", "radius"), "notch": ("length",), "angle": ("web", "flange_angle"), "bevel": ("angle", "root"), "drill": ("holes",)}
RULES = ("beam_column", "beam_beam", "braces", "bases", "caps", "splices", "moment_columns")
BARS = ("host", "what", "cover", "covers", "bottom", "top", "bottom_d", "top_d", "link_d", "bar_d", "spacing", "hooks", "legs", "layers", "pitch", "per_face", "bars", "count", "crank", "starters", "vertical_d", "horizontal_d", "vertical_spacing",
        "horizontal_spacing", "end_bars", "bend_up", "top_spacing", "spacing_across", "waist", "step_bars", "diagonal", "load", "pull", "reach", "depth", "tip", "distance", "side", "side_d", "side_spacing", "other", "piles", "pile", "embed", "mat_d", "mesh_d",
        "starter_d", "column_cover", "outline", "trim", "trim_bars", "fck")
TAKES = {
    "profiles": (), "sequence": (), "analytical": (), "checks": (), "strength": (), "factor_sets": (), "shape_tables": (), "rebar_checks": (), "rebar_cut_openings": (), "rebar_follow": (), "marks": (),
    "rule": ("template", "like", "column_profile", "beam_profile"), "mesh": ("slab", "spacing", "diameter", "cover", "layer", "trim", "trim_bars"), "schedule": ("table",), "schedule_export": ("path", "table"), "shape_codes": ("table",), "shape_import": ("path",),
    "nc1": ("folder", "ids"), "plates_dxf": ("folder", "ids"), "nc1_view": ("path", "id", "piece"), "parts": ("id",), "autopilot": RULES, "cuts": ("member", "cuts", "add", "clear"), "rebar_place": BARS, "rebar_drag": ("set", "grip", "by"),
    "rebar_change": ("set", "spacing", "diameter"), "rebar_drawing": ("host", "paper"), "rebar_design": ("members", "result"), "rebar_marks": ("prefix",), "rebar_rules": ("lap", "anchorage", "hook", "hook_ext", "stock", "splice", "coupler_from"),
    "factor_save": ("name", "values"), "factors": ("name", "values"), "fabrication": ("ids", "camber", "tol_minus", "tol_plus", "mark"), "lists": ("path", "stock", "saw"), "part_sheets": ("paper", "members"), "assembly_remove": ("mark",),
    "assembly": ("kind", "storey", "start", "direction", "rise", "width", "risers", "going", "stringer", "tread", "cage", "path", "levels", "rail", "rail_height", "both_rails", "post_spacing", "grade", "height", "offset", "stair", "above", "level", "storeys", "id"),
    "number": ("again", "remove", "member", "mark"), "cut_list": ("stock", "saw"), "set": (), "set_make": ("paper", "parts"), "set_issue": ("text", "by", "date", "anyway"), "member_sheet": ("member", "type"), "package": ("folder", "anyway"),
    "nc1_import": ("paths", "path", "storey", "at", "copies"),
}
SAID = {"cuts": "the cuts of a member", "autopilot": "the rules for joints", "rebar_place": "bars", "number": "the marks", "set_make": "the drawing set", "set_issue": "an issue", "member_sheet": "a shop drawing"}


def connection(raw: dict) -> None:
    params.names(raw, (*params.COMMON, *CONNECTION), "a connection")
    for k, allowed in INSIDE.items():
        v = raw.get(k)
        if v is not None and not isinstance(v, dict):
            raise M.BuildingError("%s of a connection is {%s}." % (k, ", ".join(allowed)))
        params.names(v or {}, allowed, "the %s of a connection" % k)


def cut(raw) -> None:
    if isinstance(raw, dict) and raw.get("type") in CUT:
        params.names(raw, ("type", "end", "flange", *CUT[raw["type"]]), "a %s cut" % raw["type"])


def check(what: str, v: dict) -> None:
    """Refuses a name that the work does not take, and one that is asked for and missing."""
    if what == "connection":
        connection(v)
        return
    if what not in TAKES:
        return
    params.names(v, TAKES[what], SAID.get(what, what.replace("_", " ")))
    if what == "cuts":
        if not v.get("member"):
            raise M.BuildingError("Name the member to cut.")
        if not any(k in v for k in ("cuts", "add", "clear")):
            raise M.BuildingError("Give cuts, a list of {type, end, flange, length, depth, radius, web, flange_angle, angle, root}; an empty list takes them away.")
        for c in [*(v.get("cuts") or []), *([v["add"]] if v.get("add") else [])]:
            cut(c)
    if what == "rule" and isinstance(v.get("template"), dict):
        connection({k: x for k, x in v["template"].items() if k != "when"})
